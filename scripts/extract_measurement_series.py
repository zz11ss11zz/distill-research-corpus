"""Offline companion to a complete PDF batch. Calibration belongs to a reviewed project plan."""
import argparse
from collections import Counter
import hashlib
import json
import math
import re
from pathlib import Path
from statistics import median
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from evidence_audit import digest, write_atomic


def check(ok, message):
    if not ok:
        raise ValueError(message)


def local(root, name):
    candidate = (root / name).resolve()
    check(not Path(name).is_absolute() and candidate.is_relative_to(root.resolve()), "Path outside project")
    return candidate


def verified(root, ref):
    path = local(root, ref["path"])
    if len(str(path)) >= 260 and path.drive.endswith(":"):
        path = Path("\\\\?\\" + str(path))
    check(hashlib.sha256(path.read_bytes()).hexdigest() == ref["sha256"].lower(),
          f"Source identity changed: {path.name}")
    return path


def numeric(value):
    check(type(value) in (float, int) and math.isfinite(value), "Expected finite number")
    return value


def linear(x, ticks):
    (a, b), (c, d) = ticks
    check(a != c and b != d, "Degenerate axis")
    return b + (x - a) * (d - b) / (c - a)


def ordinate(y, axis):
    value = linear(y, axis["ticks"])
    # ticks hold plotted coordinates, e.g. -2 for 0.01 on a log10 scale.
    return {"ln": math.exp, "log10": lambda t: 10**t, "linear": float}[axis["scale"]](value)


def temperature(x, plot):
    raw = linear(x, plot["x_ticks"])
    scale = plot["x_scale"]
    if scale == "1000/K":
        check(raw > 0, "Invalid reciprocal axis")
        return 1000/raw-273.15
    check(scale in ("C", "K"), "Unknown temperature scale")
    return raw if scale == "C" else raw-273.15


def reject_grid(*items):
    for item in items:
        check(not ({"temperatures","windows","expected_temperatures_C","target_temperature","half_strip",
                    "flank_px","min_width","min_height"} & item.keys()),
              "Temperature grids and point windows are forbidden. Use panel calibration and legend only.")


def discover(im, plot, style):
    """Find connected cores of filled symbols over the whole panel, in pixel space only."""
    from PIL import ImageChops, ImageDraw
    box = plot["panel_px"]
    left, top, right, bottom = box
    check(0 <= left < right <= im.width and 0 <= top < bottom <= im.height, "Invalid plot region")
    masks = [band.point([255 if abs(v-c) <= style["tolerance"] else 0 for v in range(256)])
             for band,c in zip(im.crop(box).split(),style["rgb"])]
    mask = ImageChops.darker(ImageChops.darker(masks[0], masks[1]), masks[2])
    # Optional for isolated glossy symbols. Validate every candidate against the raw ink.
    from PIL import ImageFilter
    raw = mask
    n=style.get("highlight_filter_px",1)
    check(n in (1,3,5,7) and (n==1 or style.get("isolated_glossy_symbols") is True),
          "Highlight treatment requires separate glossy symbols")
    if n>1:
        mask=mask.filter(ImageFilter.MaxFilter(n)).filter(ImageFilter.MinFilter(n))
    for a,b,c,d in plot.get("exclude_px",[]):
        ImageDraw.Draw(mask).rectangle((a-left,b-top,c-left,d-top), fill=0)
    # Dynamic programming: side of the largest solid square ending at each pixel.
    w,h = mask.size
    buf = mask.tobytes()
    last = [0]*(w+1)
    cores = {}
    k = style["core_px"]
    check(type(k) is int and k >= 3, "Invalid marker size")
    for j in range(h):
        row = [0]*(w+1)
        for i,ink in enumerate(buf[j*w:(j+1)*w]):
            if ink:
                side = 1+min(row[i],last[i],last[i+1])
                row[i+1] = side
                if side >= k:
                    cores[i+left,j+top] = side
        last = row
    all_hits = []
    while cores:
        seed = next(iter(cores))
        queue = [seed]
        part = {seed:cores.pop(seed)}
        for x,y in queue:
            for u in range(x-1,x+2):
                for v in range(y-1,y+2):
                    if (u,v) in cores:
                        queue.append((u,v))
                        part[u,v] = cores.pop((u,v))
        size = max(part.values())
        cx,cy = zip(*[(x-(size-1)/2,y-(size-1)/2) for (x,y),n in part.items() if n==size])
        xs,ys = zip(*part)
        span = [max(xs)-min(xs)+k, max(ys)-min(ys)+k]
        hit=dict(x_px=median(cx),y_px=median(cy),core_px=size,span_px=span)
        if n>1:
            u,v=round(hit["x_px"]-left),round(hit["y_px"]-top)
            rad=size//2
            area=raw.crop((u-rad,v-rad,u+rad+1,v+rad+1))
            hit["raw_fraction"]=round(area.histogram()[255]/area.width/area.height,3)
        all_hits.append(hit)
    return sorted(all_hits,key=lambda h:h["x_px"])

def digitize(im, plot, trace):
    reject_grid(plot,trace)
    found, pending = [], []
    xrad,yrad = numeric(trace["x_radius_px"]),numeric(trace["reading_radius_px"])
    check(xrad>0 and yrad>0, "Invalid reading uncertainty")
    axis = plot["y_axis"]
    hits = discover(im,plot,trace)
    # Neither discovery nor acceptance of a marker uses a nominal temperature.
    for hit in hits:
        x,y = hit["x_px"],hit["y_px"]
        reason = None
        if hit.get("raw_fraction",1)<0.6 or hit["core_px"] < trace["min_core_px"] or max(hit["span_px"]) > trace["max_span_px"]:
            reason = "标记遮挡或尺寸不符，无法确认独立中心。"
        elif any(other is not hit and math.hypot(other["x_px"]-x,other["y_px"]-y)<trace["max_span_px"]
                 for other in hits):
            reason = "相邻色块无法独立定位。"
        elif not all(min(a for a,_ in ticks)<=val<=max(a for a,_ in ticks)
                     for val,ticks in [(x,plot["x_ticks"]),(y,axis["ticks"])]):
            reason = "标记在标定范围外。"
        anchor = dict(page=plot["page"],locator=plot["figure"],marker=trace["legend"],pixel=hit)
        if reason:
            pending.append(dict(anchor,reason=reason))
            continue
        independent = plot.get("independent_axis")
        if independent:
            check(not {"reported_range_C","x_scale"} & plot.keys(), "Mixed independent axes")
            check(independent["name"] in {"elapsed_time","oxygen_partial_pressure","current_density",
                  "cycle","gas_fraction","composition"} and independent["unit"],"Unknown x axis")
            transform = dict(scale=independent["scale"],ticks=plot["x_ticks"])
            t = ordinate(x,transform)
            err = max(abs(ordinate(x+sign*xrad,transform)-t) for sign in [-1,1])
            digits = 1-math.floor(math.log10(err))
            tr = round(t,digits)
            terr = math.ceil((err+abs(t-tr))*10**digits)/10**digits
        else:
            t = temperature(x,plot)
            tr = round(t,1)
            terr = math.ceil(10*max(abs(temperature(x+sign*xrad,plot)-tr) for sign in [-1,1]))/10
        v = ordinate(y,axis)
        error = max(abs(ordinate(y+sign*yrad,axis)-v) for sign in [-1,1])
        check(error>0 and (v>0 or plot.get("signed_axis") is True), "Check measured axis")
        places = 1 - math.floor(math.log10(error))
        value = round(v, places)
        delta = math.ceil((error+abs(value-v)) * 10**places) / 10**places
        point = dict(anchor, temperature_C=tr, temperature_uncertainty_C=terr,
                     temperature_basis="marker_center_on_calibrated_axis", value=value,
                     acquisition="graph_estimate",reading_uncertainty=delta,reading_radius_px=yrad,
                     uncertainty_basis=trace["basis"],approximate=True)
        if independent:
            for key in ("temperature_C","temperature_uncertainty_C","temperature_basis"):
                del point[key]
            point["coordinate"]=dict(name=independent["name"],unit=independent["unit"],
                                     value=tr,reading_uncertainty=terr)
        # A declared range is a post-read consistency flag, never a way to place markers.
        if "reported_range_C" in plot:
            a,b = plot["reported_range_C"]
            check(a<b and plot.get("range_evidence"),"Missing range evidence")
            if tr+terr < a or tr-terr > b:
                pending.append(dict(point,reason="图上有标记，但与原文所述温区冲突，单列待核。"))
                continue
        found.append(point)
    check(hits, "No marker detected. Review panel and legend.")
    return found,pending


def read_plot(pdf, plot, trace):
    import pypdfium2 as pdfium
    page, scale, rect = plot["page"], plot["scale"], plot["crop_pt"]
    check(type(scale) is int and 1 <= scale <= 10, "Invalid rendering scale")
    with pdfium.PdfDocument(pdf) as doc:
        check(1 <= page <= len(doc), "Invalid figure page")
        pg = doc[page-1]
        left, top, right, bottom = rect
        check(0 <= left < right <= pg.get_width() and 0 <= top < bottom <= pg.get_height(),
              "Invalid figure crop")
        im = pg.render(scale=scale).to_pil().convert("RGB").crop(tuple(round(v*scale) for v in rect))
    return digitize(im,plot,trace)


def read_sheet(path, table, sample):
    from openpyxl import load_workbook
    book = load_workbook(path, read_only=True, data_only=True, keep_links=False)
    try:
        sheet = book[table["sheet"]]
        tc, vc, ec = table["columns"]
        check(sheet[vc+"1"].value == sample and sheet[tc+"1"].value == table["temperature_header"]
              and sheet[ec+"1"].value == table["error_header"], "Incorrect table header or sample")
        rows = []
        for n in range(table["start"], table["end"]+1):
            cells = [sheet[c+str(n)] for c in (tc, vc, ec)]
            t, v, e = (numeric(c.value) for c in cells)
            check(e >= 0, "Negative error")
            rows.append({"temperature_C": t, "value": v, "author_error": e,
                         "error_type": table["error_type"], "acquisition": "author_source_data",
                         "page": table["page"], "locator": table["figure"], "sheet": table["sheet"],
                         "cells": dict(zip(["temperature", "value", "error"], [c.coordinate for c in cells])),
                         "file": path.name, "file_sha256": table["sha256"]})
        check(len({p["temperature_C"] for p in rows}) == len(rows), "Duplicate temperature in table")
        return rows
    finally:
        book.close()


def read_components(path, cfg, sample):
    """Read a grouped temperature header from an author DOCX, keeping fitted terms separate."""
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with ZipFile(path) as doc:
        body = ET.fromstring(doc.read("word/document.xml")).find(ns+"body")
    def text(el):
        return "".join(t.text or "" for t in el.iter(ns+"t")).strip()
    heads = [i for i, el in enumerate(body) if el.tag == ns+"p" and text(el)==cfg["caption"]]
    check(len(heads)==1, "Missing or ambiguous SI caption")
    table = body[heads[0]+1]
    check(table.tag == ns+"tbl", "Expected a table after caption")
    grid = []
    for tr in table.findall(ns+"tr"):
        line = []
        for tc in tr.findall(ns+"tc"):
            span = tc.find(ns+"tcPr/"+ns+"gridSpan")
            line.extend([text(tc)] * (int(span.get(ns+"val")) if span is not None else 1))
        grid.append(line)
    check(grid[0][0] == cfg["header"] and all(len(z)==len(grid[0]) for z in grid), "Unexpected table shape")
    matches = [(i, z) for i, z in enumerate(grid[2:], 3) if z[0]==sample]
    check(len(matches)==1, "Wrong or ambiguous sample in SI")
    row_no, row = matches[0]
    points = []
    for j, token in enumerate(row[1:], 1):
        check(grid[0][j].endswith("°C") and grid[1][j] in cfg["components"], "Unknown SI heading")
        t = numeric(float(grid[0][j][:-2]))
        points.append({"temperature_C": t, "component": grid[1][j], "value": numeric(float(token)),
                       "as_printed": token, "unit": cfg["unit"], "file": path.name,
                       "file_sha256": cfg["sha256"], "locator": cfg["caption"], "row": row_no,
                       "grid_column": j+1, "acquisition": "author_fitted_component",
                       "conditions": cfg["conditions"], "comparison_status": "comparison_not_assessed"})
    keys = {(p["temperature_C"],p["component"]) for p in points}
    check(len(keys)==len(points) and keys=={(t,c) for t in {p["temperature_C"] for p in points} for c in cfg["components"]},
          "Incomplete or duplicate component pairs")
    return points


def original_observation(row):
    """One primary-evidence rule for every measurement, including author-reduced signals."""
    if row.get("scope_decision") != "in_scope" or row.get("evidence_type") not in {
            "direct_measurement", "derived_from_measured_data", "direct_observation"}:
        return False
    forbidden = {"converted", "database", "compiled", "standardized", "interpolated",
                 "extrapolated", "model_prediction", "fit_sample", "graph_estimate"}
    forbidden.update({"predicted","prediction","fitted_line","curve_sample","calculated",
                      "simulation","simulated","literature_database","arrhenius_standardized"})
    forbidden.update({"secondary_database", "secondary_source", "literature_compilation",
                      "literature_compilation_training_value", "secondary_literature_compilation",
                      "standardized_literature_compilation", "secondary_collection_data",
                      "literature_experiment_with_explicit_original_reference"})
    sources = (row, row.get("conditions"), row.get("provenance"))
    return not any(str(src.get(k,"")).strip().casefold().replace(" ","_") in forbidden
                   for src in sources if isinstance(src, dict)
                   for k in ("data_status", "acquisition", "temperature_method", "value_origin",
                             "source_type", "point_origin", "derivation", "data_role", "origin"))


def series_points(config, source, records):
    selected = []
    for prefix in config["record_ids"]:
        check(len(prefix) >= 16, "Use a unique observation ID prefix of at least 16 characters")
        matches = [v for v in records if v["observation_id"].startswith(prefix)]
        check(len(matches)==1, "Unknown or ambiguous observation ID")
        row = matches[0]
        check(original_observation(row), "Not a primary experimental observation")
        check(row["source_sha256"].lower()==source["sha256"].lower() and
              row["property"]==config["property"] and row["measured_quantity"]==config["quantity"]
              and row["sample"]==config["sample"] and row["unit"]==config["unit"]
              and row["result_kind"] in {"scalar","interval"}, "Sample, source or quantity mismatch")
        t = numeric(row["conditions"]["temperature_C"])
        selected.append({"temperature_C":t,"value":row["value"],"page":row["page"],
                         "acquisition":"pdf_reported","observation_id":row["observation_id"],
                         "evidence":row["evidence"],"conditions":row["conditions"],
                         "review_reasons":row["review_reasons"],"missing_conditions":row["missing_conditions"]})
    check(len({p["temperature_C"] for p in selected})==len(selected), "Split different protocols into separate series")
    return selected


def reconcile(printed, tabulated, markers):
    """Only link independent evidence after reading both coordinates. Never snap a marker."""
    rows = [dict(p, alternatives=[]) for p in tabulated]
    intervals = []
    for point in printed:
        if isinstance(point["value"],list):
            intervals.append(point)
            continue
        same = [p for p in rows if p["temperature_C"]==point["temperature_C"]]
        if len(same)==1:
            same[0]["alternatives"].append(point)
        else:
            rows.append(dict(point,alternatives=[]))
    anchors = list(rows)
    def overlaps(p,m):
        return abs(p["temperature_C"]-m["temperature_C"])<=m["temperature_uncertainty_C"]
    for m in markers:
        candidates = [p for p in anchors if overlaps(p,m)]
        if len(candidates)==1 and sum(overlaps(candidates[0],q) for q in markers)==1:
            candidates[0]["alternatives"].append(m)
        else:
            rows.append(dict(m,alternatives=[]))
    for point in rows:
        for other in point["alternatives"]:
            other["comparison"] = ("overlap" if abs(point["value"]-other["value"])<=other.get("reading_uncertainty",0)
                                   else "different_values_review")
    return sorted(rows,key=lambda p:p["temperature_C"]),intervals


def compile_series(plan, result, root, batch):
    check(result["status"]=="complete", "Incomplete base batch")
    out = []
    reject_grid(plan,plan["defaults"])
    for src in plan["papers"]:
        reject_grid(src,src.get("plot",{}))
        pdf = verified(batch, src)
        check(any(x["source_sha256"].lower()==src["sha256"].lower() and x["status"] in ("cached","read")
                  for x in result["paper_runs"]), "PDF not in completed batch")
        for item in src["series"]:
            cfg = {**plan["defaults"],**item}
            reject_grid(cfg,cfg.get("trace",{}))
            label = cfg["label"]
            printed = series_points(cfg, src, result["records"])
            table_rows,markers,pending,components = [],[],[],[]
            if "source_table" in cfg or "source_table" in src:
                table = cfg.get("source_table",src.get("source_table"))
                check(table.get("figure") and table.get("marker_review"),"Confirm the author data belong to plotted points")
                table_rows = read_sheet(verified(root,table), table, label)
                check(len(table_rows)==table["visible_markers"], "Source rows and plotted markers differ")
            if "component_table" in src:
                table = src["component_table"]
                components = read_components(verified(root,table), table, label)
                for component in components:
                    component.update(sample=cfg["sample"], source_sha256=src["sha256"],
                                     normalization_applied=False, ranking_eligible=False)
            if "trace" in cfg:
                plot = cfg.get("plot",src.get("plot"))
                check(plot and not plot.get("independent_axis"), "Use property_observations.py for non-temperature axes")
                markers,pending = read_plot(pdf,plot,cfg["trace"])
            for p in printed+table_rows+markers+pending:
                p.update(unit=cfg["unit"], sample=cfg["sample"], property=cfg["property"],
                         measured_quantity=cfg["quantity"],source_sha256=src["sha256"],
                         comparison_status="comparison_not_assessed", normalization_applied=False,
                         normalization_required=cfg["normalization_required"], ranking_eligible=False)
                p["verification_status"]="source_located_not_human_verified"
                if "conditions" not in p:
                    p["conditions"]=dict(cfg["conditions"])
                    if "temperature_C" in p:
                        p["conditions"]["temperature_C"]=p["temperature_C"]
            points,intervals = reconcile(printed,table_rows,markers)
            check(points or intervals or pending,"No experimental evidence")
            out.append({"label":label,"sample":cfg["sample"],"series":cfg["series"],"source_path":src["path"],
                        "source_sha256":src["sha256"],"property":cfg["property"],"quantity":cfg["quantity"],
                        "points":points,"pending":pending,"reported_intervals":intervals,
                        "components":components,"notes":cfg["notes"],
                        "calibration":dict(plot,trace=cfg["trace"]) if "trace" in cfg else None})
    check(out and len({(s["source_sha256"],s["sample"],s["series"],s["property"],s["quantity"]) for s in out})==len(out),
          "No series or duplicate series")
    points = [p for s in out for p in s["points"]]
    stats = {"papers":len({s["source_sha256"] for s in out}),"series":len(out),"unique_points":len(points),
             "by_acquisition":dict(Counter(p["acquisition"] for p in points)),
             "alternate_reports":sum(len(p["alternatives"]) for p in points),
             "reported_intervals":sum(len(s["reported_intervals"]) for s in out),
             "components":sum(len(s["components"]) for s in out),"pending":sum(len(s["pending"]) for s in out)}
    return {"schema_version":2,"base_run_id":result["run_id"],"base_digest":digest(result),"plan_sha256":digest(plan),
            "scope":"Observed points for reviewed protocols only. Graph temperatures are estimates from marker centers. No sampling grid.",
            "sources":[{k:v for k,v in src.items() if k not in ("series","plot")} for src in plan["papers"]],
            "status":"partial" if stats["pending"] else "processed","summary":stats,"series":out}


def inventory(result):
    """Index exact pairings only. Keep graph and supplement work open even on reported rows."""
    fields = ("source_sha256", "source_path", "sample", "property", "measured_quantity",
              "conditions", "result_kind", "value", "unit", "operator", "observation_id",
              "page", "review_reasons", "comparison_status")
    rows, unresolved, excluded = [], [], []
    for row in result["records"]:
        if row["result_kind"] not in {"scalar", "bound", "interval"}:
            continue
        pair = {key: row[key] for key in fields if key in row}
        if row.get("property") and not original_observation(row):
            excluded.append(dict(pair,reason="Requires primary measured evidence"))
            continue
        t = row["conditions"].get("temperature_C")
        if type(t) in (int,float) and math.isfinite(t):
            rows.append(pair)
        else:
            unresolved.append(pair)
    cues = re.compile(r"curve|graphical|fig(?:ure)?[. ]|supplement|source data|图|曲线|补充|附表|测点",re.I)
    queue = [c for c in result["coverage"] if c["status"] in ("unresolved","figure_only")
             or cues.search(c.get("reason") or "")]
    from property_observations import observations
    return {"run_id":result["run_id"], "pairs":rows,"without_single_temperature":unresolved,
            "review_candidates":queue, "excluded_nonprimary":excluded,
            "excluded_asr":[p for p in excluded if str(p["property"]).casefold() in ("asr","rp","aspr")],
            "observations":observations(result,original_observation)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("root","batch","results","plan","output"):
        parser.add_argument("--"+field, required=True, type=Path)
    parser.add_argument("--validate-only",action="store_true")
    args=parser.parse_args()
    root=args.root.resolve()
    batch=local(root,args.batch)
    folder=local(batch,args.results)
    plan=local(root,args.plan)
    dest=local(batch,args.output)
    check(dest.suffix==".json" and dest!=plan and not dest.is_relative_to(folder), "Write a separate derived JSON")
    def load(path):
        return json.loads(path.read_text(encoding="utf-8-sig"))
    result=load(folder/"experimental_results.json")
    status=load(folder/"experimental_run_status.json")
    check(status["status"]=="complete" and status["run_id"]==result["run_id"], "Run ID mismatch")
    payload=compile_series(load(plan),result,root,batch)
    if args.validate_only:
        check(load(dest)==payload,"Series output does not match replay")
    else:
        if dest.exists():
            old=load(dest)
            check(isinstance(old,dict) and old.get("base_run_id")==result["run_id"] and "series" in old,
                  "Choose a new output for a different run")
        write_atomic(dest,payload)
    print(json.dumps(payload["summary"]))


if __name__=="__main__":
    main()
