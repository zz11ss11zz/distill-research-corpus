"""Read explicitly scoped conductivity and as-published symmetric-cell ASR."""
import re
import unicodedata
from sofc_reported_power import NUM, SEQ
from sofc_scoped_observations import extract_scoped
from sofc_composition_results import extract_composition_results
from sofc_conductivity_tables import extract_conductivity_tables
from sofc_region_results import extract_region_results
from sofc_point_series import extract_point_series
from sofc_parameter_series import extract_parameter_series
from sofc_expansion_tables import extract_expansion_tables


def extract_properties(documents):
    rows=[]
    for doc in documents:
        if doc["category"]!="paper":
            continue
        pages=[(p["page"]," ".join(unicodedata.normalize("NFKC",p["text"]).split())
                .replace("/C176C","°C").replace("cm /C01","cm−1")) for p in doc["pages"]]
        symmetric=set()
        for _,t in pages:
            symmetric.update(re.findall(r"symmetrical cell ([\w.-]+/[\w.-]+/[\w.-]+) was used for electrochemical impedance",t,re.I))
            symmetric.update(re.sub(r"\s+","",s) for s in re.findall(
                r"Table \d+ The fitting parameters as a function of temperature for ([A-Za-z0-9+ıδ. /−-]+?) in air under zero dc bias",t))
        scoped_sample=None
        if len(symmetric)==1:
            layers=next(iter(symmetric)).split("/")
            if len(layers)==3 and layers[0]==layers[-1]:
                scoped_sample=layers[0]
        rows.extend(extract_scoped(doc,pages,scoped_sample))
        rows.extend(extract_composition_results(doc, pages))
        rows.extend(extract_region_results(doc, pages))
        rows.extend(extract_conductivity_tables(doc))
        rows.extend(extract_point_series(doc, pages))
        rows.extend(extract_parameter_series(doc, pages))
        rows.extend(extract_expansion_tables(doc, pages))
        if len(symmetric)!=1:
            continue
        stack=symmetric.pop()
        if len(stack.split("/"))!=3 or stack.split("/")[0]!=stack.split("/")[-1]:
            continue
        sample=stack.split("/")[0]
        for pg,t in pages:
            def add(prop,value,unit,context,quote):
                rows.append(dict(property=prop,sample=sample,value=value,unit=unit,conditions=context,
                    page=pg,path=doc["path"],source_sha256=doc["sha256"],evidence=quote))
            method=re.search(r"Electrical conductivity of the sample was measured using ([^.]+?) method [^.]+? in air",t)
            peak=re.search(r"electrical con-? ?ductivity of "+re.escape(sample)+
                rf" sample in air\.[^.]*?around ({NUM}) °C,[^.]+\.\s*The conductivity of sample achieves a maximum of ({NUM}) S cm−1 at this temperature",t)
            if method and peak:
                add("electrical_conductivity",float(peak[2]),"S/cm",dict(temperature_C=float(peak[1]),
                    temperature_qualifier="around",method=method[1],atmosphere="air"),[method.group(),peak.group()])
            series=re.search(r"area specific resistance \(ASR\) of the two interfaces[^.]*\.\s*The ASR value is ("+
                SEQ+r") (?:X|Ω) cm2 at ("+SEQ+r") °C, respectively",t)
            gas=re.search(r"EIS measurement was carried out [^.]+? in air",t)
            if series and gas:
                vs,ts=[list(map(float,re.findall(NUM,g))) for g in series.groups()]
                if len(vs)==len(ts) and len(set(ts))==len(ts):
                    for v,temp in zip(vs,ts):
                        add("ASR",v,"Ω·cm²",dict(cell=stack,temperature_C=temp,atmosphere="air",
                            method="EIS",normalization="two_interfaces_as_reported"),[series.group(),gas.group()])
            for tab in re.finditer(r"Table (\d+) The (?:corresponding )?fitting (?:parameters|results) (.{0,260}?)\(standard deviations[^)]*\)\.\s*(T|P) \((?:◦\s*C|atm)\) ([\d. ]+) L \(H\)",t):
                block=t[tab.end():].split("Table ",1)[0]
                row=re.search(r"ASR \((?:/DEL|Ω) cm2\s*\) ((?:\d[\d. ]*(?:× 10[−-]\d+)?)+)",block)
                if not row:continue
                raw=row[1].strip()
                vs=re.findall(NUM+r"(?: × 10[−-]\d+)?",raw)
                coords=tab[4].split()
                if len(vs)!=len(coords) or len(set(coords))!=len(coords):continue
                hdr=tab[2]
                if stack not in re.sub(r"\s+","",hdr) and "symmetric cell" not in hdr:continue
                fixed_temp=re.search(r"at ("+NUM+r") ◦\s*C",hdr)
                if tab[3]=="P" and not fixed_temp:continue
                if tab[3]=="T" and "in air under zero dc bias" not in hdr:continue
                for coord,val in zip(coords,vs):
                    ctx=dict(table=int(tab[1]),cell=stack,method="EIS",normalization="as_reported_in_symmetric_cell_table")
                    if tab[3]=="T":ctx.update(temperature_C=float(coord),atmosphere="air",dc_bias=0)
                    else:
                        ctx.update(temperature_C=float(fixed_temp[1]),oxygen_partial_pressure_atm=float(coord))
                        humid=re.search(r"water vapor \(("+NUM+r") vol\.%\)",hdr)
                        if humid:ctx["water_vol_pct"]=float(humid[1])
                    add("ASR",float(val.replace(" × 10−","e-").replace(" × 10-","e-")),"Ω·cm²",ctx,[tab.group(),row.group()])
    return rows
