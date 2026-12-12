import unittest
from pathlib import Path

from PIL import Image

from escpos_kit.config import Config
from escpos_kit.preview import render_preview
from escpos_kit.template import Document, load_template

ROOT = Path(__file__).resolve().parents[1]


def _dark(image):
    return sum(1 for pixel in image.convert("L").get_flattened_data() if pixel < 128)


def _left_ink(image):
    gray = image.convert("L")
    pixels = gray.load()
    for x in range(gray.width):
        for y in range(gray.height):
            if pixels[x, y] < 200:
                return x
    return None


class PreviewTest(unittest.TestCase):
    def test_alignment_underline_and_width(self):
        config = Config()
        left = render_preview(Document(cut="none", trailing_feed=0).text("MMMM"), config, scale=2)
        center = render_preview(
            Document(cut="none", trailing_feed=0).text("MMMM", align="center"),
            config,
            scale=2,
        )
        underlined = render_preview(
            Document(cut="none", trailing_feed=0).text("MMMM", underline=True),
            config,
            scale=2,
        )
        self.assertEqual(left.width, 576 * 2)
        self.assertGreater(_dark(left), 20)
        self.assertLess(_left_ink(left), _left_ink(center))
        self.assertGreater(_left_ink(center), 200)
        self.assertGreater(_dark(underlined), _dark(left))
        inverted = render_preview(
            Document(cut="none", trailing_feed=0).text("MMMM", invert=True, underline=True),
            config,
            scale=2,
        )
        self.assertGreater(_dark(inverted), _dark(underlined))
        # White-on-black turns the underline off, so a second underline adds no ink.
        inverted_plain = render_preview(
            Document(cut="none", trailing_feed=0).text("MMMM", invert=True),
            config,
            scale=2,
        )
        self.assertEqual(_dark(inverted), _dark(inverted_plain))

    def test_image_is_visible_and_58mm_is_narrower(self):
        black = Image.new("L", (64, 32), 0)
        preview = render_preview(
            Document(cut="none", trailing_feed=0).image(black, width=64, dither="threshold"),
            Config(),
            scale=1,
        )
        self.assertEqual(preview.width, 576)
        self.assertGreater(_dark(preview), 64 * 32 // 2)
        narrow = render_preview(
            Document(cut="none", trailing_feed=0, paper="58mm").text("Çay"),
            Config(),
            scale=1,
        )
        self.assertEqual(narrow.width, 384)

    def test_example_previews_look_like_receipts(self):
        receipt = render_preview(load_template(ROOT / "examples" / "receipt.yaml"), Config(), scale=2)
        logo = render_preview(load_template(ROOT / "examples" / "logo-qr.yaml"), Config(), scale=2)
        for image in (receipt, logo):
            self.assertEqual(image.width, 1152)
            self.assertGreater(image.height, 500)
            self.assertGreater(_dark(image), 500)
            self.assertLess(_dark(image), image.width * image.height * 0.5)
        # The large centered title leaves both margins blank.
        self.assertGreater(_left_ink(receipt.crop((0, 0, receipt.width, 160))), 80)
        with Image.open(ROOT / "examples" / "previews" / "receipt.png") as saved:
            self.assertEqual(saved.size, receipt.size)
        with Image.open(ROOT / "examples" / "previews" / "logo-qr.png") as saved:
            self.assertEqual(saved.size, logo.size)
        showcase = render_preview(load_template(ROOT / "examples" / "full-showcase.yaml"), Config(), scale=2)
        self.assertEqual(showcase.width, 1152)
        self.assertGreater(_dark(showcase), 500)
        with Image.open(ROOT / "examples" / "previews" / "full-showcase.png") as saved:
            self.assertEqual(saved.size, showcase.size)


if __name__ == "__main__":
    unittest.main()
