"""Point, event and method evidence for a completed local experimental batch."""
import argparse
import json
import math
import re
from collections import defaultdict
from pathlib import Path
from evidence_audit import digest, write_atomic
from validate_source_reading import blanket_flag
from quantity_contract import normalized_unit, UNIT_PATTERNS

BASIS = {
    "oxygen_diffusion_coefficient": {"Dchem", "D*", "Dself", "D_bulk", "unresolved"},
    "oxygen_surface_exchange_coefficient": {"kchem", "k*", "unresolved"},
    "electrical_conductivity": {"total", "electronic", "electrical_unspecified"},
    "oxide_ion_conductivity": {"oxide_ion"},
    "oxygen_nonstoichiometry_delta": {"delta", "oxygen_content"},
    "oxygen_vacancy_concentration": {"vacancy_fraction","vacancy_number_density","vacancy_molar_concentration"},
}
DIMENSIONS = {
    "oxygen_diffusion_coefficient":"diffusivity","oxygen_surface_exchange_coefficient":"velocity",
    "electrical_conductivity":"conductivity","oxide_ion_conductivity":"conductivity",
    "oxygen_nonstoichiometry_delta":"ratio","vacancy_fraction":"ratio",
    "vacancy_number_density":"number_density","vacancy_molar_concentration":"molar_concentration",
    "lattice_parameter":"length",
}
def require(test,msg):
    if not test:
        raise ValueError(msg)


def basis(row):
    key = row.get("property")
    c = row["conditions"]
    explicit = c.get("quantity_basis")
    if explicit:
        return explicit
    if key=="oxygen_nonstoichiometry_delta":
        return "oxygen_content" if row.get("measured_quantity")=="oxygen_content" else "delta"
    if key=="oxygen_vacancy_concentration":
        return row.get("measured_quantity")
    if key=="oxide_ion_conductivity":
        return "oxide_ion"
    if key not in BASIS:
        return row.get("measured_quantity")
    if key=="electrical_conductivity":
        return "electrical_unspecified"
    phrase = " ".join([str(c.get("coefficient","")),str((row.get("quantity_evidence") or {}).get("text",""))]
                      +[e.get("text","") for e in row.get("evidence",[])])
    hits = [name for name in BASIS[key] if name!="unresolved" and
            re.search(r"(?<![a-z])"+re.escape(name)+r"(?![a-z])",phrase,re.I)]
    if not hits and key=="oxygen_diffusion_coefficient" and "bulk" in str(c.get("diffusion_basis","")).lower():
        return "D_bulk"
    return hits[0] if len(hits)==1 else "unresolved"


def valid_units(prop,kind,unit):
    if prop in BASIS and kind not in BASIS[prop]:
        return False
    dimension = DIMENSIONS.get(kind,DIMENSIONS.get(prop))
    if dimension is None:
        return bool(unit)
    if not isinstance(unit,str):
        return False
    if kind in ("delta","oxygen_content") and unit in ("δ","O/f.u."):
        return True
    if kind=="vacancy_fraction" and unit=="vacancies/f.u.":
        return True
    return bool(re.fullmatch(UNIT_PATTERNS[dimension],normalized_unit(unit)))


def observations(result, primary):
    groups = defaultdict(list)
    prep = {}
    for key in ("preparation_steps","test_preparation_steps","pending_preparation_steps"):
        for step in result.get(key,[]):
            sid = digest([key,step])
            prep[sid] = dict(step,group=key)
            if step.get("sample") and step.get("source_sha256") and key!="pending_preparation_steps":
                groups[step["source_sha256"],step["sample"]].append(sid)
    out = {k:[] for k in ("points","intervals_and_bounds","qualitative","pending","time_and_exposure","components_and_ratios")}
    for row in result["records"]:
        if not row.get("property") or not primary(row):
            continue
        c = row["conditions"]
        item = {k:row[k] for k in ("observation_id","source_sha256","source_path","sample","property",
                "measured_quantity","result_kind","value","unit","page","evidence","conditions",
                "evidence_type","missing_conditions","review_reasons","operator") if k in row}
        item["basis"] = basis(row)
        item["status"] = row.get("comparison_status", "comparison_not_assessed")
        if blanket_flag(item["status"]):
            item["status"] = "legacy_check_unresolved"
        item["check_results"] = row.get("check_results", [])
        item["preparation_candidate_ids"]=groups.get((row.get("source_sha256"),row.get("sample")),[])
        keys = [k for k in c if re.search(r"time|duration|exposure|stage|state|cycle|aging|recovery|load|bias|poison",k,re.I)]
        if keys and row.get("observation_id"):
            out["time_and_exposure"].append(dict(observation_id=row["observation_id"],
                protocol={k:c[k] for k in keys},sample=row.get("sample"),source_sha256=row.get("source_sha256")))
        if row["result_kind"]=="qualitative":
            dest = "qualitative"
        elif row["result_kind"]!="scalar":
            dest = "intervals_and_bounds"
        elif item["basis"]=="localized_resistance" or str(row.get("measured_quantity","")).endswith("_ratio"):
            dest="components_and_ratios"
        elif row["property"] in BASIS and (not valid_units(row["property"],item["basis"],row.get("unit"))
                or item["basis"]=="unresolved" or str(row.get("measured_quantity","")).endswith("_ratio")):
            item["reason"]="Check quantity, carrier, reported denominator or unit"
            dest="pending"
        elif not (row.get("evidence") and row.get("source_sha256") and row.get("sample") and
                  type(row.get("value")) in (int,float) and math.isfinite(row["value"])):
            dest="pending"
        elif row["property"] in BASIS and not any(type(c.get(k)) in (int,float) for k in
                ("temperature_C","temperature_K","elapsed_time_h","elapsed_time_s","oxygen_partial_pressure_atm")):
            item["reason"]="No single measured coordinate. Inspect original conditions."
            dest="pending"
        else:
            dest="points"
        out[dest].append(item)
    out["preparation_steps"]=prep
    return out


def review(root,batch,result,plan):
    from extract_measurement_series import (verified, read_plot, reject_grid, inventory, series_points, reconcile)
    from property_supplements import scan
    require(result["status"]=="complete","Incomplete base run")
    out=inventory(result)
    out["plan_digest"]=digest(plan)
    out["base_digest"]=digest(result)
    out["supplements"]=[]
    out["series"]=[]
    reject_grid(plan)
    hashes={r["source_sha256"].lower() for r in result["paper_runs"] if r["status"] in ("read","cached")}
    seen=set()
    for source in plan["papers"]:
        pdf=verified(batch,source)
        sha=source["sha256"].lower()
        require(sha in hashes and sha not in seen,"Unverified or repeated parent")
        seen.add(sha)
        reject_grid(source)
        for file in source.get("supplements",[]):
            scan_result=scan(verified(root,file),file)
            out["supplements"].append(dict(scan_result,source_sha256=sha,path=file["path"],sha256=file["sha256"]))
        for series in source.get("series",[]):
            reject_grid(series)
            plot,trace=series["plot"],series["trace"]
            require(series.get("sample") and trace.get("legend") and series.get("axis_label") and
                    series.get("axis_side") in ("left","right") and series.get("evidence") and
                    valid_units(series["property"],series["basis"],series["unit"]),"Check panel, unit, label and basis")
            require(series["basis"]!="unresolved" and series.get("origin")=="experimental_markers",
                    "Experimental series assignment required")
            require(not plot.get("signed_axis") or series["property"] not in
                    ("ASR","oxygen_diffusion_coefficient","oxygen_surface_exchange_coefficient",
                     "oxide_ion_conductivity","electrical_conductivity"),"Invalid sign for property")
            pts,pending=read_plot(pdf,plot,trace)
            for p in pts+pending:
                p["conditions"]=dict(series.get("conditions",{}))
                if "temperature_C" in p:
                    require("temperature_C" not in p["conditions"],"Do not override marker temperature")
                    p["conditions"]["temperature_C"]=p["temperature_C"]
                p["ranking_eligible"]=False
            if series.get("record_ids"):
                require(not plot.get("independent_axis"),"Keep time and pressure series separate")
                explicit=series_points(series,source,result["records"])
                for row in explicit:
                    record=next(v for v in result["records"] if v["observation_id"]==row["observation_id"])
                    require(basis(record)==series["basis"],"Different measurement basis")
                    for k,v in series.get("conditions",{}).items():
                        if k in row["conditions"] and k!="method":
                            require(row["conditions"][k]==v,"Incompatible protocols")
                pts,intervals=reconcile(explicit,[],pts)
                require(not intervals,"Keep intervals separate")
            out["series"].append(dict(series,source_sha256=sha,points=pts,pending=pending))
    out["counts"]=dict(text_points=len(out["observations"]["points"]),
        graph_readings=sum(p["acquisition"]=="graph_estimate" for s in out["series"] for p in s["points"]),
        graph_alternates=sum(len(p.get("alternatives",[])) for s in out["series"] for p in s["points"]),
        pending_marks=sum(len(s["pending"]) for s in out["series"]),
        table_points=sum(len(t["points"]) for f in out["supplements"] for t in f["series"]),
        inspected_units=sum(len(f["inventory"]) for f in out["supplements"]))
    out["status"]="candidates_extracted"
    return out


def main():
    from extract_measurement_series import local
    ap=argparse.ArgumentParser(description=__doc__)
    for key in ("root","batch","results","plan","output"):
        ap.add_argument("--"+key,type=Path,required=True)
    ap.add_argument("--validate-only",action="store_true")
    args=ap.parse_args()
    root=args.root.resolve()
    batch=local(root,args.batch)
    results=local(batch,args.results)
    spec=local(root,args.plan)
    output=local(batch,args.output)
    require(output.suffix==".json" and not output.is_relative_to(results) and output!=spec,"Separate output required")
    def read(path):
        return json.loads(path.read_text(encoding="utf-8-sig"))
    result=read(results/"experimental_results.json")
    status=read(results/"experimental_run_status.json")
    require(status["status"]=="complete" and status["run_id"]==result["run_id"],"Run mismatch")
    payload=review(root,batch,result,read(spec))
    if args.validate_only:
        require(read(output)==payload,"Output differs from replay")
    else:
        require(not output.exists(),"Choose a new filename")
        write_atomic(output,payload)
    print(json.dumps(payload["counts"]))


if __name__=="__main__":
    main()
