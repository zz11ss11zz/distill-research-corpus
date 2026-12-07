"""Read reported linear expansion coefficients from explicitly labelled table cells."""
import re
import unicodedata
from decimal import Decimal


NUMBER = r"[+-]?\d+(?:\.\d+)?"
SAMPLE = r"(?:[A-Z][a-z]?(?:\d+(?:\.\d+)?)?){2,}(?:[±+−-]δ)?"
PROP = r"(?:TEC|CTE|α)"
COEFFICIENT = re.compile(
    rf"(?:(?P<pre>average|mean)\s*)?{PROP}(?:[_ -]?(?P<suffix>[abc]|avg|mean))?"
    r"\s*(?P<unit>(?:[×x]\s*10\^?6\s*)?\(\s*(?:10\^?-6\s*)?"
    r"(?:K|°C)\s*\^?-1\s*\))\s*"
    rf"(?P<post>along\s*(?:the\s*)?[abc][- ]axis)?", re.I)
HEADING = re.compile(r"^\s*Table\s+(\d+|[IVXLCDM]+)\b", re.I)
SCALE_UP = re.compile(r"[×x]\s*10\^?6\b")
SCALE_DOWN = re.compile(r"10\^?-6\b")
TEMPERATURE = re.compile(r"(?:temperature|temp\.?|T)\s*\(\s*(°C|K)\s*\)", re.I)
SAMPLE_HEADING = re.compile(r"(?:sample|composition|material)\b", re.I)
STRUCTURAL = re.compile(r"[abcV]\s*\(\s*(?:Å|A\s*\u030a)\s*\^?3?\s*\)")


def clean(text):
    return (unicodedata.normalize("NFKC", text).replace("/C176C", "°C").replace("/C2 ", "× ")
            .replace("−", "-").replace("◦C", "°C").strip())


def columns(header):
    fields = []
    pos = 0
    while pos < len(header):
        sep = re.match(r"[\s|;,]+", header[pos:])
        if sep:
            pos += sep.end()
            continue
        coeff = COEFFICIENT.match(header, pos)
        temp = TEMPERATURE.match(header, pos)
        sample = SAMPLE_HEADING.match(header, pos)
        other = STRUCTURAL.match(header, pos)
        if coeff:
            labels = [v.lower() for v in (coeff["pre"], coeff["suffix"], coeff["post"]) if v]
            if len(labels) != 1:
                return []
            label = labels[0]
            if label.startswith("along"):
                label = re.search(r"([abc])[- ]axis$", label)[1]
            if label in {"average", "avg", "mean"}:
                label = "average"
            scaled_up = bool(SCALE_UP.search(coeff["unit"]))
            scaled_down = bool(SCALE_DOWN.search(coeff["unit"]))
            if scaled_up and scaled_down:
                return []
            fields.append(("tec", label, 1e-6 if scaled_up or scaled_down else 1.0))
            pos = coeff.end()
        elif temp:
            fields.append(("temperature", temp[1], None))
            pos = temp.end()
        elif sample or other:
            fields.append(("sample" if sample else "other", None, None))
            pos = (sample or other).end()
        else:
            return []
    directions = [label for kind, label, _ in fields if kind == "tec"]
    return fields if directions and len(directions) == len(set(directions)) else []


def sample_names(caption):
    return list(dict.fromkeys(m[0] for m in re.finditer(r"(?<![A-Za-z0-9])" + SAMPLE + r"(?![A-Za-z0-9])", caption)
                              if re.search(r"\d", m[0])))


def extract_expansion_tables(doc, pages):
    """Use original lines so an empty cell never shifts an adjacent result."""
    raw_pages = [(p["page"], p["text"]) for p in doc.get("pages", [])] or pages
    output = []
    for page, raw in raw_pages:
        lines = [clean(line) for line in raw.splitlines() if line.strip()]
        for index, caption in enumerate(lines[:-2]):
            table = HEADING.match(caption)
            if not table or not re.search(r"thermal expansion|\bTEC\b|\bCTE\b", caption, re.I):
                continue
            if re.search(r"literature|previous stud|computed|predicted|simulation|from ref|\[\d", caption, re.I):
                continue
            header = lines[index + 1]
            fields = columns(header)
            temperature = [j for j, f in enumerate(fields) if f[0] == "temperature"]
            samples = [j for j, f in enumerate(fields) if f[0] == "sample"]
            if len(temperature) != 1 or len(samples) > 1:
                continue
            names = sample_names(caption)
            if not samples and len(names) != 1:
                continue
            rows = []
            end = index + 2
            while end < len(lines):
                cells = re.split(r"\s*\|\s*", lines[end]) if "|" in lines[end] else lines[end].split()
                if not cells or not re.fullmatch(rf"{NUMBER}|{SAMPLE}|[—–-]", cells[0]):
                    break
                if len(cells) == len(fields):
                    rows.append((lines[end], cells))
                end += 1
            # The reference temperature is independent of the presence of
            # a blank first data row. A footnote must explicitly establish it.
            note_lines = []
            for line in lines[end:end + 4]:
                if HEADING.match(line) or re.match(r"^(?:Fig(?:ure)?\.?\s+\d+\b|\(\d+\)|References\b)", line, re.I):
                    break
                note_lines.append(line)
            notes = " ".join(note_lines)
            ref = re.findall(rf"(?:initial|starting|reference|baseline) temperature\s*(?:of|was|=|:)?\s*({NUMBER})\s*(°C|K)\b",
                             " ".join([caption, notes]), re.I)
            ref = set(ref)
            axis = temperature[0]
            if len(ref) != 1 or next(iter(ref))[1] != fields[axis][1]:
                continue
            lower, temp_unit = next(iter(ref))
            for original, cells in rows:
                if not re.fullmatch(NUMBER, cells[axis]) or float(lower) >= float(cells[axis]):
                    continue
                name = cells[samples[0]] if samples else names[0]
                if not re.fullmatch(SAMPLE, name) or not re.search(r"\d", name):
                    continue
                if samples and names and name not in names:
                    continue
                for j, (kind, direction, scale) in enumerate(fields):
                    if kind != "tec" or not re.fullmatch(NUMBER, cells[j]):
                        continue
                    bounds = [float(lower), float(cells[axis])]
                    ctx = {"table": table[1], "direction": direction, "temperature_interval_" + ("C" if temp_unit == "°C" else "K"): bounds}
                    if re.search(r"high.temperature (?:XRD|X-ray diffraction) data", notes, re.I):
                        ctx["method"] = "high-temperature XRD"
                    evidence = [caption, header, original, notes]
                    row = dict(property="thermal_expansion_coefficient", sample=name,
                               value=float(Decimal(cells[j]) * Decimal(str(scale))), unit="K⁻¹", conditions=ctx,
                               path=doc["path"], source_sha256=doc["sha256"], page=page,
                               evidence=evidence, source_locations=[dict(page=page, text=q) for q in evidence])
                    uncertain = re.search(re.escape(name) + r"\s*\(\s*δ", caption)
                    if uncertain:
                        row.update(formula_as_extracted=uncertain[0], sample_identity_qualifier="nominal_formula_delta_sign_unresolved")
                    output.append(row)
    return output
