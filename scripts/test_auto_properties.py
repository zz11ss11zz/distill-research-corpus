"""Synthetic regressions. No papers or external services required."""

import unittest
from importlib.util import find_spec
from openpyxl import Workbook
from sofc_property_tables import composition, registry, sheet_data, panel_temperature

SAMPLES = {"a": {"BXA": {"formula": "LaFe0.6Co0.4O3"}}, "b": {"YAX": {"formula": "SrCoO3"}}}
ENTRY = {"member": "source.xlsx", "sha256": "zz"}


class TestSources(unittest.TestCase):
    def test_formula_identity(self):
        self.assertEqual(composition("LaFe0.6Co0.4O3−δ"), composition("LaCo0.40Fe0.60O3-δ"))
        self.assertNotEqual(composition("LaFe0.6Co0.4O3"), composition("LaCo0.6Fe0.4O3"))
        self.assertIsNone(composition("BaCo07Fe0.3O3"))
        self.assertFalse(registry({"a": {"A": {"formula": "LaFeO3"}, "B": {"formula": "FeLaO3"}}}))

    def test_local_temperature(self):
        s = "Fig. 9 | a Other measurement at 720 °C. d, e The measured data at 523 °C. f Comparison at 323 °C."
        self.assertEqual(panel_temperature(s, "e"), 523)
        self.assertIsNone(panel_temperature(s, "b"))
        self.assertIsNone(panel_temperature("b Data at 601 °C and at 500 °C.", "b"))

    def test_prediction_next_to_experiment(self):
        book = Workbook()
        ws = book.active
        ws.title = "Fig_9e"
        ws.append(["BXA"])
        ws.append(["T (K)", "Predicted oxygen vacancy (δP)", "Measured oxygen vacancy (δM)", "SD"])
        ws.append([783.15, 0.374, 0.225, 0.001])
        ws.append([783.15, 0.374, "=A5/10", 0.02])
        pages = [dict(page=4, text="Fig. 9 | (e) BXA measured oxygen vacancy versus predicted value.")]
        issues = []
        data = sheet_data(ws, ENTRY, [dict(sha256="a", pages=pages)], SAMPLES, registry(SAMPLES), issues)
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["value"], 0.225)
        self.assertEqual(data[0]["temperature_C"], 510)
        self.assertEqual(data[0]["error_cell"], "D3")
        self.assertEqual(issues[0]["cell"], "C4")
        book.close()

    def test_second_paper_and_subpanel(self):
        book = Workbook()
        ws = book.active
        ws.title = "Fig_7d"
        ws.append(["Formula", "Measured oxygen vacancy (δM)", "Errors", "ASPR (Ω cm2)"])
        ws.append(["LaCo0.4Fe0.6O3-δ", 0.19, 0.003, 0.52])
        ws.append(["LaCo0.6Fe0.4O3-δ", 0.63, 0.003, 0.04])
        docs = [
            dict(
                sha256="b",
                pages=[
                    dict(
                        page=2,
                        text="Fig. 7 | a Test at 328 °C. d Measurements at 567 °C for (d) measured oxygen vacancy.",
                    )
                ],
            )
        ]
        data = sheet_data(ws, ENTRY, docs, SAMPLES, registry(SAMPLES), [])
        self.assertEqual(
            [(p["sample"], p["temperature_C"], p["kind"]) for p in data],
            [("BXA", 567, "delta"), ("BXA", 567, "ASR")],
        )
        self.assertEqual(data[0]["source_sha256"], "b")
        self.assertFalse(sheet_data(ws, ENTRY, docs + docs, SAMPLES, registry(SAMPLES), []))
        book.close()


@unittest.skipUnless(find_spec("rapidocr_onnxruntime"), "optional vision dependencies")
class TestRecovery(unittest.TestCase):
    def test_colored_arrows_are_not_data(self):
        import numpy as np
        from sofc_property_plots import direction

        mask = np.zeros((80, 400), bool)
        mask[20:22, 75:115] = True
        self.assertIsNone(direction(mask))
        mask[17:25, 100:112] = True
        self.assertEqual(direction(mask)[0], "kchem")
        self.assertEqual(direction(mask[:, ::-1])[0], "Dchem")

    def test_author_vs_literature_table(self):
        from sofc_property_tables import original_lattice_rows

        text = "Table S8 Lattice parameter (Å) References LaFe0.6Co0.4O3 3.912(3) Reference 8 LaCo0.4Fe0.6O3 3.888(1) This work"
        rows = list(original_lattice_rows(text, "b", SAMPLES, registry(SAMPLES)))
        self.assertEqual([row[1] for row in rows], ["3.888"])

    def test_right_axis(self):
        from sofc_property_plots import log_ticks
        import numpy as np

        im = np.full((350, 400, 3), 255, dtype="uint8")
        rows = [
            ("y", (j, k), s, 1) for j, s in [(50, "1E-2"), (150, "1E-3"), (250, "1E-4")] for k in [0, 1]
        ]
        b = (50, 50, 350, 250)
        self.assertEqual(len(log_ticks(im, b, dict(base=[], extra=rows), True)[1]), 3)
        rows[-1] = ("y", (250, 1), "1E-5", 1)
        with self.assertRaises(ValueError):
            log_ticks(im, b, dict(base=[], extra=rows), True)

    def test_overlapping_symbol_edges(self):
        from sofc_property_plots import edge_readings
        import numpy as np

        p = dict(
            panel_px=[0, 0, 120, 100],
            x_ticks=[[0, 300], [120, 500]],
            x_scale="C",
            y_axis=dict(ticks=[[0, 8], [100, 1]], scale="linear"),
            page=1,
            figure="Fig. 4",
        )
        tr = dict(
            basis="half-width",
            symbol_px=[20, 30, 10, 10],
            tolerance=100,
            x_radius_px=5,
            reading_radius_px=5,
            legend="BXA",
        )
        img = np.full((100, 120, 3), 255, dtype="uint8")
        img[41:51, 22:32] = 0
        img[41:46, 24:30] = [250, 30, 0]
        points, issues = edge_readings(img, p, tr, [])
        self.assertEqual(len(points), 1)
        self.assertEqual(points[0]["pixel"]["x_px"], 26.5)
        img[41:46, 22:30] = [250, 30, 0]
        self.assertEqual(len(edge_readings(img, p, tr, [])[0]), 0)

    def test_condition_separation(self):
        from discover_properties import comparable, audit_conflicts, method_anchors

        q = dict(
            property="oxygen_surface_exchange_coefficient",
            quantity="oxygen_surface_exchange_coefficient",
            unit="cm/s",
            result_kind="scalar",
            conditions=dict(temperature_C=525, quantity_basis="kchem", method="ECR", pO2_initial_atm=0.2),
        )
        p = dict(
            kind="kchem",
            temperature_C=524.8,
            temperature_uncertainty_C=0.5,
            conditions=dict(method="ECR", pO2_initial_atm=0.1),
            unit="cm/s",
            source_sha256="a",
            sample="BXA",
            value=0.02,
            id="1",
        )
        self.assertFalse(comparable(q, p))
        q["conditions"]["pO2_initial_atm"] = 0.1
        self.assertTrue(comparable(q, p))
        self.assertFalse(comparable(dict(q, unit="cm²/s"), p))
        alt = dict(p, value=0.04, id="2")
        self.assertTrue(list(audit_conflicts([p, alt])))
        self.assertFalse(list(audit_conflicts([p, dict(alt, source_sha256="b")])))
        self.assertFalse(list(audit_conflicts([p, dict(alt, conditions=dict(pO2_initial_atm=0.5))])))
        doc = dict(
            sha256="s",
            pages=[dict(page=1, text="oxygen partial pressure, for example, from 0.1 to 0.3 atm")],
        )
        self.assertFalse(method_anchors([doc]))
