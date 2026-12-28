"""Synthetic regression fixtures for local supporting evidence. No reader or web calls."""

from unittest import TestCase
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
from zipfile import ZipFile

import numpy as np
import cv2
from axis_markers import calibrate, markers, measure, separate, number, traces
from marker_panels import reconcile_panels
from sofc_si import parse_table, identify, extract_support, xps_rows
from unified_extraction import infer_samples
from discover_properties import include_printed

TITLE = "Oxygen transport in a set of refractory oxides in simulated gas feeds"
DOC = dict(sha256="ab", bibliographic_metadata={"pdf_metadata": {"title": TITLE}})
SAMPLES = {"OXA": {"formula": "LaFeO3"}, "OXB": {"formula": "LaNiO3"}}
LOC = dict(source_sha256="ab", supplement_sha256="cd", locator="Table S4", acquisition="author_table")


class SupplementTests(TestCase):
    def test_identity(self):
        self.assertEqual(identify("Supporting information\n" + TITLE, [DOC]), "ab")
        self.assertIsNone(identify(TITLE, [DOC, dict(DOC, sha256="ef")]))
        self.assertIsNone(identify("OXA_data/" + TITLE[:18], [DOC]))

    def test_group_formulas(self):
        text = "(LaSrCa)1/3FeO3-δ (OXA) and LaNiO3+δ (OXB)"
        m, _ = infer_samples([dict(sha256="ab", pages=[dict(text=text)])], [])
        self.assertEqual(m["ab"]["OXA"]["formula"], "(LaSrCa)1/3FeO3")
        self.assertIn("OXB", m["ab"])

    def test_variable_requires_parameter(self):
        formula = "La1-xSrxFeO3-δ"
        record = dict(sample=formula + " (x = 0.17, LS17)", source_sha256="ab")
        for val, expected in [("0.17", True), ("0.13", False)]:
            doc = dict(sha256="ab", pages=[dict(text=formula + " (x = 0, " + val + ") and LS17")])
            m, _ = infer_samples([doc], [record])
            self.assertEqual("LS17" in m["ab"], expected)

    def test_refinement(self):
        header = "Crystallographic parameters OXA from XRD Rietveld refinement\n"
        data = list(parse_table(header + "a = b = 3.909 (1) Å, c = 8.4190(3) Å", LOC, SAMPLES))
        self.assertEqual(
            [(p["kind"], p["value"]) for p in data], [("lattice_a", 3.909), ("lattice_c", 8.419)]
        )
        self.assertEqual(data[0]["conditions"]["equal_axes"], ["a", "b"])
        self.assertEqual(data[1]["conditions"]["uncertainty_digits"], "(3)")
        for unsafe in ["predicted", "DFT", "OXB", "literature", "calculated"]:
            self.assertFalse(list(parse_table(header + unsafe + " a = 4.5 Å", LOC, SAMPLES)))
        cols = "a = 4.23 Å a = 5.34 Å"
        self.assertFalse(list(parse_table(header + cols, LOC, SAMPLES)))
        data = list(parse_table(header + "Major phase Minor phase " + cols, LOC, SAMPLES))
        self.assertEqual([r["value"] for r in data], [4.23])

    def test_word_title_and_neighbor(self):
        def para(text):
            return "<p><r><t>" + text + "</t></r></p>"

        cap = "Table S7. Crystal structure of OXA by Rietveld refinement"
        with TemporaryDirectory() as tmp:
            f = Path(tmp) / "file.docx"
            with ZipFile(f, "w") as z:
                z.writestr(
                    "word/document.xml",
                    '<document xmlns="urn:test:word"><body>'
                    + para(TITLE)
                    + para(cap)
                    + "<tbl><tr><tc>"
                    + para("site")
                    + "</tc></tr></tbl>"
                    + para("Space group: Pm-3m, a = b = c = 3.9912 Å")
                    + "</body></document>",
                )
            sha = hashlib.sha256(f.read_bytes()).hexdigest()
            archive = dict(entries=[dict(sha256=sha, role="supplement", status="staged", path=f.name)])
            for docs, num in [([DOC], 1), ([DOC, DOC], 0)]:
                out = extract_support(f.parent, archive, docs, {"ab": SAMPLES})
                self.assertEqual(len(out["points"]), num)
                if num:
                    p = out["points"][0]
                    self.assertEqual((p["value"], p["supplement_sha256"]), (3.9912, sha))
                    self.assertIn("Table S7", p["locator"])

    def test_own_work_only(self):
        data = "Deterioration rate (Ω cm2 min-1) at 550 °C\nLaFeO3 ~ 0.012 This work\nLaNiO3 0.9 [3]"
        rows = list(parse_table(data, LOC, SAMPLES))
        self.assertEqual([(r["sample"], r["value"]) for r in rows], [("OXA", 0.012)])
        self.assertFalse(list(parse_table(data.replace("This work", "[2]"), LOC, SAMPLES)))

    def test_oxygen_table(self):
        t = "Sample Oxygen non-stoichiometry Average valence of B-site\nOXA 0.22 3.10\nOXB 0.31 3.42\nOTHER 0.23 3.36"
        rows = list(parse_table(t, LOC, SAMPLES))
        self.assertEqual([p["value"] for p in rows], [0.22, 3.1, 0.31, 3.42])
        self.assertFalse(list(parse_table("predicted " + t, LOC, SAMPLES)))
        self.assertFalse(list(parse_table(t.replace("Average", "Other"), LOC, SAMPLES)))

    def test_fits_not_measurements(self):
        head = ["Sample", "Peak area percentage / %", "Binding energy / eV"]
        table = [head, ["OXA", "cation", "90.50", "712.51"], ["", "anion", "9.50", "530.15"]]
        rows = xps_rows(table, SAMPLES)
        self.assertEqual(rows[1]["sample"], "OXA")
        self.assertEqual(rows[1]["binding_energy_eV"], "530.15")
        self.assertFalse(xps_rows([head, table[2]], SAMPLES))

    def test_equality_links(self):
        p = dict(
            LOC,
            kind="lattice_a",
            acquisition="author_refinement",
            sample="OXA",
            unit="Å",
            temperature_C=None,
            value=3.9,
            conditions={"equal_axes": ["a", "b"]},
        )
        strict = [
            dict(
                LOC,
                observation_id=a,
                quantity="lattice_parameter_" + a,
                original_candidate=True,
                sample="OXA",
                value=3.9,
                unit="Å",
                conditions={},
                result_kind="scalar",
                page=2,
            )
            for a in "abc"
        ]
        hits = []
        include_printed(strict, [p], hits.append)
        self.assertEqual(p["observation_ids"], ["a", "b"])
        self.assertEqual([v["kind"] for v in hits], ["lattice_c"])


class MarkerTests(TestCase):
    def test_calibration(self):
        self.assertAlmostEqual(number("2.4×10−4"), 0.00024)
        self.assertIsNone(number("12abc"))
        labels = [(1, "1.2×10−4", 0.96), (51, "6.0x10-5", 0.9), (101, "0.0", 0.98)]
        axis = calibrate(labels, [1, 51, 101], 1, 101, False)
        self.assertAlmostEqual(axis["slope"], -0.0000012)
        self.assertRaises(ValueError, calibrate, labels[:-1], [1, 51, 101], 1, 101, False)
        self.assertRaises(ValueError, calibrate, labels + [(51, "0.5", 0.9)], [1, 51, 101], 1, 101, False)

    def test_line_not_a_marker(self):
        im = np.zeros((210, 460), np.uint8)
        cv2.line(im, (12, 110), (435, 72), 1, 2)
        self.assertRaises(ValueError, markers, im, {}, False)
        for x in range(30, 430, 50):
            cv2.circle(im, (x, round(110 - (x - 12) * 0.09)), 7, 1, -1)
        pts, _ = markers(im, {}, False)
        self.assertEqual(len(pts), 8)
        self.assertAlmostEqual(pts[2][0], 130, delta=1)

    def test_dual_pairs_and_axis_direction(self):
        pairs = [(x, y, area) for x in (10, 50, 90) for y, area in [(20, 140), (50, 230)]]
        self.assertEqual(len(separate(pairs, 12)[1]), 3)
        self.assertRaises(ValueError, separate, pairs[:-1], 12)
        self.assertRaises(ValueError, separate, [(x, y, 150) for x, y, _ in pairs], 12)
        axis = dict(
            x=dict(slope=0.001, intercept=0.9, residual_px=0.2),
            temperature_scale="1000/K",
            right=dict(slope=-0.00001, intercept=0.005, residual_px=0.3),
        )
        p = measure((0, 0, 300, 220), axis, dict(axis="right", marker_diameter_px=12), (100, 80, 150))
        self.assertEqual(p["temperature_C"], 726.85)
        self.assertAlmostEqual(p["value"], 0.0042)
        self.assertGreater(p["reading_uncertainty"], 0)

    def test_no_legend_no_mixed_series(self):
        im = np.full((240, 480, 3), 255, np.uint8)
        self.assertRaises(ValueError, traces, im, (0, 0, 479, 239), {}, [], ["OXA", "OXB"])

    def test_same_value_is_not_provenance(self):
        q = dict(
            source_sha256="ab",
            sample="OXA",
            kind="conductivity",
            temperature_C=700,
            unit="S/cm",
            conditions={},
            value=890,
            id="A",
            acquisition="pdf_reported",
        )
        p = dict(q, acquisition="digitized_marker", temperature_uncertainty_C=2, reading_uncertainty=5)
        for extra, n, conflicts in [
            ({}, 1, 0),
            ({"value": 910}, 2, 1),
            ({"supplement_sha256": "cd"}, 2, 0),
        ]:
            out = dict(points=[q.copy()], conflicts=[], pending=[], plot_evidence=[])
            reconcile_panels(out, [dict(points=[dict(p, **extra)])], {"ab": SAMPLES})
            self.assertEqual((len(out["points"]), len(out["conflicts"])), (n, conflicts))
            self.assertEqual(out["points"][0]["value"], 890)
