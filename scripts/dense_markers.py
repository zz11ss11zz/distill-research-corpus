"""Split touching spectrum disks using resolved reflections and the external rim.

Work at the embedded image's native resolution. A center must have its own
local feature. Never place an evenly spaced center or sample a fitted line.
"""

import math
import cv2
import numpy as np

ANGLES = np.arange(48) * (2 * np.pi / 48)
COS, SIN = np.cos(ANGLES), np.sin(ANGLES)


def specular_offset(im, entry):
    """Measure the displacement of the light spot from the *legend* disk."""
    x, y, w, d = entry["glyph_px"]
    if d < 6 or not 0.72 < w / d < 1.33:
        return None
    patch = im[y : y + d, x : x + w].min(2).astype("float32")
    if patch.shape != (d, w):
        return None
    v, u = np.mgrid[:d, :w]
    u = u - (w - 1) * 0.5
    v = v - (d - 1) * 0.5
    roi = u * u + v * v < (0.315 * d) ** 2
    light = patch[roi]
    depth = float(np.ptp(light))
    if depth < 50:
        return None
    peak = (patch >= float(light.max()) - depth * 0.18) & roi
    if peak.sum() > 0.11 * d * d or np.ptp(u[peak]) > 0.43 * d or np.ptp(v[peak]) > 0.43 * d:
        return None
    dx, dy = -float(np.mean(u[peak])) / d, -float(np.mean(v[peak])) / d
    if math.hypot(dx, dy) <= 0.295:
        return dx, dy


def ring(im, x, y, r):
    """Sample distinct directions at a fixed distance from (x,y)."""
    return im[np.rint(y + SIN * r).astype(int), np.rint(x + COS * r).astype(int)]


def features(values, size, cutoff):
    peaks = (values >= cutoff) & (values == cv2.dilate(values, np.ones((size, size), np.uint8)))
    n, _, stats, centers = cv2.connectedComponentsWithStats(peaks.astype(np.uint8))
    for i in range(1, n):
        if max(stats[i, 2:4]) > 2 * size:
            continue
        x, y = map(float, centers[i])
        yield x, y, float(values[round(y), round(x)])


def reflections(light, mask, d, offset):
    if offset is None or d < 5:
        return
    dx, dy = offset
    smooth = cv2.GaussianBlur(light, (0, 0), max(0.30, d * 0.036))
    size = max(3, int(d * 0.34) | 1)
    margin = max(3, math.ceil(0.5 * d))
    # Restrict maxima to the interiors of printed marker trains.
    mass = cv2.boxFilter(mask, cv2.CV_32F, (2 * margin + 1,) * 2, normalize=False)
    pick = np.where(mass >= 0.26 * d * d, smooth, -1)
    h, w = light.shape
    for a, b, peak in features(pick, size, 50):
        x, y = round(a + dx * d), round(b + dy * d)
        if min(a, b, w - a - 1, h - b - 1) < math.ceil(0.31 * d):
            continue
        if min(x, y, w - x - 1, h - y - 1) < margin or mass[y, x] < 0.38 * d * d:
            continue
        halo = ring(mask, x, y, 0.35 * d).astype(bool)
        if halo.sum() < 31 or (halo[:24] & halo[24:]).sum() < 10:
            continue
        # A highlight has an internal brightness maximum, independent of ink
        # on the two sides. A wedge of unprinted page is open in one sector.
        radius = max(1.25, 0.21 * d)
        core = ring(smooth, a, b, radius)
        contrast = peak - core
        trough = float(np.median(contrast))
        if trough < 22 or np.count_nonzero(contrast > 11) < 31:
            continue
        low = contrast > max(11, 0.22 * trough)
        if (low[:24] & low[24:]).sum() < 9:
            continue
        more = ring(smooth, a, b, 0.31 * d)
        if ((peak - more > 13) | low).sum() < 39:
            continue
        if np.mean(smooth[round(b), round(a)] - ring(smooth, x, y, 0.375 * d)) < 19:
            continue
        if not np.any(
            mask[max(0, round(b) - 1) : round(b) + 2, max(0, round(a) - 1) : round(a) + 2]
        ) and not (low.sum() >= 42 and halo.sum() >= 37):
            continue
        yield (
            x,
            y,
            min(0.98, 0.52 + 0.28 * low.mean() + 0.2 * min(1.0, trough / 135)),
            {
                "method": "separated_highlight",
                "highlight_px": [a, b],
                "contrast": round(trough, 2),
                "supported_angles": int(halo.sum()),
            },
        )


def rim_scores(light, mask, d):
    # Radial gradient accumulator. The foreground mask excludes the legend,
    # other series and insets. A gray fitted line is never an outer rim.
    half = math.ceil(0.5 * d) + 3
    v, u = np.mgrid[-half : half + 1, -half : half + 1].astype("float32")
    radius = np.maximum(np.hypot(u, v), 0.01)
    weight = np.exp(-0.5 * ((radius - 0.5 * d) / max(0.62, d * 0.035)) ** 2)
    weight /= weight.sum()
    support = cv2.dilate(mask, np.ones((3, 3), "uint8"))
    gx = cv2.Sobel(light, cv2.CV_32F, 1, 0, ksize=3, scale=1 / 8) * support
    gy = cv2.Sobel(light, cv2.CV_32F, 0, 1, ksize=3, scale=1 / 8) * support
    return cv2.filter2D(gx, -1, u * weight / radius) + cv2.filter2D(gy, -1, v * weight / radius)


def rims(light, mask, d):
    if d < 6:
        return
    scores = rim_scores(light, mask, d)
    h, w = light.shape
    radius = d * 0.5
    eps = max(1.0, d * 0.061)
    pad = math.ceil(radius + eps)
    size = max(3, int(d * 0.42) | 1)
    for u, v, score in features(scores, size, 4.0):
        x, y = round(u), round(v)
        if min(x, y, w - x - 1, h - y - 1) < pad:
            continue
        if mask[y - pad : y + pad + 1, x - pad : x + pad + 1].sum() < 0.36 * d * d:
            continue
        if ring(mask, x, y, d * 0.22).sum() < 15 or ring(light, x, y, d * 0.24).mean() > 211:
            continue
        # Crossing straight lines can fake several opposite edges while
        # leaving large white gaps well inside the putative disk.
        if (ring(light, x, y, d * 0.30) > 220).sum() >= 10:
            continue
        inside = ring(light, x, y, radius - eps)
        outside = ring(light, x, y, radius + eps)
        color = ring(mask, x, y, radius - eps).astype(bool)
        support = (outside >= 221) & (outside - inside >= 29) & color
        n = int(support.sum())
        opposed = int((support[:24] & support[24:]).sum())
        if n < 14 or opposed < 4 or color.sum() < 25 or ring(mask, x, y, d * 0.33).sum() < 25:
            continue
        # Broad angular evidence distinguishes a disk from the parallel
        # boundaries of a thick line at the same nominal width.
        tensor = np.array([COS[support], SIN[support]])
        variety = np.linalg.eigvalsh(tensor @ tensor.T / n)[0]
        if variety < 0.061:
            continue
        # A ridge on a uniform strip is not an isolated marker.
        valley = ring(scores, x, y, d * 0.21)
        isolation = float(score - np.percentile(valley, 94))
        broad = opposed >= 6 and n >= 15 and variety >= 0.081
        if isolation < (max(0.46, 0.014 * score) if broad else max(0.56, 0.086 * score)):
            continue
        quality = float(min(0.97, 0.48 + 0.36 * n / 48 + 0.22 * min(1, isolation / 9)))
        yield (
            x,
            y,
            quality,
            dict(
                method="resolved_outer_rim",
                supported_angles=n,
                opposed_pairs=opposed,
                radial_contrast=round(score, 3),
                prominence=round(isolation, 3),
            ),
        )


def split_peaks(light, mask, centers, here, paired, used, d, moves):
    """Resolve two nearby glints only if an ink-colored saddle separates them.

    This is deliberately limited to native small symbols. For a gray curve
    crossing a light spot the saddle is not the series color. A pre-existing
    template estimate may point at the reflection rather than the disk. Retain
    that coordinate when the independently measured offset corrects it.
    """
    if d > 8 or moves is None:
        return
    anchors = {j: here[j][:2] for j in range(len(here))}
    added = []
    for i in sorted(set(range(len(centers))) - used, key=lambda k: -centers[k][2]):
        x, y, q, info = centers[i]
        if q < 0.89 or info["supported_angles"] < 36 or info["contrast"] < 62:
            continue
        if not paired:
            break
        j = min(paired, key=lambda k: math.dist(anchors[k], (x, y)))
        u, v = anchors[j]
        if math.hypot(x - u, y - v) > max(0.38 * d, 2.2):
            continue
        a, b, c, other = centers[paired[j]]
        if c < 0.89 or other["supported_angles"] < 36 or other["contrast"] < 62:
            continue
        if not max(0.315 * d, 2.0) <= math.hypot(x - a, y - b) <= 0.65 * d:
            continue
        if math.dist(here[j][:2], (a, b)) > max(0.32 * d, 1.5):
            continue
        # The trough must occupy at least one independent, native pixel.
        p1, p2 = info["highlight_px"], other["highlight_px"]
        x1, y1 = map(round, p1)
        x2, y2 = map(round, p2)
        n = max(abs(x1 - x2), abs(y1 - y2))
        if n < 2:
            continue
        saddle = [(round(x1 + (x2 - x1) * k / n), round(y1 + (y2 - y1) * k / n)) for k in range(1, n)]
        if not all(mask[sy, sx] for sx, sy in saddle):
            continue
        sx, sy = min(saddle, key=lambda p: light[p[1], p[0]])
        low = float(light[sy, sx])
        drop = min(float(light[y1, x1]), float(light[y2, x2])) - low
        if drop < 50 or drop < 0.6 * low:
            continue
        outsiders = [point for k, point in anchors.items() if k != j] + added
        if any(
            min(math.dist(point, (x, y)), math.dist(point, (a, b))) < max(0.315 * d, 2.0)
            for point in outsiders
        ):
            continue
        proof = dict(
            info,
            method="paired_highlights",
            saddle_px=[sx, sy],
            saddle_drop=round(drop, 2),
            companion_px=[a, b],
        )
        if (a, b) != here[j][:2]:
            moves[j] = (
                a,
                b,
                c,
                dict(other, previous_pixel=list(here[j][:2]), previous_diameter_px=here[j][3]),
            )
            anchors[j] = (a, b)
        added.append((x, y))
        used.add(i)
        yield x, y, q, proof


def independent_spots(centers, initial, d, light, mask, moves):
    """Each legacy match can explain at most one highlight, and vice versa."""
    edges = []
    for i, (x, y, quality, details) in enumerate(centers):
        for j, (u, v, score, w) in enumerate(initial):
            err = math.hypot(x - u, y - v) / max(w, d)
            if err < 0.51:
                edges.append((err, -quality, i, j))
    paired = {}
    used = set()
    for err, _, i, j in sorted(edges):
        if j not in paired and i not in used:
            used.add(i)
            paired[j] = i
    yield from split_peaks(light, mask, centers, initial, paired, used, d, moves)
    for i, item in enumerate(centers):
        if i in used:
            continue
        x, y, q, info = item
        if any(
            math.hypot(x - u, y - v) < max(d, w) * (0.32 if j in paired else 0.54)
            for j, (u, v, s, w) in enumerate(initial)
        ):
            continue
        # Nearby maxima in one reflection do not warrant two centers.
        if any(math.hypot(x - centers[k][0], y - centers[k][1]) < max(2.2, 0.315 * d) for k in used):
            continue
        yield item


def turn_witnesses(light, mask, d, edges):
    """Check that both edges turn outwards around a putative disk.

    Opposite edges of a plain curved ribbon bend in the same direction.
    Opposite sides of a marker have divergent outward normals instead.
    A constant-width line can supply at most its two rounded end caps.
    """
    if not edges:
        return []
    smooth = cv2.GaussianBlur(light, (0, 0), max(0.38, 0.038 * d))
    gradients = [cv2.Sobel(smooth, cv2.CV_32F, dx, dy, ksize=3, scale=0.125) for dx, dy in ((1, 0), (0, 1))]
    corners = np.array([[1, 1], [1, -1], [-1, 1], [-1, -1]])
    theta = np.repeat([0.25, 0.36, 0.52], 4)
    along = np.tile(corners[:, 0], 3) * np.cos(theta)
    across = np.tile(corners[:, 1], 3) * np.sin(theta)
    result = []
    for item in edges:
        x, y, q, info = item
        eps = max(1.0, d * 0.061)
        inside = ring(light, x, y, d * 0.5 - eps)
        outside = ring(light, x, y, d * 0.5 + eps)
        good = (outside >= 221) & (outside - inside >= 29) & ring(mask, x, y, d * 0.5 - eps).astype(bool)
        basis = np.array([COS[good], SIN[good]])
        normal = np.linalg.eigh(basis @ basis.T)[1][:, 1]
        tangent = np.array([-normal[1], normal[0]])
        pos = np.array([x, y]) + d * 0.5 * (np.outer(along, normal) + np.outer(across, tangent))
        sx, sy = pos.astype("float32").T
        grad = np.stack([cv2.remap(v, sx, sy, cv2.INTER_LINEAR).ravel() for v in gradients], 1)
        strength = np.linalg.norm(grad, axis=1)
        unit = grad / np.maximum(strength, 1)[:, None]
        view = (unit @ normal) * np.sign(along)
        turn = (unit @ tangent) / across
        turn[(view < 0.5) | (strength < 5)] = -3
        # Check the weaker side at multiple offsets from the normal.
        bend = float(np.median(turn.reshape(3, 2, 2).mean(2).min(1)))
        if bend >= (0.40 if d <= 8 else 0.245):
            result.append(item)
    # Sporadic aliasing on long unmodulated ribbons does not suffice.
    return result if len(result) >= 0.13 * len(edges) else []


def disk_train(centers, here, mask, d):
    """Reject intersections and the two ends of a thick line, even when the
    old whole-icon matcher has returned a collection of plausible hits."""
    seeds = []
    for x, y, *_ in centers:
        if not any(math.hypot(a - x, b - y) < 0.52 * d for a, b in seeds):
            seeds.append((x, y))
            if len(seeds) >= 3:
                return True
    # An isolated flat dot needs no reflection. Check the connected symbol
    # size as well as its area, to reject short dashes and axis crossings.
    if len(here) >= 3:
        n, _, stats, centroids = cv2.connectedComponentsWithStats(mask)
        for idx in range(1, n):
            x, y, w, h, area = stats[idx]
            if 0.68 * d <= min(w, h) and max(w, h) <= 1.38 * d and 0.42 * d * d <= area <= 1.12 * d * d:
                u, v = centroids[idx]
                if any(math.hypot(u - a, v - b) < 0.44 * d for a, b, _, _ in here) and not any(
                    math.hypot(u - a, v - b) < 0.52 * d for a, b in seeds
                ):
                    seeds.append((u, v))
                    if len(seeds) >= 3:
                        return True
    return False


def separate(im, box, entry, mask, d, initial, require_train=False, corrections=None):
    """Return only additional disks. Keep all positions in the native source frame."""
    if d < 5 or d > 96:
        return []
    l, t, r, b = box
    light = im[t : b + 1, l : r + 1].min(2).astype("float32")
    offset = specular_offset(im, entry)
    here = [(u - l, v - t, q, z) for u, v, q, z in initial]
    spots = list(reflections(light, mask, d, offset))
    edges = list(rims(light, mask, d))
    strong_icons = [(x, y) for x, y, score, w in here if score >= 0.76]
    if require_train and not disk_train(spots + strong_icons, here, mask, d):
        witnesses = turn_witnesses(light, mask, d, edges)
        if not disk_train(spots + strong_icons + witnesses, here, mask, d):
            return None
    shifts = {} if corrections is not None else None
    candidates = list(independent_spots(spots, here, d, light, mask, shifts))
    if shifts:
        for j, (x, y, q, info) in shifts.items():
            here[j] = (x, y, q, d)
            old = info.pop("previous_pixel")
            h, g = info["highlight_px"]
            info.update(previous_pixel=[old[0] + l, old[1] + t], highlight_px=[h + l, g + t])
            corrections[j] = (x + l, y + t, round(float(q), 4), info)
    for x, y, q, info in edges:
        if any(math.hypot(x - u, y - v) < max(w, d) * 0.43 for u, v, _, w in here):
            continue
        if any(math.hypot(x - u, y - v) < d * 0.425 for u, v, _, _ in spots):
            continue
        candidates.append((x, y, q, info))
    keep = []
    for x, y, q, info in sorted(candidates, key=lambda z: -z[2]):
        if any(math.hypot(x - u, y - v) < max(0.32 * d, 2.2) for u, v, _, _ in keep):
            continue
        for key in ("saddle_px", "companion_px"):
            if key in info:
                a, p = info[key]
                info[key] = [a + l, p + t]
        if "highlight_px" in info:
            a, p = info["highlight_px"]
            info["highlight_px"] = [a + l, p + t]
        keep.append((x, y, round(float(q), 4), info))
    # Do not add a disconnected legend or an isolated piece of annotation.
    result = []
    for x, y, q, info in keep:
        cluster = sum(0 < math.hypot(x - u, y - v) < 2.6 * d for u, v, _, _ in here + keep)
        if cluster >= 2 or any(math.hypot(x - u, y - v) < 1.3 * d for u, v, _, _ in here):
            result.append((x + l, y + t, q, info))
    if require_train and len(result) + len(initial) < 3:
        return None
    return sorted(result)
