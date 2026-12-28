"""Bind explicitly unit-bearing operating points to a named cathode."""
import re

from sofc_composition_results import CITATION, FORMULA, GAS, statements
from sofc_scoped_observations import AREA_UNIT, NUMBER


RESULTS = {
    "Rp": (r"\bRp\b|polari[sz]ation resistance", AREA_UNIT, "Ω·cm²"),
    "ASR": (r"\bASR\b|area[- ]specific resistance", AREA_UNIT, "Ω·cm²"),
    "peak_power_density": (r"\bPmax\b|(?:peak|maximum) power densit(?:y|ies)", r"(?:m?W)\s*(?:cm\s*[−-]2|/\s*cm2)", None),
}
ROLE = r"(?:cathode|electrode)"
MIXED = re.compile(r"\b(?:mixture|composite|interlayer|infiltrat\w*|modified|coated|predicted|simulation|modelled)\b", re.I)
DEGREES = r"\s*[°◦]\s*C\b"


def extract_point_series(doc, pages):
    found = {}
    for statement in statements(pages):
        # End the assertion at a relative comparison, before a benchmark can
        # contribute its sample, temperature or value.
        text = re.split(r",\s*which (?:are|is|was|were) (?:lower|higher|larger|smaller)", statement.text, flags=re.I)[0]
        if CITATION.search(text) or MIXED.search(text) or re.search(r"\b(?:respectively|versus|compared|between|ranged|calculated)\b", text, re.I):
            continue
        samples = []
        for formula in FORMULA.finditer(text):
            if re.match(r"\s+" + ROLE + r"\b", text[formula.end():], re.I):
                samples.append("".join(formula[0].split()))
        if len(set(samples)) != 1 or re.search(r"[xyz]", samples[0]):
            continue
        hits = [(prop, unit_pattern, canonical_unit) for prop, (marker, unit_pattern, canonical_unit) in RESULTS.items()
                if re.search(marker, text, re.I)]
        if len(hits) != 1:
            continue
        prop, units, canonical = hits[0]
        number = rf"(?<![\w.−-])(?P<value>{NUMBER})\s*(?P<unit>{units})"
        # Every scalar must carry its own temperature. Ignore a sequence with
        # stray temperatures or orphan values rather than guessing the order.
        points = list(re.finditer(number + rf"\s+at\s+(?P<temp>{NUMBER})" + DEGREES, text, re.I))
        if not points or len(points) != len(re.findall(number, text, re.I)) or len(points) != len(re.findall(NUMBER + DEGREES, text)):
            continue
        if len(list(FORMULA.finditer(text))) != 1:
            continue
        for point in points:
            prefix = text[:point.start()].rstrip()
            if re.search(r"(?:greater than|less than|above|below|at least|[<>–−-])$", prefix, re.I):
                continue
            temperature = float(point["temp"])
            unit = canonical or ("mW/cm²" if point["unit"].startswith("m") else "W/cm²")
            conditions = {"temperature_C": temperature}
            if prop != "peak_power_density":
                conditions["normalization"] = "as_reported"
            gases = set(GAS.findall(text))
            if len(gases) == 1:
                conditions["atmosphere"] = gases.pop().lower()
            value = float(point["value"])
            key = (prop, samples[0], temperature, value, unit, tuple(sorted(conditions.items())))
            row = found.setdefault(key, {
                "property": prop, "sample": samples[0], "value": value, "unit": unit, "conditions": conditions,
                "page": statement.page, "path": doc["path"], "source_sha256": doc["sha256"],
                "source_locations": [], "evidence": [], "comparability_status": "comparison_not_assessed",
            })
            row["approximate"] = row.get("approximate", False) or bool(re.search(r"(?:[∼≈~]|about|approximately)$", prefix, re.I))
            row["source_locations"].append(statement.location())
            row["evidence"].append(statement.original)
    return list(found.values())
