"""Turn a document into ESC/POS bytes."""

from dataclasses import replace
from pathlib import Path

from PIL import Image

from escpos_kit.codes import barcode_image, native_qr_bytes, qr_image
from escpos_kit.config import Config
from escpos_kit.layout import encode_text, pair_rows, rule_row, sanitize, wrap_lines
from escpos_kit.raster import encode_bitmap, prepare_raster
from escpos_kit.template import Barcode, Columns, Cut, Feed, Picture, Qr, Rule, Style, Text

# GS V 66 3: feed a few motion units, then partial-cut. This is the cut that
# the Sunlux POS-80 path already used successfully. GS V 0 is the plain cut;
# that model's manual describes it as a partial cut as well.
PARTIAL_CUT = b"\x1dV\x42\x03"
FULL_CUT = b"\x1dV\x00"

# Font A is 12×24 and Font B is 9×17. GS ! scales the glyph and leaves
# the line pitch alone, so a taller line is given its own pitch below.
_FACE_HEIGHT = {"a": 24, "b": 17}


def encode_document(document, config=None):
    """Encode ``document``. Nothing is sent to a printer."""
    config = effective_config(config or Config(), document)
    if not document.blocks:
        raise ValueError("The document has no lines.")
    parts = [b"\x1b@", bytes((0x1B, 0x74, config.codepage_number & 0xFF))]
    for block in document.blocks:
        parts.append(encode_block(block, config, document.base_dir))
    feed = config.feed if document.trailing_feed is None else document.trailing_feed
    cut = config.cut if document.cut is None else document.cut
    if feed:
        parts.append(style_bytes(Style()) + (b"\n" * feed))
    if cut != "none":
        parts.append(cut_bytes(cut))
    return b"".join(parts)


def effective_config(config, document):
    """Apply per-template paper and code page overrides."""
    changes = {}
    if document.paper is not None and document.paper != config.paper:
        changes.update(paper=document.paper, width_dots=None, columns=None)
    elif document.paper is not None:
        changes["paper"] = document.paper
    if document.codepage is not None:
        changes["codepage"] = document.codepage
    if document.codepage_number is not None:
        changes["codepage_number"] = document.codepage_number
    if not changes:
        return config
    return replace(config, **changes)


def encode_block(block, config, base_dir):
    if isinstance(block, Text):
        return _text_bytes(sanitize(block.text), block.style, config)
    if isinstance(block, Columns):
        columns = config.columns_for(block.style.font, block.style.width)
        rows = pair_rows(block.left, block.right, columns)
        return _styled_lines("\n".join(rows), block.style, config)
    if isinstance(block, Rule):
        columns = config.columns_for(block.style.font, block.style.width)
        row = rule_row(block.char, block.title, columns)
        return _text_bytes(row, block.style, config)
    if isinstance(block, Feed):
        if block.lines == 0:
            return b""
        return style_bytes(Style()) + (b"\n" * block.lines)
    if isinstance(block, Picture):
        image = open_picture(block, base_dir)
        return _raster_block(image, block, config)
    if isinstance(block, Qr):
        return _qr_block(block, config)
    if isinstance(block, Barcode):
        return _barcode_block(block, config)
    if isinstance(block, Cut):
        return style_bytes(Style()) + cut_bytes(block.mode)
    raise ValueError(f"Unknown document block: {type(block).__name__}.")


def style_bytes(style):
    size = ((style.width - 1) << 4) | (style.height - 1)
    align = {"left": 0, "center": 1, "right": 2}[style.align]
    font = 0 if style.font == "a" else 1
    return bytes(
        [
            0x1B,
            0x4D,
            font,
            0x1B,
            0x61,
            align,
            0x1D,
            0x21,
            size,
            0x1B,
            0x45,
            1 if style.bold else 0,
            0x1B,
            0x2D,
            1 if style.underline else 0,
            # GS B: white on black. The Sunlux manual turns underline off
            # while this is on, and it does not touch pictures.
            0x1D,
            0x42,
            1 if style.invert else 0,
        ]
    )


def cut_bytes(mode):
    if mode == "partial":
        return PARTIAL_CUT
    if mode == "full":
        return FULL_CUT
    if mode == "none":
        return b""
    raise ValueError("cut must be 'partial', 'full', or 'none'.")


def _text_bytes(text, style, config):
    columns = config.columns_for(style.font, style.width)
    rows = wrap_lines(text, columns)
    return _styled_lines("\n".join(rows), style, config)


def _styled_lines(text, style, config):
    before, after = _line_pitch(style)
    body = style_bytes(style) + encode_text(text, config.codepage) + b"\n"
    return before + body + after


def _line_pitch(style):
    """Open room for a glyph that is taller than one normal line.

    On the Sunlux, ``GS !`` draws the extra height upward and does not
    change how far the next line feed moves. ``ESC J`` makes a gap above
    the block. ``ESC 3`` keeps a wrapped second row of the same block
    from landing on the first. ``ESC 2`` restores the default pitch.
    """
    if style.height <= 1:
        return b"", b""
    face = _FACE_HEIGHT[style.font]
    extra = (style.height - 1) * face
    pitch = style.height * face + 6
    return bytes((0x1B, 0x4A, extra, 0x1B, 0x33, pitch)), b"\x1b\x32"


def open_picture(picture, base_dir):
    if picture.image is not None:
        return picture.image
    if not picture.path:
        raise ValueError("Image has no path.")
    path = Path(picture.path)
    if not path.is_absolute():
        path = (Path(base_dir) if base_dir is not None else Path.cwd()) / path
    if not path.is_file():
        raise ValueError(f"Image file not found: {path}")
    with Image.open(path) as image:
        image.load()
        return image.copy()


def _raster_block(image, picture, config):
    method = picture.dither or config.dither
    threshold = config.threshold if picture.threshold is None else picture.threshold
    raster = prepare_raster(
        image,
        paper_width=config.paper_width(),
        align=picture.align,
        method=method,
        threshold=threshold,
        target_width=picture.width,
        resample=picture.resample,
    )
    # Alignment is already padded into the bitmap. The style reset clears
    # double-height before the picture, so a line feed is not stretched.
    return style_bytes(Style()) + encode_bitmap(raster, config.image_mode, config.column_spacing) + b"\n"


def _qr_block(block, config):
    if block.native:
        return style_bytes(Style(align=block.align)) + native_qr_bytes(block.data, block.module, block.ec) + b"\n"
    image = qr_image(block.data, min(block.width, config.paper_width()), block.ec)
    picture = Picture(image=image, align=block.align, width=image.width, dither="threshold", threshold=128, resample="nearest")
    return _raster_block(image, picture, config)


def _barcode_block(block, config):
    image = barcode_image(block.data, block.symbology, config.paper_width(), block.height)
    picture = Picture(image=image, align=block.align, width=image.width, dither="threshold", threshold=160, resample="nearest")
    return _raster_block(image, picture, config)
