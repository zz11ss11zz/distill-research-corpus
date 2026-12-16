"""Local, conservative sample and source-data linking for SOFC temperature series."""

from collections import defaultdict
from pathlib import PurePosixPath
import re
import unicodedata
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from extract_measurement_series import verified
from property_supplements import sheet_points

EXCLUDE = re.compile(
    r"predict|simulat|compil|train(?:ing)?(?![a-z])|interpol|extrapol|derived|database|"
    r"calculated|standardized|literature|benchmark|fitted|模型|汇编|预测|插值|拟合|训练",
    re.I,
)
ASR = re.compile(r"\b(?:ASR[Pp]?|ASPR)s?\b|area[- ]?specific resistance|polarization resistance", re.I)
TEMP = re.compile(r"^(?:T|temperature|温度)\s*[\[(/]?\s*(?:°\s*)?(C|K)\s*[\])]?$", re.I)
ERR = re.compile(r"^(?:error[s]?|s\.?d\.?|std|standard deviation|标准差|误差)$", re.I)
UNIT = "Ω cm²"


def normal(s):
    return " ".join(unicodedata.normalize("NFKC", str(s or "")).split())


def compact(s):
    return re.sub(r"\s+", "", normal(s)).replace("/C0d", "-δ")


def inspect_zip(path):
    # Office documents are ZIPs too. Do not load macros or external links.
    with ZipFile(path) as z:
        if sum(i.file_size for i in z.infolist()) > 512 * 1024**2:
            raise ValueError("Oversize Office archive")
        if any(i.filename.lower().endswith("vbaproject.bin") for i in z.infolist()):
            raise ValueError("Macro-enabled input not supported")


def docx_text(path):
    inspect_zip(path)
    with ZipFile(path) as z:
        data = z.read("word/document.xml")
    if b"<!DOCTYPE" in data or len(data) > 16 * 1024**2:
        raise ValueError("Unsupported Word XML")
    xml = ET.fromstring(data)
    return " ".join("".join(t.text or "" for t in p.iterfind(".//{*}t")) for p in xml.iterfind(".//{*}p"))


def sample_index(root, docs, entries):
    names, words = defaultdict(list), []
    for row in entries:
        if row["role"] == "paper":
            names[row["sha256"]].append(PurePosixPath(row["member"]).stem)
        elif row.get("status") == "staged" and row["path"].endswith(".docx"):
            words.append((row["sha256"], compact(docx_text(verified(root, row)))))
    mapping, pending = {}, []
    for doc in docs:
        sha = doc["sha256"].lower()
        body = " ".join(normal(p["text"]) for p in doc["pages"])
        source = compact(body)
        result = {}
        for stem in names[sha]:
            formula = compact(stem)
            if not re.fullmatch(r"(?:[A-Z][a-z]?(?:\d+(?:\.\d+)?)?){2,}O\d+(?:[-–−]δ)?", formula):
                pending.append(dict(source=sha, member=stem, reason="not a composition filename"))
                continue
            formula = re.sub(r"[-–−]δ$", "", formula)
            if formula not in source:
                pending.append(dict(source=sha, member=stem, reason="formula not confirmed in paper"))
                continue
            pat = re.compile(re.escape(formula) + r"(?:[-–−]δ)?\(([A-Z][A-Za-z0-9-]{1,17})\)")
            found = defaultdict(list)
            for handle, text in [(sha, source)] + words:
                for label in pat.findall(text):
                    if re.search(r"(?<!\w)" + re.escape(label) + r"(?!\w)", body):
                        found[label].append(handle)
            if len(found) != 1:
                pending.append(
                    dict(source=sha, member=stem, reason="missing or conflicting sample definition")
                )
                continue
            label, links = next(iter(found.items()))
            result[formula] = dict(sample=label, formula=formula, definition_sources=sorted(set(links)))
        repeated = {
            s["sample"]
            for s in result.values()
            if sum(z["sample"] == s["sample"] for z in result.values()) > 1
        }
        for s in repeated:
            pending.append(dict(source=sha, sample=s, reason="one label for several compositions"))
        mapping[sha] = {z["sample"]: z for z in result.values() if z["sample"] not in repeated}
    return mapping, pending


def figure_context(doc, number, panel):
    """Find a specific panel discussion, not an unrelated property on the same page."""
    fig = re.compile(r"\bFig(?:ure)?\.?\s*" + re.escape(number) + r"(?!\d)", re.I)
    for page in doc["pages"]:
        text = normal(page["text"])
        for start in fig.finditer(text):
            tail = text[start.end() : start.end() + 1100]
            tail = re.split(r"\bFig(?:ure)?\.?\s*\d", tail, maxsplit=1, flags=re.I)[0]
            for tag in re.finditer(r"(?:^|\s|\()" + re.escape(panel) + r"(?:\)|[.:\s])", tail, re.I):
                panel_text = tail[tag.end() : tag.end() + 220]
                if (
                    ASR.search(panel_text)
                    and re.search(r"measur|mean|experiment|symmetr|tested", panel_text, re.I)
                    and not EXCLUDE.search(panel_text.split(". ")[0])
                ):
                    yield page["page"], text[start.start() : start.end() + tag.end() + 260]


def table_series(root, docs, entries, mapping):
    """Bind plotted source data only when the figure, sample and measured quantity agree."""
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter

    accepted, pending = [], []
    for entry in entries:
        if entry.get("status") != "staged" or not entry["path"].endswith(".xlsx"):
            continue
        path = verified(root, entry)
        inspect_zip(path)
        if EXCLUDE.search(entry["member"]):
            pending.append(dict(member=entry["member"], reason="possible nonprimary workbook"))
            continue
        book = load_workbook(path, read_only=True, data_only=False, keep_links=False)
        try:
            for ws in book:
                fig = re.fullmatch(r"fig(?:ure)?[. _-]*(\d+)[ _-]*([a-z])", ws.title.strip(), re.I)
                if not fig or ws.sheet_state != "visible":
                    continue
                if (ws.max_column or 0) > 512 or (ws.max_row or 0) > 1000000:
                    pending.append(dict(sheet=ws.title, reason="oversize worksheet"))
                    continue
                header = list(ws.iter_rows(max_row=6, values_only=True))
                for pos, row in enumerate(header, 1):
                    temp = [
                        (i, TEMP.fullmatch(normal(h)))
                        for i, h in enumerate(row, 1)
                        if TEMP.fullmatch(normal(h))
                    ]
                    if len(temp) != 1:
                        continue
                    x, scale = temp[0]
                    if EXCLUDE.search(" ".join(normal(h) for line in header[:pos] for h in line)):
                        pending.append(dict(sheet=ws.title, reason="possible nonprimary column"))
                        continue
                    for y, label in enumerate(row, 1):
                        if not isinstance(label, str) or not label.strip() or label.startswith("="):
                            continue
                        options = []
                        for doc in docs:
                            sha = doc["sha256"].lower()
                            if label.strip() not in mapping[sha]:
                                continue
                            for page, quote in figure_context(doc, *fig.groups()):
                                article = re.search(r"(\d{5})_(\d{4})_(\d+)_MOESM", entry["member"], re.I)
                                if article:
                                    prefix, year, number = article.groups()
                                    token = f"s{prefix}-0{year[-2:]}-{number}-"
                                    if token not in compact(doc["pages"][0]["text"]):
                                        continue
                                page_text = normal(doc["pages"][page - 1]["text"])
                                if label.strip() in page_text and re.search(
                                    r"(?:Ω|/g58|/Omega1|ohm)\s*[·.⋅* ]*\s*cm\s*(?:\^?2|²)", page_text, re.I
                                ):
                                    options.append((sha, page, quote))
                                    break
                        if len(options) != 1:
                            if options:
                                pending.append(dict(sheet=ws.title, label=label, reason="ambiguous parent"))
                            continue
                        sha, page, quote = options[0]
                        err = y + 1 if y < len(row) and ERR.fullmatch(normal(row[y])) else None
                        checks = {get_column_letter(c) + str(pos): row[c - 1] for c in (x, y, err) if c}
                        cfg = dict(
                            sheet=ws.title,
                            header_row=pos,
                            header_checks=checks,
                            x_col=x,
                            value_col=y,
                            error_col=err,
                            x_name="temperature_" + scale[1].upper(),
                            sample=label.strip(),
                            property="ASR",
                            basis="polarization_resistance",
                            origin="author_measurement",
                            unit=UNIT,
                            locator=f"p.{page} {ws.title}",
                            conditions={"caption": quote},
                        )
                        try:
                            series = sheet_points(ws, cfg)
                        except ValueError as exc:
                            pending.append(dict(sheet=ws.title, label=label, reason=str(exc)))
                            continue
                        points = series["points"]
                        for p in points:
                            if "temperature_K" in p:
                                p["temperature_C"] = round(p["temperature_K"] - 273.15, 8)
                        if (
                            len(points) < 2
                            or any(p["value"] <= 0 for p in points)
                            or len({p["temperature_C"] for p in points}) != len(points)
                        ):
                            pending.append(
                                dict(sheet=ws.title, label=label, reason="ambiguous temperature series")
                            )
                            continue
                        accepted.append(
                            dict(
                                series,
                                source=sha,
                                table=entry["sha256"],
                                page=page,
                                member=entry["member"],
                                error_type="SD" if re.search(r"\bS\.?\s*D\b\.?", quote) else "as_reported",
                            )
                        )
        finally:
            book.close()
    return accepted, pending
