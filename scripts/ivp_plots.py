"""Independently measure hollow and solid symbols, then test electrical consistency."""

import math
import cv2
import numpy as np
from chart_axes import interval
from electrochem_legend import ink_masks


def symbol_scores(mask, diameter, solid):
    # A bank of radial templates tolerates circles, rotated polygons and thin outlines.
    d = diameter
    pad = int(math.ceil(0.9 * d))
    y, x = np.mgrid[-pad : pad + 1, -pad : pad + 1]
    dist = np.hypot(x, y)
    score = np.zeros(mask.shape, np.float32)
    for f in (0.34, 0.43, 0.51):
        radius = f * d
        template = (dist <= radius).astype("float32")
        if not solid:
            template[dist < radius - max(1.2, d * 0.13)] = 0
        raw = cv2.matchTemplate(mask.astype("float32"), template, cv2.TM_CCOEFF_NORMED)
        np.maximum(score[pad:-pad, pad:-pad], raw, out=score[pad:-pad, pad:-pad])
    return score


def power_factor(axes):
    return (1e-3 if axes["current"]["unit"] == "mA cm⁻²" else 1.0) * (
        1e3 if axes["power"]["unit"] == "mW cm⁻²" else 1.0
    )


def ordinate(axis, px, radius):
    v, bounds = interval(axis, px, radius)
    return round(v, 8), [round(z, 8) for z in bounds]


def match_pair(axes, box, p, v, d):
    l, t, r, b = box
    x, y, s = p
    u, z, q = v
    if abs(x - u) > max(2.5, 0.24 * d) or abs(y - z) < 0.87 * d:
        return
    j, jb = ordinate(axes["current"], l + (x + u) * 0.5, max(1.0, 0.15 * d) + abs(x - u) / 2)
    volts, vb = ordinate(axes["voltage"], t + z, 0.28 * d)
    power, pb = ordinate(axes["power"], t + y, 0.28 * d)
    if min(j, volts, power) <= 0:
        return
    factor = power_factor(axes)
    expected = j * volts * factor
    low, high = min(a * c for a in jb for c in vb) * factor, max(a * c for a in jb for c in vb) * factor
    if low > pb[1] or high < pb[0]:
        return
    if abs(power - expected) > max(0.012 * abs(axes["power"]["slope"]) * (b - t), 0.035 * expected):
        return
    return dict(
        current=j,
        current_bounds=jb,
        voltage=volts,
        voltage_bounds=vb,
        power=power,
        power_bounds=pb,
        voltage_pixel=[l + u, t + z],
        power_pixel=[l + x, t + y],
        voltage_score=q,
        power_score=s,
        check_jV=round(expected, 8),
        residual=round(power - expected, 8),
    )


def profiles(column, d):
    """An ink run or two sides of a hollow symbol. Reject additional unresolved bands."""
    yy = np.flatnonzero(column)
    if len(yy) < 2:
        return
    cuts = np.flatnonzero(np.diff(yy) > d * 1.04)
    if len(cuts) != 1:
        return
    i = cuts[0]
    windows = ((int(yy[0]), int(yy[i])), (int(yy[i + 1]), int(yy[-1])))
    if max(b - a for a, b in windows) > 1.6 * d:
        return
    return windows


def path(candidates, d, height):
    """Longest voltage-consistent sequence. Do not guess across an ambiguous crossing."""
    if not candidates:
        return []
    edges = []
    weights = []
    for i, a in enumerate(candidates):
        x, y = a["voltage_pixel"]
        best, idx = 0.0, -1
        for j in range(i - 1, -1, -1):
            b = candidates[j]
            u, v = b["voltage_pixel"]
            if x - u < d * 0.92 or y < v - max(1.5, d * 0.20):
                continue
            if y - v > max(0.13 * height, 5 * (x - u)):
                continue
            if weights[j] > best:
                best, idx = weights[j], j
        weights.append(best + 0.18 + a["power_score"] ** 2 + a["voltage_score"] ** 2)
        edges.append(idx)
    i = int(np.argmax(weights))
    keep = []
    while i >= 0:
        keep.append(candidates[i])
        i = edges[i]
    keep.reverse()
    # Preserve an observed crest that thinning would otherwise skip. Two columns
    # must independently support it and it must agree with both adjacent branches.
    for a in sorted(candidates, key=lambda z: -z["power"]):
        if a["power"] <= max(z["power"] for z in keep):
            break
        x, y = a["voltage_pixel"]
        if not any(
            0 < abs(z["voltage_pixel"][0] - x) <= 2 and abs(z["power_pixel"][1] - a["power_pixel"][1]) <= 2
            for z in candidates
        ):
            continue
        if not 0.55 * d < min(abs(z["voltage_pixel"][0] - x) for z in keep) <= d:
            continue
        if min(z["power_pixel"][1] for z in keep) - a["power_pixel"][1] < 0.24 * d:
            continue
        left = [z for z in keep if z["voltage_pixel"][0] < x - 0.70 * d]
        right = [z for z in keep if z["voltage_pixel"][0] > x + 0.70 * d]
        if left and left[-1]["voltage_pixel"][1] > y + 0.2 * d:
            continue
        if right and right[0]["voltage_pixel"][1] < y - 0.2 * d:
            continue
        if len(left) + len(right) >= len(keep) - 1:
            keep = left + [a] + right
            break
    return keep


def sweep(mask, d, box, axes):
    solid = symbol_scores(mask, d, True)
    hollow = symbol_scores(mask, d, False)
    support = cv2.boxFilter(mask.astype("float32"), -1, (3, 3), normalize=False)
    raw = []
    merged = 0
    failed = 0
    for x in range(3, mask.shape[1] - 3):
        regions = profiles(mask[:, x], d)
        if not regions:
            if mask[:, x].any():
                merged += 1
            continue
        visible = []
        for start, end in regions:
            y = (start + end) / 2
            if support[round(y), x] < 2 and end - start < 2:
                break
            lo, hi = max(0, round(y) - 1), round(y) + 2
            closed = round(float(solid[lo:hi, x].max()), 3)
            opened = round(float(hollow[lo:hi, x].max()), 3)
            visible.append((x, y, max(closed, opened), start, end))
        if len(visible) != 2:
            continue
        options = []
        for p, v in (visible, visible[::-1]):
            pair = match_pair(axes, box, p[:3], v[:3], d)
            if pair is not None:
                pair["ink_y_px"] = {
                    "power": [a + box[1] for a in p[3:]],
                    "voltage": [a + box[1] for a in v[3:]],
                }
                options.append(pair)
        if len(options) == 1:
            raw.append(options[0])
        elif not options:
            failed += 1
        else:
            merged += 1
    matched = path(raw, d, box[3] - box[1])
    return matched, dict(consistent_columns=len(raw), unresolved_columns=merged, inconsistent_columns=failed)


def paired_curves(im, box, axes, entries, labels):
    series = []
    issues = []
    l, t, r, b = box
    for e, mask in zip(entries, ink_masks(im, box, entries, labels=labels)):
        d = e["glyph_px"][3]
        if not 5 <= d <= 0.06 * (r - l):
            issues.append(dict(legend=e["legend"], reason="unresolved paired symbol diameter"))
            continue
        pairs, stats = sweep(mask, d, box, axes)
        if (
            len(pairs) < 5
            or pairs[-1]["voltage_pixel"][0] - pairs[0]["voltage_pixel"][0] < 0.10 * (r - l)
            or stats["consistent_columns"] < 2 * len(pairs)
        ):
            issues.append(
                dict(legend=e["legend"], reason="insufficient independently visible j, V and P pairs")
            )
            continue
        peak = max(range(len(pairs)), key=lambda i: pairs[i]["power"])
        # An oscillating trace is not a single discharge sweep.
        tolerance = abs(axes["power"]["slope"]) * d * 0.65
        if any(
            (a["power"] - p["power"] if i < peak else p["power"] - a["power"]) > tolerance
            for i, (a, p) in enumerate(zip(pairs, pairs[1:]))
        ):
            issues.append(dict(legend=e["legend"], reason="ambiguous discharge branches"))
            continue
        for i, p in enumerate(pairs):
            p["break_before"] = not i or p["voltage_pixel"][0] - pairs[i - 1]["voltage_pixel"][0] > d * 2.5
        p = pairs[peak]
        apex = dict(
            pair_index=peak,
            value=p["power"],
            bounds=p["power_bounds"],
            unit=axes["power"]["unit"],
            location="endpoint" if peak in (0, len(pairs) - 1) else "interior",
        )
        series.append(
            dict(
                kind="I-V-P",
                frame_px=list(box),
                trace=e,
                axes=axes,
                pairs=pairs,
                visible_maximum=apex,
                diagnostics=stats,
                acquisition="paired_visible_curve_estimate",
                ranking_eligible=False,
                normalization_applied=False,
            )
        )
    return series, issues


def check_maxima(series, points):
    """Link an independent printed reference only after estimating the sweep and its maximum."""
    from sofc_asr_sources import compact

    for s in series:
        ctx = s["conditions"]
        cell = ctx.get("cell")
        choices = []
        for p in points:
            if (
                p.get("kind") != "PPD"
                or p.get("acquisition") != "pdf_reported"
                or p.get("source_sha256") != s["source_sha256"]
                or p.get("sample") != s["sample"]
                or p.get("temperature_C") != ctx.get("temperature_C")
            ):
                continue
            if cell and compact(p.get("conditions", {}).get("cell", "")) != compact(cell):
                continue
            choices.append(p)
        if len(choices) != 1:
            continue
        p = choices[0]

        def scale(unit):
            unit = compact(unit).replace("−", "-").replace("^", "")
            return {"mWcm-2": 0.001, "Wcm-2": 1.0}.get(unit)

        a = s["visible_maximum"]
        u, v = scale(p["unit"]), scale(a["unit"])
        if not u or not v or not isinstance(p["value"], (float, int)) or p["value"] <= 0:
            continue
        printed = p["value"] * u / v
        low, high = a["bounds"]
        a["reference_check"] = dict(
            printed_id=p["id"],
            printed_value=p["value"],
            printed_unit=p["unit"],
            value_in_axis_unit=round(printed, 8),
            absolute_relative_error_pct=round(abs(a["value"] / printed - 1) * 100, 6),
            overlaps=low <= printed <= high,
        )
