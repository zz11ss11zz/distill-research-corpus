"""Synthetic regressions for the local archive adapter."""

from hashlib import sha256
from importlib.util import find_spec
import json
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from discover_asr import check_batch, compatible
from run_sofc_archive import stage
from sofc_asr_sources import sample_index, table_series
from sofc_asr_text import printed_pairs

LABELS = {"OXA": dict(formula="LaFeO3"), "OXB": dict(formula="LaNiO3")}
TEXT = "LaFeO3 (OXA) and LaNiO3 (OXB)."


class TestArchive(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "input.zip"
        self.out = self.root / "run"

    def test_hash_dedup_and_guard(self):
        with ZipFile(self.src, "w") as z:
            z.writestr("LaFeO3.pdf", b"paper")
            z.writestr("LaNiO3.pdf", b"paper")
            z.writestr("si/extra.pdf", b"never in reader input")
            z.writestr("si/data.zip", b"unexecuted")
        self.assertEqual(stage(self.src, self.out), 1)
        entries = json.loads((self.out / "archive.json").read_text())["entries"]
        self.assertEqual(
            [e["status"] for e in entries], ["staged", "alias", "staged", "inventory_only"]
        )
        self.assertTrue(entries[2]["path"].endswith(".pdf.bin"))
        self.assertEqual(json.loads((self.out/"papers.json").read_text()), [entries[0]["path"]])
        docs = [dict(sha256=entries[0]["sha256"], pages=[dict(text=TEXT)])]
        samples, miss = sample_index(self.out, docs, entries)
        self.assertFalse(miss)
        self.assertEqual(set(next(iter(samples.values()))), set(LABELS))
        docs[0]["pages"][0]["text"] = "LaFeO3 (OXA)."
        self.assertEqual(len(sample_index(self.out, docs, entries)[1]), 1)
        (self.out / entries[0]["path"]).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Changed staged"):
            stage(self.src, self.out)

    def test_traversal(self):
        with ZipFile(self.src, "w") as z:
            z.writestr("..\\unsafe.pdf", "x")
        with self.assertRaisesRegex(ValueError, "Invalid archive path"):
            stage(self.src, self.out)

    def test_strict_batch_gate(self):
        batch = dict(
            run_id="new",
            status="complete",
            verification="strict",
            paper_runs=[dict(status="read", source_sha256="AB")],
        )
        archive = dict(entries=[dict(role="paper", sha256="ab")])
        docs = [dict(sha256="ab")]
        state = dict(status="complete", run_id="new")
        check_batch(archive, docs, batch, state)
        for change in [
            dict(run_id="old"),
            dict(verification="fast"),
            dict(paper_runs=[]),
            dict(status="running"),
        ]:
            with self.assertRaises(ValueError):
                check_batch(archive, docs, {**batch, **change}, state)

    def test_sheet_discovery(self):
        from openpyxl import Workbook

        book = Workbook()
        ws = book.active
        ws.title = "Fig_8c"
        ws.append(["Independent replicate"])
        ws.append(["OXB", "error", "T (K)", "OXA", "SD"])
        ws.append([0.42, 0.02, 905, 0.173, 0.021])
        ws.append([0.22, 0.01, 947, 0.119, 0.005])
        ws.append([None, None, 952, "=D3+1", 0.005])
        path = self.root / "measured.xlsx"
        book.save(path)
        book.close()
        entry = dict(
            status="staged", path=path.name, member=path.name, sha256=sha256(path.read_bytes()).hexdigest()
        )
        d = dict(
            sha256="ab",
            pages=[dict(page=1, text="Fig. 8 (c) Measured ASR of OXA in a symmetric cell (Ω cm²).")],
        )

        def run(row):
            return table_series(self.root, [d], [row], {"ab": LABELS})[0]

        result = run(entry)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["sample"], "OXA")
        self.assertEqual([p["value_cell"] for p in result[0]["points"]], ["D3", "D4"])
        self.assertEqual(result[0]["points"][0]["temperature_C"], 631.85)
        self.assertEqual(result[0]["points"][0]["author_error"], 0.021)
        self.assertEqual(result[0]["pending"][0]["row"], 5)
        self.assertFalse(run(dict(entry, member="training_set.xlsx")))
        d["pages"][0]["text"] = "Fig. 8 (c) Predicted ASR of OXA in a symmetric cell (Ω cm²)."
        self.assertFalse(run(entry))

    def test_pairs_are_ordered(self):
        good = "The ASR values of OXA are 0.52 and 0.26 Ω cm² at 491 and 543 °C."
        self.assertEqual(
            [p[:3] for p in printed_pairs(good, LABELS)], [("OXA", "491", "0.52"), ("OXA", "543", "0.26")]
        )
        for bad in [
            good.replace("491", "543"),
            good.replace("543", "543 and 579"),
            good.replace("ASR", "predicted ASR"),
            good.replace("OXA", "OXA and OXB"),
            good.replace("ASR", "full-cell ASR"),
            good.replace("0.52 and", "0.52–"),
        ]:
            self.assertFalse(list(printed_pairs(bad, LABELS)), bad)
        grouped = "Polarization resistances of OXB and OXA at 532 °C are 0.12 and 0.34 Ω cm², respectively."
        self.assertEqual(
            [p[:3] for p in printed_pairs(grouped, LABELS)],
            [("OXB", "532", "0.12"), ("OXA", "532", "0.34")],
        )
        self.assertFalse(compatible(["PO2 = 1 atm", "PO2 = 0.2 atm"]))
        self.assertFalse(compatible(["symmetric cell", "full cell"]))


@unittest.skipUnless(find_spec("rapidocr_onnxruntime"), "requires requirements-vision.txt")
class TestPlot(unittest.TestCase):
    def test_wrong_ticks(self):
        from sofc_asr_plots import fit_axis

        ticks = [(15, "1", 0.98), (65, "1.2", 0.99), (115, "1.4", 0.99)]
        axis, *_ = fit_axis(ticks, [15, 65, 115], 15, 115, "reciprocal")
        self.assertEqual(axis, [[15, 1.0], [115, 1.4]])
        for label in ["9", "1.4", "0", "unknown"]:
            with self.assertRaises(ValueError):
                fit_axis([ticks[0], (65, label, 0.99), ticks[-1]], [15, 65, 115], 15, 115, "reciprocal")

    def test_markers_and_legend(self):
        import numpy as np
        from PIL import Image, ImageDraw
        from sofc_asr_plots import legends, digitize, rects

        class OCR:
            def __init__(self, items):
                self.items = items

            def __call__(self, *args, **kw):
                return self.items, None

        for offset in (19, 53):
            im = Image.new("RGB", (630, 440), "white")
            draw = ImageDraw.Draw(im)
            frame = (offset, 38, offset + 500, 368)
            draw.rectangle(frame, outline="black")
            self.assertIn(frame, list(rects(np.asarray(im))))
            plot = dict(
                frame_px=frame,
                panel_px=[offset + 2, 40, offset + 498, 366],
                exclude_px=[],
                x_ticks=[[offset, 1], [offset + 500, 1.5]],
                x_scale="1000/K",
                y_axis=dict(scale="log10", ticks=[[38, 1], [368, -2]]),
                calibration=dict(residual_px=[0, 0]),
                page=8,
                figure="Fig. 7",
            )
            ink = (130, 40, 27)

            def symbol(x, y):
                draw.rectangle([offset + x - 5, y - 5, offset + x + 5, y + 5], fill=ink)

            symbol(39, 70)
            draw.line((offset + 65, 301, offset + 470, 105), fill=ink, width=2)
            labels = [([[145, 45], [240, 85]], "OXA", 0.99)]
            trace = legends(np.asarray(im), plot, LABELS, OCR(labels))[0]
            with self.assertRaisesRegex(ValueError, "No marker"):
                digitize(im, plot, trace)
            for x, y in [(91, 282), (217, 225), (422, 133)]:
                symbol(x, y)
            points, pending = digitize(im, plot, trace)
            self.assertFalse(pending)
            self.assertEqual([p["pixel"]["x_px"] - offset for p in points], [91, 217, 422])
            self.assertAlmostEqual(points[0]["temperature_C"], 1000 / 1.091 - 273.15, delta=0.06)
            symbol(39, 103)
            labels.append(([[145, 111], [240, 151]], "OTHER", 0.99))
            self.assertTrue(legends(np.asarray(im), plot, LABELS, OCR(labels))[0]["ambiguous_color"])

    def test_panel_and_range(self):
        from sofc_asr_plots import figure_hint, reported_range

        caption = "Fig. 8. (a) EIS at 572 °C. (b) Arrhenius plot of polarization resistance. (c) SEM of a single cell."
        no, letter, quote = figure_hint(caption)
        self.assertEqual((no, letter), ("8", "b"))
        self.assertNotIn("single cell", quote)
        doc = dict(
            pages=[dict(page=2, text="Impedance tested in the temperature range of 423–646 °C (Fig. 8).")]
        )
        self.assertEqual(reported_range(doc, "8")["reported_range_C"], (423, 646))
        self.assertFalse(reported_range(doc, "7"))
