"""Calibrate an ASR or normalized relaxation chart from independent labelled ticks."""

from itertools import combinations
import math
import re

import cv2
import numpy as np

from axis_markers import ticks as outside
from sofc_asr_plots import rr, crops, ticks
from sofc_asr_sources import compact, normal


def read_labels(im, frame, ocr):
    l, t, r, b = frame
    ox, oy = max(0, l - 185), max(0, t - 72)
    region = im[oy : b + 166, ox : r + 70, ::-1].copy()
    labels = []
    for poly, text, confidence in ocr(region)[0] or []:
        x, y = np.array(poly).T
        labels.append(
            (
                int(round(min(x))) + ox,
                int(round(max(x))) + ox,
                int(round(np.mean(y))) + oy,
                normal(text),
                float(confidence),
            )
        )
    return labels


def axis_number(text):
    # Sometimes the panel letter or the end of a tick is recognized with the number.
    cleaned = re.sub(r"^(?:\([a-z]\)|[a-z]\s+)\s*", "", normal(text))
    cleaned = cleaned.strip().rstrip("+:−- ").replace("−", "-")
    if re.fullmatch(r"-?(?:0|[1-9]\d*)(?:\.\d+)?", cleaned):
        return float(cleaned)


def fit(pairs, span, direction, modes=("linear",)):
    """Require three consistent anchors. An equally good but different scale fails closed."""
    clean = sorted(set(pairs))
    if not 3 <= len(clean) <= 48:
        raise ValueError("insufficient or crowded tick labels")
    trials = {}
    for mode in modes:
        data = [(x, math.log10(y) if mode == "log10" else y) for x, y in clean if mode != "log10" or y > 0]
        for (u, a), (v, b) in combinations(data, 2):
            if v - u < span * 0.46 or direction * (b - a) <= 0:
                continue
            scale = (b - a) / (v - u)
            same = [(x, y) for x, y in data if abs(x - u - (y - a) / scale) <= 3.2]
            if len(same) < 3 or len(same) < 0.7 * len(clean):
                continue
            xs, ys = np.array(same).T
            if len(set(xs)) < len(xs) or len(set(ys)) < len(ys):
                continue
            slope, intercept = np.polyfit(xs, ys, 1)
            err = float(max(abs(xs - (ys - intercept) / slope)))
            if err > 2.6:
                continue
            trials[mode, tuple(same)] = dict(
                scale=mode,
                slope=float(slope),
                intercept=float(intercept),
                anchors=[[int(x), round(10**y, 12) if mode == "log10" else y] for x, y in same],
                residual_px=round(err, 4),
            )
    if not trials:
        raise ValueError("no supported tick calibration")
    best = max(len(a["anchors"]) for a in trials.values())
    winners = [v for v in trials.values() if len(v["anchors"]) == best]
    if len(winners) != 1:
        raise ValueError("ambiguous linear or logarithmic scale")
    return winners[0]


def read_value(axis, pos):
    z = pos * axis["slope"] + axis["intercept"]
    if axis["scale"] == "log10":
        if not -100 < z < 100:
            raise ValueError("unphysical log span")
        return 10**z
    if axis["scale"] == "inverse_K":
        if z <= 0:
            raise ValueError("invalid inverse temperature")
        return 1000 / z - 273.15
    return z


def interval(axis, pos, radius):
    distance = radius + 1 + axis["residual_px"]
    bounds = sorted(read_value(axis, x) for x in (pos - distance, pos + distance))
    return read_value(axis, pos), bounds


def vertical_label(im, frame, ocr):
    l, t, r, b = frame
    w = min(r - l, 760)
    tiles = []
    for margin in (0.145, 0.06, 0.20):
        d = int((b - t) * margin)
        for frac in (0.094, 0.112, 0.132, 0.155, 0.074):
            right = l - int(frac * w)
            if right <= 8:
                continue
            patch = im[t + d : b - d, max(0, right - int(0.082 * w)) : right, ::-1]
            tiles.append(("title", frac, cv2.rotate(patch, cv2.ROTATE_90_CLOCKWISE)))
    readings = [compact(s) for _, _, s, c in rr(ocr, tiles) if c >= 0.66]
    titles = [x for x in readings if re.search(r"ASR.*[ΩQ].{0,3}cm2", x, re.I)]
    if not titles:
        raise ValueError("ASR area unit could not be confirmed")
    return max(titles, key=lambda x: ("Ω" in x, "@" in x, -len(x)))


def calibrate(im, frame, labels, ocr):
    l, t, r, b = frame
    w, h = r - l, b - t
    if min(l - 22, t - 4, im.shape[0] - b - 20) < 0:
        raise ValueError("cropped axes")
    bottom = [
        (compact(s), y)
        for x, x2, y, s, c in labels
        if b < y < b + min(155, h * 0.26) and l < x < r and c > 0.76
    ]
    inverse = next((s for s, y in bottom if re.search(r"1000[/·.]T.*K", s, re.I)), "")
    time = next((s for s, y in bottom if re.fullmatch(r"time[/(]?[sh]\)?", s, re.I)), "")
    if not time and not inverse and any(s.lower().startswith("time") for s, y in bottom):
        region = im[
            b + round(0.09 * w) : b + round(0.205 * w), l + round(0.285 * w) : r - round(0.285 * w), ::-1
        ]
        if region.size:
            text = compact(rr(ocr, [("time", 0, region)])[0][2])
            if re.fullmatch(r"time[/(]?[sh]\)?", text, re.I):
                time = text
    bars = next((s for s, y in bottom if s.lower() == "atmosphere"), "")
    if sum(map(bool, (time, inverse, bars))) != 1:
        raise ValueError("unsupported horizontal dimension")
    kind = "bars" if bars else "arrhenius" if inverse else ("ecr" if "s" in time.lower() else "stability")
    side = rr(ocr, crops(im, frame))
    if kind == "ecr":
        name = next((s for key, _, s, c in side if key == "ylabel" and "∞" in s and "/" in s), None)
        if not name:
            raise ValueError("unresolved normalized response")
    else:
        name = vertical_label(im, frame, ocr)
    # Interior and exterior tick detectors cover fine frames and bold outward ticks.
    inner = ticks(im, frame)
    mx = sorted(set(outside(im, frame, "x") + [l, r] + [x for x, k in inner[0] if k >= 3]))
    my = sorted(set(outside(im, frame, "left") + [t, b] + [y for y, k in inner[1] if k >= 3]))
    xrows, yrows = {}, {}

    def take(rows, marks, coord, label, confidence, limit):
        v = axis_number(label)
        if v is None or confidence < 0.79:
            return
        px = min(marks, key=lambda z: abs(z - coord))
        if marks is my and (abs(coord - t) <= 7 or abs(coord - b) <= 6):
            px = t if abs(coord - t) < abs(coord - b) else b
        if abs(px - coord) <= limit:
            rows.setdefault(px, v)

    for x, x2, y, s, c in labels:
        if b < y < b + min(65, h * 0.15) and l - 70 < x and x2 < r + 70:
            take(xrows, mx, (x + x2) / 2, s, c, max(5, w * 0.009))
        if l - min(170, w * 0.3) < x2 <= l + 6 and t - 9 <= y <= b + 9 and x2 > l - 48:
            take(yrows, my, y, s, c, 14 if re.match(r"\([a-z]\)", s) else 6)
    for key, (x, y), s, c in side:
        if key == "y":
            take(yrows, my, y, s, c, 6)
    ay = fit(yrows.items(), h, -1, ("linear",) if kind == "ecr" else ("linear", "log10"))
    ay["label"] = name
    if bars:
        return kind, dict(x={"label": bars, "scale": "categorical"}, y=ay)
    ax = fit(xrows.items(), w, 1)
    if inverse:
        if ay["scale"] != "log10":
            raise ValueError("Arrhenius log scale not verified")
        ax["scale"] = "inverse_K"
    if kind == "ecr" and (min(v for _, v in ay["anchors"]) > 0.05 or max(v for _, v in ay["anchors"]) < 0.94):
        raise ValueError("normalized response bounds unresolved")
    ax["label"] = inverse or time
    return kind, dict(x=ax, y=ay)
