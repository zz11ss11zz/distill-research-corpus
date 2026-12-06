"""Evaluate sample-scoped measurements using a project rule table."""
from collections import Counter
from math import isfinite


def numeric(value):
    return type(value) in (int, float) and isfinite(value)


def matches(value, spec):
    if "one_of" in spec:
        return any(type(value) is type(x) and value == x for x in spec["one_of"])
    if not numeric(value):
        return False
    return all({"min": value >= bound, "max": value <= bound, "gt": value > bound,
                "lt": value < bound}[op] for op, bound in spec.items())


def judge(row, test):
    if row["pending"]:
        return "insufficient_evidence", row["pending"]
    if row.get("acquisition") == "digitized_from_figure":
        return "insufficient_evidence", ["threshold_needs_original_precision"]
    missing, different = [], []
    for key, spec in test.get("conditions", {}).items():
        value = row["conditions"].get(key)
        if value is None:
            missing.append(key)
        elif not matches(value, spec):
            different.append(key)
    if row["unit"] != test["unit"]:
        different.append("unit")
    if different:
        return "condition_mismatch", different + missing
    if missing:
        return "insufficient_evidence", missing
    if not numeric(row["value"]) and "one_of" not in test["limit"]:
        return "insufficient_evidence", ["numeric_value"]
    return ("meets" if matches(row["value"], test["limit"]) else "does_not_meet"), []


def component(rows, test):
    decisions = []
    for row in rows:
        if row["property"] == test["property"]:
            status, reasons = judge(row, test)
            decisions.append({"evidence_id": row["evidence_id"], "status": status, "reasons": reasons})
    states = {d["status"] for d in decisions}
    qualified = states & {"meets", "does_not_meet"}
    conflict = len(qualified) == 2
    if conflict:
        status = "insufficient_evidence"
    elif qualified:
        status = qualified.pop()
    elif states == {"condition_mismatch"}:
        status = "condition_mismatch"
    else:
        status = "insufficient_evidence"
    return {"property": test["property"], "status": status, "conflicting_results": conflict,
            "evidence": decisions}


def evaluate(rows, rules):
    results = []
    for rule in rules:
        parts = [component(rows, test) for test in rule["tests"]]
        states = {p["status"] for p in parts}
        if "does_not_meet" in states:
            status = "does_not_meet"
        elif states == {"meets"}:
            status = "meets"
        elif "insufficient_evidence" in states:
            status = "insufficient_evidence"
        else:
            status = "condition_mismatch"
        results.append({"criterion": rule["id"], "group": rule["group"], "status": status, "parts": parts})
    return {"criteria": results, "counts": {g: dict(Counter(r["status"] for r in results if r["group"] == g))
                                           for g in ("hard", "bonus")}}
