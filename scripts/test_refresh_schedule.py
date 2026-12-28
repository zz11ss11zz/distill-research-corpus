"""Exercise forced refresh recovery and bounded admission using local fixtures."""
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from experimental_batch import run_batch
from paper_workers import PaperSchedule, paper_weight, process_jobs


class RefreshTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "out"
        self.out.mkdir()
        self.docs = []
        for name in ("a", "b", "c"):
            pdf = self.root / (name + ".pdf")
            pdf.write_bytes(name.encode())
            self.docs.append(dict(category="paper", source_id=name, path=pdf.name,
                                  sha256=sha256(pdf.read_bytes()).hexdigest(), pages=[dict(page=1)]))
        self.manifest = {"scope": {"profile_sha256": "profile", "evidence_rules": {
            "property_catalog": {"targets": {"length": {"conditions": []}}}}}}
        self.attempts = []
        self.fail = False
        reader = patch("pdf_semantic_reader.read_paper", new=self.reader)
        reader.start()
        self.addCleanup(reader.stop)
        env = patch.dict(os.environ, DISTILL_PDF_READER="")
        env.start()
        self.addCleanup(env.stop)

    def reader(self, pdf, targets, workdir, *, scope, verification="strict", checkpoint_dir):
        self.attempts.append((pdf.stem, verification, checkpoint_dir))
        if self.fail and pdf.stem == "b":
            checkpoint_dir.mkdir(parents=True, exist_ok=True)
            (checkpoint_dir / "first-batch").touch()
            raise RuntimeError("not logged in")
        return {"reading_batches": [dict(verify_calls=1, calls=[{"completed": True}]*2, read_seconds=1, verify_seconds=1)],
                "records": [], "coverage": [{"source_sha256": sha256(pdf.read_bytes()).hexdigest(),
                                             "property": "length", "status": "not_reported"}]}

    def run_docs(self, docs, **options):
        (self.out / "documents.json").write_text(json.dumps(docs), encoding="utf-8")
        return run_batch(self.root, self.out, self.manifest, workers=1, **options)

    def load(self, filename):
        return json.loads((self.out / filename).read_text(encoding="utf-8"))

    def test_refresh_survives_abort_subset_and_mode_switch(self):
        previous = self.run_docs(self.docs)
        stale_dir = self.attempts[1][2]
        self.fail = True
        with self.assertRaisesRegex(RuntimeError, "not logged in"):
            self.run_docs(self.docs, force=True)
        forced_dir = self.attempts[-1][2]
        self.assertNotEqual(stale_dir, forced_dir)
        failed = self.load("experimental_results.json")
        self.assertEqual(failed["failed_sources"], ["b.pdf"])
        self.assertEqual(failed["unfinished_sources"], ["c.pdf"])
        self.assertEqual(self.load("experimental_results.last_success.json"), previous)
        progress = self.load("experimental_progress.json")
        self.assertEqual(progress["run_id"], failed["run_id"])
        self.assertEqual(progress["counts"], {"failed": 1, "read": 1})
        with self.assertRaisesRegex(RuntimeError, "not logged in"):
            self.run_docs(self.docs)
        self.assertEqual(self.attempts[-1][2], forced_dir)
        self.assertTrue((forced_dir / "first-batch").exists())
        self.fail = False
        self.run_docs(self.docs, verification="fast")
        self.assertNotEqual(self.attempts[-2][2], forced_dir)
        self.run_docs([self.docs[1]])
        self.assertEqual(self.attempts[-1][2], forced_dir)
        self.assertFalse(forced_dir.exists())
        retried = self.run_docs(self.docs)
        self.assertEqual([r["status"] for r in retried["paper_runs"]], ["cached", "cached", "read"])
        self.assertEqual(self.load("experimental_progress.json")["status"], "complete")
        self.assertEqual(self.run_docs(self.docs)["summary"]["sources_reused"], 3)


@patch.dict(os.environ, DISTILL_WORKER_LIMIT="8")
@patch("paper_workers.cpu_slots", return_value=8)
class BudgetTests(unittest.TestCase):
    @patch("paper_workers.available_memory", side_effect=[16 << 30, 2 << 30, 16 << 30])
    @patch("paper_workers.cpu_times", return_value=None)
    def test_memory_pressure_then_recovery(self, *_):
        schedule = PaperSchedule("auto", 40, reading=True)
        self.assertEqual(schedule.active, 3)
        schedule.last_probe -= 2
        schedule.refresh(3)
        self.assertEqual(schedule.active, 1)
        self.assertEqual(schedule.changes[-1]["reason"], "memory_pressure")
        schedule.last_probe -= 2
        schedule.refresh(4)
        schedule.observe({"status": "read"}, 4, 40)
        self.assertEqual(schedule.active, 2)

    @patch("paper_workers.available_memory", return_value=20 << 30)
    @patch("paper_workers.cpu_times", side_effect=[(100, 1000), (102, 1100)])
    def test_cpu_pressure_limits_new_admissions(self, *_):
        schedule = PaperSchedule("auto", 12, reading=True)
        schedule.last_probe -= 2
        schedule.refresh(2)
        self.assertEqual(schedule.active, 2)
        self.assertEqual(schedule.changes[-1]["reason"], "cpu_pressure")

    @patch("paper_workers.available_memory", return_value=8 << 30)
    def test_heavy_pages_share_capacity(self, *_):
        self.assertEqual(paper_weight({"size_bytes": 35 << 20}), 2)
        self.assertEqual(paper_weight({"pages": [{"text": "x" * 400}] * 30}), 2)
        doc = {"pages": [{"text": ""}] * 31}
        schedule = PaperSchedule("auto", 4, reading=True)
        self.assertEqual(len(list(process_jobs(len, [(doc,)] * 4, schedule))), 4)
        self.assertEqual(schedule.peak, 1)
        self.assertEqual(schedule.heavy_papers, 4)
