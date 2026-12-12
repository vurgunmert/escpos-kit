"""Render a document to a PNG that looks like the receipt paper."""

import functools
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from escpos_kit.config import Config
from escpos_kit.encode import effective_config, open_picture
from escpos_kit.layout import pair_rows, rule_row, sanitize, wrap_lines
from escpos_kit.raster import prepare_raster
from escpos_kit.template import Barcode, Columns, Cut, Feed, Picture, Qr, Rule, Text
from escpos_kit.codes import barcode_image, qr_image

# Dot size of the printer faces. Font A is 12x24, Font B is 9x17.
_FACE = {"a": (12, 24), "b": (9, 17)}
_SAMPLE = "WM@ÇĞİÖŞÜçğıöşü"

_FONT_PAIRS = (
    (
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
    ),
    (
        "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
    ),
    (
        "/usr/share/fonts/truetype/liberation2/LiberationMono-Regular.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationMono-Bold.ttf",
    ),
    (
        "/usr/share/fonts/truetype/noto/NotoSansMono-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansMono-Bold.ttf",
    ),
    (
        "/Library/Fonts/Courier New.ttf",
        "/Library/Fonts/Courier New Bold.ttf",
    ),
    (
        "/System/Library/Fonts/Supplemental/Courier New.ttf",
        "/System/Library/Fonts/Supplemental/Courier New Bold.ttf",
    ),
    ("C:/Windows/Fonts/consola.ttf", "C:/Windows/Fonts/consolab.ttf"),
    ("C:/Windows/Fonts/cour.ttf", "C:/Windows/Fonts/courbd.ttf"),
)


def render_preview(document, config=None, scale=1):
    """Return an RGB image of the receipt. ``scale`` is pixels per printer dot."""
    if type(scale) is not int or not 1 <= scale <= 4:
        raise ValueError("Preview scale must be an integer from 1 to 4.")
    config = effective_config(config or Config(), document)
    if not document.blocks:
        raise ValueError("The document has no lines.")
    paper = config.paper_width() * scale
    strips = []
    for block in document.blocks:
        strips.extend(_render_block(block, config, document.base_dir, scale, paper))
    feed = config.feed if document.trailing_feed is None else document.trailing_feed
    if feed:
        strips.append(_blank(paper, _line_size(config, scale)[1] * feed))
    cut = config.cut if document.cut is None else document.cut
    if cut != "none":
        strips.append(_cut_mark(paper, scale))
    margin = 8 * scale
    height = sum(strip.height for strip in strips) + margin * 2
    canvas = Image.new("RGB", (paper, max(height, margin * 2 + scale)), "white")
    y = margin
    for strip in strips:
        canvas.paste(strip, (0, y))
        y += strip.height
    return canvas


def save_preview(document, path, config=None, scale=1):
    image = render_preview(document, config, scale=scale)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, "PNG")
    return path


def _line_size(config, scale, font="a", width=1, height=1):
    cell_w, cell_h = _FACE[font]
    return cell_w * width * scale, cell_h * height * scale


def _blank(width, height):
    return Image.new("RGB", (width, max(1, height)), "white")


def _cut_mark(width, scale):
    image = _blank(width, 14 * scale)
    draw = ImageDraw.Draw(image)
    y = image.height // 2
    step = 8 * scale
    dash = 4 * scale
    for x in range(0, width, step):
        draw.line((x, y, min(width - 1, x + dash), y), fill=(170, 170, 170), width=max(1, scale))
    return image


def _render_block(block, config, base_dir, scale, paper):
    if isinstance(block, Text):
        return _with_clearance(block.style, scale, paper, _text_strips(sanitize(block.text), block.style, config, scale, paper))
    if isinstance(block, Columns):
        columns = config.columns_for(block.style.font, block.style.width)
        rows = pair_rows(block.left, block.right, columns)
        strips = [_draw_row(row, block.style, scale, paper) for row in rows]
        return _with_clearance(block.style, scale, paper, strips)
    if isinstance(block, Rule):
        columns = config.columns_for(block.style.font, block.style.width)
        strips = _text_strips(rule_row(block.char, block.title, columns), block.style, config, scale, paper)
        return _with_clearance(block.style, scale, paper, strips)
    if isinstance(block, Feed):
        if block.lines == 0:
            return []
        _cell_w, cell_h = _line_size(config, scale)
        return [_blank(paper, cell_h * block.lines)]
    if isinstance(block, Picture):
        return [_picture_strip(open_picture(block, base_dir), block, config, scale)]
    if isinstance(block, Qr):
        image = qr_image(block.data, min(block.width, config.paper_width()), block.ec)
        picture = Picture(image=image, align=block.align, width=image.width, dither="threshold", threshold=128, resample="nearest")
        return [_picture_strip(image, picture, config, scale)]
    if isinstance(block, Barcode):
        image = barcode_image(block.data, block.symbology, config.paper_width(), block.height)
        picture = Picture(image=image, align=block.align, width=image.width, dither="threshold", threshold=160, resample="nearest")
        return [_picture_strip(image, picture, config, scale)]
    if isinstance(block, Cut):
        if block.mode == "none":
            return []
        return [_cut_mark(paper, scale)]
    raise ValueError(f"Unknown document block: {type(block).__name__}.")


def _text_strips(text, style, config, scale, paper):
    columns = config.columns_for(style.font, style.width)
    return [_draw_row(row, style, scale, paper) for row in wrap_lines(text, columns)]


def _with_clearance(style, scale, paper, strips):
    """Blank dots above a tall line, matching the ESC J the encoder sends."""
    if style.height <= 1 or not strips:
        return strips
    face_h = _FACE[style.font][1]
    gap = _blank(paper, (style.height - 1) * face_h * scale)
    return [gap, *strips]


def _draw_row(text, style, scale, paper):
    cell_w, cell_h = _line_size(None, scale, style.font, style.width, style.height)
    image = _blank(paper, cell_h)
    if text == "":
        return image
    font = _font(style.bold, cell_w, cell_h)
    text_px = cell_w * len(text)
    if style.align == "center":
        x0 = (paper - text_px) // 2
    elif style.align == "right":
        x0 = paper - text_px
    else:
        x0 = 0
    draw = ImageDraw.Draw(image)
    ink = (255, 255, 255) if style.invert else (0, 0, 0)
    if style.invert:
        draw.rectangle((x0, 0, max(x0, x0 + text_px - 1), cell_h - 1), fill=(0, 0, 0))
    for index, char in enumerate(text):
        if char == " ":
            continue
        bbox = font.getbbox(char)
        glyph_w = bbox[2] - bbox[0]
        glyph_h = bbox[3] - bbox[1]
        x = x0 + index * cell_w + max(0, (cell_w - glyph_w) // 2) - bbox[0]
        y = max(0, (cell_h - glyph_h) // 2) - bbox[1]
        draw.text((x, y), char, font=font, fill=ink)
    # GS B disables underline while white-on-black is on.
    if style.underline and not style.invert:
        y = cell_h - max(1, scale)
        draw.line((x0, y, x0 + text_px - 1, y), fill=ink, width=max(1, scale))
    return image


def _picture_strip(image, picture, config, scale):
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
    rgb = raster.convert("RGB")
    if scale != 1:
        rgb = rgb.resize((rgb.width * scale, rgb.height * scale), Image.Resampling.NEAREST)
    return rgb


def _font_files():
    for regular, bold in _FONT_PAIRS:
        if Path(regular).is_file():
            return regular, bold if Path(bold).is_file() else regular
    raise RuntimeError(
        "No monospace font with Turkish letters was found. "
        "Install DejaVu Sans Mono (Debian/Ubuntu: fonts-dejavu-core) or Liberation Mono."
    )


@functools.lru_cache(maxsize=32)
def _font(bold, cell_w, cell_h):
    regular, heavy = _font_files()
    path = heavy if bold else regular
    best = 1
    low = 1
    high = cell_h
    while low <= high:
        size = (low + high) // 2
        font = ImageFont.truetype(path, size=size)
        if _fits(font, cell_w, cell_h):
            best = size
            low = size + 1
        else:
            high = size - 1
    return ImageFont.truetype(path, size=best)


def _fits(font, cell_w, cell_h):
    for char in _SAMPLE:
        bbox = font.getbbox(char)
        if bbox[2] - bbox[0] > cell_w or bbox[3] - bbox[1] > cell_h - 1:
            return False
    return True
