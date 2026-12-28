"""Local supporting tables. Never select a parent from a file or directory name."""

import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import pypdfium2 as pdf
from extract_measurement_series import verified
from sofc_asr_sources import normal, docx_text, EXCLUDE
from sofc_property_tables import composition

TABLE = re.compile(r"\bTable\s+(S\d+)\b[.:]?", re.I)
PARAM = re.compile(r"(?<!\w)((?:[abc]\s*=\s*)+)(\d+(?:\.\d+)?)\s*(\(\d+\))?\s*Å")
SECONDARY = re.compile(r"\b(?:references?|refs?|previous work|reported elsewhere|theoretical|DFT)\b", re.I)
NUMBER = re.compile(r"[+-]?\d+(?:\.\d+)?")
SPECTRA = re.compile(r"peak area percentage\s*/\s*%\s+binding energy\s*/\s*eV", re.I)


def key(text):
    return re.sub(r"[\W_]+", "", normal(text).casefold())


def identify(first_page, docs):
    """Require a unique full title in the header; ambiguous supplements stay local and unbound."""
    header = key(first_page[:850])
    matches = []
    for doc in docs:
        title = key((doc.get("bibliographic_metadata", {}).get("pdf_metadata") or {}).get("title"))
        if len(title) > 32 and title in header:
            matches.append(doc["sha256"].lower())
    return matches[0] if len(matches) == 1 else None


def sample_names(text, samples):
    return [s for s in samples if re.search(r"(?<![\w-])" + re.escape(s) + r"(?![\w-])", text)]


def parse_table(text, loc, samples):
    """Capture independent axes, with explicit equality and parenthesized precision preserved."""
    rows = [normal(s) for s in text.splitlines() if normal(s)]
    flat = " ".join(rows)
    if EXCLUDE.search(flat) or re.search(r"\b(?:DFT|theoretical)\b", flat, re.I):
        return
    if re.search(r"deterioration rate|degradation rate", flat, re.I):
        # Mixed comparison tables: only one explicitly marked own-work row.
        if not re.search(r"Ω\s*cm2\s*min[−-]1", flat):
            return
        hits = re.findall(r"^(\S+)\s+[∼~≈]?\s*(\d+\.\d+)\s+This work\s*$", text, re.M | re.I)
        if len(hits) != 1:
            return
        formula, val = hits[0]
        names = [
            s
            for s, info in samples.items()
            if composition(formula) and composition(formula) == composition(info["formula"])
        ]
        temps = re.findall(r"\bat (\d+)\s*°C", flat)
        if len(names) == len(temps) == 1:
            yield dict(
                loc,
                kind="decay_rate",
                sample=names[0],
                value=float(val),
                unit="Ω cm² min⁻¹",
                temperature_C=int(temps[0]),
                conditions=dict(
                    basis="This work",
                    quote=flat.split("This work")[0][-380:] + "This work",
                    reported_as="deterioration rate",
                ),
            )
        return
    if SECONDARY.search(flat):
        return
    # Require both the actual column order and the complete numeric row.
    if any(
        re.fullmatch(r"Sample\s+Oxygen non-?stoichiometry\s+Average valence of B-site", v, re.I)
        for v in rows
    ):
        for line in rows:
            fields = line.split()
            if (
                len(fields) != 3
                or fields[0] not in samples
                or not all(NUMBER.fullmatch(v) for v in fields[1:])
            ):
                continue
            for kind, col in [("delta", 1), ("B_site_average_valence", 2)]:
                yield dict(
                    loc,
                    kind=kind,
                    unit="1",
                    value=float(fields[col]),
                    sample=fields[0],
                    temperature_C=None,
                    conditions=dict(
                        quote=line,
                        printed=fields[col],
                        basis="oxygen non-stoichiometry" if col == 1 else "average valence of B-site",
                        column=col + 1,
                    ),
                )
        return
    if not re.search(r"\bRietveld\b", flat, re.I) or not re.search(
        "crystall?ographic|crystal structure", flat, re.I
    ):
        return
    names = sample_names(re.split(r"Space group|Parameters |Atom Site", flat)[0], samples)
    if len(names) != 1:
        return
    params = list(PARAM.finditer(flat))
    multi = re.search(r"Major (?:\w+ )?phase Minor (?:\w+ )?phase", flat, re.I)
    if multi:
        if len(params) != 2 or any(re.findall("[abc]", m[1]) != ["a"] for m in params):
            return
        params = params[:1]
    axes = [a for m in params for a in re.findall("[abc]", m[1])]
    if len(axes) != len(set(axes)) or ("phase" in flat.lower() and not multi and len(params) > 1):
        return
    for match in params:
        tied = re.findall("[abc]", match[1])
        yield dict(
            loc,
            kind="lattice_" + tied[0],
            sample=names[0],
            unit="Å",
            acquisition="author_refinement",
            value=float(match[2]),
            temperature_C=None,
            conditions=dict(
                method="Rietveld",
                quote=match[0],
                equal_axes=tied,
                phase="major" if multi else "as reported",
                printed=match[2],
                uncertainty_digits=match[3],
            ),
        )


def xps_rows(lines, samples, page=None):
    """Extract reported pairs only. No chemical-state inference from binding energy."""
    if not SPECTRA.search(" ".join(" ".join(r) for r in lines)):
        return []
    if page is None:
        # Word sample cells are vertically merged. Only propagate an explicit restart.
        name, out = None, []
        for row in lines[1:]:
            if len(row) < 4 or not all(NUMBER.fullmatch(x) for x in row[-2:]):
                return []
            if row[0]:
                name = row[0] if row[0] in samples else None
            if not name:
                return []
            out.append((name, row[-2], row[-1], None))
    else:

        def positions(token):
            search = page.search(token, match_case=True, match_whole_word=True)
            return [page.get_charbox(i)[:2] for i, _ in iter(search.get_next, None)]

        peaks, out = [], []
        for row in lines:
            if len(row) < 3 or not all(NUMBER.fullmatch(x) for x in row[-2:]):
                continue
            xy = positions(row[-1])
            if len(xy) > 1:
                areas = positions(row[-2])
                xy = [(x, y) for x, y in xy if any(ax < x and abs(ay - y) < 2 for ax, ay in areas)]
            if len(xy) != 1:
                return []
            peaks.append((*xy[0], *row[-2:]))
        if len(peaks) < 2 or max(x for x, *_ in peaks) - min(x for x, *_ in peaks) > 12:
            return []
        ys = [v[1] for v in peaks]
        step = (ys[0] - ys[-1]) / (len(ys) - 1)
        if step <= 0 or any(abs(a - b - step) > step * 0.2 for a, b in zip(ys, ys[1:])):
            return []
        centers = sorted(
            (
                (y, s)
                for s in samples
                for x, y in positions(s)
                if ys[-1] - step / 2 <= y <= ys[0] + step / 2 and x < peaks[0][0] * 0.5
            ),
            reverse=True,
        )
        if not centers or len(peaks) % len(centers) or len(set(s for _, s in centers)) != len(centers):
            return []
        size = len(peaks) // len(centers)
        for i, (y, name) in enumerate(centers):
            block = peaks[i * size : (i + 1) * size]
            if abs(y - (block[0][1] + block[-1][1]) / 2) > step * 0.35:
                return []
            out.extend((name, area, energy, round(pos, 2)) for _, pos, area, energy in block)
    if any(not 0 <= float(a) <= 100 or float(b) <= 0 for _, a, b, _ in out):
        return []
    return [
        dict(row=i, sample=s, area_percent=a, binding_energy_eV=b, y_pt=y)
        for i, (s, a, b, y) in enumerate(out, 1)
    ]


def word_blocks(path):
    """Read text and internal image relationships only, in document order."""
    docx_text(path)
    with ZipFile(path) as z:
        xml = ET.fromstring(z.read("word/document.xml"))
        rels = {}
        if "word/_rels/document.xml.rels" in z.namelist():
            raw = z.read("word/_rels/document.xml.rels")
            if len(raw) <= 2**20 and b"<!DOCTYPE" not in raw:
                rels = {
                    el.get("Id"): el.get("Target", "")
                    for el in ET.fromstring(raw)
                    if not el.get("TargetMode") and el.get("Type", "").endswith("/image")
                }

        def txt(el):
            return normal("".join(t.text or "" for t in el.iterfind(".//{*}t")))

        def cells(table):
            merged = False
            for row in table.findall("./{*}tr"):
                cols = row.findall("./{*}tc")
                if not cols:
                    continue
                values = [txt(c) for c in cols]
                tag = cols[0].find("./{*}tcPr/{*}vMerge")
                restart = tag is not None and "restart" in tag.attrib.values()
                if not values[0] and not (merged and tag is not None and not restart):
                    values[0] = "[unresolved sample]"
                if restart or tag is None:
                    merged = restart
                yield values

        caption = ""
        images = []
        table = None
        for n, el in enumerate(xml.find("{*}body"), 1):
            if el.tag.endswith("}p"):
                for blip in el.iterfind(".//{*}blip"):
                    target = rels.get(
                        next((v for k, v in blip.attrib.items() if k.endswith("}embed")), None), ""
                    )
                    if re.fullmatch(r"media/[\w.-]+", target):
                        images.append("word/" + target)
                text = txt(el)
                if not text:
                    continue
                if table and re.match(
                    r"(?:Space group|Lattice parameters?|Cell parameters?)\b", text, re.I
                ):
                    table["tail"] = text
                if len(images) == 1 and re.match(r"Fig(?:ure)?\.?\s*S\d+", text, re.I):
                    yield dict(image=images[0], caption=text, block=n)
                images, table, caption = [], None, text
            elif el.tag.endswith("}tbl"):
                table = dict(caption=caption, block=n, rows=list(cells(el)))
                yield table
                caption, images = "", []


def extract_support(root, archive, docs, mapping):
    result = dict(points=[], tables=[], pending=[], audit={}, figures=[])
    for entry in archive["entries"]:
        if entry["role"] != "supplement" or entry["status"] != "staged":
            continue
        path = verified(root, entry)
        is_pdf = path.name.endswith(".pdf.bin")
        if not is_pdf and path.suffix != ".docx":
            continue
        sha = entry["sha256"]
        report = result["audit"][sha] = dict(parent_sha256=None, binding="unresolved", tables_read=[])
        if is_pdf:
            with pdf.PdfDocument(path) as doc:
                lead = doc[0].get_textpage().get_text_bounded() if len(doc) else ""
        else:
            lead = docx_text(path)
        parent = identify(lead, docs)
        if parent is None:
            result["pending"].append(
                dict(supplement_sha256=sha, reason="missing or nonunique parent title")
            )
            continue
        report.update(parent_sha256=parent, binding="unique_title")

        def handle(text, lines, number, locator, page=None):
            loc = dict(
                source_sha256=parent,
                supplement_sha256=sha,
                locator=locator,
                acquisition="author_table",
                page=number,
            )
            start = len(result["points"])
            result["points"].extend(parse_table(text, loc, mapping[parent]))
            peaks = []
            if re.search(r"\bXPS\b", text, re.I) and not EXCLUDE.search(text):
                peaks = xps_rows(lines, mapping[parent], page)
                if peaks:
                    result["tables"].append(
                        dict(loc, kind="XPS_peak_fit", rows=peaks, ranking_eligible=False)
                    )
            count = len(result["points"]) - start
            state = (
                "extracted"
                if peaks or count
                else ("excluded_nonexperimental" if EXCLUDE.search(text) else "unsupported_or_ambiguous")
            )
            report["tables_read"].append(
                dict(locator=locator, points=count, fit_rows=len(peaks), status=state)
            )
            if state == "unsupported_or_ambiguous":
                result["pending"].append(dict(loc, reason="unresolved SI columns or sample"))

        if is_pdf:
            with pdf.PdfDocument(path) as doc:
                for i in range(len(doc)):
                    page = doc[i]
                    tp = page.get_textpage()
                    text = tp.get_text_bounded().replace("\r", "")
                    if len(list(TABLE.finditer(text))) == 1:
                        header = TABLE.search(text)
                        part = text[header.start() :].split("Downloaded from")[0].strip()
                        handle(
                            part,
                            [s.split() for s in part.splitlines()],
                            i + 1,
                            f"SI p.{i + 1} Table {header[1]}",
                            tp,
                        )
                    if re.search(r"Fig(?:ure)?\.?\s*S\d+", text):
                        result["figures"].append(
                            dict(
                                path=path,
                                caption=normal(text),
                                page=i + 1,
                                source_sha256=parent,
                                supplement_sha256=sha,
                            )
                        )
        else:
            for block in list(word_blocks(path)):
                cap = block["caption"]
                match = TABLE.match(cap)
                if "image" in block:
                    result["figures"].append(
                        dict(path=path, source_sha256=parent, supplement_sha256=sha, page=None, **block)
                    )
                elif match:
                    lines = block["rows"]
                    text = "\n".join([cap, *(" ".join(line) for line in lines), block.get("tail", "")])
                    handle(text, lines, None, f"SI Table {match[1]} (Word block {block['block']})")
    return result
