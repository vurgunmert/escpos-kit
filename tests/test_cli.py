import os
import tempfile
import unittest
from pathlib import Path

from escpos_kit.cli import main
from escpos_kit.config import config_from_mapping, load_config
from escpos_kit.printer import Printer
from escpos_kit.template import load_template

ROOT = Path(__file__).resolve().parents[1]


class CliTest(unittest.TestCase):
    def test_example_config_and_invalid_values(self):
        config = load_config(ROOT / "examples" / "escpos-kit.example.yaml")
        self.assertEqual(config.connection, "usb")
        self.assertEqual(config.codepage_number, 79)
        self.assertEqual(config.image_mode, "column")
        self.assertEqual(config.column_spacing, 24)
        self.assertEqual(config.codepage, "cp857")
        self.assertEqual(config.text_mode, "auto")
        self.assertEqual(config.host, "192.0.2.10")
        self.assertIsNone(config.printer_name)
        for value in (
            {"connection": "bluetooth"},
            {"port": 0},
            {"port": True},
            {"codepage": "no-such-page"},
            {"codepage_number": 300},
            {"paper": "100mm"},
            {"unknown": 1},
            {"printer_name": ""},
            {"cut": "no"},
            {"text_mode": "bitmap"},
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                config_from_mapping(value)

    def test_preview_and_file_output(self):
        with tempfile.TemporaryDirectory() as directory:
            previous = Path.cwd()
            os.chdir(directory)
            self.addCleanup(os.chdir, previous)
            preview = Path(directory) / "receipt.png"
            code = main(["preview", str(ROOT / "examples" / "receipt.yaml"), "-o", str(preview), "--scale", "1"])
            self.assertEqual(code, 0)
            self.assertTrue(preview.is_file())
            config_path = Path(directory) / "escpos-kit.yaml"
            config_path.write_text(
                "connection: file\noutput: job.bin\ncut: none\nfeed: 0\ntext_mode: native\n",
                encoding="utf-8",
            )
            code = main(["print-text", str(ROOT / "examples" / "receipt.yaml"), "--config", str(config_path)])
            self.assertEqual(code, 0)
            payload = Path(directory, "job.bin").read_bytes()
            self.assertIn("Çiğ köfte".encode("cp857"), payload)
            self.assertTrue(payload.startswith(b"\x1b@\x1c.\x1bt\x4f"))
            image = Path(directory) / "logo.png"
            code = main(
                [
                    "print-image",
                    str(ROOT / "examples" / "logo.png"),
                    "--config",
                    str(config_path),
                    "--dither",
                    "threshold",
                    "--preview",
                    str(Path(directory) / "logo-preview.png"),
                ]
            )
            self.assertEqual(code, 0)
            code = main(["qr", "https://example.com/menu", "--config", str(config_path), "--width", "180"])
            self.assertEqual(code, 0)
            code = main(["barcode", "ORNEK001", "--config", str(config_path), "--type", "code128"])
            self.assertEqual(code, 0)
            code = main(["qr", "https://example.com/menu", "--config", str(config_path), "--native"])
            self.assertEqual(code, 0)
            native = Path(directory, "job.bin").read_bytes()
            self.assertIn(b"\x1d(k", native)
            code = main(
                [
                    "codepage-test",
                    "--config",
                    str(config_path),
                    "--pages",
                    "13,79",
                    "--no-cut",
                ]
            )
            self.assertEqual(code, 0)
            slip = Path(directory, "job.bin").read_bytes()
            self.assertIn(b"\x1c.\x1bt\x0d 13 857 ", slip)
            self.assertIn(b"\x1c.\x1bt\x4f 79 857 ", slip)
            self.assertIn("şŞğĞıİ".encode("cp857"), slip)

    def test_library_api_matches_the_file_backend(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "job.bin"
            config = config_from_mapping(
                {"connection": "file", "output": str(path), "cut": "none", "feed": 0}
            )
            printer = Printer(config)
            document = load_template(ROOT / "examples" / "receipt.yaml")
            payload = printer.print_document(document)
            self.assertEqual(path.read_bytes(), payload)
            preview = printer.preview(document, Path(directory) / "out.png", scale=1)
            self.assertTrue(preview.is_file())

    def test_missing_image_is_an_error(self):
        code = main(["print-image", "missing.png", "--preview", "out.png"])
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
