"""Voltage stability traces, including directly aligned rows with a shared horizontal axis."""

import re

import cv2
import numpy as np

from axis_markers import ticks
from chart_axes import axis_number, fit, interval, read_labels
from sofc_asr_plots import rr
from sofc_asr_sources import compact


def stack_rows(frame, siblings):
    l, t, r, b = frame
    aligned = [
        box
        for box in siblings
        if max(abs(l - box[0]), abs(r - box[2])) <= 2 and abs((b - t) - (box[3] - box[1])) <= 3
    ]
    aligned = sorted(set(aligned), key=lambda v: v[1])
    if len(aligned) == 2 and 0 < aligned[1][1] - aligned[0][3] < 0.2 * (b - t):
        return aligned
    return [frame]


def shared_title(im, frames, ocr):
    l, t, r, _ = frames[0]
    b = frames[-1][3]
    d = int((b - t) * 0.1)
    patches = []
    for distance in (55, 63, 73, 84, 92):
        if l - distance < 10:
            continue
        crop = im[t + d : b - d, max(0, l - distance - 52) : l - distance, ::-1]
        patches.append(("title", distance, cv2.rotate(crop, cv2.ROTATE_90_CLOCKWISE)))
    if not any("voltage(v)" in compact(s).lower() and c > 0.76 for _, _, s, c in rr(ocr, patches)):
        raise ValueError("voltage unit not confirmed")


def voltage_axes(im, frame, frames, labels, ocr):
    shared_title(im, frames, ocr)
    l, t, r, b = frame
    foot = frames[-1]
    bottom_labels = read_labels(im, foot, ocr) if frame != foot else labels
    if not any(
        foot[3] < y <= foot[3] + 135
        and l < x < r
        and c > 0.8
        and re.fullmatch(r"time[/(]h\)?", compact(s), re.I)
        for x, x2, y, s, c in bottom_labels
    ):
        raise ValueError("unresolved hour axis")

    def pairs(values, marks):
        rows = []
        for p, s, c in values:
            v = axis_number(s)
            if v is None or c < 0.85 or not marks:
                continue
            tick = min(marks, key=lambda u: abs(u - p))
            if abs(tick - p) <= 5:
                rows.append((tick, v))
        return rows

    xp = pairs(
        [((x + x2) / 2, s, c) for x, x2, y, s, c in bottom_labels if foot[3] < y < foot[3] + 65],
        ticks(im, foot, "x"),
    )
    yp = pairs(
        [(y, s, c) for x, x2, y, s, c in labels if t - 6 <= y <= b + 6 and l - 55 < x2 < l + 5],
        ticks(im, frame, "left"),
    )
    x = fit(xp, r - l, 1)
    if frame != foot:
        # Share the lower panel's calibration only if the upper one has no independent labels.
        if any(
            l <= x1 < r and b + 4 < y < foot[1] - 3 and axis_number(s) is not None
            for x1, _, y, s, c in labels
        ):
            raise ValueError("separate upper axis labels")
        if len(ticks(im, frame, "x")) >= 3:
            raise ValueError("upper time axis is independent")
        x["shared_from_frame_px"] = list(foot)
    return dict(x=dict(x, label="Time (h)"), y=dict(fit(yp, b - t, -1), label="Voltage (V)"))


def visible_voltage(im, frame, axes):
    l, t, r, b = frame
    source = im[t : b + 1, l : r + 1]
    h, w = source.shape[:2]
    hsv = cv2.cvtColor(source, cv2.COLOR_RGB2HSV)
    mask = ((hsv[:, :, 1] > 70) & (hsv[:, :, 2] > 80)).astype("uint8")
    _, ids, stats, _ = cv2.connectedComponentsWithStats(mask)
    candidates = [i for i, (x, y, a, d, n) in enumerate(stats[1:], 1) if a > w * 0.18]
    if len(candidates) != 1 or stats[candidates[0], 2] < 0.75 * w:
        raise ValueError("missing or competing voltage traces")
    component = ids == candidates[0]
    rgb = np.median(source[component], axis=0).astype(int).tolist()
    hues = hsv[:, :, 0][component].astype(int)
    diff = abs(hues - int(np.median(hues)))
    if np.mean(np.minimum(diff, 180 - diff) > 9) > 0.08:
        raise ValueError("overlapping cell traces")
    points = []
    previous = None
    step = int(np.ceil(w / 180))
    for x in range(3, w - 3, step):
        ys = np.flatnonzero(component[:, x])
        if not len(ys) or np.ptp(ys) > h * 0.15 or np.max(np.diff(ys), initial=0) > 2:
            continue
        y0, y1 = t + int(ys[0]), t + int(ys[-1])
        hour, ht = interval(axes["x"], x + l, 0.5)
        v, vt = interval(axes["y"], (y0 + y1) / 2, (y1 - y0 + 1) / 2)
        if hour < 0 or v <= 0:
            continue
        points.append(
            dict(
                time_h=round(hour, 5),
                value=round(v, 7),
                pixel=[l + x, y0, y1],
                break_before=previous is None or x - previous > step,
                time_bounds_h=[round(z, 5) for z in ht],
                value_bounds=[round(z, 7) for z in vt],
            )
        )
        previous = x
    if len(points) < 20:
        raise ValueError("insufficient voltage trace")
    return rgb, points


def read_voltage(meta, im, frame, siblings, labels, options, names, ocr):
    if len(options) != 1:
        raise ValueError("unresolved voltage test caption")
    l, t, r, b = frame
    section = options[0]
    caption = section["caption"]
    rows = stack_rows(frame, siblings)
    axes = voltage_axes(im, frame, rows, labels, ocr)
    stamps = [compact(s) for x, x2, y, s, c in labels if l < x < r and t < y < b and c > 0.78]
    cells = [s for s in stamps if s.count("|") == 2 and s.split("|")[-1] in names]
    if len(cells) != 1:
        raise ValueError("unresolved voltage cell identity")
    sample = cells[0].split("|")[-1]
    if not re.search(r"\b" + re.escape(sample) + r"\b", section["heading"] + " " + caption):
        raise ValueError("unconfirmed voltage cathode")
    temperatures = {int(z) for txt in stamps + [caption] for z in re.findall(r"(\d{2,4})\s*[°◦]*C\b", txt)}
    if len(temperatures) != 1:
        raise ValueError("missing or inconsistent cell test temperature")
    rgb, points = visible_voltage(im, frame, axes)
    conditions = dict(cell=cells[0], temperature_C=temperatures.pop(), caption=caption)
    return dict(
        meta,
        sample=sample,
        figure=section["figure"],
        frame_px=list(frame),
        axes=axes,
        trace=dict(rgb=rgb, legend=cells[0]),
        conditions=conditions,
        kind="voltage",
        unit="V",
        acquisition="visible_curve_estimate",
        samples=points,
        ranking_eligible=False,
        normalization_applied=False,
    )
