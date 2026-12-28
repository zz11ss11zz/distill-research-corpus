"""Validate distributable metadata, local links and synthetic example runs."""
from pathlib import Path
import ast
import json
import re
import shutil
import subprocess
import sys
import tempfile

import jsonschema
import yaml
from corpus_profile import load_profile

ROOT = Path(__file__).resolve().parents[1]

def main():
    for base in (ROOT, ROOT / "scripts", ROOT / "references", ROOT / "examples", ROOT / "skills",
                 ROOT / "agents", ROOT / "docs", ROOT / ".github"):
        for path in (base.glob("*") if base == ROOT else base.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                if re.search(rb"needs[_-]review", path.read_bytes(), re.I):
                    raise ValueError(f"Generic review label in {path.relative_to(ROOT)}")
    for path in ROOT.rglob("*.py"):
        if not any(p in {".git", ".venv", "outputs", "__pycache__"} for p in path.relative_to(ROOT).parts):
            ast.parse(path.read_text(encoding="utf-8"))
    for path in ROOT.rglob("SKILL.md"):
        if ".venv" in path.relative_to(ROOT).parts:
            continue
        text=path.read_text(encoding="utf-8")
        metadata=yaml.safe_load(text.split("---",2)[1])
        assert re.fullmatch(r"[a-z0-9-]{1,64}",metadata["name"]),path
        assert isinstance(metadata["description"],str) and metadata["description"].strip(),path
    for path in ROOT.rglob("*.md"):
        if any(p in {".git", ".venv"} for p in path.relative_to(ROOT).parts):
            continue
        for target in re.findall(r"\[[^\]]*\]\(([^)]+)\)",path.read_text(encoding="utf-8")):
            if "://" in target or target.startswith("#"):
                continue
            assert (path.parent/target.split("#",1)[0]).exists(),(path,target)
    schema=json.loads((ROOT/"references/knowledge_base.schema.json").read_text(encoding="utf-8"))
    for example in (ROOT/"examples").iterdir():
        if not example.is_dir():
            continue
        load_profile(example)
        with tempfile.TemporaryDirectory(prefix="corpus_example_") as folder:
            target=Path(folder)/example.name
            shutil.copytree(example,target,ignore=shutil.ignore_patterns("outputs","__pycache__"))
            result=subprocess.run([sys.executable,"-B",str(ROOT/"scripts/run_incremental_distillation.py"),"--root",str(target)],capture_output=True,text=True,encoding="utf-8")
            if result.returncode:
                raise RuntimeError(result.stdout+result.stderr)
            manifest=json.loads((target/"outputs/json/knowledge_distillation/manifest.json").read_text(encoding="utf-8"))
            jsonschema.validate(manifest,schema)
            assert manifest["statistics"]["evidence_fact_candidates"] > 0,example
            if example.name == "sofc":
                output = target / "outputs/json/knowledge_distillation"
                rows = json.loads((output / "property_candidates.json").read_text(encoding="utf-8"))["records"]
                properties = {r["property"]: r for r in rows if r["material_candidates"] == ["LaCoO3"]}
                expected = {"oxide_ion_conductivity", "porosity", "chromium_tolerance", "so2_tolerance",
                            "thermal_stability", "ysz_high_temperature_compatibility"}
                assert expected <= properties.keys(), properties
                for key in expected:
                    row = properties[key]
                    assert row["result_candidates"] and not row["missing_or_ambiguous"], row
                    assert row["source"]["page"] == 1 and (target / row["source"]["path"]).is_file(), row
                    assert row["status"] == "sample_pairing_unconfirmed", row
                partial = next(r for r in rows if r["source"]["quote"] == "Porosity was 41%.")
                assert set(partial["missing_or_ambiguous"]) == {"sample_identity", "method", "layer"}, partial
                assert partial["result_candidates"] == ["41%"] and partial["status"] == "missing_context", partial
            claims = target / "conclusions.example.json"
            if claims.exists():
                command = [sys.executable, "-B", str(ROOT / "scripts/bind_research_conclusions.py"),
                           "--root", str(target), "--input", "conclusions.example.json"]
                for extra in ([], ["--validate-only"]):
                    checked = subprocess.run(command + extra, capture_output=True, text=True, encoding="utf-8")
                    if checked.returncode:
                        raise RuntimeError(checked.stdout + checked.stderr)
    print("Repository metadata, Markdown links, Python syntax, three synthetic pipelines and conclusion binding passed.")

if __name__ == "__main__":
    main()
