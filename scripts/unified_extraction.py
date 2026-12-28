"""One SOFC entry point. Keep intermediate documents in a temporary workspace."""
import json
import re
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from evidence_audit import write_atomic
from run_sofc_archive import stage


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def infer_samples(docs, records):
    """Resolve labels independently in each paper, without using filenames."""
    from discover_properties import FORMULA
    from sofc_property_tables import composition
    from sofc_asr_sources import normal
    mapping, pending = {}, []
    for doc in docs:
        sha = doc["sha256"].lower()
        definitions = defaultdict(set)
        observed = set()
        samples = [normal(r["sample"]) for r in records if r["source_sha256"].lower() == sha]
        body = " ".join(normal(p["text"]) for p in doc["pages"])
        # A fractional site group belongs to the formula, not a sample alias.
        # Keep it as printed. Never expand it into rounded stoichiometry.
        grouped = re.compile(r"(\((?:[A-Z][a-z]?){2,}\)\d+/\d+(?:[A-Z][a-z]?\d*)+O\d+)")
        alias = re.compile(r"\s*(?:[+−–-]\s*[δd])?\s*\(([A-Z][a-zA-Z0-9-]{1,23})\)")
        for i, text in enumerate([*samples, body]):
            # Variable compositions need the reported parameter as well as the
            # alias. Do not evaluate the formula or guess x from a label.
            for variable in re.finditer(
                    r"([A-Z][a-z]?1[-−]x[A-Z][a-z]?x(?:[A-Z][a-z]?\d*)+O\d+(?:[−-]δ)?)"
                    r"\s*\(x\s*=\s*(0\.\d+),\s*([A-Z][A-Za-z0-9-]+)\)",text):
                expr,value,name=variable.groups()
                formula=expr+" (x = "+value+")"
                src=body.replace("−","-")
                if (re.search(r"(?<!\w)"+re.escape(name)+r"(?!\w)",body)
                        and re.search(re.escape(expr.replace("−","-"))+
                                      r"\s*\(x\s*=\s*(?:[\d.]+,\s*)*"+re.escape(value)+r"(?=[,)])",src)):
                    definitions[name].add(formula)
                    observed.add(formula)
            for m in grouped.finditer(text):
                label = alias.match(text[m.end():])
                if label:
                    definitions[label[1]].add(m[1])
                    if i < len(samples):
                        observed.add(m[1])
            for m in FORMULA.finditer(text):
                formula = m.group()
                if not composition(formula):
                    continue
                if i < len(samples):
                    observed.add(formula)
                suffix = text[m.end():]
                label = alias.match(suffix)
                if label and label[1] not in {"XRD", "SEM", "EIS", "SOFC", "TGA", "ECR", "TEM"}:
                    definitions[label[1]].add(formula)
        labels = {}
        bound = set()
        for label, formulas in sorted(definitions.items()):
            if len(formulas) != 1:
                pending.append(dict(source=sha, sample=label, reason="ambiguous composition"))
                continue
            formula = next(iter(formulas))
            if samples and formula not in observed and not any(
                    re.search(r"(?<![\w-])" + re.escape(label) + r"(?![\w-])", sample) for sample in samples):
                continue
            bound.add(formula)
            labels[label] = dict(sample=label, formula=formula, definition_sources=[sha])
        for formula in sorted(observed - bound):
            labels.setdefault(formula, dict(sample=formula, formula=formula, definition_sources=[sha]))
        mapping[sha] = labels
    # The legacy table adapter has a shared label registry. Never cross-bind two formulas.
    registry = defaultdict(set)
    for entries in mapping.values():
        for label, entry in entries.items():
            registry[label].add(composition(entry["formula"]) or entry["formula"])
    for sha, entries in mapping.items():
        for label in list(entries):
            if len(registry[label]) > 1:
                pending.append(dict(source=sha, sample=label, reason="same label, different papers and formulas"))
                del entries[label]
        if not entries:
            pending.append(dict(source=sha, reason="no unambiguous formula, retain original reader samples"))
    return mapping, pending


def recover(root, archive, docs, batch):
    from discover_asr import collect
    from discover_properties import assemble, example_protocols, property_plots, supplements
    for doc in docs:
        for page in doc["pages"]:
            page["text"] = re.sub(r"(?<=O3-)\uf064", "δ", page["text"])
            page["text"] = re.sub(r"\uf057(?=\s*cm)", "Ω", page["text"])
    mapping, pending = infer_samples(docs, batch["records"])
    asr = collect(root, archive, docs, batch, inferred=(mapping, pending))
    from sofc_si import extract_support
    support = extract_support(root, archive, docs, mapping)
    tables, inventory, issues = supplements(root, archive, docs, mapping, support["audit"])
    for p in support["points"]:
        if not any(all(p.get(k)==old.get(k) for k in
                   ("supplement_sha256","sample","kind","unit","value","locator","temperature_C")) for old in tables):
            tables.append(p)
    issues.extend(support["pending"])
    for item in inventory:
        item.update(support["audit"].get(item.get("sha256"), {}))
    plots, missing = property_plots(root, docs, mapping)
    from marker_panels import read_panels
    recovered_panels, diagnostics = read_panels(root, docs, mapping, support, plots)
    recovered = assemble(asr, batch, docs, plots, tables, inventory, issues + missing + diagnostics,
                         example_protocols(root, archive, mapping))
    from marker_panels import reconcile_panels
    reconcile_panels(recovered, recovered_panels, mapping)
    from sofc_chart_panels import gather, reconcile
    charts = gather(root, docs, mapping, asr["plot_evidence"])
    reconcile(charts, recovered, mapping)
    from electrochem_panels import gather as electrochemical_charts
    ivp, impedance = electrochemical_charts(root, docs, support, mapping, recovered)
    for s in charts["arrhenius"]:
        s["source"] = s["source_sha256"]
        s["plot"] = {k:s[k] for k in ("page","figure","bitmap_index","frame_px","axes")}
    # Keep each source observation once. Linked plot/table evidence supplements its record.
    by_id = {r["observation_id"]: r for r in batch["records"]}
    links = defaultdict(list)
    for point in recovered["points"]:
        for oid in point.get("observation_ids", []):
            if oid in by_id:
                links[oid].append(point["id"])
    for oid, row in by_id.items():
        if links.get(oid):
            row["point_ids"] = links[oid]
    # Numeric observations are indexed directly, even without a formula, or when
    # the narrower series recognizer cannot pair the printed values across sentences.
    scalar_ids = [oid for oid, r in by_id.items() if r["result_kind"] == "scalar"]
    extra = [p["id"] for p in recovered["points"] if not p.get("observation_ids")]
    batch["measurements"] = dict(
        scalar_observation_ids=scalar_ids, samples=mapping, unlinked_point_ids=extra,
        supporting_tables=support["tables"],
        asr_table_evidence=asr["table_evidence"], asr_plot_evidence=asr["plot_evidence"]+charts["arrhenius"],
        asr_time_series=charts["stability"], asr_bars=charts["bars"], curve_evidence=charts["curves"],
        ivp_evidence=ivp, impedance_evidence=impedance,
        reported_intervals=asr["reported_intervals"],
        **{k: recovered[k] for k in ("points", "author_fitted_components", "activation_energies",
                                    "supplement_inventory", "plot_evidence", "conflicts", "pending")})
    curves = charts["curves"]
    proof = [point["separation"] for group in impedance for point in group["points"] if "separation" in point]
    batch["summary"].update(
        separated_impedance_symbols=sum("previous_pixel" not in p for p in proof),
        recentered_impedance_symbols=sum("previous_pixel" in p for p in proof),
        impedance_bands_without_symbol=sum(
            not band.get("intersecting_symbols") for group in impedance for band in group.get("visible_bands", [])
        ),
        ecr_partial_bounds=sum(len(s.get("visibility", {}).get("partial_ink", [])) for s in curves),
        ecr_occlusions=sum(len(s.get("visibility", {}).get("occlusions", [])) for s in curves),
        ecr_rendered_path_vertices=sum(
            len(s["samples"]) for s in curves if s.get("acquisition") == "pdf_path_vertices"
        ),
        ecr_covered_path_vertices=sum(s["trace"].get("covered_vertices", 0) for s in curves),
    )
    batch["summary"].update(asr_chart_markers=sum(len(s["points"]) for s in charts["arrhenius"]),
                            asr_time_markers=sum(len(s["points"]) for s in charts["stability"]),
                            asr_bars=sum(len(s["points"]) for s in charts["bars"]),
                            curve_series=len(charts["curves"]),
                            ivp_series=len(ivp), ivp_pairs=sum(len(s["pairs"]) for s in ivp),
                            impedance_series=len(impedance),
                            impedance_symbols=sum(len(s["points"]) for s in impedance),
                            nyquist_marker_series=sum(s["kind"]=="Nyquist" and bool(s["points"]) for s in impedance),
                            impedance_band_intervals=sum(len(s.get("visible_bands", [])) for s in impedance),
                            bode_phase_series=sum(s["kind"]=="Bode_phase" for s in impedance),
                            overlap_samples=sum(s["trace"].get("overlap_audit", {}).get("additional_samples", 0)
                                                for s in charts["curves"]),
                            scalar_observations=len(scalar_ids), recovered_points=len(recovered["points"]),
                            unlinked_points=len(extra), conflicts=len(recovered["conflicts"]),
                            pending_items=len(recovered["pending"]))


def remap(obj, paths):
    if isinstance(obj, dict):
        return {k: remap(v, paths) for k, v in obj.items()}
    if isinstance(obj, list):
        return [remap(v, paths) for v in obj]
    return paths.get(obj, obj) if isinstance(obj, str) else obj


def run(args, parser, pipeline, tmp, source, dest):
    root = tmp / "stage"
    selection = None
    if args.pdf_source_list:
        selection = load((source if source.is_dir() else source.parent) / args.pdf_source_list)
        if not isinstance(selection, list) or not selection or any(not isinstance(s, str) for s in selection):
            parser.error("Expected a nonempty array of relative paper paths")
        selection = {s.replace(chr(92), "/") for s in selection}
    archive_path = source
    if source.is_dir():
        archive_path = tmp / "input.zip"
        with ZipFile(archive_path, "w") as out:
            for path in sorted(source.rglob("*")):
                if path.suffix.lower() not in {".pdf", ".xlsx", ".docx", ".doc", ".xls", ".zip"}:
                    continue
                if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(source):
                    continue
                if path.is_relative_to(tmp) or (dest.parent.is_relative_to(source) and dest.parent != source and path.is_relative_to(dest.parent)):
                    continue
                out.write(path, path.relative_to(source).as_posix())
    stage(archive_path, root, selection, sort_members=True)
    archive = load(root / "archive.json")
    entries = archive["entries"]
    papers = [e for e in entries if e["role"] == "paper"]
    if selection is not None and {e["member"].replace(chr(92), "/") for e in papers} != selection:
        parser.error("Missing or unsafe selection")
    if len({p["member"] for p in papers}) != len(papers):
        parser.error("Duplicate ZIP member names")
    paths = {e["path"]: e["member"] for e in entries if e["status"] == "staged"}
    print("Primary PDFs:", [e["member"] for e in papers if e["status"] == "staged"], flush=True)
    args.source_order = paths
    args.pdf_dir = root
    args.pdf_source_list = Path("papers.json")
    if not args.config:
        args.preset = "sofc"
    output = root / "results"
    output.mkdir()
    try:
        pipeline(args, parser, root, output, Path("results"))
    except (Exception, SystemExit, KeyboardInterrupt):
        state = output / "experimental_results.json"
        if state.exists() and not dest.exists():
            failed = load(state)
            if failed.get("status") == "failed":
                write_atomic(dest, remap(failed, paths))
        raise
    batch = load(output / "experimental_results.json")
    if batch["status"] != "complete":
        raise ValueError("Incomplete paper reading")
    batch["skill_version"] = (Path(__file__).resolve().parents[1] / "VERSION").read_text().strip()
    batch["measurement_inventory"] = load(output / "measurement_inventory.json")
    recover(root, archive, load(output / "documents.json"), batch)
    batch = remap(batch, paths)
    batch["sources"] = [{k: v for k, v in e.items() if k != "path"} for e in entries]
    write_atomic(dest, batch)
    print(json.dumps({"artifact": str(dest), "records": len(batch["records"]),
                      "points": batch["summary"]["recovered_points"]}, ensure_ascii=False))


def extract(args, parser, pipeline):
    try:
        import rapidocr_onnxruntime  # noqa: F401 - check runtime imports before staging
        import cv2  # noqa: F401 - check native dependencies too
    except ImportError:
        parser.error("Install requirements-vision.txt before extracting experimental data")
    from experimental_batch import exclusive_batch
    source = (args.archive or args.pdf_dir).resolve()
    if not (source.is_file() if args.archive else source.is_dir()):
        parser.error("Missing input ZIP or PDF directory")
    base = source.parent if args.archive else source
    directory = (base / args.output).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    dest = directory / "experimental_results.json"
    if args.cache_dir:
        args.cache_dir = args.cache_dir.resolve()
        if args.cache_dir.is_relative_to(directory):
            parser.error("Keep --cache-dir outside the output directory")
        args.cache_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="distill-") as folder:
        tmp = Path(folder)
        with exclusive_batch(args.cache_dir or tmp):
            run(args, parser, pipeline, tmp, source, dest)
