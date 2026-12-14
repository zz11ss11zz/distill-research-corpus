"""Bind source-reported electrode-layer firing to results on the same prepared specimen."""
import json
import re
import unicodedata
from decimal import Decimal


FIRING = re.compile(r"\b(?:fir(?:ed|ing)|co[- ]?fir(?:ed|ing)|sinter(?:ed|ing)|anneal(?:ed|ing)|calcin(?:ed|ation)|baked|heat[- ]treated)\b", re.I)
TEMP = re.compile(r"(?<![\w.])([0-9]+(?:\.[0-9]+)?)\s*(?:[°◦]\s*C|℃|/C176C|\x05C)(?![A-Z])")
HOLD = re.compile(r"\b(?:for\s+)?([0-9]+(?:\.[0-9]+)?)\s*(h(?:ours?|rs?)?|min(?:utes?)?|s(?:ec(?:onds?)?)?)\b", re.I)
GAS = re.compile(r"\b(?:in|under)\s+(?:an? |the |flowing |ambient |dry |static )*(air|oxygen|argon|nitrogen|Ar|O2|N2)\b", re.I)
LAYER = re.compile(r"\b(?:cathod(?:e|es|ic)|electrod(?:e|es)|coated|screen[- ]print\w*|paint\w*|spray\w*|printed|deposited)\b|slurr\w+.{0,65}\bapplied\b", re.I)
NON_LAYER = re.compile(r"\b(?:precursors?|powders?|bars?|compacts?|pellets?|bilayers?|disks?|mixtures?)\b", re.I)
CONTEXT_PREPARATION = re.compile(r"\b(?:ink|slurry|paste|printed|coated|deposited|electrodes?|cathodes?)\b", re.I)
ALIAS = r"[A-Z][A-Za-z0-9.₀-₉δ+\-−‑–]{1,64}"
ASSIGNMENT = re.compile(r"(?P<paren>\(\s*)?(?<![\w.])(?P<variable>[xyz])\s*=\s*"
                        r"(?P<value>\d+(?:\.\d+)?|\.\d+)(?![\w.])(?(paren)\s*\))")
ELECTRODE_ROLE = re.compile(r"(?<![\w.-])(?:cathode|electrode)(?![\w.-])", re.I)
SUBJECT = re.compile(rf"\b({ALIAS})\s+(?:cathodes?|electrodes?|slurry|ink|paste|powders?)\b")
EXCLUDE_ALIAS = {"SEM", "EIS", "XRD", "AC", "DC", "SOFC"}
APPLICABLE = {"cathode", "composite_cathode", "full_cell", "symmetric_cell"}
THERMAL_FIELD = re.compile(r"fir(?:e|ed|ing)|sinter|calcination|heat_treatment|anneal")
OTHER_PART = re.compile(r"electrolyte|anode|precursor|powder|substrate")
FIGURE = re.compile(r"\b(fig(?:ure)?|table)\.?\s*(\d+)([a-z]?)\b", re.I)
SERIES_PREFIX = re.compile(r"(?<![\w.])((?:\d+(?:\.\d+)?\s*(?:,\s*(?:and\s+)?|\band\s+))+)$", re.I)
COMPARISON = re.compile(r"\b(?:compared (?:to|with)|than (?:that|those|the)|versus|counterpart)\b", re.I)
MICROSCOPY = re.compile(r"\bSEM\b|micrograph|cross[- ]section|microscop|morpholog", re.I)
ASSEMBLY = re.compile(r"\b(?:membrane electrode assembl\w+|assembled (?:cell|device)s?|MEAs?)\b", re.I)
SYMMETRIC_DEVICE = r"(?:symmetr(?:ic|ical)(?:ly assembled)?\s+cells?)"


def fires_symmetric_device(text):
    # The device must be the object of the heat treatment. A deposited
    # electrode in a symmetric cell can have a separate firing schedule.
    return bool(re.search(SYMMETRIC_DEVICE + r"\s+(?:(?:were|was|are|is|then|finally|subsequently)\s+)*" +
                          FIRING.pattern + "|" + FIRING.pattern + r"\s+(?:of\s+)?(?:the\s+)?" +
                          SYMMETRIC_DEVICE, text, re.I))


def firing_time_and_gas(clause):
    settings = {}
    holds = list(HOLD.finditer(clause))
    if len(holds) == 1:
        unit = holds[0][2].lower()
        settings["electrode_firing_duration_h"] = float(holds[0][1]) / (60 if unit.startswith("m") else 3600 if unit.startswith("s") else 1)
    gases = set(GAS.findall(clause))
    if len(gases) == 1:
        settings["electrode_firing_atmosphere"] = gases.pop()
    return settings


def symmetric_stack(text):
    label = r"[A-Z][\w.δ−–-]*"
    match = re.search(r"(?<![\w./|])(" + label + r")\s*[/|]\s*(" + label + r")(?:\s*\((" +
                      label + r")\))?\s*[/|]\s*\1(?![\w./|])", text)
    return (match[1], {v for v in (match[2], match[3]) if v}) if match else None


def figures(text):
    return {("table" if m[1].lower() == "table" else "fig", m[2], m[3].lower()) for m in FIGURE.finditer(text)}


def same_figure(refs, text):
    return any(a[:2] == b[:2] and (not a[2] or not b[2] or a[2] == b[2])
               for a in refs for b in figures(text))


def microscopy_context(pages):
    index = []
    for page, sentences in pages:
        for i, sentence in enumerate(sentences):
            if not MICROSCOPY.search(sentence) or not figures(sentence) or not re.search(r"cathodes?|electrodes?",sentence,re.I):
                continue
            quote = sentence
            if i+1 < len(sentences) and not figures(sentences[i+1]) and re.search(r"electrode|cathode",sentences[i+1],re.I):
                quote += " " + sentences[i+1]
            index.append({"page":page,"text":quote})
    return index


def stack_layers(stack):
    return [re.sub(r"\s+\d+$","",re.sub(r"(?<=[A-Za-z0-9])e(?=[A-Z]{2})","-",normal(part))).strip("., ")
            for part in re.split(r"[|/]|(?<=[A-Za-z0-9])j(?=[A-Z])",stack)]


def assembly_results(method_text, pages):
    # Compare named end electrodes and the ordered internal layers. An abbreviated
    # methods stack may omit an interlayer that the results explicitly identify.
    stacks = re.compile(r"[A-Z][A-Za-z0-9–−-]*(?:(?:[|/]|j)[A-Z][A-Za-z0-9–−-]*){2,}")
    methods = [stack_layers(s) for s in stacks.findall(method_text)]
    results = []
    for page,sentences in pages:
        for i,s in enumerate(sentences):
            if not re.search(r"single.cell|full.cell|assembled cell",s,re.I):
                continue
            for printed in stacks.findall(s):
                layers = stack_layers(printed)
                for expected in methods:
                    interior = iter(layers[1:-1])
                    if layers[0] != expected[0] or layers[-1] != expected[-1] or not all(x in interior for x in expected[1:-1]):
                        continue
                    excerpt = " ".join(sentences[i:i+3])
                    if figures(excerpt) and re.search(r"power|I[–e-]V|current[- ]voltage",excerpt,re.I):
                        results.append({"page":page,"text":excerpt,"layers":layers})
    return results


def mentions_temperature(text):
    """Row-side explicit firing setting, excluding operating temperatures and comparators."""
    text = re.split(COMPARISON, normal(text), maxsplit=1)[0]
    values = set()
    for m in TEMP.finditer(text):
        left = text[max(0,m.start()-55):m.start()]
        right = text[m.end():m.end()+28]
        if (re.search(FIRING.pattern + r"(?:\s+(?:temperature|of|at|was|is|to|the)){0,5}\s*$",left,re.I)
            or re.match(r"^\s*[- ]?\s*(?:fir(?:ing|ed)|sinter(?:ing|ed))\b",right,re.I)):
            values.add(float(m[1]))
    return values


def series_anchor(sentences, index):
    """A figure/table explicitly introduced by the paragraph following preparation."""
    group = []
    for offset,sentence in enumerate(sentences[index+1:index+4],index+1):
        if FIRING.search(sentence) and TEMP.search(sentence):
            break
        group.append(sentence)
        if figures(sentence):
            following = sentences[offset+1:offset+2]
            return (" ".join(group), following[0] if following and not figures(following[0]) else "")
    return "", ""


def material_components(text):
    # Some embedded PDF fonts render punctuation between phase acronyms as a
    # lowercase letter. Require both phases for such a composite, not one token.
    return {tuple(m.groups()) for m in re.finditer(
        r"(?<![A-Za-z])([A-Z][A-Z0-9]{1,12})\s*(?:[+:|−–-]|[a-z](?=[A-Z]))\s*([A-Z][A-Z0-9]{1,12})(?![a-zA-Z])",text)}


def matches_components(pair, specimen, source):
    if not all(re.search(r"(?<![A-Za-z0-9])"+re.escape(phase)+r"(?![A-Za-z0-9])",specimen) for phase in pair):
        return False
    # A suffix on a composite (e.g. XY–ZT 82) identifies its formulation
    # within a series. Two shared phases alone cannot identify that specimen.
    family = re.escape(pair[0]) + r"\s*(?:[+:|−–-]|[a-z])\s*" + re.escape(pair[1])
    suffix = re.search(family + r"\s+(\d{2,3})\s+composite\b", normal(source))
    if not suffix:
        return True
    return bool(re.search(family + r"\s+" + suffix[1] + r"\b", specimen))


def normal(text):
    return unicodedata.normalize("NFKC", text).translate(str.maketrans({"−": "-", "‐": "-", "‑": "-", "–": "-", "\ufffe": ""}))


def cell_kind(text):
    if re.search(r"symmetr(?:ic|ical)|both (?:sides|surfaces|faces)|identical (?:[\w−–-]+ )?(?:electrode|cathode)s?\b", text, re.I):
        return "symmetric_cell"
    if re.search(r"single[- ]cell|full[- ]cell|anode[- ]support|anode.{0,12}electrolyte.{0,12}cathode", text, re.I):
        return "full_cell"
    return None


def quarantine(row, reason, confirmed=None):
    """Keep rejected electrode preparation values inspectable outside confirmed conditions."""
    rejected = {}
    def remove(node, parents):
        for key, value in list(node.items()):
            path = parents + [key]
            terms = "_".join(path).lower()
            if OTHER_PART.search(terms):
                continue
            if isinstance(value, dict):
                remove(value, path)
                if not value:
                    del node[key]
            elif (re.search(r"temperature|duration|atmosphere|gas|hold_time",key,re.I)
                  and ((re.search(r"cathode|electrode|assembly|fabrication|preparation",terms)
                        and (THERMAL_FIELD.search(terms) or (parents and re.search(r"fabrication|preparation",terms))))
                       or key in {"firing_temperature_C","firing_duration_h","firing_atmosphere"})):
                suffix = next((s for s in ("temperature_C","duration_h","atmosphere") if key.endswith(s)),None)
                subject = "assembly" if "assembly" in terms else "electrode"
                prefix = "comparator_" if "comparator" in terms else "comparison_" if "comparison" in terms else ""
                canon = prefix + subject + "_firing_" + (suffix or "")
                if confirmed and canon in confirmed and confirmed[canon] == value:
                    continue
                value = node.pop(key)
                if not confirmed or confirmed.get(".".join(path)) != value:
                    rejected[".".join(path)] = value
    remove(row["conditions"], [])
    if rejected:
        item = {"reason": reason, "fields": rejected}
        if item not in row.setdefault("preparation_review_candidates", []):
            row["preparation_review_candidates"].append(item)
    return bool(rejected)


def electrode_preparations(pages):
    output = []
    indexed = [(p["page"],re.split(r"(?<=[.!?;])(?<!Fig\.)(?<!Tab\.)\s+(?=[A-Z0-9])",
                                   " ".join(p["text"].split()))) for p in pages]
    microscopy = microscopy_context(indexed)
    for page_number, source_sentences in indexed:
        sentences = [normal(s) for s in source_sentences]
        for index, sentence in enumerate(sentences):
            heat = FIRING.search(sentence)
            if not heat:
                continue
            if re.search(r"(?:post[- ]test|after (?:aging|exposure|measurement|testing)|(?:stability|aging|exposure) (?:study|test))",sentence,re.I):
                continue
            caption = ""
            if MICROSCOPY.search(sentence):
                if figures(sentence):
                    caption = source_sentences[index]
                elif index and FIGURE.fullmatch(sentences[index-1].rstrip(". ")):
                    caption = source_sentences[index-1]+" "+source_sentences[index]
            pictured = [a for a in microscopy if caption and same_figure(figures(caption),a["text"])]
            temps = list(TEMP.finditer(sentence))
            if len(temps) != 1 or re.search(r"\d\s*(?:[-−–]|to|or)\s*$", sentence[:temps[0].start()], re.I):
                continue
            series = SERIES_PREFIX.search(sentence[:temps[0].start()])
            temperatures = [float(s) for s in re.findall(r"\d+(?:\.\d+)?",series[1])] if series else []
            temperatures.append(float(temps[0][1]))
            # Keep locally relevant sample preparation context. An intervening heat
            # treatment begins a new specimen/stage unless this sentence identifies it.
            preceding = []
            for earlier in reversed(sentences[max(0, index-3):index]):
                if FIRING.search(earlier) and TEMP.search(earlier):
                    break
                preceding.insert(0, earlier)
            context = " ".join([*preceding, sentence])
            layer = bool(LAYER.search(sentence) or (caption and pictured))
            if not layer and not NON_LAYER.search(sentence):
                layer = bool(preceding and CONTEXT_PREPARATION.search(preceding[-1]))
            if not layer:
                continue
            # A cathode mentioned as a purpose or comparison does not turn a fired
            # precursor, electrolyte pellet or test bar into a deposited electrode.
            deposition = re.search(r"spray\w*|print\w*|applied|deposit\w*|paint\w*|\bcoat\w*", sentence, re.I)
            before = sentence[:heat.start()]
            if not deposition and re.search(r"\b(?:electrolyte|anode)\s+(?:substrate|support|pellet|disk|layer)\b", before, re.I) and not re.search(r"\b(?:electrode|cathode)s?\b", before, re.I):
                continue
            if NON_LAYER.search(before) and not deposition and not re.search(r"(?:cathode|electrode) (?:film|layer|coating)\b", before, re.I):
                continue
            if re.search(r"\b(?:anode|electrolyte)\b.{0,35}\b(?:sintered|densified|fired)\b", sentence, re.I) and not deposition:
                continue
            def material_labels(s):
                return {word for word in SUBJECT.findall(normal(s)) if
                        (sum(c.isupper() for c in word) >= 2 or any(c.isdigit() for c in word))
                        and word not in EXCLUDE_ALIAS}
            labels = material_labels(sentence)
            if not labels:
                labels = material_labels(" ".join(preceding))
            # Time and gas must belong to this firing clause, not an earlier
            # drying step or the atmosphere used to measure performance.
            clause = re.split(r";|\b(?:then|subsequently)\b|,\s*(?:and|while)\s+(?=[A-Za-z])", sentence[heat.start():], maxsplit=1, flags=re.I)[0]
            if not TEMP.search(clause):
                continue
            settings = firing_time_and_gas(clause)
            nearby_kind = next((cell_kind(s) for s in reversed(sentences[max(0,index-6):index+1]) if cell_kind(s)), None)
            group, result_text = series_anchor(source_sentences,index)
            components = material_components(context)
            symmetric_assembly = fires_symmetric_device(sentence)
            assembly = bool(ASSEMBLY.search(sentence)) or symmetric_assembly
            assembly_scopes = assembly_results(sentence,indexed) if assembly else []
            for temperature in temperatures:
                output.append({
                    "candidate_id": f"p{page_number}-electrode-{len(output)+1}",
                    "step_role": "assembly_firing" if assembly else "electrode_layer_firing",
                    "page": page_number, "text": caption or source_sentences[index], "reported_operation": heat[0],
                    "context": context, "sample_labels": sorted(labels), "sample_components": sorted(components),
                    "series_anchor": group, "series_result": result_text, "cell_kind": nearby_kind,
                    "caption": caption, "microscopy_evidence": pictured if caption else [
                        a for a in microscopy if any(re.search(r"\b"+re.escape(label)+r"\b",a["text"]) for label in labels)],
                    "assembly_results": assembly_scopes,
                    "symmetric_assembly": symmetric_assembly,
                    "device_context": " ".join(sentences[max(0,index-5):index+3]) if symmetric_assembly else "",
                    "settings": {"electrode_firing_temperature_C": temperature, **settings},
                })
    return output


def reported_electrode_protocols(steps, pages):
    """Join a specimen-labelled fabrication step to a firing clause on its physical page."""
    from preparation_scope import source_quote_matches
    candidates = electrode_preparations(pages) if steps else []
    protocols = []
    for step in steps:
        if step.get("purpose") != "material_preparation":
            continue
        quote = step.get("quote") or ""
        if step.get("stage") == "cell_assembly" and fires_symmetric_device(quote) and "source_quote" not in step.get("missing_fields", []):
            protocols.append((step, []))
            continue
        if step.get("stage") != "electrode_fabrication":
            continue
        if not FIRING.search(normal(quote)) or not TEMP.search(normal(quote)):
            continue
        matches = [c for c in candidates if c["page"] == step["page"] and
                   c["step_role"] == "electrode_layer_firing" and not c["caption"] and
                   source_quote_matches(quote, c["text"])]
        protocols.append((step, matches))
    return protocols


def method_names_specimen(label, method, page, assignment=None):
    """Return the locally printed specimen name or a matching variable-composition formula."""
    text = normal(" ".join(page.split()))
    clause = normal(method)
    start = text.find(clause)
    if start < 0 or text.find(clause, start + 1) >= 0:
        return False
    preceding = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", text[:start].rstrip())
    context = " ".join(preceding[-4:] + [clause])
    if not assignment and re.search(r"(?<![\w.])" + re.escape(label) + r"(?!\w|\.\d)", context):
        return label
    # Match each chemical element in order, allowing a printed composition
    # variable where the specific specimen has a stoichiometric coefficient.
    # A different fixed coefficient or a different chemical element cannot match.
    atom = r"([A-Z][a-z]?)(\d+(?:\.\d+)?)?"
    suffix = re.search(r"[+-]δ$", label)
    formula = label[:suffix.start()] if suffix else label
    if not re.fullmatch("(?:" + atom + "){2,}", formula):
        return False
    variable = r"(?:\d+(?:\.\d+)?\s*[+-]\s*)?[xyz]"
    components = re.findall(atom, formula)
    atoms = [element + r"\s*(?:" + re.escape(amount) + "|(" + variable + r"))\s*" for element, amount in components]
    pattern = r"(?<![\w.])" + "".join(atoms) + (re.escape(suffix[0]) if suffix else "") + r"(?!\w|\.\d)"
    for match in re.finditer(pattern, context):
        expressions = [(expr.replace(" ", ""), Decimal(amount or "1"))
                       for (_, amount), expr in zip(components, match.groups()) if expr]
        if not expressions:
            continue
        if assignment:
            name, value = assignment
            for expr, coefficient in expressions:
                if expr[-1] != name:
                    break
                weight = Decimal(value)
                if len(expr) > 1:
                    constant = Decimal(expr[:-2])
                    weight = constant - weight if expr[-2] == "-" else constant + weight
                if weight != coefficient:
                    break
            else:
                return match[0].strip()
        else:
            return match[0].strip()
    return None


def single_electrode_subject(sample):
    """Read an identifier, one optional role and one optional composition assignment in any order."""
    text = normal(sample)
    assignments = list(ASSIGNMENT.finditer(text))
    if len(assignments) > 1:
        return None
    assignment = None
    if assignments:
        token = assignments[0]
        assignment = token["variable"], token["value"]
        text = text[:token.start()] + " " + text[token.end():]
    remaining, roles = ELECTRODE_ROLE.subn(" ", text)
    label = remaining.strip(" \n\r\t,:;")
    if roles > 1 or not re.fullmatch(ALIAS, label):
        return None
    return label, assignment


def bind_reported_electrode_step(row, protocols, pages):
    """Resolve a missing link for a single identified electrode in its reported cell."""
    # Earlier reading caches may contain an already linked, page-anchored
    # complete-cell firing under the electrode namespace. Correct only fields
    # attached to that operation and keep separately sourced layer treatments.
    previous = row.get("preparation_evidence") or {}
    method = previous.get("method") or {}
    if previous.get("step_role") == "electrode_layer_firing" and fires_symmetric_device(method.get("text", "")):
        from preparation_scope import source_quote_matches
        conditions = dict(row["conditions"])
        matches = [s for s, _ in protocols if s["stage"] == "cell_assembly" and s["page"] == method.get("page")
                   and source_quote_matches(s["quote"], method["text"])]
        if len(matches) == 1 and cell_kind(str(conditions.get("cell", conditions.get("cell_configuration", "")))) == "symmetric_cell":
            clause = normal(matches[0]["quote"])
            temperatures = TEMP.findall(clause)
            if len(temperatures) != 1:
                return row
            settings = {"electrode_firing_temperature_C": float(temperatures[0]), **firing_time_and_gas(clause)}
            for key, value in settings.items():
                if conditions.get(key) == value:
                    conditions.pop(key)
                conditions[key.replace("electrode_firing", "assembly_firing")] = value
            conditions["preparation_step_role"] = "assembly_firing"
            return dict(row, conditions=conditions, preparation_evidence={**previous, "step_role": "assembly_firing"})
    if ("electrode_preparation_binding" not in row.get("missing_conditions", []) or
            row.get("preparation_evidence") or row.get("measurement_subject_role") not in APPLICABLE or
            row.get("result_kind") not in {"scalar", "range"} or row.get("quantity_relation") or
            row.get("evidence_type") not in {"direct_measurement", "derived_from_measured_data"}):
        return row
    # Multiple specimens or sample modifiers need their own explicit assignment.
    subject = single_electrode_subject(row["sample"])
    if not subject:
        return row
    label, assignment = subject
    named = re.compile(r"(?<![\w.])" + re.escape(label) + r"(?!\w|\.\d)")
    config = row["conditions"].get("cell", row["conditions"].get("cell_configuration"))
    kind = cell_kind(str(config or ""))
    stack = symmetric_stack(normal(config)) if isinstance(config, str) else None
    if assignment:
        if (kind != "symmetric_cell" or not stack or stack[0] != label or
                re.search(r"\b(?:versus|vs|reference|control|comparator|compared)\b", config, re.I)):
            return row
    if not kind or (row["measurement_subject_role"] in {"symmetric_cell","full_cell"} and row["measurement_subject_role"] != kind):
        return row
    result_source = next((p["text"] for p in pages if p["page"] == row["page"]), "")
    anchor = row.get("measurement_evidence")
    if not named.search(normal(result_source)) or not isinstance(anchor, dict) or anchor.get("page") != row["page"]:
        return row
    eligible = [(s, cs) for s, cs in protocols if s["stage"] == "electrode_fabrication" and named.search(normal(s.get("sample") or ""))]
    if len(eligible) != 1:
        return row
    step, candidates = eligible[0]
    step_kind = cell_kind(step["sample"])
    firing_stack = symmetric_stack(normal(step["sample"]))
    if firing_stack:
        # A bare X | electrolyte | X is usable only if both device descriptions
        # agree, including the electrolyte or its explicitly printed alias.
        if (not stack or kind != "symmetric_cell" or step_kind == "full_cell"
                or stack[0] != label or firing_stack[0] != label or not (stack[1] & firing_stack[1])
                or re.search(r"\b(?:versus|vs|reference|control|comparator|compared|asymmetric)\b",
                             config + " " + step["sample"], re.I)):
            return row
        step_kind = "symmetric_cell"
    if (len(candidates) != 1 or candidates[0]["cell_kind"] != kind or
            step_kind != kind or
            re.search(r"\b(?:control|reference|variant|batch|comparator)\b", step["sample"], re.I) or
            re.search(r"(?i:\b(?:cells?|specimens?|batches|samples?)\s+)(?:[A-Z]\d*|\d+)\b", step["sample"]) or
            not any(isinstance(e, dict) and e.get("page") == step["page"] for e in row["evidence"])):
        return row
    c = candidates[0]
    if c["sample_labels"] and not any(method_names_specimen(label, name, name) for name in c["sample_labels"]):
        return row
    method_page = next((p["text"] for p in pages if p["page"] == c["page"]), "")
    formula = method_names_specimen(label, c["text"], method_page, assignment)
    if not formula:
        return row
    settings = dict(c["settings"])
    declared_gas = step.get("conditions", {}).get("atmosphere")
    if isinstance(declared_gas, str) and re.fullmatch(r"(?:static|dry|ambient|flowing)\s+" +
            re.escape(settings.get("electrode_firing_atmosphere", "undefined")), declared_gas, re.I) and re.search(
            r"\b" + re.escape(declared_gas) + r"\b", c["text"], re.I):
        settings["electrode_firing_atmosphere"] = declared_gas
    if any(key in row["conditions"] and row["conditions"][key] != value for key, value in settings.items()):
        return row
    method = {"page": c["page"], "text": c["text"]}
    missing = [m for m in row["missing_conditions"] if m != "electrode_preparation_binding"]
    for key in ("electrode_firing_duration_h", "electrode_firing_atmosphere"):
        if key not in settings and key not in missing:
            missing.append(key)
    proof = {"candidate_id": c["candidate_id"], "step_role": c["step_role"], "sample_labels": [label],
             "reported_operation": c["reported_operation"], "method": method, "applies_to": anchor}
    if assignment:
        proof["composition_assignment"] = {"variable": assignment[0], "value": assignment[1],
                                          "source": {"page": c["page"], "text": formula}}
    return dict(row, conditions={**row["conditions"], **settings, "preparation_step_role": c["step_role"]},
                missing_conditions=missing, evidence=row["evidence"] + ([method] if method not in row["evidence"] else []),
                preparation_evidence=proof)


def apply_preparations(result, preparations, page_count):
    for row in result["records"]:
        links = row.pop("electrode_preparation_links", [])
        role = row.get("measurement_subject_role")
        if role not in APPLICABLE:
            continue
        result_page = row.get("page")
        result_anchor = next((loc for loc in [row.get("measurement_evidence"), *row.get("evidence", [])]
                              if isinstance(loc, dict) and loc.get("page") == result_page and loc.get("text")), None)
        if type(result_page) is not int or not 1 <= result_page <= page_count or not result_anchor:
            continue
        conditions = row["conditions"]
        sample = normal(str(row.get("sample", "")))
        configuration = conditions.get("cell", conditions.get("cell_configuration", ""))
        cell = json.dumps(configuration, ensure_ascii=False)
        kind = role if role in {"full_cell", "symmetric_cell"} else cell_kind(sample + " " + cell)
        if not kind and isinstance(configuration,str):
            layers = [s.strip() for s in re.split(r"[|/]",configuration)]
            if len(layers) == 3 and layers[0] and layers[0] == layers[-1]:
                kind = "symmetric_cell"
        specimen = sample + " " + str(conditions.get("specimen", ""))
        if not kind and re.search(r"\b(?:dense|sintered|pressed|rectangular|bulk) (?:bar|pellet|specimen)\b", specimen, re.I):
            quarantine(row, "electrode layer treatment does not apply to the bulk specimen")
            continue
        identity = normal(sample + " " + str(row.get("role_evidence", {}).get("text", "")))
        requested = set(link for link in links if isinstance(link, str)) if isinstance(links, list) else set()
        result_texts = [e["text"] for e in [row.get("measurement_evidence"), *row.get("evidence",[])]
                        if isinstance(e,dict) and e.get("page") == result_page and isinstance(e.get("text"),str)]
        refs = figures(" ".join(result_texts))
        imaging = MICROSCOPY.search(str(conditions.get("method",""))+" "+" ".join(result_texts)) is not None
        matched_scopes = {}
        possible = []
        for candidate in preparations:
            if kind and candidate["cell_kind"] and candidate["cell_kind"] != kind:
                continue
            if candidate.get("symmetric_assembly"):
                stack = symmetric_stack(str(configuration))
                context = candidate["device_context"]
                if kind != "symmetric_cell" or not stack or not any(
                        re.search(r"(?<![\w.])"+re.escape(phase)+r"(?![\w.])",context) for phase in stack[1]):
                    continue
                if stack[0] not in candidate["sample_labels"]:
                    continue
            elif candidate["step_role"] == "assembly_firing":
                if role != "full_cell" or not isinstance(configuration,str):
                    continue
                scopes = [a for a in candidate["assembly_results"] if a["page"] == result_page
                          and same_figure(refs,a["text"]) and a["layers"] == stack_layers(configuration)]
                if scopes:
                    matched_scopes[candidate["candidate_id"]] = scopes[0]
                    possible.append(candidate)
                continue
            if candidate.get("caption") and (not imaging or not same_figure(refs,candidate["caption"])):
                continue
            # Match the prepared phase name/alias on the result side, never
            # an electrolyte label found somewhere else in the cell stack.
            matches = [label for label in candidate["sample_labels"]
                       if re.search(r"(?<![A-Za-z0-9])"+re.escape(label)+r"(?![A-Za-z0-9])", identity)]
            paired = any(matches_components(pair,sample,candidate["text"]) for pair in candidate.get("sample_components",[]))
            if not matches and not paired:
                continue
            if imaging:
                scopes = [a for a in candidate.get("microscopy_evidence",[]) if same_figure(refs,a["text"])]
                if scopes and (candidate.get("caption") or (kind and kind == candidate["cell_kind"])):
                    matched_scopes[candidate["candidate_id"]] = scopes[0]
            possible.append(candidate)
        captions = [c for c in possible if c.get("caption") and same_figure(refs,c["caption"])]
        if captions:
            possible = captions
        series = [c for c in possible if refs & figures(c.get("series_anchor",""))]
        other_series = (not series and refs and any(refs & figures(c.get("series_anchor","")) for c in preparations)
                        and possible and all(c.get("series_anchor") for c in possible))
        if series:
            possible = series
        elif other_series:
            possible = []
        multiple = len(possible) > 1
        if multiple:
            temperatures = set.union(set(),*(mentions_temperature(t) for t in result_texts))
            if series:
                # Check the source's printed primary result as well as the reader's
                # result locator. A comparator or a numerically equal test temperature
                # is not evidence for the target electrode's firing setting.
                source_temperatures = set()
                for c in series:
                    paragraph = re.split(COMPARISON,normal(c["series_result"]),maxsplit=1)[0]
                    numbers = [float(n) for n in re.findall(r"(?<![\w.])\d+(?:\.\d+)?(?![\w.])",paragraph)]
                    if row.get("value") in numbers:
                        source_temperatures.update(mentions_temperature(paragraph))
                if source_temperatures:
                    temperatures = (temperatures & source_temperatures) if temperatures else source_temperatures
            possible = [c for c in possible if c["settings"]["electrode_firing_temperature_C"] in temperatures]
        linked = [c for c in possible if c["candidate_id"] in requested]
        test_context = " ".join(str(v) for v in (row.get("evidence"), row.get("measurement_evidence"),
                                                 conditions.get("method"), conditions.get("normalization")))
        if len(possible) == 1 and (linked or series or possible[0]["candidate_id"] in matched_scopes):
            selected = possible[0]
        elif (not requested and len(possible) == 1 and kind and possible[0]["cell_kind"] == kind
              and (role in {"full_cell", "symmetric_cell"} or
                   re.search(r"\b(?:EIS|impedance|ASR|polarization resistance|power densit\w*)\b", test_context, re.I)
                   or (possible[0]["page"] == result_page and re.search(r"\bporous\b",possible[0]["text"],re.I)
                       and re.search(r"\bporous\b",str(row.get("value")),re.I)))):
            selected = possible[0]
        else:
            rejected = quarantine(row, "electrode preparation or configuration binding unresolved") if preparations or requested else False
            if requested or multiple or rejected or other_series:
                missing = row.setdefault("missing_conditions", [])
                if "electrode_preparation_binding" not in missing:
                    missing.append("electrode_preparation_binding")
            continue
        fields = dict(selected["settings"])
        if selected["step_role"] == "assembly_firing":
            fields = {k.replace("electrode_firing","assembly_firing"):v for k,v in fields.items()}
        comparator_source = None
        comparator = configuration.get("comparator") if isinstance(configuration,dict) else None
        if isinstance(comparator,str) and isinstance(configuration.get("tested"),str):
            comparator_kind = cell_kind(comparator)
            if comparator_kind and comparator_kind != kind and re.search(r"compar|versus",str(row.get("measurement_evidence")),re.I):
                alternatives = [c for c in preparations if c["cell_kind"] == comparator_kind and not c.get("caption")
                                and any(re.search(r"\b"+re.escape(label)+r"\b",normal(comparator)) for label in c["sample_labels"])]
                if len(alternatives) == 1:
                    other = alternatives[0]
                    fields.update({"comparator_"+k:v for k,v in other["settings"].items()})
                    comparator_source = {"page":other["page"],"text":other["text"]}
        if series and selected["series_result"]:
            comparison = re.split(COMPARISON,normal(selected["series_result"]),maxsplit=1)
            if len(comparison) == 2:
                comparator = mentions_temperature(comparison[1])
                if len(comparator) == 1 and comparator.issubset({
                    c["settings"]["electrode_firing_temperature_C"] for c in series
                }):
                    fields["comparison_electrode_firing_temperature_C"] = comparator.pop()
        conflicting = [k for k, v in fields.items() if conditions.get(k) is not None and conditions[k] != v]
        if conflicting:
            quarantine(row, "reader condition conflicts with linked preparation source",fields)
            row.setdefault("missing_conditions", []).append("electrode_preparation_binding")
        # A linked step is authoritative for the fields documented there.
        # Quarantine alternative spellings/nested conditions (including a gas
        # copied from a different cell) before restoring its canonical values.
        else:
            quarantine(row, "replaced by source-anchored electrode preparation",fields)
            missing = row.get("missing_conditions",[])
            if "electrode_preparation_binding" in missing:
                missing.remove("electrode_preparation_binding")
        conditions.update(fields)
        conditions["preparation_step_role"] = selected["step_role"]
        prefix = "assembly_firing" if selected["step_role"] == "assembly_firing" else "electrode_firing"
        absent = [k for k in (prefix+"_duration_h",prefix+"_atmosphere") if k not in fields]
        missing = row.setdefault("missing_conditions", [])
        for field in absent:
            if field not in missing:
                missing.append(field)
        method = {"page": selected["page"], "text": selected["text"]}
        row["preparation_evidence"] = {"candidate_id": selected["candidate_id"], "step_role": selected["step_role"],
                                       "sample_labels": selected["sample_labels"], "method": method,
                                       "applies_to": result_anchor}
        row["preparation_evidence"]["reported_operation"] = selected["reported_operation"]
        if comparator_source:
            row["preparation_evidence"]["comparator_method"] = comparator_source
            if comparator_source not in row["evidence"]:
                row["evidence"].append(comparator_source)
        if selected["candidate_id"] in matched_scopes:
            specimen_source = matched_scopes[selected["candidate_id"]]
            scope = {key:specimen_source[key] for key in ("page","text")}
            row["preparation_evidence"]["specimen"] = scope
            if scope not in row["evidence"]:
                row["evidence"].append(scope)
        if method not in row["evidence"]:
            row["evidence"].append(method)
        if series:
            anchor = {"page": selected["page"], "text": selected["series_anchor"]}
            row["preparation_evidence"]["series"] = anchor
            if anchor not in row["evidence"]:
                row["evidence"].append(anchor)
            if selected["series_result"]:
                primary = {"page": selected["page"], "text": selected["series_result"]}
                row["preparation_evidence"]["series_result"] = primary
