"""Exercise the two public CLI routes with a real PDF and an offline reader."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from run_incremental_distillation import main


def write_sample_pdf(path, value=28, extra=()):
    writer = PdfWriter()
    page = writer.add_blank_page(width=600, height=800)
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
    lines = [
        "Synthetic experiment on LaFeO3 cathode material.",
        "LaFeO3 powder was prepared by solid-state reaction.",
        "The LaFeO3 electrode was screen printed.",
        "The specimen was sectioned for microscopy.",
        f"Table 1. Electrical conductivity: {value} S/cm at 640 C.",
        "The pellet was prepared and characterized using four-point contacts.",
        "The manuscript describes the geometry of the specimen and the probe arrangement.",
        "The authors give no testing atmosphere for this measurement.",
    ]
    lines.extend(extra)
    content = DecodedStreamObject()
    content.set_data(("BT /F1 11 Tf 14 TL 24 740 Td " + " T* ".join(f"({line}) Tj" for line in lines) + " ET").encode("ascii"))
    page[NameObject("/Contents")] = writer._add_object(content)
    writer.write(path)


def offline_read(pdf, targets, workdir, *, scope=None):
    assert "cathode_material" in scope["accepted_subject_roles"]
    text = PdfReader(pdf).pages[0].extract_text()
    match = re.search(r"Electrical conductivity: (\d+) S/cm at (\d+) C\.", text)
    sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
    prop = "electrical_conductivity"
    return {
        "reading_batches": [dict(verify_calls=1, calls=[{"completed": True}]*2, read_seconds=1, verify_seconds=1)],
        "preparation_steps": [
            {"sample": sample, "stage": stage, "method": method, "page": 1,
             "quote": next(line for line in text.splitlines() if method in line),
             "inputs": [], "conditions": {}, "missing_fields": ["firing_temperature"]}
            for sample, stage, method in [("LaFeO3 powder", "material_synthesis", "solid-state reaction"),
                                          ("LaFeO3 electrode", "electrode_fabrication", "screen printed"),
                                          ("LaFeO3 section", "test_preparation", "sectioned for microscopy")]],
        "records": [{"source_sha256": sha, "sample": "LaFeO3", "property": prop,
                     "value": float(match[1]), "unit": "S/cm", "result_kind": "scalar", "page": 1,
                     "conditions": {"temperature_C": float(match[2])},
                     "measurement_subject_role": "cathode_material", "evidence_type": "direct_measurement",
                     "measured_quantity": "electrical_conductivity", "quantity_evidence": {"page": 1, "text": match[0]},
                     "role_evidence": {"page": 1, "text": "Synthetic experiment on LaFeO3 cathode material."},
                     "measurement_evidence": {"page": 1, "text": match[0]},
                     "evidence": [{"page": 1, "text": match[0]}]}],
        "coverage": [{"source_sha256": sha, "property": name,
                      "status": "reported" if name == prop else "not_reported"} for name in targets],
    }


class PublicEntryTests(unittest.TestCase):
    def test_pdf_folder_and_project_root_publish_validated_results(self):
        example = Path(__file__).resolve().parents[1] / "examples/sofc"
        for mode in ("pdf-dir", "root", "existing-sofc-profile"):
            with self.subTest(mode=mode), TemporaryDirectory() as temp:
                root = Path(temp)
                if mode != "pdf-dir":
                    shutil.copytree(example / "config", root / "config")
                    if mode == "existing-sofc-profile":
                        path = root / "config/research-corpus.json"
                        profile = json.loads(path.read_text(encoding="utf-8"))
                        del profile["evidence_rules"]["read_experimental_pdfs"]
                        del profile["evidence_rules"]["experimental_scope"]
                        for spec in profile["evidence_rules"]["property_catalog"]["targets"].values():
                            spec.pop("measurement_contract")
                        path.write_text(json.dumps(profile), encoding="utf-8")
                    (root / "literature/datasets").mkdir(parents=True)
                    (root / "inbox").mkdir()
                    shutil.copyfile(example / "evidence-rules.md", root / "evidence-rules.md")
                    papers = root / "literature/papers"
                    argv = ["runner", "--root", str(root)]
                else:
                    papers = root / "nested"
                    (root / "list.json").write_text('["nested/example.pdf"]')
                    argv = ["runner", "--pdf-dir", str(root), "--preset", "sofc", "--pdf-source-list", "list.json"]
                papers.mkdir(parents=True)
                write_sample_pdf(papers / "example.pdf")
                with patch.object(sys, "argv", argv), patch("pdf_semantic_reader.read_paper", side_effect=offline_read) as reader:
                    main()
                reader.assert_called_once()
                output = root / "outputs/json/knowledge_distillation"
                payload = json.loads((output / "experimental_results.json").read_text(encoding="utf-8"))
                self.assertEqual(payload["status"], "complete")
                self.assertEqual(payload["summary"]["source_count"], 1)
                self.assertEqual(payload["summary"]["coverage_pairs"], 17)
                self.assertTrue({"oxygen_nonstoichiometry_delta","oxygen_vacancy_concentration",
                                 "lattice_parameter","crystal_structure","operational_stability"}
                                <= {item["property"] for item in payload["coverage"]})
                index = (payload["measurement_inventory"] if "--pdf-dir" in argv else
                         json.loads((output / "measurement_inventory.json").read_text(encoding="utf-8")))
                self.assertEqual(index["run_id"],payload["run_id"])
                self.assertEqual([(x["conditions"]["temperature_C"], x["value"]) for x in index["pairs"]],
                                 [(640,28)])
                steps = payload["preparation_steps"]
                self.assertEqual([s["sample"] for s in steps], ["LaFeO3 powder", "LaFeO3 electrode"])
                self.assertEqual([s["sample"] for s in payload["test_preparation_steps"]], ["LaFeO3 section"])
                self.assertTrue(all(s["status"] == "preparation_fields_missing" and s["source_sha256"] for s in steps))
                self.assertEqual(len(payload["records"]), 1)
                row = payload["records"][0]
                self.assertEqual((row["value"], row["page"], row["conditions"]["temperature_C"]), (28, 1, 640))
                self.assertEqual(row["comparison_status"], "sample_pairing_unconfirmed")
                self.assertEqual(row["missing_conditions"], ["atmosphere"])
                self.assertEqual(row["evidence"][0]["page"], 1)
