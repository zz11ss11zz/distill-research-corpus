"""End-to-end tests using real PDF files and local, instrumented reader processes."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import unittest
from unittest.mock import patch

from paper_workers import PaperSchedule, worker_count
import pdf_semantic_reader
from pdf_semantic_reader import _run, read_batch, review_flags
from test_experimental_entry import offline_read, write_sample_pdf


def adapter():
    request = json.load(sys.stdin)
    pdf = Path(request["pdf_path"])
    reading = offline_read(pdf, request["targets"], pdf.parent, scope=request["experimental_scope"])
    value = int(reading["records"][0]["value"])
    control = Path(os.environ["TEST_READER_CONTROL"])
    if (control / f"fail-{value}").exists():
        sys.exit(2)
    if request["phase"] == "read" and (control / "barrier").exists():
        (control / f"start-{value}").touch()
        deadline = monotonic() + 15
        while len(list(control.glob("start-*"))) < 2:
            if monotonic() >= deadline:
                sys.exit(3)
            sleep(0.05)
    print(json.dumps(reading))


class ParallelEntryTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.control = Path(tmp.name)
        self.root = self.control / "input"
        self.root.mkdir()
        self.output = self.root / "outputs/json/knowledge_distillation"
        for value in (21, 22, 23):
            write_sample_pdf(self.root / f"{value}.pdf", value)
        shutil.copyfile(self.root / "21.pdf", self.root / "copy.pdf")
        script = Path(__file__).resolve()
        if os.name == "nt":
            executable = self.control / "reader.cmd"
            executable.write_text('@"%TEST_PYTHON%" -B "%TEST_ADAPTER%" --adapter\n', encoding="ascii")
        else:
            executable = self.control / "reader"
            executable.write_text(f'#!/bin/sh\nexec "{sys.executable}" -B "{script}" --adapter\n', encoding="utf-8")
            executable.chmod(0o700)
        self.env = dict(os.environ, TEST_READER_CONTROL=str(self.control), DISTILL_PDF_READER=str(executable),
                        TEST_PYTHON=sys.executable, TEST_ADAPTER=str(script))

    def extract(self, *options, fails=False):
        entry = Path(__file__).with_name("run_incremental_distillation.py")
        cmd = [sys.executable, "-B", str(entry), "--pdf-dir", str(self.root), "--preset", "sofc", "--cache-dir", str(self.control / "cache"), *options]
        proc = subprocess.run([*cmd, "--test-adapter"], env=self.env, capture_output=True, text=True, encoding="utf-8", timeout=100)
        self.assertEqual(proc.returncode != 0, fails, proc.stderr[-1800:])
        result = json.loads((self.output / "experimental_results.json").read_text(encoding="utf-8"))
        if fails:
            self.assertIn("failed_sources", result, proc.stderr[-1700:])
        else:
            self.assertEqual(result["reader_mode"], "test_only")
        return result

    def test_parallel_failure_resume_order_and_mode_isolation(self):
        barrier = self.control / "barrier"
        barrier.touch()
        failure = self.control / "fail-23"
        failure.touch()
        failed = self.extract("--workers", "2", fails=True)
        self.assertEqual(failed["failed_sources"], ["23.pdf"])
        self.assertEqual(failed["records"], [])
        self.assertEqual(len(list(self.control.glob("start-*"))), 2)
        barrier.unlink()
        failure.unlink()
        resumed = self.extract("--workers", "1")
        self.assertEqual(resumed["summary"]["sources_reused"], 2)
        self.assertEqual(resumed["summary"]["coverage_pairs"], 3 * 17)
        self.assertEqual([r["value"] for r in resumed["records"]], [21, 22, 23])
        for row in resumed["records"]:
            digest = hashlib.sha256((self.root / row["source_path"]).read_bytes()).hexdigest()
            self.assertEqual(row["source_sha256"].lower(), digest)
        serial = self.extract("--workers", "1", "--full")
        for group in ("records", "coverage", "preparation_steps", "test_preparation_steps"):
            self.assertEqual(serial[group], resumed[group])
        quick = self.extract("--workers", "3", "--verification", "fast")
        self.assertEqual(quick["summary"]["sources_read"], 3)
        self.assertTrue(all(s["batches"][0]["verify_calls"] == 0 for s in quick["paper_runs"]))
        self.assertTrue(all("single_pass_screening" in r["review_reasons"] for r in quick["records"]))
        balanced = self.extract("--verification", "balanced")
        self.assertEqual(balanced["scheduling"]["requested"], "auto")
        self.assertEqual(balanced["summary"]["sources_read"], 3)
        for report in balanced["paper_runs"]:
            self.assertEqual(report["batches"][0]["verify_calls"], 1)
            self.assertIn("missing_conditions", report["batches"][0]["review_flags"])


    def test_automatic_budget_and_cache(self):
        self.env["DISTILL_WORKER_LIMIT"] = "1"
        result = self.extract()
        self.assertEqual(result["scheduling"]["requested"], "auto")
        self.assertEqual(result["scheduling"]["peak_in_flight"], 1)
        self.assertEqual(result["summary"]["sources_read"], 3)
        self.assertTrue(all(r["batches"][0]["verify_calls"] == 1 for r in result["paper_runs"]))
        self.env["DISTILL_WORKER_LIMIT"] = "3"
        resumed = self.extract("--workers", "auto")
        self.assertEqual(resumed["summary"]["sources_reused"], 3)
        self.assertEqual(resumed["records"], result["records"])
        self.assertEqual(resumed["scheduling"]["changes"], [])


class ScheduleTests(unittest.TestCase):
    @patch.dict(os.environ, {"DISTILL_WORKER_LIMIT": "12"})
    @patch("paper_workers.cpu_slots", return_value=16)
    @patch("paper_workers.available_memory", return_value=18 << 30)
    def test_stage_limits_ramp_and_backoff(self, *_):
        self.assertEqual(PaperSchedule("auto", 100).limit, 12)
        schedule = PaperSchedule("auto", 100, reading=True)
        self.assertEqual((schedule.limit, schedule.active), (9, 3))
        for i in range(1, 4):
            schedule.observe({"status": "read"}, i, 100)
        self.assertEqual(schedule.active, 4)
        schedule.observe({"status": "read", "transport_errors": 1}, 4, 100)
        self.assertEqual(schedule.active, 2)
        for i in range(5, 10):
            schedule.observe({"status": "cached"}, i, 100)
        self.assertEqual(schedule.active, 2)
        for i in range(10, 12):
            schedule.observe({"status": "read"}, i, 100)
        self.assertEqual(schedule.active, 3)
        self.assertEqual(PaperSchedule("auto", 0, reading=True).limit, 0)
        self.assertEqual(PaperSchedule("auto", 1).limit, 1)
        with self.assertRaises(ValueError):
            worker_count("0")

    @patch.dict(os.environ, {"DISTILL_WORKER_LIMIT": "8"})
    @patch("paper_workers.cpu_slots", return_value=4)
    def test_cpu_memory_and_explicit_override(self, _):
        with patch("paper_workers.available_memory", return_value=40 << 30):
            self.assertEqual(PaperSchedule("auto", 100).limit, 4)
        with patch("paper_workers.available_memory", return_value=0):
            self.assertEqual(PaperSchedule("auto", 100).limit, 1)
            self.assertEqual(PaperSchedule("auto", 100, reading=True).limit, 1)
            self.assertEqual(PaperSchedule(3, 100, reading=True).limit, 3)


class ReviewRoutingTests(unittest.TestCase):
    def test_same_page_direct_scalar_and_unreported_property_cue(self):
        quote = "A12 measured 21 S/cm in air."
        pages = [{"page": 1, "text": quote + " Material characterization " * 4}]
        loc = {"page": 1, "text": quote}
        row = dict(sample="A12", measurement_subject_role="oxide", evidence_type="direct_measurement",
                   property="sigma", unit="S/cm", value=21, result_kind="scalar", conditions={"gas": "air"},
                   page=1, evidence=[loc], measurement_evidence=loc, role_evidence=loc, source_sha256="AA")
        result = {"records": [row], "coverage": [
            dict(property="sigma", status="reported", source_sha256="AA"),
            dict(property="pore", status="not_reported", source_sha256="AA")]}
        targets = {"sigma": {"conditions": ["gas"]}, "pore": {"match": "porosity", "conditions": []}}
        self.assertEqual(review_flags(result, pages, targets, {}, "AA", 1, 1), [])
        calls = []
        def reader(draft):
            calls.append(draft)
            return json.loads(json.dumps(result))
        _, timing = read_batch(reader, pages, targets, {}, "AA", 1, 1, [], [], "balanced", visual=True)
        self.assertEqual(calls, [None])
        self.assertEqual(timing["verify_calls"], 0)
        pages[0]["text"] += " Porosity was 46%."
        _, timing = read_batch(reader, pages, targets, {}, "AA", 1, 1, [], [], "balanced", visual=True)
        self.assertIn("possible_omission", timing["review_flags"])
        self.assertEqual(timing["verify_calls"], 1)
        self.assertEqual(len(calls), 3)

    def test_retry_only_transport_failures(self):
        rate_limit = subprocess.CompletedProcess([], 1, "", "429")
        denied = subprocess.CompletedProcess([], 1, "", "401")
        ok = subprocess.CompletedProcess([], 0, "result", "")
        with patch("pdf_semantic_reader.sleep"), patch("pdf_semantic_reader.subprocess.run",
                                                       side_effect=[rate_limit, ok, denied]) as run:
            before = pdf_semantic_reader.transport_errors
            self.assertEqual(_run([], "", None), "result")
            with self.assertRaisesRegex(RuntimeError, "401"):
                _run([], "", None)
            self.assertEqual(run.call_count, 3)
            self.assertEqual(pdf_semantic_reader.transport_errors - before, 1)


if __name__ == "__main__" and "--adapter" in sys.argv:
    adapter()
