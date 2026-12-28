"""Bind OCR labels to individual swatches, including multiple columns on one row."""

import re
import cv2
import numpy as np
from chart_traces import _hsv, color_mask
from sofc_asr_sources import compact

TEMP = re.compile(r"(?<!\d)(\d{2,4})[°◦]*C{1,2}(?![a-z])", re.I)


def legend_ink(im):
    hsv = _hsv(im)
    return (((hsv[:, :, 1] > 55) & (hsv[:, :, 2] > 55)) | (hsv[:, :, 2] < 152)).astype("uint8")


def stroke(im, box, x, x2, cy):
    l, t, r, b = box
    w = r - l
    left = max(l + 3, x - round(w * 0.21))
    right = min(r - 3, x2 - round(0.065 * w))
    top = max(t + 3, cy - round(0.031 * w))
    bottom = min(b - 2, cy + round(0.032 * w))
    roi = im[top:bottom, left:right]
    if roi.size == 0:
        return []
    ink = legend_ink(roi)
    long = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((1, max(7, round(0.027 * w)) | 1), np.uint8))
    long = cv2.morphologyEx(
        long,
        cv2.MORPH_CLOSE,
        np.ones((1, round(0.037 * w) | 1), np.uint8),
        borderType=cv2.BORDER_CONSTANT,
        borderValue=0,
    )
    out = []
    for a, d, u, v, n in cv2.connectedComponentsWithStats(long)[2][1:]:
        xx = left + int(a)
        mid = top + int(d) + int(v) // 2
        if not 0.056 * w < u < 0.21 * w or abs(mid - cy) > 0.014 * w or xx + u > x2 - 0.07 * w:
            continue
        mask = ink[:, a : a + u].copy()
        # Estimate diameter from the thickness at the center of a line-symbol-line swatch.
        col0 = max(0, u // 2 - round(w * 0.017))
        col1 = min(u, u // 2 + round(w * 0.017) + 1)
        ys = np.flatnonzero(mask[:, col0:col1].any(1))
        if not len(ys) or np.ptp(ys) > 0.052 * w:
            continue
        h = int(np.ptp(ys)) + 1
        active = (long[:, a : a + u] > 0) & (mask > 0)
        active[:, col0:col1] = False
        if active.sum() < 8:
            continue
        rgb = np.median(roi[:, a : a + u][active], 0).astype(int).tolist()
        out.append(dict(rgb=rgb, glyph_px=[xx, top + int(ys[0]), int(u), h]))
    return out


def dot(im, box, x, x2, cy):
    l, t, r, b = box
    w = r - l
    left = max(l + 2, x - round(0.13 * w))
    top = max(t + 2, cy - round(0.037 * w))
    roi = im[top : min(b, cy + round(0.038 * w)), left : x - 1]
    if not roi.size:
        return []
    ink = legend_ink(roi)
    _, cc, stats, _ = cv2.connectedComponentsWithStats(ink)
    choices = []
    for i, (a, d, u, v, n) in enumerate(stats[1:], 1):
        if a <= 0 or d <= 0 or a + u >= roi.shape[1] or d + v >= roi.shape[0]:
            continue
        if not max(3, w * 0.010) <= min(u, v) <= max(u, v) <= w * 0.052 or not 0.65 < u / v < 1.55:
            continue
        if n < 0.38 * u * v or abs(top + d + v / 2 - cy) > 0.013 * w:
            continue
        rgb = np.median(roi[cc == i], axis=0).astype(int).tolist()
        choices.append(dict(rgb=rgb, glyph_px=[int(left + a), int(top + d), int(u), int(v)]))
    return choices


def legends(im, box, labels, names, kind, insets=()):
    l, t, r, b = box
    entries = []
    picker = dot if kind == "Nyquist" else stroke
    for x, x2, y, s, c in labels:
        if not (l < x < x2 <= r + 3 and t < y < b and c >= 0.60):
            continue
        if any(a < x < z and p < y < q for a, p, z, q in insets):
            continue
        temps = [int(m[1]) for m in TEMP.finditer(compact(s))]
        name = compact(s).strip("―—- ")
        if kind != "ivp" and name in names:
            items = [dict(sample=name)]
        elif temps:
            items = [dict(temperature_C=temp) for temp in temps]
        else:
            continue
        choices = picker(im, box, x, x2, y)
        # Text identifying the electrode can also occur without a symbol above the legend.
        if not choices and not temps:
            continue
        if len(items) != len(choices):
            raise ValueError("ambiguous swatches on legend row")
        for item, mark in zip(items, sorted(choices, key=lambda z: z["glyph_px"][0])):
            if max(mark["rgb"]) < 42:
                mark["rgb"] = [int(np.mean(mark["rgb"]))] * 3
            entries.append(dict(item, **mark, legend=s, text_px=[x, x2, y]))
    if not entries:
        raise ValueError("no identified legend")
    identities = {(q.get("sample"), q.get("temperature_C")) for q in entries}
    if len(entries) != len(identities):
        raise ValueError("duplicate legend records")
    for a in entries:
        for other in entries:
            if a is not other and color_mask(np.uint8([[a["rgb"]]]), other["rgb"]).item():
                raise ValueError("multiple legends share a color")
    return entries


def ink_masks(im, box, entries, insets=(), labels=()):
    """Disjoint color support. Do not award a pixel to multiple candidates."""
    l, t, r, b = box
    roi = im[t : b + 1, l : r + 1]
    h, s, v = _hsv(roi).transpose(2, 0, 1)
    ok = np.ones(h.shape, bool)
    for x, x2, y, txt, c in labels:
        if c >= 0.72 and l < x < x2 <= r and t < y < b and re.search(r"[a-zA-Z]{2}", txt):
            pad = max(8, round(0.027 * (r - l)))
            ok[max(0, y - t - pad) : y - t + pad + 1, max(0, x - l - 4) : x2 - l + 4] = False
    for a, p, z, q in insets:
        m = round((z - a) * 0.33)
        ok[max(0, p - t - 5) : q - t + round(0.24 * (z - a)), max(0, a - l - m) : z - l + 6] = False
    for e in entries:
        x, y, a, d = e["glyph_px"]
        z = e["text_px"][1]
        pad = max(4, round((r - l) * 0.012), d // 3)
        ok[max(0, y - t - pad) : y - t + d + pad, max(0, x - l - pad) : z - l + pad] = False
    edge = max(3, round((r - l) * 0.008))
    ok[:edge] = ok[-edge:] = False
    ok[:, :edge] = ok[:, -edge:] = False
    masks = []
    for e in entries:
        hue, sat, val = _hsv(np.uint8([[e["rgb"]]]))[0, 0]
        if sat < 45 or val < 42:
            mask = (v < max(152, val + 58)) & ((s < 66) | (v < 55))
        else:
            dh = abs(h - hue)
            mask = (np.minimum(dh, 180 - dh) <= 7) & (s >= 51) & (v >= max(55, val - 108))
        masks.append(mask & ok)
    unique = np.sum(masks, axis=0) == 1
    return [(mask & unique).astype("uint8") for mask in masks]
