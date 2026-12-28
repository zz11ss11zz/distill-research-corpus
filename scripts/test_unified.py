"""Run both public inputs against the same real files without a remote reader."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile
import json
import sys
import unittest

from openpyxl import Workbook
from run_incremental_distillation import main
from test_experimental_entry import write_sample_pdf, offline_read
from unified_extraction import infer_samples


class UnifiedTests(unittest.TestCase):
    def test_title_only_with_si(self):
        with TemporaryDirectory() as tmp:
            work = Path(tmp)
            folder = work / "in"
            si = folder / "SI"
            si.mkdir(parents=True)
            write_sample_pdf(folder / "Ordinary article.pdf", extra=[
                "LaFeO3 (OXA) is the cathode.",
                "Fig. 8 (c) Measured ASR of OXA in a symmetric cell (ohm cm2)."])
            write_sample_pdf(si / "extra.pdf", 31)
            write_sample_pdf(folder / "paper_SI.pdf", 33)
            book = Workbook()
            sheet = book.active
            sheet.title = "Fig_8c"
            sheet.append(["Independent replicate"])
            sheet.append(["OXB", "error", "T (K)", "OXA", "SD"])
            sheet.append([0.42, 0.02, 905, 0.173, 0.021])
            sheet.append([0.22, 0.01, 947, 0.119, 0.005])
            book.save(si / "data.xlsx")
            book.close()
            archive = work / "ordinary.zip"
            with ZipFile(archive, "w") as z:
                for f in sorted(folder.rglob("*")):
                    if f.is_file():
                        z.write(f, f.relative_to(folder).as_posix())
            results = []
            for flag, src in [("--pdf-dir", folder), ("--archive", archive)]:
                output = work / flag
                argv = ["runner", flag, str(src), "--output", str(output), "--workers", "1"]
                with patch.object(sys, "argv", argv), patch("pdf_semantic_reader.read_paper", side_effect=offline_read) as read:
                    main()
                read.assert_called_once()
                self.assertEqual([x.name for x in output.iterdir()], ["experimental_results.json"])
                data = json.loads((output / "experimental_results.json").read_text("utf8"))
                self.assertNotRegex(json.dumps(data), r'"needs_[a-z]+"')
                self.assertEqual(sum(data["summary"]["by_comparison_status"].values()), len(data["records"]))
                self.assertIn("check_results", data["records"][0])
                self.assertEqual(data["records"][0]["source_path"], "Ordinary article.pdf")
                self.assertEqual(sum(e["role"] == "supplement" for e in data["sources"]), 3)
                m = data["measurements"]
                self.assertEqual([p["value"] for p in m["points"] if p["kind"] == "ASR"], [0.173, 0.119])
                self.assertEqual(len(m["unlinked_point_ids"]), 2)
                self.assertEqual(len(m["scalar_observation_ids"]), 1)
                results.append(m)
            self.assertEqual(*results)

    def test_ambiguous_label(self):
        doc = dict(sha256="aa", pages=[dict(text="LaFeO3 (OXA) and LaNiO3 (OXA)")])
        mapping, pending = infer_samples([doc], [])
        self.assertNotIn("OXA", mapping["aa"])
        self.assertTrue(pending)
