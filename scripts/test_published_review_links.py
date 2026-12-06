import hashlib
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples/sofc/scripts"))
from published_review_links import PublishedReviews, source_gap
from primary_page_rechecks import apply_reviews


class PublishedLinkTests(unittest.TestCase):
    def test_review_can_retract_accepted_value_and_preserve_raw_observation(self):
        location = ["article.pdf", "HASH", 2]
        old = {"evidence_id": "a", "record_id": "r", "material": "S1", "value": 7, "unit": "X",
               "primary_review_source": location}
        item = {"evidence_id": "a", "record_id": "r", "sample_assignment": "S1", "prior_source": location,
                "source_pages": [1,2], "result_page": 2, "decision_reason": "Unknown factor",
                "quote": "resistance of symmetric cell", "comparable": False,
                "blocker": "unresolved_normalization", "property": "reported_cathode_rp",
                "typed_value": 7, "raw_value": 7, "raw_unit": "X", "unit": "X", "result_kind": "numeric",
                "confirmed_conditions": {"temperature_c": 650}, "acquisition_method": "directly_reported"}
        def run(**changes):
            report = {"snapshot_sha256": "snapshot", "pending_measurements": [], "comparable_measurements": [old],
                      "screening": [], "counts": {}}
            with tempfile.TemporaryDirectory() as td:
                apply_reviews(Path(td),report,{"primary_page_rechecks":"review.json","rules":"rules.json",
                              "comparison_fields":{},"excluded_elements":[]},
                              {"snapshot_sha256":"snapshot","measurements":[dict(item,**changes)]},
                              lambda path: {"rules":[]},lambda path: "HASH")
            return report
        report = run()
        self.assertEqual(report["comparable_measurements"], [])
        self.assertEqual(report["pending_measurements"][0]["raw_value"], 7)
        with self.assertRaisesRegex(ValueError,"normalization unresolved"):
            run(comparable=True,blocker=None)
        with self.assertRaisesRegex(ValueError,"canonical observation"):
            run(duplicate_of="missing")
        with self.assertRaisesRegex(ValueError,"Stale original measurement"):
            run(raw_value=9)

    def test_source_absence_requires_explicit_review(self):
        m = {"quality": {"verification_status": "human_verified"}, "property": "ASR", "test_context": {}}
        self.assertIsNone(source_gap(m))
        m["test_context"]["normalization_basis"] = "reported symmetric-cell ASR; divide-by-two not stated"
        self.assertEqual(source_gap(m)["field"], "single_electrode_normalization")
        m["quality"]["verification_status"] = "not_human_verified"
        self.assertIsNone(source_gap(m))

    def test_supplement_has_its_own_hash_and_locator(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path = root / "figures.docx"
            path.write_bytes(b"synthetic attachment bytes")
            def digest(file):
                return hashlib.sha256(file.read_bytes()).hexdigest().upper()
            sha = digest(path)
            links = PublishedReviews(root, {"records": []}, {"files": []}, digest)
            loc = {"docx_body_block": 12, "figure": "S2", "local_source_path": path.name, "source_sha256": sha}
            row = {"evidence_id": "m", "source_location": loc,
                   "provenance": {"original_source": {"source_sha256": "article hash"}}}
            self.assertEqual(links.locate(row), (path.name, sha, "DOCX block 12, Fig. S2"))
            path.write_bytes(b"modified")
            self.assertIsNone(links.locate(row))
