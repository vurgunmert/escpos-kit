"""QR codes and barcodes as images, plus the native ESC/POS QR command."""

from io import BytesIO

import qrcode
from barcode import get_barcode_class
from barcode.writer import ImageWriter
from PIL import Image
from qrcode.constants import ERROR_CORRECT_H, ERROR_CORRECT_L, ERROR_CORRECT_M, ERROR_CORRECT_Q

ERROR_LEVELS = {
    "L": ERROR_CORRECT_L,
    "M": ERROR_CORRECT_M,
    "Q": ERROR_CORRECT_Q,
    "H": ERROR_CORRECT_H,
}
# Native ``GS ( k`` error-correction parameter.
NATIVE_ERROR = {"L": 48, "M": 49, "Q": 50, "H": 51}

BARCODES = ("code128", "code39", "ean13", "ean8")


def qr_image(data, target_width, ec="M"):
    """A crisp QR image, scaled by whole modules up to ``target_width`` dots."""
    if not isinstance(data, str) or not data:
        raise ValueError("QR data must be a non-empty string.")
    level = ERROR_LEVELS.get(str(ec).upper())
    if level is None:
        raise ValueError("QR error correction must be L, M, Q, or H.")
    if isinstance(target_width, bool) or not isinstance(target_width, int) or target_width < 21:
        raise ValueError("QR width must be at least 21 dots.")
    code = qrcode.QRCode(error_correction=level, border=2, box_size=1)
    code.add_data(data)
    code.make(fit=True)
    image = code.make_image(fill_color="black", back_color="white").get_image().convert("1")
    modules = image.width
    scale = max(1, target_width // modules)
    if modules * scale > target_width and scale > 1:
        scale -= 1
    size = modules * scale
    if size != modules:
        image = image.resize((size, size), Image.Resampling.NEAREST)
    return image


def barcode_image(data, symbology, max_width, target_height):
    """A barcode image that fits the paper width."""
    if not isinstance(data, str) or not data.strip():
        raise ValueError("Barcode data must be a non-empty string.")
    name = symbology.lower()
    if name not in BARCODES:
        raise ValueError(f"Unknown barcode type {symbology!r}. Use: {', '.join(BARCODES)}.")
    buffer = BytesIO()
    options = {
        "module_width": 0.30,
        "module_height": 12.0,
        "quiet_zone": 2.5,
        "font_size": 10,
        "text_distance": 5.0,
        "write_text": True,
        "dpi": 203,
        "background": "white",
        "foreground": "black",
    }
    try:
        get_barcode_class(name)(data, writer=ImageWriter()).write(buffer, options=options)
    except Exception as error:
        raise ValueError(f"Could not build a {name} barcode: {error}") from error
    buffer.seek(0)
    image = Image.open(buffer).convert("L")
    cap = max(target_height, 64)
    if image.width > max_width or image.height > cap:
        scale = min(max_width / image.width, cap / image.height)
        size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
        image = image.resize(size, Image.Resampling.NEAREST)
    return image


def native_qr_bytes(data, module, ec):
    """Epson ``GS ( k`` QR symbol. Data is UTF-8. Module size is 1–16.

    Many inexpensive printers print this unreliably. The image path is the
    default; this is the alternative selected with ``native: true``.
    """
    if not isinstance(data, str) or not data:
        raise ValueError("QR data must be a non-empty string.")
    if isinstance(module, bool) or not isinstance(module, int) or not 1 <= module <= 16:
        raise ValueError("Native QR module size must be from 1 to 16.")
    level = NATIVE_ERROR.get(str(ec).upper())
    if level is None:
        raise ValueError("QR error correction must be L, M, Q, or H.")
    payload = data.encode("utf-8")
    if len(payload) > 1024:
        raise ValueError("Native QR data is limited to 1024 bytes.")

    def command(body):
        return bytes([0x1D, 0x28, 0x6B, len(body) & 0xFF, (len(body) >> 8) & 0xFF]) + body

    return b"".join(
        [
            command(bytes([0x31, 0x41, 0x32, 0x00])),
            command(bytes([0x31, 0x43, module])),
            command(bytes([0x31, 0x45, level])),
            command(bytes([0x31, 0x50, 0x30]) + payload),
            command(bytes([0x31, 0x51, 0x30])),
        ]
    )
