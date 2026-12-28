from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from evidence_audit import write_atomic
from paper_workers import worker_count


def run(command: list[str], cwd: Path) -> None:
    print("RUN", subprocess.list2cmdline(command), flush=True)
    completed = subprocess.run(command, cwd=cwd, check=False)
    if completed.returncode != 0:
        raise SystemExit(completed.returncode)


def write_ocr_targets(documents_path: Path, output_path: Path) -> int:
    documents = json.loads(documents_path.read_text(encoding="utf-8"))
    targets = [
        {
            "source_id": item["source_id"],
            "path": item["path"],
            "sha256": item["sha256"],
            "extraction": item["extraction"],
            "distillation_status": item["distillation_status"],
        }
        for item in documents
        if item["extraction"]["text_coverage_status"].startswith("ocr")
        or item["distillation_status"].startswith("unreadable")
    ]
    output_path.write_text(json.dumps(targets, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return len(targets)


def folder_profile(source, root, output):
    profile = json.loads(source.read_text(encoding="utf-8"))
    rules = profile["evidence_rules"]
    if not rules.get("property_catalog", {}).get("targets"):
        raise ValueError("The PDF folder needs a profile with a property catalog.")
    # A portable batch uses source PDFs and domain definitions only. Existing
    # masters, review bindings and project registries are outside this input.
    portable = {key: profile[key] for key in ("schema_version", "value_unit_pattern", "formula_pattern")}
    portable["keyword_groups"] = profile.get("keyword_groups", {})
    portable.update(material_system=profile.get("material_system"), canonical_roots={"paper": "."},
                    pdf_folder_output=output.relative_to(root).as_posix(),
                    evidence_rules={key: rules[key] for key in ("property_catalog", "experimental_scope", "candidate_status",
                        "required_context", "context_patterns", "extract_reported_full_cell_power") if key in rules})
    portable["evidence_rules"]["read_experimental_pdfs"] = True
    path = output / "batch-profile.json"
    write_atomic(path, portable)
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description="Incrementally distill papers, theses, patents and datasets into JSON.")
    location = parser.add_mutually_exclusive_group()
    location.add_argument("--root", type=Path, default=Path.cwd())
    location.add_argument("--pdf-dir", type=Path, help="Read a folder of PDFs, including subdirectories.")
    parser.add_argument("--pdf-source-list", type=Path,
                        help="JSON array of PDF paths relative to the input root, for an isolated PDF output.")
    parser.add_argument("--output", type=Path, default=Path("outputs/json/knowledge_distillation"))
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--workers", type=worker_count, default="auto",
                        help="Automatic scheduling (default) or an explicit positive process limit.")
    parser.add_argument("--verification", choices=("strict", "balanced", "fast"), default="strict",
                        help="Review every batch, only flagged batches, or screen once.")
    parser.add_argument("--refresh-facts", action="store_true")
    parser.add_argument("--skip-ocr", action="store_true")
    parser.add_argument("--ocr-dpi", type=int, default=150)
    profile = parser.add_mutually_exclusive_group()
    profile.add_argument("--config", type=Path)
    profile.add_argument("--preset", choices=["sofc"], help="Use a bundled material catalog for a bare PDF folder.")
    location.add_argument("--archive", type=Path, help="ZIP with root papers and local supplements")
    parser.add_argument("--cache-dir", type=Path, help="Optional persistent private reader cache outside the output")
    parser.add_argument("--test-adapter", action="store_true",
                        help="Developer tests only. Requires an explicit DISTILL_PDF_READER and labels results test-only.")
    args = parser.parse_args()
    if args.archive or args.pdf_dir:
        from preflight_reader import check_mode
        check_mode(args.test_adapter)
        from unified_extraction import extract
        return extract(args, parser, run_pipeline)
    root = (args.pdf_dir or args.root).resolve()
    if not root.is_dir():
        parser.error("The input directory must exist.")
    output = (root / args.output).resolve() if not args.output.is_absolute() else args.output.resolve()
    try:
        output_relative = output.relative_to(root)
    except ValueError as exc:
        raise SystemExit("The output directory must be inside the workspace root for OCR integration.") from exc

    from experimental_batch import exclusive_batch
    output.mkdir(parents=True, exist_ok=True)
    with exclusive_batch(output, ".pipeline.lock"):
        run_pipeline(args, parser, root, output, output_relative)


def run_pipeline(args, parser, root, output, output_relative):
    script_dir = Path(__file__).resolve().parent
    if args.preset and not args.pdf_dir:
        parser.error("--preset is used with --pdf-dir")
    if args.pdf_dir:
        if output == root:
            parser.error("The PDF input and output directories must be different.")
        source = (script_dir.parent / "examples" / args.preset / "config/research-corpus.json"
                  if args.preset else (args.config.resolve() if args.config else root / "config/research-corpus.json"))
        if not source.is_file():
            parser.error("Select a property catalog with --config or --preset sofc.")
        args.config = folder_profile(source, root, output)
    python = sys.executable
    distill = script_dir / "distill_complete_knowledge_base.py"
    tabular = script_dir / "extract_tabular_to_json.py"
    validator = script_dir / "validate_knowledge_distillation.py"
    ocr = script_dir / "ocr_scanned_pdf_pages.ps1"
    schema_source = script_dir.parent / "references" / "knowledge_base.schema.json"
    if schema_source.exists():
        shutil.copyfile(schema_source, output / "knowledge_base.schema.json")

    distill_command = [python, str(distill), "--root", str(root), "--output", str(output_relative),
                       "--workers", str(args.workers)]
    if args.pdf_source_list is not None:
        from corpus_profile import local_path
        selection = local_path(root, str(args.pdf_source_list))
        entries = json.loads(selection.read_text(encoding="utf-8-sig"))
        if not isinstance(entries, list) or not entries:
            parser.error("--pdf-source-list requires a nonempty JSON array")
        # Both indexing passes must process exactly the same selection. Keep
        # this list out of the extraction profile so other PDFs retain their cache.
        snapshot = output / "selected_pdfs.json"
        if selection == snapshot:
            parser.error("The source list must be separate from the generated selected_pdfs.json")
        write_atomic(snapshot, entries)
        distill_command.extend(["--pdf-source-list", snapshot.relative_to(root).as_posix()])
    if args.config:
        config = args.config if args.config.is_absolute() else root / args.config
        distill_command.extend(["--config",str(config)])
    if args.full:
        distill_command.append("--full")
    if args.refresh_facts:
        distill_command.append("--refresh-facts")
    source_config = (root / args.config if args.config else root / "config/research-corpus.json")
    rules = json.loads(source_config.read_text(encoding="utf-8"))["evidence_rules"]
    # Existing copies of the SOFC example predate the semantic-stage switch.
    # Preserve their normal --root invocation when upgrading the installed skill.
    legacy_experiment_profile = (rules.get("extract_reported_full_cell_power") is True
                                 and bool(rules.get("property_catalog", {}).get("targets")))
    semantic = rules.get("read_experimental_pdfs", legacy_experiment_profile)
    if not isinstance(semantic, bool):
        parser.error("evidence_rules.read_experimental_pdfs must be true or false")
    if semantic:
        from experimental_batch import preserve_last_success
        preserve_last_success(output)
        write_atomic(output / "experimental_run_status.json", {"status": "running"})
        write_atomic(output / "experimental_progress.json", {"status": "running", "stage": "indexing"})
        write_atomic(output / "experimental_results.json",
                     {"schema_version": 1, "status": "running", "records": [], "coverage": []})
    try:
        finish_pipeline(args, root, output, output_relative, distill_command, python, tabular, validator, ocr, semantic)
    except (Exception, SystemExit, KeyboardInterrupt) as exc:
        if semantic:
            write_atomic(output / "experimental_run_status.json", {"status": "failed"})
            progress_path = output / "experimental_progress.json"
            progress = json.loads(progress_path.read_text(encoding="utf-8"))
            write_atomic(progress_path, dict(progress, status="failed"))
            state = json.loads((output / "experimental_results.json").read_text(encoding="utf-8"))
            if state.get("status") != "failed":
                write_atomic(output / "experimental_results.json",
                             {"schema_version": 1, "status": "failed", "error": str(exc), "records": [], "coverage": []})
        raise


def finish_pipeline(args, root, output, output_relative, distill_command, python, tabular, validator, ocr, semantic):
    run(distill_command, root)
    # The first pass refreshed the requested inputs. Reconcile OCR and tables
    # incrementally, without reparsing every unchanged PDF a second time.
    distill_command = [arg for arg in distill_command if arg not in {"--full", "--refresh-facts"}]

    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    if args.pdf_dir and manifest["statistics"]["document_records"] == 0:
        raise ValueError("No readable PDF documents in the selected input folder.")
    pending_ocr = manifest["statistics"]["documents_requiring_ocr_or_manual_review"]
    if pending_ocr and not args.skip_ocr:
        if os.name != "nt":
            raise SystemExit(f"{pending_ocr} documents require OCR; automatic OCR is currently available only on Windows.")
        target_path = output / "ocr_targets.json"
        target_count = write_ocr_targets(output / "documents.json", target_path)
        if target_count:
            run(
                [
                    "powershell",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(ocr),
                    "-WorkspaceRoot",
                    str(root),
                    "-DocumentsJson",
                    target_path.relative_to(root).as_posix(),
                    "-OutputJson",
                    (output / "ocr_pages.json").relative_to(root).as_posix(),
                    "-Dpi",
                    str(args.ocr_dpi),
                ],
                root,
            )
            run(distill_command, root)

    run([python, str(tabular), "--root", str(root), "--knowledge-dir", str(output_relative)], root)
    run(distill_command, root)
    validate_command = [python, str(validator), "--root", str(root), "--output", str(output_relative)]
    if args.skip_ocr:
        validate_command.append("--allow-pending-ocr")
    run(validate_command, root)
    if semantic:
        from experimental_batch import run_batch
        manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
        result = run_batch(root, output, manifest, force=args.full, workers=args.workers,
                           verification=args.verification, cache_dir=args.cache_dir,
                           source_order=getattr(args, "source_order", None), test_adapter=args.test_adapter)
        from extract_measurement_series import inventory
        write_atomic(output / "measurement_inventory.json", inventory(result))
        manifest["artifacts"]["measurement_inventory"] = "measurement_inventory.json"
        manifest["artifacts"]["experimental_results"] = "experimental_results.json"
        write_atomic(output / "manifest.json", manifest)
        write_atomic(output / "experimental_run_status.json",
                     {"status": "complete", "artifact": "experimental_results.json", "run_id": result["run_id"]})
        if not args.pdf_dir:
            print(json.dumps({"artifact": str(output / "experimental_results.json"), "records": len(result["records"]),
                          "coverage_pairs": len(result["coverage"])}))


if __name__ == "__main__":
    main()
