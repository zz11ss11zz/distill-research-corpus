"""Validate a separate, PDF-only reading against the inventory and project catalog."""
import argparse
import json
import re
from math import isfinite
from collections import Counter
from pathlib import Path


def blanket_flag(value):
    """Recognize old action labels only in metadata, never in quoted evidence."""
    return isinstance(value, str) and bool(re.fullmatch(
        r"(?:needs?|requires?)[ _-](?:review|verification)", value, re.I))


def normalize_reader_flags(reading):
    """Keep reader concerns as findings before checkpoints or cache writes."""
    for group in ("records", "preparation_steps", "coverage"):
        for row in reading.get(group, []):
            if not isinstance(row, dict):
                continue
            requested = False
            for key in list(row):
                if blanket_flag(key):
                    requested |= bool(row.pop(key))
                elif key in ("status", "comparison_status", "comparability_status", "verification_status",
                             "review_reason") and blanket_flag(row[key]):
                    row.pop(key)
                    requested |= row.get("verification_status") != "machine_candidate"
            reasons = row.get("review_reasons") or []
            if isinstance(reasons, str):
                reasons = [reasons]
            if reasons:
                row["review_reasons"] = ["reader_requested_review" if blanket_flag(r) else r for r in reasons]
            if requested and not reasons and not row.get("review_reason"):
                if group == "preparation_steps":
                    row.setdefault("missing_fields", []).append("reader_requested_review")
                elif group == "coverage":
                    row.setdefault("status", "unresolved")
                else:
                    row["review_reasons"] = ["reader_requested_review"]
    return reading


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def validate(reading, documents, targets, *, candidate_stage=False):
    pages = {doc["sha256"].lower(): {p["page"] for p in doc["pages"]}
             for doc in documents if doc["category"] == "paper"}
    expected = {(sha, prop) for sha in pages for prop in targets}
    coverage = {}
    for row in reading["coverage"]:
        key = (row["source_sha256"].lower(), row["property"])
        if key in coverage or row["status"] not in {"reported", "not_reported", "figure_only", "unresolved"}:
            raise ValueError(f"Invalid coverage entry {key}")
        coverage[key] = row["status"]
    if coverage.keys() != expected:
        raise ValueError(f"Missing or unknown document/property pairs: {coverage.keys() ^ expected}")
    counts = Counter()
    observed = set()
    for row in reading["records"]:
        sha = row["source_sha256"].lower()
        key = (sha, row["property"])
        if key not in expected or (not candidate_stage and coverage[key] not in {"reported", "unresolved"}):
            raise ValueError(f"Unexpected result for {key}")
        if row["page"] not in pages[sha] or not row.get("sample") or not isinstance(row.get("conditions"), dict):
            raise ValueError(f"Invalid source, sample or conditions for {key}")
        for field, value in row["conditions"].items():
            if field.endswith("_area") and isinstance(value, str):
                if re.fullmatch(r"\s*(?:about\s+|≈)?\d+(?:\.\d+)?\s*(?:nm|[μµu]m|mm|cm|m)(?:\s+(?:in\s+)?(?:diameter|radius))?\s*", value, re.I):
                    raise ValueError(f"Length entered as area for {key}: {field}")
        if not isinstance(row.get("evidence"), list) or not row["evidence"]:
            raise ValueError(f"Missing source evidence for {key}")
        for loc in row["evidence"]:
            if isinstance(loc, dict) and (loc.get("page") not in pages[sha] or not loc.get("text")):
                raise ValueError(f"Invalid evidence locator for {key}")
            if not isinstance(loc, (str, dict)) or isinstance(loc, str) and not loc.strip():
                raise ValueError(f"Empty evidence for {key}")
        kind = row["result_kind"]
        if kind not in {"scalar", "interval", "qualitative", "bound"}:
            raise ValueError(f"Unknown result kind for {key}")
        pending_unit = "unit" in row.get("missing_conditions", []) and (
            row.get("comparison_status") == "conditions_missing" or blanket_flag(row.get("comparison_status"))
            or (row.get("automatic_check") == "unresolved" and "conditions_missing" in row.get("check_results", [])))
        if kind == "scalar" and (type(row["value"]) not in (float, int) or
                (not row.get("unit") and not candidate_stage and not pending_unit)):
            raise ValueError(f"Missing scalar or unit for {key}")
        if kind == "scalar" and not isfinite(row["value"]):
            raise ValueError(f"Non-finite scalar for {key}")
        counts[kind] += 1
        observed.add(key)
    absent = {key for key, status in coverage.items() if status == "reported"} - observed
    if absent:
        raise ValueError(f"Reported property without a source result: {absent}")
    return {"source_count": len(pages), "properties_per_source": len(targets),
            "coverage_pairs": len(expected), "records_by_kind": counts}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=Path("outputs/json/knowledge_distillation"))
    args = parser.parse_args()
    output = args.root / args.output_dir
    targets = load(output / "manifest.json")["scope"]["evidence_rules"]["property_catalog"]["targets"]
    print(json.dumps(validate(load(args.input), load(output / "documents.json"), targets)))
