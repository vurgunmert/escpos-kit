"""Convert images to the ESC/POS raster command ``GS v 0``."""

from PIL import Image, ImageOps

# Tall rasters are split so a small receive buffer still accepts the job.
RASTER_CHUNK_ROWS = 256
MAX_RASTER_HEIGHT = 4096


def flatten(image):
    """Grayscale the image. Transparency is paper white, not black."""
    image = ImageOps.exif_transpose(image)
    if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        image = Image.alpha_composite(background, rgba)
    return image.convert("L")


def dither(image, method, threshold):
    """Return a mode ``1`` image. In that mode, 0 is black and 1 is white."""
    if image.mode != "L":
        image = flatten(image)
    if method == "floyd":
        return image.convert("1", dither=Image.Dither.FLOYDSTEINBERG)
    if method == "threshold":
        mask = image.point(lambda pixel: 255 if pixel >= threshold else 0)
        return mask.convert("1", dither=Image.Dither.NONE)
    raise ValueError("Dither must be 'floyd' or 'threshold'.")


def prepare_raster(image, *, paper_width, align, method, threshold, target_width, resample="lanczos"):
    """Scale, dither, and pad an image to the full paper width.

    Padding happens after dithering, so alignment is part of the bitmap.
    Printers that ignore ``ESC a`` for rasters still place the picture correctly.
    """
    if paper_width % 8 != 0:
        raise ValueError("Paper width must be a multiple of 8 dots.")
    gray = flatten(image)
    if target_width == "full":
        target = paper_width
    elif target_width == "native":
        target = min(gray.width, paper_width)
    else:
        if isinstance(target_width, bool) or not isinstance(target_width, int):
            raise ValueError("Image width must be a number of dots, 'full', or 'native'.")
        if target_width < 1:
            raise ValueError("Image width must be at least 1 dot.")
        target = min(target_width, paper_width)
    target = max(1, target)
    if gray.width != target:
        height = max(1, round(gray.height * target / gray.width))
        filter_ = Image.Resampling.NEAREST if resample == "nearest" else Image.Resampling.LANCZOS
        gray = gray.resize((target, height), filter_)
    if gray.height > MAX_RASTER_HEIGHT:
        raise ValueError(
            f"Image is {gray.height} dots tall; the limit is {MAX_RASTER_HEIGHT}. "
            "Resize it before printing."
        )
    bitmap = dither(gray, method, threshold)
    return _pad(bitmap, paper_width, align)


def _pad(bitmap, paper_width, align):
    width, height = bitmap.size
    if width > paper_width:
        height = max(1, round(height * paper_width / width))
        bitmap = bitmap.resize((paper_width, height), Image.Resampling.NEAREST)
        width = paper_width
    canvas = Image.new("1", (paper_width, height), 1)
    if align == "center":
        x = (paper_width - width) // 2
    elif align == "right":
        x = paper_width - width
    elif align == "left":
        x = 0
    else:
        raise ValueError("Alignment must be left, center, or right.")
    canvas.paste(bitmap, (x, 0))
    return canvas


def pack_bits(image):
    """Pack a mode ``1`` image into ESC/POS raster bytes, MSB on the left.

    Pillow stores white as 1. ESC/POS prints a dot where the bit is 1, so
    every byte is inverted.
    """
    if image.mode != "1":
        raise ValueError("Raster packing expects a 1-bit image.")
    width, _height = image.size
    if width % 8 != 0:
        raise ValueError("Raster width must be a multiple of 8 dots.")
    return bytes(byte ^ 0xFF for byte in image.tobytes())


def gs_v0(image):
    """``GS v 0`` for ``image``, split into bands of ``RASTER_CHUNK_ROWS``."""
    width, height = image.size
    if height < 1 or width < 8:
        raise ValueError("Raster image is empty.")
    width_bytes = width // 8
    raw = pack_bits(image)
    if len(raw) != width_bytes * height:
        raise ValueError("Packed raster size does not match the image.")
    parts = []
    for top in range(0, height, RASTER_CHUNK_ROWS):
        band = min(RASTER_CHUNK_ROWS, height - top)
        data = raw[top * width_bytes : (top + band) * width_bytes]
        parts.append(
            bytes(
                [
                    0x1D,
                    0x76,
                    0x30,
                    0x00,
                    width_bytes & 0xFF,
                    (width_bytes >> 8) & 0xFF,
                    band & 0xFF,
                    (band >> 8) & 0xFF,
                ]
            )
            + data
        )
    return b"".join(parts)
