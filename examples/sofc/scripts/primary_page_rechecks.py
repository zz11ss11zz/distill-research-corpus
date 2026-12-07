"""Apply measurement-scoped, source-hash-bound rechecks to the Skill result."""
from collections import Counter, defaultdict
import re
from corpus_profile import local_path
from screen_reviewed_properties import evaluate, numeric

# Page-verified endpoints beyond the contractual threshold table. Alternative
# field names describe different valid experiments (e.g. an XRD ramp or an anneal).
EXPERIMENT_FIELDS = {
    "whole_cell_polarization_resistance": ("temperature_c","method","fuel","atmosphere","stack","normalization"),
    "thermal_expansion_coefficient": ("temperature_interval","test_method","atmosphere"),
    "cell_voltage_decay_rate": ("test_temperature_c","test_method","duration_h","atmosphere","current_density_A_cm2"),
    "chromium_poisoning_tolerance": ("test_temperature_c","test_method","duration_h","chromium_source","atmosphere"),
    "co2_tolerance": ("test_temperature_c","test_method","duration_h|step_duration_h","atmosphere"),
    "cubic_phase_fraction": ("test_temperature_c","test_method","atmosphere"),
    "electrochemical_aging": ("test_temperature_c","test_method","duration_h|observation_window","atmosphere"),
    "electrolyte_compatibility": ("test_temperature_c","test_method","duration_h","electrolyte","atmosphere"),
    "polarization_resistance_increase_rate": ("test_temperature_c","test_method","duration_h","reference_time_h","atmosphere"),
    "redox_stability": ("test_temperature_c","test_method","oxygen_partial_pressure_atm"),
    "relative_current_density_loss": ("test_temperature_c","test_method","cell_voltage_V","duration_h","atmosphere"),
    "thermal_phase_stability": ("test_temperature_c|temperature_interval|treatments","test_method","atmosphere"),
}


def apply_reviews(root, report, config, evidence, read, file_hash):
    path = local_path(root, config["primary_page_rechecks"])
    if evidence["snapshot_sha256"] != report["snapshot_sha256"]:
        raise ValueError("Review evidence belongs to a different master snapshot")
    rows = evidence["measurements"]
    reviews = {row["evidence_id"]: row for row in rows}
    if len(rows) != len(reviews):
        raise ValueError("Duplicate review ID")
    accepted = [row for row in report["comparable_measurements"] if row["evidence_id"] not in reviews]
    previously_accepted = [row for row in report["comparable_measurements"] if row["evidence_id"] in reviews]
    pending = []
    seen = set()
    rules = read(local_path(root,config["rules"]))["rules"]
    for old in [*report["pending_measurements"], *previously_accepted]:
        eid = old["evidence_id"]
        if eid not in reviews:
            pending.append(old)
            continue
        item = reviews[eid]
        seen.add(eid)
        location = old.get("primary_review_source")
        if (not location or old["record_id"] != item["record_id"] or
                location != item["prior_source"] or old.get("raw_value", old["value"]) != item["raw_value"] or
                old.get("raw_unit", old["unit"]) != item["raw_unit"]):
            raise ValueError(f"Stale original measurement binding: {eid}")
        source = item.get("primary_result", {})
        if source and (type(source.get("page")) is not int or source["page"] < 1 or
                       not all(source.get(k) for k in ("path","sha256","quote"))):
            raise ValueError(f"Incomplete original result locator: {eid}")
        source_path = source.get("path",location[0])
        sha = source.get("sha256",location[1])
        if file_hash(local_path(root,source_path)) != sha:
            raise ValueError(f"Changed original PDF: {eid}")
        if (not all((item["source_pages"],item["sample_assignment"],item["decision_reason"],item["quote"]))
                or any(type(p) is not int or p < 1 for p in item["source_pages"])
                or item["result_page"] not in item["source_pages"]):
            raise ValueError(f"Incomplete primary-page review: {eid}")
        conditions = item["confirmed_conditions"]
        reason = item.get("blocker")
        points = item.get("submeasurements") or item.get("reported_points") or []
        property_name = item["property"]
        duplicates = [item["duplicate_of"]] if item.get("duplicate_of") else item.get("covered_by", [])
        if duplicates and (item["comparable"] or eid in duplicates):
            raise ValueError(f"Duplicate observation cannot be counted: {eid}")
        if item["comparable"]:
            if property_name in {"reported_cathode_rp","activation_rp"} and conditions.get("normalization") != "single_electrode_area":
                raise ValueError(f"Single-electrode normalization unresolved: {eid}")
            if property_name == "whole_cell_polarization_resistance" and conditions.get("normalization") != "whole_cell_area":
                raise ValueError(f"Whole-cell normalization unresolved: {eid}")
            if (reason or not conditions or not (points or item["typed_value"] is not None) or
                    (item["result_kind"] != "qualitative" and not item["unit"])):
                raise ValueError(f"Incomplete comparable measurement: {eid}")
            if item["result_kind"] == "numeric" and (
                    (item["typed_value"] is not None and not numeric(item["typed_value"]))
                    or any(not numeric(p.get("value")) for p in points)):
                raise ValueError(f"Invalid quantitative result: {eid}")
            needed = config["comparison_fields"].get(property_name) or EXPERIMENT_FIELDS[property_name]
            if property_name == "peak_power_density":
                needed = [*needed,"fuel"]
            def missing(key):
                value = conditions.get(key)
                return value in (None, [], {}) or str(value).strip().lower() in {
                    "", "unknown", "not_reported", "not reported", "unspecified", "未找到", "未报告"}
            if any(all(missing(k) for k in alternatives.split("|")) for alternatives in needed):
                raise ValueError(f"Missing comparison conditions for {property_name}: {eid}")
            if item["acquisition_method"]=="digitized_from_figure" and not (
                    (item.get("uncertainty") or {}).get("value") is not None or
                    (points and all(p.get("uncertainty") is not None for p in points))):
                raise ValueError(f"Missing figure-reading uncertainty: {eid}")
        elif not reason:
            raise ValueError(f"Missing primary blocker: {eid}")
        sample = item["sample_assignment"]
        row = {**old, "sample_id":eid, "material":item.get("corrected_material") or old["material"],
               "source_location":{"local_source_path":source_path,"page":source.get("page",item["result_page"]),
                                  "reviewed_pages":([source["page"]] if source else item["source_pages"]),
                                  "locator":source.get("quote") if source else item.get("locator") or item.get("source_locator")},
               "sample_assignment":sample,"property":property_name,"conditions":conditions,
               "raw_value":item["raw_value"],"raw_unit":item["raw_unit"],"value":item["typed_value"],
               "unit":item["unit"],"pending":[reason] if reason else [],
               "acquisition":item["acquisition_method"],"uncertainty":item.get("uncertainty"),
               "verification_status":"agent_verified_original","original_page_review":item,
               "primary_review_source":[source_path,sha,source.get("page",item["result_page"])]}
        row.pop("test_conditions",None)
        row.pop("reason",None)
        if "review" in row:
            row["prior_review"]=row.pop("review")
        if reason:
            row["reason"]=item["decision_reason"]
        if points:
            row["submeasurements"]=points
        (accepted if item["comparable"] else pending).append(row)
    if seen != set(reviews):
        raise ValueError("Rechecks reference unknown measurement IDs")
    by_id = {r["evidence_id"]: r for r in [*accepted,*pending]}
    for item in rows:
        for target in ([item["duplicate_of"]] if item.get("duplicate_of") else item.get("covered_by", [])):
            other = by_id.get(target)
            if (not other or not other.get("primary_review_source")
                    or other["primary_review_source"][1] != item["prior_source"][1]
                    or other["property"] != item["property"]
                    or reviews.get(target, {}).get("duplicate_of") or reviews.get(target, {}).get("covered_by")):
                raise ValueError(f"Duplicate has no matching canonical observation: {target}")
            if item.get("duplicate_of") and (
                    other["value"] != item["typed_value"] or other["unit"] != item["unit"]
                    or any(other.get("conditions", {}).get(k) != v for k,v in item["confirmed_conditions"].items())
                    or any(p not in other.get("submeasurements", []) for p in
                           (item.get("submeasurements") or item.get("reported_points") or []))):
                raise ValueError(f"Duplicate value or sample conditions differ: {target}")
    report["pending_measurements"] = pending
    report["comparable_measurements"] = accepted
    # Re-evaluate each bound sample using the same customer rules. Multiple points can
    # share a bibliographic record; a different specimen must never clear its criteria.
    groups = defaultdict(lambda: defaultdict(list))
    for row in [*accepted,*pending]:
        if not row.get("sample_id"): continue
        groups[row["material"]][row["sample_id"]].append(row)
    screens={r["material"]:r for r in report["screening"]}
    for material in sorted(groups.keys()-screens.keys()):
        elements=set(re.findall(r"[A-Z][a-z]?", material)) if re.fullmatch(r"[A-Za-z0-9.()δ+−x-]+",material) else set()
        excluded=sorted(elements.intersection(config["excluded_elements"]))
        screens[material]={"material":material,"excluded_elements_in_formula":excluded,
                           "composition_screen":"excluded_elements_present" if excluded else "requires_XRF"}
    for material,screen in screens.items():
        samples=[]
        for eid, group in groups[material].items():
            safe_rows=[]
            individual=[]
            for row in group:
                review=row.get("original_page_review",{})
                # Distinct recorded conditions get their own threshold evaluation.
                # The evidence count remains one per historical measurement ID.
                if review and row.get("submeasurements") and not row["pending"]:
                    for index, point in enumerate(row["submeasurements"],1):
                        context={**row["conditions"],**point.get("conditions",{}),
                                 **{k:v for k,v in point.items() if k not in {"value","unit","qualifier","uncertainty","conditions"}}}
                        observation={**row,"conditions":context,"value":point.get("value"),"unit":point.get("unit") or row["unit"]}
                        if point.get("qualifier") or review.get("value_qualifier"):
                            observation["pending"]=["threshold_requires_original_precision"]
                        individual.append({"observation_index":index,"conditions":context,**evaluate([observation],rules)})
                    continue
                if review.get("value_qualifier"):
                    row={**row,"pending":[*row["pending"],"threshold_requires_original_precision"]}
                safe_rows.append(row)
            sample={"sample_id":eid, **evaluate(safe_rows,rules)}
            if individual:
                sample["condition_specific_screening"]=individual
            samples.append(sample)
        screen.update(samples=samples,fallback=None if samples else "no_bound_sample")
    report["screening"]=list(screens.values())
    report["counts"].update(comparable=len(accepted),pending=len(pending),materials=len(screens),
                            bound_samples=sum(len(s["samples"]) for s in screens.values()))
    report["counts"]["comparable_qualitative"]=sum(
        row.get("original_page_review",{}).get("result_kind")=="qualitative" or type(row["value"]) is bool
        for row in accepted)
    report["counts"]["comparable_quantitative"]=len(accepted)-report["counts"]["comparable_qualitative"]
    report["primary_page_rechecks"]={"path":config["primary_page_rechecks"],"sha256":file_hash(path),
                                    "reviewed":len(seen),"blockers":dict(Counter(r["blocker"] for r in rows if not r["comparable"]))}
