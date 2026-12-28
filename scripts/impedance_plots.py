"""Read only resolved spectrum symbols. Fitted lines, arrows and insets are not extra data."""

import math
import cv2
import numpy as np
from chart_axes import interval
from electrochem_legend import ink_masks
from dense_markers import separate


def template(im, entry):
    x, y, w, h = entry["glyph_px"]
    cx, cy = int(round(x + (w - 1) / 2)), int(round(y + (h - 1) / 2))
    half = math.ceil(0.75 * h)
    patch = im[cy - half : cy + half + 1, cx - half : cx + half + 1]
    if min(patch.shape[:2]) != half * 2 + 1:
        raise ValueError("truncated spectrum glyph")
    return 1.0 - np.mean(patch.astype("float32"), axis=2) / 255.0


def glints(im, box, entry, mask, d):
    """Match a specular spot surrounded by marker ink, even when adjacent disks touch."""
    x, y, a, h = entry["glyph_px"]
    if min(a, h) < 6 or d < 4:
        return []
    cx, cy = x + (a - 1) / 2, y + (h - 1) / 2
    l, t, r, b = box
    patch = template(im, entry)
    u = len(patch) // 2
    half = round(0.28 * h)
    inner = patch[u - half : u + half + 1, u - half : u + half + 1]
    if inner.max() - inner.min() < 0.18:
        return []
    yy, xx = np.where(inner < inner.min() + np.ptp(inner) * 0.16)
    dx = (cx - round(cx) + half - float(xx.mean())) * d / h
    dy = (cy - round(cy) + half - float(yy.mean())) * d / h
    if max(abs(dx), abs(dy)) > 0.29 * d:
        return []
    roi = im[t : b + 1, l : r + 1]
    bright = roi.min(2).astype("float32")
    bright = cv2.GaussianBlur(bright, (0, 0), max(0.32, 0.045 * d))
    pad = max(3, round(0.56 * d) | 1)
    prom = cv2.morphologyEx(
        bright, cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (pad, pad))
    )
    local = cv2.dilate(prom, np.ones((pad, pad), np.uint8))
    inner_max = cv2.dilate(bright, np.ones((max(3, round(0.29 * d) | 1),) * 2, np.uint8))
    rows, columns = np.where(
        (local == prom) & (inner_max == bright) & (prom > max(19, 0.13 * (255 - min(entry["rgb"]))))
    )
    peaks = []
    angles = np.arange(12) * np.pi / 6
    margin = max(3, int(0.55 * d))
    for v, u in zip(rows, columns):
        j, i = round(u + dx), round(v + dy)
        if min(j, i, r - l - j, b - t - i) < margin + 1:
            continue
        support = mask[i - margin : i + margin + 1, j - margin : j + margin + 1]
        if support.sum() < 0.39 * d * d:
            continue
        # A white gap between touching disks is open to the page on at least
        # one side. A printed highlight has an encircling rim of marker ink.
        ring_y = np.rint(v + np.sin(angles) * (0.23 * d)).astype(int)
        ring_x = np.rint(u + np.cos(angles) * (0.23 * d)).astype(int)
        if (bright[v, u] - bright[ring_y, ring_x] > 12).sum() < 9:
            continue
        ry = np.rint(i + np.sin(angles) * (0.36 * d)).astype(int)
        rx = np.rint(j + np.cos(angles) * (0.36 * d)).astype(int)
        if mask[ry, rx].sum() < 7:
            continue
        contrast = bright[v, u] - bright[ry, rx]
        if (contrast > 19).sum() < 8:
            continue
        quality = 0.55 + 0.39 * min(1, float(prom[v, u]) / max(55, 0.56 * (255 - min(entry["rgb"]))))
        peaks.append((quality, l + j, t + i, d))
    return peaks


def glyph_matches(im, box, entry, mask, diameters):
    """A whole glyph or a resolved textured center, with independent support in its own color."""
    l, t, r, b = box
    pic = im[t : b + 1, l : r + 1]
    ink = 1.0 - np.mean(pic.astype("float32"), axis=2) / 255.0
    model = template(im, entry)
    h, w = mask.shape
    scores = []
    for d in diameters:
        scores.extend((*hit, True) for hit in glints(im, box, entry, mask, d))
        half = round(0.73 * d)
        size = half * 2 + 1
        if size >= min(h, w) or half < 2:
            continue
        if d == entry["glyph_px"][3]:
            half = len(model) // 2
            icon = model
            size = len(model)
        else:
            icon = cv2.resize(model, (size, size), interpolation=cv2.INTER_AREA)
        whole = cv2.matchTemplate(ink, icon, cv2.TM_CCOEFF_NORMED)
        score = whole.copy()
        # Only use an inner template if the legend contains a visible specular highlight.
        for frac, penalty in ((0.34, 0.12), (0.22, 0.19)):
            radius = max(2, round(frac * d))
            shift = half - radius
            crop = icon[shift : size - shift, shift : size - shift]
            if shift > 0 and d >= 5 and np.ptp(crop) > 0.14 and np.std(crop) > 0.042:
                detail = cv2.matchTemplate(ink, crop, cv2.TM_CCOEFF_NORMED)[shift:-shift, shift:-shift]
                score = np.maximum(score, np.where(whole > -0.07, detail - penalty, 0))
        maxima = cv2.dilate(score, np.ones((max(3, int(0.68 * d)) | 1,) * 2, np.uint8))
        yy, xx = np.where((score == maxima) & (score >= 0.51))
        for y, x in zip(yy, xx):
            u, v = int(x + half), int(y + half)
            if min(u, v, w - u, h - v) < d * 0.48 + 1:
                continue
            a = int(np.ceil(d * 0.46))
            support = mask[v - a : v + a + 1, u - a : u + a + 1]
            if support.sum() < max(6, 0.32 * d * d):
                continue
            ys, xs = np.where(support)
            if min(np.ptp(ys), np.ptp(xs)) < 0.55 * d:
                continue
            if np.hypot(xs.mean() - a, ys.mean() - a) > 0.25 * d:
                continue
            # A diagonal fit can cover both dimensions but cannot fill a round marker.
            if np.linalg.eigvalsh(np.cov(np.stack([ys, xs])))[0] < (0.124 * d) ** 2:
                continue
            scores.append((float(score[y, x]), l + u, t + v, d, False))
    selected = []
    theta = np.arange(16) * np.pi / 8
    for s, x, y, d, glint in sorted(scores, reverse=True)[:1200]:
        # A reflection on the edge of an adjacent marker can correlate well.
        # Look for the legend color on opposing sides of the same center.
        poles = np.logical_or.reduce(
            [
                mask[
                    np.rint(y - t + np.sin(theta) * d * f).astype(int),
                    np.rint(x - l + np.cos(theta) * d * f).astype(int),
                ]
                for f in (0.25, 0.34, 0.41)
            ]
        )
        opposite = int((poles[:8] & poles[8:]).sum())
        if opposite < 3 and (d > 9 or s < 0.72):
            continue
        # Strong, separate highlights can identify touching spheres. A weak
        # template maximum near a much stronger disk often belongs to its edge.
        for u, v, quality, z, highlighted in selected:
            cutoff = 0.57
            if glint and highlighted and z == d and d >= 10 and s > 0.76:
                cutoff = 0.40
            elif not glint and s < 0.64 and quality > s + 0.16:
                cutoff = 0.88
            if math.hypot(x - u, y - v) < cutoff * max(d, z):
                break
        else:
            selected.append((x, y, round(s, 4), d, glint))
    return sorted(hit[:4] for hit in selected)


def scan(im, box, entries, labels, children=(), parent=None, evidence=None):
    """Use measured legend colors, never the sequence of temperatures, for zoom association."""
    w = box[2] - box[0]
    if parent:
        # Replace only exclusion geometry. The templates are still the parent's legend.
        masked = [dict(e, glyph_px=[box[2] + 20, box[3] + 20, 0, 0], text_px=[0, 0, 0]) for e in entries]
    else:
        masked = entries
    masks = ink_masks(im, box, masked, children, labels)
    if parent:
        # Mask the zoom's own legend. OCR can split its tiny temperature rows.
        rows = [
            (x, y)
            for x, x2, y, s, c in labels
            if box[0] < x < box[2] and box[1] < y < box[3] and "C" in s and any(z.isdigit() for z in s)
        ]
        for x, y in rows:
            for mask in masks:
                mask[
                    max(0, y - box[1] - round(w * 0.22)) : y - box[1] + round(0.25 * w),
                    max(0, x - box[0] - round(w * 0.18)) : x - box[0] + round(0.32 * w),
                ] = 0
    results = []
    for e, mask in zip(entries, masks):
        d = e["glyph_px"][3]
        sizes = [d]
        if parent:
            scaled = d * w / (parent[2] - parent[0])
            sizes = sorted({max(4, round(f * scaled)) for f in (0.60, 0.80, 1.0, 1.2, 1.38)})
        pts = glyph_matches(im, box, e, mask, sizes)
        extra, changes = [], {}
        if not parent or len(pts) >= 3:
            diameter = int(round(np.median([p[3] for p in pts]))) if parent else d
            extra = separate(im, box, e, mask, diameter, pts, require_train=True, corrections=changes)
            if extra is None:
                extra, pts, changes = [], [], {}
            for j, (x, y, q, info) in changes.items():
                pts[j] = (x, y, q, diameter)
            pts = sorted(pts + [(x, y, score, diameter) for x, y, score, _ in extra])
        if evidence is not None:
            evidence.append({(x, y): info for x, y, _, info in extra + list(changes.values())})
        results.append(pts)
    return results


def suppress_fit(rows, annotated):
    """Resolve a thin fit on top of a stronger marker train, or abstain on a tie."""
    active = [i for i, pts in enumerate(rows) if len(pts) >= 3]
    if annotated or len(active) < 2:
        return active
    keep = set(active)
    for i in active:
        for j in active:
            if j <= i:
                continue

            def fraction(p, q):
                return sum(
                    any(math.hypot(x - a, y - b) < 0.84 * max(d, w) for a, b, _, w in q) for x, y, _, d in p
                ) / len(p)

            left, right = rows[i], rows[j]
            if max(fraction(left, right), fraction(right, left)) < 0.55:
                continue
            a, b = (np.median([p[2] for p in z]) for z in (left, right))
            if abs(a - b) < 0.12:
                keep.difference_update([i, j])
            else:
                keep.discard(j if a > b else i)
    return sorted(keep)


def coordinates(axes, hits, kind):
    def measure(axis, loc, d):
        val, band = interval(axis, loc, d * 0.5)
        return round(val, 10), [round(z, 10) for z in band]

    points = []
    for x, y, s, d in hits:
        v, xb = measure(axes["x"], x, d)
        z, yb = measure(axes["y"], y, d)
        item = dict(pixel=[x, y], diameter_px=d, symbol_score=s)
        if kind == "Nyquist":
            item.update(real=v, real_bounds=xb, ordinate=z, ordinate_bounds=yb)
        else:
            item.update(frequency_Hz=v, frequency_bounds_Hz=xb, ordinate=z, ordinate_bounds=yb)
        points.append(item)
    return points


def observed_bands(im, box, mask, d, axes):
    """Bound the colored strip surrounding a gray overlay, without choosing a center."""
    if d < 12:
        return []
    l, t, r, b = box
    roi = im[t : b + 1, l : r + 1]
    neutral = (roi.max(2) < 190) & (np.ptp(roi, axis=2) < 64)
    cols = {}
    for x in np.flatnonzero(mask.sum(0) > 0.36 * d):
        yy = np.flatnonzero(mask[:, x])
        a, b = int(yy.min()), int(yy.max())
        if not 0.75 * d < b - a + 1 < 1.54 * d:
            continue
        inside = np.flatnonzero(neutral[a : b + 1, x]) + a
        if len(inside) < 0.11 * d or len(inside) > 0.55 * d:
            continue
        p, q = int(inside[0]), int(inside[-1])
        if min(p - a, b - q) < 0.13 * d or np.max(np.diff(inside), initial=1) > 2:
            continue
        if min(np.mean(mask[a:p, x]), np.mean(mask[q + 1 : b + 1, x])) < 0.65:
            continue
        cols[int(x)] = (a, b, p, q)
    out = []
    last = None
    for x, (a, b, p, q) in cols.items():
        if last is not None and x - last < math.ceil(d / 2):
            continue
        if sum(k in cols for k in range(x - 3, x + 4)) < 5:
            continue
        value, xb = interval(axes["x"], l + x, 0.5)
        lo = interval(axes["y"], a + t, 0.5)[1]
        hi = interval(axes["y"], b + t, 0.5)[1]
        out.append(
            dict(
                x_px=l + x,
                upper_ink_px=[a + t, p - 1 + t],
                lower_ink_px=[q + 1 + t, b + t],
                real=round(value, 10),
                real_bounds=[round(z, 10) for z in xb],
                ordinate_bounds=[round(min(lo + hi), 10), round(max(lo + hi), 10)],
                break_before=last is None or x - last > d,
            )
        )
        last = x
    return out if len(out) >= 3 else []


def spectra(im, box, axes, entries, labels, kind, ocr):
    from electrochem_axes import insets, mini_labels, zoom_axes

    children = insets(im, box) if kind == "Nyquist" else []
    primary_proofs = []
    primary = scan(im, box, entries, labels, children, evidence=primary_proofs)
    choices = {}
    faults = []

    def collect(rows, frame, calibration, annotated, proofs):
        for index in suppress_fit(rows, annotated):
            hits = rows[index]
            if len(hits) < 3:
                continue
            # A few coincident maxima in one blob cannot establish a series.
            dx, dy = np.ptp(np.asarray([h[:2] for h in hits]), axis=0)
            d = float(np.median([p[-1] for p in hits]))
            if math.hypot(dx, dy) < 2.05 * d:
                continue
            if kind == "Bode_phase" and dx < (frame[2] - frame[0]) * 0.16:
                continue
            evidence = dict(
                trace=entries[index],
                points=coordinates(calibration, hits, kind),
                acquisition="visible_symbol_estimate",
                kind=kind,
                axes=calibration,
                frame_px=list(frame),
                view="main" if frame == box else "inset",
                scope="sparse_fragment" if len(hits) < 6 else "visible_symbols_only",
                point_order="pixel_x",
                frequency_assignment="axis" if kind == "Bode_phase" else "unavailable",
                fitted_line_used=False,
                ranking_eligible=False,
                normalization_applied=False,
            )
            for point in evidence["points"]:
                proof = proofs[index].get(tuple(point["pixel"]))
                if proof:
                    point["separation"] = proof
            if frame != box:
                evidence["parent_frame_px"] = list(box)
            choices.setdefault(index, []).append(evidence)

    collect(primary, box, axes, True, primary_proofs)
    for child in children:
        sub = mini_labels(im, child, ocr)
        try:
            zoom = zoom_axes(im, child, sub, labels, axes, ocr)
        except ValueError as exc:
            faults.append(dict(frame_px=list(child), reason=str(exc)))
            continue
        annotated = any(
            child[0] < x < child[2] and child[1] < y < child[3] and "C" in s and any(c.isdigit() for c in s)
            for x, x2, y, s, score in sub
        )
        proofs = []
        zoom_rows = scan(im, child, entries, sub, parent=box, evidence=proofs)
        collect(zoom_rows, child, zoom, annotated, proofs)
    output = []
    masks = ink_masks(im, box, entries, children, labels)
    for i, e in enumerate(entries):
        options = choices.get(i, [])
        bands = observed_bands(im, box, masks[i], e["glyph_px"][3], axes) if kind == "Nyquist" else []
        if not options:
            if bands:
                output.append(
                    dict(
                        trace=e,
                        points=[],
                        visible_bands=bands,
                        acquisition="visible_band_only",
                        kind=kind,
                        axes=axes,
                        frame_px=list(box),
                        view="main",
                        scope="bounds_only",
                        point_order="pixel_x",
                        frequency_assignment="unavailable",
                        fitted_line_used=False,
                        ranking_eligible=False,
                        normalization_applied=False,
                    )
                )
            faults.append(
                dict(
                    legend=e["legend"],
                    reason="band only, no resolved marker train"
                    if bands
                    else "no separable spectrum symbols",
                )
            )
            continue
        # Pick ONE view per series. Do not add its thumbnail as another acquisition.
        if len(options) > 1:

            def resolution(o):
                return abs(o["axes"]["x"]["slope"] * o["axes"]["y"]["slope"]) ** 0.5

            best = min(options, key=resolution)
            if sum(resolution(o) < 1.3 * resolution(best) for o in options) > 1:
                faults.append(dict(legend=e["legend"], reason="ambiguous competing inset assignments"))
                continue
            best["other_views_excluded"] = [o["frame_px"] for o in options if o is not best]
        else:
            best = options[0]
        if bands and best["view"] == "main":
            # Preserve the original color bounds for inspection. A band
            # intersecting a disk is not an additional marker or a new gap.
            for band in bands:
                x = band["x_px"]
                lo, hi = band["upper_ink_px"][0], band["lower_ink_px"][1]
                band["intersecting_symbols"] = [
                    idx
                    for idx, point in enumerate(best["points"])
                    for u, v in [point["pixel"]]
                    if math.hypot(x - u, max(lo - v, 0, v - hi)) <= point["diameter_px"] * 0.5
                ]
            best["visible_bands"] = bands
        output.append(best)
    return output, faults
