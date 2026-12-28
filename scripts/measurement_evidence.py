"""Assemble reviewed measurement lineage and condition bindings without promoting facts."""
import json

from corpus_profile import local_path
from validate_source_reading import blanket_flag
from evidence_audit import digest, locate_fact, unique_index


def required_text(record, field):
    value = record.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Expected nonempty {field}")
    return value


def check_anchor(anchor, pages, dataset_ids):
    source = required_text(anchor, "source_id")
    required_text(anchor, "locator")
    if source in dataset_ids:
        return
    number = anchor.get("page")
    if type(number) is not int or number not in pages.get(source, set()):
        raise ValueError("Anchor references an unknown source or document page")


def check_lineage(steps, pages, datasets):
    if not isinstance(steps, list) or not steps:
        raise ValueError("A measurement needs an ordered derivation")
    unique_index(steps, "step_id")
    seen = set()
    consumed = set()
    approximate = False
    for step in steps:
        kind = required_text(step, "kind")
        if kind not in {"reported", "graph_read", "interpolated", "compiled"}:
            raise ValueError(f"Unknown acquisition kind: {kind}")
        for field in ("value", "unit"):
            required_text(step, field)
        check_anchor(step["anchor"], pages, datasets)
        inputs = step.get("inputs", [])
        if not isinstance(inputs, list) or any(key not in seen for key in inputs) or len(set(inputs)) != len(inputs):
            raise ValueError("Inputs must be distinct earlier steps")
        if kind in {"reported", "graph_read"} and inputs:
            raise ValueError("An original observation cannot have derivation inputs")
        if kind == "interpolated":
            if len(inputs) < 2:
                raise ValueError("Interpolation needs at least two inputs")
            required_text(step, "method")
        if kind == "graph_read":
            required_text(step, "precision_note")
            approximate = True
        seen.add(step["step_id"])
        consumed.update(inputs)
    if seen - consumed != {steps[-1]["step_id"]}:
        raise ValueError("Every step must contribute to the final value")
    return {"acquisition": steps[-1]["kind"], "includes_graph_estimate": approximate,
            "directly_reported": steps[-1]["kind"] == "reported"}


def check_pairing(pairing, pages, datasets):
    state = pairing.get("status")
    if state not in {"paired", "pairing_unresolved"} and not blanket_flag(state):
        raise ValueError("Explicit pairing status required")
    conditions = pairing.get("conditions")
    if not isinstance(conditions, list):
        raise ValueError("Pairing conditions must be a list")
    for condition in conditions:
        required_text(condition, "field")
        required_text(condition, "value")
        check_anchor(condition["anchor"], pages, datasets)
        if condition.get("sample_id") is not None and condition["sample_id"] != pairing.get("sample_id"):
            raise ValueError("Condition belongs to a different sample")
    if state == "paired":
        required_text(pairing, "sample")
        required_text(pairing, "basis")
        check_anchor(pairing["anchor"], pages, datasets)
    else:
        required_text(pairing, "reason")


def build_measurements(root, rules, facts, documents, dataset_ids):
    review_file = rules.get("measurement_reviews")
    payload = {"schema_version": 1, "measurements": []}
    if review_file is not None:
        payload = json.loads(local_path(root, review_file).read_text(encoding="utf-8"))
    if payload.get("schema_version") != 1 or not isinstance(payload.get("measurements"), list):
        raise ValueError("Expected version 1 measurement reviews")
    rows = payload["measurements"]
    unique_index(rows, "measurement_id")
    by_fact = unique_index(facts, "fact_id")
    docs = unique_index(documents, "source_id")
    pages = {key: {p["page"] for p in doc["pages"]} for key, doc in docs.items()} if rows else {}
    result = []
    reviewed = set()
    for row in rows:
        fid = required_text(row, "fact_id")
        if fid not in by_fact:
            raise ValueError(f"Unknown measurement fact: {fid}")
        fact = by_fact[fid]
        locate_fact(fact, docs)
        summary = check_lineage(row["steps"], pages, dataset_ids)
        check_pairing(row["pairing"], pages, dataset_ids)
        anchors = [step["anchor"] for step in row["steps"]]
        pairing = row["pairing"]
        if row.get("property") and pairing["status"] == "paired":
            anchors += [pairing["anchor"], *(c["anchor"] for c in pairing["conditions"])]
            if summary["acquisition"] in {"reported","graph_read"}:
                # A method on another page of this paper needs no extra link. A
                # method in another document must belong to this reviewed experiment.
                related = unique_index(row.get("related_sources", []), "source_id")
                for link in related.values():
                    if link.get("role") not in {"supplement","primary_result"}:
                        raise ValueError("Unknown related-source role")
                    required_text(link, "basis")
                if {a["source_id"] for a in anchors} - {fact["source_id"]} - related.keys():
                    raise ValueError("A cross-document result or condition needs a reviewed source relationship")
        if not any(a["source_id"] == fact["source_id"] and a.get("page") == fact["page"] for a in anchors):
            raise ValueError("Lineage must anchor the candidate page")
        if "canonical_measurement_id" in row:
            raise ValueError("canonical_measurement_id is generated from the reviewed observation")
        if row["pairing"]["status"] == "paired":
            final = row["steps"][-1]
            if final.get("sample_id") is not None and final["sample_id"] != row["pairing"].get("sample_id"):
                raise ValueError("Result belongs to a different sample")
        if "property" in row:
            required_text(row, "property")
            catalog = rules.get("property_catalog")
            if catalog and row["property"] not in catalog["targets"]:
                raise ValueError(f"Unknown reviewed property: {row['property']}")
        pairing = row["pairing"]
        if blanket_flag(pairing["status"]):
            pairing = dict(pairing, status="pairing_unresolved")
        result.append({**row, **summary, "pairing": pairing, "verification_status": fact["verification_status"]})
        reviewed.add(fid)
    # Only collapse records explicitly identified as the same original observation.
    # Equal scalar values can also belong to real experimental replicates.
    originals = {}
    for row in sorted(result, key=lambda r: r["measurement_id"]):
        if "observation_id" not in row:
            continue
        pairing = row["pairing"]
        if pairing["status"] != "paired" or row["acquisition"] not in {"reported", "graph_read"}:
            raise ValueError("An observation ID requires a paired original measurement")
        final = row["steps"][-1]
        key = (final["anchor"]["source_id"], required_text(row, "observation_id"))
        identity = (required_text(row, "property"), required_text(pairing, "sample_id"),
                    final["anchor"], final["value"], final["unit"], row["acquisition"],
                    sorted((c["field"], c["value"]) for c in pairing["conditions"]))
        if key in originals:
            canonical, prior = originals[key]
            if prior != identity:
                raise ValueError(f"Conflicting assignments for observation {key}")
            row["canonical_measurement_id"] = canonical
        else:
            originals[key] = (row["measurement_id"], identity)
            row["canonical_measurement_id"] = row["measurement_id"]
    index = {"schema_version": 1, "reviews_sha256": digest(payload), "measurements": result,
             "facts_without_measurement_review": sorted(by_fact.keys() - reviewed)}
    if originals:
        index["unique_measurement_ids"] = [row["measurement_id"] for row in result
                                           if row.get("canonical_measurement_id", row["measurement_id"]) == row["measurement_id"]]
    return index
