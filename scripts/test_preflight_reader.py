"""Offline reader boundary regressions. No live account, network or project documents."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from experimental_batch import check_reading, run_batch
from pdf_semantic_reader import _codex_batch
from preflight_reader import ReaderError, ensure_ready, probe, reader_session, check_mode
from reader_audit import error_category, usage_summary
from run_incremental_distillation import main


def response(text="", error="", rc=0):
    return subprocess.CompletedProcess([], rc, text, error)


VERSION = response("codex-cli 0.180.0-alpha.5.1")
LOGIN = response(error="Logged in using ChatGPT")
DONE = json.dumps({"type": "turn.completed", "usage": {
    "input_tokens": 9, "cached_input_tokens": 0, "output_tokens": 1}})


class PreflightTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.enterContext(patch.dict(os.environ, DISTILL_PDF_READER="", OPENAI_BASE_URL=""))
        self.enterContext(patch("preflight_reader.shutil.which", return_value="codex"))
        self.run_cli = self.enterContext(patch("preflight_reader.subprocess.run"))

    def test_shared_probe_and_two_real_protocol_phases(self):
        actions = []
        def run(command, **options):
            actions.append(command)
            if command[-1] == "--version":
                return VERSION
            if command[-2:] == ["login", "status"]:
                return LOGIN
            output = Path(command[command.index("--output-last-message") + 1])
            self.assertIn("read-only", command)
            self.assertIn("--ignore-user-config", command)
            self.assertIn("skip_host_skill_discovery", command)
            self.assertEqual(command[-1], "-")
            if len(actions) == 3:
                self.assertNotIn("--image", command)
                self.assertEqual(options["input"], "Reply only OK. Do not use tools.")
                self.assertFalse(output.is_relative_to(self.root))
                output.write_text("OK\n")
            else:
                self.assertIn("--image", command)
                self.assertIn("synthetic page", options["input"])
                output.write_text(json.dumps({"records": [], "coverage": []}))
            return response(DONE)
        self.run_cli.side_effect = run
        with reader_session(self.root):
            args = (self.root, ["synthetic.png"], [{"text": "synthetic page"}], {}, 1, 1, [], [], {})
            first = _codex_batch(*args)
            _codex_batch(*args, draft=first)
            ensure_ready(self.root / "worker2")
        self.assertEqual(len(actions), 5)
        self.assertEqual(json.loads((self.root / "preflight.json").read_text())["attempts"], 1)
        self.assertTrue(first["_call_usage"]["completed"])

    def test_denied_smoke_never_reads_any_page_or_retries_in_workers(self):
        failure = response(error="state db failed\nError: app-server client: 拒绝访问。 (os error 5)\nprivate text", rc=1)
        self.run_cli.side_effect = [VERSION, LOGIN, failure]
        for _ in range(2):
            with self.assertRaisesRegex(ReaderError, "permission_required"):
                _codex_batch(self.root, ["private.png"], [], {}, 1, 1, [], [], {})
        self.assertEqual(self.run_cli.call_count, 3)
        self.assertNotIn("private", (self.root / "preflight.json").read_text())
        self.assertNotIn("--image", self.run_cli.call_args.args[0])

    def test_login_invisible_and_service_denied_are_distinct(self):
        for message, reason in [("Not logged in", "login_unavailable"), ("HTTP 403", "service_denied"),
                                ("HTTP 401", "login_required")]:
            self.run_cli.side_effect = [VERSION, response(error=message, rc=1)]
            with self.assertRaisesRegex(ReaderError, reason):
                probe("codex")
        self.assertEqual(error_category("WARNING: alias (os error 5)\nrequest timed out"), "network_error")
        self.assertEqual(error_category("os error 5"), "permission_required")
        self.assertEqual(error_category("os error 50"), "process failure")

    def test_missing_cli_or_unexpected_provider(self):
        with patch("preflight_reader.shutil.which", return_value=None), self.assertRaisesRegex(ReaderError, "cli_missing"):
            ensure_ready(self.root)
        with patch.dict(os.environ, OPENAI_BASE_URL="https://example.invalid"), self.assertRaisesRegex(ReaderError, "provider_override"):
            ensure_ready(self.root)
        self.run_cli.assert_not_called()

    def test_unrequested_adapter_stops_both_inputs_before_opening(self):
        with patch.dict(os.environ, DISTILL_PDF_READER="untrusted"):
            for option in ("--archive", "--pdf-dir"):
                with patch.object(sys, "argv", ["runner", option, "missing"]), self.assertRaisesRegex(ReaderError, "reader_override"):
                    main()
            check_mode(test_adapter=True)
        self.run_cli.assert_not_called()

    def test_paper_batch_blocks_then_resumes_and_cache_skips_probe(self):
        from hashlib import sha256
        from test_experimental_entry import write_sample_pdf
        from test_pdf_semantic_reader import TARGETS, incomplete
        self.enterContext(patch("preflight_reader.shutil.which", return_value=sys.executable))
        # Use the real batch, page renderer, validation, audit and cache with synthetic CLI I/O.
        paper = self.root / "sample.pdf"
        write_sample_pdf(paper)
        doc = dict(category="paper", path=paper.name, source_id="example",
                   sha256=sha256(paper.read_bytes()).hexdigest(),
                   pages=[{"page": 1, "text": "Synthetic example"}])
        output = self.root / "out"
        output.mkdir()
        (output / "documents.json").write_text(json.dumps([doc]), encoding="utf-8")
        manifest = {"scope": {"profile_sha256": "profile",
                              "evidence_rules": {"property_catalog": {"targets": TARGETS}}}}
        def batch():
            return run_batch(self.root, output, manifest, workers=1)
        def denied(cmd, **kwargs):
            if cmd[-1] == "--version":
                return VERSION
            if "login" in cmd:
                return LOGIN
            return response(error="Permission denied", rc=1)
        self.run_cli.side_effect = denied
        with self.assertRaisesRegex(ReaderError, "permission_required"):
            batch()
        failed = json.loads((output / "experimental_results.json").read_text(encoding="utf-8"))
        self.assertEqual((failed["status"], failed["reader_error"], failed["stage"]),
                         ("failed", "permission_required", "smoke"))
        self.assertEqual(failed["records"], [])

        def run(cmd, **kwargs):
            if cmd[-1] == "--version":
                return VERSION
            if "login" in cmd:
                return LOGIN
            reply = json.dumps(incomplete()) if "--image" in cmd else "OK"
            Path(cmd[cmd.index("--output-last-message") + 1]).write_text(reply)
            return response(DONE)
        self.run_cli.side_effect = run
        result = batch()
        audit = result["summary"]["review"]
        self.assertEqual((result["reader_mode"], audit["reader"]["backend"]), ("codex", "codex"))
        self.assertEqual(audit["preflight"]["status"], "passed")
        self.assertEqual((audit["completed_calls"], audit["verified_batches"]), (2, 1))
        self.assertEqual(audit["observed_tokens"]["input_tokens"], 18)
        self.run_cli.reset_mock()
        cached = batch()
        self.assertEqual(cached["summary"]["sources_reused"], 1)
        self.assertEqual(cached["summary"]["review"]["preflight"]["status"], "not_run")
        self.run_cli.assert_not_called()

    def test_network_retry_is_bounded(self):
        self.run_cli.side_effect = [VERSION, LOGIN, response(error="request timed out", rc=1),
                                    subprocess.TimeoutExpired("codex", 180)]
        with patch("preflight_reader.sleep"), self.assertRaisesRegex(ReaderError, "network_error"):
            probe("codex")
        self.assertEqual(self.run_cli.call_count, 4)

    def test_exit_zero_without_completion_or_ok_is_insufficient(self):
        for message, event in [("OK", '{"type":"turn.failed"}'), ("other", DONE)]:
            def run(cmd, **options):
                if cmd[-1] == "--version":
                    return VERSION
                if "login" in cmd:
                    return LOGIN
                Path(cmd[cmd.index("--output-last-message") + 1]).write_text(message)
                return response(event)
            self.run_cli.side_effect = run
            with self.assertRaisesRegex(ReaderError, "smoke_failed"):
                probe("codex")

    def test_strict_requires_completed_review_but_not_a_token_estimate(self):
        batch = dict(verify_calls=0, calls=[{"completed": True}], read_seconds=1, verify_seconds=0)
        data = {"reading_batches": [batch]}
        check_reading(data, "fast")
        with self.assertRaises(ReaderError):
            check_reading(data, "strict")
        batch["verify_calls"] = 1
        batch["calls"].append({"completed": False})
        with self.assertRaises(ReaderError):
            check_reading(data, "strict")
        batch["calls"][-1]["completed"] = True
        check_reading(data, "strict")
        stats = usage_summary([{"batches": [batch]}])
        self.assertEqual(stats["usage_status"], "unavailable")
        self.assertIsNone(stats["observed_tokens"])


if __name__ == "__main__":
    unittest.main()
