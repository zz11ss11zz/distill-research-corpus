from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from evidence_audit import build_context_checks
from measurement_evidence import build_measurements
from property_candidates import build_property_candidates
from sofc_reported_power import extract_corpus
from sofc_reported_properties import extract_properties


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate a deduplicated research-corpus distillation output.")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path, default=Path("outputs/json/knowledge_distillation"))
    parser.add_argument("--allow-pending-ocr", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    output = (root / args.output).resolve() if not args.output.is_absolute() else args.output.resolve()

    manifest = load(output / "manifest.json")
    inventory = load(output / "source_inventory.json")["files"]
    documents = load(output / "documents.json")
    facts = load(output / "evidence_facts.json")
    datasets = load(output / "datasets.json")
    tabular = load(output / "tabular_data_manifest.json")
    masters = load(output / "master_collections.json")["collections"]

    statistics = manifest["statistics"]
    catalog = manifest["scope"].get("evidence_rules", {}).get("property_catalog")
    measurements = []
    report_coverage = {}
    if manifest["scope"]["evidence_rules"].get("extract_reported_full_cell_power") is True:
        if (manifest["artifacts"].get("reported_power_measurements") != "reported_power_measurements.json"
                or load(output / "reported_power_measurements.json") != extract_corpus(documents)):
            raise ValueError("Reported power measurement output is stale or modified")
        if "reported_sofc_measurements" in manifest["artifacts"] and load(output / "reported_sofc_measurements.json") != extract_corpus(documents) + extract_properties(documents):
            raise ValueError("SOFC measurement output is stale or modified")
        if "reported_sofc_measurements" in manifest["artifacts"]:
            rows = load(output / "reported_sofc_measurements.json")
            covered = {row["source_sha256"] for row in rows}
            report_coverage = {
                "stage": "deterministic_extraction",
                "direct_sofc_results": len(rows),
                "paper_ids_without_direct_results": [d["source_id"] for d in documents
                                                     if d["category"] == "paper" and d["sha256"] not in covered],
                "property_recall": "requires_independent_source_review",
            }
    if "measurement_evidence" in manifest["artifacts"]:
        expected = build_measurements(root, manifest["scope"]["evidence_rules"], facts, documents,
                                      {d["source_id"] for d in datasets} - {d["source_id"] for d in documents})
        if load(output / "measurement_evidence.json") != expected:
            raise ValueError("Measurement evidence is stale or modified")
        measurements = expected["measurements"]
    if catalog:
        expected = build_property_candidates(facts, documents, catalog, measurements)
        if manifest["artifacts"].get("property_candidates") != "property_candidates.json" or load(output / "property_candidates.json") != expected:
            raise ValueError("Property candidate index is missing, modified or stale")
    if "context_checks" in manifest["artifacts"]:
        expected_checks = build_context_checks(facts, documents, {
            "evidence_rules": manifest["scope"]["evidence_rules"],
            "profile_sha256": manifest["scope"]["profile_sha256"],
        })
        if load(output / "context_checks.json") != expected_checks:
            raise ValueError("Context checks are stale or modified")
        if statistics["context_facts_needing_review"] != expected_checks["statistics"]["facts_needing_review"]:
            raise ValueError("Context review count mismatch")
    source_ids = {item["source_id"] for item in documents + datasets}
    assert len(inventory) == statistics["source_file_entries"]
    assert len({item["sha256"] for item in inventory}) == statistics["source_unique_sha256"]
    assert len(source_ids) == statistics["unique_source_records"]
    assert len(facts) == statistics["evidence_fact_candidates"]
    assert len({item["fact_id"] for item in facts}) == len(facts)
    assert not ({item["source_id"] for item in facts} - source_ids)
    assert statistics["unreadable_inventory_entries"] == 0
    assert statistics["dataset_profiles_failed"] == 0
    if not args.allow_pending_ocr:
        assert statistics["documents_requiring_ocr_or_manual_review"] == 0
    assert tabular["failed_file_count"] == 0
    assert tabular["converted_file_count"] == len(tabular["records"])
    for item in tabular["records"]:
        assert item["source_id"] in source_ids
        assert (root / item["json_path"]).exists()
    for collection in masters:
        path = root / collection["path"]
        digest = hashlib.sha256(path.read_bytes()).hexdigest().upper()
        assert digest == collection["sha256"]

    try:
        import jsonschema

        jsonschema.validate(manifest, load(output / "knowledge_base.schema.json"))
        schema_status = "valid"
    except ImportError:
        schema_status = "jsonschema_unavailable"

    print(
        json.dumps(
            {
                "status": "ok",
                "schema": schema_status,
                **report_coverage,
                "source_paths": len(inventory),
                "unique_sources": len(source_ids),
                "document_records": len(documents),
                "fact_candidates": len(facts),
                "dataset_records": len(datasets),
                "tabular_json_files": len(tabular["records"]),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
