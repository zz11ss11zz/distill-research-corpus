"""Join candidate, review and published experimental evidence before contract screening."""
import argparse
from collections import defaultdict
from functools import lru_cache
import hashlib
import json
import re
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
from corpus_profile import local_path
from evidence_audit import write_atomic
from screen_reviewed_properties import evaluate, numeric
from published_review_links import PublishedReviews, recovery_review, source_gap
from primary_page_rechecks import apply_reviews


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


@lru_cache(maxsize=256)
def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest().upper()


def existing_review(root, m, formula, linked, facts):
    """Reuse explicitly linked primary measurements where value and formula agree exactly."""
    kinds = {"electronic_conductivity": ("electronic_conductivity", "S/cm"),
             "chemical_oxygen_diffusion_coefficient_Dchem": ("Dchem", "cm²/s"),
             "chemical_oxygen_surface_exchange_coefficient_kchem": ("kchem", "cm/s"),
             "peak_power_density": ("peak_power_density", "mW/cm²")}
    if m["property"] not in kinds or m.get("data_status") != "directly_reported" or not numeric(m["value"]):
        return None
    target, unit = kinds[m["property"]]
    if m["unit"] not in {unit, "cm2/s" if target == "Dchem" else unit,
                         "mW/cm^2" if target == "peak_power_density" else unit}:
        return None
    loc = m["source_location"]
    sha, rel = loc.get("source_sha256"), loc.get("local_source_path")
    if not sha or not rel or Path(rel).is_absolute():
        return None
    path = local_path(root, rel)
    if not path.is_file() or file_hash(path) != sha.upper():
        return None
    ctx = m["test_context"]
    conditions = {"temperature_c": ctx.get("test_temperature_c"), "atmosphere": ctx.get("atmosphere"),
                  "method": ctx.get("test_method"), "cell": ctx.get("cell_configuration"),
                  "oxygen_partial_pressure": ctx.get("oxygen_partial_pressure")}
    atmosphere = ctx.get("atmosphere") or ""
    if not conditions["oxygen_partial_pressure"] and re.fullmatch(
            r"p\(O2\) step [\d.]+ to [\d.]+ atm", atmosphere, re.I):
        conditions["oxygen_partial_pressure"] = atmosphere
    for fid in sorted(linked):
        f = facts.get(fid, {})
        if (f.get("property") != m["property"] or f.get("page") != loc.get("page")
                or (f.get("material") or {}).get("formula") != formula
                or f.get("source_id", "").removeprefix("distilled:") != "src_" + hashlib.sha256(sha.upper().encode()).hexdigest()[:20]
                or not any(isinstance(v, dict) and v.get("value") == m["value"] and v.get("unit") == m["unit"]
                           for v in f.get("numeric_value_candidates", []))):
            continue
        return {"fact_id": fid, "source_path": rel, "source_sha256": sha.upper(), "page": f["page"],
                "sample_id": m["evidence_id"], "raw_property": m["property"], "property": target,
                "formula": formula, "raw_value": m["value"], "raw_unit": m["unit"], "unit": unit,
                "conditions": conditions, "basis": f.get("verified_summary_cn") or f["evidence_text"],
                "reviewer": f.get("extraction_method") or "published linked original review"}
    return None


def build(root, config):
    file_hash.cache_clear()
    current = read(local_path(root, config["current"]))["current"]
    snapshot = local_path(root, current["snapshot_path"])
    if file_hash(snapshot) != current["sha256"].upper():
        raise ValueError("Published snapshot hash mismatch")
    master = read(snapshot)
    recovery = config.get("published_review_recovery", {})
    originals = PublishedReviews(root, master, read(local_path(root, recovery["inventory"])), file_hash) if recovery else None
    if master["database_type"] != "experimental":
        raise ValueError("Expected an experimental master")
    facts = {f["fact_id"]: f for f in read(local_path(root, config["facts"]))}
    verified_links = defaultdict(set)
    for fact in master.get("human_verified_property_observations", []):
        for eid in fact.get("measurement_ids", []):
            verified_links[eid].add(fact["fact_id"])
    bindings = read(local_path(root, config["bindings"]))
    reviewed_measurements = {}
    if config.get("measurement_evidence"):
        for item in read(local_path(root, config["measurement_evidence"]))["measurements"]:
            if item["measurement_id"] in reviewed_measurements:
                raise ValueError("Duplicate measurement review ID")
            reviewed_measurements[item["measurement_id"]] = item
    rules = read(local_path(root, config["rules"]))
    accepted = []
    pending = []
    by_material = defaultdict(lambda: defaultdict(list))
    seen = set()
    rechecks = read(local_path(root, config["primary_page_rechecks"])) if config.get("primary_page_rechecks") else None
    recheck_ids = {row["evidence_id"]: row for row in rechecks["measurements"]} if rechecks else {}
    for record in master["records"]:
        formula = record["material"].get("formula_match_key_v2") or record["material"].get("formula_as_reported")
        material_key = formula or record["experimental_record_id"]
        groups = by_material[material_key]
        for m in record["measurements"]:
            eid = m["evidence_id"]
            if eid in recheck_ids:
                item = recheck_ids[eid]
                if (item["material_as_reported"] != record["material"].get("formula_as_reported")
                        or item["raw_property"] != m["property"] or item["raw_value"] != m["value"]
                        or item["raw_unit"] != m["unit"]):
                    raise ValueError(f"Stale sample/property assignment: {eid}")
            if eid in seen:
                raise ValueError(f"Duplicate evidence ID: {eid}")
            seen.add(eid)
            review = bindings.get(eid) or m.get("screening_review")
            quality = (m.get("quality") or {}).get("verification_status")
            source_review = None
            if originals and quality in {"human_verified", "agent_verified_original", "historical_verified_adjudication"}:
                located = originals.locate(m)
                source_review = list(located) if located else None
            references = originals.refs.get(eid, []) if originals else []
            if not review and quality in {"human_verified", "agent_verified_original"}:
                review = existing_review(root, m, formula, verified_links[eid], facts)
            target = recovery.get("properties", {}).get(m["property"])
            if not review and source_review and target and formula and quality in {"human_verified", "agent_verified_original"}:
                review = recovery_review(m, record, formula, source_review, target, verified_links[eid])
                if review and m["unit"] in recovery["units"][target]:
                    review["unit"] = recovery["units"][target][m["unit"]]
            if not review:
                loc = m.get("source_location") or {}
                pending.append({"evidence_id": eid, "record_id": record["experimental_record_id"],
                                "material": formula, "property": m["property"], "value": m["value"],
                                "unit": m["unit"], "verification_status": quality,
                                "fact_ids": sorted(verified_links[eid]),
                                "published_review_refs": references, "primary_review_source": source_review,
                                "explicit_source_gap": source_gap(m),
                                "source_location": {k: loc[k] for k in ("local_source_path", "page", "figure", "table", "sheet", "row") if loc.get(k)},
                                "test_conditions": {k: v for k, v in (m.get("test_context") or {}).items()
                                                    if v and k != "all_reported_conditions"},
                                "reason": ("single_electrode_normalization_not_confirmed"
                                           if m["property"] in {"Rp", "ASR", "ASRp"} and
                                           "未明确" in str((m.get("test_context") or {}).get("normalization_basis"))
                                           else "sample_conditions_or_property_not_bound")})
                continue
            if quality not in {"human_verified", "agent_verified_original"}:
                raise ValueError(f"Review targets a measurement without original verification: {eid}")
            loc = m["source_location"]
            embedded = review.get("master_measurement_id") == eid and review.get("master_record_id") == record["experimental_record_id"]
            if embedded:
                if not source_review or tuple(source_review) != (review["source_path"], review["source_sha256"], review["page"]):
                    raise ValueError(f"Unresolved published source: {eid}")
            else:
                fact = facts[review["fact_id"]]
                candidate = facts[review.get("candidate_fact_id", review["fact_id"])]
                if (candidate["page"] != fact["page"] or candidate["source_id"] != fact["source_id"]
                    or verified_links[eid] and review["fact_id"] not in verified_links[eid]):
                    raise ValueError(f"Candidate/review/master link mismatch: {eid}")
            if review["raw_property"] not in config["property_aliases"].get(review["property"], [review["property"]]):
                raise ValueError(f"Incompatible reviewed property: {eid}")
            path = local_path(root, review["source_path"])
            sha = file_hash(path)
            if not embedded and not (sha == review["source_sha256"] == loc.get("source_sha256", sha)
                    and fact["source_id"].removeprefix("distilled:") == "src_" + hashlib.sha256(sha.encode()).hexdigest()[:20]
                    and loc["page"] == review["page"] == fact["page"]
                    and (local_path(root, loc["local_source_path"]) == path or loc.get("source_sha256") == sha)):
                raise ValueError(f"Source/page binding mismatch: {eid}")
            if not (formula and formula == review["formula"] and m["property"] == review["raw_property"]
                    and m["value"] == review["raw_value"] and m["unit"] == review["raw_unit"]
                    and review["sample_id"] and review["basis"] and review["reviewer"]):
                raise ValueError(f"Stale material/value binding: {eid}")
            ctx = review["conditions"]
            lineage = None
            if review.get("measurement_id"):
                lineage = reviewed_measurements[review["measurement_id"]]
                final = lineage["steps"][-1]
                if (lineage["fact_id"] != review.get("candidate_fact_id", review["fact_id"])
                        or lineage["pairing"]["status"] != "paired"
                        or lineage["pairing"]["sample"] != review["sample_id"]
                        or final["unit"] != m["unit"] or str(m["value"]) != str(final["value"])):
                    raise ValueError(f"Paired measurement does not match published result: {eid}")
            needed = config["comparison_fields"][review["property"]]
            unknown = {"", "unknown", "not_reported", "unspecified", "未找到", "未报告"}
            gaps = [k for k in needed if ctx.get(k) is None or str(ctx[k]).strip().lower() in unknown]
            if embedded and m["unit"] not in recovery["units"][review["property"]]:
                gaps.append("unsupported_unit")
            if review["property"] == "peak_power_density" and embedded and not ctx.get("fuel"):
                gaps.append("fuel")
            if review["property"] in {"activation_rp", "cr_rp_increase", "aging_rp_increase"} and ctx.get("normalization") != "single_electrode_area":
                gaps.append("single_electrode_area_normalization")
            unit_map = config["unit_conversions"].get(m["unit"], {})
            unit = review["unit"]
            if unit == m["unit"]:
                value = m["value"]
            elif unit in unit_map and numeric(m["value"]):
                value = m["value"] * unit_map[unit]
            else:
                raise ValueError(f"Unsupported conversion: {eid}")
            if not (numeric(value) or type(value) is bool):
                gaps.append("typed_value")
            derived = embedded and originals.checked_derivation(record, m, review)
            if derived:
                gaps = [k for k in gaps if k != "method"]
            if m["data_status"] not in {"directly_reported", "digitized_from_figure"} and not derived:
                gaps.append("acquisition_method")
            if lineage and lineage["acquisition"] in {"compiled", "interpolated"}:
                gaps.append("secondary_or_interpolated_value")
            if m["data_status"] == "digitized_from_figure" and not any(
                    v is not None for v in (m.get("uncertainty") or {}).values()):
                gaps.append("reading_uncertainty")
            row = {"record_id": record["experimental_record_id"], "evidence_id": eid,
                   "material": formula, "sample_id": review["sample_id"], "property": review["property"],
                   "value": value, "unit": unit, "raw_value": m["value"], "raw_unit": m["unit"],
                   "acquisition": m["data_status"], "uncertainty": m.get("uncertainty"),
                   "preparation": m.get("preparation"), "raw_context": m["test_context"],
                   "conditions": ctx, "verification_status": quality, "source_location": loc,
                   "review": review, "lineage": lineage, "pending": gaps}
            if originals:
                row.update(published_review_refs=references, primary_review_source=source_review,
                           explicit_source_gap=source_gap(m))
            groups[review["sample_id"]].append(row)
            (pending if gaps else accepted).append(row)
    if bindings.keys() - seen:
        raise ValueError("Bindings reference measurements absent from the published master")
    empty = evaluate([], rules["rules"])
    screens = []
    for formula, groups in by_material.items():
        elements = set(re.findall(r"[A-Z][a-z]?", formula)) if re.fullmatch(r"[A-Za-z0-9.()δ+−x-]+", formula) else set()
        excluded = sorted(elements.intersection(config.get("excluded_elements", [])))
        screens.append({"material": formula, "excluded_elements_in_formula": excluded,
                        "composition_screen": "excluded_elements_present" if excluded else "requires_XRF",
                        "samples": [
            {"sample_id": sample, **evaluate(rows, rules["rules"])} for sample, rows in groups.items()],
            "fallback": None if groups else "no_bound_sample"})
    report = {"snapshot": current["snapshot_path"], "snapshot_sha256": current["sha256"],
            "rule_version": rules["version"], "policy_source": rules["source"],
            "rules_sha256": file_hash(local_path(root, config["rules"])),
            "bindings_sha256": file_hash(local_path(root, config["bindings"])),
            "counts": {"measurements": len(seen), "comparable": len(accepted), "pending": len(pending),
                       "materials": len(screens), "bound_samples": sum(len(s["samples"]) for s in screens)},
            "comparable_measurements": accepted, "pending_measurements": pending,
            "fallback_results": {"no_bound_sample": empty}, "screening": screens}
    if rechecks is not None:
        apply_reviews(root, report, config, rechecks, read, file_hash)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--config", required=True)
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    config = read(local_path(root, args.config))
    output = local_path(root, config["output"])
    # A fixed derived filename prevents a configuration mistake from replacing a master.
    if output.name != "stage1_screening_report.json" or output.exists() and "fallback_results" not in read(output):
        raise ValueError("Expected a dedicated stage1_screening_report.json output")
    result = build(root, config)
    if args.validate_only:
        if result != read(output):
            raise ValueError("Screening report is stale or modified")
    else:
        write_atomic(output, result)
    print(json.dumps(result["counts"]))


if __name__ == "__main__":
    main()
