import unittest

from escpos_kit.codes import barcode_image, native_qr_bytes, qr_image


def _has_gap_between_bars_and_text(image):
    """True when a white row separates the bars from the human-readable text."""
    gray = image.convert("L")
    width, height = gray.size
    pixels = gray.load()
    dense = []
    for y in range(height):
        dark = sum(1 for x in range(width) if pixels[x, y] < 128)
        dense.append(dark > width * 0.2)
    gaps = 0
    previous = False
    for flag in dense:
        if previous and not flag:
            gaps += 1
        previous = flag
    return gaps >= 1
from dataclasses import replace

from escpos_kit.config import Config
from escpos_kit.encode import encode_document
from escpos_kit.template import Document


class CodesTest(unittest.TestCase):
    def test_qr_image_has_finder_squares(self):
        image = qr_image("https://example.com/menu", 260)
        self.assertLessEqual(image.width, 260)
        self.assertEqual(image.width, image.height)
        pixels = image.load()
        self.assertTrue(all(pixels[x, 0] != 0 for x in range(image.width)))

        def seek(xs, ys):
            for y in ys:
                for x in xs:
                    if pixels[x, y] == 0:
                        return x, y
            return None

        width = image.width
        corners = (
            seek(range(width), range(width)),
            seek(range(width - 1, -1, -1), range(width)),
            seek(range(width), range(width - 1, -1, -1)),
        )
        for corner in corners:
            self.assertIsNotNone(corner)
            x, y = corner
            step = 1 if x < width // 2 else -1
            self.assertEqual(pixels[x + step, y], 0)
            self.assertEqual(pixels[x, y + (1 if y < width // 2 else -1)], 0)

    def test_image_qr_uses_the_picture_command(self):
        image_doc = Document(cut="none", trailing_feed=0)
        image_doc.qr("https://example.com/menu", width=200)
        image_payload = encode_document(image_doc, Config())
        self.assertIn(b"\x1b*\x21", image_payload)
        self.assertNotIn(b"\x1dv0", image_payload)
        self.assertGreater(len(image_payload), 500)
        raster = encode_document(image_doc, replace(Config(), image_mode="raster"))
        self.assertIn(b"\x1dv0", raster)

        native = encode_document(
            Document(cut="none", trailing_feed=0).qr("https://example.com/menu", native=True, module=6),
            Config(),
        )
        self.assertIn(b"\x1d(k", native)
        self.assertIn(b"https://example.com/menu", native)
        self.assertNotIn(b"\x1dv0", native)
        self.assertEqual(native_qr_bytes("AB", 6, "M")[3], 4)  # pL of the model command

    def test_barcode_image_fits_the_paper(self):
        image = barcode_image("ORNEK001", "code128", 576, 160)
        self.assertLessEqual(image.width, 576)
        self.assertGreater(image.height, 40)
        self.assertTrue(_has_gap_between_bars_and_text(image))
        ean = barcode_image("4006381333931", "ean13", 576, 100)
        self.assertLessEqual(ean.width, 576)
        with self.assertRaises(ValueError):
            barcode_image("not-digits", "ean13", 576, 100)


if __name__ == "__main__":
    unittest.main()
