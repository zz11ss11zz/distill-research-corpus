"""Local framed chart recovery and reconciliation with source-specific observations."""

import re
from io import BytesIO
from zipfile import ZipFile

import numpy as np
import pypdfium2 as pdf
from PIL import Image
from rapidocr_onnxruntime import RapidOCR

from axis_markers import read_axes, traces, measure
from evidence_audit import digest
from extract_measurement_series import verified
from sofc_asr_plots import bitmap_panels, rects
from sofc_asr_sources import normal, compact, EXCLUDE
from sofc_si import sample_names

UNITS = {"conductivity": "S/cm", "Dchem": "cm²/s", "kchem": "cm/s"}


def candidates(root, docs, support):
    for doc in docs:
        sha = doc["sha256"].lower()
        with pdf.PdfDocument(verified(root, doc)) as pdfdoc:
            for i in range(len(pdfdoc)):
                pg = pdfdoc[i]
                text = pg.get_textpage().get_text_bounded().replace("\r", "")
                heads = list(re.finditer(r"(?im)^\s*Fig(?:ure)?\.?\s*(\d+)\.?\s+", text))
                if len(heads) != 1:
                    continue
                for head in heads:
                    cap = normal(text[head.start() : head.start() + 420])
                    cap = re.split(
                        r"\b(?:Downloaded from|Published on|This journal|Open Access Article)\b", cap
                    )[0]
                    if not re.search(
                        r"electrical conductivity|oxygen transport|(?:bulk )?diffusion coefficient",
                        cap,
                        re.I,
                    ):
                        continue
                    for idx, im, box in bitmap_panels(pg):
                        yield (
                            dict(
                                source_sha256=sha,
                                page=i + 1,
                                figure="Fig. " + head[1],
                                caption=cap,
                                bitmap_index=idx,
                            ),
                            im,
                            box,
                        )
    for fig in support["figures"]:
        cap = fig["caption"]
        match = re.search(r"\bFig(?:ure)?\.?\s*(S\d+)", cap, re.I)
        if not match or not re.search(r"conductivity|oxygen transport", cap, re.I):
            continue
        meta = {k: v for k, v in fig.items() if k != "path"}
        meta.update(figure="Fig. " + match[1], caption=cap.split("Downloaded from")[0].strip())
        if "image" in fig:
            with ZipFile(fig["path"]) as z:
                if fig["image"] not in z.namelist() or z.getinfo(fig["image"]).file_size > 50_000_000:
                    continue
                with Image.open(BytesIO(z.read(fig["image"]))) as pic:
                    if pic.width * pic.height > 20_000_000:
                        continue
                    im = np.asarray(pic.convert("RGB"))
                    for box in sorted(set(rects(im))):
                        yield meta, im, box
        else:
            with pdf.PdfDocument(fig["path"]) as doc:
                for idx, im, box in bitmap_panels(doc[fig["page"] - 1]):
                    yield dict(meta, bitmap_index=idx), im, box


def read_panels(root, docs, mapping, support, existing):
    reader = None
    series, issues = [], []
    for meta, im, box in candidates(root, docs, support):
        sha, cap = meta["source_sha256"], meta["caption"]
        loc = dict(meta, frame_px=list(box))
        # Fitted ECR coefficients at actual markers are experimental derivatives.
        # This exception does not admit arbitrary fitted curves or predictions.
        screen = re.sub(r"\bderived from ECR fitting\b", "", cap, flags=re.I)
        if EXCLUDE.search(screen) or re.search(
            r"tracer|comparison with|previous studies|theoretical", cap, re.I
        ):
            continue
        names = sample_names(cap, mapping[sha])
        if not names:
            issues.append(dict(loc, reason="caption lacks a source-specific sample"))
            continue
        if not meta.get("supplement_sha256") and any(
            old["source_sha256"] == sha
            and old["page"] == meta["page"]
            and list(old.get("frame_px", [])) == list(box)
            for old in existing
        ):
            continue
        if reader is None:
            reader = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)
        try:
            axes, labels = read_axes(im, box, reader)
            dual = "right" in axes
            if dual and not re.search(r"\bECR\b", cap):
                raise ValueError("unconfirmed chemical transport protocol")
            if not dual and not re.search("conductivity", cap, re.I):
                raise ValueError("unconfirmed conductivity panel")
            parts = re.split(r"\(([a-z])\)\s+", cap)
            letters = [
                a
                for a, part in zip(parts[1::2], parts[2::2])
                if re.search("diffusion coefficient" if dual else "conductivity", part, re.I)
            ]
            figure = meta["figure"] + (letters[0] if len(letters) == 1 else "")
            detected = traces(im, box, axes, labels, names)
            frame = []
            for kind, info, marks in detected:
                sample = info["sample"]
                plot = dict(loc, figure=figure, axes=axes)
                conditions = dict(caption=cap)
                if dual:
                    conditions.update(method="ECR", quantity_basis=kind)
                if "atmosphere" in info:
                    conditions["atmosphere"] = info["atmosphere"]
                points = []
                for mark in marks:
                    point = measure(box, axes, info, mark)
                    point.update(
                        kind=kind,
                        sample=sample,
                        source_sha256=sha,
                        page=meta["page"],
                        evidence_type="author_ECR_fit_marker" if dual else "experimental_marker",
                        locator=figure,
                        unit=UNITS[kind],
                        conditions=conditions,
                    )
                    if "supplement_sha256" in meta:
                        point.update(supplement_sha256=meta["supplement_sha256"], locator="SI " + figure)
                    if point["value"] <= point["reading_uncertainty"]:
                        point["check_results"] = ["signal_near_axis_resolution"]
                    points.append(point)
                frame.append(
                    dict(loc, figure=figure, kind=kind, sample=sample, plot=plot, trace=info, points=points)
                )
            series.extend(frame)
        except (ValueError, KeyError) as exc:
            if str(exc) != "unrecognized temperature units":
                issues.append(dict(loc, reason=str(exc)))
    return series, issues


def same_context(p, q):
    if (p["source_sha256"], p["sample"], p["kind"]) != (q["source_sha256"], q["sample"], q["kind"]):
        return False
    if q.get("acquisition") != "pdf_reported":
        return False
    unit = compact(q["unit"]).lower().replace("−", "-").replace("·", "").replace("^", "")
    allowed = {"conductivity": {"s/cm", "scm-1"}, "Dchem": {"cm2/s", "cm2s-1"}, "kchem": {"cm/s", "cms-1"}}
    if unit not in allowed[p["kind"]]:
        return False
    pc, qc = p["conditions"], q["conditions"]
    if p.get("supplement_sha256") or "atmosphere" in pc:
        return False
    if p["kind"] != "conductivity" and not re.search(
        r"\bECR\b|conductivity relaxation", str(qc.get("method", "")), re.I
    ):
        return False
    temp = q.get("temperature_C")
    if temp is None and p["kind"] in ("Dchem", "kchem"):
        temp = qc.get("associated_relaxation_temperature_C", qc.get("associated_ECR_curve_temperature_C"))
    return type(temp) in (int, float) and abs(temp - p["temperature_C"]) <= p["temperature_uncertainty_C"]


def reconcile_panels(recovered, series, mapping):
    """Keep measured text, pixel estimates and provenance distinct; only link one-to-one overlaps."""
    points = recovered["points"]
    matches = []
    for s in series:
        for marker in s["points"]:
            options = [q for q in points if same_context(marker, q)]
            matches.append((marker, options))
    from collections import Counter

    uses = Counter(q["id"] for _, options in matches for q in options)
    for marker, options in matches:
        if len(options) > 1 or any(uses[q["id"]] > 1 for q in options):
            recovered["pending"].append(
                dict(marker=marker, reason="ambiguous printed marker correspondence")
            )
            continue
        if options:
            q = options[0]
            if abs(q["value"] - marker["value"]) <= marker["reading_uncertainty"]:
                if q.get("temperature_C") is None:
                    marker["temperature_basis"] = "associated ECR condition, consistent with marker"
                q.setdefault("alternatives", []).append(dict(marker, comparison="overlap"))
                marker["linked_point_id"] = q["id"]
                continue
            recovered["conflicts"].append(
                dict(
                    reason="marker outside printed value tolerance",
                    printed_id=q["id"],
                    marker=marker.copy(),
                )
            )
        point = dict(
            marker,
            id="m-" + digest(marker)[:20],
            source_role="target_paper",
            comparison_status="comparison_not_assessed",
            normalization_applied=False,
            ranking_eligible=False,
            formula=mapping[marker["source_sha256"]][marker["sample"]]["formula"],
        )
        marker["linked_point_id"] = point["id"]
        points.append(point)
    recovered["plot_evidence"].extend(series)
