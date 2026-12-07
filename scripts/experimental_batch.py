"""Read each original paper once and publish the validated experimental dataset."""
from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from evidence_audit import digest, write_atomic
from power_atmosphere import check_power_atmosphere
from quantity_contract import anchored, quantity_decision, validate_contract
from validate_source_reading import validate


CONDITION_ALIASES = {
    "temperature": ("temperature_C", "temperature_K", "temperature_interval_C", "temperature_interval_K"),
    "temperature_interval": ("temperature_interval_C", "temperature_interval_K"),
    "atmosphere": ("test_atmosphere", "gas", "oxygen_partial_pressure_atm", "oxygen_partial_pressure_step_atm"),
    "cell": ("cell_configuration", "cell_type", "cell_stack"),
    "normalization": ("normalization_basis",),
    "layer": ("specimen_role", "electrode_layer"),
    "method": ("test_method", "measurement_method"),
    "duration": ("duration_h", "duration_s", "exposure_time_h"),
    "load": ("current_density", "load_condition", "bias"),
}
UNKNOWN = re.compile(r"\b(?:unknown|unspecified|unresolved|ambiguous|unclear|undetermined|"
                     r"not (?:clearly )?(?:reported|specified|given|stated|known|determined|available)|"
                     r"needs? review)\b|未(?:给出|说明|报告|确定)|待核", re.I)


def known(value):
    if isinstance(value, str):
        return bool(value.strip()) and value.strip().lower() not in {"?", "-", "n/a", "none", "null"} and not UNKNOWN.search(value)
    if isinstance(value, (tuple, list)):
        return bool(value) and all(known(item) for item in value)
    if isinstance(value, dict):
        return bool(value) and all(known(item) for item in value.values())
    return value is not None


def has_condition(conditions, field):
    if field == "atmosphere" and known(conditions.get("fuel")) and known(conditions.get("oxidant")):
        return True
    return any(known(conditions.get(key)) for key in (field, *CONDITION_ALIASES.get(field, ())))


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


@contextmanager
def exclusive_batch(output, filename=".experimental_batch.lock"):
    # OS locks release on process exit. Keep the lock inode in place to avoid
    # racing a second process that has already opened it.
    with (output / filename).open("a+b") as stream:
        if os.name == "nt":
            import msvcrt
            stream.seek(0)
            try:
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise RuntimeError("Another experimental batch is active in this output directory") from exc
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def effective_scope(rules):
    scope = rules.get("experimental_scope")
    if scope is None and rules.get("extract_reported_full_cell_power") is True:
        example = Path(__file__).resolve().parents[1] / "examples/sofc/config/research-corpus.json"
        scope = json.loads(example.read_text(encoding="utf-8"))["evidence_rules"]["experimental_scope"]
    if scope is None:
        return {}
    if not isinstance(scope, dict):
        raise ValueError("experimental_scope must be an object")
    roles = scope.get("accepted_subject_roles")
    if not isinstance(roles, list) or not roles or not all(isinstance(r, str) and r.strip() for r in roles):
        raise ValueError("experimental_scope.accepted_subject_roles requires nonempty role names")
    return scope


def effective_targets(rules):
    targets = rules["property_catalog"]["targets"]
    if rules.get("extract_reported_full_cell_power") is True:
        # A legacy SOFC catalog can retain its own priorities and conditions.
        example = Path(__file__).resolve().parents[1] / "examples/sofc/config/research-corpus.json"
        defaults = json.loads(example.read_text(encoding="utf-8"))["evidence_rules"]["property_catalog"]["targets"]
        targets = {name: dict(spec) for name, spec in targets.items()}
        for name, spec in targets.items():
            if name in defaults:
                spec.setdefault("measurement_contract", defaults[name]["measurement_contract"])
                if "atmosphere_protocol" in defaults[name]:
                    spec.setdefault("atmosphere_protocol", defaults[name]["atmosphere_protocol"])
    for spec in targets.values():
        if "measurement_contract" in spec:
            validate_contract(spec["measurement_contract"])
    return targets


DIRECT_EVIDENCE = {"direct_measurement", "derived_from_measured_data", "direct_observation"}
INDIRECT_EVIDENCE = {"author_inference", "simulation", "cited_result"}
RESULT_GROUPS = ("records", "pending_scope", "excluded_scope")


def scope_group(row, scope, pages):
    """Decide on the measurand's material role independently of the test setup."""
    role = row.get("measurement_subject_role")
    kind = row.get("evidence_type")
    roles = scope.get("accepted_subject_roles")
    pending, excluded = [], []
    for field in ("role_evidence", "measurement_evidence"):
        loc = row.get(field)
        if (not isinstance(loc, dict) or type(loc.get("page")) is not int or loc["page"] not in pages
                or not isinstance(loc.get("text"), str) or not loc["text"].strip()):
            pending.append(field)
    if not isinstance(role, str) or not known(role) or role == "unresolved":
        pending.append("measurement_subject_role")
    elif roles and role not in roles and "role_evidence" not in pending:
        excluded.append("non_target_material_role")
    if isinstance(kind, str) and kind in INDIRECT_EVIDENCE:
        if "measurement_evidence" not in pending:
            excluded.append(kind)
    elif not isinstance(kind, str) or kind not in DIRECT_EVIDENCE:
        pending.append("evidence_type")
    if excluded:
        return "excluded_scope", excluded
    if pending:
        return "pending_scope", pending
    return "records", []


def classify(reading, doc, targets, scope):
    validate(reading, [doc], targets, candidate_stage=True)
    merged = {}
    coverage = {c["property"]: c["status"] for c in reading["coverage"]}
    pages = {page["page"] for page in doc["pages"]}
    for source_row in reading["records"]:
        row = dict(source_row)
        prop = row["property"]
        if targets[prop].get("atmosphere_protocol") == "cell_power":
            check_power_atmosphere(row, doc["pages"])
        conditions = row["conditions"]
        group, scope_reasons = scope_group(row, scope, pages)
        contract = targets[prop].get("measurement_contract")
        if contract and group != "excluded_scope":
            decision, reasons = quantity_decision(row, contract, pages)
            if decision == "excluded_scope" or group == "records":
                group = decision
            scope_reasons.extend(reasons)
        if group == "records" and coverage[prop] in {"not_reported", "figure_only"}:
            group, scope_reasons = "pending_scope", ["conflicting_source_coverage"]
        if not isinstance(row["sample"], str) or not row["sample"].strip():
            raise ValueError("Result sample must identify a specimen or state uncertainty")
        if "value" not in row or row["value"] is None:
            raise ValueError("Result has no reported value or observation")
        missing = [f for f in targets[prop]["conditions"] if not has_condition(conditions, f)]
        if row["result_kind"] != "qualitative" and not known(row.get("unit")):
            missing.append("unit")
        for more in (row.get("missing_conditions", []), conditions.get("pending_comparison_fields", [])):
            if not isinstance(more, list) or not all(isinstance(field, str) for field in more):
                raise ValueError("Missing conditions must be a list of field names")
            missing.extend(more)
        if not known(row["sample"]) or row["sample"].strip().lower() in {"cathode", "anode", "electrode", "sample", "specimen"}:
            missing.append("sample_identity")
        reasons = []
        if coverage[prop] == "unresolved":
            reasons.append("unresolved_source_attribution")
        if row.get("review_reason"):
            reasons.append(str(row["review_reason"]))
        if row.get("comparison_status") == "needs_review" or row.get("comparability_status") == "needs_review":
            reasons.append("reader_requested_review")
        row.update(source_sha256=doc["sha256"], source_path=doc["path"], source_id=doc["source_id"],
                   scope_decision={"records": "in_scope", "pending_scope": "pending", "excluded_scope": "excluded"}[group],
                   scope_reasons=scope_reasons,
                   missing_conditions=sorted(set(missing)), review_reasons=reasons,
                   verification_status="machine_read_from_original_pdf",
                   comparison_status="needs_review" if group != "records" or missing or reasons else "conditions_present")
        # Merge repeat mentions only when every scientific qualifier agrees.
        ignored = {"page", "evidence", "source_locations", "observation_id", "role_evidence", "measurement_evidence", "quantity_evidence"}
        qualifiers = {k: v for k, v in row.items() if k not in ignored}
        relation = row.get("quantity_relation")
        operands = relation.get("operands") if isinstance(relation, dict) else None
        if isinstance(operands, list) and all(isinstance(o, dict) for o in operands):
            qualifiers["quantity_relation"] = {**relation, "operands": [
                {k: v for k, v in o.items() if k not in {"page", "text"}} for o in operands]}
        key = digest(qualifiers)
        row["observation_id"] = key
        locations = list(row["evidence"])
        locations = [loc if isinstance(loc, dict) else {"page": row["page"], "text": loc} for loc in locations]
        for field in ("role_evidence", "measurement_evidence", "quantity_evidence"):
            loc = row.get(field)
            if anchored(loc, pages) and loc not in locations:
                locations.append(loc)
        for operand in operands if isinstance(operands, list) else []:
            if anchored(operand, pages):
                loc = {"page": operand["page"], "text": operand["text"]}
                if loc not in locations:
                    locations.append(loc)
        row["evidence"] = locations
        if key in merged:
            for loc in locations:
                if loc not in merged[key][1]["evidence"]:
                    merged[key][1]["evidence"].append(loc)
        else:
            merged[key] = (group, row)
    result = {group: [] for group in RESULT_GROUPS}
    step_index = {}
    page_text = {p["page"]: p.get("text", "") for p in doc["pages"]}
    for step in reading.get("preparation_steps", []):
        if not isinstance(step, dict) or type(step.get("page")) is not int or step["page"] not in pages:
            raise ValueError("Invalid preparation source page")
        gaps = step.get("missing_fields", [])
        if not isinstance(gaps, list) or not all(isinstance(g, str) for g in gaps):
            raise ValueError("Invalid preparation missing_fields")
        gaps = list(gaps)
        for field in ("sample", "method", "quote"):
            if not isinstance(step.get(field), str) or not known(step[field]):
                gaps.append(field)
        if step.get("stage") not in {"material_synthesis", "electrode_fabrication", "cell_assembly"}:
            gaps.append("stage")
        if not isinstance(step.get("inputs"), list) or not isinstance(step.get("conditions"), dict):
            raise ValueError("Preparation requires inputs and conditions")
        quote = " ".join(str(step.get("quote") or "").split())
        if not quote or quote not in " ".join((page_text[step["page"]] or "").split()):
            gaps.append("source_quote")
        row = dict(step, source_sha256=doc["sha256"], source_id=doc["source_id"], source_path=doc["path"],
                   missing_fields=sorted(set(gaps)), status="needs_review" if gaps else "machine_extracted")
        step_index[digest(row)] = row
    result["preparation_steps"] = list(step_index.values())
    counts = {group: Counter() for group in RESULT_GROUPS}
    for group, row in merged.values():
        result[group].append(row)
        counts[group][row["property"]] += 1
    result["coverage"] = []
    for original in reading["coverage"]:
        prop = original["property"]
        entry = dict(original, reader_status=original["status"],
                     in_scope_count=counts["records"][prop],
                     pending_scope_count=counts["pending_scope"][prop],
                     excluded_scope_count=counts["excluded_scope"][prop])
        if entry["in_scope_count"]:
            entry["status"] = "reported"
        elif entry["pending_scope_count"]:
            entry["status"] = "unresolved"
        elif entry["excluded_scope_count"]:
            if entry["status"] != "figure_only":
                entry["status"] = "not_reported"
            entry["scope_finding"] = "only_non_target_or_indirect_results"
        result["coverage"].append(entry)
    return result


def read_document(doc, root, cache, recipe, targets, scope, force, reader):
    pdf = (root / doc["path"]).resolve()
    if not pdf.is_relative_to(root) or file_hash(pdf) != doc["sha256"].lower():
        raise ValueError(f"Original PDF identity changed: {doc['path']}")
    key = digest([recipe, doc["sha256"].lower()])
    path = cache / (key + ".json")
    if path.exists() and not force:
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            reading = saved["reading"]
            if saved["key"] == key and digest(reading) == saved["reading_sha256"]:
                return classify(reading, doc, targets, scope), True
        except (KeyError, TypeError, ValueError):
            pass  # Re-read an invalid or incomplete cache entry.
    with TemporaryDirectory(prefix="pdf-reading-", dir=cache) as tmp:
        reading = reader.read_paper(pdf, targets, Path(tmp), scope=scope)
    result = classify(reading, doc, targets, scope)
    if file_hash(pdf) != doc["sha256"].lower():
        raise ValueError(f"Original PDF changed during reading: {doc['path']}")
    write_atomic(path, {"key": key, "reading_sha256": digest(reading), "reading": reading})
    return result, False


def run_batch(root, output, manifest, force=False):
    """Return the published payload, or raise with a non-complete status on disk."""
    root = Path(root).resolve()
    output = (root / output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    artifact = output / "experimental_results.json"
    state = {"schema_version": 1, "status": "running", "records": [], "coverage": [],
             "pending_scope": [], "excluded_scope": []}
    with exclusive_batch(output):
        write_atomic(artifact, state)
        active = None
        try:
            import pdf_semantic_reader as reader
            scope = manifest["scope"]
            targets = effective_targets(scope["evidence_rules"])
            selection = effective_scope(scope["evidence_rules"])
            if not targets:
                raise ValueError("No target properties in the active catalog")
            documents = json.loads((output / "documents.json").read_text(encoding="utf-8"))
            papers = [doc for doc in documents if doc["category"] == "paper" and Path(doc["path"]).suffix.lower() == ".pdf"]
            if len({doc["sha256"].lower() for doc in papers}) != len(papers):
                raise ValueError("Duplicate PDF hash in canonical inventory")
            scripts = Path(__file__).resolve().parent
            versions = [file_hash(scripts / name) for name in (
                "pdf_semantic_reader.py", "experimental_batch.py", "quantity_contract.py", "power_atmosphere.py",
                "electrode_preparation.py", "validate_source_reading.py", "../VERSION")]
            recipe = digest([scope["profile_sha256"], targets, selection, versions, reader.reader_fingerprint()])
            cache = output / ".pdf_reading_cache"
            cache.mkdir(exist_ok=True)
            groups = {group: [] for group in RESULT_GROUPS}
            steps = []
            coverage = []
            reused = 0
            for doc in papers:
                active = doc["path"]
                result, hit = read_document(doc, root, cache, recipe, targets, selection, force, reader)
                steps.extend(result["preparation_steps"])
                for group in RESULT_GROUPS:
                    groups[group].extend(result[group])
                coverage.extend(dict(item, source_sha256=doc["sha256"], source_path=active)
                                for item in result["coverage"])
                reused += int(hit)
            rows = groups["records"]
            summary = validate({"records": rows, "coverage": coverage}, papers, targets)
            summary.update(record_count=len(rows), sources_reused=reused, sources_read=len(papers)-reused,
                           pending_scope_count=len(groups["pending_scope"]), excluded_scope_count=len(groups["excluded_scope"]),
                           by_comparison_status=Counter(row["comparison_status"] for row in rows))
            payload = {**state, "status": "complete", "profile_sha256": scope["profile_sha256"],
                       "reader_recipe_sha256": recipe, "summary": summary, **groups, "coverage": coverage,
                       "preparation_steps": steps}
            write_atomic(artifact, payload)
            return payload
        except Exception as exc:
            write_atomic(artifact, {**state, "status": "failed", "source_path": active, "error": str(exc)})
            raise
