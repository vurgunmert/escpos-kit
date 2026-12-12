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

# FS . cancels Chinese/Kanji mode. On Sunlux and Xprinter clones that mode
# is often on after ESC @, and while it is on ESC t is ignored. The face
# then stays CP437, so CP857 bytes for ş ğ İ draw as ƒ, º, and ÿ.
KANJI_OFF = b"\x1c."

# These six are the CP857 bytes that CP437 draws as different letters.
# ç ö ü and their capitals use the same bytes in both tables.
RASTER_CHARS = frozenset("şŞğĞıİ")

# ESC t n, then the codec used for the sample on that line.
# 13 is Epson PC857. 34 is Epson WPC1254. 48 is another chart's 1254.
# 79 is the Turkish installer chart this Sunlux ignored.
CODEPAGE_CANDIDATES = (
    (0, "cp857"),
    (2, "cp857"),
    (12, "cp857"),
    (13, "cp857"),
    (16, "cp1254"),
    (17, "cp857"),
    (18, "cp857"),
    (19, "cp857"),
    (29, "cp857"),
    (32, "cp857"),
    (33, "cp1254"),
    (34, "cp1254"),
    (35, "cp1254"),
    (47, "cp1254"),
    (48, "cp1254"),
    (49, "cp1254"),
    (61, "cp857"),
    (66, "cp857"),
    (73, "cp857"),
    (79, "cp857"),
)
_CANDIDATE_CODEC = dict(CODEPAGE_CANDIDATES)
CODEPAGE_SAMPLE = "şŞğĞıİ"

# Font A is 12×24 and Font B is 9×17. GS ! scales the glyph and leaves
# the line pitch alone, so a taller line is given its own pitch below.
_FACE_HEIGHT = {"a": 24, "b": 17}


def encode_document(document, config=None):
    """Encode ``document``. Nothing is sent to a printer."""
    config = effective_config(config or Config(), document)
    if not document.blocks:
        raise ValueError("The document has no lines.")
    parts = [b"\x1b@", codepage_select(config.codepage_number)]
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


def codepage_select(number):
    """Cancel Kanji mode, then select ``ESC t n``.

    ``ESC @`` both clears the code page and, on these clones, turns Kanji
    back on. ``FS .`` has to come after the reset and before ``ESC t``.
    """
    if type(number) is not int or not 0 <= number <= 255:
        raise ValueError("codepage_number must be from 0 to 255.")
    return KANJI_OFF + bytes((0x1B, 0x74, number))


def text_uses_raster(text, text_mode):
    """True when this line should be a bitmap instead of code-page bytes."""
    if text_mode == "raster":
        return True
    if text_mode == "native":
        return False
    if text_mode == "auto":
        return any(char in RASTER_CHARS for char in text)
    raise ValueError("text_mode must be 'auto', 'native', or 'raster'.")


def _styled_lines(text, style, config):
    parts = []
    native = []

    def flush():
        if not native:
            return
        block = "\n".join(native)
        before, after = _line_pitch(style)
        body = style_bytes(style) + encode_text(block, config.codepage) + b"\n"
        parts.append(codepage_select(config.codepage_number) + before + body + after)
        native.clear()

    for row in text.split("\n"):
        if text_uses_raster(row, config.text_mode):
            flush()
            parts.append(_raster_text_row(row, style, config))
        else:
            native.append(row)
    flush()
    return b"".join(parts)


def _raster_text_row(text, style, config):
    """Draw one line with a Turkish monospace font and send it as ESC *."""
    from escpos_kit.preview import _draw_row

    image = _draw_row(text, style, 1, config.paper_width())
    raster = prepare_raster(
        image,
        paper_width=config.paper_width(),
        align="left",
        method="threshold",
        threshold=128,
        target_width=image.width,
        resample="nearest",
    )
    # Clear a leftover GS ! from the previous native line. The bitmap
    # already has the size, weight, and alignment.
    return style_bytes(Style()) + encode_bitmap(raster, config.image_mode, config.column_spacing)


def codepage_test_bytes(pages=None, *, cut=True, feed=3):
    """One slip: ``FS .`` and ``ESC t n`` before ``şŞğĞıİ`` for each index.

    The number and ``857`` or ``1254`` are ASCII, so they stay readable
    while the printer is still on CP437. ``857`` lines are CP857 bytes,
    the encoding this program uses for ``codepage: cp857``. ``1254`` lines
    are Windows-1254 bytes.
    """
    if pages is None:
        chosen = list(CODEPAGE_CANDIDATES)
    else:
        if isinstance(pages, str) or not pages:
            raise ValueError("codepage-test needs at least one ESC t index.")
        chosen = []
        for number in pages:
            if type(number) is not int or not 0 <= number <= 255:
                raise ValueError("An ESC t index must be an integer from 0 to 255.")
            chosen.append((number, _CANDIDATE_CODEC.get(number, "cp857")))
    parts = [
        b"\x1b@",
        KANJI_OFF,
        (
            "CODE PAGE TEST\n"
            "Each line: FS .  ESC t n  then s S g G dotless-i dotted-I\n"
            "857 = CP857 bytes. 1254 = CP1254 bytes.\n"
            "Set codepage_number to the n that looks right,\n"
            "and text_mode: native.\n"
            "\n"
        ).encode("ascii"),
    ]
    for number, codec in chosen:
        tag = "1254" if codec == "cp1254" else "857"
        prefix = f"{number:3d} {tag} ".encode("ascii")
        parts.append(KANJI_OFF)
        parts.append(bytes((0x1B, 0x74, number)))
        parts.append(prefix + CODEPAGE_SAMPLE.encode(codec) + b"\n")
    if feed:
        parts.append(b"\n" * feed)
    if cut:
        parts.append(PARTIAL_CUT)
    return b"".join(parts)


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
