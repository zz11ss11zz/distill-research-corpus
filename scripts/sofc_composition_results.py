"""Extract composition-resolved results from local statements and scoped test descriptions."""
import re
from collections import defaultdict
from dataclasses import dataclass

from sofc_scoped_observations import AREA_UNIT, COND_UNIT, NUMBER, normalize

# Include variable occupancies so a caption can describe an entire composition series.
ELEMENT = r"[A-Z][a-z]?"
OCCUPANCY = rf"(?:\s*(?:{NUMBER}|[xyzδı])(?:[+−-][xyzδı])?)?"
FORMULA = re.compile(rf"(?<!\w)(?:{ELEMENT}{OCCUPANCY}\s*){{2,}}O(?:\s*{NUMBER})(?:\s*[−+–-]\s*[δıxyz])?(?![a-z])")
TEMP = re.compile(rf"(?<!\d)({NUMBER})\s*(?:°|◦)\s*C\b")
INTERVAL = re.compile(rf"({NUMBER})\s*(?:[–−-]|\bto\b)\s*({NUMBER})\s*(?:°|◦)\s*C\b", re.I)
COND = re.compile(rf"(?<![\w.])({NUMBER})\s*{COND_UNIT}", re.I)
ASR = re.compile(rf"(?<![\w.])({NUMBER})\s*{AREA_UNIT}", re.I)
TEC = re.compile(rf"(?<![\w.])({NUMBER})\s*(?:[×x]\s*10\s*([−-]\d+))\s*(?:K|°C)\s*[−-]1\b")
CAPTION = re.compile(r"(?:Fig(?:ure)?\.?\s*\d+[a-z]?\.\s+[^;]{4,260}?\.\s+)+(?=for\s+[A-Z])")
PROPERTY = {
    "electrical_conductivity": re.compile(r"\bconductivit(?:y|ies)\b", re.I),
    "thermal_expansion_coefficient": re.compile(r"\bTEC(?:s)?\b|thermal expansion", re.I),
    "ASR": re.compile(r"\bASR\b|area[- ]specific (?:polari[sz]ation )?resistance", re.I),
}
GAS = re.compile(r"\bin ((?:(?:open|ambient|dry|pure|humidified|wet)\s+)?(?:air|oxygen|argon|nitrogen))\b", re.I)
CITATION = re.compile(r"\[\s*\d|previous(?:ly)? (?:study|reported)|et al\b|reported by|calculated by DFT", re.I)


@dataclass(frozen=True)
class Statement:
    page: int
    original: str
    text: str

    def location(self):
        return {"page": self.page, "text": self.original}


def statements(pages):
    for page, raw in pages:
        original = normalize(raw)
        # A two-column text stream sometimes interposes numbered captions inside
        # a "quantity for specimen" pair. Mask only that local interruption.
        hidden = []
        def mask(match):
            hidden.append(match.group())
            return " {caption" + str(len(hidden) - 1) + "} "
        masked = CAPTION.sub(mask, original)
        # PDF text runs sometimes drop the space after a citation or resume
        # mid-sentence after a caption. Keep those citations out of other claims.
        masked = re.sub(r"(?<=\]\.)(?=[A-Z])", " ", masked)
        for caption in hidden:
            for line in re.split(r"(?:Fig(?:ure)?\.?\s*\d+[a-z]?\.\s+)", caption):
                if line.strip():
                    yield Statement(page, line.strip(), line.strip())
        for sentence in re.split(r"(?<!Fig\.)(?<!Tab\.)(?<!e\.g\.)(?<!i\.e\.)(?<=[.!?])\s+(?=[A-Za-z])", masked):
            natural = re.sub(r"\{caption(\d+)\}", lambda m: hidden[int(m[1])], sentence)
            cleaned = re.sub(r"\s*\{caption\d+\}\s*", " ", sentence)
            # Only repair space-split digits bounded by an explicit scalar-value
            # cue and a conductivity unit; never join comma-separated series.
            cleaned = re.sub(r"(?<=value of )(\d(?: \d){1,3})(?=\s*" + COND_UNIT + ")",
                             lambda m: m[0].replace(" ", ""), cleaned, flags=re.I)
            yield Statement(page, natural, cleaned)


def formulas(text):
    return [(m, re.sub(r"\s+", "", m[0])) for m in FORMULA.finditer(text)]


def explicit_pairs(text):
    """Accept direct value-to-specimen attachments or bijective 'respectively' lists."""
    values = list(COND.finditer(text))
    ids = formulas(text)
    if re.search(r"\bionic\b|oxide[- ]ion|\bactivation energy\b|\b(?:estimated|predicted) to be\b", text, re.I):
        return []
    if len(values) == 1 and len(ids) >= 2 and re.search(r"\brespectively\b", text, re.I):
        # Values may share one trailing unit. The entire numeric list has to
        # follow the specimen list, with exactly one entry per specimen.
        v = values[0]
        tail = text[ids[-1][0].end():v.start()]
        prefix = re.search(rf"(?<![\w.])({NUMBER}(?:\s*,\s*{NUMBER})*)\s*,?\s*(?:and|,)\s*$", tail)
        if prefix:
            numbers = [*map(float, re.findall(NUMBER, prefix[1])), float(v[1])]
            names = [name for _, name in ids]
            if len(numbers) == len(names) == len(set(names)):
                return list(zip(names, numbers))
    if len(values) < 2:
        return []
    pairs = []
    for v in values:
        attached = [(m, name) for m, name in ids if m.start() >= v.end()
                    and re.fullmatch(r"\s+(?:for|in|of)\s+(?:the\s+)?", text[v.end():m.start()], re.I)]
        if len(attached) == 1:
            pairs.append((attached[0][1], float(v[1])))
    if len(pairs) != len(values):
        if len(ids) != len(values) or not re.search(r"\brespectively\b", text, re.I):
            return []
        if ids[-1][0].end() > values[0].start() and values[-1].end() > ids[0][0].start():
            return []
        pairs = [(name, float(v[1])) for (_, name), v in zip(ids, values)]
    return pairs if len(set(name for name, _ in pairs)) == len(pairs) else []


def scalar_result(text, prop):
    """Return the explicit scalar and formula; a reference material can precede it."""
    values = list((TEC if prop == "thermal_expansion_coefficient" else ASR).finditer(text))
    if len(values) != 1 or re.search(r"between|less than|greater than|at least|[<>]", text, re.I):
        return None
    q = values[0]
    if re.search(r"(?:\d\s*[-−–]|\d\s+to)\s*$", text[:q.start()]):
        return None
    candidates = [(m, name) for m, name in formulas(text[:q.start()]) if not re.search(r"[xyz]", name)]
    if not candidates:
        return None
    last, name = candidates[-1]
    if len(candidates) > 1 and not re.search(r"\b(?:is|was)\s*$", text[:last.start()], re.I):
        return None
    if "/" in text[last.end():q.start()] or re.search(r"\b(?:compared with|versus|respectively|electrolyte)\b", text[last.end():q.start()], re.I):
        return None
    value = float(q[1])
    if prop == "thermal_expansion_coefficient":
        value *= 10 ** int(q[2].replace("−", "-"))
    return name, value


def family_matches(sample, family):
    if sample == family:
        return True
    if not re.search(r"[xyz]", family):
        return False
    # Preserve fixed stoichiometry. A variable dopant can disappear at an endpoint.
    terms = re.compile(r"([A-Z][a-z]?)([^A-Z]*)")
    target = dict(terms.findall(sample))
    coefficients = dict(terms.findall(family))
    if target.keys() - coefficients.keys():
        return False
    for element, occupancy in coefficients.items():
        if re.search(r"[xyz]", occupancy):
            continue
        if element not in target or target[element] != occupancy:
            return False
    return True


def extract_composition_results(doc, pages):
    units = list(statements(pages))
    rows = {}
    for idx, s in enumerate(units):
        if CITATION.search(s.text):
            continue
        for prop, marker in PROPERTY.items():
            if not marker.search(s.text):
                continue
            if prop == "electrical_conductivity":
                pairs = explicit_pairs(s.text)
                unit = "S/cm"
            else:
                scalar = scalar_result(s.text, prop)
                pairs = [scalar] if scalar else []
                unit = "K⁻¹" if prop == "thermal_expansion_coefficient" else "Ω·cm²"
            for name, value in pairs:
                ctx, basis = {}, [s]
                # An antecedent may supply a shared condition if it explicitly
                # concerns the same property and specimen(s). Never cross a page.
                prev = units[idx - 1] if idx else None
                antecedent = (prev and prev.page == s.page and marker.search(prev.text)
                              and not CITATION.search(prev.text) and any(
                                  family_matches(name, f) for _, f in formulas(prev.text)))
                condition_source = s
                if not TEMP.search(s.text) and antecedent:
                    condition_source = prev
                    basis.append(prev)
                intervals = INTERVAL.findall(condition_source.text)
                temps = set(TEMP.findall(condition_source.text))
                if prop == "thermal_expansion_coefficient":
                    if len(intervals) != 1 or len(temps) != 1:
                        continue
                    ctx["temperature_interval_C"] = list(map(float, intervals[0]))
                else:
                    if intervals or len(temps) != 1:
                        continue
                    ctx["temperature_C"] = float(next(iter(temps)))
                if prop == "ASR":
                    ctx["normalization"] = "author_reported_area_specific_resistance"
                    if re.search(r"open[- ]circuit", s.text, re.I):
                        ctx["bias"] = "open_circuit"
                # A figure caption can bind a gas to a composition family and
                # property. Scalar-temperature experiments must cover this point.
                gases = defaultdict(list)
                for context in units:
                    if not marker.search(context.text) or CITATION.search(context.text):
                        continue
                    gas = GAS.findall(context.text)
                    if len(set(gas)) != 1:
                        continue
                    if context != s:
                        if not any(family_matches(name, f) for _, f in formulas(context.text)):
                            continue
                        if not re.search(r"\b(?:measured|measurements?|specimens?|dependence|expansion of)\b", context.text, re.I):
                            continue
                        avail = [float(t) for t in TEMP.findall(context.text)]
                        if avail and ctx.get("temperature_C") is not None and ctx["temperature_C"] not in avail:
                            continue
                    gases[gas[0].lower()].append(context)
                if len(gases) == 1:
                    ctx["atmosphere"], locations = next(iter(gases.items()))
                    basis.extend(locations)
                elif prop in {"ASR", "electrical_conductivity"}:
                    continue
                if prop == "electrical_conductivity":
                    method = conductivity_method(name, ctx, basis, units)
                    if method:
                        ctx["method"], source = method
                        basis.append(source)
                if prop == "ASR":
                    cells = symmetric_cells(name, units)
                    if len(cells) != 1:
                        continue
                    ctx["cell"], anchors = next(iter(cells.items()))
                    basis.extend(anchors)
                key = (prop, name, value, str(ctx))
                if key not in rows:
                    rows[key] = dict(property=prop, sample=name, value=value, unit=unit, conditions=ctx,
                                     page=s.page, path=doc["path"], source_sha256=doc["sha256"],
                                     evidence=[], source_locations=[])
                row = rows[key]
                if re.search(r"\babout\b|∼|≈|\bapproximately\b", s.text, re.I):
                    row["approximate"] = True
                for b in basis:
                    if b.location() not in row["source_locations"]:
                        row["evidence"].append(b.original)
                        row["source_locations"].append(b.location())
    return list(rows.values())


def conductivity_method(name, ctx, basis, units):
    # Require independently sample-bound atmosphere on the methods page,
    # a temperature within the stated scan, and a unique method. If a
    # separate measured material family occurs there, keep the method open.
    marker = PROPERTY["electrical_conductivity"]
    family_pages = {s.page for s in basis if GAS.search(s.text)
                    and any(family_matches(name, f) for _, f in formulas(s.text))}
    matches = []
    for s in units:
        if s.page not in family_pages or CITATION.search(s.text) or not marker.search(s.text):
            continue
        samples = formulas(s.text)
        if samples and re.search(r"\bmeasured\b|\bmeasurements\b", s.text, re.I):
            if not any(family_matches(name, f) for _, f in samples):
                return None
        method = re.search(r"\b(?:(?:DC|AC)\s+)?four[- ]?(?:point|probe|terminal)\b|\bvan der pauw\b", s.text, re.I)
        window = re.search(rf"({NUMBER})\s*(?:to|[–−-])\s*({NUMBER})\s*(K\b|[◦°]\s*C)", s.text)
        gases = {re.sub(r"^(?:open|ambient) ", "", g.lower()) for g in GAS.findall(s.text)}
        if method and window and gases == {re.sub(r"^(?:open|ambient) ", "", ctx["atmosphere"])}:
            temp = ctx["temperature_C"] + (273.15 if window[3] == "K" else 0)
            if float(window[1]) <= temp <= float(window[2]):
                matches.append((method[0], s))
    return matches[0] if len(matches) == 1 else None


def symmetric_cells(sample, units):
    """Resolve a spelled-out composition to the repeated electrode in a stack."""
    aliases = defaultdict(list)
    aliases[sample] = []
    for statement in units:
        for token, formula in formulas(statement.text):
            match = re.match(r"\s*\(([A-Z][A-Za-z0-9-]{1,12})\)", statement.text[token.end():])
            if match and family_matches(sample, formula):
                aliases[match[1]].append(statement)
    cells = defaultdict(list)
    for alias, definitions in aliases.items():
        ends = re.escape(alias)
        pattern = rf"(?<!\w)({ends}\s*/\s*[\w.+−-]+\s*/\s*{ends})(?!\w)"
        for statement in units:
            if CITATION.search(statement.text):
                continue
            for match in re.finditer(pattern, statement.text):
                cells[re.sub(r"\s+", "", match[1])].extend([*definitions, statement])
    return cells
