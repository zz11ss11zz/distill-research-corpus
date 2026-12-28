import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from pypdf import PdfWriter
from evaluate_extraction import evaluate
from pdf_semantic_reader import _run, read_paper, reader_fingerprint, read_batch
from reader_audit import error_category, event_usage, usage_summary
from review_plan import apply_review
from test_pdf_semantic_reader import TARGETS, incomplete, resolved


class DeliveryReaderTests(unittest.TestCase):
    def test_rate_limit_and_timeout_must_not_turn_into_an_auth_failure(self):
        self.assertEqual(error_category("HTTP 429 Too Many Requests (retry after 401 ms)"), "429")
        self.assertEqual(error_category("HTTP 503 attempt id 4032"), "503")
        self.assertEqual(error_category("request 40129"), "process failure")
        self.assertEqual(error_category("HTTP/2 401 invalid login"), "401")
        failure = subprocess.TimeoutExpired(["reader"], 900)
        ok = subprocess.CompletedProcess([], 0, "ok", "")
        with patch("pdf_semantic_reader.sleep"), patch("pdf_semantic_reader.subprocess.run",
                                                       side_effect=[failure, ok]) as run:
            self.assertEqual(_run([], "", None), "ok")
            self.assertEqual(run.call_count, 2)

    def test_page_checkpoint_resume_and_integrity(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, DISTILL_PDF_READER=""), \
                patch("pdf_semantic_reader.IMAGE_BATCH", 1):
            directory = Path(temp)
            pdf = directory / "source.pdf"
            writer = PdfWriter()
            for _ in range(2):
                writer.add_blank_page(200, 200)
            writer.write(str(pdf))
            pages = directory / "pages"
            def run():
                return read_paper(pdf, TARGETS, directory, checkpoint_dir=pages)
            with patch("pdf_semantic_reader._codex_batch",
                       side_effect=[incomplete(), resolved(), RuntimeError("offline")]):
                with self.assertRaisesRegex(RuntimeError, "offline"):
                    run()
            with patch("pdf_semantic_reader._codex_batch", side_effect=[incomplete(), incomplete()]) as read:
                resumed = run()
            self.assertEqual(read.call_count, 2)
            self.assertEqual(len(resumed["records"]), 1)
            self.assertTrue(resumed["reading_batches"][0]["resumed"])
            (pages / "1-1.json").write_text("{}", encoding="utf-8")
            with patch("pdf_semantic_reader._codex_batch", side_effect=[incomplete(), resolved()]) as read:
                self.assertEqual(run()["records"], resumed["records"])
            self.assertEqual(read.call_count, 2)

    def test_scoped_patch_rejects_other_pages_and_unrelated_indexes(self):
        plan = {"records": [0], "properties": ["conductivity"], "preparation_steps": [], "pages": [1]}
        edit = {"group": "records", "index": 0, "fields": {"value": 21}}
        patch_data = {"changes": [edit], "additions": [], "checked_pages": [1]}
        before = resolved()
        self.assertEqual(apply_review(before, plan, patch_data)["records"][0]["value"], 21)
        self.assertEqual(before["records"][0]["value"], 4.8)
        for bad in [dict(patch_data, checked_pages=[]), dict(patch_data, changes=[edit, edit]),
                    dict(patch_data, changes=[dict(edit, index=1)]),
                    dict(patch_data, changes=[dict(edit, fields={"page": 2})])]:
            with self.assertRaises(ValueError):
                apply_review(before, plan, bad)

    def test_ungrounded_value_triggers_review_and_is_not_promoted(self):
        from experimental_batch import classify
        quote = "A12 had an electrical conductivity of 21 S/cm in dry air at 640 °C by a four-probe method."
        pages = [{"page": 1, "text": quote}, {"page": 2, "text": "Fig. 3. " + "Unrelated text. " * 10}]
        loc = {"page": 1, "text": quote}
        data = resolved()
        data["records"][0].update(sample="A12", value=210, evidence=[loc], measurement_evidence=loc,
                                  role_evidence=loc, measurement_subject_role="oxide", evidence_type="direct_measurement",
                                  missing_conditions=[], conditions={"temperature_C": 640, "atmosphere": "dry air"})
        def model(draft):
            return json.loads(json.dumps(data))
        targets = {"conductivity": dict(TARGETS["conductivity"], match="electrical conductivity")}
        final, timing = read_batch(model, pages, targets, {}, "AA", 1, 2, [], [], "balanced", visual=True)
        self.assertEqual(timing["verify_calls"], 1)
        self.assertEqual(timing["review_pages"], [1])
        doc = dict(sha256="AA", pages=pages, source_id="test", category="paper", path="test.pdf")
        row = classify(final, doc, TARGETS, {})["records"][0]
        self.assertIn("value_grounding", row["review_reasons"])
        self.assertEqual(row["comparison_status"], "value_unmatched")
        first = dict(final["records"][0], value=21)
        second = dict(first, page=2, evidence=[dict(loc, page=2)])
        for rows in ([first, second], [second, first]):
            merged = classify(dict(final, records=rows), doc, TARGETS, {})["records"]
            self.assertEqual(len(merged), 1)
            self.assertEqual(merged[0]["comparison_status"], "source_quote_unmatched")
            self.assertIn("source_value_anchor", merged[0]["review_reasons"])

    def test_usage_and_evaluation_do_not_invent_counts_for_missing_data(self):
        with patch.dict(os.environ, DISTILL_READER_MODEL="first"):
            first = reader_fingerprint()
        with patch.dict(os.environ, DISTILL_READER_MODEL="second"):
            self.assertNotEqual(first, reader_fingerprint())
        usage = event_usage(json.dumps({"type": "turn.completed", "model": "m1",
                                        "usage": {"input_tokens": 100, "cached_input_tokens": 25,
                                                  "output_tokens": 10}}))
        batch = dict(calls=[usage], verify_calls=0, read_seconds=1, verify_seconds=0)
        stats = usage_summary([{"batches": [batch, dict(batch, resumed=True)]}])
        self.assertEqual(stats["observed_tokens"]["input_tokens"], 100)
        anchor = {"source_sha256": "A" * 64, "property": "conductivity"}
        row = dict(resolved()["records"][0], **anchor, comparison_status="conditions_present")
        ref = {k: row[k] for k in ("sample", "value", "unit", "result_kind", "conditions", "page", *anchor)}
        data = dict(status="complete", coverage=[anchor], records=[row, row],
                    summary={"reading_seconds": 1, "review": stats})
        rates = dict(input=2, cached_input=1, output=5)
        result = evaluate(data, {"records": [ref], "exhaustive": [anchor]}, rates)
        self.assertEqual(result["precision_exhaustive_only"], 0.5)
        self.assertAlmostEqual(result["estimated_completed_call_cost"], 0.000225)
        result = evaluate(data, {"records": [ref, dict(ref, sample="other")]})
        self.assertIsNone(result["precision_exhaustive_only"])
        self.assertEqual(result["missing_reference_indexes"], [1])
        self.assertEqual(len(result["possible_mispairs"]), 1)
