import unittest

from escpos_kit.config import Config
from escpos_kit.layout import encode_text, pair_rows, rule_row, sanitize, wrap_lines


class LayoutTest(unittest.TestCase):
    def test_turkish_bytes_and_lira_and_controls(self):
        self.assertEqual(sanitize("15 ₺\x1b"), "15 TL ")
        self.assertEqual("çğıİöşü".encode("cp857"), bytes([0x87, 0xA7, 0x8D, 0x98, 0x94, 0x9F, 0x81]))
        self.assertEqual(encode_text("Çğ", "cp857"), bytes([0x80, 0xA7]))
        with self.assertRaises(ValueError):
            encode_text("€", "cp857")

    def test_wrap_and_columns(self):
        self.assertEqual(wrap_lines("A" * 50, 42), ["A" * 42, "A" * 8])
        self.assertEqual(wrap_lines("", 42), [""])
        self.assertEqual(pair_rows("Çay", "15 TL", 42), ["Çay" + " " * 34 + "15 TL"])
        wrapped = pair_rows("A" * 40, "99 TL", 42)
        self.assertEqual(wrapped, ["A" * 40, "99 TL".rjust(42)])
        self.assertEqual(rule_row("-", "", 42), "-" * 42)
        self.assertEqual(rule_row("-", "Ödeme", 42), " Ödeme ".center(42, "-"))

    def test_font_widths(self):
        config = Config()
        self.assertEqual(config.paper_width(), 576)
        self.assertEqual(config.text_columns(), 42)
        self.assertEqual(config.columns_for("a", 1), 42)
        self.assertEqual(config.columns_for("a", 2), 21)
        self.assertEqual(config.columns_for("b", 1), 56)
        narrow = Config.from_profile("sunlux-58")
        self.assertEqual((narrow.paper_width(), narrow.text_columns()), (384, 32))
        epson = Config.from_profile("epson-80")
        self.assertEqual(epson.codepage_number, 13)
        self.assertEqual(epson.columns_for("a", 1), 48)
        self.assertEqual(epson.columns_for("b", 1), 64)


if __name__ == "__main__":
    unittest.main()
