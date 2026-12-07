"""Bind source-reported electrode-layer firing to results on the same prepared specimen."""
import json
import re
import unicodedata


FIRING = re.compile(r"\b(?:fir(?:ed|ing)|co[- ]?fir(?:ed|ing)|sinter(?:ed|ing)|anneal(?:ed|ing)|calcin(?:ed|ation)|baked|heat[- ]treated)\b", re.I)
TEMP = re.compile(r"(?<![\w.])([0-9]+(?:\.[0-9]+)?)\s*(?:[°◦]\s*C|℃|/C176C|\x05C)(?![A-Z])")
HOLD = re.compile(r"\b(?:for\s+)?([0-9]+(?:\.[0-9]+)?)\s*(h(?:ours?|rs?)?|min(?:utes?)?|s(?:ec(?:onds?)?)?)\b", re.I)
GAS = re.compile(r"\b(?:in|under)\s+(?:an? |the |flowing |ambient |dry |static )*(air|oxygen|argon|nitrogen|Ar|O2|N2)\b", re.I)
LAYER = re.compile(r"\b(?:cathod(?:e|es|ic)|electrod(?:e|es)|coated|screen[- ]print\w*|paint\w*|spray\w*|printed|deposited)\b|slurr\w+.{0,65}\bapplied\b", re.I)
NON_LAYER = re.compile(r"\b(?:precursors?|powders?|bars?|compacts?|pellets?|bilayers?|disks?|mixtures?)\b", re.I)
CONTEXT_PREPARATION = re.compile(r"\b(?:ink|slurry|paste|printed|coated|deposited|electrodes?|cathodes?)\b", re.I)
ALIAS = r"[A-Z][A-Za-z0-9.₀-₉δ+\-−‑–]{1,64}"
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
            settings = {}
            # Time and gas must belong to this firing clause, not an earlier
            # drying step or the atmosphere used to measure performance.
            clause = re.split(r";|\b(?:then|subsequently)\b|,\s*(?:and|while)\s+(?=[A-Za-z])", sentence[heat.start():], maxsplit=1, flags=re.I)[0]
            if not TEMP.search(clause):
                continue
            holds = list(HOLD.finditer(clause))
            if len(holds) == 1:
                unit = holds[0][2].lower()
                settings["electrode_firing_duration_h"] = float(holds[0][1]) / (60 if unit.startswith("m") else 3600 if unit.startswith("s") else 1)
            gases = set(GAS.findall(clause))
            if len(gases) == 1:
                settings["electrode_firing_atmosphere"] = gases.pop()
            nearby_kind = next((cell_kind(s) for s in reversed(sentences[max(0,index-6):index+1]) if cell_kind(s)), None)
            group, result_text = series_anchor(source_sentences,index)
            components = material_components(context)
            assembly = bool(ASSEMBLY.search(sentence))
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
                    "settings": {"electrode_firing_temperature_C": temperature, **settings},
                })
    return output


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
            if candidate["step_role"] == "assembly_firing":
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
