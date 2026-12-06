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


def normal(text):
    return unicodedata.normalize("NFKC", text).translate(str.maketrans({"−": "-", "‐": "-", "‑": "-", "–": "-", "\ufffe": ""}))


def cell_kind(text):
    if re.search(r"symmetr(?:ic|ical)|both (?:sides|surfaces|faces)|identical electrodes", text, re.I):
        return "symmetric_cell"
    if re.search(r"single[- ]cell|full[- ]cell|anode[- ]support|anode.{0,12}electrolyte.{0,12}cathode", text, re.I):
        return "full_cell"
    return None


def quarantine(row, reason):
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
            elif ((THERMAL_FIELD.search(terms) or
                   (parents and re.search(r"fabrication|electrode_preparation|cathode_preparation", terms)
                    and re.search(r"temperature|duration|atmosphere|gas|hold_time", key, re.I)))
                  and re.search(r"cathode|electrode|fabrication|preparation", terms)) or (key in {
                      "firing_temperature_C", "firing_duration_h", "firing_atmosphere"}):
                rejected[".".join(path)] = node.pop(key)
    remove(row["conditions"], [])
    if rejected:
        row.setdefault("preparation_review_candidates", []).append({"reason": reason, "fields": rejected})
    return bool(rejected)


def electrode_preparations(pages):
    output = []
    for page in pages:
        source_sentences = re.split(r"(?<=[.!?;])\s+(?=[A-Z0-9])", " ".join(page["text"].split()))
        sentences = [normal(s) for s in source_sentences]
        for index, sentence in enumerate(sentences):
            heat = FIRING.search(sentence)
            if not heat:
                continue
            temps = list(TEMP.finditer(sentence))
            if len(temps) != 1 or re.search(r"\d\s*(?:[-−–]|to|or|and)\s*$", sentence[:temps[0].start()], re.I):
                continue
            # Keep locally relevant sample preparation context. An intervening heat
            # treatment begins a new specimen/stage unless this sentence identifies it.
            preceding = []
            for earlier in reversed(sentences[max(0, index-3):index]):
                if FIRING.search(earlier) and TEMP.search(earlier):
                    break
                preceding.insert(0, earlier)
            context = " ".join([*preceding, sentence])
            layer = bool(LAYER.search(sentence))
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
            settings = {"electrode_firing_temperature_C": float(temps[0][1])}
            # Time and gas must belong to this firing clause, not an earlier
            # drying step or the atmosphere used to measure performance.
            clause = re.split(r";|\b(?:then|subsequently)\b|,\s*(?:and|while)\b", sentence[heat.start():], maxsplit=1, flags=re.I)[0]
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
            output.append({
                "candidate_id": f"p{page['page']}-electrode-{len(output)+1}",
                "step_role": "electrode_layer_firing", "page": page["page"], "text": source_sentences[index],
                "context": context, "sample_labels": sorted(labels),
                "cell_kind": nearby_kind, "settings": settings,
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
        cell = json.dumps(conditions.get("cell", conditions.get("cell_configuration", "")), ensure_ascii=False)
        kind = role if role in {"full_cell", "symmetric_cell"} else cell_kind(sample + " " + cell)
        specimen = sample + " " + str(conditions.get("specimen", ""))
        if not kind and re.search(r"\b(?:dense|sintered|pressed|rectangular|bulk) (?:bar|pellet|specimen)\b", specimen, re.I):
            quarantine(row, "electrode layer treatment does not apply to the bulk specimen")
            continue
        identity = normal(sample + " " + str(row.get("role_evidence", {}).get("text", "")))
        requested = set(link for link in links if isinstance(link, str)) if isinstance(links, list) else set()
        possible = []
        for candidate in preparations:
            if kind and candidate["cell_kind"] and candidate["cell_kind"] != kind:
                continue
            # Match the prepared phase name/alias on the result side, never
            # an electrolyte label found somewhere else in the cell stack.
            matches = [label for label in candidate["sample_labels"]
                       if re.search(r"(?<![A-Za-z0-9])"+re.escape(label)+r"(?![A-Za-z0-9])", identity)]
            if not matches:
                continue
            possible.append(candidate)
        linked = [c for c in possible if c["candidate_id"] in requested]
        existing = conditions.get("electrode_firing_temperature_C")
        multiple = len(possible) > 1
        if multiple:
            # An explicit result-side temperature can disambiguate otherwise
            # identical samples, e.g. two electrodes fired at different settings.
            temperatures = [float(m[1]) for m in TEMP.finditer(result_anchor["text"])]
            possible = [c for c in possible if existing in temperatures and c["settings"]["electrode_firing_temperature_C"] == existing]
            linked = [c for c in linked if c in possible]
        test_context = " ".join(str(v) for v in (row.get("evidence"), row.get("measurement_evidence"),
                                                 conditions.get("method"), conditions.get("normalization")))
        if len(linked) == 1 and len(possible) == 1:
            selected = linked[0]
        elif (not requested and len(possible) == 1 and kind and possible[0]["cell_kind"] == kind
              and (role in {"full_cell", "symmetric_cell"} or
                   re.search(r"\b(?:EIS|impedance|ASR|polarization resistance|power densit\w*)\b", test_context, re.I))):
            selected = possible[0]
        else:
            rejected = quarantine(row, "electrode preparation or configuration binding unresolved") if preparations or requested else False
            if requested or multiple or rejected:
                missing = row.setdefault("missing_conditions", [])
                if "electrode_preparation_binding" not in missing:
                    missing.append("electrode_preparation_binding")
            continue
        fields = selected["settings"]
        conflicting = [k for k, v in fields.items() if conditions.get(k) is not None and conditions[k] != v]
        if conflicting:
            quarantine(row, "reader condition conflicts with linked preparation source")
            row.setdefault("missing_conditions", []).append("electrode_preparation_binding")
        # A linked step is authoritative for the fields documented there.
        # Quarantine alternative spellings/nested conditions (including a gas
        # copied from a different cell) before restoring its canonical values.
        else:
            quarantine(row, "replaced by source-anchored electrode preparation")
        conditions.update(fields)
        conditions["preparation_step_role"] = selected["step_role"]
        absent = [k for k in ("electrode_firing_duration_h", "electrode_firing_atmosphere") if k not in fields]
        missing = row.setdefault("missing_conditions", [])
        for field in absent:
            if field not in missing:
                missing.append(field)
        method = {"page": selected["page"], "text": selected["text"]}
        row["preparation_evidence"] = {"candidate_id": selected["candidate_id"], "step_role": selected["step_role"],
                                       "sample_labels": selected["sample_labels"], "method": method,
                                       "applies_to": result_anchor}
        if method not in row["evidence"]:
            row["evidence"].append(method)
