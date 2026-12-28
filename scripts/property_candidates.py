"""Build a project-defined property review index without assuming sample identity."""
import re
from collections import defaultdict
from sofc_scoped_observations import scoped_candidate


def build_property_candidates(facts, documents, catalog, measurements=()):
    reviews = defaultdict(list)
    for row in measurements:
        if row.get("property"):
            reviews[row["fact_id"], row["property"]].append(row)
    docs = {doc["source_id"]: doc for doc in documents}
    patterns = {name: re.compile(pattern, re.I) for name, pattern in catalog["fields"].items()}
    targets = catalog["targets"]
    matchers = {name: re.compile(target["match"], re.I) for name, target in targets.items()}
    material = re.compile(catalog["material"])
    records = []
    for fact in facts:
        quote = fact["evidence_text"]
        for name, matcher in matchers.items():
            linked = reviews[fact["fact_id"], name]
            if not linked and not matcher.search(quote):
                continue
            target = targets[name]
            if not linked and target.get("require_scoped_result") and not scoped_candidate(name, quote):
                continue
            search_text = quote.replace("/C176C", "°C").replace("cm /C02", "cm−2")
            samples = list(dict.fromkeys(m.group() for m in material.finditer(search_text)))
            fields = {key: [m.group() for m in patterns[key].finditer(search_text)]
                      for key in [*target["conditions"], target["result"]]}
            gaps = [key for key, hits in fields.items() if not hits]
            if len(samples) != 1:
                gaps.append("sample_identity")
            candidate = {
                "fact_id": fact["fact_id"], "property": name, "material_candidates": samples,
                "test_conditions": {k: fields[k] for k in target["conditions"]},
                "result_candidates": fields[target["result"]], "missing_or_ambiguous": gaps,
                "source": {"source_id": fact["source_id"], "path": docs[fact["source_id"]]["path"],
                           "page": fact["page"], "quote": quote},
                "status": "missing_context" if gaps else "sample_pairing_unconfirmed", "review_reason": "missing_context" if gaps else "confirm_sample_value_pairing",
            }
            if linked:
                candidate["measurement_links"] = []
                for review in linked:
                    pairing = review["pairing"]
                    conditions = pairing["conditions"]
                    candidate["measurement_links"].append({
                        "measurement_id": review["measurement_id"],
                        "canonical_measurement_id": review.get("canonical_measurement_id", review["measurement_id"]),
                        "pairing": pairing, "result": review["steps"][-1],
                        "missing_reviewed_conditions": [field for field in target["conditions"]
                                                       if field not in {c["field"] for c in conditions}],
                    })
            records.append(candidate)
    return {"schema_version": 1, "records": records}
