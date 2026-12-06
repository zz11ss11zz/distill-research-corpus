"""Read complete composition-by-temperature rows with explicit conductivity units."""
import re
import unicodedata


VALUE = r"\d+(?:\.\d+)?"
FORMULA = r"(?:[A-Z][a-z]?(?:\d+(?:\.\d+)?)?){2,}(?:[+\-−]?[δı])?"
TEMPERATURE = rf"({VALUE})\s*(?:[°◦]\s*C|℃)"


def coordinates(header, row):
    """Return explicit sample, temperature and value triples in either orientation."""
    cells = row.split()
    if not cells:
        return []
    axis = re.fullmatch(r"(?:sample|composition|material|formula)\s+(.+)", header, re.I)
    if axis:
        raw_temps = re.findall(TEMPERATURE, axis[1])
        if re.sub(TEMPERATURE, "", axis[1]).strip() or not re.fullmatch(FORMULA, cells[0]) or not re.search(r"\d", cells[0]):
            return []
        labels = list(map(float, raw_temps))
        pairs = [(cells[0], temperature) for temperature in labels]
    else:
        axis = re.fullmatch(r"(?:Temperature|T)\s*\(\s*[°◦]\s*C\s*\)\s+(.+)", header, re.I)
        if not axis or not re.fullmatch(VALUE, cells[0]):
            return []
        labels = axis[1].split()
        if not all(re.fullmatch(FORMULA, name) and re.search(r"\d", name) for name in labels):
            return []
        pairs = [(name, float(cells[0])) for name in labels]
    if len(labels) < 2 or len(set(labels)) != len(labels) or len(cells) != 1 + len(labels):
        return []
    if not all(re.fullmatch(VALUE, cell) for cell in cells[1:]):
        return []
    return [(sample, temperature, float(value)) for (sample, temperature), value in zip(pairs, cells[1:])]


def extract_conductivity_tables(doc):
    results = []
    for page in doc["pages"]:
        lines = unicodedata.normalize("NFKC", page["text"]).splitlines()
        for index, caption in enumerate(lines[:-2]):
            table = re.match(r"\s*Table\s+(\d+|[IVXLCDM]+)\b", caption, re.I)
            definition = re.search(r"\b(?:electrical|total|electronic) conductivit(?:y|ies)\b", caption, re.I)
            if not table or not definition:
                continue
            if re.search(r"\b(?:ionic|literature|reference|calculated|simulated|predicted|normalized|relative|ratio)\b|\[\d", caption, re.I):
                continue
            if not re.search(r"(?<![a-zA-Z])S\s*(?:/\s*cm\b|[· ]?\s*cm\s*[−-]\s*1\b)", caption):
                continue
            header = lines[index + 1].strip()
            gases = {gas.lower() for gas in re.findall(r"\b(air|oxygen|argon|nitrogen|hydrogen)\b", caption, re.I)}
            for row in lines[index + 2:]:
                cells = row.split()
                if not cells or not (re.fullmatch(FORMULA, cells[0]) or re.fullmatch(VALUE, cells[0])):
                    break
                for sample, temperature, value in coordinates(header, row):
                    conditions = {"temperature_C": temperature, "table": table[1]}
                    if len(gases) == 1:
                        conditions["atmosphere"] = next(iter(gases)).lower()
                    results.append({
                        "property": "electrical_conductivity", "sample": sample,
                        "value": value, "unit": "S/cm", "conditions": conditions,
                        "property_as_reported": definition[0],
                        "path": doc["path"], "page": page["page"], "source_sha256": doc["sha256"],
                        "evidence": [caption, header, row],
                    })
    return results
