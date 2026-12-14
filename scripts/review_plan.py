"""Route ambiguous observations to a page-scoped second pass."""
from copy import deepcopy
from collections import Counter
import re

from preparation_scope import source_quote_matches

FIGURE = re.compile(r"\b(?:fig(?:ure)?\.?|table)\s*\d|[图表]\s*\d", re.I)
PROCESS = re.compile(r"\b(?:synthesi[sz]ed|calcined|sintered|screen.printed|annealed|ball.milled)\b|制备|煅烧|烧结", re.I)


def make_plan(result, text_pages, targets, scope, sha, first, last):
    from experimental_batch import classify

    doc = {"pages": text_pages, "category": "paper", "sha256": sha, "source_id": sha, "path": "source.pdf"}
    groups = classify(deepcopy(result), doc, targets, scope)
    pages = {p["page"]: p["text"] for p in text_pages if first <= p["page"] <= last}
    flags, images, properties = set(), set(), set()
    for page, text in pages.items():
        if len(text.strip()) < 80:
            # Missing text gives no basis for ruling out a visual-only measurement.
            return {"flags": ["unreadable_text"], "full": True}
        if PROCESS.search(text) and not any(s["page"] == page for s in result.get("preparation_steps", [])):
            images.add(page)
            flags.add("possible_preparation_omission")
    for entry in result["coverage"]:
        prop = entry["property"]
        pattern = targets[prop].get("match")
        cues = {p for p, t in pages.items() if not pattern or re.search(pattern, t, re.I | re.S)}
        if entry["status"] in {"unresolved", "figure_only"}:
            flags.add("uncertain_coverage")
            properties.add(prop)
            images.update(cues or pages)
        elif entry["status"] == "not_reported" and cues:
            flags.add("possible_omission")
            properties.add(prop)
            images.update(cues)
        visual = {p for p in cues if FIGURE.search(pages[p])}
        if visual:
            flags.add("visual_evidence")
            images.update(visual)
            properties.add(prop)
    rows = result["records"]
    counts = Counter(r["property"] for r in rows)
    if len({r["sample"] for r in rows}) > 1:
        flags.add("multiple_samples")
        properties.update(counts)
    field_checks = {}
    for group in ("records", "pending_scope", "excluded_scope"):
        for row in groups[group]:
            risks = set()
            if group != "records":
                risks.add("attribution")
            if row["comparison_status"] != "conditions_present":
                risks.add("missing_conditions")
                if row.get("review_reasons"):
                    risks.add("source_grounding_or_review")
            if counts[row["property"]] > 1 or row["result_kind"] != "scalar" or row.get("evidence_type") != "direct_measurement":
                risks.add("complex_measurement")
            for loc in row["evidence"]:
                if loc["page"] != row["page"] or not source_quote_matches(loc["text"], pages.get(row["page"])):
                    risks.add("cross_page_or_unmatched")
                    if loc["page"] in pages:
                        images.add(loc["page"])
            if risks:
                fields = field_checks.setdefault(row["property"], set())
                fields.update(row["missing_conditions"])
                fields.update(row["review_reasons"])
                fields.update(row["scope_reasons"])
                flags.update(risks)
                properties.add(row["property"])
    for group in ("preparation_steps", "test_preparation_steps", "pending_preparation_steps"):
        for step in groups[group]:
            if step["status"] == "needs_review" or len(result.get("preparation_steps", [])) > 1:
                flags.add("preparation")
                images.add(step["page"])
    selected = [i for i, r in enumerate(rows) if r["property"] in properties]
    images.update(rows[i]["page"] for i in selected)
    return {"flags": sorted(flags), "full": False, "pages": sorted(images),
            "records": selected, "properties": sorted(properties),
            "check_fields": {key: sorted(values) for key, values in field_checks.items() if values},
            "preparation_steps": [i for i, s in enumerate(result.get("preparation_steps", [])) if s["page"] in images]}


def apply_review(draft, plan, response):
    """Apply only explicitly addressed changes. A malformed review triggers full review."""
    if not isinstance(response, dict) or set(response) != {"changes", "additions", "checked_pages"}:
        raise ValueError("Invalid review envelope")
    if (not isinstance(response["checked_pages"], list)
            or any(type(p) is not int for p in response["checked_pages"])
            or sorted(response["checked_pages"]) != plan["pages"]):
        raise ValueError("Incomplete review pages")
    result = deepcopy(draft)
    allowed = {"records": set(plan["records"]), "preparation_steps": set(plan["preparation_steps"]),
               "coverage": {i for i, c in enumerate(draft["coverage"]) if c["property"] in plan["properties"]}}
    if not all(isinstance(response[key], list) for key in ("changes", "additions")):
        raise ValueError("Expected review lists")
    removed = []
    for change in response["changes"]:
        group, index = change["group"], change["index"]
        if type(index) is not int or index not in allowed[group]:
            raise ValueError("Out-of-scope or repeated review edit")
        allowed[group].remove(index)
        fields = change["fields"]
        if fields is None and group != "coverage":
            removed.append((group, index))
            continue
        if not isinstance(fields, dict) or "source_sha256" in fields or "property" in fields:
            raise ValueError("Review cannot silently change source or property")
        row = result[group][index]
        row.update(fields)
        if group != "coverage" and row["page"] not in plan["pages"]:
            raise ValueError("Unreviewed source page")
    for group, index in sorted(removed, reverse=True):
        result[group].pop(index)
    for item in response["additions"]:
        group, row = item["group"], item["row"]
        if group not in ("records", "preparation_steps") or row["page"] not in plan["pages"]:
            raise ValueError("Invalid review addition")
        result.setdefault(group, []).append(row)
    return result
