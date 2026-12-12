import json
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

from PIL import Image

from escpos_kit.config import Config
from escpos_kit.design import bind_design, compile_design, layout_columns, load_data, load_design, parse_design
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
        document = compile_design(load_design(DESIGN), Config(), load_data(ORDER), DESIGN.parent)
        payload = encode_document(document, Config())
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
        payload = encode_document(document, Config())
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
