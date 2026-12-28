"""Offline calibration for framed, marker-based transport and conductivity panels."""

import math
import re

import cv2
import numpy as np
from sofc_asr_plots import fit_axis, groups, rr, crops
from sofc_asr_sources import normal, compact


def ticks(im, box, side):
    """Read tick stubs outside the frame, independently of OCR text positions."""
    l, t, r, b = box
    dark = im.max(2) < 160
    if side == "x":
        z = dark[b + 4 : b + 19, l - 4 : r + 5].sum(0)
        origin = l
    else:
        patch = (
            dark[t - 4 : b + 5, l - 20 : l - 3] if side == "left" else dark[t - 4 : b + 5, r + 4 : r + 20]
        )
        z = patch.sum(1)
        origin = t
    return [round(float(np.mean(g))) + origin - 4 for g in groups(z >= 4) if len(g) < 11]


def number(text):
    label = compact(text).replace("−", "-").rstrip(".")
    sci = re.fullmatch(r"(\d+(?:\.\d+)?)[×xX]10(-?\d{1,2})", label)
    if sci:
        return float(sci[1]) * 10 ** int(sci[2])
    if re.fullmatch(r"-?\d+(?:\.\d+)?", label):
        return float(label)


def calibrate(labels, marks, low, high, horizontal):
    pairs = {}
    for px, text, score in labels:
        v = number(text)
        if v is None or score < 0.85 or not marks:
            continue
        coord = min(marks, key=lambda a: abs(a - px))
        if abs(coord - px) > max(5, (high - low) * 0.012):
            continue
        if coord in pairs and pairs[coord] != v:
            raise ValueError("contradictory tick readings")
        pairs[coord] = v
    # Decimal formatting prevents tiny scientific labels from being discarded by fit_axis.
    rows = [(x, format(y, ".14f"), 1.0) for x, y in pairs.items()]
    if not pairs or max(pairs) - min(pairs) < 0.55 * (high - low):
        raise ValueError("narrow calibration span")
    low, high = min(pairs), max(pairs)
    ends, anchors, err = fit_axis(rows, marks, low, high, "reciprocal" if horizontal else "linear")
    slope = (ends[1][1] - ends[0][1]) / (high - low)
    if slope == 0:
        raise ValueError("constant axis")
    return dict(anchors=sorted(anchors), slope=slope, intercept=ends[0][1] - low * slope, residual_px=err)


def read_axes(im, box, ocr):
    l, t, r, b = box
    if min(l - 20, t - 4) < 0 or b + 20 >= len(im):
        raise ValueError("clipped frame")
    ox, oy = max(0, l - 195), max(0, t - 26)
    items = ocr(im[oy : b + 180, ox : r + 190, ::-1].copy())[0] or []
    labels = []
    for poly, text, cf in items:
        xs, ys = np.array(poly).T
        labels.append(
            (
                round(float(min(xs))) + ox,
                round(float(max(xs))) + ox,
                round(float(np.mean(ys))) + oy,
                normal(text),
                float(cf),
            )
        )
    lower = " ".join(compact(s) for x, x2, y, s, cf in labels if y > b and cf > 0.8 and l < x < r)
    inverse = bool(re.search(r"1000/T.*K", lower, re.I))
    if not inverse and not re.search(r"Temperature[(/]*°C", lower, re.I):
        raise ValueError("unrecognized temperature units")
    xrows = [((x + x2) / 2, s, c) for x, x2, y, s, c in labels if b < y <= b + 90]
    xaxis = calibrate(xrows, ticks(im, box, "x"), l, r, True)
    out = dict(x=xaxis, temperature_scale="1000/K" if inverse else "°C")
    for side in ["left", "right"] if inverse else ["left"]:
        candidates = [
            (y, s, c)
            for x, x2, y, s, c in labels
            if t - 8 <= y <= b + 8
            and (x2 < l + 6 if side == "left" else x >= r - 5)
            and number(s) is not None
            and c >= 0.85
        ]
        marks = ticks(im, box, side)
        if len(candidates) < 3 and not inverse:
            for tag, (_, y), label, score in rr(ocr, crops(im, box)):
                if tag == "y" and not any(abs(v[0] - y) < 10 for v in candidates):
                    candidates.append((y, label, score))
        if len(candidates) < 3:
            raise ValueError("insufficient labelled ticks")
        axis = calibrate(candidates, marks, t, b, False)
        if inverse:
            x1, x2 = (max(0, l - 186), l - 127) if side == "left" else (r + 126, min(im.shape[1], r + 190))
        else:
            edge = min(
                x
                for x, x2, y, s, c in labels
                if x2 <= l + 6 and t - 7 <= y <= b + 7 and number(s) is not None and c >= 0.85
            )
            x1, x2 = max(0, edge - 82), edge
        patches = []
        for frac in [0.03, 0.10, 0.12]:
            margin = round((b - t) * frac)
            for width in (54, 62, 82) if not inverse else (x2 - x1,):
                patch = im[t + margin : b - margin, max(0, x2 - width) : x2, ::-1]
                if patch.size:
                    patches.append((side, frac, cv2.rotate(patch, cv2.ROTATE_90_CLOCKWISE)))
        names = [compact(s).lower().replace("−", "-") for _, _, s, c in rr(ocr, patches) if c >= 0.76]
        pattern = (
            (r"dchem.*cm2s-1" if side == "left" else r"kchem.*cms-1") if inverse else r"onductivity.*scm-1"
        )
        title = next((n for n in names if re.search(pattern, n)), None)
        if not title:
            raise ValueError(f"unresolved {side} axis units: {names}")
        axis["label"] = title
        out[side] = axis
    return out, labels


def colors(im):
    red = (im[:, :, 0] > 155) & (im[:, :, 1] < 145) & (im[:, :, 2] < 145)
    dark = (im.max(2) < 150) & (np.ptp(im, axis=2) < 34)
    return {"red": red, "dark": dark}


def legend_map(labels, box, masks, names, dual):
    l, t, r, b = box
    legends = {}
    for x, x2, cy, s, c in labels:
        if not (l < x < r and t < cy < b and c > 0.75):
            continue
        label = re.sub(r"^[-–~•○●◆]*[oO]?[-–]+", "", s)
        gas = re.fullmatch(r"(?:In )?(dry air|humid air(?:\s*\([^)]*\))?)", s, re.I)
        if gas and len(names) == 1:
            name = names[0]
        elif label in names and len(names) > 1:
            name = label
        else:
            continue
        # Verify the legend swatch next to the label; ignore axes and text elsewhere.
        x0 = max(0, x - l - round((0.28 if dual else 0.14) * (r - l)))
        x1 = min(r - l, x - l + (round(0.05 * (r - l)) if label != s else -6))
        y = cy - t
        region = {k: mask[max(0, y - 15) : y + 16, x0:x1] for k, mask in masks.items()}
        counts = {k: int(m.sum()) for k, m in region.items()}
        if max(counts.values()) < 40:
            continue
        color = max(counts, key=counts.get)
        if min(counts.values()) > 0.45 * max(counts.values()):
            raise ValueError("ambiguous legend color")
        if color in legends:
            raise ValueError("nonunique legend color")
        legends[color] = dict(
            sample=name,
            legend=s,
            y=y,
            x0=x0,
            x1=x1,
            text_end=x2 - l,
            **({"atmosphere": gas[1]} if gas else {}),
        )
    if len(legends) == 2 and (
        len({z["sample"] for z in legends.values()}) == 2
        or len({z.get("atmosphere") for z in legends.values() if z.get("atmosphere")}) == 2
    ):
        return legends
    if not legends and len(names) == 1 and not dual and masks["red"].sum() > 200:
        return {"red": dict(sample=names[0], legend="single series in caption")}
    raise ValueError("unresolved marker legend")


def markers(mask, legend, dual):
    m = mask.copy().astype("uint8")
    h, w = m.shape
    m[:3] = m[-3:] = 0
    m[:, :3] = m[:, -3:] = 0
    if "y" in legend:
        y = legend["y"]
        m[max(0, y - 24) : y + 25, max(0, legend["x0"] - 10) : legend["x1"] + 10] = 0
    # Remove thin connecting strokes, then use component size consensus.
    sz = 7 if dual else 5
    opened = cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (sz, sz)))
    comps = cv2.connectedComponentsWithStats(opened)[2][1:]
    candidates = [
        (x + (dx - 1) / 2, y + (dy - 1) / 2, int(dx), int(dy), int(n))
        for x, y, dx, dy, n in comps
        if sz + 2 <= min(dx, dy) and max(dx, dy) < 0.07 * w and 0.65 < dx / dy < 1.43 and n > 0.36 * dx * dy
    ]
    if len(candidates) < 4:
        raise ValueError("too few isolated marker components")
    size = float(np.median([z[3] for z in candidates]))
    items = [
        (float(x), float(y), area)
        for x, y, dx, dy, area in candidates
        if size * 0.71 <= dy <= size * 1.29 and size * 0.62 <= dx < size * 1.4
    ]
    if not dual:
        # Recheck clipped endpoints against visible half-symbols, never extrapolate a curve.
        for x, edge in [(0, m), (w - 1, m[:, ::-1])]:
            if any(abs(px - x) < size * 0.8 for px, _, _ in items):
                continue
            band = edge[:, max(3, round(size * 0.22)) : max(6, round(size * 0.48))]
            spans = [
                g
                for g in groups(band.any(1))
                if 0.64 * size <= len(g) <= 1.23 * size
                and band[g].mean() > 0.48
                and g[0] > 5
                and g[-1] < h - 6
            ]
            if len(spans) == 1:
                g = spans[0]
                items.append((float(x), float(np.mean(g)), int(band[g].sum())))
    return sorted(items), size


def arrows(mask):
    """Match axis direction from two visible arrowheads, independent of signal magnitude."""
    result = {}
    width = mask.shape[1]
    opened = cv2.morphologyEx(
        mask.astype("uint8"), cv2.MORPH_OPEN, np.ones((1, max(18, int(0.07 * width))), np.uint8)
    )
    for x, y, w, h, _ in cv2.connectedComponentsWithStats(opened)[2][1:]:
        if h > 6 or y < 10 or y + 10 >= len(mask):
            continue
        profile = mask[y - 9 : y + 10, x : x + w].sum(0)
        a, b = max(profile[: w // 3]), max(profile[-w // 3 :])
        if max(a, b) < h * 3 or max(a, b) < 1.32 * min(a, b):
            continue
        side = "left" if a > b else "right"
        if side in result:
            raise ValueError("multiple directional cues")
        result[side] = (int(x + w // 2), int(y + h // 2))
    if set(result) != {"left", "right"}:
        raise ValueError("missing axis arrows")
    return result


def separate(items, size):
    pairs = []
    for i in range(0, len(items), 2):
        pair = items[i : i + 2]
        if len(pair) != 2 or abs(pair[0][0] - pair[1][0]) > size * 0.4:
            raise ValueError("incomplete dual marker pairs")
        small, big = sorted(pair, key=lambda a: a[2])
        if big[2] < small[2] * 1.17:
            raise ValueError("indistinct marker shapes")
        pairs.append((small, big))
    if len(pairs) < 3 or max(z[0][2] for z in pairs) >= min(z[1][2] for z in pairs):
        raise ValueError("inconsistent marker classes")
    return [list(k) for k in zip(*pairs)]


def traces(im, box, axes, labels, names):
    l, t, r, b = box
    masks = colors(im[t : b + 1, l : r + 1])
    dual = "right" in axes
    legends = legend_map(labels, box, masks, names, dual)
    for entry in legends.values():
        if "y" in entry:
            y = entry["y"]
            masks["dark"][max(0, y - 24) : y + 25, max(0, entry["x0"] - 10) : entry["text_end"] + 6] = False
    outputs = []
    side_map = {}
    if dual:
        arrows_xy = arrows(masks["red"])
        red, size = markers(masks["red"], legends["red"], True)
        series = separate(red, size)
        for side, (x, y) in arrows_xy.items():
            # Interpolation is only for identifying the arrow's series, never for data.
            gaps = [abs(y - np.interp(x, [p[0] for p in s], [p[1] for p in s])) for s in series]
            if max(gaps) - min(gaps) < size or min(gaps) > 2 * size:
                raise ValueError("uncertain arrow-to-series assignment")
            side_map[int(np.argmin(gaps))] = side
        if len(side_map) != 2:
            raise ValueError("conflicting arrow assignments")
    for color, legend in legends.items():
        data, size = markers(masks[color], legend, dual)
        for j, pts in enumerate(separate(data, size) if dual else [data]):
            xs = np.array([x for x, y, area in pts])
            if len(xs) < 3 or np.ptp(xs) < 0.50 * (r - l) or np.min(np.diff(xs)) < 0.85 * size:
                raise ValueError("overlapping or sparse markers")
            if not dual and (len(xs) < 5 or np.max(np.diff(xs)) > 1.65 * np.median(np.diff(xs))):
                raise ValueError("irregular marker spacing")
            side = side_map[j] if dual else "left"
            kind = ("Dchem" if side == "left" else "kchem") if dual else "conductivity"
            info = dict(legend, color=color, axis=side, marker_diameter_px=size)
            if dual:
                info.update(arrow_xy_in_frame=arrows_xy[side], shape_class=["smaller", "larger"][j])
            outputs.append((kind, info, pts))
    if len(outputs) > 1:
        ref = np.array([p[0] for p in outputs[0][2]])
        if any(
            len(s) != len(ref)
            or max(abs(ref - np.array([p[0] for p in s]))) > info["marker_diameter_px"] * 0.4
            for _, info, s in outputs[1:]
        ):
            raise ValueError("unpaired multi-series markers")
    return outputs


def measure(box, axes, info, marker):
    x, y, area = marker
    px, py = x + box[0], y + box[1]
    xa, ya = axes["x"], axes[info["axis"]]
    xp = xa["slope"] * px + xa["intercept"]
    val = ya["slope"] * py + ya["intercept"]
    tol = info["marker_diameter_px"] / 2 + 1
    dx = abs(xa["slope"]) * (tol + xa["residual_px"])
    dy = abs(ya["slope"]) * (tol + ya["residual_px"])
    if axes["temperature_scale"] == "1000/K":
        if xp <= dx:
            raise ValueError("reciprocal temperature outside range")
        temp = 1000 / xp - 273.15
        dx = 1000 / (xp - dx) - 273.15 - temp
    else:
        temp = xp
    if val <= 0 or not math.isfinite(val) or not -273.15 < temp < 3000:
        raise ValueError("nonphysical marker coordinate")
    return dict(
        temperature_C=round(temp, 3),
        temperature_uncertainty_C=round(dx, 3),
        value=float(f"{val:.6g}"),
        reading_uncertainty=float(f"{dy:.4g}"),
        pixel=dict(x_px=px, y_px=py, component_area_px=area),
        acquisition="digitized_marker",
    )
