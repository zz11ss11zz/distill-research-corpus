"""Extract a measured pore area fraction for an identified 2D image region."""
import re

from sofc_scoped_observations import normalize


PROPERTY = r"(?:porosity|(?:void|pore) area fraction|area fraction of (?:pores|voids))"
REGION = re.compile(
    r"\b(?:regions? of interest|ROI|(?:selected|imaged|segmented|analy[sz]ed|cropped|outlined) "
    r"(?:regions?|areas?|sections?|fields?)|(?:2D|two-dimensional) (?:sections?|images?))\b", re.I)
METHOD = re.compile(
    r"\b(?:binary (?:SEM )?image|binar(?:ized|ised|ization|isation)|"
    r"black[- ](?:and[- ])?white|segment(?:ed|ation)|threshold(?:ed|ing)|pixel counting)\b", re.I)
IMAGE = re.compile(r"\b(?:SEM|micrographs?|images?|microscop\w+|pixels?|cross[- ]sections?)\b", re.I)
PLANE = re.compile(r"\b(?:2[- ]?D|two[- ]dimensional|planar|micrographs?|cross[- ]section\w*|"
                   r"area fraction|pixel counting)\b", re.I)
VOLUME = re.compile(r"\b(?:3[- ]?D|three[- ]dimensional|volum(?:e|etric)|tomogr\w*|voxels?)\b", re.I)
THREE_AXES = re.compile(r"\d(?:\.\d+)?\s*(?:[μµu]m|nm|mm)?\s*[×x]\s*"
                        r"\d+(?:\.\d+)?\s*(?:[μµu]m|nm|mm)?\s*[×x]\s*\d")
ROLE = re.compile(r"\b(cathode|anode|electrolyte|electrode)\b", re.I)
ROI_ID = re.compile(r"\b(?:ROI|region|field)\s+(?:no\.?\s*)?([A-Z](?![a-z])|\d+)\b")
EXTERNAL = re.compile(
    r"\b(?:assum\w*|prescri\w*|target(?:ed)?|model input|input parameter|"
    r"synthetic|artificial|predicted|hypothetical|(?:simulated|generated|virtual) "
    r"(?:image|microstructure|micrograph|geometry)|"
    r"previous(?:ly)? (?:work|stud\w*|report\w*)|literature value|reported by|et al)\b|"
    r"\b(?:set|fixed) (?:at|to)\b|\b(?:from|in) (?:ref\.?\s*)?\[\d+", re.I)
DIMENSIONS = re.compile(r"(\d+(?:\.\d+)?)\s*([μµu]m|nm|mm)?\s*[×x]\s*"
                        r"(\d+(?:\.\d+)?)\s*([μµu]m|nm|mm)\b")
VALUE = re.compile(
    PROPERTY + r"\s*(?:value\s*)?(?:(?:of|in|for) (?:the |this )?"
    r"(?:ROI|region|section|image|area|field)(?: [A-Z0-9]\b)?\s*)?"
    r"(?:(?:was|is|of|equal to|measured at|measured as|estimated at|approximately|about)\s+|"
    r"(?:[φϕ]\s*)?[=≈:]\s*|\(\s*)+"
    r"(?P<value>\d+(?:\.\s*\d+)?)\s*(?P<percent>%|percent\b)?", re.I)


def extract_region_results(doc, pages):
    observations = []
    previous = []
    for page, raw in pages:
        # Keep the result's own sentence and the local antecedent. Captions
        # can separate the method and the measurement at a physical page break.
        text = normalize(raw)
        text = re.split(r"\bReferences\s+(?:\[?1\b)", text, maxsplit=1)[0]
        sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", text)
        current = [(page, sentence) for sentence in sentences if sentence]
        for i, (_, sentence) in enumerate(current):
            match = VALUE.search(sentence)
            if not match or EXTERNAL.search(sentence) or len(list(VALUE.finditer(sentence))) != 1:
                continue
            if re.match(r"\s*(?:[-–—±]|to\b|and\b\s*\d|[×x]\s*10)", sentence[match.end():], re.I):
                continue
            local = current[max(0, i - 2):i + 1]
            context = " ".join(s for _, s in local)
            if EXTERNAL.search(context) or not REGION.search(context):
                continue
            roles = {r.lower() for r in ROLE.findall(context)}
            if len(roles) != 1:
                continue
            role = roles.pop()
            # Permit an adjacent methods page only if it independently names
            # the same specimen role and a selected region.
            nearby = current[max(0, i - 6):i + 1]
            if i < 4 and previous and previous[-1][0] == page - 1:
                prior_text = " ".join(s for _, s in previous)
                if REGION.search(prior_text) and {r.lower() for r in ROLE.findall(prior_text)} == {role}:
                    nearby = previous + nearby
            nearby_text = " ".join(s for _, s in nearby)
            ids = set(ROI_ID.findall(nearby_text))
            if (len(ids) > 1 or EXTERNAL.search(nearby_text)
                    or not IMAGE.search(nearby_text)
                    or VOLUME.search(nearby_text) or THREE_AXES.search(nearby_text)
                    or {r.lower() for r in ROLE.findall(nearby_text)} != {role}):
                continue
            named_pattern = (r"\b([A-Z][A-Za-z0-9.+−δ-]*[A-Z0-9][A-Za-z0-9.+−δ-]*)\s+"
                             + re.escape(role) + r"\b")
            nearby_names = set(re.findall(named_pattern, nearby_text)) - {"SOFC", "SEM"}
            if len(nearby_names) > 1:
                continue
            method = [(p, s) for p, s in nearby if METHOD.search(s)]
            if not method:
                continue
            unit = "%" if match["percent"] else "1"
            value = float(match["value"].replace(" ", ""))
            if value > (100 if unit == "%" else 1) or (
                    unit == "1" and re.search(r"(?:percent(?:age)?|%)\s+(?:of\s+)?porosity", sentence, re.I)):
                continue
            named = set(re.findall(named_pattern, context)) - {"SOFC", "SEM"}
            sample = next(iter(named), role)
            conditions = dict(measurement_scope="2D_image_region", specimen_role=role,
                              method="segmented_image_area_fraction")
            if ids:
                conditions["region_id"] = next(iter(ids))
            dimensions = [(p, s, DIMENSIONS.search(s)) for p, s in nearby if REGION.search(s) and DIMENSIONS.search(s)]
            if not PLANE.search(nearby_text) and not dimensions:
                continue
            if len(dimensions) == 1:
                _, _, size = dimensions[0]
                if not size[2] or size[2] == size[4]:
                    conditions["region_dimensions"] = [float(size[1]), float(size[3])]
                    conditions["region_dimension_unit"] = size[4]
            grounds = list(dict.fromkeys([*local, *method, *((p, s) for p, s, _ in dimensions)]))
            row = dict(property="porosity", sample=sample, value=value, unit=unit, conditions=conditions,
                       page=page, path=doc["path"], source_sha256=doc["sha256"],
                       evidence=[s for _, s in grounds],
                       source_locations=[{"page": p, "text": s} for p, s in grounds],
                       sample_identity_status="named_in_local_evidence" if named else "role_only",
                       comparability_status="region_method_unconfirmed" if named else "material_composition_unresolved",
                       review_reason="verify_same_region_and_method" if named else "material_composition_unresolved")
            observations.append(row)
        previous = current
    return observations
