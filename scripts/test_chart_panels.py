"""Synthetic calibration, source identity and overlap regression checks."""

from unittest import TestCase
from copy import deepcopy

import cv2
import numpy as np

from chart_axes import axis_number, fit, interval
from chart_traces import legend_entries, trace_relaxation, template_peaks, mark_values
from voltage_traces import stack_rows, visible_voltage
from sofc_chart_panels import sections_for, select_section, reconcile, same_asr, _gas_state

RED = (240, 0, 0)
BLUE = (0, 30, 230)
CELL = "OxA|Y|OxA"


def blank():
    return np.full((250, 470, 3), 255, np.uint8)


class AxesTests(TestCase):
    def test_log_and_asymmetric_bounds(self):
        a = fit([(40, 1), (140, 0.1), (240, 0.01), (120, 9)], 250, -1, ("linear", "log10"))
        self.assertEqual(a["scale"], "log10")
        v, (lo, hi) = interval(a, 140, 5)
        self.assertAlmostEqual(v, 0.1)
        self.assertAlmostEqual(lo * hi, v * v)
        self.assertGreater(hi - v, v - lo)

    def test_negative_and_conflicting_scales(self):
        a = fit([(0, 0.3), (50, 0.1), (100, -0.1)], 100, -1, ("linear", "log10"))
        self.assertEqual(a["scale"], "linear")
        self.assertAlmostEqual(interval(a, 50, 1)[0], 0.1)
        self.assertRaises(ValueError, fit, [(2, 1), (3, 2)], 100, 1)
        self.assertRaises(ValueError, fit, [(0, 1), (10, 2), (20, 3)], 100, 1)
        self.assertRaises(ValueError, fit, [(0, 1), (50, 2), (50, 4), (100, 3), (100, 7)], 100, 1)
        self.assertIsNone(axis_number("001"))
        self.assertEqual(axis_number("(d)10 -"), 10)

    def test_reciprocal(self):
        a = fit([(0, 0.9), (100, 1.0), (200, 1.1)], 200, 1)
        a["scale"] = "inverse_K"
        v, (lo, hi) = interval(a, 100, 3)
        self.assertAlmostEqual(v, 726.85)
        self.assertLess(lo, v)
        self.assertGreater(hi, v)


class TraceTests(TestCase):
    def test_crossing_preserves_gap(self):
        im = blank()
        cv2.line(im, (0, 170), (464, 35), RED, 3)
        cv2.line(im, (0, 35), (464, 170), BLUE, 3)
        entries = [
            dict(rgb=color, glyph_px=[355, 210 + i * 16, 25, 3], text_px=[389, 425, 210 + i * 16])
            for i, color in enumerate([RED, BLUE])
        ]
        axes = {
            "x": fit([(0, 0), (200, 200), (400, 400)], 460, 1),
            "y": fit([(0, 1), (100, 0.5), (200, 0)], 245, -1),
        }
        traces = trace_relaxation(im, (0, 0, 469, 249), axes, entries)
        self.assertEqual(len(traces), 2)
        red = traces[0][1]
        self.assertGreater(red[-1]["time_s"], 440)
        self.assertFalse(any(230 <= p["pixel"][0] <= 234 for p in red))
        self.assertTrue(next(p for p in red if p["pixel"][0] > 234)["break_before"])
        self.assertTrue(any(p.get("support") == "reappeared" for p in red))
        self.assertTrue(any(230 <= p["pixel"][0] <= 234 for p in traces[1][1]))
        for entry, points in traces:
            for p in points:
                x, y0, y1 = p["pixel"]
                self.assertTrue(np.all(im[y0 : y1 + 1, x] == entry["rgb"]))
                self.assertNotIn("observation_id", p)

    def test_multiple_columns_and_citations(self):
        im = blank()
        for x, y in [(220, 210), (100, 45), (190, 55), (280, 65), (370, 75)]:
            cv2.circle(im, (x, y), 6, RED, -1)
        cv2.circle(im, (30, 210), 6, BLUE, -1)
        labels = [(45, 101, 210, "OxB[4]", 0.99), (240, 320, 210, "This work", 0.97)]
        box = (0, 0, 469, 249)
        entries = legend_entries(im, box, labels, ["OxA", "OxB"], "arrhenius", "OxA")
        self.assertEqual([e["sample"] for e in entries], ["OxA"])
        hits = template_peaks(im, box, entries[0], 0.67)
        self.assertEqual([(x, y) for x, y, q in hits], [(100, 45), (190, 55), (280, 65), (370, 75)])
        self.assertFalse(legend_entries(im, box, labels, ["OxA", "OxB"], "arrhenius", None))
        cv2.circle(im, (30, 210), 6, RED, -1)
        self.assertRaises(
            ValueError,
            legend_entries,
            im,
            box,
            [(45, 107, 210, "OxB", 0.95), labels[1]],
            ["OxA", "OxB"],
            "arrhenius",
            "OxA",
        )

    def test_no_marker_from_fitted_line(self):
        im = blank()
        cv2.line(im, (8, 125), (452, 30), RED, 2)
        cv2.circle(im, (220, 210), 7, RED, -1)
        entry = dict(rgb=RED, glyph_px=[213, 203, 15, 15], text_px=[240, 320, 210])
        self.assertEqual(template_peaks(im, (0, 0, 469, 249), entry, 0.67), [])
        self.assertRaises(ValueError, mark_values, im, (0, 0, 469, 249), {}, [entry], "OxA", "arrhenius")

    def test_switch_windows(self):
        ctx = dict(switches_px=[130, 260])
        trace = dict(
            trace={"diameter_px": 10}, points=[dict(pixel={"x_px": x}) for x in (30, 129, 170, 258, 310)]
        )
        _gas_state(ctx, "tested in air, 5 vol % CO2, and air", [trace])
        self.assertEqual(
            [p["gas_phase"] for p in trace["points"]],
            ["initial_air", "switch_window", "5 vol % CO2", "switch_window", "return_to_air"],
        )

    def test_only_aligned_rows_share_axes(self):
        a, b = (10, 20, 300, 120), (10, 130, 300, 230)
        self.assertEqual(stack_rows(a, [a, b]), [a, b])
        for off in [(16, 130, 300, 230), (10, 240, 300, 340), (10, 128, 300, 200)]:
            self.assertEqual(stack_rows(a, [a, off]), [a])

    def test_single_voltage_only(self):
        im = blank()
        cv2.line(im, (0, 60), (469, 90), BLUE, 4)
        axes = {
            "x": fit([(0, 0), (200, 5), (400, 10)], 460, 1),
            "y": fit([(0, 1), (100, 0.5), (200, 0)], 245, -1),
        }
        rgb, vals = visible_voltage(im, (0, 0, 469, 249), axes)
        self.assertEqual(rgb, list(BLUE))
        self.assertAlmostEqual(vals[0]["value"], 0.7, delta=0.01)
        cv2.line(im, (0, 110), (469, 130), RED, 4)
        self.assertRaises(ValueError, visible_voltage, im, (0, 0, 469, 249), axes)

    def test_panel_selection(self):
        text = "Fig. 8. Cell comparison. a) ASR in SOFCs. b) ASR in PCFCs."
        options = sections_for(text, "arrhenius")
        box = (0, 0, 450, 225)
        self.assertRaises(ValueError, select_section, options, "arrhenius", [], blank(), box)
        picked, ctx = select_section(options, "arrhenius", [(30, 77, 43, "PCFC", 0.9)], blank(), box)
        self.assertEqual(picked["figure"], "Fig. 8b")
        self.assertFalse(sections_for("Fig. 1. (a) ECR fitted model (b) Unrelated.", "ecr"))
        self.assertFalse(sections_for("Fig. 2. Predicted ASR.", "arrhenius"))


class LinkTests(TestCase):
    def setUp(self):
        self.q = dict(
            id="p",
            kind="ASR",
            sample="OxA",
            source_sha256="aa",
            temperature_C=650,
            unit="Ω cm²",
            acquisition="pdf_reported",
            value=0.098,
            conditions=dict(cell=CELL),
        )
        self.p = dict(value=0.1, temperature_bounds_C=[646, 655], value_bounds=[0.09, 0.11])
        self.s = dict(
            source_sha256="aa",
            sample="OxA",
            frame_px=[0, 0, 1, 1],
            bitmap_index=2,
            page=6,
            figure="Fig. 4a",
            points=[self.p],
            conditions=dict(cell_mode="PCFC", electrolyte="Y"),
        )

    def test_protocol(self):
        self.assertTrue(same_asr(self.s, self.p, self.q))
        for change in [
            dict(source_sha256="bb"),
            dict(temperature_C=640),
            dict(sample="OxB"),
            dict(unit="Ω"),
            dict(conditions=dict(cell="OxA|Y2|OxA")),
            dict(conditions=dict(cell=CELL, elapsed_h=60)),
        ]:
            self.assertFalse(same_asr(self.s, self.p, {**self.q, **change}))

    def test_conflict_and_nonunique(self):
        for rows, conf, pending in [
            ([self.q], 0, 0),
            ([dict(self.q, value=0.15)], 1, 0),
            ([self.q, dict(self.q, id="other")], 0, 1),
        ]:
            m = dict(points=deepcopy(rows), pending=[], conflicts=[])
            data = dict(arrhenius=[deepcopy(self.s)], issues=[])
            reconcile(data, m, {})
            self.assertEqual(
                (len(m["points"]), len(m["conflicts"]), len(m["pending"])), (len(rows), conf, pending)
            )
            self.assertEqual("linked_point_id" in data["arrhenius"][0]["points"][0], not (conf or pending))
            self.assertEqual(m["points"][0]["value"], rows[0]["value"])
