import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from PIL import Image, ImageDraw
from openpyxl import Workbook
from extract_measurement_series import digitize, inventory, original_observation
from property_observations import basis,valid_units
from property_supplements import scan


class PropertyTests(unittest.TestCase):
    def test_primary_and_method_scope(self):
        p=dict(sample="B",source_sha256="sha",property="oxygen_diffusion_coefficient",
               measured_quantity="oxygen_diffusion_coefficient",scope_decision="in_scope",
               evidence_type="derived_from_measured_data",unit="cm²/s",observation_id="1",value=.001,
               result_kind="scalar",conditions=dict(temperature_C=613,elapsed_time_h=7.1),
               evidence=[dict(page=1,text="Dchem and kchem")])
        self.assertTrue(original_observation(p))
        self.assertEqual(basis(p),"Dchem")
        self.assertEqual(basis(dict(p,evidence=[dict(text="D* and Dchem")])),"unresolved")
        for key in ("converted","model_prediction","interpolated","extrapolated","fit_sample","standardized"):
            self.assertFalse(original_observation(dict(p,data_status=key)))
        source=dict(run_id="a",coverage=[],records=[p,dict(p,acquisition="database"),
                    dict(p,unit="cm/s"),dict(p,result_kind="interval",value=[0,1])],
                    preparation_steps=[dict(source_sha256=h,sample=l,method="press") for h,l in
                                       [("sha","B"),("sha","A"),("other","B")]])
        out=inventory(source)
        self.assertEqual(len(out["excluded_nonprimary"]),1)
        obs=out["observations"]
        self.assertEqual(len(obs["points"]),1)
        self.assertEqual(len(obs["points"][0]["preparation_candidate_ids"]),1)
        self.assertEqual(len(obs["intervals_and_bounds"]),1)
        self.assertEqual(obs["time_and_exposure"][0]["protocol"]["elapsed_time_h"],7.1)
        self.assertEqual(len(obs["pending"]),1)

    def test_cited_database_value_cannot_replace_author_measurement(self):
        primary = dict(sample="A", source_sha256="paper", property="oxygen_diffusion_coefficient",
                       measured_quantity="oxygen_diffusion_coefficient", scope_decision="in_scope",
                       evidence_type="derived_from_measured_data", unit="cm²/s", result_kind="scalar",
                       conditions=dict(temperature_C=650, quantity_basis="Dchem"),
                       evidence=[dict(page=1, text="Dchem")], value=9e-5, observation_id="experiment")
        compiled = dict(primary, value=1.75e-4, observation_id="compilation",
                        provenance=dict(data_role="literature_experiment_with_explicit_original_reference"))
        out = inventory(dict(run_id="a", coverage=[], records=[compiled, primary], preparation_steps=[]))
        self.assertEqual([p["value"] for p in out["observations"]["points"]], [9e-5])
        self.assertEqual(len(out["excluded_nonprimary"]), 1)
        self.assertFalse(original_observation(dict(primary, source_type="secondary database")))
        self.assertFalse(original_observation(dict(primary, data_role="literature_compilation_training_value")))
        self.assertTrue(original_observation(dict(primary, origin="author_measurement")))

    def test_unit_carrier_and_vacancy(self):
        self.assertTrue(valid_units("oxygen_vacancy_concentration","vacancy_number_density","cm⁻³"))
        self.assertFalse(valid_units("oxygen_vacancy_concentration","vacancy_number_density","1"))
        self.assertFalse(valid_units("oxide_ion_conductivity","total","S/cm"))
        self.assertFalse(valid_units("oxygen_surface_exchange_coefficient","Dchem","cm²/s"))
        self.assertTrue(valid_units("oxygen_surface_exchange_coefficient","k*","cm/s"))
        self.assertTrue(valid_units("electrical_conductivity","total","S cm⁻¹"))

    def test_table_scope_duplicate_temperatures_and_hidden_sheets(self):
        with TemporaryDirectory() as td:
            f=Path(td)/"source.xlsx"
            book=Workbook()
            sheet=book.active
            sheet.append(["sample A"])
            sheet.append(["T","Measured δ","Predicted δ"])
            sheet.append([312,0,0.6])
            sheet.append([312,.1,.6])
            sheet.append([329,"=B3+1",.8])
            book.create_sheet("Dchem").sheet_state="hidden"
            book.save(f)
            c=dict(origin="author_measurement",sheet=sheet.title,header_row=2,sample="A",
                   header_checks=dict(A1="sample A",A2="T",B2="Measured δ",C2="Predicted δ"),
                   locator="Fig. 1",property="oxygen_nonstoichiometry_delta",basis="delta",
                   unit="1",conditions=dict(gas="air"),x_col=1,value_col=2,x_name="temperature_C")
            out=scan(f,dict(bindings=[c]))
            self.assertEqual(out["inventory"][1]["visibility"],"hidden")
            self.assertEqual([p["value"] for p in out["series"][0]["points"]],[0,.1])
            self.assertEqual(out["series"][0]["pending"][0]["row"],5)
            with self.assertRaises(ValueError):
                scan(f,dict(bindings=[dict(c,value_col=3)]))
            with self.assertRaises(ValueError):
                scan(f,dict(bindings=[dict(c,temperatures=[650])]))

    def test_no_line_sampling_non_temperature(self):
        im=Image.new("RGB",(180,120),"white")
        draw=ImageDraw.Draw(im)
        draw.line((10,65,160,65),"red",2)
        style=dict(rgb=[255,0,0],tolerance=25,core_px=5,min_core_px=7,max_span_px=15,
                   x_radius_px=3,reading_radius_px=4,legend="A",basis="marker",
                   highlight_filter_px=5,isolated_glossy_symbols=True)
        plot=dict(page=1,figure="Fig",panel_px=[0,0,180,120],x_ticks=[[0,0],[170,17]],
            independent_axis=dict(name="elapsed_time",unit="h",scale="linear"),
            y_axis=dict(scale="linear",ticks=[[0,1],[110,0]]))
        with self.assertRaisesRegex(ValueError,"No marker"):
            digitize(im,plot,style)
        for x in [36,129]:
            draw.rectangle((x-5,60,x+5,70),"red")
            draw.rectangle((x-2,62,x,64),"white")
        pts,_=digitize(im,plot,style)
        self.assertEqual([q["coordinate"]["value"] for q in pts],[3.6,12.9])
        self.assertNotIn("temperature_C",pts[0])
