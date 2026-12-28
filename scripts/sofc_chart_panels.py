"""Local ASR and relaxation recovery with source-scoped legends and separate time traces."""

from collections import Counter
import re

import numpy as np
import pypdfium2 as pdf
from rapidocr_onnxruntime import RapidOCR

from chart_axes import calibrate, read_labels
from chart_traces import legend_entries, mark_values, trace_relaxation, atmosphere_bars
from evidence_audit import digest
from extract_measurement_series import verified
from sofc_asr_plots import bitmap_panels, groups
from sofc_asr_sources import ASR, compact, normal
from voltage_traces import read_voltage

FIG = re.compile(r"(?im)^\s*Fig(?:ure)?\.?\s*(S?\d+)\.?\s+")
PANEL = re.compile(r"(?:^|\s)\(?([a-z])\)\s+")
UNSAFE = re.compile(r"predict|simulat|compil|interpol|extrapol|calculated|database|theoretical|\bDFT\b", re.I)
RELAX = re.compile(r"\bECR\b|electrical conductivity relaxation", re.I)
STABLE = re.compile(r"time[- ]dependent|durability|stability", re.I)
DEGREES = re.compile(r"(?<![\d.])(\d{2,4})\s*[°◦]*C\b")


def targets(text, names):
    return [s for s in names if re.search(r"(?<![\w])" + re.escape(s) + r"(?![\w])", text)]


def captions(text):
    starts = list(FIG.finditer(text))
    for j, hit in enumerate(starts):
        end = starts[j + 1].start() if j + 1 < len(starts) else hit.end() + 1800
        cap = normal(text[hit.end() : end]).replace("\x02", "")
        cap = re.split(r"\b(?:This journal|Downloaded from|Published on|https?://)\b", cap)[0].strip()
        sections = PANEL.split(cap)
        yield hit[1], sections[0], list(zip(sections[1::2], sections[2::2])) or [("", cap)]


def sections_for(text, kind):
    options = []
    for number, head, parts in captions(text):
        for i, (letter, section) in enumerate(parts):
            desired = {
                "ecr": RELAX.search(section) and not re.search(r"fitt|model|calculated", section, re.I),
                "arrhenius": ASR.search(section)
                and not STABLE.search(section)
                and not re.search(r"atmosphere|versus time", section, re.I),
                "stability": STABLE.search(section),
                "bars": ASR.search(section) and re.search(r"atmosphere", section, re.I),
            }
            if not desired[kind] or UNSAFE.search(section):
                continue
            if (
                re.search(r"\b(?:fit(?:s|ted|ting)?|guide to the eye)\b", section, re.I)
                and kind != "arrhenius"
            ):
                continue
            options.append(
                dict(
                    figure=f"Fig. {number}{letter}",
                    heading=head,
                    caption=section,
                    preceding=parts[i - 1][1] if i else "",
                )
            )
    return options


def switches(im, frame, labels):
    l, t, r, b = frame
    colors = im[t:b, l:r]
    # A switch needs two long colored dividers and independent gas annotations in the panel.
    inside = [(x, s) for x, x2, y, s, c in labels if l < x < r and t < y < b and c > 0.65]
    air = [x for x, s in inside if compact(s).lower() == "air"]
    if len(air) < 2:
        return []
    cols = groups((np.ptp(colors, axis=2) > 100).sum(0) > 0.25 * (b - t))
    edges = [l + float(np.mean(c)) for c in cols if len(c) < 0.018 * (r - l)]
    if len(edges) != 2 or not min(air) < edges[0] < edges[1] < max(air):
        raise ValueError("unresolved gas switching windows")
    return edges


def select_section(options, kind, labels, im, frame):
    if not options:
        raise ValueError("no matching subcaption")
    l, t, r, b = frame
    texts = {compact(s).upper() for x, x2, y, s, c in labels if l < x < r and t < y < b and c > 0.85}
    ctx = {}
    if kind == "arrhenius":
        modes = texts & {"SOFC", "PCFC", "SOEC", "PCEC"}
        if len(modes) == 1:
            mode = modes.pop()
            options = [z for z in options if re.search(r"\b" + mode + r"s?\b", z["caption"], re.I)]
            ctx["cell_mode"] = mode
    if kind == "stability":
        edges = switches(im, frame, labels)
        if edges:
            options = [z for z in options if re.search(r"CO2|gas switch", z["caption"], re.I)]
            ctx["switches_px"] = edges
        elif len(options) > 1:
            options = [z for z in options if not re.search(r"CO2|gas switch", z["caption"], re.I)]
    if len(options) != 1:
        raise ValueError("ambiguous panel or atmosphere assignment")
    return options[0], ctx


def panel_context(section, kind, im, bb, labels, names, axes, context):
    cap = section["caption"]
    target_names = targets(cap, names)
    if len(target_names) != 1:
        target_names = targets(section["heading"], names)
    target = target_names[0] if len(target_names) == 1 else None
    if kind == "arrhenius" and context.get("cell_mode"):
        near = section["preceding"]
        stack = re.search(r"\b([\w]+)\|(\w+)\|\1\b", near)
        sense = re.search(r"\b(\w+)-based symmetrical cell\b", near)
        if stack and stack[1] == target:
            context.update(electrolyte=stack[2], paired_caption=near)
        elif sense and sense[1] in names and target and target in targets(near, names):
            context.update(electrolyte=sense[1], paired_caption=near)
    if kind in ("bars", "stability", "ecr"):
        temps = set(map(int, DEGREES.findall(cap)))
        l, t, r, b = bb
        if kind != "ecr":
            temps.update(map(int, DEGREES.findall(axes["y"]["label"])))
            temps.update(
                int(f[1])
                for x, x2, y, s, c in labels
                if l < x < r and t < y < b and c >= 0.8 and (f := DEGREES.fullmatch(s))
            )
        if len(temps) == 1:
            context["temperature_C"] = temps.pop()
        if kind != "ecr" and "temperature_C" not in context:
            raise ValueError("ambiguous or missing temperature")
    if kind == "stability":
        if not context.get("switches_px") and re.search(r"\bin air\b", cap, re.I) and "CO2" not in cap:
            context["atmosphere"] = "air"
    if kind == "ecr":
        l, t, r, b = bb
        for x, x2, y, s, c in labels:
            if l < x < r and t < y < b and c > 0.85 and re.search(r"p[o0]2.*\d.*atm", compact(s), re.I):
                context["oxygen_step_label"] = s
    return target


def _gas_state(ctx, caption, series):
    if "switches_px" not in ctx:
        return
    match = re.search(r"in air,\s*(\d+(?:\.\d+)?\s*(?:vol\s*)?%\s*CO2),\s*and air", caption, re.I)
    if not match:
        raise ValueError("gas order not confirmed by caption")
    left, right = ctx["switches_px"]
    for item in series:
        guard = item["trace"]["diameter_px"] / 2 + 2
        for p in item["points"]:
            x = p["pixel"]["x_px"]
            if min(abs(x - left), abs(x - right)) <= guard:
                p["gas_phase"] = "switch_window"
            else:
                p["gas_phase"] = "initial_air" if x < left else match[1] if x < right else "return_to_air"


def read_frame(meta, im, bb, kind, axes, labels, options, names, ocr, issues=None, paths=None):
    section, ctx = select_section(options, kind, labels, im, bb)
    ctx["caption"] = section["caption"]
    target = panel_context(section, kind, im, bb, labels, names, axes, ctx)
    base = dict(
        meta,
        figure=section["figure"],
        frame_px=list(bb),
        axes=axes,
        ranking_eligible=False,
        normalization_applied=False,
    )
    if kind == "bars":
        series = atmosphere_bars(im, bb, axes, labels, target, ocr)
    else:
        entries = legend_entries(im, bb, labels, names, kind, target)
        if kind == "arrhenius":
            valid = set(targets(section["heading"] + " " + section["caption"], names))
            if any(e["sample"] not in valid for e in entries):
                raise ValueError("legend not confirmed by caption")
        if kind == "ecr":
            missing = []
            if paths is not None:
                from vector_ecr import path_series

                series = path_series(im, bb, axes, entries, paths)
            else:
                series = trace_relaxation(im, bb, axes, entries, unresolved=missing)
            if issues is not None:
                for issue in missing:
                    issues.append(dict(meta, frame_px=list(bb), figure=section["figure"], **issue))
        else:
            series = mark_values(im, bb, axes, entries, target, kind)
    results = []
    for entry, values in series:
        conditions = dict(ctx)
        for key in ("temperature_C", "cell"):
            if key in entry:
                conditions[key] = entry[key]
        if "cell" in conditions:
            el = conditions["cell"].split("|")[1]
            conditions["electrolyte"] = el
            # Preserve the reported sequence only when the complete ordered pair is explicit.
            pair = re.search(
                r"using (\w+) and (\w+) electrolytes.*?in (dry air) and (humid air), respectively",
                conditions["caption"],
                re.I,
            )
            if pair and el in (pair[1], pair[2]):
                conditions["atmosphere"] = pair[3] if el == pair[1] else pair[4]
        entry = dict(entry)
        visibility = entry.pop("visibility", None)
        record = dict(base, trace=entry, sample=entry["sample"], conditions=conditions)
        if kind == "ecr":
            if "temperature_C" not in conditions:
                raise ValueError("temperature missing for normalized ECR")
            record.update(
                kind="normalized_ECR", unit="1", acquisition="visible_curve_estimate", samples=values
            )
            if visibility is not None:
                record["visibility"] = visibility
            if paths is not None:
                record["acquisition"] = "pdf_path_vertices"
        else:
            record.update(
                kind="ASR",
                protocol=kind,
                unit="Ω cm²",
                points=values,
                acquisition="digitized_bar" if kind == "bars" else "digitized_marker",
            )
        results.append(record)
    if kind == "stability":
        _gas_state(ctx, section["caption"], results)
    return results


def gather(root, docs, mapping, asr):
    reader = None
    out = {k: [] for k in ("arrhenius", "stability", "bars", "curves", "issues")}
    for doc in docs:
        sha = doc["sha256"].lower()
        if not mapping.get(sha):
            continue
        with pdf.PdfDocument(verified(root, doc)) as pdfdoc:
            for j in range(len(pdfdoc)):
                page = pdfdoc[j]
                text = page.get_textpage().get_text_bounded().replace("\r", "")
                options = {
                    kind: sections_for(text, kind) for kind in ("arrhenius", "stability", "bars", "ecr")
                }
                if not any(options.values()):
                    continue
                panels = list(bitmap_panels(page))
                if len(options["ecr"]) == 1 and not panels:
                    from vector_ecr import frames, text_axes

                    for im, bb, labels, paths, spatial in frames(page):
                        meta = dict(source_sha256=sha, page=j + 1, **spatial)
                        try:
                            try:
                                axes = text_axes(im, bb, labels)
                            except ValueError:
                                if reader is None:
                                    reader = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)
                                labels = read_labels(im, bb, reader)
                                found, axes = calibrate(im, bb, labels, reader)
                                if found != "ecr":
                                    raise ValueError("vector chart is not a calibrated ECR panel")
                            out["curves"].extend(
                                read_frame(
                                    meta,
                                    im,
                                    bb,
                                    "ecr",
                                    axes,
                                    labels,
                                    options["ecr"],
                                    mapping[sha],
                                    reader,
                                    out["issues"],
                                    paths,
                                )
                            )
                        except ValueError as exc:
                            out["issues"].append(dict(meta, frame_px=list(bb), reason=str(exc)))
                for idx, im, bb in panels:
                    if bb[2] - bb[0] < 260 or bb[3] - bb[1] < 200:
                        continue
                    if any(
                        q.get("source") == sha
                        and q["plot"].get("page") == j + 1
                        and q["plot"].get("frame_px") == list(bb)
                        for q in asr
                    ):
                        continue
                    if reader is None:
                        reader = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)
                    meta = dict(source_sha256=sha, page=j + 1, bitmap_index=idx)
                    labels = read_labels(im, bb, reader)
                    try:
                        l, t, r, b = bb
                        if options["stability"] and any(
                            "voltage" in s.lower() and x < l and t - 8 < y < b + 30
                            for x, x2, y, s, c in labels
                        ):
                            siblings = [box for i, _, box in panels if i == idx]
                            out["curves"].append(
                                read_voltage(
                                    meta, im, bb, siblings, labels, options["stability"], mapping[sha], reader
                                )
                            )
                            continue
                        if not options["arrhenius"] and any(
                            "1000" in s and "T" in s and y > b for x, x2, y, s, c in labels
                        ):
                            continue
                        kind, axes = calibrate(im, bb, labels, reader)
                        if not options[kind]:
                            continue
                        data = read_frame(
                            meta,
                            im,
                            bb,
                            kind,
                            axes,
                            labels,
                            options[kind],
                            mapping[sha],
                            reader,
                            out["issues"],
                        )
                        out["curves" if kind == "ecr" else kind].extend(data)
                    except ValueError as exc:
                        if str(exc) not in ("unsupported horizontal dimension", "cropped axes"):
                            out["issues"].append(dict(meta, frame_px=list(bb), reason=str(exc)))
    return out


def same_asr(series, p, q):
    if q["kind"] != "ASR" or q["sample"] != series["sample"] or q["source_sha256"] != series["source_sha256"]:
        return False
    if (
        q.get("acquisition") != "pdf_reported"
        or compact(q.get("unit")).replace("·", "").replace("^", "") != "Ωcm2"
    ):
        return False
    co = q["conditions"]
    if any(k in co for k in ("time_origin", "elapsed_h", "elapsed_min", "prior_atmosphere", "gas_switch")):
        return False
    ctx = series["conditions"]
    cell = ctx.get("electrolyte")
    if ctx.get("cell_mode") and not cell:
        return False
    if cell and not any(
        re.search(r"(?<!\w)" + re.escape(cell) + r"(?!\w)", str(v), re.I)
        for k, v in co.items()
        if "cell" in k.lower() or "electrolyte" in k.lower()
    ):
        return False
    temp = q.get("temperature_C")
    low, high = p["temperature_bounds_C"]
    return type(temp) in (float, int) and low <= temp <= high


def reconcile(data, recovered, mapping):
    points = recovered["points"]
    hits = []
    for s in data["arrhenius"]:
        for p in s["points"]:
            hits.append((s, p, [q for q in points if same_asr(s, p, q)]))
    uses = Counter(q["id"] for _, _, options in hits for q in options)
    for s, p, options in hits:
        sha, name = s["source_sha256"], s["sample"]
        evidence = dict(
            p,
            source_sha256=sha,
            page=s["page"],
            locator=s["figure"],
            sample=name,
            conditions=s["conditions"],
            kind="ASR",
            acquisition="digitized_marker",
            evidence_type="experimental_marker",
            ranking_eligible=False,
            normalization_applied=False,
        )
        if len(options) > 1 or any(uses[q["id"]] > 1 for q in options):
            recovered["pending"].append(dict(reason="ambiguous ASR correspondence", marker=evidence))
            continue
        if options:
            q = options[0]
            low, high = p["value_bounds"]
            if not low <= q["value"] <= high:
                recovered["conflicts"].append(
                    dict(reason="ASR marker outside printed range", marker=evidence, printed_id=q["id"])
                )
                continue
            q.setdefault("alternatives", []).append(dict(evidence, comparison="overlap"))
            p["linked_point_id"] = q["id"]
        else:
            pid = "m-" + digest(evidence)[:20]
            points.append(
                dict(
                    evidence,
                    id=pid,
                    source_role="target_paper",
                    formula=mapping[sha][name]["formula"],
                    comparison_status="comparison_not_assessed",
                )
            )
            p["linked_point_id"] = pid
    frames = {
        (s["source_sha256"], s["page"], s["bitmap_index"], tuple(s["frame_px"])) for s in data["arrhenius"]
    }
    resolved = {(s["source_sha256"], s["sample"]) for s in data["arrhenius"]}

    def keep(issue):
        frame = (
            issue.get("source"),
            issue.get("page"),
            issue.get("object_index"),
            tuple(issue.get("frame_px", [])),
        )
        if frame in frames and issue.get("reason") in (
            "unconfirmed area resistance axis",
            "no unambiguous matching legend",
        ):
            return False
        return not (
            issue.get("reason") == "no supported baseline series"
            and (issue.get("source"), issue.get("sample")) in resolved
        )

    recovered["pending"] = [i for i in recovered["pending"] if keep(i)] + data["issues"]
