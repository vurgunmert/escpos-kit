import json
import unittest
from pathlib import Path

from escpos_kit.template import Columns, Document, Qr, Rule, Text, load_template, parse_template

ROOT = Path(__file__).resolve().parents[1]


class TemplateTest(unittest.TestCase):
    def test_example_receipt_keeps_turkish(self):
        document = load_template(ROOT / "examples" / "receipt.yaml")
        texts = []
        for block in document.blocks:
            if isinstance(block, Text):
                texts.append(block.text)
            elif isinstance(block, Columns):
                texts.extend([block.left, block.right])
            elif isinstance(block, Rule):
                texts.append(block.title)
        joined = "\n".join(texts)
        for char in "çğıöşüÇĞİÖŞÜ":
            self.assertIn(char, joined)
        title = document.blocks[0]
        self.assertEqual(title.text, "ÖRNEK KAFE")
        self.assertTrue(title.style.bold)
        self.assertEqual((title.style.width, title.style.height), (2, 2))
        payment = next(block for block in document.blocks if isinstance(block, Rule) and block.title)
        self.assertEqual(payment.title, "Ödeme")

    def test_logo_template_and_json(self):
        document = load_template(ROOT / "examples" / "logo-qr.yaml")
        self.assertIsInstance(document.blocks[3], Qr)
        self.assertEqual(document.blocks[3].data, "https://example.com/menu")
        self.assertFalse(document.blocks[3].native)
        parsed = parse_template(json.loads('{"lines": ["Çay", {"left": "Ayran", "right": "30 TL", "bold": true}]}'))
        self.assertIsInstance(parsed.blocks[0], Text)
        self.assertTrue(parsed.blocks[1].style.bold)

    def test_rejects_bad_lines(self):
        for value in (
            {},
            {"lines": []},
            {"lines": [{"text": "x", "image": "y"}]},
            {"lines": [{"text": "x", "nope": 1}]},
            {"lines": [{"type": "text"}]},
            {"lines": [{"left": "A", "align": "center"}]},
            {"lines": [{"text": "x", "bold": 1}]},
            {"lines": ["x"], "cut": False},
            {"unknown": 1, "lines": ["x"]},
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_template(value)

    def test_builder_and_size_override(self):
        document = Document().text("Masa", size="large", width=1).columns("Çay", "15 TL").rule(title="Ödeme")
        self.assertEqual((document.blocks[0].style.width, document.blocks[0].style.height), (1, 2))
        self.assertEqual(document.blocks[1].right, "15 TL")


if __name__ == "__main__":
    unittest.main()
