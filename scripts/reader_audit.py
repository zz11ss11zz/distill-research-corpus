"""Reader identity, bounded diagnostics and observed review changes."""
from collections import Counter
import json
import os
import re

from evidence_audit import digest


def reader_settings():
    custom = bool(os.environ.get("DISTILL_PDF_READER"))
    return {"backend": "adapter" if custom else "codex",
            "model": os.environ.get("DISTILL_READER_MODEL") or None,
            "effort": os.environ.get("DISTILL_READER_EFFORT") or None,
            "revision": os.environ.get("DISTILL_READER_REVISION") or None}


def error_category(stderr):
    text = (stderr or "").lower().strip()
    # Treat numbers as status codes only where the transport identifies them.
    codes = r"(401|403|429|502|503|504)\b"
    status = re.search(r"\b(?:http(?:/\d(?:\.\d)?)?|status(?:[_ ]code)?|response code|error code)"
                       r"""["'\s:=()]+""" + codes, text)
    status = status or re.fullmatch(codes, text)
    if status:
        return status[1]
    # Startup warnings about obsolete aliases can precede a different fatal error.
    fatal = "\n".join(line for line in text.splitlines() if not line.startswith("warning:"))
    if re.search(r"\b(?:os error|winerror) 5\b", fatal) or any(term in fatal for term in (
            "permission denied", "access is denied", "拒绝访问", "access denied", "operation not permitted")):
        return "permission_required"
    for term in ("not logged in", "unauthorized", "unknown feature", "unrecognized",
                 "rate limit", "too many requests", "disconnected", "connection reset"):
        if term in text:
            return term
    if any(term in text for term in ("request_timeout", "timed out", "dns error", "network unreachable",
                                     "failed to connect", "connection refused")):
        return "network_error"
    return "process failure"


def event_usage(stdout):
    """Retain only usage counters and reported model. Never persist raw events."""
    totals = Counter()
    model = None
    completed = False
    for line in (stdout or "").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        if isinstance(event.get("model"), str):
            model = event["model"]
        if event.get("type") in ("turn.completed", "turn.failed"):
            completed = event["type"] == "turn.completed"
        usage = event.get("usage")
        if event.get("type") != "turn.completed" or not isinstance(usage, dict):
            continue
        for key in ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens"):
            if type(usage.get(key)) is int and usage[key] >= 0:
                totals[key] += usage[key]
    return {"reported_model": model, "tokens": dict(totals) or None, "completed": completed}


def changes(before, after):
    """Multiset differences describe edits, not accuracy or verified corrections."""
    summary = {}
    for group in ("records", "preparation_steps", "coverage"):
        def counts(data):
            rows = data.get(group, [])
            if not isinstance(rows, list):
                return Counter()
            return Counter(digest({k: v for k, v in row.items() if k != "source_sha256"})
                           for row in rows if isinstance(row, dict))
        old, new = counts(before), counts(after)
        summary[group] = {"added_or_revised": sum((new - old).values()),
                          "removed_or_revised": sum((old - new).values()),
                          "unchanged": sum((old & new).values())}
    return summary


def usage_summary(reports):
    batches = [b for r in reports for b in r.get("batches", [])]
    current = [b for b in batches if not b.get("resumed")]
    calls = [call for b in current for call in b.get("calls", [])]
    tokens = Counter()
    for call in calls:
        tokens.update(call.get("tokens") or {})
    def complete_usage(call):
        observed = call.get("tokens") or {}
        return (all(k in observed for k in ("input_tokens", "cached_input_tokens", "output_tokens"))
                and observed["cached_input_tokens"] <= observed["input_tokens"])
    covered = sum(complete_usage(c) for c in calls)
    counters = Counter()
    for batch in current:
        counters.update(batch.get("review_changes", {}).get("records", {}))
    return {"reader": reader_settings(), "resumed_batches": len(batches) - len(current),
            "new_batches": len(current), "verified_batches": sum(b["verify_calls"] > 0 for b in current),
            "completed_calls": len(calls), "calls_with_usage": covered,
            "usage_status": ("no_new_calls" if not calls else "complete" if covered == len(calls) else "partial" if covered else "unavailable"),
            "observed_tokens": dict(tokens) or None, "record_edits": dict(counters),
            "reported_models": sorted({c["reported_model"] for c in calls if c.get("reported_model")}),
            "read_seconds_sum": round(sum(b["read_seconds"] for b in current), 3),
            "verify_seconds_sum": round(sum(b["verify_seconds"] for b in current), 3)}
