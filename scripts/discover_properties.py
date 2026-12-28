"""Combine strict batch evidence with source-specific offline property recovery."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
from evidence_audit import digest, write_atomic
from validate_source_reading import blanket_flag
from extract_measurement_series import check, original_observation, verified
from discover_asr import check_batch, read
from sofc_asr_sources import normal, compact, docx_text
from sofc_asr_text import named
from sofc_property_tables import composition, registry, supplements
from sofc_property_plots import property_plots

UNITS = {
    "ASR": "Ω cm²",
    "delta": "1",
    "Dchem": "cm²/s",
    "kchem": "cm/s",
    "conductivity": "S/cm",
    "lattice_a": "Å",
}
PROPS = {
    "ASR": "ASR",
    "delta": "oxygen_nonstoichiometry_delta",
    "Dchem": "oxygen_diffusion_coefficient",
    "kchem": "oxygen_surface_exchange_coefficient",
    "conductivity": "electrical_conductivity",
    "lattice_a": "lattice_parameter",
    "lattice_b": "lattice_parameter",
    "lattice_c": "lattice_parameter",
    "PPD": "peak_power_density",
    "TEC": "thermal_expansion_coefficient",
    "voltage": "operational_stability",
    "decay_rate": "operational_stability",
    "D_bulk": "oxygen_diffusion_coefficient",
    "D_tracer": "oxygen_diffusion_coefficient",
    "k_tracer": "oxygen_surface_exchange_coefficient",
}
FORMULA = re.compile(r"(?<![A-Za-z0-9.])(?:[A-Z][a-z]?(?:\d+(?:\.\d+)?)?){2,}O\d+(?![\d.])")
PROTOCOL = (
    "method", "pO2_bar", "duration_min", "depth_profile", "quantity_basis",
    "atmosphere",
    "pO2_initial_atm",
    "pO2_final_atm",
    "pO2_step_atm",
    "gas_switch",
    "electrolyte",
    "cell",
    "state",
    "time_origin",
    "sample_form",
    "direction",
    "bias",
    "normalization",
)


def match_label(record, mapping, index):
    sha = record["source_sha256"].lower()
    if record["property"]=="peak_power_density" and "|" in record["sample"]:
        # Use an unambiguous, explicitly identified cathode. Do not mistake
        # the electrolyte in the stack string for a second cathode.
        right = record["sample"].rsplit("|",1)[-1]
        direct = named(right, mapping[sha])
        if len(direct)==1 and (re.search(r"\bcathode\b",right,re.I)
                              or (f"({direct[0]})" in right and mapping[sha][direct[0]]["formula"] in compact(right))):
            return direct[0]
    candidates = set(named(record["sample"], mapping[sha]))
    for m in FORMULA.finditer(normal(record["sample"])):
        name = index.get(composition(m[0]))
        if name:
            candidates.add(name)
    return next(iter(candidates)) if len(candidates) == 1 else None


def strict_index(batch, mapping):
    targets = registry(mapping)
    rows = []
    linked = defaultdict(list)
    for r in batch["records"]:
        sha = r["source_sha256"].lower()
        label = match_label(r, mapping, targets)
        row = dict(
            source_sha256=sha,
            observation_id=r["observation_id"],
            sample=label,
            sample_as_printed=r["sample"],
            property=r["property"],
            quantity=r["measured_quantity"],
            result_kind=r["result_kind"],
            value=r["value"],
            unit=r["unit"],
            page=r["page"],
            conditions=r["conditions"],
            missing_conditions=r["missing_conditions"],
            original_candidate=original_observation(r),
            comparison_status=r.get("comparison_status", "comparison_not_assessed")
            if not blanket_flag(r.get("comparison_status")) else "legacy_check_unresolved",
            review_reasons=r.get("review_reasons", []),
            check_results=r.get("check_results", []),
            ranking_eligible=False,
        )
        rows.append(row)
        if label and row["original_candidate"]:
            linked[sha, label, r["property"]].append(row)
    return rows, linked


def method_anchors(docs):
    result = {}
    for doc in docs:
        anchors = []
        for p in doc["pages"]:
            s = normal(p["text"])
            for hit in re.finditer(
                r"(?:oxygen partial pressure|ambient atmosphere with O\s*2).{0,42}?\bfrom\s+([\d.]+)\s*(?:atm)?\s*to\s+([\d.]+)\s*atm",
                s,
                re.I,
            ):
                if not all(re.fullmatch(r"\d+(?:\.\d+)?", v) for v in hit.groups()):
                    continue
                if re.search(r"for example|e\.g\.", hit[0], re.I):
                    continue
                anchors.append(
                    dict(
                        page=p["page"],
                        quote=s[max(0, hit.start() - 90) : hit.end() + 65],
                        pO2_initial_atm=float(hit[1]),
                        pO2_final_atm=float(hit[2]),
                    )
                )
        if len({(a["pO2_initial_atm"], a["pO2_final_atm"]) for a in anchors}) == 1:
            result[doc["sha256"].lower()] = anchors
    return result


def example_protocols(root, archive, mapping):
    result = defaultdict(list)
    for item in archive["entries"]:
        if item.get("status") != "staged" or not item["path"].endswith(".docx"):
            continue
        parents = [
            sha
            for sha, ss in mapping.items()
            if any(item["sha256"] in s["definition_sources"] for s in ss.values())
        ]
        if len(parents) != 1:
            continue
        for m in re.finditer(
            r"\bECR\b.{0,160}?for example.{0,45}?from ([0-9.]+) atm to ([0-9.]+) atm",
            normal(docx_text(verified(root, item))),
            re.I,
        ):
            result[parents[0]].append(
                dict(quote=m[0], source_sha256=item["sha256"], scope="method_example_only")
            )
    return result


def graphic_conditions(series, rows, anchors):
    cap = series["plot"]["caption"]
    result = dict(caption=cap)
    figure = re.search(r"\d+[a-z]?", series["figure"])[0]
    bound = [
        r
        for r in rows
        if re.search(r"Fig(?:ure)?\.?\s*" + figure + r"\b", str(r["conditions"].get("series", "")), re.I)
    ]
    if len(bound) == 1:
        result.update({k: v for k, v in bound[0]["conditions"].items() if k in PROTOCOL and k != "state"})
        result["protocol_observation_id"] = bound[0]["observation_id"]
    if series["kind"] in {"Dchem", "kchem"}:
        if re.search(r"\bECR\b", cap):
            result.setdefault("method", "ECR")
        if anchors and "ECR" in str(result.get("method", "")):
            result["method_evidence"] = anchors
            for key in ("pO2_initial_atm", "pO2_final_atm"):
                result.setdefault(key, anchors[0][key])
    return result


def comparable(record, point):
    if record["result_kind"] != "scalar" or record["quantity"] != PROPS[point["kind"]]:
        return False
    expected = point["kind"]
    if expected not in {"Dchem", "kchem"} or record["conditions"].get("quantity_basis") != expected:
        return False
    unit = compact(record["unit"]).replace("−", "-").replace("·", "").replace("^", "")
    if unit not in ({"cm2/s", "cm2s-1"} if expected == "Dchem" else {"cm/s", "cms-1"}):
        return False
    a, b = record["conditions"], point["conditions"]
    if any(a[k] != b[k] for k in PROTOCOL if k in a and k in b and k != "method"):
        return False
    if "ECR" not in str(a.get("method", "")) or "ECR" not in str(b.get("method", "")):
        return False
    t = a.get("temperature_C")
    return type(t) in (float, int) and abs(t - point["temperature_C"]) <= point["temperature_uncertainty_C"]


def include_printed(strict, points, add):
    """Bring through target-specific physical scalars. Preserve each state and each unit."""
    for row in strict:
        if not row["sample"] or not row["original_candidate"] or row["result_kind"] != "scalar":
            continue
        if any(row["observation_id"] in p.get("observation_ids", []) for p in points):
            continue
        q = row["quantity"]
        kind = {
            "lattice_parameter_a": "lattice_a",
            "lattice_parameter_b": "lattice_b",
            "lattice_parameter_c": "lattice_c",
            "oxygen_nonstoichiometry_delta": "delta",
            "peak_power_density": "PPD",
            "thermal_expansion_coefficient": "TEC",
            "oxygen_content": "oxygen_content",
            "time_to_endpoint": "time_to_endpoint",
            "voltage": "voltage",
            "polarization_resistance": "ASR",
            "area_specific_resistance": "ASR",
            "electrical_conductivity": "conductivity",
            "decay_rate": "decay_rate",
        }.get(q)
        if q == "oxygen_diffusion_coefficient" and "bulk chemical" in str(
            row["conditions"].get("quantity_basis", "")
        ):
            kind = "D_bulk"
        basis = str(row["conditions"].get("quantity_basis", "")).lower()
        if q=="oxygen_diffusion_coefficient" and re.search(r"\bd\s*chem\b",basis):
            kind="Dchem"
        if q=="oxygen_surface_exchange_coefficient" and re.search(r"\bk\s*chem\b",basis):
            kind="kchem"
        if "tracer" in basis:
            kind = {"oxygen_diffusion_coefficient": "D_tracer",
                    "oxygen_surface_exchange_coefficient": "k_tracer"}.get(q, kind)
        if not kind or type(row["value"]) not in (float, int) or not row["unit"]:
            continue
        hit = dict(
            source_sha256=row["source_sha256"],
            sample=row["sample"],
            kind=kind,
            temperature_C=row["conditions"].get("temperature_C"),
            conditions=row["conditions"],
            page=row["page"],
            locator=f"p.{row['page']}",
            value=row["value"],
            unit=row["unit"],
            observation_ids=[row["observation_id"]],
            acquisition="pdf_reported",
        )
        # Same printed lattice value in the SI and main report is corroboration,
        # never an excuse to collapse different cells, methods or temperature runs.
        same = [
            p
            for p in points
            if kind in {"lattice_a","lattice_b","lattice_c"}
            and (p["kind"] == kind or (p["kind"].startswith("lattice_") and
                 kind[-1] in p["conditions"].get("equal_axes",[])))
            and p["source_sha256"] == hit["source_sha256"]
            and p["sample"] == hit["sample"]
            and p["temperature_C"] == hit["temperature_C"]
            and p["unit"] == hit["unit"]
            and p["value"] == hit["value"]
            and p["acquisition"] == "author_refinement"
        ]
        if len(same) == 1:
            same[0].setdefault("corroborating_reports", []).append(hit)
            same[0].setdefault("observation_ids", []).append(row["observation_id"])
        else:
            add(hit)


def activation_energies(series):
    for s in series:
        legend = s["trace"]["legend"]
        if s["trace"].get("adjacent_energy"):
            legend += ", " + s["trace"]["adjacent_energy"]
        m = re.search(r"\bE\s*a\s*=\s*([\d.]+)\s*(kJ/mol|eV)\b", normal(legend), re.I)
        if m and re.fullmatch(r"\d+(?:\.\d+)?", m[1]):
            yield dict(
                sample=s["sample"],
                kind="Ea_" + s.get("kind", "ASR"),
                source_sha256=s["plot"]["source"] if "source" in s["plot"] else s["source_sha256"],
                page=s["plot"]["page"],
                locator=s["plot"]["figure"],
                legend=legend,
                value=float(m[1]),
                unit=m[2],
                acquisition="author_fit",
                ranking_eligible=False,
            )


def audit_conflicts(points):
    groups = defaultdict(list)
    for p in points:
        groups[p["source_sha256"], p["sample"], p["kind"], p["unit"]].append(p)
    for key, items in groups.items():
        for i, a in enumerate(items):
            if a.get("temperature_C") is None:
                continue
            for b in items[i + 1 :]:
                if b.get("temperature_C") is None:
                    continue
                if abs(a["temperature_C"] - b["temperature_C"]) > sum(
                    v.get("temperature_uncertainty_C", 0) for v in (a, b)
                ):
                    continue
                if any(
                    a["conditions"][k] != b["conditions"][k]
                    for k in PROTOCOL
                    if k in a["conditions"] and k in b["conditions"]
                ):
                    continue
                if abs(a["value"] - b["value"]) > sum(v.get("reading_uncertainty", 0) for v in (a, b)):
                    yield dict(
                        reason="different values at overlapping temperatures, verify protocols",
                        points=[a["id"], b["id"]],
                    )


def assemble(asr, batch, docs, series, tables, inventory, issues, examples):
    mapping = asr["samples"]
    catalog = {s: z["formula"] for labels in mapping.values() for s, z in labels.items()}
    strict, linked = strict_index(batch, mapping)
    method = method_anchors(docs)
    points = []
    components = []
    conflicts = []
    raw = []

    def add(p):
        name = p["sample"]
        kind = p["kind"]
        p.setdefault("unit", UNITS.get(kind))
        p.update(
            id="m-" + digest(p)[:20],
            formula=mapping[p["source_sha256"]].get(name, {}).get("formula", catalog[name]),
            source_role="target_paper"
            if name in mapping[p["source_sha256"]]
            else "same_composition_other_paper",
            comparison_status="comparison_not_assessed",
            ranking_eligible=False,
            normalization_applied=False,
        )
        p.setdefault("conditions", {})
        if p.get("temperature_C") is not None:
            p["conditions"] = dict(p["conditions"], temperature_C=p["temperature_C"])
        if kind in ("Rct", "Rd"):
            components.append(p)
        else:
            points.append(p)

    for p in asr["points"]:
        add(dict(p, kind="ASR"))
        if p.get("intervals_to_check"):
            conflicts.append(
                dict(
                    reason="check printed interval against marker",
                    sample=p["sample"],
                    locator=p["locator"],
                    ids=p["intervals_to_check"],
                )
            )
        for alt in p["alternatives"]:
            if alt["comparison"] != "overlap":
                conflicts.append(
                    dict(
                        reason="alternative ASR differs",
                        sample=p["sample"],
                        locator=p["locator"],
                        alternative=alt,
                    )
                )
    for p in tables:
        add(dict(p))
    for s in series:
        sha, name, kind = s["source_sha256"], s["sample"], s["kind"]
        ref = linked[sha, name, PROPS[kind]]
        cond = graphic_conditions(s, ref, method.get(sha))
        if kind in {"Dchem", "kchem"} and examples.get(sha):
            cond["method_examples"] = examples[sha]
        for marker in s["points"]:
            p = dict(marker, source_sha256=sha, sample=name, kind=kind, conditions=cond, unit=UNITS[kind])
            choices = [r for r in ref if comparable(r, p)]
            raw.append((p, choices))
    uses = Counter(r["observation_id"] for _, choices in raw for r in choices)
    for p, choices in raw:
        if not choices:
            add(p)
            continue
        if len(choices) > 1 or uses[choices[0]["observation_id"]] != 1:
            issues.append(dict(reason="ambiguous strict pairing", marker=p))
            continue
        r = choices[0]
        t = r["conditions"]["temperature_C"]
        alternate = dict(p)
        if abs(p["value"] - r["value"]) > p["reading_uncertainty"]:
            conflicts.append(
                dict(reason="printed value outside graph uncertainty", marker=p, strict=r["observation_id"])
            )
        add(
            dict(
                sample=p["sample"],
                source_sha256=p["source_sha256"],
                kind=p["kind"],
                unit=p["unit"],
                temperature_C=t,
                value=r["value"],
                conditions=r["conditions"],
                page=r["page"],
                locator=f"p.{r['page']}",
                observation_ids=[r["observation_id"]],
                acquisition="pdf_reported",
                alternatives=[alternate],
            )
        )
    include_printed(strict, points, add)
    conflicts.extend(audit_conflicts(points))
    for i, q in enumerate(points):
        if q["kind"] != "lattice_a":
            continue
        for r in points[:i]:
            if (
                r["kind"] == q["kind"]
                and q["sample"] == r["sample"]
                and r["source_sha256"] == q["source_sha256"]
                and r["unit"] == q["unit"]
                and r["value"] != q["value"]
            ):
                conflicts.append(
                    dict(
                        reason="lattice values differ, inspect refinement and specimen",
                        points=[q["id"], r["id"]],
                    )
                )
    fits = list(activation_energies(asr["plot_evidence"] + series))
    coverage = []
    for r in batch["coverage"]:
        key = r["source_sha256"].lower()
        matches = [
            p["id"] for p in points if p["source_sha256"] == key and PROPS.get(p["kind"]) == r["property"]
        ]
        coverage.append(
            dict(
                source_sha256=key,
                property=r["property"],
                reader_status=r["status"],
                reader_count=r["in_scope_count"],
                reader_evidence=r.get("reason"),
                recovered_ids=matches,
                review_series=r["status"] == "unresolved" or (r["status"] == "reported" and not matches),
                figure_or_table_mentioned=bool(
                    re.search(r"\b(?:Fig|Table|marker|supplement)", r.get("reason") or "", re.I)
                ),
            )
        )
    summary = dict(
        points_by_kind=dict(Counter(p["kind"] for p in points)),
        plot_markers=dict(Counter(s["kind"] for s in series for _ in s["points"])),
        reader_records=len(strict),
        matched_reader_records=sum(bool(r["sample"]) for r in strict),
        coverage_pairs=len(coverage),
        other_paper_points=sum(p["source_role"] == "same_composition_other_paper" for p in points),
        fitted_components=len(components),
        activation_energies=len(fits),
        conflict_checks=len(conflicts),
        pending_items=len(issues) + len(asr["pending"]),
    )
    return dict(
        schema_version=1,
        skill_version=asr["skill_version"],
        archive_sha256=asr["archive_sha256"],
        base_run_id=batch["run_id"],
        base_digest=digest(batch),
        asr_digest=digest(asr),
        summary=summary,
        status="candidates_extracted",
        points=points,
        author_fitted_components=components,
        activation_energies=fits,
        strict_records=strict,
        coverage=coverage,
        supplement_inventory=inventory,
        plot_evidence=series,
        exposure_records=[
            r["observation_id"]
            for r in strict
            if r["sample"]
            and (
                r["property"] == "operational_stability"
                or (
                    r["property"] == "ASR"
                    and any(
                        k in r["conditions"]
                        for k in ("state", "time_origin", "prior_atmosphere", "elapsed_min", "elapsed_h")
                    )
                )
            )
        ],
        conflicts=conflicts,
        pending=issues + asr["pending"],
        scope="Recovered series and full strict index overlap. Do not sum them. See original batch for methods, references, excluded and pending scope.",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    results = root / "results"
    archive = read(root / "archive.json")
    docs = read(results / "documents.json")
    batch = read(results / "experimental_results.json")
    asr = read(root / "asr_points.json")
    check_batch(archive, docs, batch, read(results / "experimental_run_status.json"))
    check(
        asr["base_run_id"] == batch["run_id"]
        and asr["base_digest"] == digest(batch)
        and asr["archive_sha256"] == archive["sha256"]
        and asr["skill_version"] == (Path(__file__).resolve().parents[1] / "VERSION").read_text().strip(),
        "Rebuild ASR for the current archive and version first",
    )
    for entry in archive["entries"]:
        if entry["status"] == "staged":
            verified(root, entry)
    tables, inventory, issues = supplements(root, archive, docs, asr["samples"])
    series, missing = property_plots(root, docs, asr["samples"])
    data = assemble(
        asr,
        batch,
        docs,
        series,
        tables,
        inventory,
        issues + missing,
        example_protocols(root, archive, asr["samples"]),
    )
    dest = root / "property_points.json"
    if args.validate_only:
        check(digest(data) == digest(read(dest)), "Property replay differs")
    else:
        write_atomic(dest, data)
    print(json.dumps(data["summary"]))


if __name__ == "__main__":
    main()

