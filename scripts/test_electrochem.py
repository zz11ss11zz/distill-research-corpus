"""Known ground truth with synthetic scales, occlusions, legends, spectra and false positives."""

from unittest import TestCase
from copy import deepcopy
import cv2
import numpy as np

from chart_axes import fit
from chart_traces import trace_relaxation
from electrochem_axes import ivp_axes, spectral_axes, zoom_axes
from electrochem_panels import bind, sections
from electrochem_legend import legends, ink_masks
from impedance_plots import coordinates, scan, suppress_fit, observed_bands
from ivp_plots import sweep, match_pair, check_maxima, profiles

RED = (234, 30, 20)
BLUE = (18, 75, 227)
BOX = (100, 32, 500, 332)


def paper():
    return np.full((440, 660, 3), 255, np.uint8)


def synthetic_ticks(left, right, xlabels):
    im = paper()
    l, t, r, b = BOX
    cv2.rectangle(im, (l, t), (r, b), (0, 0, 0), 2)
    labels = []
    for x, lab in zip(range(l, r + 1, 100), xlabels):
        cv2.line(im, (x, b), (x, b + 9), (0, 0, 0), 2)
        labels.append((x - 15, x + 15, b + 21, str(lab), 0.99))
    for y, a, d in zip(range(t, b + 1, 75), left, right):
        cv2.line(im, (l - 10, y), (l, y), (0, 0, 0), 2)
        cv2.line(im, (r + 10, y), (r, y), (0, 0, 0), 2)
        labels.extend([(l - 45, l - 12, y, str(a), 0.99), (r + 12, r + 48, y, str(d), 0.99)])
    return im, labels


def scales():
    return {
        "current": dict(fit([(100, 0), (300, 1), (500, 2)], 400, 1), unit="A cm⁻²"),
        "voltage": dict(fit([(32, 1.0), (182, 0.5), (332, 0)], 300, -1), unit="V"),
        "power": dict(fit([(32, 900), (182, 450), (332, 0)], 300, -1), unit="mW cm⁻²"),
    }


class MultiAxis(TestCase):
    def test_reversed_sides(self):
        im, labs = synthetic_ticks([800, 600, 400, 200, 0], [1, 0.75, 0.5, 0.25, 0], [0, 0.5, 1, 1.5, 2])
        names = dict(x=["Current density (A cm-2)"], left=["Power density (mW cm-2)"], right=["Voltage (V)"])
        ax = ivp_axes(im, BOX, labs, names)
        self.assertEqual(ax["voltage"]["side"], "right")
        self.assertEqual(ax["power"]["unit"], "mW cm⁻²")
        self.assertAlmostEqual(ax["power"]["slope"], -8 / 3, places=4)
        q = match_pair(ax, BOX, (200, 112.5, 0.9), (200, 150, 0.95), 9)
        self.assertAlmostEqual(q["check_jV"], 500)
        self.assertAlmostEqual(q["power"], 500)
        self.assertIsNone(match_pair(ax, BOX, (200, 150, 0.9), (200, 112.5, 0.95), 9))
        self.assertIsNone(match_pair(ax, BOX, (200, 112, 0.9), (200, 115, 0.95), 9))
        names["left"] = ["Power (W)"]
        self.assertRaises(ValueError, ivp_axes, im, BOX, labs, names)

    def test_missing_and_crowded(self):
        self.assertIsNone(profiles(np.zeros(80, dtype="uint8"), 8))
        mask = np.zeros(100, "uint8")
        mask[[0, 3, 7, 30, 34, 52, 54]] = 1
        self.assertIsNone(profiles(mask, 9))
        mask[50:] = 0
        self.assertEqual(profiles(mask, 9), ((0, 7), (30, 34)))

    def test_known_pair_with_occluded_range(self):
        mask = np.zeros((301, 401), np.uint8)
        for x in range(20, 370):
            j = x / 200
            v = 0.94 - 0.45 * j
            if 239 <= x <= 273:
                continue
            mask[round(300 * (1 - v)), x] = 1
            mask[round(300 * (1 - v * j / 0.9)), x] = 1
        mask = cv2.dilate(mask, np.ones((3, 3), "uint8"))
        pairs, stats = sweep(mask, 9, BOX, scales())
        self.assertGreater(len(pairs), 20)
        self.assertGreater(stats["unresolved_columns"], 0)
        for p in pairs:
            x = p["voltage_pixel"][0] - 100
            self.assertFalse(241 <= x <= 271)
            self.assertAlmostEqual(p["voltage"], 0.94 - 0.45 * x / 200, delta=0.006)
            self.assertAlmostEqual(p["power"], 1000 * x / 200 * (0.94 - 0.45 * x / 200), delta=5)
        self.assertAlmostEqual(max(p["power"] for p in pairs), 1000 * 0.94**2 / 1.8, delta=6)

    def test_check_respects_sample_and_cell(self):
        q = dict(
            sample="Ox",
            source_sha256="a",
            conditions={"temperature_C": 700, "cell": "N|E|Ox"},
            visible_maximum=dict(value=812.0, bounds=[790.0, 834.0], unit="mW cm⁻²"),
        )
        target = dict(
            kind="PPD",
            id="primary",
            acquisition="pdf_reported",
            sample="Ox",
            source_sha256="a",
            temperature_C=700,
            unit="W cm−2",
            value=0.82,
            conditions={"cell": "N|E|Ox"},
        )
        bad = [
            dict(target, conditions={"cell": "N|T|Ox"}),
            dict(target, sample="Ox2"),
            dict(target, temperature_C=650),
            dict(target, source_sha256="b"),
            dict(target, acquisition="digitized_marker"),
        ]
        check_maxima([q], bad)
        self.assertNotIn("reference_check", q["visible_maximum"])
        check_maxima([q], bad + [target, deepcopy(target)])
        self.assertNotIn("reference_check", q["visible_maximum"])
        check_maxima([q], bad + [target])
        check = q["visible_maximum"]["reference_check"]
        self.assertEqual(check["printed_id"], "primary")
        self.assertTrue(check["overlaps"])
        self.assertEqual(check["value_in_axis_unit"], 820)
        self.assertEqual(q["visible_maximum"]["value"], 812.0)

    def test_two_legends_same_ocr_row(self):
        im = paper()
        for x, color in [(145, BLUE), (320, RED)]:
            cv2.line(im, (x, 75), (x + 46, 75), color, 2)
            cv2.circle(im, (x + 23, 75), 5, color, -1)
        lab = [(143, 445, 75, "— 775°C —— 625°C", 0.92)]
        es = legends(im, BOX, lab, ["Ox"], "ivp")
        self.assertEqual([q["temperature_C"] for q in es], [775, 625])
        self.assertEqual(es[0]["rgb"], list(BLUE))
        cv2.line(im, (320, 75), (366, 75), BLUE, 2)
        cv2.circle(im, (343, 75), 5, BLUE, -1)
        self.assertRaises(ValueError, legends, im, BOX, lab, ["Ox"], "ivp")

    def test_branch_assignment_and_exclusions(self):
        cap = "Fig. 2 Typical I–V–P curves of (a) N|T|Ox configuration and (b) N|E|Ox configuration."
        rows = sections(cap)
        self.assertEqual(len(rows), 2)
        self.assertRaises(ValueError, bind, rows, "ivp", BOX, [], [{}], ["Ox"])
        entries = [dict(temperature_C=630)]
        fig, ctx = bind(rows, "ivp", BOX, [(150, 255, 80, "N|E|Ox", 0.97)], entries, ["Ox"])
        self.assertEqual((fig, ctx["cell"], entries[0]["sample"]), ("Fig. 2b", "N|E|Ox", "Ox"))
        self.assertFalse(sections("Fig. 3 Simulated impedance spectra of a reference."))
        self.assertFalse(sections("Fig. 3 Nyquist data from the literature."))


class Spectra(TestCase):
    def test_negative_points_and_sign(self):
        im, labs = synthetic_ticks([-0.6, -0.4, -0.2, 0, 0.2], [0] * 5, [1, 1.2, 1.4, 1.6, 1.8])
        names = {"left": ["Im Z (Ω cm²)"], "x": ["Re Z (Ω cm²)"]}
        ax = spectral_axes(im, BOX, labs, names, "Nyquist")
        self.assertEqual(ax["y"]["quantity"], "Im Z")
        rows = coordinates(ax, [(224, 107, 0.78, 7), (232, 332, 0.82, 9)], "Nyquist")
        self.assertLess(rows[0]["ordinate"], 0)
        self.assertGreater(rows[1]["ordinate"], 0)
        self.assertNotIn("frequency_Hz", rows[0])
        self.assertNotIn("ASR", rows[0])
        self.assertLess(rows[0]["real_bounds"][0], rows[0]["real"])
        names["left"] = ["-Im Z (Ω)"]
        self.assertRaises(ValueError, spectral_axes, im, BOX, labs, names, "Nyquist")

    def test_bode_log_and_inset_axes(self):
        im, labs = synthetic_ticks([0.8, 0.6, 0.4, 0.2, 0], [0] * 5, [0.1, 1, 10, 100, 1000])
        ax = spectral_axes(
            im, BOX, labs, {"x": ["Frequency (Hz)"], "left": ["-Phase Angle (°)"]}, "Bode_phase"
        )
        pt = coordinates(ax, [(350, 107, 0.92, 7)], "Bode_phase")[0]
        self.assertAlmostEqual(pt["frequency_Hz"], 10**1.5)
        self.assertTrue(np.isclose(np.prod(pt["frequency_bounds_Hz"]), pt["frequency_Hz"] ** 2))
        self.assertEqual(ax["y"]["quantity"], "-phase")
        im2, lab2 = synthetic_ticks([0.06, 0.04, 0.02, 0, -0.02], [0] * 5, [0, 0.01, 0.02, 0.03, 0.04])
        a2 = spectral_axes(im2, BOX, lab2, {"x": ["Re Z (Ω)"], "left": ["-Im Z (Ω)"]}, "Nyquist")
        im3, lab3 = synthetic_ticks([0.006, 0.004, 0.002, 0, -0.002], [0] * 5, [0.08, 0.09, 0.10, 0.11, 0.12])
        zoom = zoom_axes(im3, BOX, lab3, [], a2, None)
        self.assertAlmostEqual(zoom["y"]["slope"] / a2["y"]["slope"], 0.1)
        self.assertEqual(zoom["x"]["unit"], "Ω")
        self.assertRaises(ValueError, zoom_axes, im3, BOX, lab3, lab2, a2, None)
        wrong = lab3 + [(115, 245, 360, "Re Z (mΩ)", 0.99)]
        self.assertRaises(ValueError, zoom_axes, im3, BOX, wrong, [], a2, None)

    def test_fit_lines_rejected_and_markers_located(self):
        im = paper()
        e = dict(rgb=list(RED), glyph_px=[350, 49, 13, 13], text_px=[380, 432, 55])
        cv2.circle(im, (356, 55), 6, RED, -1)
        cv2.line(im, (110, 290), (475, 179), RED, 2)
        self.assertFalse(scan(im, BOX, [e], [])[0])
        truth = [(x, round(257 - 76 * np.sin(np.pi * (x - 130) / 339))) for x in range(130, 470, 20)]
        for pt in truth:
            cv2.circle(im, pt, 6, RED, -1)
        hits = scan(im, BOX, [e], [])[0]
        self.assertEqual(len(hits), len(truth))
        for q, p in zip(hits, truth):
            self.assertLessEqual(np.linalg.norm(np.subtract(q[:2], p)), 1.5)

    def test_small_touching_spheres_do_not_add_reflections(self):
        for d, spacing in [(9, 12), (15, 12), (21, 12)]:
            im = paper()
            entry = dict(rgb=RED, glyph_px=[396 - d // 2, 70 - d // 2, d, d], text_px=[420, 470, 70])

            def sphere(x, y):
                cv2.circle(im, (x, y), d // 2, RED, -1)
                cv2.circle(im, (x - d // 7, y - d // 7), max(1, d // 8), (249, 249, 252), -1)

            sphere(396, 70)
            truth = [
                (x, round(273 - 125 * np.exp(-(((x - 280) / 71) ** 2)))) for x in range(120, 474, spacing)
            ]
            cv2.polylines(im, [np.array(truth, "int32")], False, RED, 2)
            self.assertFalse(scan(im, BOX, [entry], [])[0])
            for pt in truth:
                sphere(*pt)
            hits = scan(im, BOX, [entry], [])[0]
            self.assertGreater(len(hits), 0.8 * len(truth))
            remaining = set(truth)
            for x, y, _, _ in hits:
                self.assertTrue(remaining)
                dist, pt = min((np.hypot(x - a, y - b), (a, b)) for a, b in remaining)
                self.assertLessEqual(dist, 0.25 * d)
                remaining.remove(pt)

    def test_collocated_zoom_fit(self):
        one = [(x, 52, 0.86, 7) for x in range(30, 85, 9)]
        two = [(x + 1, 51, 0.55, 5) for x, _, _, _ in one]
        self.assertEqual(suppress_fit([one, two], False), [0])
        self.assertEqual(suppress_fit([one, one], False), [])
        self.assertEqual(suppress_fit([one, two], True), [0, 1])

    def test_only_bounds_across_an_overlaid_marker_band(self):
        im = paper()
        mask = np.zeros((301, 401), dtype="uint8")
        mask[91:98, 10:150] = 1
        mask[103:110, 10:150] = 1
        im[130:135, 110:250] = (82, 82, 82)
        a = {"x": scales()["current"], "y": scales()["voltage"]}
        bands = observed_bands(im, BOX, mask, 20, a)
        self.assertGreater(len(bands), 8)
        for p in bands:
            self.assertNotIn("ordinate", p)
            self.assertLess(p["ordinate_bounds"][0], 2 / 3)
            self.assertGreater(p["ordinate_bounds"][1], 2 / 3)
        self.assertFalse(observed_bands(paper(), BOX, mask, 20, a))
        mask[103:] = 0
        self.assertFalse(observed_bands(im, BOX, mask, 20, a))

    def test_unknown_magnitude_prefix_is_not_ohms(self):
        im, labels = synthetic_ticks([0.2, 0.1, 0, -0.1, -0.2], [0] * 5, [1, 2, 3, 4, 5])
        for prefix in ("k", "m", "µ"):
            names = {"left": [f"-Im Z ({prefix}Ω cm²)"], "x": [f"Re Z ({prefix}Ω cm²)"]}
            self.assertRaises(ValueError, spectral_axes, im, BOX, labels, names, "Nyquist")
        names = {"left": ["Im Z (Ω cm²)"], "x": ["Re Z (Ω cm²)"]}
        axis = spectral_axes(im, BOX, labels, names, "Nyquist")["y"]
        self.assertEqual(axis["quantity"], "Im Z")
        self.assertLess(axis["slope"], 0)


class Occlusion(TestCase):
    def test_identical_band_has_no_inferred_center(self):
        im = paper()
        es = [
            dict(rgb=c, glyph_px=[345, 301 + 15 * i, 26, 3], text_px=[380, 400, 301 + 15 * i])
            for i, c in enumerate((RED, BLUE))
        ]
        red = np.array([[100, 262], [225, 158], [342, 158], [493, 110]])
        blue = np.array([[100, 66], [225, 158], [342, 158], [493, 247]])
        for chain, c in ((red, RED), (blue, BLUE)):
            cv2.polylines(im, [chain.astype("int32")], False, c, 3)
        ax = {"x": scales()["current"], "y": scales()["voltage"]}
        (e, rows), _ = trace_relaxation(im, BOX, ax, es)
        self.assertGreater(e["overlap_audit"]["reappeared"], 3)
        self.assertFalse(any(230 < q["pixel"][0] < 335 for q in rows))
        self.assertTrue(next(q for q in rows if q["pixel"][0] > 335)["break_before"])
        for p in rows:
            x, a, b = p["pixel"]
            self.assertTrue(np.all(im[a : b + 1, x] == RED))

    def test_unrelated_fragment_and_shared_color(self):
        im = paper()
        es = [
            dict(rgb=c, glyph_px=[345, 301 + 15 * i, 26, 3], text_px=[380, 400, 301 + 15 * i])
            for i, c in enumerate((RED, BLUE))
        ]
        cv2.line(im, (100, 290), (255, 158), RED, 3)
        cv2.line(im, (305, 118), (455, 62), RED, 3)
        cv2.line(im, (100, 55), (450, 145), BLUE, 3)
        rows = trace_relaxation(im, BOX, {"x": scales()["current"], "y": scales()["voltage"]}, es)[0][1]
        self.assertLess(max(q["pixel"][0] for q in rows), 260)
        masks = ink_masks(im, BOX, [es[0], es[0]])
        self.assertFalse(any(mask.any() for mask in masks))
