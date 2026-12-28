"""Source-scoped extraction of j–V–P, Nyquist and Bode phase panels, including bound SI."""

from io import BytesIO
from zipfile import ZipFile
import re

import numpy as np
from PIL import Image
import pypdfium2 as pdf
from rapidocr_onnxruntime import RapidOCR

from electrochem_axes import insets, ivp_axes, read_panel, spectral_axes, titles
from electrochem_legend import legends
from extract_measurement_series import verified
from impedance_plots import spectra
from ivp_plots import paired_curves, check_maxima
from sofc_asr_plots import bitmap_panels, rects
from sofc_asr_sources import compact, normal
from sofc_chart_panels import captions, targets, UNSAFE, DEGREES

IVP = re.compile(r"\b(?:I\s*[-−–]\s*V|current.{0,16}voltage).{0,38}(?:[-−–]\s*P\b|power)", re.I)
EIS = re.compile(r"\b(?:Nyquist|impedance spectra|EIS\b)", re.I)
PHASE = re.compile(r"\bBode\b.*phase|phase.angle.*impedance", re.I)
STACK = re.compile(r"(?<!\w)([\w-]+)\s*\|\s*(\w+)\s*\|\s*([\w-]+)")
EXCLUDE = re.compile(
    r"fit(?:ted|ting)?\s+(?:curves?|lines?)\s+only|previous studies|from (?:the )?literature|reported (?:data|values)",
    re.I,
)


def sections(text):
    rows = []
    for no, head, parts in captions(text):
        for letter, cap in parts:
            cap = re.split(r"\.\s+(?=[A-Z])", cap, maxsplit=1)[0][:450]
            context = head if letter else ""
            if UNSAFE.search(cap) or EXCLUDE.search(cap) or UNSAFE.search(context):
                continue
            if IVP.search(cap) or (IVP.search(context) and STACK.search(cap)):
                kind = "ivp"
            elif PHASE.search(cap):
                kind = "Bode_phase"
            elif EIS.search(cap):
                kind = "Nyquist"
            else:
                continue
            rows.append(
                dict(
                    figure="Fig. " + no + letter, panel=letter, caption=cap, heading=context[:300], kind=kind
                )
            )
    return rows


def sources(root, docs, support):
    for doc in docs:
        sha = doc["sha256"].lower()
        with pdf.PdfDocument(verified(root, doc)) as pdfdoc:
            for i in range(len(pdfdoc)):
                page = pdfdoc[i]
                text = page.get_textpage().get_text_bounded().replace("\r", "")
                choices = [q for q in sections(text) if not q["figure"].startswith("Fig. S")]
                if not choices:
                    continue
                yield dict(source_sha256=sha, page=i + 1), choices, list(bitmap_panels(page))
    for item in support["figures"]:
        cap = normal(item["caption"]).split("Downloaded from")[0].strip()
        match = list(re.finditer(r"(?i)\bFig(?:ure)?\.?\s*(S\d+)[.:]?\s*", cap))
        if len(match) != 1:
            continue
        choices = sections("Fig. " + match[0][1] + " " + cap[match[0].end() :])
        if not choices:
            continue
        meta = {
            k: item[k] for k in ("source_sha256", "supplement_sha256", "image", "block", "page") if k in item
        }
        if "image" in item:
            with ZipFile(item["path"]) as z:
                if item["image"] not in z.namelist() or z.getinfo(item["image"]).file_size > 50_000_000:
                    continue
                with Image.open(BytesIO(z.read(item["image"]))) as pic:
                    if pic.width * pic.height > 20_000_000:
                        continue
                    im = np.asarray(pic.convert("RGB"))
                    yield meta, choices, [(0, im, box) for box in sorted(set(rects(im)))]
        else:
            with pdf.PdfDocument(item["path"]) as doc:
                yield meta, choices, list(bitmap_panels(doc[item["page"] - 1]))


def shared_frame(box, others):
    l, t, r, b = box
    aligned = [
        (v, q)
        for x, v, z, q in others
        if abs(x - l) <= 4 and abs(z - r) <= 4 and (0 < t - q < 0.16 * (r - l) or 0 < v - b < 0.16 * (r - l))
    ]
    if len(aligned) == 1:
        v, q = aligned[0]
        return (l, min(t, v), r, max(b, q))


def bind(rows, kind, box, labels, entries, names):
    l, t, r, b = box
    options = [row for row in rows if row["kind"] == kind]
    cells = {
        compact(s)
        for x, x2, y, s, c in labels
        if l < x < r and t < y < b and c > 0.72 and STACK.fullmatch(compact(s))
    }
    if len(cells) > 1:
        raise ValueError("multiple cell configurations on one panel")
    if cells:
        options = [
            q
            for q in options
            if not STACK.search(q["caption"]) or compact(STACK.search(q["caption"])[0]) in cells
        ]
    if len(options) > 1:
        letters = {
            hit[1]
            for x, x2, y, s, c in labels
            if l - (r - l) * 0.25 < x2 <= l + 4
            and t - 10 <= y < t + 0.15 * (b - t)
            and (hit := re.fullmatch(r"\(?([a-z])\)?", s.strip()))
        }
        options = [q for q in options if q["panel"] in letters]
    if len(options) != 1:
        raise ValueError("caption or panel assignment not unique")
    row = options[0]
    cap = row["caption"]
    cond = dict(caption=cap)
    if row["heading"]:
        cond["heading"] = row["heading"]
    found = targets(cap, names)
    if not found:
        found = targets(row["heading"], names)
    stack = STACK.search(cap)
    if stack:
        if stack[3] not in names:
            raise ValueError("unknown cell electrode")
        if kind == "Nyquist" and stack[1] != stack[3]:
            raise ValueError("asymmetric stack attribution unresolved")
        cond.update(cell=compact(stack[0]), electrolyte=stack[2])
        found = [stack[3]]
    elif cells:
        cell = next(iter(cells))
        if cell.split("|")[-1] not in found:
            raise ValueError("cell text and caption disagree")
        cond.update(cell=cell, electrolyte=cell.split("|")[1])
        found = [cell.split("|")[-1]]
    else:
        electrolyte = re.search(r"\b(\w+)-based symmetrical cell\b", cap, re.I)
        if electrolyte:
            cond["electrolyte"] = electrolyte[1]
            found = [s for s in found if s != electrolyte[1]]
    if re.search(r"symmetr(?:ic|ical) cell", cap + " " + row["heading"], re.I):
        cond["cell_type"] = "symmetric"
    air = re.search(r"\b(?:dry|humid(?:ified)?) air\b(?:\s*\([^)]{1,26}\))?", cap, re.I)
    if air:
        cond["atmosphere_caption"] = air[0]
    for x, x2, y, s, c in labels:
        if l < x < x2 < r and t < y < b and c > 0.77 and re.search(r"\b(?:humid|dry) air\b", s, re.I):
            cond["atmosphere_label"] = s
    temps = set(int(v) for v in DEGREES.findall(cap))
    for e in entries:
        if "sample" in e:
            if e["sample"] not in found:
                raise ValueError("sample legend not tied to caption")
            if len(temps) == 1 and not re.search(r"\d+\s*[-−–]\s*\d+", cap):
                e["temperature_C"] = next(iter(temps))
        elif len(found) == 1:
            e["sample"] = found[0]
        else:
            raise ValueError("unresolved target for temperature legend")
    return row["figure"], cond


def one_panel(im, box, others, options, names, ocr):
    l, t, r, b = box
    labels = read_panel(im, box, ocr)
    bottom = " ".join(
        compact(s) for x, x2, y, s, c in labels if b < y < b + 0.22 * (r - l) and l < x < r and c > 0.63
    )
    shared = shared_frame(box, others)
    if re.search("currentdensity", bottom, re.I) or (not others and {q["kind"] for q in options} == {"ivp"}):
        kind = "ivp"
    elif "frequency" in bottom.lower():
        kind = "Bode_phase"
    elif re.search("ReZ", bottom, re.I) or shared:
        kind = "Nyquist"
    else:
        return
    if not any(q["kind"] == kind for q in options):
        return
    children = insets(im, box)
    texts = titles(im, box, ocr, shared if kind == "Nyquist" else None)
    axes = ivp_axes(im, box, labels, texts) if kind == "ivp" else spectral_axes(im, box, labels, texts, kind)
    entries = legends(im, box, labels, names, kind, children)
    figure, ctx = bind(options, kind, box, labels, entries, names)
    if kind == "ivp":
        series, issues = paired_curves(im, box, axes, entries, labels)
    else:
        series, issues = spectra(im, box, axes, entries, labels, kind, ocr)
    for q in series:
        e = q["trace"]
        cond = dict(ctx)
        if "temperature_C" in e:
            cond["temperature_C"] = e["temperature_C"]
        q.update(sample=e["sample"], conditions=cond, figure=figure)
    return kind, series, issues


def gather(root, docs, support, names, recovered):
    reader = None
    ivp, eis = [], []
    resolved = set()
    errors = []
    for meta, options, panels in sources(root, docs, support):
        sha = meta["source_sha256"]
        if not names.get(sha):
            continue
        for index, im, box in panels:
            l, t, r, b = box
            others = [f for idx, _, f in panels if idx == index and f != box]
            if r - l < 235 or b - t < 150 or any(x < l < r < z and y < t < b < q for x, y, z, q in others):
                continue
            if reader is None:
                reader = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)
            ref = dict(
                meta,
                bitmap_index=index,
                source_role="supplement" if meta.get("supplement_sha256") else "target_paper",
            )
            try:
                result = one_panel(im, box, others, options, names[sha], reader)
                if result is None:
                    continue
                kind, series, issues = result
            except ValueError as exc:
                errors.append(dict(ref, frame_px=list(box), reason=str(exc)))
                continue
            for q in series:
                q.update(ref)
            if kind == "ivp":
                ivp.extend(series)
                if series and not meta.get("supplement_sha256"):
                    resolved.add((sha, meta["page"], index, tuple(box)))
            else:
                eis.extend(series)
            for issue in issues:
                errors.append({**ref, "frame_px": list(box), **issue})
    check_maxima(ivp, recovered["points"])

    def keep(issue):
        loc = (
            issue.get("source_sha256"),
            issue.get("page"),
            issue.get("bitmap_index"),
            tuple(issue.get("frame_px", [])),
        )
        return not (
            loc in resolved and issue.get("reason") in ("unresolved hour axis", "voltage unit not confirmed")
        )

    recovered["pending"] = [i for i in recovered["pending"] if keep(i)] + errors
    return ivp, eis
