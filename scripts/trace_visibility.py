"""Trace contact and loss of visibility, without extrapolating a hidden path.

A frame may be completely flattened. Only exposed ink contributes estimates.
A bounded gap is evidence about the visible covering layer, conditional on
the target continuing underneath it. It is never a measured centerline.
"""

import math
import numpy as np
import cv2
from chart_axes import interval


def _runs(columns):
    if len(columns):
        indices = np.flatnonzero(np.diff(columns) > 1) + 1
        for run in np.split(columns, indices):
            yield int(run[0]), int(run[-1])


def _identity(entry):
    return {k: entry[k] for k in ("sample", "temperature_C", "legend", "glyph_px") if k in entry}


def _ranges(axes, x0, x1, y0, y1):
    time = interval(axes["x"], (x0 + x1) * 0.5, (x1 - x0 + 1) * 0.5)[1]
    band = interval(axes["y"], (y0 + y1) * 0.5, (y1 - y0 + 1) * 0.5)[1]
    return [round(v, 5) for v in time], [round(v, 7) for v in band]


def _spans(mask, entry, points, frame):
    """Index clean column spans and retain the components tied to existing ink."""
    l, t, _, _ = frame
    stroke = entry["glyph_px"][3]
    n, ids, stats, _ = cv2.connectedComponentsWithStats(mask.astype("uint8"))
    assigned = set()
    references = []
    for row in points:
        x, a, b = row["pixel"]
        references.append((x - l, a - t, b - t))
        occupied = ids[a - t : b - t + 1, x - l]
        if len(occupied) and int(occupied.min()) > 0 and np.ptp(occupied) == 0:
            assigned.add(int(occupied[0]))
    spans = {}
    substantial = set()
    h, w = mask.shape
    present = np.zeros(w, bool)
    for i in range(1, n):
        x, y, width, height, count = map(int, stats[i])
        if (
            width >= max(3, math.ceil(stroke * 0.60))
            and count >= max(width * 0.8, 3)
            and height <= 1.9 * width + 2 * stroke
        ):
            substantial.add(i)
    # Existing exposed samples distinguish the actual curve from axes, ticks
    # and printed words in the same color. Use them only as a search gate.
    anchors = np.asarray([p[0] for p in references])
    guard = max(5, 4 * stroke, 0.045 * h)
    for col in np.flatnonzero(mask.any(0)):
        x = int(col)
        k = int(np.searchsorted(anchors, x))
        left = references[max(0, k - 1)]
        right = references[min(len(references) - 1, k)]
        if right[0] == left[0]:
            # An independently connected, long return can be well away from
            # its old vertical range after a curved section of full overlap.
            low, high = 4, h - 5
        else:
            low = min(left[1], right[1]) - guard
            high = max(left[2], right[2]) + guard
        choices = []
        for a, b in _runs(np.flatnonzero(mask[:, x])):
            idx = int(ids[a, x])
            if idx not in assigned and not (a >= max(4, low) and b <= min(h - 5, high)):
                continue
            present[x] = True
            if b - a + 1 <= max(9, 3 * stroke):
                choices.append((a, b, idx))
        tied = [item for item in choices if item[2] in assigned]
        if len(tied) == 1:
            spans[x] = tied[0]
        elif len(choices) == 1 and choices[0][2] in substantial:
            spans[x] = choices[0]
    return dict(entry=entry, spans=spans, known=assigned, solid=substantial, stroke=stroke, occupied=present)


def _near(owner, other, x):
    first = owner["spans"].get(x)
    second = other["spans"].get(x)
    if not first or not second or second[2] not in other["known"]:
        return False
    a, b, _ = first
    c, d, _ = second
    gap = max(c - b, a - d)
    return 0 < gap <= 3


def _anchor(owner, other, index, direction):
    # A compression artifact or a one-column fleck is not an endpoint. Step
    # past it only inside the footprint of the same printed cover.
    limit = max(5, 4 * owner["stroke"])
    for shift in range(1, limit + 1):
        x = index + shift * direction
        ink = owner["spans"].get(x)
        if not ink:
            continue
        if not _near(owner, other, x):
            return
        # A short fragment with at most two supporting columns cannot
        # determine the identity on the other side of a long occlusion.
        if (
            sum(
                k in owner["spans"] and owner["spans"][k][2] == ink[2]
                for k in range(x, x + 4 * direction, direction)
            )
            >= 3
        ):
            return x, ink
    return


def _cover(owner, other, a, b):
    """Require a single, connected and observed stroke at both contacts and in between."""
    left = _anchor(owner, other, a, -1)
    right = _anchor(owner, other, b, 1)
    if not left or not right:
        return
    spans = other["spans"]
    key = spans[left[0]][2]
    thickness = other["stroke"]
    track = []
    for x in range(left[0], right[0] + 1):
        ink = spans.get(x)
        if not ink or ink[2] != key:
            return
        y, z, _ = ink
        if z - y + 1 < max(1, math.ceil(thickness * 0.5)):
            return
        if track and max(y - track[-1][2], track[-1][1] - z) > 1:
            return
        track.append((x, y, z))
    return left, right, [q for q in track if a <= q[0] <= b]


def _contacts(owner, layers):
    # An unbracketed tail or a crossing between several possible covers
    # does not define a bounded hidden path.
    events = []
    columns = np.flatnonzero(~owner["occupied"])
    for a, b in _runs(columns):
        if a == 0 or b == len(owner["occupied"]) - 1:
            continue
        options = []
        for p in layers:
            if p is owner:
                continue
            link = _cover(owner, p, a, b)
            if link:
                options.append((p, link))
        if len(options) != 1:
            continue
        other, (left, right, ink) = options[0]
        events.append((left[0], right[0], left[1], right[1], other, ink))
    # A crossing can switch sides within a single column: the two visible
    # pieces do not touch each other but touch the same intervening stroke.
    # This links identities only. No gap interval or center is manufactured.
    for x, left in owner["spans"].items():
        right = owner["spans"].get(x + 1)
        if not right or left[2] == right[2]:
            continue
        if any(
            owner["spans"].get(x - k, (0, 0, None))[2] != left[2]
            or owner["spans"].get(x + 1 + k, (0, 0, None))[2] != right[2]
            for k in (1, 2)
        ):
            continue
        same_cover = []
        for p in layers:
            if p is owner or not (_near(owner, p, x) and _near(owner, p, x + 1)):
                continue
            one, two = p["spans"][x], p["spans"][x + 1]
            if one[2] != two[2] or (left[0] - one[0]) * (right[0] - two[0]) >= 0:
                continue
            if max(one[0] - two[1], two[0] - one[1]) <= 1:
                same_cover.append(p)
        if len(same_cover) == 1:
            events.append((x, x + 1, left, right, same_cover[0], []))
    # Traverse only measured contacts with distinct, substantial returns.
    known = set(owner["known"])
    while True:
        previous = len(known)
        for a, b, left, right, other, ink in events:
            u, v = left[2], right[2]
            if u in known and v in owner["solid"]:
                known.add(v)
            if v in known and u in owner["solid"]:
                known.add(u)
        if len(known) == previous:
            break
    return known, [e for e in events if len(e[-1]) >= 2 and e[2][2] in known and e[3][2] in known]


def _gate(owner, known, x, minimum):
    part = owner["spans"].get(x)
    return part and part[2] in known and part[1] - part[0] + 1 >= minimum


def _window(event, l, t, axes):
    a, b, left, right, other, pixels = event
    first, last = l + pixels[0][0], l + pixels[-1][0]
    y0 = min(v[1] for v in pixels) + t
    y1 = max(v[2] for v in pixels) + t
    time, band = _ranges(axes, first, last, y0, y1)
    return dict(
        status="conditional_occlusion",
        assumption="target_continues_under_visible_stroke",
        left_anchor_px=[l + a, t + left[0], t + left[1]],
        right_anchor_px=[l + b, t + right[0], t + right[1]],
        covering_trace=_identity(other["entry"]),
        time_bounds_s=time,
        conditional_value_bounds=band,
        cover_ink_px=[[x + l, u + t, v + t] for x, u, v in pixels],
        measured=False,
        interpolated=False,
    )


def _edge(owner, other, axes, l, t, x, lo, hi):
    """Only an interval for a residual sliver. The center may be under the cover."""
    a, b, _ = other["spans"][x]
    # Use the full legend stroke as a conservative center-distance allowance.
    c = owner["stroke"]
    y0, y1 = (min(lo, max(a, hi - c)), hi) if b < lo else (lo, max(hi, min(b, lo + c)))
    time, band = _ranges(axes, l + x, l + x, t + y0, t + y1)
    return dict(
        status="partial_ink",
        pixel=[l + x, t + lo, t + hi],
        cover_ink_px=[l + x, t + a, t + b],
        covering_trace=_identity(other["entry"]),
        time_bounds_s=time,
        value_bounds=band,
        center_allowance_px=c,
        measured=False,
    )


def resolve_contacts(frame, axes, masks, result):
    """Follow a uniquely colored track through repeated contacts and re-emergence."""
    l, t, r, b = frame
    totals = np.sum(masks, axis=0)
    layers = [
        _spans(mask & (totals == 1), entry, points, frame) for mask, (entry, points) in zip(masks, result)
    ]
    output = []
    for owner, (entry, points) in zip(layers, result):
        known, events = _contacts(owner, layers)
        step = entry["overlap_audit"]["stride_px"]
        spans = owner["spans"]
        samples = {p["pixel"][0] - l: p for p in points}
        hidden = [_window(g, l, t, axes) for g in events]
        recovered = 0
        # Require a substantial, same-color run for extra samples. Keep the
        # original step and never place a sample at a missing coordinate.
        minimum = max(1, math.ceil(owner["stroke"] * 0.80))
        # If only a narrow sliver remains adjacent to one visible stroke,
        # even a previous trace estimate must be represented as an interval.
        reserved = set()
        edges = []
        for x, row in list(samples.items()):
            _, a, b = row["pixel"]
            if b - a + 1 >= minimum or x not in spans or spans[x][:2] != (a - t, b - t):
                continue
            covers = [p for p in layers if p is not owner and _near(owner, p, x)]
            if len(covers) != 1:
                continue
            edge = _edge(owner, covers[0], axes, l, t, x, a - t, b - t)
            edge["reclassified_from"] = row.get("support", "visible_curve_estimate")
            edges.append(edge)
            del samples[x]
            reserved.add(x)
        for x, (lo, hi, idx) in sorted(spans.items()):
            if idx not in known or any(k in samples or k in reserved for k in range(x - step + 1, x + step)):
                continue
            covers = [p for p in layers if p is not owner and _near(owner, p, x)]
            if idx in owner["known"] and len(covers) != 1:
                continue
            if hi - lo + 1 < minimum:
                continue
            if any(not _gate(owner, known, k, minimum) for k in range(x - 1, x + 2)):
                continue
            if any(
                spans[k][2] != idx or abs(sum(spans[k][:2]) - lo - hi) > 4 * minimum for k in (x - 1, x + 1)
            ):
                continue
            time, tb = interval(axes["x"], l + x, 0.5)
            value, vb = interval(axes["y"], t + (hi + lo) / 2, max((hi - lo + 1) / 2, owner["stroke"]))
            if time < 0 or not -0.08 <= value <= 1.08:
                continue
            samples[x] = dict(
                pixel=[l + x, t + lo, t + hi],
                time_s=round(time, 5),
                time_bounds_s=[round(z, 5) for z in tb],
                value=round(value, 7),
                value_bounds=[round(z, 7) for z in vb],
                support="contact_return" if idx not in owner["known"] else "contact_ink",
                break_before=True,
            )
            recovered += 1
        occupied = set(samples) | reserved
        for x, (lo, hi, idx) in sorted(spans.items()):
            if idx not in known or hi - lo + 1 >= minimum:
                continue
            if any(k in occupied for k in range(x - step + 1, x + step)):
                continue
            if sum(bool(_gate(owner, known, k, 1)) for k in range(x - 2, x + 3)) < 3:
                continue
            covers = [p for p in layers if p is not owner and _near(owner, p, x)]
            if len(covers) == 1:
                edges.append(_edge(owner, covers[0], axes, l, t, x, lo, hi))
                occupied.add(x)
        old = None
        for x, row in sorted(samples.items()):
            if old is None:
                row["break_before"] = True
            else:
                spans_gap = range(old + 1, x)
                changes_side = x in spans and old in spans and spans[old][2] != spans[x][2]
                if (
                    x - old > step + 1
                    or changes_side
                    or not all(owner["occupied"][k] and k not in reserved for k in spans_gap)
                ):
                    row["break_before"] = True
                elif row.get("support") in ("contact_ink", "contact_return"):
                    row["break_before"] = x - old > step + 1 or any(k not in spans for k in spans_gap)
            old = x
        audit = entry["overlap_audit"]
        audit.update(
            contact_samples=recovered,
            reclassified_samples=len(reserved),
            additional_samples=sum(bool(row.get("support")) for row in samples.values()),
            reappeared=sum(row.get("support") == "reappeared" for row in samples.values()),
            partial_bounds=len(edges),
            conditional_windows=len(hidden),
            conditional_columns=sum(len(w["cover_ink_px"]) for w in hidden),
            contiguous_blocks=sum(p["break_before"] for p in samples.values()),
        )
        visibility = dict(occlusions=hidden, partial_ink=sorted(edges, key=lambda q: q["pixel"][0]))
        last = max((x for x, (_, _, idx) in spans.items() if idx in known), default=max(samples, default=0))
        if r - l - last > max(2 * step, owner["stroke"] * 2):
            visibility["unobserved_tail"] = dict(
                after_pixel=l + last, reason="no_second_anchor_or_trace_ended"
            )
        output.append((dict(entry, visibility=visibility), [samples[x] for x in sorted(samples)]))
    return output
