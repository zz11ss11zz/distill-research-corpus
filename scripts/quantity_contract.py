"""Check the measured quantity and its unit against a project-owned property contract."""
import re
import unicodedata

from preparation_scope import source_quote_matches, typeset


def normalized_unit(value):
    unit = unicodedata.normalize("NFKC", value.strip())
    unit = unit.replace("−", "-").replace("μ", "u").replace("µ", "u").replace("Ω", "Ω")
    unit = re.sub(r"\bohms?\b", "Ω", unit, flags=re.I)
    return re.sub(r"[\s·⋅.*^(){}]", "", unit)


LENGTH = r"(?:[fpnumcdk]?m|Å)"
OHM = r"(?:[pnumkMG]?Ω)"
TIME = r"(?:[mun]?s|sec|h|min)"
TEMP = r"(?:K|°C)"
UNIT_PATTERNS = {
    "number_density": r"(?:(?:vacancies|sites|ions)?/?(?:cm|m)-3|(?:vacancies|sites|ions|1)/(?:cm|m)3)",
    "molar_concentration": r"(?:[mun]?mol(?:/(?:cm3|m3|L)|(?:cm|m)-3|L-1))",
    "resistance_area": rf"(?:{OHM}{LENGTH}2|{LENGTH}2{OHM})",
    "resistance": OHM,
    "conductivity": rf"(?:[pnumkM]?S(?:/{LENGTH}|{LENGTH}-1)|{OHM}-1{LENGTH}-1|1/{OHM}{LENGTH})",
    "power_per_area": rf"[pnumkM]?W(?:/{LENGTH}2|{LENGTH}-2)",
    "velocity": rf"{LENGTH}(?:/{TIME}|{TIME}-1)",
    "diffusivity": rf"{LENGTH}2(?:/{TIME}|{TIME}-1)",
    "inverse_temperature": rf"(?:ppm|%|(?:[x×]?10[+-]?\d+))?(?:1/{TEMP}|/{TEMP}|{TEMP}-1)",
    "ratio": r"(?:1|dimensionless|unitless|fraction|ratio|fold|%|(?:vol|wt|area|volume|mass)%|percent|ppm)",
    "relative_rate": rf"(?:%|ppm)(?:/{TIME}|{TIME}-1)",
    "temperature": TEMP,
    "time": TIME,
    "cycles": r"(?:cycles?|cyclecount)",
    "length": LENGTH,
    "energy": r"(?:[pnumkM]?(?:J|eV))(?:/mol|mol-1)?",
    "inverse_length": rf"(?:1/{LENGTH}|{LENGTH}-1)",
}


def validate_contract(contract):
    if not isinstance(contract, dict):
        raise ValueError("measurement_contract must be an object")
    quantities = contract.get("quantity_ids")
    if (not isinstance(quantities, list) or not quantities or
            any(not isinstance(q, str) or not q.strip() or q in {"unresolved", "other"} for q in quantities)):
        raise ValueError("measurement_contract.quantity_ids requires distinct target quantity names")
    if len(set(quantities)) != len(quantities):
        raise ValueError("Duplicate target quantity name")
    dimensions = contract.get("numeric_dimensions")
    if not isinstance(dimensions, dict) or set(dimensions) != set(quantities):
        raise ValueError("numeric_dimensions must map each target quantity to its accepted dimensions")
    for units in dimensions.values():
        if not isinstance(units, list) or any(
            not isinstance(u, str) or (u not in UNIT_PATTERNS and not (u.startswith("unit:") and u[5:].strip()))
            for u in units
        ):
            raise ValueError("Use a recognized dimension name or unit:<literal> in numeric_dimensions")
    evidence = contract.get("evidence_types")
    if evidence is not None and (not isinstance(evidence, list) or not evidence or
            not all(k in ("direct_observation", "direct_measurement", "derived_from_measured_data") for k in evidence)):
        raise ValueError("evidence_types must list allowed experimental evidence types")
    relations = contract.get("quantity_relations", {})
    if not isinstance(relations, dict) or not set(relations).issubset(quantities):
        raise ValueError("quantity_relations requires configured measured quantities")
    for rule in relations.values():
        if (not isinstance(rule, dict) or not isinstance(rule.get("operation"), str) or not rule["operation"] or
                not isinstance(rule.get("operand_quantities"), list) or not rule["operand_quantities"] or
                not all(q in quantities for q in rule["operand_quantities"])):
            raise ValueError("A quantity relation needs an operation and target operand quantities")
    if "excluded_quantity_label_pattern" in contract:
        pattern = contract["excluded_quantity_label_pattern"]
        if not isinstance(pattern, str) or not pattern.strip():
            raise ValueError("excluded_quantity_label_pattern must be a nonempty regex")
        re.compile(pattern, re.I)
    if "required_exposure" in contract and contract["required_exposure"] != "thermal":
        raise ValueError("Unknown measurement_contract.required_exposure")


def anchored(loc, pages):
    return (isinstance(loc, dict) and type(loc.get("page")) is int and loc["page"] in pages and
            isinstance(loc.get("text"), str) and bool(loc["text"].strip()))


def relation_proven(relation, requirement, pages):
    if not isinstance(relation, dict) or relation.get("operation") != requirement["operation"]:
        return False
    operands = relation.get("operands")
    if not isinstance(operands, list) or len(operands) != 2:
        return False
    identities = set()
    for operand in operands:
        if (not anchored(operand, pages) or operand.get("quantity_id") not in requirement["operand_quantities"] or
                not isinstance(operand.get("identity"), str) or not operand["identity"].strip()):
            return False
        identities.add(" ".join(operand["identity"].casefold().split()))
    return len(identities) == 2


THERMAL_PROTOCOL = re.compile(
    r"\b(?:therm(?:al|o)[- ]?(?:cycl\w*|shock\w*|aging|ageing|exposure)|isothermal(?:ly)?|anneal\w*|"
    r"(?:heat|thermal|high[- ]temperature)[- ]treat\w*|(?:heating|cooling)(?:[- /]+(?:and|or)?[- /]*"
    r"(?:cooling|heating|ramp|stage))?|temperature[- ](?:sweep|ramp|cycl)\w*|"
    r"variable[- ]temperature|temperature[- ](?:resolved|dependent)\s+(?:xrd|diffraction)|dilatometry|"
    r"(?:heated|held|maintained|treated|aged|exposed)\s+(?:isothermally\s+)?at\s+(?:\d+(?:\.\d+)?|high temperature)|"
    r"(?:after|during|following)\s+(?:(?:the|an?|specified|isothermal|prolonged|oxygen|argon|air)\s+)*hold)\b"
    r"|热循环|热冲击|等温(?:保持|老化)|升温|降温|退火|恒温老化", re.I)
ELAPSED = re.compile(r"\d\s*(?:hours?|hrs?|h|minutes?|min|days?|cycles?)\b|\d\s*(?:小时|分钟|个循环)", re.I)
TEMPERATURE = re.compile(r"\d\s*(?:[°◦]\s*[CF]|K)\b|\d\s*(?:℃|摄氏度)")
EXPOSURE = re.compile(r"\b(?:expos\w*|treat\w*|hold|aging|ageing|aged|endurance|durability|"
                      r"operat(?:ed|ion)|long[- ]term)\b|暴露|老化|保温", re.I)
RESPONSE = re.compile(r"\b(?:surviv\w*|persist\w*|revert\w*|remain\w*|retain\w*|recover\w*|"
                      r"degrad\w*|chang\w*|transition\w*|transform\w*|decompos\w*|phase|peaks?|"
                      r"oxid\w*|crack\w*|delaminat\w*|fractur\w*|resistan\w*|intact|loss|power|activity)\b"
                      r"|保持|变化|相变|衰减|脱层|开裂", re.I)
INTERPRETATION = re.compile(r"(?:,\s*|(?<=\.)\s+)(?:suggest(?:ing|s)?|indicat(?:ing|es)|"
                            r"imply(?:ing|ies)|probably|possibly|which (?:may|might))\b", re.I)


def thermal_protocol(text):
    # Negation of the protocol differs from a negative outcome after an actual test.
    text = re.sub(r"\b(?:no|without|not subjected to|absence of)\s+(?:(?:dedicated|any|additional|a)\s+)*"
                  r"(?:thermal (?:cycl\w*|shock|exposure)|isothermal (?:hold|ag[ei]ing)|heat treatment|annealing)\b",
                  "", text, flags=re.I)
    return bool(THERMAL_PROTOCOL.search(text) or
                (EXPOSURE.search(text) and TEMPERATURE.search(text) and ELAPSED.search(text)))


RESPONSE_FAMILIES = [
    r"\b(?:phases?|perovskites?|diffraction|xrd|rocksalt|crystal\w*|transition)\b|相变|衍射",
    r"\b(?:cracks?|intact|delaminat\w*|morpholog\w*|cross[- ]section|microscop\w*|SEM|TEM|coating)\b|开裂|脱层|界面",
    r"\b(?:resistance|impedance|conductivity|polarization|power|activity|performance|capacit\w*)\b|阻抗|电导|功率",
]


def same_sample(sample, passage):
    specimen = typeset(sample, True)
    text = typeset(passage, True)
    compact = lambda s: re.sub(r"\s+", "", s)
    if compact(specimen) and compact(specimen).casefold() in compact(text).casefold():
        return True
    # Literal formula/alias, or a formula series explicitly printed with variable
    # stoichiometry. Merely sharing a substrate, gas, temperature or element fails.
    for name in re.findall(r"[A-Za-z][A-Za-z0-9+δ.−-]*", specimen):
        if (len(name) >= 3 and (any(ch.isdigit() for ch in name) or name.isupper()) and
                name not in {"SEM", "TEM", "XRD", "EIS"} and name in compact(text)):
            return True
        elements = re.findall(r"[A-Z][a-z]?", name)
        if len(set(elements)) >= 3 and any(ch.isdigit() for ch in name):
            family = r"[\d.xyzδ+−-]*".join(map(re.escape, elements))
            if any(re.search(r"[xyz]", m.group()) for m in re.finditer(family, compact(text))):
                return True
    return False


def comparable_exposure_conditions(conditions, window):
    # For a paraphrased series assignment, require the cited thermal setpoint and
    # hold time as independent anchors in addition to composition and response.
    temperature = conditions.get("temperature_C")
    duration = conditions.get("duration_h")
    if type(temperature) not in (int, float) or type(duration) not in (int, float):
        return False
    return (re.search(rf"(?<![\d.]){re.escape(f'{temperature:g}')}\s*°\s*C\b", window, re.I) and
            re.search(rf"(?<![\d.]){re.escape(f'{duration:g}')}\s*(?:h|hr|hours?)\b", window, re.I))


def original_exposure(row, result, sites, source_pages):
    split = r"(?<!Fig\.)(?<!fig\.)(?<=[.!?;。；])\s+"
    page = [s for s in re.split(split, (source_pages or {}).get(row["page"]) or "") if s.strip()]
    anchors = [e["text"] for e in (row.get("measurement_evidence"), row.get("quantity_evidence"))
               if isinstance(e, dict) and e.get("page") == row["page"] and isinstance(e.get("text"), str)]
    exact = [clause for s in page for clause in re.split(r"\b(?:whereas|while|however)\b", s, flags=re.I)
             if any(source_quote_matches(a, clause) for a in anchors)]
    families = [p for p in RESPONSE_FAMILIES if re.search(p, result, re.I)]
    if any(thermal_protocol(typeset(s, True)) and any(re.search(p, s, re.I) for p in families) for s in exact):
        return True
    # An explicitly cited separate methods page must name the same tested subject.
    site = row.get("exposure_evidence")
    if site in sites:
        for s in re.split(split, (source_pages or {}).get(site["page"]) or ""):
            if source_quote_matches(site["text"], s) and thermal_protocol(typeset(s, True)) and same_sample(row["sample"], s):
                return True
    if exact:
        # A localized snapshot cannot borrow another object's experiment elsewhere on its page.
        return False
    for i, event in enumerate(page):
        event_text = typeset(event, True)
        if not thermal_protocol(event_text) or not same_sample(row.get("sample", ""), event_text):
            continue
        window = typeset(" ".join(page[i:i+3]), True)
        if (comparable_exposure_conditions(row["conditions"], window) and
                any(re.search(p, window, re.I) for p in families)):
            return True
    return False


def check_thermal_exposure(row, pages, source_pages):
    sites = [row.get("quantity_evidence"), row.get("measurement_evidence"), row.get("exposure_evidence")]
    sites += [e for e in row.get("evidence", []) if isinstance(e, dict)]
    sites = [s for s in sites if anchored(s, pages)]
    # A preparation heat treatment is not a stability test on the measured specimen.
    primary = [s["text"] for s in sites if s["page"] == row["page"] or s == row.get("exposure_evidence")]
    result = typeset(" ".join([str(row["value"]), str(row["conditions"].get("method", "")), *primary]), True)
    c = row["conditions"]
    scoped_hold = (any(c.get(k) is not None for k in ("temperature_C", "temperature_K", "temperature_interval_C",
                   "temperature_interval_K")) and any(isinstance(c.get(k), (int, float)) and c[k] > 0
                   for k in ("duration_h", "duration_s", "duration_min", "exposure_time_h")))
    attributable = thermal_protocol(result) or (scoped_hold and EXPOSURE.search(result))
    if attributable and RESPONSE.search(result) and original_exposure(row, result, sites, source_pages):
        return True
    observation = row.get("quantity_evidence")
    review = {"observation_evidence": observation}
    if anchored(observation, pages):
        text = (source_pages or {}).get(observation["page"]) or ""
        for sentence in re.split(r"(?<=[.!?;。；])\s+", text):
            if source_quote_matches(observation["text"], sentence):
                clauses = INTERPRETATION.split(sentence, maxsplit=1)
                review["source_sentence"] = {"page": observation["page"], "text": sentence.strip()}
                if len(clauses) == 2:
                    match = INTERPRETATION.search(sentence)
                    review["author_interpretation"] = {"page": observation["page"], "evidence_type": "author_inference",
                                                       "text": sentence[match.start():].lstrip(", ").strip()}
                break
    row["thermal_exposure_review"] = review
    return False


def quantity_decision(row, contract, pages, *, source_pages=None):
    """Return a decision with an auditable reason and never reinterpret the source value."""
    quantity = row.get("measured_quantity")
    loc = row.get("quantity_evidence")
    located = anchored(loc, pages)
    identified = isinstance(quantity, str) and quantity in contract["quantity_ids"]
    if quantity == "other" and located:
        return "excluded_scope", ["non_target_measurand"]
    allowed_evidence = contract.get("evidence_types")
    if allowed_evidence and row.get("evidence_type") in {"direct_observation", "direct_measurement",
            "derived_from_measured_data"} and row["evidence_type"] not in allowed_evidence:
        return "excluded_scope", ["non_target_evidence_type"]
    relation_rule = contract.get("quantity_relations", {}).get(quantity) if identified else None
    has_relation = not relation_rule or relation_proven(row.get("quantity_relation"), relation_rule, pages)
    # Only the declared physical quantity and its own evidence are relevant here.
    # Other fields can legitimately mention parameters fitted from this same test.
    excluded_label = contract.get("excluded_quantity_label_pattern")
    if excluded_label and located:
        label = row["conditions"].get("quantity")
        if isinstance(label, str) and re.search(excluded_label, label, re.I):
            return "excluded_scope", ["non_target_measurand"]
        if relation_rule and re.search(excluded_label, loc["text"], re.I):
            if has_relation:
                return "pending_scope", ["conflicting_quantity_evidence"]
            return "excluded_scope", ["non_target_measurand"]
    if row["result_kind"] != "qualitative":
        allowed = contract["numeric_dimensions"]
        options = allowed[quantity] if identified else [unit for units in allowed.values() for unit in units]
        if not options:
            return "excluded_scope", ["non_target_quantitative_result"]
        unit = normalized_unit(row["unit"]) if isinstance(row.get("unit"), str) else ""
        recognized = {name for name, pattern in UNIT_PATTERNS.items() if re.fullmatch(pattern, unit)}
        literal_match = any(option.startswith("unit:") and normalized_unit(option[5:]) == unit for option in options)
        if not literal_match and not recognized.intersection(options):
            if recognized:
                return "excluded_scope", ["incompatible_quantity_dimension"]
            return "pending_scope", ["unresolved_quantity_unit"]
    if not located or not identified or not has_relation:
        reasons = []
        if not identified:
            reasons.append("measured_quantity")
        if not located:
            reasons.append("quantity_evidence")
        if not has_relation:
            reasons.append("quantity_relation")
        return "pending_scope", reasons
    if contract.get("required_exposure") == "thermal" and not check_thermal_exposure(row, pages, source_pages):
        return "pending_scope", ["thermal_exposure_not_established"]
    return "records", []
