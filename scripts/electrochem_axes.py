"""Independent axis registration for paired cell plots and impedance spectra."""

import re
import cv2
import numpy as np
from chart_axes import axis_number, fit, read_labels
from sofc_asr_plots import crops, groups, rects, rr
from sofc_asr_sources import compact


def strips(im, frame, side):
    l, t, r, b = frame
    w, h = r - l, b - t
    pad = int(0.28 * w)
    lo, hi = (max(0, l - pad), l - 4) if side == "left" else (r + 5, min(im.shape[1], r + pad))
    roi = im[t + round(0.04 * h) : b - round(0.04 * h), lo:hi]
    if not roi.size:
        return
    ink = roi.max(2) < 165
    for g in groups(ink.any(0)):
        if len(g) < 0.027 * w:
            continue
        yy = np.flatnonzero(ink[:, g].any(1))
        if np.ptp(yy) < 0.2 * h:
            continue
        yield (
            side,
            (lo + int(g[0]), lo + int(g[-1])),
            np.ascontiguousarray(np.rot90(roi[yy[0] : yy[-1] + 1, g[0] : g[-1] + 1, ::-1], -1)),
        )


def insets(im, frame):
    l, t, r, b = frame
    return sorted(
        {
            (l + x, t + y, l + u, t + v)
            for x, y, u, v in rects(im[t : b + 1, l : r + 1])
            if x > 5
            and y > 5
            and u < r - l - 4
            and v < b - t - 4
            and u - x >= 0.16 * (r - l)
            and v - y >= 0.15 * (b - t)
        }
    )


def read_panel(im, frame, ocr):
    l, t, r, b = frame
    return read_labels(im, (l, t, min(im.shape[1], r + 115), b), ocr)


def mini_labels(im, box, ocr):
    l, t, r, b = box
    w = r - l
    x0 = max(0, l - round(0.23 * w))
    y0 = max(0, t - 14)
    region = im[y0 : b + round(0.15 * w), x0 : r + round(0.10 * w), ::-1].copy()
    zoom = cv2.resize(region, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)
    rows = []
    for poly, s, c in ocr(zoom)[0] or []:
        x, y = np.array(poly).T / 4
        rows.append(
            [int(round(min(x))) + x0, int(round(max(x))) + x0, int(round(np.mean(y))) + y0, s, float(c)]
        )
    return rows


def titles(im, frame, ocr, shared=None):
    l, t, r, b = frame
    w = r - l
    tiles = [q for side in ("left", "right") for q in strips(im, shared or frame, side)]
    # A horizontal title is read separately from the tick row.
    l2, t2, r2, b2 = shared or frame
    a = im[b2 + round(w * 0.086) : b2 + round(w * 0.164), l2:r2, ::-1]
    yy, xx = np.nonzero(a.max(2) < 168)
    if len(xx) and np.ptp(xx) > 0.13 * w:
        z = a[min(yy) : max(yy) + 1, min(xx) : max(xx) + 1]
        tiles.append(("x", (0, 0), np.ascontiguousarray(z)))
        tiles.append(
            (
                "x",
                (0, 0),
                cv2.copyMakeBorder(
                    cv2.resize(z, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC),
                    5,
                    5,
                    5,
                    5,
                    cv2.BORDER_CONSTANT,
                    value=(255,) * 3,
                ),
            )
        )
    tiles.extend(("x", (0, 0), z) for tag, _, z in crops(im, shared or frame) if tag == "xlabel")
    tiles.extend(
        [
            (key, loc, cv2.copyMakeBorder(z, 2, 2, 2, 2, cv2.BORDER_CONSTANT, value=(255,) * 3))
            for key, loc, z in tiles
            if key != "x"
        ]
    )
    readings = {"left": [], "x": [], "right": []}
    items = rr(ocr, tiles)
    for side, (x, x2), s, conf in items:
        if conf < 0.68:
            continue
        gap = l - x2 if side == "left" else (x - r if side == "right" else 0)
        readings[side].append((gap, s))
    return {side: [text for _, text in sorted(z)] for side, z in readings.items()}


def tick_positions(im, box, side):
    l, t, r, b = box
    depth = max(5, int((r - l) * 0.027))
    ink = im.max(2) < 166
    if side == "x":
        arr = ink[max(0, b - depth) : b + depth + 1, l : r + 1].T
        base, end = l, r
    else:
        x = l if side == "left" else r
        arr = ink[t : b + 1, max(0, x - depth) : x + depth + 1]
        base, end = t, b
    profile = arr.sum(1)
    cutoff = np.median(profile) + max(1.45, depth * 0.18)
    locs = [base + round(float(g.mean())) for g in groups(profile >= cutoff) if len(g) < max(7, depth * 0.6)]
    if side == "x" and r - l < 300:
        # A zoom panel often has just two dots of ink below the bottom stroke.
        prof = ink[b + 2 : b + 5, l : r + 1].sum(0)
        locs.extend(l + round(float(g.mean())) for g in groups(prof >= 2) if len(g) <= 4)
    return sorted(set([base, end] + [p for p in locs if base + 2 < p < end - 2]))


def registered_axis(im, box, labels, side, direction, mode="linear"):
    l, t, r, b = box
    w, h = r - l, b - t
    marks = tick_positions(im, box, side)
    pairs = {}
    for x, x2, y, s, c in labels:
        if side == "x" and b + 2 < y <= b + min(0.096 * w, 0.22 * h) and c > 0.81 and x2 - x > w * 0.48:
            parts = s.split()
            numbers = [axis_number(token) for token in parts]
            if len(parts) >= 3 and all(z is not None for z in numbers):
                coords = np.linspace(
                    x + (x2 - x) / (2 * len(parts)), x2 - (x2 - x) / (2 * len(parts)), len(parts)
                )
                spots = [min(marks, key=lambda m: abs(m - p)) for p in coords]
                if len(set(spots)) == len(parts) and max(abs(spots - coords)) < max(4, 0.012 * w):
                    pairs.update({p: (z, c) for p, z in zip(spots, numbers)})
            continue
        v = axis_number(s)
        if v is None or c < 0.70:
            continue
        if side == "x":
            coord = (x + x2) * 0.5
            if not b + 2 < y <= b + min(0.096 * w, 0.22 * h) or not l - w * 0.03 <= coord <= r + w * 0.03:
                continue
        elif side == "left":
            if not l - max(11, w * 0.068) <= x2 <= l + 3 or not t - 10 <= y <= b + 10:
                continue
            coord = y
        else:
            if not r - 3 <= x <= r + max(11, 0.07 * w) or not t - 10 <= y <= b + 10:
                continue
            coord = y
        p = min(marks, key=lambda k: abs(k - coord))
        limit = max(3.2, w * 0.0105)
        if abs(p - coord) > limit:
            if len(marks) > 3 or abs(p - coord) > limit * 1.2:
                continue
        if p not in pairs or c > pairs[p][1]:
            pairs[p] = (v, c)
    return fit([(k, v) for k, (v, c) in pairs.items()], w if side == "x" else h, direction, (mode,))


def ivp_axes(im, box, labels, names):
    l, t, r, b = box
    jtexts = names["x"] + [
        s for x, x2, y, s, c in labels if l < x < r and b < y < b + (r - l) * 0.22 and c > 0.8
    ]

    def identify(text):
        u = compact(text).replace("−", "-").replace("^", "")
        if re.search(r"(?i:currentdensity)[/(]?(m?A)cm-2", u):
            return "current"
        if re.search(r"(?i:powerdensity)[/(]?(m?W)cm-2", u):
            return "power"
        if re.search(r"(?i:voltage|potential)[/(]?[Vv]", u):
            return "voltage"

    def select(texts, kinds):
        for s in texts:
            kind = identify(s)
            if kind in kinds:
                return kind, s
        raise ValueError("unresolved dimension or unit on paired cell axes")

    _, name = select(jtexts, ("current",))
    unit = "mA cm⁻²" if "mA" in compact(name) else "A cm⁻²"
    axes = {"current": dict(registered_axis(im, box, labels, "x", 1), label=name, side="x", unit=unit)}
    for side in ("left", "right"):
        kind, title = select(names[side], ("power", "voltage"))
        if kind in axes:
            raise ValueError("duplicate paired ordinate")
        unit = "V" if kind == "voltage" else ("mW cm⁻²" if "mW" in compact(title) else "W cm⁻²")
        axes[kind] = dict(registered_axis(im, box, labels, side, -1), side=side, label=title, unit=unit)
    return axes


def spectral_axes(im, box, labels, names, kind):
    if kind == "Bode_phase":
        yname = next(
            (s for s in names["left"] if re.search("phaseangle", compact(s), re.I) and "°" in s), None
        )
        xname = next((s for s in names["x"] if "frequency(hz)" in compact(s).lower()), None)
        if not xname or not yname:
            raise ValueError("unverified phase or frequency units")
        return dict(
            x=dict(registered_axis(im, box, labels, "x", 1, "log10"), label=xname, unit="Hz"),
            y=dict(
                registered_axis(im, box, labels, "left", -1),
                label=yname,
                unit="°",
                quantity="-phase" if compact(yname).startswith(("-", "−")) else "phase",
            ),
        )

    def unit(s):
        label = compact(s)
        if re.search("[mkMμuµ][ΩQ]", label):
            return
        if re.search("[ΩQ]cm2", label):
            return "Ω cm²"
        if re.search("[ΩQ][)]?$", label) and "cm" not in label:
            return "Ω"

    real = next((s for s in names["x"] if re.search(r"ReZ", compact(s), re.I) and unit(s)), None)
    imag = next((s for s in names["left"] if re.search(r"ImZ", compact(s), re.I) and unit(s)), None)
    if not real or not imag:
        raise ValueError("unverified real/imaginary component titles")
    units = [unit(s) for s in (real, imag)]
    if not units[0] or units[0] != units[1]:
        raise ValueError("unconfirmed impedance units")
    neg = compact(imag).startswith(("-", "−"))
    # The printed sign and the tick direction are distinct. Some publishers reverse the scale.
    vertical = []
    for direction in (-1, 1):
        try:
            vertical.append(registered_axis(im, box, labels, "left", direction))
        except ValueError:
            continue
    if len(vertical) != 1:
        raise ValueError("ambiguous imaginary-axis direction")
    return dict(
        x=dict(registered_axis(im, box, labels, "x", 1), label=real, unit=units[0], quantity="Re Z"),
        y=dict(vertical[0], label=imag, unit=units[1], quantity="-Im Z" if neg else "Im Z"),
    )


def zoom_axes(im, box, labels, context, parent, ocr):
    """Re-register both inset axes. Keep the parent units and sign, never its tick scale."""
    for x, x2, y, text, confidence in labels:
        raw = compact(text)
        if confidence < 0.8 or not re.search(r"(?:Re|Im)Z", raw, re.I):
            continue
        if re.search(r"[mkMμuµ][ΩQ]", raw):
            raise ValueError("inset uses a different impedance magnitude")
        if ("cm2" in raw and parent["x"]["unit"] == "Ω") or (
            re.search(r"[ΩQ]\)?$", raw) and parent["x"]["unit"] == "Ω cm²"
        ):
            raise ValueError("inset area units disagree with main frame")
    out = {}
    for name, side in (("x", "x"), ("y", "left")):
        p = parent[name]
        direction = 1 if p["slope"] > 0 else -1
        options = []
        for region in (labels, context):
            try:
                options.append(registered_axis(im, box, region, side, direction))
            except ValueError:
                continue
        if not options and name == "x":
            tiles = [z for z in crops(im, box) if z[0] == "x"]
            rows = [(x - 2, x + 2, y, s, c) for _, (x, y), s, c in rr(ocr, tiles)]
            options.append(registered_axis(im, box, rows, side, direction))
        if not options:
            raise ValueError("inset tick registration failed")
        best = max(options, key=lambda z: (len(z["anchors"]), -z["residual_px"]))
        for alt in options:
            if any(
                abs((best["slope"] * x + best["intercept"] - v) / best["slope"]) > 4
                for x, v in alt["anchors"]
            ):
                raise ValueError("conflicting inset calibrations")
        out[name] = dict(best, unit=p["unit"], quantity=p["quantity"], parent_label=p["label"])
    return out
