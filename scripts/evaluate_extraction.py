"""Compare extracted measurements to an independently reviewed reference, offline."""
import argparse
from collections import Counter
import json
from math import isfinite
from pathlib import Path
import re


def identity(row):
    return row["source_sha256"].lower(), row["property"]


def observation_matches(expected, actual):
    # Reference fields select the scientific qualifiers to compare. Preserve case,
    # ranges, units and operators. No implicit rounding or conversion.
    return all(actual.get(k) == v for k, v in expected.items()
               if k not in {"source_sha256", "property", "conditions"}) and all(
        actual["conditions"].get(k) == v for k, v in expected["conditions"].items())


def evaluate(result, reference, prices=None):
    if result["status"] != "complete":
        raise ValueError("A complete experimental result is required")
    covered = {identity(row) for row in result["coverage"]}
    exhaustive = {identity(row) for row in reference.get("exhaustive", [])}
    expected = reference["records"]
    if not isinstance(expected, list) or not expected:
        raise ValueError("Provide at least one independently reviewed observation")
    required = {"source_sha256", "property", "sample", "page", "value", "unit", "result_kind", "conditions"}
    for row in expected:
        if (not required <= row.keys() or not isinstance(row["conditions"], dict)
                or not re.fullmatch(r"[a-fA-F0-9]{64}", row["source_sha256"])):
            raise ValueError("Incomplete reference measurement")
    scope = exhaustive | {identity(row) for row in expected}
    if not scope <= covered:
        raise ValueError("References include sources or properties absent from the run")
    actual = result["records"]
    available = {i for i, row in enumerate(actual) if identity(row) in scope}
    matches = {}
    # Find a one-to-one assignment, including duplicate values and overlapping
    # sets of required conditions. Each observation can satisfy at most one row.
    candidates = [[i for i in sorted(available) if identity(actual[i]) == identity(row)
                   and observation_matches(row, actual[i])] for row in expected]

    def assign(index, visited):
        for i in candidates[index]:
            if i in visited:
                continue
            visited.add(i)
            if i not in matches or assign(matches[i], visited):
                matches[i] = index
                return True
        return False

    for index in range(len(expected)):
        assign(index, set())
    unmatched = sorted(set(range(len(expected))) - set(matches.values()))
    remaining = sorted(available - matches.keys())
    possible_mispairs = []
    for index in unmatched:
        row = expected[index]
        for i in remaining:
            other = actual[i]
            if identity(other) == identity(row) and other["page"] == row["page"] and (
                    other["sample"] == row["sample"] or other["value"] == row["value"]):
                possible_mispairs.append({"reference_index": index, "result_index": i})
    extras = [i for i in remaining if identity(actual[i]) in exhaustive]
    complete_count = sum(identity(actual[i]) in exhaustive for i in matches)
    comparable = sum(actual[i]["comparison_status"] in {"conditions_present", "auto_verified", "human_verified"} for i in matches)
    summary = result["summary"]
    elapsed = summary.get("reading_seconds")
    fresh = not summary.get("sources_reused") and not summary.get("review", {}).get("resumed_batches")
    score = {"references": len(expected), "matched": len(matches), "recall": len(matches) / len(expected),
             "matched_conditions_present": comparable, "missing_reference_indexes": unmatched,
             "possible_mispairs": possible_mispairs, "unexpected_result_indexes": extras,
             "precision_exhaustive_only": complete_count / (complete_count + len(extras))
             if complete_count + len(extras) else None,
             "matched_conditions_present_per_reader_hour": 3600 * comparable / elapsed if fresh and elapsed else None}
    if prices is not None:
        stats = summary["review"]
        tokens = stats["observed_tokens"]
        if not all(isinstance(prices.get(k), (int, float)) and isfinite(prices[k]) and prices[k] >= 0
                   for k in ("input", "cached_input", "output")):
            raise ValueError("Supply nonnegative per-million rates for input, cached_input and output")
        cost = None
        if (tokens and stats["completed_calls"] == stats["calls_with_usage"]
                and all(k in tokens for k in ("input_tokens", "cached_input_tokens", "output_tokens"))):
            cost = ((tokens["input_tokens"] - tokens["cached_input_tokens"]) * prices["input"]
                    + tokens["cached_input_tokens"] * prices["cached_input"]
                    + tokens["output_tokens"] * prices["output"]) / 1_000_000
        score.update(estimated_completed_call_cost=cost,
                     estimated_cost_per_matched_conditions_present=cost / comparable
                     if cost is not None and comparable and fresh else None)
    return score


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("--rates", type=Path, help="JSON object with rates per million tokens")
    args = parser.parse_args()
    def load(path):
        return json.loads(path.read_text(encoding="utf-8-sig"))
    print(json.dumps(evaluate(load(args.result), load(args.reference), load(args.rates) if args.rates else None),
                     ensure_ascii=False, indent=2))
