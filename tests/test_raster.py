import unittest

from PIL import Image

from escpos_kit.raster import dither, encode_bitmap, esc_star, gs_graphics, gs_v0, pack_bits, prepare_raster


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
        # 255 rows, so yH stays 0. A 256-row band would set yL to 0.
        self.assertEqual(payload[4:8], bytes([1, 0, 255, 0]))
        self.assertEqual(payload[8 + 255 : 8 + 255 + 8], bytes([0x1D, 0x76, 0x30, 0x00, 1, 0, 45, 0]))

    def test_esc_star_column_bands(self):
        image = Image.new("1", (8, 24), 1)
        image.putpixel((0, 0), 0)
        image.putpixel((7, 8), 0)
        payload = esc_star(image, 24)
        self.assertTrue(payload.startswith(bytes([0x1B, 0x33, 24, 0x1B, 0x2A, 0x21, 8, 0])))
        data = payload[8:-3]
        self.assertEqual(len(data), 8 * 3)
        self.assertEqual(data[0:3], bytes([0x80, 0x00, 0x00]))
        self.assertEqual(data[7 * 3 : 7 * 3 + 3], bytes([0x00, 0x80, 0x00]))
        self.assertTrue(payload.endswith(b"\n\x1b\x32"))
        tall = Image.new("1", (8, 25), 1)
        tall.putpixel((0, 24), 0)
        bands = esc_star(tall, 24)
        self.assertEqual(bands.count(b"\x1b*"), 2)
        second = bands.split(b"\x1b*")[2]
        self.assertEqual(second[3:6], bytes([0x80, 0x00, 0x00]))

    def test_gs_graphics_store_and_print(self):
        black = Image.new("1", (8, 1), 0)
        payload = gs_graphics(black)
        store = bytes([0x30, 0x70, 0x30, 0x01, 0x01, 0x31, 8, 0, 1, 0, 0xFF])
        self.assertEqual(payload, bytes([0x1D, 0x28, 0x4C, len(store), 0]) + store + bytes([0x1D, 0x28, 0x4C, 2, 0, 0x30, 0x32]))
        self.assertEqual(encode_bitmap(black, "graphics"), payload)
        with self.assertRaises(ValueError):
            encode_bitmap(black, "nv")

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
