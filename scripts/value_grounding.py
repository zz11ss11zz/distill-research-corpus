"""Conservatively check printed measurements against the cited physical page."""
from decimal import Decimal, InvalidOperation
import re

from preparation_scope import source_quote_matches, typeset
from quantity_contract import normalized_unit


NUMBER = re.compile(
    r"(?<![\w.+-])([+-]?\s*(?:\d+(?:\.\d+)?|\.\d+))"
    r"(?:(?:\s*[×x·]\s*10\s*\^?\s*|[eE])([+-]?\s*\d+))?"
)
TEMPERATURE = re.compile(r"\s*(°\s*C|deg(?:rees?)?\.?\s*C|K)(?![\w/-])", re.I)
SERIES = re.compile(r"\b(?:respectively|versus|vs|whereas|while)\b|分别|依次", re.I)
LABEL = re.compile(r"\b(?:(?:[A-Z][a-z]?(?:\d+(?:\.\d+)?)?){2,}|[A-Z][a-z]?\d+|[A-Z])\b")
BOUND = re.compile(r"([<>≤≥]=?|less than|more than|greater than|at least|at most|below|above|over|under)\s*$", re.I)
OPERATORS = {"<": "<", ">": ">", "≤": "<=", "≥": ">=", "<=": "<=", ">=": ">="}
UNIT_SUFFIX = r"(?:[\w/^+-]|\s*[·*/]|\s+(?:[munck]?m|s|h|K)(?:[-^]?\d+)?\b)"


def _normalized(text):
    # NFKC alone would collapse a positive superscript exponent into the mantissa.
    text = re.sub(r"(?<=10)(?=[⁺⁻⁰¹²³⁴⁵⁶⁷⁸⁹])", "^", text)
    text = " ".join(typeset(text, True).split())
    # Preserve standalone signed powers without reading the exponent as a result.
    text = re.sub(r"([×x·])\s+(?=10\^)", r"\1", text)
    return re.sub(r"(?<![×x·\w])\b10\^([+-]?\d+)", r"1e\1", text)


def _parsed(match):
    coefficient, exponent = match.groups()
    return Decimal(coefficient.replace(" ", "") + "e" + (exponent or "0").replace(" ", ""))


def _unit_pattern(unit):
    # Typography may vary. SI prefixes, sign, case and denominator must agree.
    chars = normalized_unit(unit)
    if not chars:
        return None
    separators = r"[\s·.*^]*"
    pieces = [r"[uμ]" if c == "u" else re.escape(c) for c in chars]
    return re.compile(r"\s*" + separators.join(pieces) + r"(?!" + UNIT_SUFFIX + ")")


def _sample_found(sample, text):
    sample = _normalized(sample)
    sample = re.sub(r"\s+(?:cathode|electrode|specimen|sample)$", "", sample, flags=re.I)
    return bool(sample and re.search(r"(?<![\w.-])" + re.escape(sample) + r"(?!\w|\.\d|-\w)", text))


def _other_subject(text, sample):
    # An extra label on either side of the numeric field may mark another
    # specimen or another table column. Keep uncertain cases for inspection.
    labels = set(LABEL.findall(text)) - set(LABEL.findall(sample))
    labels -= {"C", "K", "W", "S", "V", "O2", "N2", "H2", "CO2", "ASR", "EIS", "DC", "AC"}
    return bool(labels or len(re.findall(r"\b(?i:sample|cell|specimen)\s+[A-Z]\b", text)) > 1)


def _check_passage(text, row, expected, unit):
    # A comma can be a decimal mark, thousands separator or list separator.
    # No locale is presumed. Never treat one part of the token as the result.
    if re.search(r"\d,\d", text):
        return ["ambiguous_value_pairing"]
    matches = list(NUMBER.finditer(text))
    numbers = [_parsed(match) for match in matches]
    if any(value not in numbers for value in expected):
        return ["value_grounding"]
    pairs = [i for i, match in enumerate(matches) if unit.match(text, match.end())]
    if not any(numbers[i] in expected for i in pairs):
        return ["unit_grounding"]
    issues = []
    if not _sample_found(row.get("sample") or "", text):
        issues.append("sample_value_pairing")
    # Multiple columns and shared units require a resolved specimen/value mapping.
    # Never accept an arbitrary permutation just because all numbers occur.
    if len(pairs) != 1 or SERIES.search(text) or _other_subject(text, row["sample"]):
        issues.append("ambiguous_value_pairing")
    else:
        index = pairs[0]
        prefix = text[:matches[index].start()]
        if len(expected) == 2:
            if (not index or numbers[index-1:index+1] != expected or
                    not re.fullmatch(r"\s*(?:to|-|~|至)\s*", text[matches[index-1].end():matches[index].start()])):
                issues.append("ambiguous_value_pairing")
        elif numbers[index] != expected[0]:
            issues.append("value_grounding")
        else:
            bound = BOUND.search(prefix)
            if row["result_kind"] == "bound":
                stated = row.get("operator", row["conditions"].get("operator"))
                if (not bound or not isinstance(stated, str) or stated not in OPERATORS
                        or OPERATORS.get(bound[1]) != OPERATORS[stated]):
                    issues.append("bound_grounding")
            elif bound:
                issues.append("bound_grounding")
            if re.search(r"(?<!\w)\d+(?:\.\d+)?(?:\s*[,±~-]|\s+(?:and|or|to)?)\s*$", prefix):
                issues.append("ambiguous_value_pairing")
    temperatures = []
    for match, number in zip(matches, numbers):
        suffix = TEMPERATURE.match(text, match.end())
        if suffix:
            temperatures.append((number, "K" if suffix[1].upper() == "K" else "C"))
    for scale in ("C", "K"):
        value = row["conditions"].get("temperature_" + scale)
        interval = row["conditions"].get("temperature_interval_" + scale)
        if interval is not None:
            issues.append("temperature_grounding")
        elif value is not None and temperatures != [(Decimal(str(value)), scale)]:
            issues.append("temperature_grounding")
    generic = row["conditions"].get("temperature")
    if generic is not None:
        source_temp = re.fullmatch(r"([+-]?\d+(?:\.\d+)?)\s*(?:°|deg(?:rees?)?\.?)?\s*([CK])",
                                   _normalized(str(generic)))
        if not source_temp or temperatures != [(Decimal(source_temp[1]), source_temp[2])]:
            issues.append("temperature_grounding")
    return issues


def grounding_issues(row, source_pages):
    """Return reasons to review a numeric claim. Never infer or rewrite values."""
    kind = row.get("result_kind")
    if kind == "qualitative":
        value = str(row["value"]).strip()
        for loc in row["evidence"]:
            if isinstance(loc, str):
                loc = {"page": row["page"], "text": loc}
            text = loc["text"]
            if (loc["page"] == row["page"] and value and re.search(r"(?<!\w)" + re.escape(value) + r"(?!\w)", text)
                    and _sample_found(row["sample"], _normalized(text))
                    and not _other_subject(_normalized(text), row["sample"])
                    and not re.search(r"\b(?:not|never|no|without)\b|未|不", text, re.I)
                    and source_quote_matches(text, source_pages.get(row["page"], ""))):
                return []
        return ["qualitative_grounding"]
    values = row.get("value")
    if kind in {"scalar", "bound"}:
        values = [values]
    elif kind != "interval" or not isinstance(values, list) or len(values) != 2:
        return ["ambiguous_value_pairing"]
    if not all(type(value) in (int, float) for value in values):
        return ["value_grounding"]
    expected = [Decimal(str(value)) for value in values]
    unit = row.get("unit")
    pattern = _unit_pattern(unit) if isinstance(unit, str) else None
    if not pattern:
        return ["unit_grounding"]
    page = row["page"]
    source = source_pages.get(page)
    if not source:
        return ["source_value_anchor"]
    sites = [row.get("value_evidence"), row.get("measurement_evidence"),
             row.get("quantity_evidence"), *row.get("evidence", [])]
    quotes = []
    for site in sites:
        if isinstance(site, dict) and site.get("page") == page:
            site = site.get("text")
        if isinstance(site, str) and site not in quotes and NUMBER.search(site) and source_quote_matches(site, source):
            quotes.append(site)
    if not quotes:
        return ["source_value_anchor"]
    findings = []
    for quote in quotes:
        passage = _normalized(quote)
        # A quote clipped immediately before a denominator can still match
        # the page verbatim while changing the unit's physical dimension.
        if re.search(r"[\w%Ω]$", passage) and re.search(re.escape(passage) + UNIT_SUFFIX, _normalized(source)):
            findings.append(["unit_grounding"])
            continue
        try:
            issues = _check_passage(passage, row, expected, pattern)
        except InvalidOperation:
            issues = ["value_grounding"]
        gas = next((row["conditions"][k] for k in ("atmosphere", "test_atmosphere", "gas")
                    if k in row["conditions"]), None)
        if isinstance(gas, str) and "atmosphere" not in row.get("missing_conditions", []):
            if not re.search(r"(?<!\w)" + re.escape(_normalized(gas)) + r"(?!\w)", passage, re.I):
                issues.append("atmosphere_grounding")
        if not issues:
            return []
        findings.append(issues)
    return min(findings, key=lambda items: ("value_grounding" in items, "unit_grounding" in items, len(items)))
