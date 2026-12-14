"""Read each original paper once and publish the validated experimental dataset."""
from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
from time import monotonic
from tempfile import TemporaryDirectory

from evidence_audit import digest, write_atomic
from paper_workers import PaperSchedule, process_jobs, worker_count
from electrode_preparation import bind_reported_electrode_step, reported_electrode_protocols
from power_atmosphere import check_power_atmosphere
from preparation_scope import GROUPS as PREPARATION_GROUPS, classify_steps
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


def classify(reading, doc, targets, scope, *, pdf_path=None, screening=False):
    validate(reading, [doc], targets, candidate_stage=True)
    preparation_groups = classify_steps(reading.get("preparation_steps", []), doc, known, pdf_path=pdf_path)
    protocols = reported_electrode_protocols(preparation_groups["preparation_steps"], doc["pages"])
    merged = {}
    coverage = {c["property"]: c["status"] for c in reading["coverage"]}
    source_pages = {page["page"]: page.get("text", "") for page in doc["pages"]}
    pages = set(source_pages)
    for source_row in reading["records"]:
        row = bind_reported_electrode_step(dict(source_row), protocols, doc["pages"])
        prop = row["property"]
        if targets[prop].get("atmosphere_protocol") == "cell_power":
            check_power_atmosphere(row, doc["pages"])
        conditions = row["conditions"]
        group, scope_reasons = scope_group(row, scope, pages)
        contract = targets[prop].get("measurement_contract")
        if contract and group != "excluded_scope":
            decision, reasons = quantity_decision(row, contract, pages, source_pages=source_pages)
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
        if screening:
            reasons.append("single_pass_screening")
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
    result.update(preparation_groups)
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


def read_document(doc, root, cache, recipe, targets, scope, force, reader, verification="strict"):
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
                classified = classify(reading, doc, targets, scope, pdf_path=pdf, screening=verification == "fast")
                return classified, True, []
        except (KeyError, TypeError, ValueError):
            pass  # Re-read an invalid or incomplete cache entry.
    with TemporaryDirectory(prefix="pdf-reading-", dir=cache) as tmp:
        options = {} if verification == "strict" else {"verification": verification}
        reading = reader.read_paper(pdf, targets, Path(tmp), scope=scope, **options)
    result = classify(reading, doc, targets, scope, pdf_path=pdf, screening=verification == "fast")
    if file_hash(pdf) != doc["sha256"].lower():
        raise ValueError(f"Original PDF changed during reading: {doc['path']}")
    write_atomic(path, {"key": key, "reading_sha256": digest(reading), "reading": reading})
    return result, False, reading.get("reading_batches", [])


def process_paper(doc, root, cache, recipe, targets, scope, force, verification):
    import pdf_semantic_reader as reader
    started = monotonic()
    before = reader.transport_errors
    result = None
    report = {"source_path": doc["path"], "source_sha256": doc["sha256"]}
    try:
        result, hit, batches = read_document(doc, root, cache, recipe, targets, scope, force, reader, verification)
        report.update(status="cached" if hit else "read", batches=batches)
    except Exception as exc:
        report.update(status="failed", error=str(exc), error_type=type(exc).__name__)
    report["seconds"] = round(monotonic() - started, 3)
    report["transport_errors"] = reader.transport_errors - before
    return result, report


def run_batch(root, output, manifest, force=False, *, workers="auto", verification="strict"):
    """Return the published payload, or raise with a non-complete status on disk."""
    root = Path(root).resolve()
    output = (root / output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    artifact = output / "experimental_results.json"
    workers = worker_count(workers)
    if verification not in {"strict", "balanced", "fast"}:
        raise ValueError("Unknown verification mode")
    started = monotonic()
    state = {"schema_version": 1, "status": "running", "records": [], "coverage": [],
             "pending_scope": [], "excluded_scope": [], **{k: [] for k in PREPARATION_GROUPS}}
    with exclusive_batch(output):
        write_atomic(artifact, state)
        reports = {}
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
                "electrode_preparation.py", "preparation_scope.py", "validate_source_reading.py", "../VERSION")]
            recipe = digest([scope["profile_sha256"], targets, selection, versions, reader.reader_fingerprint(),
                             verification])
            cache = output / ".pdf_reading_cache"
            cache.mkdir(exist_ok=True)
            groups = {group: [] for group in RESULT_GROUPS}
            prep = {k: [] for k in PREPARATION_GROUPS}
            coverage = []
            reused = 0
            schedule = PaperSchedule(workers, len(papers), reading=True)
            state["scheduling"] = schedule.summary()
            jobs = ((doc, root, cache, recipe, targets, selection, force, verification) for doc in papers)
            results = {}
            for index, (result, report) in process_jobs(process_paper, jobs, schedule):
                reports[index] = report
                schedule.observe(report, len(reports), len(papers))
                state["scheduling"] = schedule.summary()
                results[index] = result
                print(f"PDF {len(reports)}/{len(papers)} {report['status']} {report['seconds']}s "
                      f"{papers[index]['source_id']}", flush=True)
                if report["status"] == "failed" and any(reason in report["error"] for reason in
                        ("not logged in", "(401)", "(403)", "(unauthorized)", "executable unavailable",
                         "Executable configured by DISTILL_PDF_READER was not found")):
                    raise RuntimeError(report["error"])
            failures = [reports[i] for i in sorted(reports) if reports[i]["status"] == "failed"]
            if failures:
                first = failures[0]
                error = ValueError if first["error_type"] == "ValueError" else RuntimeError
                raise error(f"{len(failures)} PDF(s) failed. {first['source_path']}: {first['error']}")
            for index, doc in enumerate(papers):
                result = results.pop(index)
                for key in PREPARATION_GROUPS:
                    prep[key].extend(result[key])
                for group in RESULT_GROUPS:
                    groups[group].extend(result[group])
                coverage.extend(dict(item, source_sha256=doc["sha256"], source_path=doc["path"])
                                for item in result["coverage"])
                reused += int(reports[index]["status"] == "cached")
            rows = groups["records"]
            summary = validate({"records": rows, "coverage": coverage}, papers, targets)
            summary.update(record_count=len(rows), sources_reused=reused, sources_read=len(papers)-reused,
                           workers=schedule.peak, verification=verification, reading_seconds=round(monotonic() - started, 3),
                           pending_scope_count=len(groups["pending_scope"]), excluded_scope_count=len(groups["excluded_scope"]),
                           preparation_counts={k: len(v) for k, v in prep.items()},
                           by_comparison_status=Counter(row["comparison_status"] for row in rows))
            payload = {**state, "status": "complete", "profile_sha256": scope["profile_sha256"],
                       "reader_recipe_sha256": recipe, "summary": summary, **groups, "coverage": coverage,
                       "paper_runs": [reports[i] for i in sorted(reports)], **prep}
            write_atomic(artifact, payload)
            return payload
        except Exception as exc:
            runs = [reports[i] for i in sorted(reports)]
            failed = [r["source_path"] for r in runs if r["status"] == "failed"]
            write_atomic(artifact, {**state, "status": "failed", "source_path": failed[0] if failed else None,
                                    "failed_sources": failed, "paper_runs": runs, "error": str(exc)})
            raise
