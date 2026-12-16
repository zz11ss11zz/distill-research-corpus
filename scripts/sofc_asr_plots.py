"""Infer plot geometry from the native PDF bitmap. No temperature grid or fixed crops."""

import re
import math
import cv2
import numpy as np
import pypdfium2 as pf
from PIL import Image
from rapidocr_onnxruntime import RapidOCR

from extract_measurement_series import digitize, verified
from sofc_asr_sources import normal, compact, ASR


def rects(im, page=False):
    gray = cv2.cvtColor(im, cv2.COLOR_RGB2GRAY)
    ink = (gray < 142).astype("uint8")

    def lines(k):
        opened = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, k))
        return cv2.connectedComponentsWithStats(opened)[2][1:]

    h, w = ink.shape
    rows = [(x, (y + (b - 1) / 2), a) for x, y, a, b, c in lines((max(w // (10 if page else 7), 100), 1)) if b < 10]
    cols = [((x + (a - 1) / 2), y, b) for x, y, a, b, c in lines((1, max(h // (18 if page else 11), 75))) if a < 10]
    for x, y, a in rows:
        for x2, y2, a2 in rows:
            if y2 <= y + 80 or abs(x2 - x) > a * 0.04 or abs(a - a2) > a * 0.04:
                continue
            v = [u for u, t, b in cols if abs(t - y) < b * 0.05 and abs(t + b - y2) < b * 0.05]
            if any(abs(x - u) < a * 0.04 for u in v) and any(abs(x + a - 1 - u) < a * 0.04 for u in v):
                yield tuple(
                    map(
                        round,
                        (min(v, key=lambda u: abs(u - x)), y, min(v, key=lambda u: abs(u - x - a)), y2),
                    )
                )


def groups(m):
    x = np.flatnonzero(m)
    return [v for v in np.split(x, np.flatnonzero(np.diff(x) > 1) + 1) if len(v)]


def ticks(im, bb):
    left, t, r, b = bb
    ink = im.max(axis=2) < 160

    def tk(z, base):
        return [(int(round(np.mean(q))) + base, int(np.max(z[q]))) for q in groups(z >= 3) if len(q) < 10]

    k = max(6, round((r - left) * 0.02))
    x = tk(ink[b - k : b + k + 1, left - 2 : r + 3].sum(0) - 3, left - 2)
    y = tk(ink[t - 2 : b + 3, max(0, left - k) : left + k + 1].sum(1) - 3, t - 2)
    return x, y


def crops(im, bb):
    left, t, r, b = bb
    w = r - left
    h = b - t
    m = im.max(2) < 175
    parts = []

    def roi(tag, x1, y1, x2, y2, rot=False):
        x1 = max(0, x1)
        y1 = max(0, y1)
        rc = im[y1:y2, x1:x2]
        if not rc.size:
            return
        yy, xx = np.nonzero(rc.max(2) < 195)
        if not len(yy):
            return
        z = rc[min(yy) : max(yy) + 1, min(xx) : max(xx) + 1]
        if rot:
            z = np.rot90(z, -1)
        h1, w1 = z.shape[:2]
        if h1 < 4 or w1 < 3:
            return
        parts.append(
            [
                tag,
                (round(x1 + (min(xx) + max(xx)) * 0.5), round(y1 + (min(yy) + max(yy)) * 0.5)),
                cv2.copyMakeBorder(z[:, :, ::-1], 2, 2, 2, 2, cv2.BORDER_CONSTANT, value=(255,) * 3),
            ]
        )

    # labels below
    start = b + max(2, int(0.008 * w))
    q = m[start : b + int(0.18 * w), left:r]
    gr = [j + start for j in groups(q.sum(1) > 0.028 * w) if len(j) > 0.009 * w]
    if not gr:
        return parts
    a = gr[0]
    s0 = max(0, left - round(0.045 * w))
    z = m[a[0] : a[-1] + 1, s0 : r + round(0.05 * w)]
    cuts = groups(
        cv2.dilate(z.any(0).astype("uint8")[None, :], np.ones((1, max(3, round(len(a) * 0.59))), np.uint8))[
            0
        ]
    )
    for x in cuts:
        roi("x", s0 + x[0], a[0], s0 + x[-1] + 1, a[-1] + 1)
    if len(gr) > 1:
        roi("xlabel", left + w // 5, a[-1] + 3, r - w // 5, min(b + round(w * 0.17), gr[1][-1] + 4))
    # y axis
    right = left - max(3, round(0.019 * w))
    left = max(0, left - round(0.111 * w))
    top = max(0, t - round(w * 0.03))
    clip = m[top : b + round(w * 0.025), left:right]
    for y in groups(clip.sum(1) > 0):
        if 0.009 * w < len(y) < 0.06 * w:
            roi("y", left, top + y[0], right, top + y[-1] + 1)
    roi("ylabel", left - round(0.174 * w), t + h // 5, left + round(w * 0.012), b - h // 5, True)
    return parts


def rr(ocr, items):
    if not items:
        return []
    results = ocr.text_rec([x[-1] for x in items])[0]
    return [(name, loc, x[0], round(x[1], 2)) for (name, loc, im), x in zip(items, results)]


def fit_axis(rows, pos, start, end, mode):
    # Require independent tick marks and a consistent transform across most of the axis.
    pairs = []
    for px, label, confidence in rows:
        s = normal(label).replace("−", "-")
        if confidence < 0.85 or not re.fullmatch(r"-?\d+(?:\.\d+)?", s):
            continue
        number = float(s)
        if mode == "log10":
            if number <= 0:
                raise ValueError("nonpositive log tick")
            number = math.log10(number)
        tick = min(pos, key=lambda k: abs(k - px), default=None)
        if tick is None or abs(tick - px) > max(4, (end - start) * 0.012):
            continue
        if abs(tick - start) <= 2:
            tick = start
        if abs(tick - end) <= 2:
            tick = end
        pairs.append((tick, number))
    if (
        len(pairs) < 3
        or len(set(x for x, y in pairs)) != len(pairs)
        or np.ptp([x for x, y in pairs]) < 0.6 * (end - start)
    ):
        raise ValueError("too few distinct calibrated ticks")
    x, y = np.array(pairs).T
    slope, intercept = np.polyfit(x, y, 1)
    if not slope or (mode == "reciprocal") != (slope > 0):
        raise ValueError("inconsistent axis direction")
    residual = float(max(abs(x - (y - intercept) / slope)))
    if residual > max(1.75, 0.003 * (end - start)):
        raise ValueError("nonlinear or inconsistent tick labels")
    return [[u, round(float(slope * u + intercept), 10)] for u in (start, end)], pairs, round(residual, 3)


def calibrate(im, bb, reader):
    left, top, right, bottom = bb
    labels = rr(reader, crops(im, bb))
    titles = {name: compact(text) for name, loc, text, conf in labels if conf >= 0.8}
    x, y = titles.get("xlabel", ""), titles.get("ylabel", "")
    if not re.match(r"^1000/T\b.*K", x, re.I):
        raise ValueError("unrecognized reciprocal-temperature axis")
    if not (re.search(r"AS[P]?R|^R[p,]?", y, re.I) and re.search(r"[QΩ].*cm2", y, re.I)):
        raise ValueError("unconfirmed area resistance axis")
    mode = "ln" if re.match(r"^[Il]n", y) else "log10"
    if mode == "log10" and not re.match(r"^(?:R|AS[P]?R)", y):
        raise ValueError("unsupported transform")
    tx, ty = ticks(im, bb)

    def axis(key, index, detected, a, b, scale):
        return fit_axis(
            [(loc[index], s, q) for name, loc, s, q in labels if name == key],
            [u for u, n in detected],
            a,
            b,
            scale,
        )

    xt, xp, xerr = axis("x", 0, tx, left, right, "reciprocal")
    yt, yp, yerr = axis("y", 1, ty, top, bottom, mode)
    if xt[0][1] <= 0 or max(abs(v) for _, v in yt) > 25:
        raise ValueError("implausible axis transform")
    pad = max(3, round((right - left) * 0.007))
    return dict(
        panel_px=[left + pad, top + pad, right - pad, bottom - pad],
        frame_px=bb,
        axis_ocr=labels,
        x_ticks=xt,
        x_scale="1000/K",
        y_axis=dict(ticks=yt, scale=mode),
        calibration=dict(x=xp, y=yp, residual_px=[xerr, yerr]),
        exclude_px=[],
    )


def identify(text, samples):
    text = compact(text)
    result = []
    for name, definition in samples.items():
        formula = definition["formula"]
        stem = re.sub(r"O\d+$", "O", formula)
        if (
            re.match(re.escape(name) + r"(?![a-zA-Z0-9-])", text)
            or text == formula
            or (len(stem) > 10 and text == stem)
        ):
            result.append(name)
    return result[0] if len(result) == 1 else None


def legends(im, plot, samples, reader):
    left, t, r, b = plot["frame_px"]
    w = r - left
    sub = im[t:b, left:r]
    res, _ = reader(cv2.resize(sub[:, :, ::-1], None, fx=2, fy=2), use_cls=False)
    ink = (sub.min(axis=2) < 220).astype("uint8")
    blobs = cv2.connectedComponentsWithStats(ink)[2][1:]
    traces = []
    swatches = []
    for box, tx, conf in res or []:
        x, y = map(int, np.min(box, axis=0) / 2)
        u, v = map(int, np.max(box, axis=0) / 2)
        name = identify(tx, samples)
        if conf < 0.65:
            continue
        symbols = []
        for row in blobs:
            i, j, a, h, c = map(int, row)
            if not (
                0.008 * w < a < 0.075 * w
                and 0.008 * w < h < 0.075 * w
                and 0.65 < a / h < 1.5
                and abs(j + h / 2 - (y + v) / 2) < (v - y) * 0.5
                and i + a < x + 2
                and x - i < 0.18 * w
                and c >= a * h * 0.45
            ):
                continue
            z = sub[j : j + h, i : i + a]
            pixels = z[z.min(2) < 195]
            if len(pixels) < a * h * 0.35:
                continue
            symbols.append((i, j, a, h, c, np.median(pixels, axis=0).astype(int).tolist()))
        if len(symbols) != 1:
            continue
        i, j, a, h, c, rgb = symbols[0]
        swatches.append((left + i, t + j, a, h, rgb))
        if not name:
            continue
        plot["exclude_px"].append([left + i - 2, t + min(j, y) - 2, left + u + 2, t + max(v, j + h) + 2])
        size = (a + h) / 2
        coverage = c / (a * h)
        # The inradius of triangular markers is smaller than that of squares.
        threshold = 0.64 if coverage > 0.9 else (0.56 if coverage > 0.68 else 0.41)
        tol = 85 if max(rgb) < 45 else max(15, min(42, int((255 - min(rgb)) * 0.48)))
        radius = round(max(1.5, size * 0.5 + max(plot["calibration"]["residual_px"])), 2)
        core = max(3, round(size * threshold))
        adjacent = [label for region, label, score in res or []
                    if score >= .8 and re.search(r"\bEa\s*=", label, re.I)
                    and 0 <= np.min(region,axis=0)[0]/2 - u <= w*.13
                    and abs(np.mean(region,axis=0)[1]/2 - (y+v)/2)<(v-y)*.4]
        traces.append(
            dict(
                sample=name,
                legend=tx,
                adjacent_energy=adjacent[0] if len(adjacent)==1 else None,
                legend_confidence=round(float(conf), 3),
                symbol_px=[left + i, t + j, a, h],
                coverage=round(coverage, 3),
                rgb=rgb,
                tolerance=tol,
                core_px=max(3, core - 1),
                min_core_px=core,
                max_span_px=round(size * 1.5),
                x_radius_px=radius,
                reading_radius_px=radius,
                basis="Native bitmap. Reading radius from symbol extent and tick residual, not experimental SD.",
            )
        )
    # A second, similarly sized glyph in the same legend column can share the
    # color even when its label is not a target. Color separation is then unsafe.
    for tr in traces:
        x, y, a, h = tr["symbol_px"]
        tr["ambiguous_color"] = any(
            abs(i - x) < a
            and abs(j - y) > h
            and 0.65 < u / a < 1.5
            and 0.65 < v / h < 1.5
            and max(abs(c - d) for c, d in zip(rgb, tr["rgb"])) <= tr["tolerance"]
            for i, j, u, v, rgb in swatches
        )
    return traces


def figure_hint(text):
    choices = {}
    for m in re.finditer(r"\bFig(?:ure)?\.?\s*(\d+)(?:\.\s*|\s+)(?=[A-Z(])", text):
        segment = re.split(r"\bFig(?:ure)?\.?\s*\d", text[m.end() : m.end() + 350], maxsplit=1)[0]
        if not (
            ASR.search(segment[:185])
            or re.search(r"Arrhenius|R\s*p\s+dependence on temperature", segment[:200], re.I)
        ):
            continue
        if re.search(
            r"predicted|simulation|literature data|calculated [A-Z]*ASR|full.cell", segment[:160], re.I
        ):
            continue
        choices[m[1]] = m.group() + segment
    if len(choices) == 1:
        number, quote = next(iter(choices.items()))
        panel = re.search(r"\(([a-z])\)[^()]{0,70}?(?:Arrhenius|R\s*p dependence)", quote)
        if panel:
            # Do not attribute later full-cell panels to the symmetric-cell legend.
            end = re.search(r"\([a-z]\)", quote[panel.end() :])
            if end:
                quote = quote[: panel.end() + end.start()]
        return number, panel[1] if panel else "", quote


def reported_range(doc, number):
    # This check runs after chart geometry and marker segmentation are fixed.
    ranges = {}
    prefix = r"(?:tested in the |testing )?temperature (?:range (?:of )?|between )"
    pattern = prefix + r"(\d{3,4})\s*(?:[~e–−-]|and|to)\s*(\d{3,4})\s*(?:°|/C14)\s*C"
    for page in doc["pages"]:
        text = normal(page["text"])
        for m in re.finditer(pattern, text, re.I):
            context = text[max(0, m.start() - 180) : m.end() + 160]
            if (
                re.search(r"\bFig(?:ure)?\.?\s*" + number + r"(?!\d)", context, re.I)
                and re.search(r"tested|impedance|ASR|polarization resistance|EIS", context, re.I)
                and int(m[1]) < int(m[2])
            ):
                ranges[int(m[1]), int(m[2])] = dict(page=page["page"], quote=context)
    if len(ranges) == 1:
        bounds, ref = next(iter(ranges.items()))
        return dict(reported_range_C=bounds, range_evidence=ref)
    if ranges:
        raise ValueError("conflicting test ranges")
    return {}


def bitmap_panels(pg):
    for idx, obj in enumerate(o for o in pg.get_objects() if o.type == 3):
        width, height = obj.get_px_size()
        if width < 200 or height < 150 or width * height > 20000000:
            continue
        im = np.asarray(obj.get_bitmap().to_pil().convert("RGB"))
        for frame in sorted(set(rects(im))):
            if min(frame[:2]) >= 3 and frame[2] - frame[0] >= 200 and frame[3] - frame[1] >= 130:
                yield idx, im, frame


def plot_series(root, docs, mapping):
    reader = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)
    accepted, pending = [], []
    for doc in docs:
        sha = doc["sha256"].lower()
        samples = mapping[sha]
        if not samples:
            continue
        with pf.PdfDocument(verified(root, doc)) as pdf:
            for page in doc["pages"]:
                hint = figure_hint(normal(page["text"]))
                if not hint:
                    continue
                number, panel, quote = hint
                n = page["page"]
                locator = f"Fig. {number}{panel}"
                pg = pdf[n - 1]
                for idx, im, frame in bitmap_panels(pg):
                    base = dict(source=sha, page=n, figure=locator, object_index=idx, frame_px=frame)
                    try:
                        plot = calibrate(im, frame, reader)
                    except ValueError as exc:
                        if "reciprocal-temperature" not in str(exc):
                            pending.append(dict(base, reason=str(exc)))
                        continue
                    if not (
                        ASR.search(quote)
                        or re.search(r"R\s*p\s+dependence", quote, re.I)
                        or re.search(r"AS[P]?R", str(plot["axis_ocr"]), re.I)
                    ):
                        pending.append(dict(base, reason="no ASR or polarization resistance caption"))
                        continue
                    plot.update(base, caption=quote, bitmap_size=[im.shape[1], im.shape[0]])
                    traces = legends(im, plot, samples, reader)
                    if not traces:
                        pending.append(dict(base, reason="no unambiguous matching legend"))
                        continue
                    for trace in traces:
                        name = trace["sample"]
                        if trace["ambiguous_color"] or any(
                            other is not trace
                            and (
                                name == other["sample"]
                                or max(abs(a - b) for a, b in zip(trace["rgb"], other["rgb"]))
                                <= max(trace["tolerance"], other["tolerance"])
                            )
                            for other in traces
                        ):
                            pending.append(dict(base, sample=name, reason="ambiguous legend or color"))
                            continue
                        try:
                            plot.update(reported_range(doc, number))
                            points, rejected = digitize(Image.fromarray(im), plot, trace)
                        except ValueError as exc:
                            pending.append(dict(base, sample=name, reason=str(exc)))
                            continue
                        pending.extend({**base, **p, "sample": name} for p in rejected)
                        if len(points) > 1 and any(
                            abs(a["pixel"]["x_px"] - b["pixel"]["x_px"]) < trace["x_radius_px"]
                            for a, b in zip(points, points[1:])
                        ):
                            pending.append(
                                dict(
                                    base,
                                    sample=name,
                                    reason="unresolved multiple series",
                                    candidates=points,
                                )
                            )
                            continue
                        if len(points) < 2:
                            pending.append(
                                dict(
                                    base,
                                    sample=name,
                                    reason="insufficient isolated markers",
                                    candidates=points,
                                )
                            )
                            continue
                        accepted.append(
                            dict(source=sha, sample=name, plot=plot, trace=trace, points=points)
                        )
    return accepted, pending
