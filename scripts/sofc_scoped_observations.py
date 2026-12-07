"""Bind local quantities to their property, specimen role and reporting basis."""
import json
import re
import unicodedata

NUMBER = r"\d+(?:\.\d+)?"
RANGE = rf"({NUMBER})\s*(?:[–—-]|\bto\b)\s*({NUMBER})"
COND_UNIT = r"(?:S\s*/\s*cm|S\s*cm\s*[−-]1)\b"
AREA_UNIT = r"(?:Ω|ohm|/DEL|X)\s*[·.]?\s*cm\s*\^?2\b"
TEMP = rf"({NUMBER})\s*[°◦]\s*C"
ION = r"(?:oxide[- ]ion(?:ic)?|oxygen[- ]ion(?:ic)?|ionic)\s+conductivit(?:y|ies)"
YSZ = r"(?:\bYSZ\b|yttria[- ]stabili[sz]ed zirconia)"
CONTACT = r"(?:in contact with|mixed with|mixture with|compatible with|react(?:s|ed)? with|interface with|compatibility with)"

def normalize(text):
    text = " ".join(unicodedata.normalize("NFKC",text).split())
    text = re.sub(r"([a-z])- ([a-z])",r"\1\2",text)
    return text.replace("/C176C","°C").replace("cm /C01","cm−1")

def scoped_candidate(name, text):
    """Restrict only these SOFC catalog targets. Keep unassigned evidence in facts."""
    text=normalize(text)
    if name=="ysz_high_temperature_compatibility":
        return bool(re.search(CONTACT+r"\s+(?:the\s+)?"+YSZ,text,re.I) or
                    re.search(YSZ+r"\s+(?:mixture|interface|diffusion couple|reacted with)",text,re.I)
                    or re.search(r"(?:mixture|interface|diffusion couple) (?:of|between) [^.;]{1,60} (?:and|with) "+YSZ,text,re.I))
    if name=="oxide_ion_conductivity":
        for clause in re.split(r"[;]|\.\s+|\b(?:whereas|while|but)\b",text,flags=re.I):
            if not re.search(ION,clause,re.I):continue
            if re.search(r"(?:of|in) (?:the )?(?:electrolyte|SDC|GDC|YSZ)\b",clause,re.I):continue
            numeric=rf"{NUMBER}(?:\s*[×x]\s*10[−-]?\d+|[eE][+-]?\d+)?"
            if re.search(ION+rf"\s*(?:of (?:the )?[\w.δ−-]+ )?(?:(?:was |is |reached |at |of |about |approximately |measured |estimated |attributed |equal to )|[=:~≈])*{numeric}\s*"+COND_UNIT,clause,re.I):
                return True
        return False
    return True

def extract_scoped(doc,pages,default_sample):
    found={}
    methods=[]
    for n,raw in pages:
        for m in re.finditer(r"(?:electrical|total) conductivity[^.;]{0,100}?(?:using|by|with)\s+(?:the )?(Van der Pauw|(?:dc )?four[- ](?:probe|point|terminal))(?: method)?[^.;]{0,150}?\bin (air|argon|nitrogen)\b",normalize(raw),re.I):
            methods.append((n,m[1],m[2],m.group()))
    def emit(prop,sample,value,unit,ctx,page,evidence):
        if not sample:return
        key=json.dumps([prop,sample,value,unit,ctx],sort_keys=True)
        row=found.setdefault(key,dict(property=prop,sample=sample,value=value,unit=unit,conditions=ctx,
            page=page,path=doc["path"],source_sha256=doc["sha256"],evidence=[],source_locations=[]))
        row["evidence"].append(evidence)
        row["source_locations"].append({"page":page,"text":evidence})
    for page,raw in pages:
        text=normalize(raw)
        sentences=re.split(r"(?<=[.!?])\s+(?=[A-Z])",text)
        for idx,s in enumerate(sentences):
            if re.search(r"reported by|previous work|according to|et al\.",s,re.I):continue
            # Intervals are independent extents. Never zip endpoints to temperatures.
            bound=s.split(", which")[0]
            val=re.search(RANGE+r"\s*"+COND_UNIT,bound,re.I)
            tr=re.search(RANGE+r"\s*[°◦]\s*C",bound)
            if not tr:
                tr=re.search(rf"\bbetween ({NUMBER}) and ({NUMBER})\s*[°◦]\s*C",bound,re.I)
            sample=re.search(r"conductivit(?:y|ies|y values) of (?:the )?([A-Za-z][A-Za-z0-9.-]+) (?:sample|specimen|pellet)",bound,re.I)
            named=sample[1] if sample else default_sample if default_sample and re.search(r"\b"+re.escape(default_sample)+r"\b",bound) else None
            if val and tr and named and re.search(r"\bconductivit",bound,re.I) and not re.search(ION,bound,re.I):
                ctx={"temperature_interval_C":list(map(float,tr.groups())),"endpoint_pairing":"unspecified"}
                if named==default_sample and len(methods)==1:
                    n,method,gas,basis=methods[0]
                    ctx.update(method=method,atmosphere=gas,method_page=n,method_evidence=basis)
                emit("electrical_conductivity",named,list(map(float,val.groups())),"S/cm",ctx,page,s)
            porous=re.search(r"\b(?:porosity|pore fraction|more porous|less porous)\b",s,re.I)
            if porous and not re.search(r"\bnot\s+(?:lower|higher|greater|smaller|more porous|less porous)",s,re.I):
                roles=re.findall(r"\b(cathode|anode|substrate|support|electrolyte)\b",s,re.I)
                diff=re.findall(r"\b(lower|higher|greater|smaller|less porous|more porous)\b",s,re.I)
                if len(roles)==2 and len(diff)==1 and roles[0].lower()!=roles[1].lower() and re.search(r"\bthan\b|compar(?:ed|ison) (?:to|with)",s,re.I):
                    emit("porosity",default_sample,diff[0].lower(),None,dict(result_kind="qualitative",
                        specimen_role=roles[0].lower(),comparison_role=roles[1].lower(),
                        method="SEM" if re.search(r"\bSEM\b|scanning electron",s,re.I) else None),page,s)
            temperatures=set(re.findall(TEMP,s))
            for cl in re.split(r"\b(?:while|whereas|but)\b|;",s,flags=re.I):
                if not re.search(r"polari[sz]ation resistance|area[- ]specific resistance|\bRp\b",cl,re.I):continue
                vals=re.findall(r"("+NUMBER+r")\s*"+AREA_UNIT,cl,re.I)
                if len(vals)!=1:continue
                if re.search(r"symmetr(?:ic|ical)\b",cl,re.I):
                    scope="symmetric_cell_author_reported"
                elif (re.search(r"single[- ]cell|full[- ]cell",cl,re.I)
                      and re.search(r"anod(?:e|ic)",cl,re.I) and re.search(r"cathod(?:e|ic)",cl,re.I)
                      and re.search(r"\bsum\b|\bcombined\b|\btotal\b|\bboth\b",cl,re.I)):
                    scope="whole_cell_anode_plus_cathode"
                else:continue
                if len(temperatures)!=1:continue
                ctx=dict(temperature_C=float(next(iter(temperatures))),normalization=scope)
                if re.search(r"\bin air\b",cl,re.I):ctx["atmosphere"]="air"
                elif scope=="whole_cell_anode_plus_cathode" and idx and re.search(r"air versus hydrogen",sentences[idx-1],re.I):
                    ctx.update(oxidant="air",fuel="hydrogen")
                emit("Rp",default_sample,float(vals[0]),"Ω·cm²",ctx,page,s)
    rows=list(found.values())
    for row in rows:
        if row["property"]=="Rp":
            row["approximate"]=any(re.search(r"∼|≈|~|\baround\b|\babout\b|approximately",v,re.I) for v in row["evidence"])
    # A less specific restatement on the same page can point to a unique
    # fully scoped statement. Keep the restatement as provenance.
    output=[]
    for row in rows:
        ctx=row["conditions"]
        matches=[r for r in rows if row["property"]=="Rp" and r["property"]=="Rp"
                 and r["sample"]==row["sample"] and r["value"]==row["value"]
                 and ctx.items()<r["conditions"].items()
                 and {l["page"] for l in row["source_locations"]}&{l["page"] for l in r["source_locations"]}]
        if len(matches)==1:
            matches[0]["source_locations"].extend(row["source_locations"])
            matches[0]["evidence"].extend(row["evidence"])
        else:output.append(row)
    return output
