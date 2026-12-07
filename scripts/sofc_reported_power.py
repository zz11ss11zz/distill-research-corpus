"""Extract explicitly paired full-cell power measurements from fresh corpus page text."""
import re

NUM = r"\d+(?:\.\d+)?"
SEQ = rf"{NUM}(?:(?:,\s*(?:and\s+)?|\s+and\s+){NUM})+"
POWER = r"(?P<unit>m?W)\s*(?:cm\s*[−-]2|/cm[²2])"
TEMP = r"\s*[°◦]\s*C"
SERIES = re.compile(
    r"(?P<fig>Fig\.\s*\d+[a-z]?) shows the single-cell performance of (?P<stack>[A-Za-z0-9.-]+(?:/[A-Za-z0-9.-]+){2,}) "
    r"operating at different temperatures with (?P<fuel>(?:dry |humidified )?hydrogen) as fuel and "
    r"(?P<gas>(?:ambient |static )?air|oxygen) as oxidant\. The (?:maximum|peak) power densities of the single-cell "
    rf"(?:reach|were) (?P<values>{SEQ}) {POWER} at (?P<temps>{SEQ}){TEMP}, respectively\.", re.I)
POINT = re.compile(
    r"(?P<fig>Fig\.\s*\d+[a-z]) shows the I[–-]V curves of the cell with (?P<geometry>an electrolyte thickness of [^.;]{1,30}) "
    r"at various tem-? ?peratures between [^.;]{1,45} while applying (?P<gas>air|oxygen) as the cathode atmosphere and "
    r"(?P<fuel>hydrogen) as the anode fuel\. High power densities were achieved\. For example, at an operating temperature of "
    rf"(?P<temp>{NUM}){TEMP}, the peak power density reached (?P<qual>[∼~≈]?)(?P<value>{NUM}) {POWER}", re.I)

def extract(document):
    pages = [(p["page"], " ".join(p["text"].split()).replace("/C176C","°C")
              .replace("cm /C02","cm−2").replace("/H9262m","µm")) for p in document["pages"]]
    results = []
    for page, text in pages:
        for pattern in (SERIES, POINT):
            for m in pattern.finditer(text):
                if re.search(r"(?:reported by|taken from|previous work|reference|ref\.)[^.;]{0,100}$",
                             text[max(0,m.start()-130):m.start()],re.I):
                    continue
                evidence = [{"page":page,"text":m.group()}]
                if pattern is SERIES:
                    stack = m["stack"]
                    sample = stack.split("/")[-1]
                    values, temps = (re.findall(NUM,m[k]) for k in ("values","temps"))
                    if len(values)!=len(temps) or len(set(temps))!=len(temps):
                        continue
                else:
                    # Require an independent same-page statement identifying the cell
                    # at the same power and temperature, with no rival assignment.
                    confirm = re.compile(r"(?:peak|maximum) power density of [∼~≈]?"+re.escape(m["value"])
                        +r"\s+"+re.escape(m["unit"])+r"\s*cm[−-]2 at "+re.escape(m["temp"])+TEMP+
                        r"\s*w\s*a\s*s achieved for an (?P<cell>anode-supported cell) using a (?P<sample>[A-Za-z0-9-]+) cathode")
                    matches = list(confirm.finditer(text))
                    if len(matches)!=1:
                        continue
                    match = matches[0]
                    sample,stack = match["sample"],match["cell"]+", "+m["geometry"]
                    evidence.append({"page":page,"text":match.group()})
                    values, temps = [m["value"]], [m["temp"]]
                definitions = [(n,s.group(1)) for n,t in pages for s in re.finditer(
                    r"((?:[A-Z][a-z]?\s*[\d.]*){2,}O\s*[\d.]+(?:/C0d|[+−-][δı])?)\s*\("+re.escape(sample)+r"\)",t)]
                formulas = {re.sub(r"\s+","",s) for _,s in definitions}
                if len(formulas)!=1:
                    continue
                evidence.append({"page":definitions[0][0],"formula_as_extracted":definitions[0][1],"alias":sample})
                for value,temp in zip(values,temps):
                    results.append({"property":"peak_power_density","sample":sample,"formula_as_extracted":next(iter(formulas)),
                        "cell":stack,"fuel":m["fuel"],"oxidant":m["gas"],"temperature_C":float(temp),"value":float(value),
                        "unit":m["unit"]+"/cm²","approximate":bool(m.groupdict().get("qual")) and value==m.groupdict().get("value"),"figure":m["fig"],
                        "path":document["path"],"source_sha256":document["sha256"],"page":page,"evidence":evidence,
                        "verification":"machine_extracted_explicit_pairing"})
    # Extend a sample-labelled series only through a unique independently
    # located member, an explicit panel/gas caption and a second sample-specific
    # repetition of the ordered powers. Do not inherit the preceding comparator.
    for anchor in list(results):
        panel = re.fullmatch(r"Fig\.\s*(\d+)([a-z])",anchor["figure"])
        if not panel:
            continue
        fig,letter=panel.groups()
        caption=[(n,m.group()) for n,t in pages for m in re.finditer(
            rf"Fig\.\s*{fig}\.\s*[^.]*?\({letter}\)\s+{re.escape(anchor['oxidant'])}\b[^.]*?as the cathode atmosphere and {re.escape(anchor['fuel'])} as the anode fuel",t,re.I)]
        if len(caption)!=1:
            continue
        alias=re.escape(anchor["sample"])
        pairs=[(n,m) for n,t in pages for m in re.finditer(
            rf"electrolyte fuel cell with {alias} cathode [^.]*?peak power densities of ({SEQ})\s+{POWER} at ({SEQ}){TEMP}, respectively",t)]
        if len(pairs)!=1:
            continue
        n,m=pairs[0]
        values=list(map(float,re.findall(NUM,m[1])))
        temps=list(map(float,re.findall(NUM,m[3])))
        if (len(values)!=len(temps) or len(set(temps))!=len(temps) or m["unit"]+"/cm²"!=anchor["unit"]
                or (anchor["value"],anchor["temperature_C"]) not in zip(values,temps)):
            continue
        repeats=[(j,v) for j,t in pages for v in re.finditer(
            rf"For a cell with a {alias} cathode, the corresponding peak power densities are ({SEQ})\s+{POWER}, respectively",t)
            if v["unit"]==m["unit"] and list(map(float,re.findall(NUM,v[1])))==values]
        if len(repeats)!=1 or sum(r["sample"]==anchor["sample"] and r["temperature_C"]==anchor["temperature_C"]
            and r["value"]==anchor["value"] for r in results)!=1:
            continue
        j,v=repeats[0]
        for val,temp in zip(values,temps):
            if temp!=anchor["temperature_C"]:
                results.append({**anchor,"value":val,"temperature_C":temp,"page":n,"approximate":False,
                    "condition_assignment":"inferred_from_corroborated_reported_series_and_panel_caption",
                    "evidence":anchor["evidence"]+[{"page":n,"text":m.group()},{"page":j,"text":v.group()},
                        {"page":caption[0][0],"text":caption[0][1]}]})
    # Repeated statements for one figure with identical conditions count once.
    keys = ("figure","sample","cell","fuel","oxidant","temperature_C","value","unit","approximate")
    return list({tuple(row[k] for k in keys):row for row in results}.values())

def extract_corpus(documents):
    return [row for doc in documents if doc["category"]=="paper" for row in extract(doc)]
