import json
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

from PIL import Image

from escpos_kit.config import Config
from escpos_kit.design import (
    bind_design,
    compile_design,
    layout_columns,
    load_data,
    load_design,
    parse_design,
    render_free_band,
)
from escpos_kit.encode import encode_document
from escpos_kit.preview import render_preview

ROOT = Path(__file__).resolve().parents[1]
DESIGN = ROOT / "examples" / "designs" / "ornek-kafe.json"
ORDER = ROOT / "examples" / "designs" / "order.json"


class DesignTest(unittest.TestCase):
    def test_sample_round_trip_and_rejected_keys(self):
        design = load_design(DESIGN)
        again = parse_design(json.loads(json.dumps(design)))
        self.assertEqual(again["name"], "Örnek Kafe")
        self.assertEqual(again["paper"], "80mm")
        broken = json.loads(json.dumps(design))
        broken["version"] = 2
        with self.assertRaises(ValueError):
            parse_design(broken)
        broken = json.loads(json.dumps(design))
        broken["extra"] = True
        with self.assertRaises(ValueError):
            parse_design(broken)

    def test_placeholders_repeat_and_skip_empty_notes(self):
        bound = bind_design(load_design(DESIGN), load_data(ORDER))
        blocks = bound["bands"][0]["blocks"]
        texts = [block["text"] for block in blocks if block["type"] == "text"]
        self.assertIn("ÖRNEK KAFE", texts)
        self.assertIn("Nakit", texts)
        notes = [text for text in texts if "acı sos" in text or "köpüklü" in text]
        self.assertEqual(len(notes), 2)
        self.assertFalse(any(text.strip() == "" for text in texts))
        names = []
        for block in blocks:
            if block["type"] != "columns":
                continue
            for column in block["columns"]:
                if "köfte" in column["text"] or "çorbası" in column["text"] or "kahvesi" in column["text"]:
                    names.append(column["text"])
        self.assertEqual(len(names), 4)
        self.assertTrue(names[1].startswith("Çiğ"))

    def test_three_columns_keep_the_price_on_the_first_line(self):
        rows = layout_columns(
            [
                {"text": "1", "chars": 3, "align": "left"},
                {"text": "Çiğ köfte dürüm, acılı, bol yeşillik ve nar ekşili", "weight": 1, "align": "left"},
                {"text": "120,00", "chars": 8, "align": "right"},
            ],
            42,
        )
        self.assertGreater(len(rows), 1)
        self.assertEqual(len(rows[0]), 42)
        self.assertTrue(rows[0].endswith("120,00"))
        self.assertFalse(rows[1].strip().endswith("120,00"))
        self.assertIn("Çiğ", rows[0])

    def test_sample_prints_native_text_and_a_picture(self):
        document = compile_design(load_design(DESIGN), Config(text_mode="native"), load_data(ORDER), DESIGN.parent)
        payload = encode_document(document, Config(text_mode="native"))
        self.assertIn("Nakit".encode("cp857"), payload)
        self.assertIn("Çiğ".encode("cp857"), payload)
        self.assertEqual("Çiğ".encode("cp857")[:3], bytes((0x80, 0x69, 0xA7)))
        self.assertIn(b"\x1dB\x01", payload)
        self.assertIn(b"\x1b*\x21", payload)
        self.assertTrue(payload.endswith(b"\x1dV\x42\x03"))
        preview = render_preview(document, Config(), scale=1)
        self.assertEqual(preview.width, 576)
        self.assertGreater(preview.height, 400)

    def test_text_only_design_stays_on_text_commands(self):
        design = {
            "version": 1,
            "paper": "80mm",
            "cut": "none",
            "feed": 0,
            "bands": [
                {
                    "layout": "flow",
                    "blocks": [
                        {"type": "text", "text": "Çay {{name}}", "bold": True},
                        {
                            "type": "columns",
                            "columns": [
                                {"text": "{{qty}}", "chars": 4},
                                {"text": "{{name}}", "weight": 1},
                                {"text": "{{price}}", "chars": 6, "align": "right"},
                            ],
                        },
                    ],
                }
            ],
        }
        document = compile_design(design, data={"name": "şekerli", "qty": "2", "price": "15 TL"})
        payload = encode_document(document, Config(text_mode="native"))
        self.assertNotIn(b"\x1b*\x21", payload)
        self.assertIn("Çay şekerli".encode("cp857"), payload)
        self.assertIn("2".encode("cp857"), payload)

    def test_free_band_is_one_bitmap(self):
        design = {
            "version": 1,
            "cut": "none",
            "feed": 0,
            "bands": [
                {
                    "layout": "free",
                    "height": 80,
                    "elements": [
                        {"type": "rect", "x": 4, "y": 4, "w": 200, "h": 60, "stroke": 2},
                        {"type": "text", "x": 12, "y": 16, "w": 180, "h": 32, "text": "çÇğĞ", "align": "center", "bold": True},
                    ],
                }
            ],
        }
        document = compile_design(design)
        self.assertEqual(len(document.blocks), 1)
        payload = encode_document(document, Config())
        self.assertIn(b"\x1b*\x21", payload)
        self.assertNotIn("çÇğĞ".encode("cp857"), payload)
        narrow = compile_design({**design, "paper": "58mm"})
        self.assertEqual(render_preview(narrow, Config(), scale=1).width, 384)

    def test_free_band_grows_and_a_wide_box_is_pulled_back(self):
        design = {
            "version": 1,
            "paper": "80mm",
            "cut": "none",
            "feed": 0,
            "bands": [
                {
                    "layout": "free",
                    "height": 80,
                    "elements": [
                        {"type": "rect", "x": 500, "y": 90, "w": 200, "h": 40, "stroke": 2, "fill": True},
                    ],
                }
            ],
        }
        warnings = []
        parsed = parse_design(design, warnings=warnings)
        band = parsed["bands"][0]
        element = band["elements"][0]
        self.assertEqual(design["bands"][0]["height"], 80)
        self.assertEqual(band["height"], 130)
        self.assertEqual(element["w"], 200)
        self.assertEqual(element["x"], 576 - 200)
        self.assertEqual(element["y"], 90)
        self.assertTrue(any("fitted to the paper" in note for note in warnings))
        image = render_free_band(band, 576)
        self.assertEqual(image.size, (576, 130))
        self.assertEqual(image.getpixel((575, 100)), (0, 0, 0))
        self.assertNotEqual(image.getpixel((10, 10)), (0, 0, 0))
        document = compile_design(design, warnings=[])
        self.assertEqual(len(document.blocks), 1)

    def test_free_band_clips_at_the_height_cap_and_narrow_paper(self):
        warnings = []
        parsed = parse_design(
            {
                "version": 1,
                "cut": "none",
                "feed": 0,
                "bands": [
                    {
                        "layout": "free",
                        "height": 80,
                        "elements": [{"type": "rect", "x": 0, "y": 1100, "w": 20, "h": 200, "fill": True}],
                    }
                ],
            },
            warnings=warnings,
        )
        element = parsed["bands"][0]["elements"][0]
        self.assertEqual(parsed["bands"][0]["height"], 1200)
        self.assertEqual(element["y"], 1100)
        self.assertEqual(element["h"], 100)
        self.assertTrue(any("clipped" in note for note in warnings))
        narrow = []
        fitted = parse_design(
            {
                "version": 1,
                "paper": "58mm",
                "cut": "none",
                "feed": 0,
                "bands": [
                    {
                        "layout": "free",
                        "height": 64,
                        "elements": [{"type": "ellipse", "x": -12, "y": 8, "w": 80, "h": 40}],
                    }
                ],
            },
            warnings=narrow,
        )
        box = fitted["bands"][0]["elements"][0]
        self.assertEqual(box["x"], 0)
        self.assertEqual(box["w"], 80)
        self.assertLessEqual(box["x"] + box["w"], 384)
        self.assertTrue(narrow)
        with self.assertRaises(ValueError):
            parse_design(
                {
                    "version": 1,
                    "cut": "none",
                    "feed": 0,
                    "bands": [
                        {
                            "layout": "free",
                            "height": 40,
                            "elements": [{"type": "line", "x": 1.5, "y": 1, "w": 10, "h": 2}],
                        }
                    ],
                }
            )

    def test_sample_free_stamp_stays_as_drawn(self):
        warnings = []
        parsed = parse_design(load_design(DESIGN), warnings=warnings)
        stamp = parsed["bands"][1]
        self.assertEqual(stamp["height"], 120)
        self.assertEqual(stamp["elements"][0]["w"], 504)
        self.assertEqual(warnings, [])

    def test_image_path_cannot_escape_the_allowed_root(self):
        design = {
            "version": 1,
            "cut": "none",
            "feed": 0,
            "bands": [{"layout": "flow", "blocks": [{"type": "image", "src": "../logo.png"}]}],
        }
        with self.assertRaises(ValueError):
            compile_design(design, base_dir=DESIGN.parent, roots=[DESIGN.parent])


class DesignCommandTest(unittest.TestCase):
    def test_print_design_writes_one_job(self):
        from escpos_kit.cli import main

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "job.bin"
            code = main(
                [
                    "print-design",
                    str(DESIGN),
                    "--data",
                    str(ORDER),
                    "--connection",
                    "file",
                    "--output",
                    str(output),
                    "--no-cut",
                    "--text-mode",
                    "native",
                ]
            )
            self.assertEqual(code, 0)
            payload = output.read_bytes()
            self.assertTrue(payload.startswith(b"\x1b@"))
            self.assertIn("Çiğ".encode("cp857"), payload)
            self.assertNotIn(b"\x1dV\x42\x03", payload)


class DesignerServerTest(unittest.TestCase):
    def setUp(self):
        from escpos_kit.designer.server import DesignerServer

        self.server = DesignerServer(port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def test_sample_page_and_preview(self):
        with urllib.request.urlopen(self.base + "/") as response:
            page = response.read().decode("utf-8")
        self.assertIn("Fiş tasarımı", page)
        with urllib.request.urlopen(self.base + "/api/sample") as response:
            sample = json.loads(response.read().decode("utf-8"))
        self.assertEqual(sample["design"]["name"], "Örnek Kafe")
        body = json.dumps({"design": sample["design"], "data": sample["data"], "source": "sample"}).encode("utf-8")
        request = urllib.request.Request(self.base + "/api/preview", data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request) as response:
            png = response.read()
            self.assertEqual(response.headers["Content-Type"], "image/png")
        self.assertTrue(png.startswith(b"\x89PNG"))
        from io import BytesIO

        with Image.open(BytesIO(png)) as image:
            self.assertEqual(image.width, 576 * 2)

    def test_overflow_still_previews(self):
        design = {
            "version": 1,
            "paper": "80mm",
            "cut": "none",
            "feed": 0,
            "bands": [
                {
                    "layout": "free",
                    "height": 80,
                    "elements": [
                        {"type": "text", "text": "AFİYET OLSUN", "x": 16, "y": 16, "w": 200, "h": 32, "align": "left"},
                        {"type": "qr", "data": "https://example.com/menu", "x": 16, "y": 140, "w": 112, "h": 112},
                        {"type": "rect", "x": 560, "y": 16, "w": 80, "h": 48, "stroke": 2},
                        {"type": "ellipse", "x": 360, "y": 20, "w": 72, "h": 72, "stroke": 2},
                        {"type": "line", "x": 16, "y": 270, "w": 240, "h": 4, "stroke": 2},
                    ],
                }
            ],
        }
        body = json.dumps({"design": design, "data": {}, "source": "local"}).encode("utf-8")
        request = urllib.request.Request(self.base + "/api/preview", data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request) as response:
            png = response.read()
            note = response.headers.get("X-Escpos-Warnings") or ""
            self.assertEqual(response.status, 200)
        self.assertIn("fitted to the paper", note)
        self.assertNotIn("does not fit", note)
        from io import BytesIO

        with Image.open(BytesIO(png)) as image:
            self.assertEqual(image.width, 576 * 2)
            self.assertGreater(image.height, 280 * 2)
