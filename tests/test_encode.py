import unittest
from pathlib import Path

from PIL import Image

from dataclasses import replace

from escpos_kit.config import Config
from escpos_kit.encode import PARTIAL_CUT, encode_document
from escpos_kit.layout import pair_rows
from escpos_kit.template import Document, load_template, parse_template

ROOT = Path(__file__).resolve().parents[1]


class EncodeTest(unittest.TestCase):
    def test_turkish_style_cut_and_no_injection(self):
        document = Document(cut="partial", trailing_feed=1)
        document.text("Çğ", align="center", bold=True, size="large")
        payload = encode_document(document, Config())
        expected = bytes.fromhex(
            "1b40"
            "1b744f"
            # ESC J 24, then ESC 3 54: room for a double-height glyph.
            "1b4a18 1b3336"
            "1b4d00 1b6101 1d2111 1b4501 1b2d00 1d4200"
            "80a7 0a"
            "1b32"
            "1b4d00 1b6100 1d2100 1b4500 1b2d00 1d4200"
            "0a"
            "1d564203"
        )
        self.assertEqual(payload, expected)
        self.assertTrue(payload.endswith(PARTIAL_CUT))
        self.assertEqual(payload.count(b"\x1b@"), 1)

    def test_underline_pair_rule_and_codepage_override(self):
        document = parse_template(
            {
                "codepage": "cp1254",
                "codepage_number": 48,
                "feed": 0,
                "cut": "none",
                "lines": [
                    {"text": "Çay", "underline": True},
                    {"left": "Ayran", "right": "30 TL", "font": "b"},
                    {"rule": {"title": "Ödeme"}},
                ],
            }
        )
        payload = encode_document(document, Config())
        self.assertIn(b"\x1bt\x30", payload)
        self.assertIn("Çay".encode("cp1254"), payload)
        self.assertIn(b"\x1b-\x01", payload)
        self.assertIn(b"\x1bM\x01", payload)
        pair = "Ayran" + " " * (56 - len("Ayran") - len("30 TL")) + "30 TL"
        self.assertIn(pair.encode("cp1254"), payload)
        self.assertIn(" Ödeme ".center(42, "-").encode("cp1254"), payload)
        self.assertNotIn(PARTIAL_CUT, payload)

    def test_invert_and_tall_font_b_pitch(self):
        payload = encode_document(
            Document(cut="none", trailing_feed=0).text("şŞ", font="b", size="tall", invert=True, underline=True),
            Config(),
        )
        self.assertIn(bytes((0x1B, 0x4A, 17, 0x1B, 0x33, 17 * 2 + 6)), payload)
        self.assertIn(b"\x1dB\x01", payload)
        self.assertIn(b"\x1b-\x01", payload)
        self.assertIn("şŞ".encode("cp857"), payload)
        self.assertTrue(payload.endswith(b"\x1b\x32"))

    def test_full_showcase_uses_every_feature(self):
        document = load_template(ROOT / "examples" / "full-showcase.yaml")
        payload = encode_document(document, Config())
        rows = pair_rows("1  Çiğ köfte dürüm, acılı, bol yeşillik ve nar ekşili", "120,00", 42)
        self.assertGreater(len(rows), 1)
        self.assertEqual(len(rows[-1]), 42)
        self.assertTrue(rows[-1].endswith("120,00"))
        self.assertIn(b"\x1b*\x21", payload)
        self.assertNotIn(b"\x1dv0", payload)
        self.assertIn(b"\x1dB\x01", payload)
        self.assertIn(bytes((0x1B, 0x4A, 24)), payload)
        self.assertIn("çÇğĞıİöÖşŞüÜ".encode("cp857"), payload)
        self.assertIn("Çiğ".encode("cp857"), payload)
        self.assertEqual("Çiğ".encode("cp857")[:3], bytes((0x80, 0x69, 0xA7)))
        self.assertIn("700,00 TL".encode("cp857"), payload)
        self.assertIn("Şekerli".encode("cp857"), payload)
        self.assertTrue(payload.endswith(PARTIAL_CUT))

    def test_dotless_i_is_not_folded_to_ascii(self):
        payload = encode_document(Document(cut="none", trailing_feed=0).text("ıİ"), Config())
        self.assertIn(bytes([0x8D, 0x98]), payload)
        self.assertNotIn(b"iI", payload)

    def test_lira_and_esc_in_text(self):
        payload = encode_document(Document(cut="none", trailing_feed=0).text("15 ₺\x1b"), Config())
        self.assertIn(b"15 TL ", payload)
        self.assertEqual(payload.count(b"\x1b@"), 1)
        self.assertNotIn(b"\x1b\x1b", payload)

    def test_paper_override_wraps_at_58mm(self):
        document = parse_template({"paper": "58mm", "cut": "none", "feed": 0, "lines": ["A" * 40]})
        payload = encode_document(document, Config())
        self.assertIn(b"A" * 32 + b"\n" + b"A" * 8 + b"\n", payload)

    def test_example_receipt_and_full_width_raster(self):
        payload = encode_document(load_template(ROOT / "examples" / "receipt.yaml"), Config())
        cig = "Çiğ köfte".encode("cp857")
        self.assertIn(cig, payload)
        self.assertEqual(cig[:3], bytes([0x80, 0x69, 0xA7]))
        self.assertNotIn(b"Cig", payload)
        self.assertNotIn(b"g kofte", payload)
        self.assertIn("İstanbul".encode("cp857"), payload)
        self.assertNotIn(b"\x1dv0", payload)
        self.assertTrue(payload.endswith(PARTIAL_CUT))
        black = Image.new("L", (576, 2), 0)
        image_doc = Document(cut="none", trailing_feed=0)
        image_doc.image(black, width="full", dither="threshold")
        image_payload = encode_document(image_doc, Config())
        # ESC * 33, width 576 = 0x0240, then one 24-dot band. Rows 0 and 1
        # are black, so the top byte of every column is 0xC0.
        self.assertIn(bytes([0x1B, 0x33, 24, 0x1B, 0x2A, 0x21, 0x40, 0x02]), image_payload)
        self.assertIn(bytes([0xC0, 0x00, 0x00]) * 576, image_payload)
        self.assertNotIn(b"\x1dv0", image_payload)
        self.assertTrue(image_payload.endswith(b"\x1b\x32\n"))
        raster_payload = encode_document(image_doc, replace(Config(), image_mode="raster"))
        header = bytes([0x1D, 0x76, 0x30, 0x00, 72, 0, 2, 0])
        self.assertIn(header + (b"\xff" * 72), raster_payload)

    def test_rejects_empty_document(self):
        with self.assertRaises(ValueError):
            encode_document(Document(), Config())


if __name__ == "__main__":
    unittest.main()
