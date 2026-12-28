"""Controlled overlap and missing-data fixtures, using no corpus content."""

from unittest import TestCase
import numpy as np
import cv2
from chart_axes import fit
from chart_traces import trace_relaxation

A = (221, 36, 12)
B = (27, 63, 224)


def scene(kind, width=625, d=5):
    h = 330
    a = round(0.247 * width)
    b = round(0.815 * width)
    paper = np.full((h, width, 3), 255, "uint8")
    frame = (0, 0, width - 1, h - 1)
    t = np.arange(width)
    lo = np.minimum(1, t / a)
    mid = np.clip((t - a) / (b - a), 0, 1)
    hi = np.maximum(0, (t - b) / (width - 1 - b))
    common = 200 - 89 * mid - 10 * np.sin(2 * np.pi * mid)
    red = np.rint(common + 96 * (1 - lo) - 70 * hi).astype(int)
    blue = np.rint(common - 131 * (1 - lo) + 92 * hi).astype(int)
    if kind == "coincident":
        red[:] = blue
        a, b = 0, width - 1
    elif kind == "tail":
        red[b:] = blue[b:]
        b = width - 1
    elif kind == "prefix":
        red[:a] = blue[:a]
        a = 0
    elif kind == "sliver":
        red[a:b] += 2
    elif kind == "blank":
        blue[a:b] += 35

    def draw(path, color):
        xy = np.c_[t, path].astype("int32")
        cv2.polylines(paper, [xy], False, color, d)

    draw(red, A)
    if kind == "blank":
        paper[:, a : b + 1] = 255
    if kind == "missing":
        # Retain the actual end caps where the strokes first touch.
        paper[:, a + 2 * d : b - 2 * d] = 255
    draw(blue, B)
    labels = [
        dict(
            legend=f"{i} C",
            sample="Ox",
            temperature_C=i,
            rgb=list(color),
            glyph_px=[width - 96, 280 + j * 25, 32, d],
            text_px=[width - 60, width - 10, 282 + j * 25],
        )
        for j, (i, color) in enumerate(((600, A), (700, B)))
    ]
    axes = dict(
        x=fit([(0, 0), (width // 2, width // 2), (width, width)], width, 1),
        y=fit([(0, 1.0), (h // 2, 0.5), (h, 0.0)], h, -1),
    )
    return (paper, frame, axes, labels), red, blue, a, b


class RasterOcclusion(TestCase):
    def test_curved_coincidence_has_bounds_and_an_independent_return(self):
        args, red, _, a, b = scene("curve")
        (entry, values), _ = trace_relaxation(*args)
        self.assertTrue(any(p["pixel"][0] > b + 15 for p in values))
        self.assertFalse(any(a + 12 < p["pixel"][0] < b - 12 for p in values))
        self.assertTrue(next(p for p in values if p["pixel"][0] > b)["break_before"])
        windows = entry["visibility"]["occlusions"]
        self.assertEqual(len(windows), 1)
        w = windows[0]
        self.assertFalse(w["measured"])
        self.assertFalse(w["interpolated"])
        self.assertNotIn("value", w)
        self.assertEqual(w["covering_trace"]["temperature_C"], 700)
        self.assertGreater(len(w["cover_ink_px"]), b - a - 8)
        for x, y, z in w["cover_ink_px"]:
            self.assertTrue(np.all(args[0][y : z + 1, x] == B))
            self.assertLessEqual(y, red[x])
            self.assertGreaterEqual(z, red[x])
            self.assertFalse(np.any(np.all(args[0][:, x] == A, axis=1)))

    def test_completely_hidden_legend_cannot_create_a_second_curve(self):
        args, *_ = scene("coincident")
        missing = []
        rows = trace_relaxation(*args, unresolved=missing)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0]["temperature_C"], 700)
        self.assertEqual(missing[0]["trace"]["temperature_C"], 600)

    def test_prefix_is_open_but_the_color_that_returns_is_read(self):
        args, _, _, a, b = scene("prefix")
        (entry, values), _ = trace_relaxation(*args)
        self.assertEqual(entry["origin_visibility"], "unobserved")
        self.assertFalse(entry["visibility"]["occlusions"])
        self.assertGreaterEqual(len(values), 12)
        for p in values:
            x, y, z = p["pixel"]
            self.assertGreater(x, b - 3)
            self.assertTrue(np.all(args[0][y : z + 1, x] == A))

    def test_gap_without_cover_and_open_tail_have_no_conditional_samples(self):
        for name in ("blank", "tail"):
            args, _, _, a, b = scene(name)
            (entry, values), _ = trace_relaxation(*args)
            self.assertFalse(entry["visibility"]["occlusions"])
            self.assertFalse(any(a + 5 < p["pixel"][0] < b - 5 for p in values))
            if name == "tail":
                self.assertIn("unobserved_tail", entry["visibility"])

    def test_irreversible_raster_loss_is_identified_as_conditional(self):
        # Two different original drawings can generate byte-identical pixels.
        visible = scene("curve")[0]
        missing = scene("missing")[0]
        self.assertTrue(np.array_equal(visible[0], missing[0]))
        first = trace_relaxation(*visible)
        self.assertEqual(first, trace_relaxation(*missing))
        self.assertFalse(first[0][0]["visibility"]["occlusions"][0]["measured"])

    def test_sliver_is_an_interval_and_has_its_own_color(self):
        args, _, _, a, b = scene("sliver")
        (entry, values), _ = trace_relaxation(*args)
        edges = entry["visibility"]["partial_ink"]
        self.assertGreater(len(edges), 8)
        for sample in edges:
            self.assertNotIn("value", sample)
            x, y, z = sample["pixel"]
            self.assertTrue(np.all(args[0][y : z + 1, x] == A))
            self.assertLess(sample["value_bounds"][0], sample["value_bounds"][1])
        self.assertFalse(any(a + 12 < p["pixel"][0] < b - 12 for p in values))
