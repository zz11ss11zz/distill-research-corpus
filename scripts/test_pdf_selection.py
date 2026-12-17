"""Explicit source selection must constrain the original PDF inventory and preserve cache identity."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import distill_complete_knowledge_base as core
from run_incremental_distillation import main
from test_experimental_entry import offline_read, write_sample_pdf


class SelectionTests(unittest.TestCase):
    def test_scope_is_not_in_reader_recipe(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            selection = root / "requested.json"
            output = root / "out"
            for number in range(3):
                write_sample_pdf(root / f"{number}.pdf", number + 1)
            args = ["runner", "--pdf-dir", str(root), "--preset", "sofc", "--workers", "1",
                    "--output", "out", "--cache-dir", str(root / "cache"), "--pdf-source-list", "requested.json"]
            with patch.object(sys, "argv", args), patch("pdf_semantic_reader.read_paper", side_effect=offline_read) as reader:
                for count in (1, 2):
                    selection.write_text(json.dumps([f"{n}.pdf" for n in range(count)]), encoding="utf-8")
                    main()
                    result = json.loads((output / "experimental_results.json").read_text(encoding="utf-8"))
                    self.assertEqual(result["summary"]["sources_reused"], count - 1)
                    self.assertEqual(result["summary"]["sources_read"], 1)
                    self.assertEqual([r["source_path"] for r in result["records"]], [f"{n}.pdf" for n in range(count)])
                self.assertEqual(reader.call_count, 2)

    def test_subset_rejects_unlisted_paths_and_empty_or_unbounded_selections(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            library = root / "papers"
            output = library / "out"
            output.mkdir(parents=True)
            for name in ("papers/in.pdf", "papers/out/report.pdf", "papers/note.txt", "outside.pdf"):
                (root / name).touch()
            profile = {"canonical_roots": {"paper": "papers"}, "pdf_folder_output": "papers/out"}
            path = Path("selection.json")
            with patch.object(core, "PROFILE", profile):
                for entries in ([], {}, [None], ["../outside.pdf"], ["outside.pdf"], ["papers/note.txt"],
                                ["papers/missing.pdf"], ["papers/out/report.pdf"], ["papers/in.pdf", "outside.pdf"]):
                    with self.subTest(entries=entries), self.assertRaises(ValueError):
                        (root / path).write_text(json.dumps(entries), encoding="utf-8")
                        core.selected_pdf_paths(root, output, path)
                (root / path).write_text('["papers/in.pdf"]', encoding="utf-8")
                selected = core.selected_pdf_paths(root, output, path)
                self.assertEqual(selected, {library / "in.pdf"})
                with self.assertRaises(ValueError):
                    core.selected_pdf_paths(root, root / "wrong", path)
                with patch.object(core.subprocess, "run", return_value=core.subprocess.CompletedProcess([], 0, "")):
                    with self.assertRaisesRegex(ValueError, "absent from the canonical inventory"):
                        core.inventory_files(root, selected)
