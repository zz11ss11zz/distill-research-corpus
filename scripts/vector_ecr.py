"""Read independently painted ECR polylines even when a later stroke covers one.

Only original line vertices are returned. The rendered page locates the
frame, legend, axis marks and topmost ink. It never fills in missing vertices.
"""

from contextlib import closing
import ctypes as ct
import math
import re

import cv2
import numpy as np
from pypdfium2 import raw as api

from axis_markers import ticks
from chart_axes import axis_number, fit, interval
from sofc_asr_plots import rects
from sofc_asr_sources import compact, normal


def _point(seg):
    x, y = ct.c_float(), ct.c_float()
    if not seg or not api.FPDFPathSegment_GetPoint(seg, x, y):
        return None
    if not all(math.isfinite(a.value) for a in (x, y)):
        return None
    return x.value, y.value


def _inside_clip(obj, coords):
    clip = api.FPDFPageObj_GetClipPath(obj)
    if not clip:
        return True
    count = api.FPDFClipPath_CountPaths(clip)
    # PDFium also gives a non-null wrapper with count -1 when the page
    # object has no clipping data. Positive counts must pass a rectangle test.
    if count == -1:
        return True
    if count < 0 or count > 12:
        return False
    for i in range(count):
        n = api.FPDFClipPath_CountPathSegments(clip, i)
        if n not in (4, 5):
            return False
        vertices = []
        for k in range(n):
            seg = api.FPDFClipPath_GetPathSegment(clip, i, k)
            p = _point(seg)
            if p is None or api.FPDFPathSegment_GetType(seg) != (
                api.FPDF_SEGMENT_LINETO if k else api.FPDF_SEGMENT_MOVETO
            ):
                return False
            vertices.append(p)
        if len(set(vertices)) != 4 or any(
            x != u and y != v for (x, y), (u, v) in zip(vertices, vertices[1:] + vertices[:1])
        ):
            return False
        lo, hi = np.min(vertices, axis=0), np.max(vertices, axis=0)
        if np.any(coords.min(0) < lo - 0.01) or np.any(coords.max(0) > hi + 0.01):
            return False
    return True


def _path(obj, index):
    n = api.FPDFPath_CountSegments(obj)
    if not 8 <= n <= 25000 or api.FPDFPageObj_GetDashCount(obj) != 0:
        return
    fill, stroke, active = ct.c_int(), ct.c_int(), ct.c_int()
    if not api.FPDFPath_GetDrawMode(obj, fill, stroke) or not stroke.value or fill.value:
        return
    if hasattr(api, "FPDFPageObj_GetIsActive") and (
        not api.FPDFPageObj_GetIsActive(obj, active) or not active.value
    ):
        return
    color = [ct.c_uint() for _ in range(4)]
    width = ct.c_float()
    if not api.FPDFPageObj_GetStrokeColor(obj, *color) or color[-1].value != 255:
        return
    if not api.FPDFPageObj_GetStrokeWidth(obj, width) or not width.value > 0:
        return
    matrix = obj.get_matrix()
    a, b, c, d, _, _ = matrix.get()
    scale = math.hypot(a, b)
    if scale <= 0 or abs(scale - math.hypot(c, d)) > 0.01 * scale or abs(a * c + b * d) > 0.01 * scale**2:
        return
    coords = []
    for k in range(n):
        seg = api.FPDFPath_GetPathSegment(obj, k)
        p = _point(seg)
        if p is None or api.FPDFPathSegment_GetClose(seg):
            return
        if api.FPDFPathSegment_GetType(seg) != (api.FPDF_SEGMENT_LINETO if k else api.FPDF_SEGMENT_MOVETO):
            return
        coords.append(matrix.on_point(*p))
    coords = np.asarray(coords)
    if not np.all(np.isfinite(coords)) or not _inside_clip(obj, coords):
        return
    return dict(
        page_object_index=index, rgb=[c.value for c in color[:3]], width=scale * width.value, coords=coords
    )


def _verify_paint(page, objects, selected, scale, im):
    """Reveal each lower object in memory and restore all drawing flags.

    A matching color elsewhere on the page is insufficient. A path behind
    an opaque rectangle, an unsupported clip or a mask must not donate values.
    """
    if not hasattr(api, "FPDFPageObj_SetIsActive") or not hasattr(api, "FPDFPageObj_GetIsActive"):
        return False
    hidden = []
    try:
        for p in sorted(selected, key=lambda z: -z["page_object_index"]):
            if hidden:
                with closing(page.render(scale=scale)) as bitmap:
                    painted = np.asarray(bitmap.to_pil().convert("RGB")).copy()
            else:
                painted = im
            visible = []
            for x, y in p["pixels"]:
                patch = painted[y - 2 : y + 3, x - 2 : x + 3].astype(int)
                visible.append(bool(patch.size and np.min(np.max(abs(patch - p["rgb"]), axis=2)) <= 54))
            p["verified_vertex"] = visible
            if sum(visible) < 0.80 * len(visible):
                return False
            if len(hidden) + 1 < len(selected):
                obj = objects[p["page_object_index"]]
                if not api.FPDFPageObj_SetIsActive(obj, 0):
                    return False
                hidden.append(obj)
    finally:
        restored = [api.FPDFPageObj_SetIsActive(obj, 1) for obj in reversed(hidden)]
        if not all(restored):
            raise RuntimeError("could not restore transient PDF paint state")
    return True


def frames(page):
    """Consider a unique framed panel with at least two eligible top-level strokes."""
    with closing(page.get_textpage()) as tp:
        objs = list(page.get_objects(max_depth=1, textpage=tp))
        paths = []
        for i, o in enumerate(objs):
            if o.type == api.FPDF_PAGEOBJ_PATH:
                p = _path(o, i)
                if p is not None:
                    paths.append(p)
                    if len(paths) > 128 or sum(len(z["coords"]) for z in paths) > 180000:
                        return
        if len(paths) < 2:
            return
        w, h = page.get_size()
        if not (50 <= w <= 4000 and 50 <= h <= 4000):
            return
        scale = min(3.0, (14000000 / (w * h)) ** 0.5)
        with closing(page.render(scale=scale)) as bm:
            im = np.asarray(bm.to_pil().convert("RGB")).copy()
            conv = bm.get_posconv(page)
            labels = []
            for obj in objs:
                if obj.type != api.FPDF_PAGEOBJ_TEXT:
                    continue
                x, y, u, v = obj.get_bounds()
                a, b = conv.to_bitmap(x, y)
                c, d = conv.to_bitmap(u, v)
                text = normal(obj.extract())
                if text:
                    labels.append((min(a, c), max(a, c), round((b + d) * 0.5), text, 1.0))
            for p in paths:
                p["pixels"] = [conv.to_bitmap(x, y) for x, y in p["coords"]]
                p["stroke_px"] = p["width"] * scale
        matches = []
        for frame in sorted(set(rects(im, page=True))):
            l, t, r, b = frame
            if min(l - 22, t - 5, im.shape[0] - b - 22) < 0 or r - l < 260 or b - t < 200:
                continue
            accepted = []
            for p in paths:
                xy = np.asarray(p["pixels"])
                x, y = xy.T
                if min(x.min() - l, r - x.max(), y.min() - t, b - y.max()) < -1:
                    continue
                if np.ptp(x) < 0.48 * (r - l) or np.ptp(y) < 0.20 * (b - t):
                    continue
                if not (np.all(np.diff(x) >= 0) or np.all(np.diff(x) <= 0)):
                    continue
                if len(np.unique(x)) < 8 or np.max(abs(np.diff(x))) > 0.26 * (r - l):
                    continue
                if x.min() > l + 0.09 * (r - l) or not 0.6 <= p["stroke_px"] <= 0.04 * (b - t):
                    continue
                accepted.append(p)
            if len(accepted) >= 2:
                meta = dict(
                    coordinate_system="rendered_pdf_page",
                    render_scale=scale,
                    render_size_px=[im.shape[1], im.shape[0]],
                )
                matches.append((im, frame, labels, accepted, meta))
        if len(matches) == 1:
            selected = matches[0][3]
            if len(selected) <= 24 and _verify_paint(page, objs, selected, scale, im):
                yield matches[0]


def text_axes(im, box, labels):
    """Use printed labels only when time, normalization and tick marks agree."""
    l, t, r, b = box
    w, h = r - l, b - t
    horizontal = [
        s
        for x, x2, y, s, _ in labels
        if l < x < r and b < y < b + 0.28 * h and re.fullmatch(r"time[/(]s\)?", compact(s), re.I)
    ]
    vertical = [
        s
        for x, x2, y, s, _ in labels
        if l - 0.32 * w < x2 < l
        and t < y < b
        and (
            ("∞" in s and "/" in s)
            or re.fullmatch(r"normali[sz]ed(?:electrical)?conductivity(?:\(-\))?", compact(s), re.I)
        )
    ]
    if len(horizontal) != 1 or len(vertical) != 1:
        raise ValueError("unverified vector ECR axis titles")
    xx, yy = {}, {}
    tx = sorted(set(ticks(im, box, "x") + [l, r]))
    ty = sorted(set(ticks(im, box, "left") + [t, b]))
    for x, x2, y, s, c in labels:
        v = axis_number(s)
        if v is None:
            continue
        center = (x + x2) / 2
        if b < y < b + min(88, 0.17 * h) and l - 14 < center < r + 14:
            coord = min(tx, key=lambda a: abs(a - center))
            if abs(coord - center) < max(0.009 * w, 6):
                if coord in xx and v != xx[coord]:
                    raise ValueError("ambiguous vector x label")
                xx[coord] = v
        if l - min(160, 0.26 * w) < x2 <= l and t - 10 < y < b + 10:
            coord = min(ty, key=lambda a: abs(a - y))
            if abs(coord - y) < max(0.009 * h, 6):
                if coord in yy and v != yy[coord]:
                    raise ValueError("ambiguous vector y label")
                yy[coord] = v
    ax, ay = fit(xx.items(), w, 1), fit(yy.items(), h, -1)
    if min(v for _, v in ay["anchors"]) > 0.05 or max(v for _, v in ay["anchors"]) < 0.94:
        raise ValueError("unverified normalized vector range")
    return dict(x=dict(ax, label=horizontal[0]), y=dict(ay, label=vertical[0]))


def path_series(im, frame, axes, entries, paths):
    """Require a unique legend-stroke bijection and check the top ink at each vertex."""
    if len(entries) != len(paths) or not 2 <= len(paths) <= 24:
        raise ValueError("incomplete vector ECR legend")
    mapping = []
    for e in entries:
        options = [
            p
            for p in paths
            if max(abs(np.asarray(e["rgb"]) - p["rgb"])) <= 42
            and 0.32 <= p["stroke_px"] / e["glyph_px"][3] <= 2.6
        ]
        if len(options) != 1:
            raise ValueError("ambiguous vector ECR color or line weight")
        mapping.extend(options)
    if len({p["page_object_index"] for p in mapping}) != len(paths):
        raise ValueError("duplicate vector ECR binding")
    l, t, r, b = frame
    # The z-buffer determines which path owns the rendered ink, never a
    # numeric sample. Even two identical paths keep their original vertices.
    zbuf = np.full((b - t + 5, r - l + 5), -1, np.int16)
    for idx in sorted(range(len(mapping)), key=lambda j: mapping[j]["page_object_index"]):
        p = mapping[idx]
        xy = np.asarray(p["pixels"], dtype=np.int32) - [l - 2, t - 2]
        cv2.polylines(zbuf, [xy.astype("int32")], False, idx, max(1, round(p["stroke_px"])))
    result = []
    for i, (entry, p) in enumerate(zip(entries, mapping)):
        pixels = p["pixels"]
        indices = range(len(pixels)) if pixels[0][0] < pixels[-1][0] else reversed(range(len(pixels)))
        points = []
        for k in indices:
            x, y = pixels[k]
            if not p["verified_vertex"][k] or not (l + 1 < x < r - 1 and t + 1 < y < b - 1):
                continue
            top = int(zbuf[y - t + 2, x - l + 2])
            if top < 0:
                continue
            patch = im[y - 1 : y + 2, x - 1 : x + 2].astype(int)
            if np.min(np.max(abs(patch - mapping[top]["rgb"]), axis=2)) > 58:
                continue
            radius = max(0.5, p["stroke_px"] * 0.5)
            time, tb = interval(axes["x"], x, radius)
            value, vb = interval(axes["y"], y, radius)
            if time < 0 or not -0.08 <= value <= 1.08:
                continue
            point = dict(
                pixel=[x, y, y],
                vertex_index=k,
                page_xy_pt=[round(float(v), 6) for v in p["coords"][k]],
                support="layer_under_stroke" if top != i else "layer_exposed",
                time_s=round(time, 5),
                value=round(value, 7),
                time_bounds_s=[round(z, 5) for z in tb],
                value_bounds=[round(z, 7) for z in vb],
                break_before=not points or abs(k - points[-1]["vertex_index"]) != 1,
            )
            if top != i:
                point["cover_object_index"] = mapping[top]["page_object_index"]
            points.append(point)
        if len(points) < max(8, 0.8 * len(pixels)):
            raise ValueError("vector ECR geometry and top ink disagree")
        entry = dict(
            entry,
            page_object_index=p["page_object_index"],
            stroke_px=round(p["stroke_px"], 4),
            path_rgb=p["rgb"],
            original_vertices=len(pixels),
            independent_paint_check=True,
            covered_vertices=sum("cover_object_index" in v for v in points),
        )
        result.append((entry, points))
    return result
