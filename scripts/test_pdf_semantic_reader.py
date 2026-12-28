import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from pypdf import PdfWriter

from pdf_semantic_reader import _checked, apply_method_links, method_candidates, read_paper, select_batch_pages


TARGETS = {"conductivity": {"conditions": ["temperature", "atmosphere"]}}


def incomplete():
    return {"records": [], "coverage": [{"property": "conductivity", "status": "not_reported"}]}


def resolved():
    return {"records": [{"property": "conductivity", "sample": "pellet A", "value": 4.8, "unit": "S/cm",
                         "result_kind": "scalar", "page": 1, "conditions": {"temperature_C": 700},
                         "missing_conditions": ["atmosphere"], "evidence": [{"page": 1, "text": "Table 2, A"}]}],
            "coverage": [{"property": "conductivity", "status": "reported"}]}


class OriginalPdfReaderTests(unittest.TestCase):
    def test_later_batch_can_refer_to_previous_method_without_republishing_it(self):
        writer = PdfWriter()
        for _ in range(2):
            writer.add_blank_page(100, 100)
        writer.write(str(self.source))
        step = {"page": 1, "method": "mill"}
        def reviewed(*args):
            batch = resolved()
            batch["preparation_steps"] = [step]
            return batch
        with patch.dict(os.environ, {"DISTILL_PDF_READER": ""}), patch("pdf_semantic_reader.IMAGE_BATCH", 1), \
                patch("pdf_semantic_reader._codex_batch", side_effect=reviewed):
            reading = read_paper(self.source, TARGETS, self.root)
        self.assertEqual(reading["preparation_steps"], [step])
        self.assertEqual(len(reading["records"]), 1)
        self.assertEqual(reading["coverage"][0]["status"], "reported")

    def test_primary_page_owns_steps_and_results(self):
        batch = resolved()
        batch["preparation_steps"] = [{"page": 1}, {"page": 14}]
        select_batch_pages(batch, 13, 18, 18)
        self.assertEqual(batch["preparation_steps"], [{"page": 14}])
        self.assertFalse(batch["records"])
        self.assertEqual(batch["coverage"][0]["status"], "unresolved")
        batch["preparation_steps"] = [{"page": 19}]
        with self.assertRaises(ValueError):
            select_batch_pages(batch, 13, 18, 18)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root / "example.pdf"
        writer = PdfWriter()
        writer.add_blank_page(300, 400)
        writer.write(str(self.source))

    def test_reads_page_images_then_verifies_again_without_project_paths(self):
        inputs = []
        def exec_reader(cmd, prompt, cwd):
            self.assertIn("--ignore-user-config", cmd)
            self.assertIn("read-only", cmd)
            self.assertNotIn(str(self.source), prompt)
            image = Path(cmd[cmd.index("--image") + 1])
            self.assertEqual(image.parent, cwd)
            self.assertTrue(image.is_file())
            inputs.append(prompt)
            Path(cmd[cmd.index("--output-last-message") + 1]).write_text(
                json.dumps(incomplete() if len(inputs) == 1 else resolved()), encoding="utf-8")
            return json.dumps({"type": "turn.completed"})
        with patch.dict(os.environ, {"DISTILL_PDF_READER": ""}), patch("pdf_semantic_reader._run", exec_reader), \
                patch("pdf_semantic_reader.ensure_ready", return_value="codex"):
            result = read_paper(self.source, TARGETS, self.root)
        self.assertEqual(len(inputs), 2)
        self.assertNotIn('"unverified_draft"', inputs[0])
        self.assertIn('"unverified_draft"', inputs[1])
        self.assertEqual(result["records"][0]["value"], 4.8)
        self.assertEqual(result["records"][0]["missing_conditions"], ["atmosphere"])
        self.assertEqual(len(result["records"][0]["source_sha256"]), 64)
        self.assertEqual(list(self.root.iterdir()), [self.source])

    def test_local_reader_protocol_and_source_scope(self):
        inputs = []
        def exec_reader(cmd, prompt, cwd):
            request = json.loads(prompt)
            self.assertEqual(Path(request["pdf_path"]).parent, cwd)
            self.assertEqual(Path(request["pdf_path"]).read_bytes(), self.source.read_bytes())
            inputs.append(request["phase"])
            return json.dumps(incomplete() if request["phase"] == "read" else resolved())
        from preflight_reader import reader_session
        with reader_session(None, test_adapter=True), patch.dict(os.environ, {"DISTILL_PDF_READER": "offline-adapter"}), \
                patch("pdf_semantic_reader.shutil.which", return_value="offline-adapter"), \
                patch("pdf_semantic_reader._run", exec_reader):
            self.assertEqual(len(read_paper(self.source, TARGETS, self.root)["records"]), 1)
        self.assertEqual(inputs, ["read", "verify"])

    def test_rejects_unchecked_page_hash_or_coverage(self):
        reading = resolved()
        reading["records"][0]["source_sha256"] = "BB"
        with self.assertRaisesRegex(ValueError, "source identity"):
            _checked(reading, "AA", TARGETS, 1, 1, 1)
        reading = resolved()
        reading["records"][0]["page"] = 2
        with self.assertRaisesRegex(ValueError, "assigned source pages"):
            _checked(reading, "AA", TARGETS, 1, 1, 1)
        reading = incomplete()
        reading["coverage"].clear()
        with self.assertRaisesRegex(ValueError, "document/property pairs"):
            _checked(reading, "AA", TARGETS, 1, 1, 1)

    def test_shared_method_binding_preserves_distinct_experiments_and_basis(self):
        pages = [
            {"page": 2, "text": "Cell set A used sinusoidal voltage excitation of 0.025 V RMS at open circuit. "
                                "The second group was held at a dc bias of 120 mV."},
            {"page": 3, "text": "For the other cell configuration, a 7 mV peak-to-peak AC signal was applied. "
                                "Polarization curves were scanned at 10 mV/s."},
        ]
        protocols = method_candidates(pages)
        self.assertEqual([p["value"] for p in protocols], [25, 7])
        def observation(*indices):
            return {"page": 6, "conditions": {}, "evidence": [],
                    "method_links": [{"protocol_id": protocols[i]["protocol_id"], "page": 6,
                                      "text": "Impedance for the named cell series, Fig. 4."} for i in indices]}
        rows = [observation(0), observation(0), observation(1), observation(), observation(0, 1)]
        apply_method_links({"records": rows}, protocols, 7)
        field = "ac_perturbation_amplitude_mV"
        self.assertEqual([r["conditions"].get(field) for r in rows], [25, 25, 7, None, None])
        self.assertEqual(rows[1]["conditions"]["ac_amplitude_convention"], "rms")
        self.assertEqual(rows[2]["conditions"]["ac_amplitude_convention"], "peak-to-peak")
        self.assertEqual([entry["page"] for entry in rows[0]["evidence"]], [2, 6])
        self.assertEqual(rows[-1]["missing_conditions"], [field])
