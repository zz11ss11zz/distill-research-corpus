"""Ground preparation quotations and distinguish material production from test preparation."""
import re
import unicodedata

from evidence_audit import digest


GROUPS = ("preparation_steps", "test_preparation_steps", "pending_preparation_steps")
MATERIAL_STAGES = {"material_synthesis", "electrode_fabrication", "cell_assembly"}


def typeset(text, join_wrapped_words=False):
    # Match equivalent glyphs only. Preserve case, decimal points, signs, units
    # and numeric boundaries; do not substitute a guessed OCR character.
    text = re.sub(r"[◦˚]\s*(?=[CF]\b)", "°", text)
    s = unicodedata.normalize("NFKC", text).translate(str.maketrans({
        "−": "-", "–": "-", "‑": "-", "‐": "-", "∼": "~", "\u00ad": "", "⋅": "·",
    }))
    if join_wrapped_words:
        s = re.sub(r"(?<=[^\W\d_])-\s*\n\s*(?=[a-z])", "", s)
    return s


def source_quote_matches(quote, page_text):
    if not isinstance(quote, str) or not quote.strip() or not page_text:
        return False
    needle_text = typeset(quote, True).strip()
    needle = re.sub(r"\s+", "", needle_text)
    if not needle:
        return False
    for join in (False, True):
        source = typeset(page_text, join)
        indices = [i for i, char in enumerate(source) if not char.isspace()]
        compact = "".join(source[i] for i in indices)
        start = compact.find(needle)
        while start >= 0:
            low, high = indices[start], indices[start + len(needle) - 1] + 1
            before, after = source[low-1:low] if low else "", source[high:high+1]
            left_boundary = not (before.isalnum() and needle[0].isalnum())
            right_boundary = not (after.isalnum() and needle[-1].isalnum())
            # An unsigned positive number is not a substring of a signed
            # number or decimal fraction. Quoted text may end at punctuation.
            if needle[0].isdigit() and re.search(r"(?:[+\-]|\d\.)\s*$", source[:low]):
                left_boundary = False
            if needle[-1].isdigit() and re.match(r"\.\d", source[high:]):
                right_boundary = False
            # Joining layout gaps must not turn two adjacent numbers into one.
            original = source[low:high]
            num_gaps = r"(?<=\d)\s+(?=\d)"
            if left_boundary and right_boundary and (
                re.sub(r"\s+", "", re.sub(num_gaps, "|", original))
                == re.sub(r"\s+", "", re.sub(num_gaps, "|", needle_text))
            ):
                return True
            start = compact.find(needle, start+1)
    return False


def specimen_description(step, page_text):
    """Return the original test sentence when it gives geometry without a preparation action."""
    quote = step.get("quote")
    if not isinstance(quote, str) or not page_text:
        return None
    shape = r"\b(?:bars?|coupons?|pellets?|strips?|dis[ck]s?|rods?|films?|foils?|plates?|cylinders?|specimens?|samples?|wires?)\b|试片|试样|样条"
    geometry = r"\b(?:dimensions?|diameters?|thick(?:ness)?|width|length|gauge|rectangular|cylindrical)\b|\d\s*(?:[unmµμc]?m\s*)?[×x]\s*\d|尺寸|直径|厚度"
    if not (re.search(shape, quote, re.I) and re.search(geometry, quote, re.I)):
        return None
    test_use = r"\b(?:measur(?:ed|ement|ements)|test(?:ed|s|ing)|characteri[sz](?:ed|ation)|evaluated)\b|\b(?:tensile|conductivity|diffraction|microscopy|flexural)\s+(?:specimens?|samples?|coupons?)\b|测试|测量|表征"
    # A participle describing the specimen (such as a polished foil) differs
    # from a reported action on it (the foil was polished, or polished for 5 min).
    process = (r"(?:sinter|press|fire|firing|cast|cut|polish|machin|form|roll|fabricat|produc|prepar|deposit|anneal|"
               r"extrud|punch|mill|section|compact|grow|grew|coat|print|sputter|calcin|mou?ld|stamp|etch|drie|quench)\w*")
    action = (rf"\b(?:(?:was|were|are|is|we|then|subsequently|by)\s+(?:(?:\w+ly|hot|cold)\s+)?{process}\b"
              rf"|{process}\s+(?:at|for|into|from|under|to (?:form|produce|obtain))\b)|压制成|烧结温度|经.{0,12}烧结")
    evidence = None
    for sentence in re.split(r"(?<=[.!?。；;])\s+", page_text):
        if not source_quote_matches(quote, sentence):
            continue
        words = typeset(sentence, True)
        if not re.search(test_use, words, re.I) or re.search(action, words, re.I):
            return None
        evidence = sentence.strip()
    return evidence


def test_preparation_cues(step):
    # Interpret the object and purpose together. Electrodes, wires, coating,
    # silver and heating can occur in both fabrication and test preparation.
    details = " ".join(str(step.get(k) or "") for k in ("sample", "method", "quote")).lower()
    action = str(step.get("method") or "").lower()
    fixture = re.search(r"\b(?:wires?|leads?|probe tips?|contacts?|current collectors?)\b|引线|接触点", details)
    attach = re.search(r"\b(?:attach|connect|bond|wire|paint|apply|deposit|coat|mount)\w*\b|接线|连接|涂覆", action)
    test = re.search(r"\b(?:four[- ]probe|conductivity (?:tests?|measurements?|contacts?|eis|specimens?)|reference pellets?|voltage contacts?|probe station)\b|四探针|测量接触|测试接线", details)
    if fixture and attach and test:
        return True
    # A conductive contact on a reference specimen can itself be called an electrode.
    contact_electrode = re.search(r"\b(?:paste|metal|film)s?\b.*\b(?:act|serve) as electrodes?", details)
    if attach and contact_electrode and test:
        return True
    characterize = re.search(r"\b(?:sem|tem|microscop\w*|characterization|spectroscop\w*|metallograph\w*)\b|显微|表征", details)
    section = re.search(r"\b(?:cut|cleav|polish|section|microtom|lamella|fractur)\w*\b|切片|截面抛光", action)
    if section and characterize:
        return True
    specimen = re.search(r"\b(?:bars?|coupons?|pellets?|test pieces?|discs?|disks?)\b|样条|试片", details)
    explicit_purpose = re.search(r"(?:\bfor\b|\bto (?:permit|allow|enable)\b).{0,70}\b(?:four[- ]probe|conductivity (?:measurements?|comparison)|xrd|microscopy|characterization|tensile test)", action)
    return bool(specimen and explicit_purpose)


def purpose_of(step):
    stated, stage = step.get("purpose"), step.get("stage")
    inferred_test = test_preparation_cues(step)
    if stated == "test_preparation" or stage == "test_preparation":
        if stated == "material_preparation":
            return "unresolved", "conflicting_preparation_purpose"
        return "test_preparation", None
    if stated == "material_preparation":
        if inferred_test:
            return "unresolved", "conflicting_preparation_purpose"
        return "material_preparation", None
    if stated is not None and stated != "unresolved":
        return "unresolved", "unrecognized_preparation_purpose"
    if inferred_test:
        return "test_preparation", None
    if stated is None and stage in MATERIAL_STAGES:
        return "material_preparation", None
    return "unresolved", "preparation_purpose"


def alternate_pages(pdf_path, numbers):
    if pdf_path is None or not numbers:
        return {}
    try:
        import pypdfium2 as pdfium
    except ImportError:
        return {}
    texts = {}
    try:
        with pdfium.PdfDocument(pdf_path) as original:
            for number in numbers:
                page = original[number - 1]
                try:
                    textpage = page.get_textpage()
                    try:
                        texts[number] = textpage.get_text_bounded()
                    finally:
                        textpage.close()
                finally:
                    page.close()
    except (OSError, ValueError, IndexError, pdfium.PdfiumError):
        pass  # Original page-text verification remains in effect.
    return texts


def recover_method_modifier(step, sources):
    """Recover a single omitted process qualifier only with full page support."""
    quote = step.get("quote")
    if not isinstance(quote, str) or len(quote.split()) < 6:
        return step
    operation = r"\b(?:pressing|milling|grinding|mixing|compaction|coating|sintering|casting|rolling)\b"
    modifier = r"\b(dry|wet|hot|cold|uniaxial|isostatic|ball|screen|spin|dip|tape)\s+"
    matches = {}
    for source in sources:
        if not source:
            continue
        for printed in re.finditer(modifier + "(" + operation + ")", typeset(source, True), re.I):
            for token in re.finditer(operation, quote, re.I):
                if token[0] != printed[2]:
                    continue
                expanded = quote[:token.start()] + printed[1] + " " + quote[token.start():]
                if source_quote_matches(expanded, source):
                    matches[expanded] = (token[0], printed[1])
    if len(matches) != 1:
        return step
    expanded, (action, qualifier) = next(iter(matches.items()))
    method = step.get("method")
    updated = dict(step, reader_quote=quote, quote=expanded)
    if isinstance(method, str) and method.lower().strip() == action.lower():
        updated.update(reader_method=method, method=qualifier + " " + action,
                       missing_fields=[k for k in step.get("missing_fields", [])
                                       if k.lower().replace("_", " ") != action.lower() + " type"])
    return updated


def classify_steps(steps, doc, known, pdf_path=None):
    pages = {p["page"]: p.get("text") or "" for p in doc["pages"]}
    groups = {k: {} for k in GROUPS}
    checks = {}
    for step in steps:
        if isinstance(step, dict) and type(step.get("page")) is int and isinstance(step.get("quote"), str):
            number, quote = step["page"], step["quote"]
            if number in pages and (number, quote) not in checks:
                checks[number, quote] = source_quote_matches(quote, pages[number])
    alt = alternate_pages(pdf_path, {n for (n, q), matched in checks.items() if not matched})
    for step in steps:
        if not isinstance(step, dict) or type(step.get("page")) is not int or step["page"] not in pages:
            raise ValueError("Invalid preparation source page")
        missing = step.get("missing_fields", [])
        if not isinstance(missing, list) or not all(isinstance(g, str) for g in missing):
            raise ValueError("Invalid preparation missing_fields")
        if not isinstance(step.get("inputs"), list) or not isinstance(step.get("conditions"), dict):
            raise ValueError("Preparation requires inputs and conditions")
        page = step["page"]
        original_quote = step.get("quote")
        if (isinstance(original_quote, str) and not checks.get((page, original_quote))
                and not source_quote_matches(original_quote, alt.get(page))):
            step = recover_method_modifier(step, [pages[page], alt.get(page)])
            if step["quote"] != original_quote:
                checks[page, step["quote"]] = True
                missing = step.get("missing_fields", [])
        gaps = set(missing)
        for field in ("sample", "method", "quote"):
            if not isinstance(step.get(field), str) or not known(step[field]):
                gaps.add(field)
        if step.get("stage") not in MATERIAL_STAGES | {"test_preparation"}:
            gaps.add("stage")
        quote = step.get("quote") if isinstance(step.get("quote"), str) else ""
        if checks.get((step["page"], quote)) or source_quote_matches(quote, alt.get(step["page"])):
            gaps.discard("source_quote")
        else:
            gaps.add("source_quote")
        description = specimen_description(step, pages[step["page"]])
        if description is None and step["page"] in alt:
            description = specimen_description(step, alt[step["page"]])
        if description:
            purpose, issue = "test_preparation", None
        else:
            purpose, issue = purpose_of(step)
        if issue:
            gaps.add(issue)
        group = {"material_preparation": "preparation_steps", "test_preparation": "test_preparation_steps",
                 "unresolved": "pending_preparation_steps"}[purpose]
        row = dict(step, purpose=purpose, source_sha256=doc["sha256"], source_id=doc["source_id"],
                   source_path=doc["path"], missing_fields=sorted(gaps),
                   status="preparation_fields_missing" if gaps else "machine_extracted")
        if step.get("purpose") is not None and purpose != step["purpose"]:
            row["reader_purpose"] = step["purpose"]
        if description:
            row.update(record_kind="test_specimen_description", reader_method=step.get("method"), method=None,
                       method_status="not_reported_in_cited_passage",
                       specimen_description_evidence={"page": step["page"], "text": description})
        groups[group][digest(row)] = row
    return {k: list(rows.values()) for k, rows in groups.items()}
