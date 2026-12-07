"""Check the measured quantity and its unit against a project-owned property contract."""
import re
import unicodedata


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


def quantity_decision(row, contract, pages):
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
    return "records", []
