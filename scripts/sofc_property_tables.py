"""Identify original measured columns and local supporting data for target compositions."""

from collections import defaultdict
from decimal import Decimal
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile
import pypdfium2 as pf
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from extract_measurement_series import verified
from property_supplements import is_number, labels
from sofc_asr_sources import normal, compact, inspect_zip, EXCLUDE, ERR, TEMP, docx_text, UNIT


def composition(raw):
    text = re.sub(r"[-−–]δ$", "", compact(raw))
    tokens = re.findall(r"([A-Z][a-z]?)(\d+(?:\.\d+)?)?", text)
    if len(tokens) < 3 or "".join(a + n for a, n in tokens) != text:
        return None
    if len(set(a for a, n in tokens)) != len(tokens) or not any(a == "O" for a, n in tokens):
        return None
    if any(n.startswith("0") and not n.startswith("0.") for a, n in tokens if n):
        return None
    return tuple(sorted((a, Decimal(n or "1")) for a, n in tokens))


def registry(mapping):
    index = defaultdict(set)
    for samples in mapping.values():
        for name, s in samples.items():
            key = composition(s["formula"])
            if key:
                index[key].add(name)
    return {key: next(iter(names)) for key, names in index.items() if len(names) == 1}


def measured_column(header):
    s = normal(header)
    if EXCLUDE.search(s) or re.search(r"δP|optimal|calculation|theor|literature", s, re.I):
        return None
    if re.search(r"δM\b|measured oxygen (?:vacan|nonstoich)", s, re.I):
        return "delta"
    if re.search(r"\b(?:ASPR|ASR|Rp)\b.*Ω\s*[·.]?\s*cm2", s, re.I):
        return "ASR"
    if re.search(r"electrical conductivity.*S\s*/?\s*cm", s):
        return "conductivity"
    if re.search(r"\bDchem\b.*cm2", s, re.I):
        return "Dchem"
    if re.search(r"\bkchem\b.*cm(?!2)", s, re.I):
        return "kchem"
    return None


def captions(title, entry, docs):
    fig = re.fullmatch(r"fig(?:ure)?[. _-]*(\d+)[ _-]*([a-z])", title.strip(), re.I)
    if not fig:
        return []
    article = re.search(r"(\d{5})_(\d{4})_(\d+)_MOESM", entry["member"], re.I)
    hits = []
    for doc in docs:
        if article:
            prefix, year, number = article.groups()
            if f"s{prefix}-0{year[-2:]}-{number}-" not in compact(doc["pages"][0]["text"]):
                continue
        for p in doc["pages"]:
            text = normal(p["text"])
            for m in re.finditer(r"\bFig(?:ure)?\.?\s*" + fig[1] + r"(?:\s*\||\.\s+|\s+(?=[A-Z(]))", text):
                cap = re.split(r"\bFig(?:ure)?\.?\s*\d", text[m.end() : m.end() + 900], maxsplit=1)[0]
                if not re.search(r"(?:\s|\()" + fig[2].lower() + r"(?:\)|\s|,)", cap):
                    continue
                if not re.search(r"measur|experiment|tested|titration", cap, re.I):
                    continue
                hits.append((doc["sha256"].lower(), p["page"], m[0] + cap, fig[2].lower()))
    return hits


def panel_temperature(cap, panel):
    # Respect subpanel scope. A temperature in another panel is not evidence.
    values = set()
    for m in re.finditer(r"(?:^|\s)\(?([a-z](?:,\s*[a-z])*)\)?\s+(?=[A-Z])", cap):
        if panel not in m[1]:
            continue
        section = re.split(r"\s+[a-z]\s+(?=[A-Z])", cap[m.end() : m.end() + 300], maxsplit=1)[0]
        values.update(float(s) for s in re.findall(r"\bat\s+(\d+(?:\.\d+)?)\s*°\s*C", section, re.I))
    return next(iter(values)) if len(values) == 1 else None


def sheet_data(ws, entry, docs, mapping, index, issues):
    if ws.sheet_state != "visible" or (ws.max_row or 0) > 1000000 or (ws.max_column or 0) > 512:
        issues.append(dict(sheet=ws.title, reason="hidden or oversize sheet"))
        return []
    headers = list(ws.iter_rows(max_row=5, values_only=True))
    hits = captions(ws.title, entry, docs)
    if len(hits) != 1:
        return []
    sha, page, cap, panel = hits[0]
    for n, row in enumerate(headers, 1):
        temp = [(i, TEMP.fullmatch(normal(a))) for i, a in enumerate(row) if TEMP.fullmatch(normal(a))]
        formulas = [
            i
            for i, h in enumerate(row)
            if re.fullmatch(r"perovskites?|formula|composition|sample|material", normal(h), re.I)
        ]
        if len(temp) + len(formulas) != 1:
            continue
        cols = [(j, measured_column(h)) for j, h in enumerate(row) if measured_column(h)]
        if not cols:
            continue
        if EXCLUDE.search(" ".join(normal(v) for head in headers[: n - 1] for v in head)):
            continue
        names = {normal(s) for head in headers[: n - 1] for s in head if normal(s) in mapping[sha]}
        if temp and (len(names) != 1 or next(iter(names)) not in cap):
            continue
        fixed = panel_temperature(cap, panel) if formulas else None
        if formulas and (fixed is None or not re.search(r"\(" + panel + r"\)\s*measured", cap, re.I)):
            continue
        result = []
        for pos, data in enumerate(ws.iter_rows(min_row=n + 1, values_only=True), n + 1):
            if pos > 1000000:
                raise ValueError("too many rows")

            def at(i):
                return data[i] if i < len(data) else None

            key = temp[0][0] if temp else formulas[0]
            if temp:
                name = next(iter(names))
                if not is_number(at(key)):
                    continue
                t = at(key) - (273.15 if temp[0][1][1].upper() == "K" else 0)
            else:
                name = index.get(composition(at(key)))
                t = fixed
                if not name:
                    continue
            for j, kind in cols:
                err = j + 1 if j + 1 < len(row) and ERR.fullmatch(normal(row[j + 1])) else None
                e = at(err) if err is not None else None
                address = get_column_letter(j + 1) + str(pos)
                if (
                    not is_number(at(j))
                    or (kind != "delta" and at(j) <= 0)
                    or (e is not None and (not is_number(e) or e < 0))
                ):
                    issues.append(
                        dict(sheet=ws.title, cell=address, reason="invalid measurement, formula or error")
                    )
                    continue
                result.append(
                    dict(
                        sample=name,
                        kind=kind,
                        temperature_C=t,
                        value=at(j),
                        author_error=e,
                        error_cell=get_column_letter(err + 1) + str(pos) if err is not None else None,
                        source_sha256=sha,
                        page=page,
                        supplement_sha256=entry["sha256"],
                        sheet=ws.title,
                        locator=ws.title + "!" + address,
                        header=row[j],
                        coordinate_cell=get_column_letter(key + 1) + str(pos),
                        formula_as_printed=at(key) if formulas else None,
                        acquisition="author_source_data",
                        conditions=dict(
                            caption=cap,
                            temperature_basis="caption" if formulas else "column",
                            error_type="SD" if re.search(r"\bS\.?\s*D\b", cap) else "as reported",
                        ),
                    )
                )
        return result
    return []


def word_data(path, entry, mapping, index, inventory, binding=None):
    # XML size / doctype and macro checks are shared with sample discovery.
    docx_text(path)
    with ZipFile(path) as z:
        xml = ET.fromstring(z.read("word/document.xml"))

    def txt(el):
        return normal("".join(t.text or "" for t in el.iterfind(".//{*}t")))

    parents = [
        sha
        for sha, ss in mapping.items()
        if any(entry["sha256"] in s["definition_sources"] for s in ss.values())
    ]
    if binding is not None:
        parent = binding.get("parent_sha256")
        parents = [parent] if parent and (not parents or parents == [parent]) else []
    cap = ""
    out = []
    for el in xml.find("{*}body"):
        if el.tag.endswith("}p") and txt(el):
            cap = txt(el)
        if not el.tag.endswith("}tbl"):
            continue
        table = [[txt(tc) for tc in tr.findall("{*}tc")] for tr in el.findall("{*}tr")]
        inventory.append(dict(table=cap[:160], rows=len(table)))
        if len(parents) != 1 or len(table) < 2 or not re.match(r"Table S\d+", cap) or EXCLUDE.search(cap):
            continue
        sha = parents[0]
        head = table[0]

        def point(name, kind, value, unit, row, col, **kw):
            if name in mapping[sha] and re.fullmatch(r"-?\d+(?:\.\d+)?", value):
                out.append(
                    dict(
                        source_sha256=sha,
                        supplement_sha256=entry["sha256"],
                        sample=name,
                        kind=kind,
                        value=float(value),
                        unit=unit,
                        locator=cap.split(".")[0] + f" row {row} col {col}",
                        conditions=dict(caption=cap),
                        **kw,
                    )
                )

        if "δ" in head and re.search("titrat", cap, re.I):
            j = head.index("δ")
            for i, row in enumerate(table[1:], 2):
                if len(row) == len(head):
                    point(
                        row[0],
                        "delta",
                        row[j],
                        "1",
                        i,
                        j + 1,
                        acquisition="author_table",
                        temperature_C=None,
                        temperature_description="room temperature" if "room temperature" in cap else None,
                    )
        elif "Rct" in table[1] and "Rd" in table[1] and "Ω" in head[0] and "cm2" in head[0]:
            temps = [re.fullmatch(r"(\d+)\s*°C", s) for s in head[1:]]
            components = table[1][1:]
            if not temps or not all(temps) or components != ["Rct", "Rd"] * len(temps):
                continue
            for i, row in enumerate(table[2:], 3):
                if len(row) != len(components) + 1:
                    continue
                for j, kind in enumerate(components):
                    point(
                        row[0],
                        kind,
                        row[j + 1],
                        UNIT,
                        i,
                        j + 2,
                        acquisition="author_fitted_component",
                        temperature_C=int(temps[j // 2][1]),
                    )
        elif "Rietveld" in cap:
            for i, row in enumerate(table[1:], 2):
                if not row or not re.search(r"Cell parameters.*Å", row[0], re.I):
                    continue
                for j, s in enumerate(row[1 : len(head)], 1):
                    val = re.search(r"a\s*=\s*b\s*=\s*c\s*=\s*(\d+\.\d+)", s)
                    if val:
                        point(
                            index.get(composition(head[j])),
                            "lattice_a",
                            val[1],
                            "Å",
                            i,
                            j + 1,
                            acquisition="author_refinement",
                            temperature_C=None,
                        )
    return out


def original_lattice_rows(text, sha, mapping, index):
    # These supplementary tables can mix measurements and literature in adjacent rows.
    title = re.search(r"(?:Supplementary )?Table\s+(S\d+)\b", text, re.I)
    if not title:
        return
    if re.search(r"Lattice parameter\s*\(Å\)\s*References", text, re.I):
        pattern = r"(?<!\S)([A-Z][A-Za-z\d.]+O\d+(?:[−-]δ)?)\s+(\d+\.\d+)(\(\d+\))?\s+This work\b"
        for match in re.finditer(pattern, text):
            name = index.get(composition(match[1]))
            if name:
                yield name, match[2], title[1], match[0], "This work"
    if re.search(r"XRD refinement details", text, re.I):
        for match in re.finditer(r"\b([A-Z][A-Za-z0-9-]+),\s*a\s*=\s*(\d+\.\d+)(\(\d+\))?\s*Å", text):
            if match[1] in mapping[sha]:
                yield match[1], match[2], title[1], match[0], "XRD refinement"


def conductivity_bars(pg, text, index):
    """Read isolated horizontal bars on a confirmed log conductivity axis."""
    import cv2
    import numpy as np
    from rapidocr_onnxruntime import RapidOCR
    from sofc_asr_plots import groups

    caption = re.search(
        r"(?:Supplementary )?Fig(?:ure)?\.?\s*(S\d+)\s+Electrical conductivity.{0,120}?\bat (\d+) °C",
        text,
        re.I,
    )
    if not caption or EXCLUDE.search(text):
        return
    for obj in pg.get_objects():
        if obj.type != 3:
            continue
        w, h = obj.get_px_size()
        if w * h > 16000000 or w < 350:
            continue
        im = np.asarray(obj.get_bitmap().to_pil().convert("RGB"))
        ink = im.max(2) < 130
        y = int(np.argmax(ink.sum(1)))
        if y < h // 2:
            continue
        reader = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)
        res, _ = reader(im[:, :, ::-1].copy(), use_cls=False)
        words = [
            (float(np.mean(box, axis=0)[0]), float(np.mean(box, axis=0)[1]), compact(s), float(score))
            for box, s, score in res or []
        ]
        titles = [
            x for x, j, s, c in words if j > y and re.search(r"electricalconductivity\(Scm[−-]1", s, re.I)
        ]
        if len(titles) != 1:
            continue
        axes = [g for g in groups(ink[y]) if len(g) > 0.2 * w and g[0] < titles[0] < g[-1]]
        if len(axes) != 1:
            continue
        start, end = int(axes[0][0]), int(axes[0][-1])
        lengths = ink[y : y + round(0.023 * h), :].sum(0)
        ticks = [
            float(np.mean(z))
            for z in groups(lengths > 0.75 * max(lengths[start : end + 1]))
            if start - 2 <= np.mean(z) <= end + 2
        ]
        if len(ticks) < 3 or np.ptp(np.diff(ticks)) > 3:
            continue
        labels = []
        for x, j, s, c in words:
            if not (y < j < y + 0.09 * h and c > 0.8 and re.fullmatch("10+", s)):
                continue
            pos = min(ticks, key=lambda k: abs(x - k))
            if abs(pos - x) < 0.012 * w:
                labels.append((pos, len(s) - 1))
        labels = sorted(set(labels))
        if len(labels) < 3 or not all(b[1] == a[1] + 1 for a, b in zip(labels, labels[1:])):
            continue
        xp, yp = np.array(labels).T
        slope, offset = np.polyfit(xp, yp, 1)
        if max(abs(xp - (yp - offset) / slope)) > 2 or abs(slope * np.mean(np.diff(ticks)) - 1) > 0.02:
            continue
        if abs(slope * start + offset - round(slope * start + offset)) > 0.035:
            continue
        z = im.astype("int16")
        mask = (z[:, :, 0] - z[:, :, 2] > 50).astype("uint8")
        bars = [
            tuple(map(int, row))
            for row in cv2.connectedComponentsWithStats(mask)[2][1:]
            if abs(row[0] - start) < 0.01 * w
            and row[2] > 0.025 * w
            and row[3] > 0.01 * h
            and row[4] > 0.80 * row[2] * row[3]
        ]
        if len(bars) < 3:
            continue
        for i, j, a, b, n in bars:
            options = []
            for x, row_y, raw, c in words:
                if not (x > i + a and abs(row_y - (j + b / 2)) < b * 0.48 and c > 0.65):
                    continue
                # An OCR 'o' before a decimal following an element subscript
                # can stand for zero. Keep the original read and require a unique formula.
                form = re.sub(r"[-−][0oδ]$", "", raw)
                form = re.sub(r"(?<=[a-z])o\.(?=\d)", "0.", form)
                form = re.sub(r"(?<=[A-Za-z])\.(?=\d)", "0.", form)
                label = index.get(composition(form))
                if label:
                    options.append((label, raw, form))
            if len(options) != 1:
                continue
            label, raw, form = options[0]
            # Estimate the boundary at half saturation to account for antialiasing.
            profile = np.median(z[j : j + b, :, 0] - z[j : j + b, :, 2], axis=0)
            half = np.median(profile[i : i + a]) * 0.5
            edges = [
                q
                for q in range(i + a - 3, min(i + a + 2, len(profile) - 1))
                if profile[q] >= half > profile[q + 1]
            ]
            if len(edges) != 1:
                continue
            edge = edges[0]
            tip = float(edge + (profile[edge] - half) / (profile[edge] - profile[edge + 1]))
            if tip >= end:
                continue
            value = float(10 ** (slope * tip + offset))
            error = value * (10 ** (abs(float(slope)) * 2) - 1)
            yield dict(
                sample=label,
                kind="conductivity",
                temperature_C=int(caption[2]),
                value=round(value, 2),
                unit="S/cm",
                acquisition="graph_estimate",
                approximate=True,
                figure=caption[1],
                reading_uncertainty=round(error + 0.01, 2),
                uncertainty_basis="two pixels on the log axis, excluding author SD",
                pixel=dict(bar=[i, j, a, b], tip=tip, ticks=labels, baseline=start),
                conditions=dict(
                    caption=text, formula_ocr=raw, formula_interpreted=form, temperature_basis="caption"
                ),
            )


def local_pdf(path, entry, docs, mapping, index, items, binding=None):
    def normalized_title(s):
        return re.sub(r"[\W_]+", "", normal(s).lower())

    with pf.PdfDocument(path) as pdf:
        parents = []
        for i in range(len(pdf)):
            pg = pdf[i]
            text = normal(pg.get_textpage().get_text_bounded())
            if binding is not None:
                parents = [binding["parent_sha256"]] if binding.get("parent_sha256") else []
            elif i == 0:
                header = normalized_title(text[:500])
                for doc in docs:
                    title = normalized_title(
                        (doc.get("bibliographic_metadata", {}).get("pdf_metadata") or {}).get("title")
                    )
                    if len(title) > 32 and title in header:
                        parents.append(doc["sha256"].lower())
            items.append(dict(page=i + 1, hints=labels(text), requires_visual_review=True))
            if len(parents) != 1:
                continue
            sha = parents[0]
            for bar in conductivity_bars(pg, text, index):
                yield dict(
                    bar,
                    source_sha256=sha,
                    supplement_sha256=entry["sha256"],
                    page=i + 1,
                    locator=f"SI p.{i + 1} Fig. {bar['figure']}",
                )
            for name, val, table, quote, method in original_lattice_rows(text, sha, mapping, index):
                yield dict(
                    source_sha256=sha,
                    supplement_sha256=entry["sha256"],
                    sample=name,
                    kind="lattice_a",
                    value=float(val),
                    unit="Å",
                    temperature_C=None,
                    locator=f"SI p.{i + 1} Table {table}",
                    conditions=dict(basis=method, quote=quote),
                    acquisition="author_table",
                )


def supplements(root, archive, docs, mapping, bindings=None):
    index = registry(mapping)
    points, inventory, issues = [], [], []
    for entry in archive["entries"]:
        if entry["role"] != "supplement" or entry["status"] == "alias":
            continue
        items = []
        report = dict(member=entry["member"], sha256=entry.get("sha256"), items=items)
        inventory.append(report)
        if entry["status"] != "staged":
            report["status"] = "inventory_only"
            continue
        path = verified(root, entry)
        if path.name.endswith(".pdf.bin"):
            report["status"] = "local_page_inventory_lattice_and_conductivity"
            points.extend(local_pdf(path, entry, docs, mapping, index, items,
                                    None if bindings is None else bindings.get(entry["sha256"])))
            continue
        report["status"] = "scanned"
        if path.suffix == ".docx":
            points.extend(word_data(path, entry, mapping, index, items,
                                    None if bindings is None else bindings.get(entry["sha256"])))
        elif path.suffix == ".xlsx":
            inspect_zip(path)
            if EXCLUDE.search(entry["member"]):
                report["status"] = "nonprimary_workbook"
                continue
            book = load_workbook(path, read_only=True, data_only=False, keep_links=False)
            try:
                for ws in book:
                    data = sheet_data(ws, entry, docs, mapping, index, issues)
                    points.extend(data)
                    items.append(
                        dict(
                            sheet=ws.title,
                            rows=ws.max_row,
                            recovered=len(data),
                            nonprimary_headers=[
                                normal(s)
                                for row in ws.iter_rows(max_row=2, values_only=True)
                                for s in row
                                if EXCLUDE.search(normal(s))
                            ],
                        )
                    )
            finally:
                book.close()
    return points, inventory, issues
