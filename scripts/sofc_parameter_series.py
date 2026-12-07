"""Resolve a local composition axis to an explicitly ordered measurement series."""
from collections import defaultdict
import re

from sofc_composition_results import CITATION, formulas
from sofc_scoped_observations import AREA_UNIT, NUMBER, normalize

LIST = rf"{NUMBER}(?:(?:\s*,\s*(?:and\s+)?|\s+and\s+){NUMBER})*"
AXIS = re.compile(rf"\b([xyz])\s*=\s*({LIST})\b")
TEMP = re.compile(rf"({NUMBER})\s*(?:o|°|◦)\s*C\b")
POWER_UNIT = r"(?:m?W\s*(?:cm\s*[−-]2|/\s*cm2))"
QUANTITIES = {
    "ASR": re.compile(rf"(?<![\w.])({LIST})\s*({AREA_UNIT})"),
    "peak_power_density": re.compile(rf"(?<![\w.])({LIST})\s*({POWER_UNIT})"),
}
PEAK = re.compile(r"(?:maximum|maximal|peak|highest)\s+power\s+densit|(?:PPD|MPD)\b", re.I)
ASR = re.compile(r"\bASR\b|area[- ]specific\s+(?:polari[sz]ation\s+)?resistance|impedance spectr", re.I)
GAS_PAIR = re.compile(
    r"(?P<fuel>(?:(?:humidified|dry|wet)\s+)?(?:hydrogen|H\s*2)\s*(?:\([^)]{1,24}\))?)"
    r"[^.;]{0,100}?\bfuel\b[^.;]{0,130}?\b(?P<oxidant>(?:static\s+)?(?:ambient\s+)?(?:air|oxygen))\b"
    r"[^.;]{0,30}\boxidant\b", re.I)
FLOW = re.compile(rf"(?:flow(?:\s+rate)?\s+(?:of\s+)?|at\s+)({NUMBER})\s*mL\s*(?:min\s*[−-]1|/\s*min)", re.I)
GAS = re.compile(r"\bin ((?:dry |wet |static )?(?:air|oxygen|nitrogen|argon))\b", re.I)
OCV = re.compile(r"\bOCV\b|open[- ]circuit", re.I)
EIS = re.compile(r"\bEIS\b|(?:AC|electrochemical) impedance spectroscop", re.I)


def segments(pages):
    for n, text in pages:
        for line in re.split(r"(?<!Fig\.)(?<!Eq\.)(?<=[.!?])\s+(?=[A-Z(])", normalize(text)):
            # Formula tokenization tolerates whitespace damage in the PDF. Leave
            # the original string intact for the page locator and quoted evidence.
            compact = line
            for m, name in reversed(formulas(line)):
                compact = compact[:m.start()] + name + compact[m.end():]
            compact = re.sub(r"(?<=[\wδ])\s*([/−-])\s*(?=[A-Z])", r"\1", compact)
            yield n, line, compact


def numbers(text):
    return list(map(float, re.findall(NUMBER, text)))


def sequence(text, prop):
    matches = list(QUANTITIES[prop].finditer(text))
    axes = list(AXIS.finditer(text))
    temps = TEMP.findall(text)
    if len(matches) != 1 or len(axes) != 1 or len(temps) != 1:
        return None
    values, xs = numbers(matches[0][1]), numbers(axes[0][2])
    if len(values) != len(xs) or len(set(xs)) != len(xs):
        return None
    if len(values) > 1 and not re.search(r"\brespectively\b|\bin (?:the )?(?:same|stated) order\b", text, re.I):
        return None
    if re.search(r"(?:(?:greater|less) than|above|below|[<>]|(?:\d\s*[-–−]))\s*$",
                 text[:matches[0].start()], re.I):
        return None
    return axes[0][1], xs, values, float(temps[0]), matches[0][2]


def stack_context(window, prop, axis):
    """A test statement supplies the layer stack and a variable-bearing electrode."""
    matches = defaultdict(list)
    for anchor in window:
        t = anchor[2]
        if CITATION.search(t):
            continue
        for _, family in formulas(t):
            if axis not in family:
                continue
            # Use the layer token containing the given composition; read layer
            # identity independently of reporting order (anode- or cathode-first).
            for stack in re.findall(r"[\w.δı+−-]+(?:/[\w.δı+−-]+){2}(?!/)", t):
                layers = stack.split("/")
                cathodes = [l for l in (layers[0], layers[-1]) if l.startswith(family)]
                if not cathodes or layers[1].startswith(family):
                    continue
                symmetric = layers[0] == layers[-1]
                if prop == "ASR" and not (symmetric and ASR.search(t)):
                    continue
                if prop == "peak_power_density" and (symmetric or not re.search(r"power density|I[-–]V|single[- ]cell", t, re.I)):
                    continue
                matches[family, cathodes[0], stack].append(anchor)
    if len(matches) == 1:
        (family, cathode, stack), anchors = next(iter(matches.items()))
        return family, cathode, stack, anchors
    return None


def sample_ratios(units, family, cathode):
    """Bind solids in named order, excluding a third binder from the mass ratio."""
    partner = cathode[len(family):].strip("-−")
    if not partner:
        return {}
    found = defaultdict(list)
    for s in units:
        t = s[2]
        if family not in t or CITATION.search(t):
            continue
        order = re.search(r"(?:powders?|"+re.escape(family)+r"),?\s+(?:and\s+)?"+re.escape(partner)+r"\b(.*?)(?:weight|mass) ratio (?:of )?(\d+(?:\s*:\s*\d+){1,2})(?!\s*:)", t, re.I)
        if order:
            parts = [int(n) for n in re.findall(r"\d+", order[2])]
            if len(parts) == 2 or "binder" in order[1].lower():
                found[tuple(parts[:2])].append(s)
    return found


def gas_identity(value):
    return re.sub(r"\s+", "", value.lower().replace("hydrogen", "h2"))


def method_fields(units, result_window, prop, family, axis, xs, temp, cathode, stack, anchors):
    ctx = {"temperature_C": temp, "cell": stack}
    basis = list(anchors)
    if prop == "ASR":
        ctx["normalization"] = "as_reported_in_symmetric_cell"
        # The matching family, axes, electrode phase and test temperature bind
        # a caption to this experiment even when printed on another PDF page.
        partner = cathode[len(family):].strip("-−")
        related = list(anchors)
        for s in units:
            t = s[2]
            if (family in t and ASR.search(t) and re.search(r"symmetr", t, re.I)
                    and (not partner or re.search(r"(?:\)|"+re.escape(family)+r")[-−]"+re.escape(partner)+r"\b",t))
                    and [float(v) for v in TEMP.findall(t)] == [temp]
                    and not CITATION.search(t)):
                related.append(s)
        gases = {gas.lower() for s in related for gas in GAS.findall(s[2])}
        ctx["atmosphere"] = next(iter(gases)) if len(gases) == 1 else None
        if ctx["atmosphere"] is None:
            ctx["pending_comparison_fields"] = ["atmosphere"]
        if any(EIS.search(s[2]) for s in related):
            ctx["method"] = "AC impedance spectroscopy"
        if any(OCV.search(s[2]) for s in related):
            ctx["bias"] = "open_circuit"
        basis.extend(related)
        for s in result_window:
            if ASR.search(s[2]) and re.search(r"\bintercept",s[2],re.I) and re.search(r"high frequency",s[2],re.I) and re.search(r"low frequency",s[2],re.I):
                ctx["normalization"] = "high_low_frequency_real_axis_intercepts_as_reported"
                basis.append(s)
    else:
        local = [(s, m) for s in anchors if (m := GAS_PAIR.search(s[2]))]
        if len({(gas_identity(m["fuel"]), m["oxidant"].lower()) for _, m in local}) != 1:
            return None
        s, m = local[0]
        ctx.update(fuel=m["fuel"].strip(), oxidant=m["oxidant"].lower())
        # A separate methods statement can add flow only for matching gas
        # composition and a stated single-cell fuel/oxidant experiment.
        rates = defaultdict(list)
        for s in units:
            t = s[2]
            gases, flow = GAS_PAIR.search(t), FLOW.search(t)
            if gases and flow and re.search(r"single[- ]cell", t, re.I):
                if (gas_identity(gases["fuel"]) == gas_identity(m["fuel"])
                        and gases["oxidant"].lower().replace("ambient ", "") == ctx["oxidant"].replace("ambient ", "")):
                    rates[float(flow[1])].append(s)
        if len(rates) == 1:
            ctx["fuel_flow_mL_min"], flow_evidence = next(iter(rates.items()))
            basis.extend(flow_evidence)
    ratios = sample_ratios(units, family, cathode)
    if len(ratios) == 1:
        ratio, sources = next(iter(ratios.items()))
        ctx["active_phase_to_partner_mass_ratio"] = list(ratio)
        basis.extend(sources)
    return ctx, basis


def extract_parameter_series(doc, pages):
    units = list(segments(pages))
    rows = {}
    for i, result in enumerate(units):
        page, _, t = result
        if not AXIS.search(t) or CITATION.search(t):
            continue
        # Do not carry an experiment across another cell stack or page.
        window = [s for s in units[max(0,i-6):i+1] if s[0] == page]
        stack_indices = [j for j,s in enumerate(window) if re.search(r"/[\w.δ+-]+/",s[2])]
        if stack_indices:
            window = window[stack_indices[-1]:]
        for prop in QUANTITIES:
            series = sequence(t, prop)
            if not series:
                continue
            axis, xs, values, temp, raw_unit = series
            if prop == "peak_power_density" and not any(PEAK.search(s[2]) for s in window[-2:]):
                continue
            if prop == "ASR" and not ASR.search(t):
                continue
            scope = stack_context(window, prop, axis)
            if not scope:
                continue
            family, cathode, stack, anchors = scope
            enriched = method_fields(units, window, prop, family, axis, xs, temp, cathode, stack, anchors)
            if not enriched:
                continue
            conditions, evidence = enriched
            unit = "Ω·cm²" if prop == "ASR" else ("mW/cm²" if raw_unit.startswith("mW") else "W/cm²")
            for x, val in zip(xs, values):
                sample = f"{family} ({axis}={x:g})" + cathode[len(family):]
                key = (sample, prop, temp, stack, val, unit, conditions.get("atmosphere"), conditions.get("fuel"),conditions.get("oxidant"))
                if key not in rows:
                    rows[key] = dict(property=prop, sample=sample, composition_family=family,
                                     composition_parameter={axis:x}, value=val, unit=unit,
                                     conditions=conditions.copy(), page=page, path=doc["path"],
                                     source_sha256=doc["sha256"], evidence=[], source_locations=[])
                for n, original, _ in [result, *evidence]:
                    loc = {"page":n, "text":original}
                    if loc not in rows[key]["source_locations"]:
                        rows[key]["source_locations"].append(loc)
                        rows[key]["evidence"].append(original)
    return list(rows.values())
