"""Identify ordered experimental pairs in paper text and bind strict reader evidence."""

from collections import defaultdict
import re
from extract_measurement_series import original_observation
from sofc_asr_sources import normal, compact, EXCLUDE, ASR

RESISTANCE = r"(?:Ω|U|/Omega1|ohm|/g58)\s*[·.⋅* ]*\s*cm\s*\^?2"
CELSIUS = r"(?:°|/C14)\s*C"
SEP = r"(?:\s*,\s*(?:and\s+)?|\s+and\s+)"
VALUE = r"\d+(?:\.\d+)?"
LIST = VALUE + r"(?:" + SEP + VALUE + r")+"
SWEEP = re.compile(
    r"(?<![-–\d.])(" + LIST + r")\s*" + RESISTANCE + r"\s+at\s+(" + LIST + r")\s*" + CELSIUS, re.I
)
GROUP = re.compile(
    r"polarization resistances of (.{2,95}?) at ("
    + VALUE
    + r")\s*"
    + CELSIUS
    + r"\s+(?:is|are|were)\s+("
    + LIST
    + r")\s*"
    + RESISTANCE
    + r"\s*,?\s*respectively",
    re.I,
)
SINGLE = re.compile(
    r"measured at (" + VALUE + r")\s*" + CELSIUS + r"([^.;]{0,75}\. .{0,140}?)"
    r"\b([A-Z][\w-]+) (?:holds|has|exhibits|shows) (?:the )?(?:smallest |lowest )?"
    r"R\s*p\s*\((" + VALUE + r")\s*" + RESISTANCE + r"\)"
)
NOT_BASE = re.compile(
    r"\b(?:anode|full.cell|single.cell|initial|aged|after|literature|exposure|"
    r"activation treatment|calculated|estimated from|reported by|increase[ds]? to|"
    r"decrease[ds]? to)\b|CO\s*2.containing",
    re.I,
)


def named(text, samples):
    return [
        key
        for key, s in samples.items()
        if re.search(r"(?<![\w-])" + re.escape(key) + r"(?![\w-])", text) or s["formula"] in compact(text)
    ]


def printed_pairs(text, samples):
    text = re.sub(r"(?<=[a-z])- (?=[a-z])", "", normal(text))
    for m in SWEEP.finditer(text):
        lead = text[max(0, m.start() - 225) : m.start()]
        sentence = re.split(r"(?<=[.!?])\s+", lead)[-1]
        names = named(sentence, samples)
        if (
            len(names) != 1
            or not ASR.search(sentence)
            or NOT_BASE.search(sentence)
            or EXCLUDE.search(sentence)
        ):
            continue
        vals = re.split(SEP, m[1], flags=re.I)
        temps = re.split(SEP, m[2], flags=re.I)
        if len(vals) != len(temps) or len(set(map(float, temps))) != len(temps):
            continue
        if re.search(r"\d\s*[,–~-]\s*$", lead):
            continue
        for temp, val in zip(temps, vals):
            yield names[0], temp, val, sentence + m[0], "ordered_temperature_values"
    for m in GROUP.finditer(text):
        names = re.split(SEP, m[1], flags=re.I)
        vals = re.split(SEP, m[3], flags=re.I)
        if (
            len(names) == len(vals) == len(set(names))
            and set(names) <= set(samples)
            and not NOT_BASE.search(m[0])
            and not EXCLUDE.search(m[0])
        ):
            for name, val in zip(names, vals):
                yield name, m[2], val, m[0], "ordered_sample_values"
    for m in SINGLE.finditer(text):
        if m[3] in samples and not NOT_BASE.search(m[0]) and not EXCLUDE.search(m[0]):
            yield m[3], m[1], m[4], m[0], "reported_test_and_sample"


def printed_series(docs, mapping, records):
    results, pending, other = defaultdict(list), [], []
    for doc in docs:
        sha = doc["sha256"].lower()
        samples = mapping[sha]
        strict = defaultdict(list)
        for r in records:
            if r["source_sha256"].lower() != sha or r["property"] != "ASR":
                continue
            names = named(r["sample"], samples)
            if len(names) != 1:
                other.append(dict(source=sha, id=r["observation_id"], reason="not a unique target label"))
                continue
            key = sha, names[0]
            strict[key].append(r)
        matched = set()
        for page in doc["pages"]:
            for name, temp, val, quote, method in printed_pairs(page["text"], samples):
                key = sha, name
                links = [
                    r
                    for r in strict[key]
                    if r["conditions"].get("temperature_C") == float(temp)
                    and r["value"] == float(val)
                    and r["measured_quantity"] == "polarization_resistance"
                    and original_observation(r)
                    and re.fullmatch(RESISTANCE, normal(r["unit"]), re.I)
                ]
                point = dict(
                    source_sha256=sha,
                    sample=name,
                    page=page["page"],
                    locator=f"p.{page['page']}",
                    temperature_C=float(temp),
                    value=float(val),
                    as_printed=val,
                    evidence=quote,
                    acquisition="pdf_reported",
                    pairing=method,
                    observation_ids=[r["observation_id"] for r in links],
                    conditions=links[0]["conditions"]
                    if len(links) == 1
                    else {"temperature_C": float(temp)},
                )
                if float(val) <= 0 or len(links) > 1:
                    pending.append(dict(point, reason="nonpositive value or several possible protocols"))
                    continue
                matched.update(point["observation_ids"])
                results[key].append(point)
        for key, rows in strict.items():
            for r in rows:
                if r["observation_id"] not in matched:
                    other.append(
                        dict(
                            source=sha,
                            sample=key[1],
                            id=r["observation_id"],
                            page=r["page"],
                            temperature_C=r["conditions"].get("temperature_C"),
                            value=r["value"],
                            unit=r["unit"],
                            result_kind=r["result_kind"],
                            reason="outside explicit baseline pairing or different protocol",
                        )
                    )
    return results, pending, other
