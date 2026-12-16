"""Inventory every supplied worksheet, table or PDF page. Only reviewed measured columns become points."""
import csv
from collections import Counter
import math
import re
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from property_observations import require, valid_units

TAGS = {
    "oxygen_defects":r"δ|vacanc|non.?stoichiometr|oxygen deficien|氧空位",
    "oxygen_diffusion":r"diffus|\bD\s*(?:chem|\*)|扩散",
    "surface_exchange":r"exchange|\bk\s*(?:chem|\*)|表面交换",
    "conductivity":r"conductivit|σ|S[ /·]cm|电导率",
    "resistance":r"\b(?:R[pd]|Rct|ASR|ASPR)\b|Ω|impedance",
    "structure":r"space group|lattice|crystal|cell parameters|Rietveld|XRD|晶格",
    "durability":r"stabil|poison|aging|degrad|recover|时间|老化|毒化|耐久",
    "cell_performance":r"power density|voltage|current density",
    "check_nonexperimental":r"predict|calculated|simulation|model|DFT|theor|δP|optimal|formation energy|预测",
}
BAD_COLUMN=re.compile(TAGS["check_nonexperimental"]+r"|interpola|extrapola|standardized|database|fitted line|拟合曲线|插值",re.I)


def labels(text):
    return [key for key,rx in TAGS.items() if re.search(rx,text,re.I)]


def is_number(v):
    return type(v) in (float,int) and math.isfinite(v)


def checked_headers(cfg):
    require(cfg.get("origin")=="author_measurement" and cfg.get("sample") and cfg.get("locator")
            and cfg.get("conditions") and cfg.get("header_checks"),"Missing sample, protocol or header evidence")
    require(valid_units(cfg["property"],cfg["basis"],cfg["unit"]) and cfg["basis"]!="unresolved","Check quantity basis or unit")
    from extract_measurement_series import reject_grid
    reject_grid(cfg)
    from openpyxl.utils import get_column_letter
    for c in [cfg["x_col"],cfg["value_col"]]+([cfg["error_col"]] if cfg.get("error_col") else []):
        addr=get_column_letter(c)+str(cfg["header_row"])
        require(addr in cfg["header_checks"] and not BAD_COLUMN.search(cfg["header_checks"][addr]),
                "Column has no reviewed header or is not measured")
    require(cfg["x_name"] in ("temperature_C","temperature_K","elapsed_time_h","elapsed_time_s",
            "oxygen_partial_pressure_atm","current_density_A_cm2","cycle","gas_fraction"),"Unspecified x coordinate")
    require(cfg["x_col"]!=cfg["value_col"],"Same x and value column")


def sheet_points(ws,cfg):
    checked_headers(cfg)
    from openpyxl.utils import get_column_letter,coordinate_to_tuple
    refs={coordinate_to_tuple(k):v for k,v in cfg["header_checks"].items()}
    require(max(i for i,j in refs)<=cfg["header_row"],"Data-row selections forbidden")
    points=[]
    pending=[]
    active=False
    for n,row in enumerate(ws.iter_rows(values_only=True),1):
        def get(col):
            return row[col-1] if 0<col<=len(row) else None
        if n<=cfg["header_row"]:
            for (i,j),expected in refs.items():
                if i==n:
                    require(get(j)==expected,"Unexpected table header, sample or unit")
            if n==cfg["header_row"]:
                active=True
            continue
        x=get(cfg["x_col"])
        y=get(cfg["value_col"])
        err=get(cfg["error_col"]) if cfg.get("error_col") else None
        if x is None and y is None:
            continue
        if not is_number(x) or not is_number(y) or (err is not None and (not is_number(err) or err<0)):
            pending.append({"row":n,"reason":"missing, formula, nonnumeric or negative error"})
            continue
        rec={cfg["x_name"]:x,"value":y,"row":n,"author_error":err,
             "value_cell":get_column_letter(cfg["value_col"])+str(n),
             "x_cell":get_column_letter(cfg["x_col"])+str(n)}
        if cfg.get("error_col"):
            rec["error_cell"]=get_column_letter(cfg["error_col"])+str(n)
        points.append(rec)
    require(active and (points or pending),"Missing mapped data")
    return dict(cfg,points=points,pending=pending)


def summarize(name,rows):
    preview=[]
    tags=set(labels(name))
    n=0
    for n,row in enumerate(rows,1):
        strings=[str(v) for v in row if isinstance(v,str) and v.strip()]
        if strings:
            text=" | ".join(strings)
            tags.update(labels(text))
            if len(preview)<4:
                preview.append([n,text[:450]])
    return dict(name=name,rows=n,hints=sorted(tags),headers=preview,status="review_required")


def scan(path,spec):
    inventory=[]
    series=[]
    suffix=path.suffix.lower()
    bindings=spec.get("bindings",[])
    if suffix in (".xlsx",".xlsm"):
        from openpyxl import load_workbook
        book=load_workbook(path,read_only=True,data_only=False,keep_links=False)
        try:
            for ws in book.worksheets:
                ws.reset_dimensions()
                inv=summarize(ws.title,ws.values)
                inv["visibility"]=ws.sheet_state
                inventory.append(inv)
                for cfg in bindings:
                    if cfg["sheet"]==ws.title:
                        series.append(sheet_points(ws,cfg))
        finally:
            book.close()
    elif suffix==".docx":
        ns="{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        with ZipFile(path) as z:
            root=ET.fromstring(z.read("word/document.xml"))
        def text(el):
            return "".join(c.text or "" for c in el.iter(ns+"t")).strip()
        captions={}
        last=""
        for el in root.find(ns+"body"):
            if el.tag==ns+"p" and text(el):
                last=text(el)
            if el.tag==ns+"tbl":
                captions[id(el)]=last
        for i,tbl in enumerate(root.iter(ns+"tbl"),1):
            grid=[[text(c) for c in row.findall(ns+"tc")] for row in tbl.findall(ns+"tr")]
            caption=captions.get(id(tbl),"")
            inv=summarize("Table "+str(i),grid)
            inv["caption"]=caption[:500]
            inv["hints"]=sorted(set(inv["hints"]+labels(caption)))
            inventory.append(inv)
            for cfg in bindings:
                if cfg["table"]!=i:
                    continue
                require(caption and caption==cfg["caption"] and not BAD_COLUMN.search(caption)
                        and cfg["origin"]=="author_measurement","Check table caption or origin")
                require(cfg.get("conditions") and cfg["sample_headers"],"Missing condition or sample binding")
                pts=[]
                if cfg["layout"]=="rows":
                    require(grid[0][cfg["value_col"]-1]==cfg["header"] and not BAD_COLUMN.search(cfg["header"])
                            and valid_units(cfg["property"],cfg["basis"],cfg["unit"]),"Invalid table header or dimension")
                    for n,row in enumerate(grid[1:],2):
                        label=row[cfg["sample_col"]-1]
                        if label not in cfg["sample_headers"]:
                            continue
                        token=row[cfg["value_col"]-1]
                        value=float(token)
                        require(is_number(value),"Bad numeric field")
                        pts.append(dict(row=n,column=cfg["value_col"],sample=label,value=value,as_printed=token))
                elif cfg["layout"]=="structure":
                    require(grid[1][0]=="Space group" and grid[2][0]=="Cell parameters/Å","Unknown refinement layout")
                    for j,label in enumerate(grid[0][1:],2):
                        if label not in cfg["sample_headers"]:
                            continue
                        token=grid[2][j-1]
                        matched=re.match(r"a\s*=\s*b\s*=\s*c\s*=\s*(\d+(?:\.\d+)?)(?=\s*[,;]|$)",token)
                        require(matched and grid[1][j-1],"Unresolved axes or space group")
                        pts.append(dict(sample=label,column=j,rows=[2,3],as_printed=token,
                                        space_group=grid[1][j-1],axes=["a","b","c"],value=float(matched[1]),unit="Å"))
                else:
                    raise ValueError("Unsupported table binding")
                require(Counter(x["sample"] for x in pts)==Counter(cfg["sample_headers"]),"Missing or repeated sample")
                series.append(dict(cfg,points=pts,pending=[]))
    elif suffix==".pdf":
        import pypdfium2 as pdfium
        with pdfium.PdfDocument(path.read_bytes()) as pdf:
            for n in range(len(pdf)):
                page=pdf[n]
                tx=page.get_textpage()
                content=tx.get_text_range()
                inventory.append(dict(page=n+1,hints=labels(content),
                    table_labels=re.findall(r"(?i)\btable\s*S?\d+\w?",content),
                    status="visual_review_required" if content.strip() else "image_only_review_required"))
                tx.close()
                page.close()
    elif suffix in (".csv",".tsv"):
        with path.open(encoding="utf-8-sig",newline="") as stream:
            inventory.append(summarize(path.name,csv.reader(stream,delimiter="\t" if suffix==".tsv" else ",")))
    else:
        inventory.append(dict(name=path.name,status="unsupported_review_required"))
    require(len(series)==len(bindings),"One or more supplemental bindings did not match")
    return dict(inventory=inventory,series=series,status="review_required")
