"""Recover independently visible color bands around an occlusion without bridging it."""

import math
import cv2
import numpy as np

from chart_axes import interval
from trace_visibility import resolve_contacts


def fragments(mask, anchor, occupied, stroke):
    """Admit a disconnected component only after a competitor has covered the prior track."""
    h, w = mask.shape
    _, ids, stats, _ = cv2.connectedComponentsWithStats(mask.astype("uint8"))
    tail = max(anchor)
    track = dict(anchor)
    for i in sorted(range(1, len(stats)), key=lambda k: stats[k, 0]):
        x, y, dx, dy, n = map(int, stats[i])
        if x <= tail or dx < max(7, w * 0.012) or n < dx * 0.87:
            continue
        if dy > dx * 1.7 + 2 * stroke:
            continue
        near = sorted(k for k in track if k >= tail - max(16, stroke * 3))
        if len(near) < 4:
            continue
        old = np.array([np.mean(track[k]) for k in near])
        slope = float(np.median(np.diff(old) / np.diff(near)))
        slope = max(-1.5, min(1.5, slope))
        start = track[tail]
        ylast = sum(start) / 2
        lead = np.flatnonzero(ids[:, x] == i)
        if not len(lead):
            continue
        current = float(np.mean(lead))
        gap = x - tail
        short = (
            gap <= 0.29 * w
            and abs(current - ylast - slope * gap) <= max(5, stroke * 2.1, 0.016 * h) + 0.06 * gap
        )
        level = gap <= 0.55 * w and abs(current - ylast) <= max(8, stroke * 2.5, 0.025 * h)
        if not short and not level:
            continue
        # Both ends must be next to another color. A long gap also needs a
        # continuous competing band. It never supplies the missing values.
        delta = max(5, 2 * stroke)
        hits = []
        for k in range(tail, x + 1):
            mid = round(ylast + (current - ylast) * (k - tail) / gap)
            hits.append(occupied[max(0, mid - delta) : mid + delta + 1, k].any())
        if not any(hits[:4]) or not any(hits[-4:]) or np.mean(hits) < (0.60 if short else 0.95):
            continue
        section = {}
        for k in range(x, x + dx):
            ys = np.flatnonzero(ids[:, k] == i)
            if not len(ys) or np.ptp(ys) > max(stroke * 3, 9) or np.max(np.diff(ys), initial=1) > 2:
                continue
            section[k] = (int(ys[0]), int(ys[-1]))
        if len(section) < 0.86 * dx:
            continue
        track.update(section)
        tail = max(section)
    return track


def recover_visible(frame, axes, traces, masks, result):
    l, t, r, b = frame
    h, w = masks[0].shape
    step = max(1, math.ceil(w / 180))
    shared = np.sum(masks, axis=0)
    output = []
    for (entry, old), anchor, mask in zip(result, traces, masks):
        stroke = entry["glyph_px"][3]
        occupied = (shared - mask) > 0
        track = fragments(mask & (shared == 1), anchor, occupied, stroke)
        # Preserve the existing sampling interval. Extra samples need visible ink
        # in their own column, unique color support, and neighboring support.
        samples = {s["pixel"][0] - l: s for s in old}
        new = 0
        for x, (a, d) in sorted(track.items()):
            if d - a + 1 < max(1, math.ceil(stroke * 0.52)):
                continue
            if np.any(occupied[a : d + 1, x]) or not np.all(mask[a : d + 1, x]):
                continue
            adjacent = occupied[max(0, a - 2) : d + 3, x].any()
            if x in anchor and not adjacent and x in samples:
                continue
            # A sliver between two hidden portions is insufficient for a sample.
            if (
                sum(
                    k in track and (track[k][1] - track[k][0] + 1) >= max(1, 0.5 * stroke)
                    for k in range(x - 2, x + 3)
                )
                < 4
            ):
                continue
            if any(k in samples for k in range(x - step + 1, x + step)):
                continue
            if not adjacent and x in anchor:
                continue
            time, tb = interval(axes["x"], l + x, 0.5)
            value, vb = interval(axes["y"], t + (a + d) / 2, max((d - a + 1) / 2, stroke))
            if time < 0 or not -0.08 <= value <= 1.08:
                continue
            samples[x] = dict(
                time_s=round(time, 5),
                value=round(value, 7),
                time_bounds_s=[round(z, 5) for z in tb],
                value_bounds=[round(z, 7) for z in vb],
                pixel=[l + x, t + a, t + d],
                support="reappeared" if x not in anchor else "adjacent_colors",
            )
            new += 1
        previous = None
        for x, s in sorted(samples.items()):
            s["break_before"] = (
                previous is None
                or x - previous > step + 1
                or any(k not in track for k in range(previous + 1, x))
            )
            previous = x
        entry = dict(
            entry,
            overlap_audit=dict(
                stride_px=step,
                original_samples=len(old),
                additional_samples=new,
                reappeared=sum(v.get("support") == "reappeared" for v in samples.values()),
                contiguous_blocks=sum(v["break_before"] for v in samples.values()),
            ),
        )
        output.append((entry, [samples[x] for x in sorted(samples)]))
    return resolve_contacts(frame, axes, masks, output)
