import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from PIL import Image, ImageDraw

from extract_measurement_series import (inventory, digitize, ordinate, temperature, reconcile, series_points,
                                        verified, local)
from test_experimental_entry import write_sample_pdf
import distill_complete_knowledge_base as core


class SeriesTests(unittest.TestCase):
    def test_axes(self):
        self.assertAlmostEqual(ordinate(150,dict(scale="log10",ticks=[[0,0],[200,-2]])),10**-1.5)
        self.assertAlmostEqual(ordinate(60,dict(scale="ln",ticks=[[0,0],[100,-5]])),math.exp(-3))
        self.assertAlmostEqual(temperature(10,dict(x_scale="1000/K",x_ticks=[[10,1],[510,1.5]])),726.85)
        with self.assertRaises(ValueError):
            temperature(10,dict(x_scale="1000/K",x_ticks=[[10,0],[510,1.5]]))

    def test_irregular_points_and_masked_legend(self):
        im=Image.new("RGB",(201,120),"white")
        draw=ImageDraw.Draw(im)
        style=dict(rgb=[0,0,0],tolerance=25,core_px=5,min_core_px=7,max_span_px=15,
                   x_radius_px=3,reading_radius_px=4,legend="A",basis="marker")
        plot=dict(page=1,figure="Fig",panel_px=[0,0,201,120],exclude_px=[[8,5,32,28]],
                  x_scale="C",x_ticks=[[0,480],[200,680]],y_axis=dict(scale="linear",ticks=[[0,2],[119,0]]))
        draw.line((0,100,200,50),"black",2)
        draw.rectangle((15,10,25,20),"black")
        with self.assertRaisesRegex(ValueError,"No marker"):
            digitize(im,plot,style)
        for x,y in [(31,93),(87,59),(192,44)]:
            draw.rectangle((x-5,y-5,x+5,y+5),"black")
        draw.rectangle((146,30,150,34),"black")
        pts,pending=digitize(im,plot,style)
        self.assertEqual([p["temperature_C"] for p in pts],[511,567,672])
        self.assertEqual([p["pixel"]["y_px"] for p in pts],[93,59,44])
        self.assertEqual(len(pending),1)
        self.assertNotIn("value",pending[0])
        for spec in [dict(temperatures=[650]),dict(windows=[[10,60]])]:
            with self.assertRaisesRegex(ValueError,"forbidden"):
                digitize(im,dict(plot,**spec),style)
        more,flags=digitize(im,dict(plot,reported_range_C=[530,630],range_evidence="p1"),style)
        self.assertEqual([p["temperature_C"] for p in more],[567])
        self.assertEqual(len(flags),3)

    def test_no_snapping_or_midpoint(self):
        graph=dict(temperature_C=608.3,temperature_uncertainty_C=3,value=.04)
        text=[dict(temperature_C=600,value=.05),dict(temperature_C=608,value=[.035,.045])]
        points,intervals=reconcile(text,[],[graph])
        self.assertEqual([p["temperature_C"] for p in points],[600,608.3])
        self.assertEqual(intervals,[text[1]])
        points,_=reconcile(text,[],[dict(graph,temperature_C=601.7)])
        self.assertEqual(points[0]["alternatives"][0]["temperature_C"],601.7)

    def test_temperature_interval_and_review(self):
        src=dict(run_id="1",records=[dict(result_kind="scalar",conditions={"temperature_C":[300,900]},value=0.1),
                                     dict(result_kind="bound",conditions={"temperature_C":650},operator=">",value=0.6)],
                 coverage=[dict(status="reported",reason="Additional points in Fig. 4")])
        index=inventory(src)
        self.assertEqual(len(index["without_single_temperature"]),1)
        self.assertEqual(index["pairs"][0]["operator"],">")
        self.assertEqual(len(index["review_candidates"]),1)

    def test_secondary_asr_cannot_enter_points(self):
        spec=dict(record_ids=["a"*16],property="ASR",quantity="polarization_resistance",sample="A",unit="Ω cm²")
        row=dict(observation_id="a"*64,property="ASR",measured_quantity=spec["quantity"],source_sha256="x",
                 sample="A",unit=spec["unit"],result_kind="scalar",conditions={"temperature_C":612},page=1,
                 evidence=[],value=.1,missing_conditions=[],review_reasons=[],
                 scope_decision="in_scope",evidence_type="derived_from_measured_data")
        bad=[dict(row, data_status="converted"),dict(row, acquisition="interpolated"),
             dict(row, evidence_type="cited_result"),dict(row,scope_decision="pending"),
             dict(row, conditions={"temperature_C":612,"temperature_method":"extrapolated"})]
        idx=inventory(dict(run_id="a",records=[row]+bad,coverage=[]))
        self.assertEqual(len(idx["pairs"]),1)
        self.assertEqual(len(idx["excluded_asr"]),len(bad))
        for item in bad:
            with self.assertRaisesRegex(ValueError,"primary experimental"):
                series_points(spec,dict(sha256="x"),[item])

    def test_identity_and_protocol(self):
        spec=dict(record_ids=["a"*16],property="ASR",quantity="polarization_resistance",sample="A",unit="Ω cm²")
        row=dict(observation_id="a"*64,property="ASR",measured_quantity=spec["quantity"],source_sha256="x",
                 sample="B",unit=spec["unit"],result_kind="scalar",conditions={"temperature_C":600},page=1,
                 scope_decision="in_scope",evidence_type="direct_measurement",
                 evidence=[],value=1,missing_conditions=[],review_reasons=[])
        with self.assertRaises(ValueError):
            series_points(spec,dict(sha256="x"),[row])
        row["sample"]="A"
        self.assertEqual(series_points(spec,dict(sha256="x"),[row])[0]["temperature_C"],600)
        with self.assertRaises(ValueError):
            series_points(dict(spec,record_ids=spec["record_ids"]*2),dict(sha256="x"),[row])

    def test_file_identity(self):
        with TemporaryDirectory() as td:
            root=Path(td)
            (root/"example").write_bytes(b"different source")
            with self.assertRaises(ValueError):
                verified(root,dict(path="example",sha256="0"*64))
            with self.assertRaises(ValueError):
                local(root,"../outside")

    def test_recover_pdf_text(self):
        with TemporaryDirectory() as td:
            path=Path(td)/"sample.pdf"
            write_sample_pdf(path)
            with patch("pypdf._page.PageObject.extract_text",side_effect=ValueError("broken text")):
                with patch.object(core,"fact_candidates",return_value=[]):
                    doc,_=core.extract_pdf(path,dict(category="paper",path="sample.pdf",source_id="x",
                                                     sha256="a"*64,alias_paths=[],size_bytes=path.stat().st_size))
            self.assertIn("28 S/cm",doc["pages"][0]["text"])
            self.assertEqual(doc["pages"][0]["text_source"],"embedded_pdfium_fallback")
