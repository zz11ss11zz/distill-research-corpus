"""PDF fixtures in this file are generated in memory, without a plotting package."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
import hashlib
import math

import pypdfium2 as pdf
from sofc_chart_panels import gather
from vector_ecr import frames, text_axes


def vector_pdf(case="coincident"):
    stream = ["0 G 0 g .7 w 80 80 360 240 re S"]

    def label(x, y, value, up=False):
        angle = "0 1 -1 0" if up else "1 0 0 1"
        stream.append(f"BT /F 10 Tf {angle} {x} {y} Tm ({value}) Tj ET")

    for i in range(5):
        x = 80 + 90 * i
        y = 80 + 60 * i
        stream.append(f"{x} 80 m {x} 74 l S 80 {y} m 74 {y} l S")
        v = str(i * 25)
        label(x - len(v) * 2.78, 62, v)
        label(50, y - 3.5, f"{i / 4:.2f}")
    label(241, 40, r"Time \(s\)")
    label(27, 136, "Normalized conductivity", True)
    label(46, 14, "Fig. 1 ECR curves for Ox." if case != "fit" else "Fig. 1 Fitted ECR curves for Ox.")
    for i, (col, y) in enumerate([(".87 .05 .05", 132), (".05 .12 .88", 108)]):
        stream.append(f"{col} RG 1.6 w 286 {y} m 330 {y} l S")
        label(341, y - 3.5, str(600 + i * 100) + r" \260C")
        points = []
        for j in range(41):
            x = 85 + 8.75 * j
            z = 89 + 214 * (1 - math.exp(-j * (0.12 if not i or case != "diverge" else 0.06)))
            if case == "diverge" and 13 <= j <= 26:
                z = 89 + 214 * (1 - math.exp(-j * 0.12))
            points.append(f"{x:.5f} {z:.5f} " + ("l" if j else "m"))
        command = " ".join(points) + " S"
        if case == "hidden" and i == 0:
            command = "q 0 0 10 10 re W n " + command + " Q"
        if case == "dashed" and i == 0:
            command = "q [2 2] 0 d " + command + " Q"
        if case == "unpainted" and i == 0:
            command = command[:-1] + "n"
        if case == "duplicate" and i == 0:
            command += "\n" + command
        stream.append(command)
        if case == "whiteout" and i == 0:
            stream.append("q 1 g 81 82 358 232 re f Q")
    data = "\n".join(stream).encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 500 375] /Resources << /Font << /F 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length %d >>\nstream\n" % len(data) + data + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    raw = b"%PDF-1.4\n"
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(raw))
        raw += b"%d 0 obj\n" % i + obj + b"\nendobj\n"
    start = len(raw)
    raw += b"xref\n0 6\n0000000000 65535 f \n"
    for off in offsets:
        raw += b"%010d 00000 n \n" % off
    return raw + b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % start


def read_fixture(case):
    with TemporaryDirectory() as folder:
        root = Path(folder)
        binary = vector_pdf(case)
        (root / "panel.pdf").write_bytes(binary)
        key = hashlib.sha256(binary).hexdigest()
        return gather(root, [dict(path="panel.pdf", sha256=key)], {key: {"Ox": {}}}, [])


class VectorPanels(TestCase):
    def test_independent_vertices_of_fully_coincident_curves(self):
        data = read_fixture("coincident")
        self.assertEqual(data["issues"], [])
        rows = data["curves"]
        self.assertEqual(len(rows), 2)
        lower, upper = sorted(rows, key=lambda row: row["conditions"]["temperature_C"])
        self.assertEqual(lower["sample"], "Ox")
        self.assertEqual(lower["trace"]["covered_vertices"], 41)
        self.assertEqual(upper["trace"]["covered_vertices"], 0)
        self.assertNotEqual(lower["trace"]["page_object_index"], upper["trace"]["page_object_index"])
        for row in rows:
            self.assertFalse(row["ranking_eligible"])
            self.assertEqual(row["acquisition"], "pdf_path_vertices")
            self.assertEqual(len(row["samples"]), 41)
            for j, point in enumerate(row["samples"]):
                self.assertEqual(j, point["vertex_index"])
                self.assertAlmostEqual(point["time_s"], (5 + 8.75 * j) / 3.60, delta=0.17)
                self.assertAlmostEqual(
                    point["value"], (9 + 214 * (1 - math.exp(-j * 0.12))) / 240, delta=0.003
                )
                self.assertEqual("cover_object_index" in point, row is lower)
                self.assertEqual(point["break_before"], j == 0)

    def test_divergent_sections_keep_own_ordinates(self):
        rows = read_fixture("diverge")["curves"]
        self.assertEqual(len(rows), 2)
        a, b = [row["samples"] for row in rows]
        self.assertGreater(abs(a[10]["value"] - b[10]["value"]), 0.15)
        self.assertEqual(a[20]["value"], b[20]["value"])
        self.assertGreater(abs(a[36]["value"] - b[36]["value"]), 0.05)

    def test_reject_unpainted_clipped_dashed_fitted_and_duplicate_objects(self):
        for case in ("hidden", "dashed", "unpainted", "fit", "duplicate", "whiteout"):
            with self.subTest(case=case):
                self.assertFalse(read_fixture(case)["curves"])

    def test_rendering_is_unchanged_after_revealing_lower_strokes(self):
        from contextlib import closing

        with pdf.PdfDocument(vector_pdf()) as doc:
            page = doc[0]
            with closing(page.render()) as bitmap:
                before = bitmap.to_pil().tobytes()
            self.assertEqual(len(list(frames(page))), 1)
            with closing(page.render()) as bitmap:
                self.assertEqual(before, bitmap.to_pil().tobytes())

    def test_time_units_are_required(self):
        with pdf.PdfDocument(vector_pdf()) as doc:
            im, box, labs, _, meta = next(frames(doc[0]))
            invalid = [(x, z, y, "Time (h)" if "Time" in s else s, c) for x, z, y, s, c in labs]
            self.assertRaises(ValueError, text_axes, im, box, invalid)
