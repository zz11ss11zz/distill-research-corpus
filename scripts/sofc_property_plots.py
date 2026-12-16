"""Learn temperature and property axes from plotted tick labels and geometry."""

import re
import math

import numpy as np
import cv2
from PIL import Image
import pypdfium2 as pf
from rapidocr_onnxruntime import RapidOCR
from sofc_asr_sources import normal, compact
from sofc_asr_plots import bitmap_panels, crops, rr, ticks, fit_axis, legends, groups, rects
from extract_measurement_series import digitize, verified, temperature, ordinate


def axis_patches(im, frame, side=0):
    left, t, r, b = frame
    w = r - left
    marks = ticks(
        im if not side else im[:, ::-1],
        frame if not side else (im.shape[1] - 1 - r, t, im.shape[1] - 1 - left, b),
    )[1]
    items = []
    for j, z in marks:
        if z < max(4, 0.009 * w):
            continue
        y = max(0, j - round(0.033 * w))
        y2 = min(im.shape[0], j + round(0.033 * w))
        x = max(0, left - round(0.105 * w)) if not side else r + round(0.005 * w)
        x2 = left - round(0.005 * w) if not side else r + round(0.105 * w)
        rc = im[y:y2, x:x2]
        if not rc.size:
            continue
        mask = rc.max(2) < 180
        g = groups(
            cv2.dilate(
                mask.any(0).astype("uint8")[None, :], np.ones((1, max(3, round(0.012 * w))), np.uint8)
            )[0]
        )
        if not g:
            continue
        cols = g[0 if side else -1]
        z = rc[:, cols[0] : cols[-1] + 1]
        yy, xx = np.nonzero(z.max(2) < 180)
        if len(yy) < 10:
            continue
        z = z[min(yy) : max(yy) + 1, min(xx) : max(xx) + 1]
        if min(z.shape[:2]) < 4:
            continue
        for pad in [2, 5]:
            zz = cv2.copyMakeBorder(
                z[:, :, ::-1], pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=(255,) * 3
            )
            items.append(["y", (j, side), zz])
    return items


def log_ticks(im, frame, labels, dual):
    left, t, r, b = frame
    w = r - left
    marks = ticks(im, frame)[1]
    readings = labels.get("extra", [])
    values = [{}, {}]

    def add(j, side, text):
        s = compact(text).replace("−", "-").strip('"-')
        m = re.fullmatch(r"(?:[I1]?E|10)-([1-9])", s)
        if m:
            v = -int(m[1])
        elif re.fullmatch(r"0?\.0*1", s):
            v = -len(s.split(".")[1])
        else:
            return
        if j in values[side] and values[side][j] != v:
            raise ValueError("conflicting tick OCR")
        values[side][j] = v

    for _, (j, side), s, cf in readings:
        if cf > 0.56:
            add(j, side, s)
    for tag, (x, y), s, cf in labels["base"]:
        if tag != "y" or cf < 0.62:
            continue
        tick = min(marks, key=lambda z: abs(y - z[0]), default=None)
        if tick and abs(tick[0] - y) < w * 0.012:
            add(tick[0], 0, s)
    pooled = sorted(set((j, val) for side in values for j, val in side.items()))
    if len(values[0]) < 2 or (dual and len(values[1]) < 2) or len(pooled) < 2:
        raise ValueError("missing log ticks")
    px, v = np.array(pooled).T
    if dual and (len(pooled) < 3 or any(np.ptp(list(z)) < 0.4 * (b - t) for z in values)):
        raise ValueError("dual axes not independently anchored")
    if np.ptp(px) < 0.4 * (b - t):
        raise ValueError("insufficient log span")
    slope, intercept = np.polyfit(px, v, 1)
    if slope >= 0:
        raise ValueError("invalid decades")
    error = float(max(abs(px - (v - intercept) / slope)))
    if error > max(2, 0.004 * w):
        raise ValueError("decades disagree")
    # Two printed labels are usable only if minor ticks independently
    # confirm the nonlinear positions of at least five subdivisions.
    if len(pooled) == 2:
        if abs(v[1] - v[0]) != 1:
            raise ValueError("no complete decade")
        expected = [(v[1] + math.log10(n) - intercept) / slope for n in range(2, 10)]
        if sum(any(abs(y - j) < 2.6 for j, z in marks) for y in expected) < 5:
            raise ValueError("minor tick test")
    axis = [[i, round(float(i * slope + intercept), 10)] for i in (t, b)]
    return axis, pooled, round(error, 3), values


def axes4(im, frame, reader):
    left, t, r, b = frame
    w = r - left
    labels = rr(reader, crops(im, frame))
    titles = {k: compact(s) for k, loc, s, cf in labels if cf >= 0.65 or (k == "ylabel" and cf >= 0.5)}
    x, y = titles.get("xlabel", ""), titles.get("ylabel", "")
    reciprocal = bool(re.match(r"1000/?T.*K", x, re.I))
    if not reciprocal and not re.search("Temperature.*°C", x, re.I):
        raise ValueError("x title")
    is_ln = bool(re.match("^[Il]n", y))
    kind = None
    if reciprocal and "cm" in y:
        if re.match("^(?:[Il]n[([]?)?D", y):
            kind = "Dchem"
        elif re.match("^(?:[Il]n[([]?)?[kK]", y):
            kind = "kchem"
    elif not reciprocal:
        if re.search("conductivit.*S", y, re.I):
            kind = "conductivity"
        elif "nonstoichiomet" in y:
            kind = "delta"
    if not kind:
        raise ValueError("y title")
    if reciprocal and not is_ln and not re.search(r"(?:chem|ehem|^D\.)", y, re.I):
        raise ValueError("transport basis")
    tx, ty = ticks(im, frame)
    xc, xp, xe = fit_axis(
        [(loc[0], s, cf) for k, loc, s, cf in labels if k == "x"], [u for u, z in tx], left, r, "reciprocal"
    )
    mode = "ln" if is_ln else ("log10" if reciprocal else "linear")
    dual = False
    extra = []
    if mode == "log10":
        if kind == "Dchem" and im.shape[1] - r > 0.13 * w:
            side = im[t + (b - t) // 7 : b - (b - t) // 7, r + round(0.1 * w) : r + round(0.22 * w), ::-1]
            extra = rr(reader, [("right", (0, 0), np.rot90(side, -1))])
            dual = bool(re.search(r"^K.*cm", compact(extra[0][2]), re.I))
        patches = axis_patches(im, frame) + (axis_patches(im, frame, 1) if dual else [])
        extra += rr(reader, patches)
        yc, yp, ye, validation = log_ticks(
            im, frame, dict(base=labels, extra=[q for q in extra if q[0] == "y"]), dual
        )
    else:
        rows = [(loc[1], s, cf) for k, loc, s, cf in labels if k == "y"]
        if kind == "conductivity":
            extra = rr(reader, axis_patches(im, frame))
            rows = list(
                {pos[0]: (pos[0], s.strip(" -"), cf) for tag, pos, s, cf in extra if cf > 0.75}.values()
            )
        yc, yp, ye = fit_axis(rows, [u for u, z in ty], t, b, mode)
    pad = max(3, round(w * 0.007))
    return dict(
        frame_px=frame,
        panel_px=[left + pad, t + pad, r - pad, b - pad],
        exclude_px=[],
        x_ticks=xc,
        y_axis=dict(ticks=yc, scale=mode),
        x_scale="1000/K" if reciprocal else "C",
        calibration=dict(x=xp, y=yp, residual_px=[xe, ye]),
        axis_ocr=labels + extra,
        kind=kind,
        dual=dual,
    )


def direction(mask):
    labels = cv2.connectedComponentsWithStats(mask.astype("uint8"))[2][1:]
    found = []
    for i, j, a, h, c in labels:
        if 3 * h < a < mask.shape[1] * 0.2 and h >= 4:
            profile = mask[j : j + h, i : i + a].sum(0)
            if np.median(profile) > 0.65 * h:
                continue
            pos = np.mean(np.flatnonzero(profile >= 0.8 * h)) / a
            if pos < 0.4 or pos > 0.6:
                found.append(("Dchem" if pos < 0.4 else "kchem", list(map(int, (i, j, a, h)))))
    return found[0] if len(found) == 1 else None


def style(sample, name, size, rgb, **extras):
    return dict(
        sample=sample,
        legend=name,
        rgb=rgb,
        tolerance=50,
        core_px=max(3, int(0.65 * size)),
        min_core_px=max(3, int(0.65 * size)),
        max_span_px=round(size * 1.6),
        x_radius_px=size / 2 + 1,
        reading_radius_px=size / 2 + 1,
        basis="Half symbol extent plus one native pixel",
        **extras,
    )


def arrow_traces(im, plot, name):
    left, t, r, b = plot["frame_px"]
    region = im[t:b, left:r].astype("int16")
    w = r - left
    kernel = max(3, round(0.009 * w))
    traces = []
    for channel in range(3):
        mask = region[:, :, channel] - np.delete(region, channel, axis=2).max(2) > 60
        arrow = direction(mask)
        if not arrow:
            continue
        kind, (i, j, a, h) = arrow
        mask[j : j + h, i : i + a] = False
        # Remove thin lines. A seam or arrow cannot supply a point.
        solid = cv2.morphologyEx(mask.astype("uint8"), cv2.MORPH_CLOSE, np.ones((kernel, kernel), np.uint8))
        opened = cv2.morphologyEx(solid, cv2.MORPH_OPEN, np.ones((kernel + 1, kernel + 1), np.uint8))
        blobs = cv2.connectedComponentsWithStats(opened)[2][1:]
        sizes = [
            float((u + v) / 2)
            for x, y, u, v, n in blobs
            if 0.7 < u / v < 1.4
            and n > u * v * 0.60
            and u < w * 0.05
            and mask[y : y + v, x : x + u].mean() > 0.48
        ]
        if len(sizes) < 3 or len(sizes) != len(blobs) or max(sizes) > min(sizes) * 1.45:
            continue
        # Use the original mask for positions. Opening is for size estimation only.
        rgb = [0, 0, 0]
        rgb[channel] = 255
        trace = style(
            name,
            kind + " axis arrow",
            float(np.median(sizes)),
            rgb,
            channel=channel,
            arrow_px=[left + i, t + j, a, h],
            kind=kind,
        )
        trace.update(tolerance=0, core_px=kernel + 1, min_core_px=kernel + 1)
        cleaned = np.full_like(im, 255)
        cleaned[t:b, left:r][solid > 0] = rgb
        traces.append((trace, cleaned))
    if len(traces) == 2 and len({a["kind"] for a, z in traces}) == 2:
        return traces
    return []


def edge_readings(im, plot, trace, points):
    """Only count a partially occluded square with three complete visible edges."""
    left, t, r, b = plot["panel_px"]
    _, _, u, v = trace["symbol_px"]
    mask = (im[t:b, left:r].max(2) <= trace["tolerance"]).astype("uint8")
    accepted, issues = [], []
    for row in cv2.connectedComponentsWithStats(mask)[2][1:]:
        i, j, a, h, n = map(int, row)
        if a != u or h != v or n / (a * h) < 0.48:
            continue
        raw = im[t + j : t + j + h, left + i : left + i + a].astype("int16")
        if not np.any(raw.max(2) - raw.min(2) > 60):
            continue
        x, y = left + i + (a - 1) / 2, t + j + (h - 1) / 2
        if any(x0 <= x <= x1 and y0 <= y <= y1 for x0, y0, x1, y1 in plot.get("exclude_px", [])):
            continue
        if any(math.hypot(p["pixel"]["x_px"] - x, p["pixel"]["y_px"] - y) < u for p in points):
            continue
        z = mask[j : j + h, i : i + a]
        edges = [bool(s.all()) for s in (z[0], z[-1], z[:, 0], z[:, -1])]
        pixel = dict(x_px=x, y_px=y, span_px=[a, h], complete_edges=edges, visible_fraction=n / (a * h))
        if sum(edges) < 3:
            issues.append(dict(pixel=pixel, reason="insufficient complete symbol edges"))
            continue
        val = ordinate(y, plot["y_axis"])
        temp = round(temperature(x, plot), 1)
        ex = max(abs(temp - temperature(x + sign * trace["x_radius_px"], plot)) for sign in (-1, 1))
        ey = max(
            abs(val - ordinate(y + sign * trace["reading_radius_px"], plot["y_axis"])) for sign in (-1, 1)
        )
        if val <= 0 or ey <= 0:
            continue
        digits = 1 - math.floor(math.log10(ey))
        rounded = round(val, digits)
        accepted.append(
            dict(
                page=plot["page"],
                locator=plot["figure"],
                marker=trace["legend"],
                pixel=pixel,
                value=rounded,
                temperature_C=temp,
                temperature_uncertainty_C=math.ceil(ex * 10) / 10,
                reading_uncertainty=math.ceil((ey + abs(val - rounded)) * 10**digits) / 10**digits,
                acquisition="graph_estimate",
                approximate=True,
                temperature_basis="three_complete_square_edges",
                uncertainty_basis=trace["basis"],
            )
        )
    return accepted, issues


def formula_squares(im, plot, samples, reader):
    # Small subscript glyphs are checked twice, with an isolated legend row
    # and with full-panel OCR. Reject conflicting or partial formulas.
    left, t, r, b = plot["frame_px"]
    z = im[t:b, left:r]
    w = r - left
    res, _ = reader(z[:, :, ::-1].copy(), use_cls=False)
    blobs = cv2.connectedComponentsWithStats((z.max(2) < 120).astype("uint8"))[2][1:]

    def simplify(s):
        s = re.sub(r"[-−](?:δ|[68])$", "", compact(s))
        s = re.sub(r"(?<=[a-z])o(?=\.)", "0", s)
        return re.sub(r"(?<=\d)[Ss](?=[A-Z]|$)", "5", s)

    for box, txt, conf in res or []:
        x = float(np.min(box, axis=0)[0])
        y = float(np.mean(box, axis=0)[1])
        labels = [k for k, s in samples.items() if s["formula"] == simplify(txt)]
        if len(labels) != 1 or conf < 0.55:
            continue
        options = [
            list(map(int, (i, j, u, v)))
            for i, j, u, v, c in blobs
            if 0.006 * w < u < 0.05 * w
            and 0.8 < u / v < 1.2
            and c >= u * v * 0.92
            and 0 < x - i - u < w * 0.08
            and abs(j + v / 2 - y) < v
        ]
        if len(options) != 1:
            continue
        i, j, u, v = options[0]
        roi = z[max(0, j - round(1.5 * v)) : j + 3 * v, i + u + 5 : i + round(w * 0.236), ::-1]
        if not roi.size:
            continue
        _, _, second, cf = rr(reader, [("formula", (0, 0), roi)])[0]
        if cf < 0.6 or simplify(second) != simplify(txt):
            continue
        trace = style(
            labels[0],
            txt,
            u,
            [0, 0, 0],
            second_reading=second,
            kind=plot["kind"],
            symbol_px=[left + i, t + j, u, v],
        )
        plot["exclude_px"].append([left + i - 2, t + j - 2, left + i + u + 2, t + j + v + 2])
        trace.update(tolerance=119, core_px=max(3, round(0.75 * u)), min_core_px=max(3, round(0.75 * u)))
        # Only complete, separated filled-square components, not axis lettering.
        filtered = np.full_like(im, 255)
        for xx, yy, a, h, n in blobs:
            if abs(a - u) <= 1 and abs(h - v) <= 2 and n >= a * h * 0.75:
                filtered[t + yy : t + yy + h, left + xx : left + xx + a] = z[yy : yy + h, xx : xx + a]
        yield trace, filtered


def trace_images(im, plot, samples, reader):
    if plot["dual"]:
        if len(samples) != 1:
            return []
        name = next(iter(samples))
        found = legends(
            im, plot, {k: dict(formula=k) for k in ["D", "K", "Dchem", "kchem", "Kchem"]}, reader
        )
        if not found:
            return arrow_traces(im, plot, name)
        for tr in found:
            tr["kind"] = "Dchem" if tr["sample"].startswith("D") else "kchem"
            tr["sample"] = name
        if len(found) != 2 or len({tr["kind"] for tr in found}) < 2:
            return []
    else:
        found = legends(im, plot, samples, reader)
        if not found and plot["kind"] == "conductivity":
            return list(formula_squares(im, plot, samples, reader))
        for tr in found:
            tr["kind"] = plot["kind"]
    return [
        (tr, im)
        for tr in found
        if not tr["ambiguous_color"]
        and sum(z["sample"] == tr["sample"] and z["kind"] == tr["kind"] for z in found) == 1
    ]


def captions(text):
    text = normal(text)
    pattern = r"\bFig(?:ure)?\.?\s*(\d+)\.?\s+(?=\(?[a-z]\)|[A-Z])"
    out = {}
    for match in re.finditer(pattern, text):
        cap = re.split(r"\bFig(?:ure)?\.?\s*\d", text[match.end() : match.end() + 320], maxsplit=1)[0]
        cap = re.split(r"\([c-f]\)\s+", cap, maxsplit=1)[0]
        if re.search(r"^(?:\([a-z]\)\.|.*?(?:predicted only|simulated |tracer diffusion))", cap, re.I):
            continue
        if re.search(r"D\s*chem|k\s*chem|oxygen di\s*ffusiv|surface.exchange", cap, re.I):
            group = "transport"
        elif re.search(r"(?:electrical )?conductivity (?:on |vs\.? )?temperature", cap, re.I):
            group = "conductivity"
        elif re.search("oxygen nonstoichiomet", cap, re.I):
            group = "delta"
        else:
            continue
        out[match[1]] = (group, text[match.start() : match.end()] + cap)
    return out


def binding(caps, plot, samples):
    kind = plot["kind"]
    group = "transport" if kind in ("Dchem", "kchem") else kind
    choices = [(k, cap) for k, (g, cap) in caps.items() if g == group]
    if len(choices) != 1:
        raise ValueError("ambiguous figure caption")
    no, cap = choices[0]
    if plot["dual"]:
        if len(samples) != 1 or next(iter(samples)) not in cap:
            raise ValueError("dual panel sample unresolved")
        if not (re.search(r"D\s*chem", cap, re.I) and re.search(r"k\s*chem", cap, re.I)):
            raise ValueError("dual property labels unresolved")
    parts = list(re.finditer(r"(?:^|\s)\(?([a-z])\)\s+", cap))
    letters = []
    for i, tag in enumerate(parts):
        clause = cap[tag.end() : parts[i + 1].start() if i + 1 < len(parts) else len(cap)]
        if kind == "Dchem" and re.search(r"D\s*chem|di\s*ffus", clause, re.I):
            letters.append(tag[1])
        if kind == "kchem" and re.search(r"k\s*chem|surface.exchange", clause, re.I):
            letters.append(tag[1])
    panel = letters[0] if len(letters) == 1 else ""
    return "Fig. " + no + panel, cap


def property_plots(root, docs, mapping):
    reader = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)
    accepted, issues = [], []
    for doc in docs:
        sha = doc["sha256"].lower()
        samples = mapping[sha]
        if not samples:
            continue
        with pf.PdfDocument(verified(root, doc)) as pdf:
            for p in doc["pages"]:
                caps = captions(p["text"])
                if not caps:
                    continue
                pg = pdf[p["page"] - 1]

                def candidates():
                    for idx, im, frame in bitmap_panels(pg):
                        yield dict(bitmap_index=idx), im, frame
                    if found or pg.get_width() * pg.get_height() * 25 > 22000000:
                        return
                    im = np.asarray(pg.render(scale=5).to_pil().convert("RGB"))
                    for frame in sorted(set(rects(im, page=True))):
                        if (
                            min(frame[:2]) >= 3
                            and frame[2] - frame[0] >= 250
                            and frame[3] - frame[1] >= 160
                        ):
                            yield dict(render_scale=5), im, frame

                found = set()
                for origin, im, frame in candidates():
                    loc = dict(source_sha256=sha, page=p["page"], frame_px=frame, **origin)
                    try:
                        plot = axes4(im, frame, reader)
                        figure, cap = binding(caps, plot, samples)
                    except ValueError as exc:
                        if str(exc) not in ("x title", "y title", "ambiguous figure caption"):
                            issues.append(dict(loc, reason=str(exc)))
                        continue
                    plot.update(loc, figure=figure, caption=cap)
                    traces = trace_images(im, plot, samples, reader)
                    if not traces:
                        issues.append(
                            dict(loc, figure=figure, reason="no independently confirmed legend and markers")
                        )
                        continue
                    for tr, filtered in traces:
                        label = tr["sample"]
                        kind = tr["kind"]
                        target = dict(loc, figure=figure, sample=label, kind=kind)
                        try:
                            points, bad = digitize(Image.fromarray(filtered), plot, tr)
                            if "second_reading" in tr:
                                edge, pending = edge_readings(im, plot, tr, points)
                                points.extend(edge)
                                points.sort(key=lambda p: p["pixel"]["x_px"])
                                bad.extend(pending)
                        except ValueError as exc:
                            issues.append(dict(target, reason=str(exc)))
                            continue
                        issues.extend({**target, **z} for z in bad)
                        if len(points) < 2 or any(
                            abs(a["pixel"]["x_px"] - b["pixel"]["x_px"]) < tr["x_radius_px"]
                            for a, b in zip(points, points[1:])
                        ):
                            issues.append(dict(target, reason="unresolved series", candidates=points))
                            continue
                        found.add(figure)
                        accepted.append(dict(target, plot=plot, trace=tr, points=points))
                for num, (group, cap) in caps.items():
                    if not any(re.fullmatch("Fig\\. " + num + "[a-z]?", tag) for tag in found):
                        issues.append(
                            dict(
                                source_sha256=sha,
                                page=p["page"],
                                figure="Fig. " + num,
                                group=group,
                                caption=cap,
                                reason="inspect figure for unsupported or continuous series",
                            )
                        )
    return accepted, issues
