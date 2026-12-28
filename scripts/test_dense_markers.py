"""Regression cases on generated native-pixel charts with known marker centers."""

from unittest import TestCase
import math
import cv2
import numpy as np

from dense_markers import split_peaks
from impedance_plots import scan


def panel(d, gloss=True, shape=(560, 870, 3)):
    im = np.full(shape, 255, "uint8")
    color = (19, 82, 232)
    h, w = shape[:2]
    rgb = list(color)
    box = 6, 6, w - 7, h - 7
    x, y = w - 135, 51
    legend = dict(rgb=rgb, glyph_px=[x - d // 2, y - d // 2, d, d], text_px=[x + 36, w - 8, y])

    def disk(x, y):
        cv2.circle(im, (x, y), d // 2, color, -1)
        if gloss:
            cv2.circle(im, (x - d // 7, y - d // 7), max(1, d // 8), (249, 249, 252), -1)

    disk(x, y)
    return im, box, legend, disk


class DenseSymbols(TestCase):
    def test_tightly_spaced_native_markers(self):
        im, box, e, disk = panel(21)
        truth = [
            (round(417 + 300 * math.cos(t)), round(366 - 192 * math.sin(t)))
            for t in np.linspace(0.14, 3.01, 62)
        ]
        cv2.polylines(im, [np.array(truth, "int32")], False, e["rgb"], 2)
        for p in truth:
            disk(*p)
        proof = []
        hits = scan(im, box, [e], [], evidence=proof)[0]
        self.assertEqual(len(hits), len(truth))
        left = set(truth)
        for x, y, quality, d in sorted(hits, key=lambda a: -a[2]):
            close = min(left, key=lambda z: math.dist((x, y), z))
            self.assertLessEqual(math.dist((x, y), close), 0.25 * d)
            left.remove(close)
        self.assertTrue(any(v["method"] == "resolved_outer_rim" for v in proof[0].values()))

    def test_different_widths_of_plain_arcs(self):
        for d, ratio in ((7, 0.45), (9, 0.55), (11, 0.73), (15, 0.8), (21, 0.86), (29, 0.88), (37, 0.95)):
            for gloss in (True, False):
                with self.subTest(d=d, ratio=ratio, gloss=gloss):
                    im, box, e, _ = panel(d, gloss, (350, 520, 3))
                    a = np.linspace(0.12, 3, 600)
                    arc = np.rint(np.c_[243 + 182 * np.cos(a), 295 - 160 * np.sin(a)]).astype("int32")
                    cv2.polylines(im, [arc], False, e["rgb"], max(1, round(d * ratio)), cv2.LINE_AA)
                    self.assertFalse(scan(im, box, [e], [])[0])

    def test_dense_disks_across_gray_overlay(self):
        im, box, e, disk = panel(23, False)
        coords = [(x, round(375 - 174 * math.sin(0.0043 * (x - 58)))) for x in range(78, 762, 15)]
        for p in coords:
            disk(*p)
        cv2.polylines(im, [np.array(coords, "int32")], False, (104, 104, 104), 6)
        hits = scan(im, box, [e], [])[0]
        self.assertGreater(len(hits), 0.85 * len(coords))
        remaining = set(coords)
        for x, y, _, _ in hits:
            close = min(remaining, key=lambda z: math.dist((x, y), z))
            self.assertLessEqual(math.dist((x, y), close), 3.0)
            remaining.remove(close)

    def test_two_lobes_need_a_saddle_in_the_series_color(self):
        light = np.zeros((40, 40), np.float32)
        mask = np.ones((40, 40), np.uint8)
        light[12, 13] = light[12, 15] = 191
        peaks = [
            (x + 1, 13, 0.95, dict(contrast=105, supported_angles=44, highlight_px=[x, 12])) for x in (13, 15)
        ]

        def solve():
            moves = {}
            out = list(split_peaks(light, mask, peaks, [(15, 12, 0.8, 6)], {0: 0}, {0}, 6, moves))
            return out, moves

        hits, moves = solve()
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0][-1]["saddle_px"], [14, 12])
        self.assertEqual(moves[0][-1]["previous_pixel"], [15, 12])
        mask[12, 14] = 0
        self.assertEqual(solve(), ([], {}))
        mask[12, 14] = 1
        light[12, 14] = 165
        self.assertEqual(solve(), ([], {}))

    def test_mixed_scale_or_neighboring_annotations_cannot_seed_a_series(self):
        im, box, e, _ = panel(11)
        for u, v in ((75, 259), (376, 312), (581, 200)):
            cv2.rectangle(im, (u, v), (u + 64, v + 47), e["rgb"], 2)
            cv2.arrowedLine(im, (u + 72, v + 60), (u + 128, v - 80), e["rgb"], 2)
        self.assertFalse(scan(im, box, [e], [])[0])
