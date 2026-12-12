import unittest

from PIL import Image

from escpos_kit.raster import dither, gs_v0, pack_bits, prepare_raster


class RasterTest(unittest.TestCase):
    def test_pack_bits_uses_msb_and_black_as_one(self):
        left = Image.new("1", (8, 1), 1)
        left.putpixel((0, 0), 0)
        self.assertEqual(pack_bits(left), bytes([0x80]))
        self.assertEqual(pack_bits(Image.new("1", (8, 1), 0)), bytes([0xFF]))
        self.assertEqual(pack_bits(Image.new("1", (8, 1), 1)), bytes([0x00]))

    def test_gs_v0_header_and_chunking(self):
        black = Image.new("1", (8, 2), 0)
        self.assertEqual(gs_v0(black), bytes([0x1D, 0x76, 0x30, 0x00, 1, 0, 2, 0, 0xFF, 0xFF]))
        tall = Image.new("1", (8, 300), 0)
        payload = gs_v0(tall)
        self.assertEqual(payload.count(b"\x1dv0"), 2)
        self.assertEqual(payload[4:8], bytes([1, 0, 0, 1]))  # 256 rows in the first band

    def test_resize_pad_and_transparency(self):
        source = Image.new("L", (4, 4), 0)
        padded = prepare_raster(
            source,
            paper_width=32,
            align="center",
            method="threshold",
            threshold=128,
            target_width=16,
            resample="nearest",
        )
        self.assertEqual(padded.size, (32, 16))
        self.assertNotEqual(padded.getpixel((0, 0)), 0)
        self.assertEqual(padded.getpixel((8, 0)), 0)
        self.assertEqual(padded.getpixel((23, 15)), 0)
        self.assertNotEqual(padded.getpixel((24, 0)), 0)
        logo = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
        logo.putpixel((1, 1), (0, 0, 0, 255))
        flat = prepare_raster(
            logo,
            paper_width=16,
            align="left",
            method="threshold",
            threshold=128,
            target_width="native",
        )
        self.assertNotEqual(flat.getpixel((0, 0)), 0)
        self.assertEqual(flat.getpixel((1, 1)), 0)

    def test_threshold_and_floyd(self):
        light = Image.new("L", (16, 16), 180)
        dark = Image.new("L", (16, 16), 40)
        self.assertEqual(dither(light, "threshold", 128).getextrema(), (255, 255))
        self.assertEqual(dither(dark, "threshold", 128).getextrema(), (0, 0))
        mixed = dither(Image.new("L", (64, 64), 128), "floyd", 128)
        colors = {color for _count, color in mixed.getcolors()}
        self.assertGreaterEqual(len(colors), 2)


if __name__ == "__main__":
    unittest.main()
