"""Legend-anchored chart reads. All positions below are in native bitmap pixels."""

import math
import re

import cv2
import numpy as np

from chart_axes import interval
from sofc_asr_sources import compact, normal


def _hsv(image):
    return cv2.cvtColor(image, cv2.COLOR_RGB2HSV).astype(int)


def color_mask(image, rgb, narrow=False):
    h, s, v = _hsv(image).transpose(2, 0, 1)
    hue, sat, val = _hsv(np.uint8([[rgb]]))[0, 0]
    if sat < 45:
        return (np.ptp(image, axis=2) < 48) & (v < max(135, min(160, val + 90)))
    diff = abs(h - hue)
    return (
        (np.minimum(diff, 180 - diff) <= (3 if narrow else 6))
        & (s >= (85 if narrow else 58))
        & (v >= max(val - 90, 55))
    )


def swatch(image, frame, left, cy, line):
    """Associate the nearest isolated legend glyph on this row, even in a later column."""
    l, t, r, b = frame
    w, h = r - l, b - t
    x0, x1 = max(l + 3, left - round(w * (0.24 if line else 0.125))), left - max(2, round(w * 0.006))
    gap = max(10, round(min(w, h) * 0.035))
    y0, y1 = max(t + 3, cy - gap), min(b - 2, cy + gap + 1)
    if x1 <= x0 or y0 >= y1:
        raise ValueError("no room for legend glyph")
    region = image[y0:y1, x0:x1]
    hsv = _hsv(region)
    ink = (hsv[:, :, 1] >= 60) & (hsv[:, :, 2] >= 54)
    if line:
        ink |= hsv[:, :, 2] < 145
        ink = cv2.morphologyEx(
            ink.astype("uint8"), cv2.MORPH_OPEN, np.ones((1, max(12, int(w * 0.045))), np.uint8)
        )
    _, ids, stats, _ = cv2.connectedComponentsWithStats(ink.astype("uint8"))
    options = []
    for i, (x, y, a, d, count) in enumerate(stats[1:], 1):
        if abs(y0 + y + (d - 1) * 0.5 - cy) > gap * 0.65 or x0 + x + a >= x1 + 1:
            continue
        if line:
            if a < 4 * d or a < 0.045 * w or x1 - (x0 + x + a) > 0.065 * w:
                continue
        elif (
            min(a, d) < 5
            or not 0.55 < a / d < 1.7
            or count < 18
            or max(a, d) > w * 0.045
            or y == 0
            or y + d == y1 - y0
        ):
            continue
        options.append((i, x, y, a, d))
    if len(options) != 1:
        raise ValueError("legend glyph missing or ambiguous")
    i, x, y, a, d = options[0]
    colors = region[ids == i]
    rgb = np.median(colors, axis=0).astype(int).tolist()
    return dict(rgb=rgb, glyph_px=[int(z) for z in (x0 + x, y0 + y, a, d)])


def legend_entries(im, frame, labels, names, kind, target):
    l, t, r, b = frame
    entries = []
    for x, x2, y, s, score in labels:
        if not (l < x < r and t < y < b and score >= 0.8):
            continue
        raw = compact(s)
        item = dict(legend=s, text_px=[x, x2, y])
        if kind == "arrhenius":
            if raw.lower() == "thiswork" and target:
                item["sample"] = target
            elif raw in names:
                item["sample"] = raw
            else:
                continue
        elif kind == "ecr":
            temp = re.fullmatch(r"(\d{2,4})[°◦]*C", raw, re.I)
            if temp and target:
                item.update(sample=target, temperature_C=int(temp[1]))
            elif raw in names:
                item["sample"] = raw
            else:
                continue
        else:
            parts = raw.split("|")
            if len(parts) != 3 or parts[0] != parts[2] or parts[0] not in names or not parts[1]:
                continue
            item.update(sample=parts[0], cell=raw)
        item.update(swatch(im, frame, x, y, kind == "ecr"))
        entries.append(item)
    if len({(x["sample"], x.get("temperature_C"), x.get("cell")) for x in entries}) != len(entries):
        raise ValueError("duplicate legend assignments")
    for a in entries:
        for other in entries:
            if a is not other and color_mask(np.uint8([[a["rgb"]]]), other["rgb"]).item():
                raise ValueError("same color for multiple legend assignments")
    return entries


def trace_relaxation(im, frame, axes, entries, unresolved=None):
    """Anchor on an unambiguous component and retain separate, visible color bands."""
    from overlapping_traces import recover_visible

    if len(entries) < 2:
        raise ValueError("unresolved relaxation legend")
    l, t, r, b = frame
    image = im[t : b + 1, l : r + 1]
    h, w = image.shape[:2]
    traces = []
    identified = []
    masks = []
    layers = []
    for entry in entries:
        mask = color_mask(image, entry["rgb"])
        mask[:3] = mask[-3:] = False
        mask[:, :4] = mask[:, -4:] = False
        # Remove all glyphs and labels, including dark text next to colored swatches.
        for legend in entries:
            x, y, a, d = legend["glyph_px"]
            end = legend["text_px"][1]
            pad = round(0.032 * h)
            mask[max(0, y - t - pad) : y - t + d + pad, max(0, x - l - 4) : end - l + 6] = False
        layers.append(mask)
    for entry, mask in zip(entries, layers):
        _, cc, stats, _ = cv2.connectedComponentsWithStats(mask.astype("uint8"))
        options = [
            i
            for i, (x, y, dx, dy, n) in enumerate(stats[1:], 1)
            if x < w * 0.09 and dx > w * 0.18 and dy > h * 0.18 and n > dx * 0.8
        ]
        if not options:
            # A hidden prefix is left open. Use a unique, long exposed suffix
            # only when it emerges against an independently colored track.
            for i, (x, y, dx, dy, n) in enumerate(stats[1:], 1):
                if not (x >= 0.09 * w and x + dx > 0.90 * w and dx > 0.12 * w and dy > 0.13 * h and n > dx):
                    continue
                first = np.flatnonzero(cc[:, x] == i)
                if not len(first):
                    continue
                contacts = 0
                for other in layers:
                    if other is mask:
                        continue
                    lo, hi = max(0, int(first[0]) - 4), int(first[-1]) + 5
                    if other[lo:hi, x - 2 : x + 1].any(0).all() and other[:, :x].any(0).sum() > 0.7 * x:
                        contacts += 1
                if contacts == 1:
                    options.append(i)
            if len(options) == 1:
                entry = dict(
                    entry, origin_visibility="unobserved", first_ink_x_px=int(stats[options[0], 0] + l)
                )
        if len(options) != 1:
            if unresolved is not None:
                unresolved.append(dict(trace=entry, reason="no unique visible origin for this ECR stroke"))
            continue
        identified.append(entry)
        masks.append(mask)
        component = cc == options[0]
        spans = {}
        for x in np.where(component.any(axis=0))[0]:
            yy = np.flatnonzero(component[:, x])
            if np.max(np.diff(yy), initial=0) > 3 or np.ptp(yy) > h * 0.15:
                continue
            spans[int(x)] = (int(yy[0]), int(yy[-1]))
        traces.append(spans)
    result = []
    if not identified:
        raise ValueError("continuous trace not uniquely visible from start")
    retained = []
    for idx, (entry, spans) in enumerate(zip(identified, traces)):
        step = max(1, math.ceil(w / 180))
        samples = []
        previous = None
        for x, (y0, y1) in spans.items():
            if previous is not None and x - previous < step:
                continue
            # No shared pixels or guessed ordering at crossings.
            if any(q is not spans and x in q and q[x][1] >= y0 - 2 and q[x][0] <= y1 + 2 for q in traces):
                continue
            time, tb = interval(axes["x"], x + l, 0.5)
            value, vb = interval(axes["y"], t + (y0 + y1) / 2, (y1 - y0 + 1) / 2)
            if time < 0 or not -0.08 <= value <= 1.08:
                continue
            samples.append(
                dict(
                    time_s=round(time, 5),
                    value=round(value, 7),
                    time_bounds_s=[round(z, 5) for z in tb],
                    value_bounds=[round(z, 7) for z in vb],
                    pixel=[l + x, t + y0, t + y1],
                    break_before=previous is None or x - previous > step + 1,
                )
            )
            previous = x
        if len(samples) < 8:
            if unresolved is not None:
                unresolved.append(dict(trace=entry, reason="insufficient unambiguous curve pixels"))
            continue
        retained.append(idx)
        result.append((entry, samples))
    if not result:
        raise ValueError("insufficient unambiguous curve pixels")
    return recover_visible(frame, axes, [traces[i] for i in retained], [masks[i] for i in retained], result)


def mask_for_trace(im, frame, entry):
    l, t, r, b = frame
    mask = color_mask(im[t : b + 1, l : r + 1], entry["rgb"], narrow=True)
    if "glyph_px" in entry:
        x, y, a, d = entry["glyph_px"]
        y0 = max(0, y - t - d // 2)
        mask[y0 : y - t + 2 * d, max(0, x - l - a // 2) : entry["text_px"][1] - l + a] = False
    return mask


def template_peaks(im, frame, entry, threshold):
    """Find copies of the swatch. Require compact shape matches, even when a fit crosses markers."""
    x, y, a, d = entry["glyph_px"]
    pad = max(2, round(0.18 * max(a, d)))
    glyph = color_mask(im[y : y + d, x : x + a], entry["rgb"], narrow=True)
    if glyph.sum() < 12:
        raise ValueError("weak glyph")
    model = np.pad(glyph.astype("uint8"), pad)
    mask = mask_for_trace(im, frame, entry)
    hh, ww = model.shape
    filled = np.pad(mask.astype("uint8"), ((hh // 2, hh // 2), (ww // 2, ww // 2)))
    scores = cv2.matchTemplate(filled, model, cv2.TM_CCORR_NORMED)[: mask.shape[0], : mask.shape[1]]
    maxima = cv2.dilate(scores, np.ones((max(3, int(d * 0.9) | 1), max(3, int(a * 0.9) | 1)), np.uint8))
    output = []
    for iy, ix in sorted(
        zip(*np.where((scores >= threshold) & (scores == maxima))), key=lambda q: -scores[q]
    ):
        cx = float(ix) - (0.5 if a % 2 == 0 else 0)
        cy = float(iy) - (0.5 if d % 2 == 0 else 0)
        if any(abs(cx - u) < a * 0.66 and abs(cy - v) < d * 0.66 for u, v, _ in output):
            continue
        output.append((cx, cy, round(float(scores[iy, ix]), 4)))
        if len(output) > 800:
            raise ValueError("too many possible symbols")
    return sorted(output)


def _highlighted_marks(im, frame, target):
    """Overprinted spheres may touch. Only accept real, enclosed specular highlights."""
    if not target:
        raise ValueError("no unique caption identity")
    l, t, r, b = frame
    image = im[t : b + 1, l : r + 1]
    hsv = _hsv(image)
    colorful = (hsv[:, :, 1] > 120) & (hsv[:, :, 2] > 120)
    hist = np.bincount(hsv[:, :, 0][colorful], minlength=180)
    found = []
    for _ in range(6):
        hue = int(hist.argmax())
        if hist[hue] < 70:
            break
        hist[np.arange(hue - 6, hue + 7) % 180] = 0
        core = image[colorful & (hsv[:, :, 0] == hue)]
        rgb = np.median(core, axis=0).astype(int).tolist()
        mask = color_mask(image, rgb, narrow=True)
        # A thin horizontal annotation is not a scatter series.
        if mask.sum(1).max() > 0.75 * (r - l) and np.count_nonzero(mask.sum(0) > 0.28 * (b - t)) >= 2:
            continue
        if np.count_nonzero(mask.sum(axis=0) >= 6) < 0.2 * (r - l):
            continue
        stats = cv2.connectedComponentsWithStats((~mask).astype("uint8"))[2][1:]
        holes = [
            (int(x), int(y), int(a), int(d))
            for x, y, a, d, n in stats
            if 1 < n <= 48 and max(a, d) <= 8 and min(x, y) > 0 and x + a < r - l and y + d < b - t
        ]
        hits = []
        for x, y, a, d in holes:
            cx = x + (a - 1) / 2
            cy = y + (d - 1) / 2
            column = np.flatnonzero(mask[:, round(cx)])
            side = column[(column >= cy - 11) & (column <= cy + 11)]
            if len(side) < 6 or min(side) >= y or max(side) < y + d:
                continue
            diam = int(side[-1] - side[0] + 1)
            if not 7 <= diam <= 22:
                continue
            hits.append((float(cx + diam * 0.12), float((side[-1] + side[0]) / 2), diam))
        if len(hits) < 10 or np.ptp([x for x, _, _ in hits]) < 0.55 * (r - l):
            raise ValueError("unidentified colored stability trace")
        diam = float(np.median([d for x, y, d in hits]))
        peaks = sorted((x, y, None) for x, y, d in hits if abs(d - diam) < diam * 0.4)
        if len(peaks) < 10 or np.median(np.diff([x for x, y, c in peaks])) < diam * 0.5:
            raise ValueError("unstable marker separation")
        found.append(
            (
                dict(
                    rgb=rgb,
                    sample=target,
                    diameter_px=diam,
                    legend="single trace, panel identity",
                    method="enclosed_highlight",
                ),
                peaks,
            )
        )
    if len(found) != 1:
        raise ValueError("unresolved stability identity")
    return found


def _series(im, frame, entries, target, kind):
    if not entries:
        if kind == "stability":
            return _highlighted_marks(im, frame, target)
        raise ValueError("no source-specific legend symbols")
    out = []
    for e in entries:
        peaks = template_peaks(im, frame, e, 0.67 if kind == "arrhenius" else 0.63)
        size = max(e["glyph_px"][2:])
        if len(peaks) < 3 or np.ptp([x for x, y, q in peaks]) < (frame[2] - frame[0]) * 0.28:
            raise ValueError("insufficient marker coverage")
        if min(np.diff([x for x, y, q in peaks])) < size * 0.54:
            raise ValueError("ambiguous or overlapping symbols")
        out.append((dict(e, diameter_px=size, method="legend_template"), peaks))
    return out


def mark_values(im, frame, axes, entries, target, kind):
    lines = []
    l, t, r, b = frame
    for entry, peaks in _series(im, frame, entries, target, kind):
        result = []
        radius = entry["diameter_px"] / 2
        for x, y, score in peaks:
            if min(x, y, r - l - x, b - t - y) < radius * 0.5:
                continue
            xp, yp = l + x, t + y
            horizontal, xb = interval(axes["x"], xp, radius)
            value, yb = interval(axes["y"], yp, radius)
            if value <= 0 or horizontal < 0:
                continue
            point = dict(
                value=float(f"{value:.7g}"),
                unit="Ω cm²",
                reading_uncertainty=float(f"{max(abs(v - value) for v in yb):.5g}"),
                value_bounds=[float(f"{v:.7g}") for v in yb],
                pixel={"x_px": round(xp, 3), "y_px": round(yp, 3)},
            )
            if score is not None:
                point["template_score"] = score
            if kind == "arrhenius":
                point.update(
                    temperature_C=round(horizontal, 3),
                    temperature_uncertainty_C=round(max(abs(v - horizontal) for v in xb), 3),
                    temperature_bounds_C=[round(v, 3) for v in xb],
                )
            else:
                point.update(time_h=round(horizontal, 4), time_bounds_h=[round(v, 4) for v in xb])
            if yb[0] <= 0:
                point["check_results"] = ["signal_near_axis_resolution"]
            result.append(point)
        if len(result) < 3:
            raise ValueError("only clipped or nonphysical values")
        lines.append((entry, result))
    return lines


def atmosphere_bars(im, frame, axes, labels, target, ocr):
    """Use an exact fill and category OCR. Similar hues alone cannot identify a bar."""
    from sofc_asr_plots import rr

    l, t, r, b = frame
    image = im[t : b + 1, l : r + 1]
    rows = [(x, y) for x, x2, y, s, c in labels if l < x < r and t < y < b and s == target and c > 0.88]
    if len(rows) != 1:
        raise ValueError("bar legend is ambiguous")
    x, y = rows[0]
    hsv = _hsv(image)
    ink = (hsv[:, :, 1] > 80) & (hsv[:, :, 2] > 90)
    stats = cv2.connectedComponentsWithStats(ink.astype("uint8"))[2][1:]
    boxes = [tuple(map(int, v[:4])) for v in stats if v[4] > 0.8 * v[2] * v[3] and v[2] >= 8 and v[3] >= 8]
    glyphs = [
        g
        for g in boxes
        if g[0] + g[2] < x - l
        and 0 < x - l - g[0] - g[2] < (r - l) * 0.05
        and abs(g[1] + g[3] / 2 - y + t) < g[3] / 2
        and g[2] > g[3]
    ]
    if len(glyphs) != 1:
        raise ValueError("no isolated bar swatch")

    def fill(rect):
        a, c, w, h = rect
        return np.median(image[c + 2 : c + h - 2, a + 2 : a + w - 2], axis=(0, 1)).astype(int)

    base = fill(glyphs[0])
    bars = sorted(z for z in boxes if b - t - z[1] - z[3] < 6 and max(abs(base - fill(z))) < 22)
    if len(bars) < 2 or np.ptp([z[2] for z in bars]) > 3:
        raise ValueError("bar width or color inconsistent")
    # Categories occupy equally spaced groups. Never assign unresolved or merged captions.
    step = (r - l) / len(bars)
    crops = []
    for j, (a, c, w, h) in enumerate(bars):
        if not j * step < a + w / 2 < (j + 1) * step:
            raise ValueError("ambiguous category alignment")
        edge = l + round(step * (j + 1))
        if j == len(bars) - 1 and any(u < edge < v for u, v, z, s, c in labels if b < z < b + 0.08 * (r - l)):
            edge += round(step * 0.36)
        tile = im[b + 4 : b + int(0.09 * (r - l)), l + round(step * j) : edge, ::-1]
        crops.append(("label", j, tile))
    out = []
    for (_, j, label, conf), (a, c, w, h) in zip(rr(ocr, crops), bars):
        label = normal(label)
        if (
            conf < 0.75
            or not re.search(r"\bair\b|O2|gas|oxygen", label, re.I)
            or label.count("(") != label.count(")")
        ):
            raise ValueError("unresolved gas category")
        value, yb = interval(axes["y"], t + c - 1, 2)
        out.append(
            dict(
                category=label.strip(),
                value=float(f"{value:.7g}"),
                unit="Ω cm²",
                value_bounds=[float(f"{v:.7g}") for v in yb],
                pixel={"x_px": l + a + (w - 1) / 2, "y_px": t + c - 1},
                width_px=w,
            )
        )
    if len({p["category"] for p in out}) != len(out):
        raise ValueError("duplicate gas categories")
    return [({"sample": target, "legend": target, "rgb": base.tolist(), "method": "bar_fill"}, out)]
