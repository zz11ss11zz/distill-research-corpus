"""Rebuild provenance-linked ASR candidates from one completed strict archive run."""

import argparse
from collections import Counter, defaultdict
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys

from evidence_audit import digest, write_atomic
from extract_measurement_series import check, reconcile, verified
from sofc_asr_sources import sample_index, table_series, UNIT, normal
from sofc_asr_text import printed_series


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def check_batch(archive, docs, batch, status):
    check(
        batch["status"] == status["status"] == "complete"
        and batch["verification"] == "strict"
        and batch["run_id"] == status["run_id"],
        "Expected a completed strict run with matching ID",
    )
    expected = {r["sha256"] for r in archive["entries"] if r["role"] == "paper"}
    runs = batch["paper_runs"]
    check(
        expected
        and len(runs) == len(docs) == len(expected)
        and expected == {d["sha256"].lower() for d in docs}
        and expected == {r["source_sha256"].lower() for r in runs if r["status"] in ("read", "cached")},
        "Archive, index and reader sources differ",
    )


def protocol(text):
    text = normal(text).replace("1⁄4", "=").replace("¼", "=")
    tags = {}
    po = re.search(r"\bP\s*O\s*2\s*=\s*([\d.:]+)\s*atm", text, re.I)
    if po and re.fullmatch(r"\d+(?:[.:]\d+)?", po[1]):
        tags["oxygen_partial_pressure_atm"] = float(po[1].replace(":", "."))
    if re.search(r"flowing air|CO\s*2[- ]*free air", text, re.I):
        tags["gas"] = "air"
    if re.search(r"\bsymmetr(?:ic|ical) cell", text, re.I):
        tags["geometry"] = "symmetric"
    if re.search(r"\b(?:full|single)[- ]cell", text, re.I):
        tags["geometry"] = "full"
    return tags


def compatible(descriptions):
    values = defaultdict(set)
    for text in descriptions:
        for key, val in protocol(text).items():
            values[key].add(val)
    return all(len(s) == 1 for s in values.values())


def collect(root, archive, docs, batch, inferred=None):
    from sofc_asr_plots import plot_series

    samples, pending = inferred if inferred is not None else sample_index(root, docs, archive["entries"])
    tables, issues = table_series(root, docs, archive["entries"], samples)
    pending.extend(issues)
    graphs, issues = plot_series(root, docs, samples)
    pending.extend(issues)
    printed, issues, other = printed_series(docs, samples, batch["records"])
    pending.extend(issues)
    points = []
    intervals = [
        r for r in other if r.get("result_kind") == "interval" and isinstance(r.get("value"), list)
    ]
    for source, labels in samples.items():
        for label, descriptor in labels.items():
            key = source, label
            text = printed[key]
            selected_tables = [t for t in tables if (t["source"], t["sample"]) == key]
            selected_plots = [s for s in graphs if (s["source"], s["sample"]) == key]
            contexts = (
                [p["evidence"] for p in text]
                + [t["conditions"]["caption"] for t in selected_tables]
                + [g["plot"]["caption"] for g in selected_plots]
            )
            if (
                len(selected_tables) > 1
                or len(selected_plots) > 1
                or len({p["temperature_C"] for p in text}) != len(text)
                or not compatible(contexts)
            ):
                pending.append(
                    dict(
                        source=source,
                        sample=label,
                        reason="separate protocols or ambiguous series",
                        printed=text,
                    )
                )
                continue
            tabulated, markers = [], []
            for t in selected_tables:
                for p in t["points"]:
                    tabulated.append(
                        dict(
                            p,
                            acquisition="author_source_data",
                            page=t["page"],
                            table_sha256=t["table"],
                            error_type=t["error_type"],
                            conditions=t["conditions"],
                            locator=f"{t['locator']} {p['x_cell']}/{p['value_cell']}",
                        )
                    )
                pending.extend(
                    dict(issue, source=source, sample=label, sheet=t["sheet"]) for issue in t["pending"]
                )
            for g in selected_plots:
                for p in g["points"]:
                    caption = g["plot"]["caption"]
                    context = caption + " " + g["plot"].get("range_evidence", {}).get("quote", "")
                    markers.append(
                        dict(
                            p,
                            conditions=dict(caption=caption, **protocol(context)),
                            object_index=g["plot"]["object_index"],
                        )
                    )
            merged, _ = reconcile(text, tabulated, markers)
            if not merged:
                pending.append(dict(source=source, sample=label, reason="no supported baseline series"))
            for p in merged:
                p.update(
                    sample=label,
                    formula=descriptor["formula"],
                    property="ASR",
                    measured_quantity="polarization_resistance",
                    unit=UNIT,
                    source_sha256=source,
                    comparison_status="comparison_not_assessed",
                    ranking_eligible=False,
                    normalization_applied=False,
                    verification_status="machine_candidate",
                )
                p["conditions"] = dict(p["conditions"], temperature_C=p["temperature_C"])
                if p["acquisition"] == "graph_estimate":
                    for interval in intervals:
                        if (
                            interval["source"] == source
                            and interval["sample"] == label
                            and isinstance(interval["temperature_C"], (float, int))
                            and abs(interval["temperature_C"] - p["temperature_C"])
                            <= p["temperature_uncertainty_C"]
                        ):
                            p.setdefault("intervals_to_check", []).append(interval["id"])
                points.append(p)
    counts = dict(Counter(p["acquisition"] for p in points))
    summary = dict(
        papers=len(docs),
        target_samples=sum(map(len, samples.values())),
        samples_with_points=len({(p["source_sha256"], p["sample"]) for p in points}),
        unique_points=len(points),
        by_acquisition=counts,
        alternate_reports=sum(len(p["alternatives"]) for p in points),
        printed_with_reader_link=sum(bool(p.get("observation_ids")) for p in points),
        pending_items=len(pending),
        other_reader_records=len(other),
    )
    return dict(
        schema_version=1,
        skill_version=(Path(__file__).resolve().parents[1] / "VERSION").read_text().strip(),
        base_run_id=batch["run_id"],
        base_digest=digest(batch),
        archive_sha256=archive["sha256"],
        status="candidates_extracted",
        scope="Primary ASR temperature series only. All candidates require source review.",
        summary=summary,
        samples=samples,
        points=points,
        table_evidence=tables,
        plot_evidence=graphs,
        pending=pending,
        reported_intervals=intervals,
        other_asr_records=other,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()
    if not importlib.util.find_spec("rapidocr_onnxruntime"):
        env = Path(__file__).resolve().parents[1] / ".venv"
        python = env / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
        if python.is_file() and Path(sys.prefix).resolve() != env.resolve():
            subprocess.run([str(python), "-E", "-s", "-B", __file__, *sys.argv[1:]], check=True)
            return
        parser.error("Install requirements-vision.txt in the skill's virtual environment")
    root = args.root.resolve()
    results = root / "results"
    archive = read(root / "archive.json")
    docs = read(results / "documents.json")
    batch = read(results / "experimental_results.json")
    check_batch(archive, docs, batch, read(results / "experimental_run_status.json"))
    for row in archive["entries"]:
        if row["status"] == "staged":
            verified(root, row)
    dest = root / "asr_points.json"
    payload = collect(root, archive, docs, batch)
    if args.validate_only:
        check(digest(read(dest)) == digest(payload), "Automatic point output differs from source replay")
    else:
        write_atomic(dest, payload)
    print(json.dumps(payload["summary"]))


if __name__ == "__main__":
    main()
