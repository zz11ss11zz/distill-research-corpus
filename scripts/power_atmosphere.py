"""Verify a cell-power gas assignment against the original physical page text."""
import re
import unicodedata


POWER = r"(?:\bpower (?:densit(?:y|ies)|curves?|output)|\bcurrent[-– ](?:voltage|power)|\bpolari[sz]ation curves?|\bi\s*[-–−e]\s*[vp]\b|\bfuel[- ]cell (?:test(?:s|ing)?|measurements?)\b|功率密度|伏安曲线)"
IMPEDANCE = r"\b(?:eis|impedance|nyquist|frequency response)\b|阻抗"
SHARED = r"\b(?:all|both|every|throughout (?:all|the))\s+(?:(?:single|full|fuel)[- ]cell |electrochemical |cell |performance )*(?:tests?|experiments?|measurements?|testing)\b|全(?:部|程)(?:电池)?测试"
GAS_FIELD = re.compile(r"^(?:atmosphere|(?:test|operating|fuel|anode|cathode|oxidant)_atmosphere|gas|"
                       r"(?:fuel|oxidant)(?:_gas)?|(?:anode|cathode)_gas|oxygen_partial_pressure_atm)$")


def normalized(text):
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub(r"(?<=\w)-\s*\n\s*(?=\w)", "", text)
    text = text.replace("/c14", "°").replace("/c02", "−").replace("‑", "-")
    text = re.sub(r"humidi\s*fi\s*ed", "humidified", text)
    return " ".join(text.split())


def compact(text):
    return "".join(ch for ch in normalized(text) if ch.isalnum())


def gas_features(text):
    text = normalized(text)
    aliases = {"water": r"h\s*2\s*o|water|steam", "hydrogen": r"h\s*2|hydrogen",
               "oxygen": r"o\s*2|oxygen", "air": r"air", "nitrogen": r"n\s*2|nitrogen",
               "methane": r"ch\s*4|methane", "carbon dioxide": r"co\s*2|carbon dioxide",
               "carbon monoxide": r"co|carbon monoxide", "argon": r"ar|argon", "helium": r"he|helium",
               "ammonia": r"nh\s*3|ammonia",
               "wet": r"wet|humidified|moist(?:ened)?", "dry": r"dry|anhydrous",
               "stationary": r"static|stationary|stagnant"}
    features = set()
    for token, pattern in aliases.items():
        match = rf"\b(?:{pattern})\b"
        if re.search(match, text):
            features.add(token)
            text = re.sub(match, " ", text)
    # Humidified gas implies water, but a named percentage must also appear on the page.
    if "wet" in features:
        features.add("water")
    for amount in re.findall(r"(\d+(?:\.\d+)?)\s*(?:vol(?:ume)?\.?\s*)?%", text):
        features.add(f"{float(amount):g}%")
    return features


def claimed_features(claims):
    features = set()
    for key, value in claims.items():
        if isinstance(value, dict):
            features.update(claimed_features(value))
        elif type(value) in (int, float) and re.search(r"percent|pct|%", key, re.I):
            features.add(f"{value:g}%")
        else:
            features.update(gas_features(str(value)))
    return features


def source_sentences(text):
    # Keep the full governing sentence even when a reader quotes only its gas clause.
    return [s.strip() for s in re.split(r"(?<=[.;!?。；])\s+(?=[^\d])", text) if s.strip()]


def applicability(sentence):
    words = normalized(sentence)
    power = re.search(POWER, words)
    shared = re.search(SHARED, words)
    if re.search(IMPEDANCE, words):
        # EIS conditions apply to a different acquisition unless the operating
        # clause explicitly scopes them to both tests.
        if power and (shared or re.search(rf"(?:{IMPEDANCE})\s+(?:and|&)\s+(?:{POWER})|(?:{POWER})\s+(?:and|&)\s+(?:{IMPEDANCE})", words)):
            return "all_cell_tests"
        return "other_protocol"
    if power:
        return "power_test"
    if shared:
        return "all_cell_tests"
    return "unresolved"


def check_power_atmosphere(row, pages):
    conditions = row["conditions"]
    claims = {k: v for k, v in conditions.items() if GAS_FIELD.fullmatch(k) and v is not None}
    proposal = row.get("power_atmosphere_evidence")
    supplied = isinstance(proposal, dict)
    if not claims and not supplied:
        return
    locators = [proposal] if supplied else [e for e in row["evidence"] if isinstance(e, dict)]
    page_numbers = dict.fromkeys(e["page"] for e in locators if type(e.get("page")) is int)
    gas = claimed_features(claims)
    # Case-specific quotations must be reproduced in the original page, not
    # supplied as a paraphrase of two different acquisitions.
    quote = compact(proposal.get("text", "")) if supplied and isinstance(proposal.get("text"), str) else ""
    if not claims and quote:
        gas = gas_features(proposal["text"])
    candidates, context = [], []
    page_text = {p["page"]: p.get("text", "") for p in pages}
    for number in page_numbers:
        text = page_text.get(number) or ""
        if not gas:
            continue
        for sentence in source_sentences(text):
            if not gas.issubset(gas_features(sentence)):
                continue
            site = {"page": number, "text": " ".join(sentence.split()), "applicability": applicability(sentence)}
            context.append(site)
            if supplied:
                s = compact(sentence)
                if not quote or quote not in compact(text) or (quote not in s and s not in quote):
                    continue
                if proposal.get("applicability") not in {"power_test", "all_cell_tests"}:
                    continue
            if site["applicability"] in {"power_test", "all_cell_tests"}:
                candidates.append(site)
    if candidates and claims:
        row["power_atmosphere_evidence"] = candidates[0]
        return
    row.pop("power_atmosphere_evidence", None)
    row["conditions"] = {k: v for k, v in conditions.items() if k not in claims}
    row["pending_protocol_conditions"] = {**row.get("pending_protocol_conditions", {}), "atmosphere": {
        "reported_conditions": claims, "reader_evidence": proposal,
        "source_evidence": context, "reason": "power_test_gas_applicability_unconfirmed"}}
    row["missing_conditions"] = [*row.get("missing_conditions", []), "atmosphere"]
