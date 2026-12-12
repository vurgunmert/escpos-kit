"""Load a receipt design, fill its placeholders, and compile it to a document.

A design is a list of bands.

* ``flow`` bands are rows and columns. Text, rules, feeds, pictures, QR
  codes, and barcodes become the same document blocks the template
  language uses, so the printer receives native text commands.
* ``free`` bands place elements by dot. The band grows to fit them, and a
  box that would hang off the paper is pulled back in instead of failing
  the preview. The whole band is one bitmap and travels through the picture
  command (``ESC *`` on a Sunlux).

The two can sit on the same receipt: a flow header, a free stamp, then
more flow lines. A design with no free band and no picture is text
commands only.
"""

import base64
import copy
import json
import re
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw

from escpos_kit.codes import barcode_image, qr_image
from escpos_kit.config import Config
from escpos_kit.layout import sanitize, wrap_lines
from escpos_kit.preview import _FACE, _font
from escpos_kit.template import SIZES, Barcode, Document, Feed, Picture, Qr, Rule, Style, Text

DESIGN_VERSION = 1
_TOKEN = re.compile(r"\{\{\s*([A-Za-z_][\w.]*)\s*\}\}")
_PATH = re.compile(r"^[A-Za-z_][\w.]*$")
_MAX_DATA_URL = 2_000_000
_REPEAT_CHILDREN = {"text", "columns", "rule", "feed"}

_TOP_KEYS = {"version", "name", "paper", "cut", "feed", "bands"}
_FLOW_KEYS = {"layout", "id", "blocks"}
_FREE_KEYS = {"layout", "id", "height", "elements"}
_STYLE_KEYS = {"align", "bold", "underline", "invert", "font", "size", "width", "height"}
_BLOCK_KEYS = {
    "text": _STYLE_KEYS | {"type", "text", "skip_empty"},
    "columns": _STYLE_KEYS | {"type", "columns", "skip_empty"},
    "rule": _STYLE_KEYS | {"type", "char", "title"},
    "feed": {"type", "lines"},
    "image": {"type", "src", "data", "mime", "align", "width", "dither", "threshold"},
    "qr": {"type", "data", "align", "width", "ec"},
    "barcode": {"type", "data", "align", "height", "symbology"},
    "repeat": {"type", "over", "blocks"},
}
_ELEMENT_KEYS = {
    "text": _STYLE_KEYS | {"type", "text", "x", "y", "w", "h", "skip_empty"},
    "image": {"type", "src", "data", "mime", "x", "y", "w", "h", "dither", "align", "width", "threshold"},
    "qr": {"type", "data", "x", "y", "w", "h", "align", "width", "ec"},
    "barcode": {"type", "data", "x", "y", "w", "h", "symbology", "align", "height"},
    "rect": {"type", "x", "y", "w", "h", "stroke", "fill"},
    "ellipse": {"type", "x", "y", "w", "h", "stroke", "fill"},
    "line": {"type", "x", "y", "w", "h", "stroke"},
}
_COLUMN_KEYS = {"text", "align", "chars", "weight"}


def load_design(path):
    """Read a design JSON file."""
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"Design file is not valid JSON: {error}") from error
    return parse_design(data)


def load_data(path):
    """Read the JSON object that fills ``{{placeholders}}``."""
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"Data file is not valid JSON: {error}") from error
    if not isinstance(data, dict):
        raise ValueError("Design data must be a JSON object.")
    return data


def parse_design(data, warnings=None):
    """Validate a design and fill defaults. Unknown keys are rejected.

    Free elements that hang off the paper are fitted back on. ``warnings``
    collects a short note for each element that had to move, shrink, or clip.
    A band that only needs to grow taller is silent.
    """
    if not isinstance(data, dict):
        raise ValueError("A design must be a JSON object.")
    _unknown(data, _TOP_KEYS, "design")
    if data.get("version") != DESIGN_VERSION:
        raise ValueError(f"Design version must be {DESIGN_VERSION}.")
    name = data.get("name", "")
    if not isinstance(name, str) or len(name) > 80:
        raise ValueError("Design name must be a string of at most 80 characters.")
    paper = data.get("paper", "80mm")
    if paper not in ("80mm", "58mm"):
        raise ValueError("Design paper must be 80mm or 58mm.")
    cut = data.get("cut", "partial")
    if cut not in ("partial", "full", "none"):
        raise ValueError('Design cut must be "partial", "full", or "none".')
    feed = data.get("feed", 4)
    if type(feed) is not int or not 0 <= feed <= 40:
        raise ValueError("Design feed must be an integer from 0 to 40.")
    bands = data.get("bands")
    if not isinstance(bands, list) or not bands:
        raise ValueError("A design needs at least one band.")
    if len(bands) > 40:
        raise ValueError("A design can have at most 40 bands.")
    width = 576 if paper == "80mm" else 384
    if warnings is None:
        warnings = []
    return {
        "version": DESIGN_VERSION,
        "name": name,
        "paper": paper,
        "cut": cut,
        "feed": feed,
        "bands": [_band(band, index, width, warnings) for index, band in enumerate(bands, start=1)],
    }


def bind_design(design, data):
    """Return a design with repeats expanded and ``{{tokens}}`` filled.

    A missing token becomes an empty string. A list is only useful as the
    target of a repeat; dropped into a text token it also becomes empty.
    """
    if not isinstance(data, dict):
        raise ValueError("Design data must be a JSON object.")
    return _bind_parsed(parse_design(design), data)


def _bind_parsed(parsed, data):
    out = copy.deepcopy(parsed)
    for band in out["bands"]:
        if band["layout"] == "flow":
            band["blocks"] = _bind_blocks(band["blocks"], [data])
        else:
            for element in band["elements"]:
                _fill_object(element, [data])
    return out


def compile_design(design, config=None, data=None, base_dir=None, roots=None, warnings=None):
    """Compile a design to a :class:`Document`.

    ``data`` fills placeholders. Without it, ``{{tokens}}`` stay so a
    designer can show the slots, and a repeat is shown once.
    ``roots``, when set, confines image paths to those directories.
    """
    from dataclasses import replace

    parsed = parse_design(design, warnings=warnings)
    if data is not None:
        if not isinstance(data, dict):
            raise ValueError("Design data must be a JSON object.")
        parsed = _bind_parsed(parsed, data)
    else:
        parsed = _preview_repeats(parsed)
    config = config or Config()
    if parsed["paper"] != config.paper or config.width_dots is not None or config.columns is not None:
        config = replace(config, paper=parsed["paper"], width_dots=None, columns=None)
    document = Document(
        cut=parsed["cut"],
        trailing_feed=parsed["feed"],
        paper=parsed["paper"],
        base_dir=base_dir,
    )
    paper_width = config.paper_width()
    for band in parsed["bands"]:
        if band["layout"] == "flow":
            for block in band["blocks"]:
                built = _flow_block(block, config, base_dir, roots)
                if built is not None:
                    document.blocks.append(built)
        else:
            image = render_free_band(band, paper_width, base_dir, roots)
            document.blocks.append(
                Picture(image=image, align="left", width="full", dither="threshold", resample="nearest")
            )
    if not document.blocks:
        raise ValueError("The design has nothing to print.")
    return document


def layout_columns(columns, total):
    """Pad a row of cells to ``total`` characters, wrapping the long ones.

    Each cell keeps its own width. A wrapped cell continues on the next
    line; the other cells are blank there, so a price stays on the first
    line beside the start of a long item name.
    """
    if not isinstance(columns, list) or not 2 <= len(columns) <= 6:
        raise ValueError("A row needs from 2 to 6 columns.")
    if type(total) is not int or total < len(columns):
        raise ValueError("The row has more columns than the line has characters.")
    widths = _column_widths(columns, total)
    wrapped = [wrap_lines(str(column.get("text", "")), width) or [""] for column, width in zip(columns, widths)]
    lines = []
    for index in range(max(len(parts) for parts in wrapped)):
        pieces = []
        for column, width, parts in zip(columns, widths, wrapped):
            piece = parts[index] if index < len(parts) else ""
            pieces.append(_align_cell(piece, width, column.get("align", "left")))
        lines.append("".join(pieces))
    return lines


def render_free_band(band, paper_width, base_dir=None, roots=None):
    """Draw one free band. The result is exactly ``paper_width`` dots wide."""
    height = band["height"]
    canvas = Image.new("RGB", (paper_width, height), "white")
    draw = ImageDraw.Draw(canvas)
    for element in band["elements"]:
        _paint(canvas, draw, element, paper_width, base_dir, roots)
    return canvas


def _band(band, index, paper_width, warnings=None):
    if not isinstance(band, dict):
        raise ValueError(f"Band {index} must be an object.")
    layout = band.get("layout")
    if layout == "flow":
        _unknown(band, _FLOW_KEYS, f"band {index}")
        blocks = band.get("blocks")
        if not isinstance(blocks, list) or not blocks:
            raise ValueError(f"Band {index} needs at least one block.")
        if len(blocks) > 80:
            raise ValueError(f"Band {index} has more than 80 blocks.")
        return {
            "layout": "flow",
            "id": _optional_id(band.get("id"), f"band {index}"),
            "blocks": [_block(block, index, number) for number, block in enumerate(blocks, start=1)],
        }
    if layout == "free":
        _unknown(band, _FREE_KEYS, f"band {index}")
        height = band.get("height")
        if type(height) is not int or not 8 <= height <= 1200:
            raise ValueError(f"Band {index} height must be from 8 to 1200 dots.")
        elements = band.get("elements")
        if not isinstance(elements, list) or not elements:
            raise ValueError(f"Band {index} needs at least one element.")
        if len(elements) > 80:
            raise ValueError(f"Band {index} has more than 80 elements.")
        if warnings is None:
            warnings = []
        placed = []
        bottom = height
        for number, element in enumerate(elements, start=1):
            label = f"band {index} element {number}"
            if not isinstance(element, dict):
                raise ValueError(f"{label} must be an object.")
            kind = element.get("type")
            if kind not in _ELEMENT_KEYS:
                raise ValueError(f"{label} has an unknown type {kind!r}.")
            _unknown(element, _ELEMENT_KEYS[kind], label)
            box = _box(element, label, paper_width, warnings)
            bottom = max(bottom, box["y"] + box["h"])
            placed.append((element, box))
        if bottom > 1200:
            bottom = 1200
            for number, (_element_data, box) in enumerate(placed, start=1):
                if box["y"] + box["h"] <= bottom:
                    continue
                label = f"band {index} element {number}"
                if box["y"] >= bottom:
                    box["h"] = min(box["h"], bottom)
                    box["y"] = bottom - box["h"]
                else:
                    box["h"] = max(1, bottom - box["y"])
                warnings.append(f"{label} was clipped to the band.")
        return {
            "layout": "free",
            "id": _optional_id(band.get("id"), f"band {index}"),
            "height": bottom,
            "elements": [
                _element(element, index, number, box)
                for number, (element, box) in enumerate(placed, start=1)
            ],
        }
    raise ValueError(f"Band {index} layout must be 'flow' or 'free'.")


def _block(block, band_index, number):
    label = f"band {band_index} block {number}"
    if not isinstance(block, dict):
        raise ValueError(f"{label} must be an object.")
    kind = block.get("type")
    if kind not in _BLOCK_KEYS:
        raise ValueError(f"{label} has an unknown type {kind!r}.")
    _unknown(block, _BLOCK_KEYS[kind], label)
    if kind == "repeat":
        over = block.get("over")
        if not isinstance(over, str) or not _PATH.match(over):
            raise ValueError(f"{label} repeat path is invalid.")
        children = block.get("blocks")
        if not isinstance(children, list) or not children:
            raise ValueError(f"{label} repeat needs at least one block.")
        if len(children) > 20:
            raise ValueError(f"{label} repeat has more than 20 blocks.")
        parsed = []
        for child_number, child in enumerate(children, start=1):
            if not isinstance(child, dict) or child.get("type") not in _REPEAT_CHILDREN:
                raise ValueError(f"{label} can only repeat text, columns, rules, and feeds.")
            parsed.append(_block(child, band_index, child_number))
        return {"type": "repeat", "over": over, "blocks": parsed}
    return _content(block, kind, label)


def _element(element, band_index, number, box):
    label = f"band {band_index} element {number}"
    kind = element.get("type")
    if kind not in _ELEMENT_KEYS:
        raise ValueError(f"{label} has an unknown type {kind!r}.")
    _unknown(element, _ELEMENT_KEYS[kind], label)
    parsed = _content(element, kind, label) if kind in ("text", "image", "qr", "barcode") else {"type": kind}
    parsed.update(box)
    if kind in ("rect", "ellipse", "line"):
        stroke = element.get("stroke", 2)
        if type(stroke) is not int or not 1 <= stroke <= 8:
            raise ValueError(f"{label} stroke must be from 1 to 8 dots.")
        parsed["stroke"] = stroke
    if kind in ("rect", "ellipse"):
        fill = element.get("fill", False)
        if type(fill) is not bool:
            raise ValueError(f"{label} fill must be true or false.")
        parsed["fill"] = fill
    return parsed


def _content(block, kind, label):
    if kind == "text":
        return {"type": "text", "text": _text(block.get("text"), label), "skip_empty": _flag(block, "skip_empty"), **_style_fields(block, label)}
    if kind == "columns":
        columns = block.get("columns")
        if not isinstance(columns, list) or not 2 <= len(columns) <= 6:
            raise ValueError(f"{label} needs from 2 to 6 columns.")
        return {
            "type": "columns",
            "columns": [_column(column, label, index) for index, column in enumerate(columns, start=1)],
            "skip_empty": _flag(block, "skip_empty"),
            **_style_fields(block, label, align=False),
        }
    if kind == "rule":
        char = block.get("char", "-")
        title = block.get("title", "")
        if not isinstance(char, str) or len(char) != 1:
            raise ValueError(f"{label} rule character must be a single character.")
        if not isinstance(title, str):
            raise ValueError(f"{label} rule title must be a string.")
        _text(title, label)
        return {"type": "rule", "char": char, "title": title, **_style_fields(block, label, align=False)}
    if kind == "feed":
        lines = block.get("lines", 1)
        if type(lines) is not int or not 1 <= lines <= 40:
            raise ValueError(f"{label} feed must be from 1 to 40 lines.")
        return {"type": "feed", "lines": lines}
    if kind == "image":
        return {"type": "image", **_image_fields(block, label), "align": _align(block.get("align", "center"), label)}
    if kind == "qr":
        width = block.get("width", 220)
        if type(width) is not int or not 21 <= width <= 576:
            raise ValueError(f"{label} QR width must be from 21 to 576 dots.")
        ec = str(block.get("ec", "M")).upper()
        if ec not in ("L", "M", "Q", "H"):
            raise ValueError(f"{label} QR error correction must be L, M, Q, or H.")
        return {
            "type": "qr",
            "data": _text(block.get("data"), label, empty=False),
            "align": _align(block.get("align", "center"), label),
            "width": width,
            "ec": ec,
        }
    if kind == "barcode":
        height = block.get("height", 120)
        if type(height) is not int or not 24 <= height <= 400:
            raise ValueError(f"{label} barcode height must be from 24 to 400 dots.")
        symbology = str(block.get("symbology", "code128")).lower()
        if symbology not in ("code128", "code39", "ean13", "ean8"):
            raise ValueError(f"{label} barcode type must be code128, code39, ean13, or ean8.")
        return {
            "type": "barcode",
            "data": _text(block.get("data"), label, empty=False),
            "align": _align(block.get("align", "center"), label),
            "height": height,
            "symbology": symbology,
        }
    raise ValueError(f"{label} has an unknown type {kind!r}.")


def _column(column, label, index):
    name = f"{label} column {index}"
    if not isinstance(column, dict):
        raise ValueError(f"{name} must be an object.")
    _unknown(column, _COLUMN_KEYS, name)
    chars = column.get("chars")
    weight = column.get("weight", 1 if chars is None else None)
    if chars is not None and (type(chars) is not int or not 1 <= chars <= 64):
        raise ValueError(f"{name} chars must be from 1 to 64.")
    if weight is not None and (type(weight) is not int or not 1 <= weight <= 20):
        raise ValueError(f"{name} weight must be from 1 to 20.")
    if chars is None and weight is None:
        raise ValueError(f"{name} needs chars or weight.")
    parsed = {"text": _text(column.get("text", ""), name), "align": _align(column.get("align", "left"), name)}
    if chars is not None:
        parsed["chars"] = chars
    else:
        parsed["weight"] = weight
    return parsed


def _style_fields(block, label, align=True):
    size = block.get("size", "normal")
    if size not in SIZES:
        raise ValueError(f"{label} size must be normal, large, wide, or tall.")
    fields = {
        "bold": _flag(block, "bold"),
        "underline": _flag(block, "underline"),
        "invert": _flag(block, "invert"),
        "font": block.get("font", "a"),
        "size": size,
    }
    if fields["font"] not in ("a", "b"):
        raise ValueError(f"{label} font must be 'a' or 'b'.")
    if "width" in block:
        if type(block["width"]) is not int or not 1 <= block["width"] <= 8:
            raise ValueError(f"{label} width must be from 1 to 8.")
        fields["width"] = block["width"]
    if "height" in block:
        if type(block["height"]) is not int or not 1 <= block["height"] <= 8:
            raise ValueError(f"{label} height must be from 1 to 8.")
        fields["height"] = block["height"]
    if align:
        fields["align"] = _align(block.get("align", "left"), label)
    elif "align" in block:
        raise ValueError(f"{label} uses column alignment, not row alignment.")
    return fields


def _image_fields(block, label):
    source = {}
    data = block.get("data")
    src = block.get("src")
    if data is not None:
        if not isinstance(data, str) or not data or len(data) > _MAX_DATA_URL:
            raise ValueError(f"{label} image data is missing or too large.")
        source["data"] = data
    elif isinstance(src, str) and src.strip():
        if len(src) > 300:
            raise ValueError(f"{label} image path is too long.")
        source["src"] = src
    else:
        raise ValueError(f"{label} needs an image path or embedded image data.")
    width = block.get("width", "full")
    if width not in ("full", "native") and (type(width) is not int or not 1 <= width <= 576):
        raise ValueError(f"{label} image width must be a number of dots, 'full', or 'native'.")
    dither = block.get("dither", "threshold")
    if dither not in ("floyd", "threshold"):
        raise ValueError(f"{label} dither must be 'floyd' or 'threshold'.")
    source.update(width=width, dither=dither)
    if "threshold" in block:
        if type(block["threshold"]) is not int or not 0 <= block["threshold"] <= 255:
            raise ValueError(f"{label} threshold must be from 0 to 255.")
        source["threshold"] = block["threshold"]
    return source


def _box(element, label, paper_width, warnings):
    """Read a box in dots and pull it back onto the paper width.

    Vertical overflow is not an error. The caller grows the band, and only
    clips when the result would pass 1200 dots.
    """
    box = {}
    for key in ("x", "y", "w", "h"):
        value = element.get(key)
        if type(value) is not int:
            raise ValueError(f"{label} {key} must be an integer number of dots.")
        box[key] = value
    if box["w"] < 1 or box["h"] < 1:
        raise ValueError(f"{label} width and height must be at least 1 dot.")
    moved = False
    if box["w"] > paper_width:
        box["w"] = paper_width
        moved = True
    if box["x"] < 0:
        box["x"] = 0
        moved = True
    if box["x"] + box["w"] > paper_width:
        box["x"] = paper_width - box["w"]
        moved = True
    if box["y"] < 0:
        box["y"] = 0
        moved = True
    if moved:
        warnings.append(f"{label} was fitted to the paper.")
    return box


def _bind_blocks(blocks, scopes):
    result = []
    for block in blocks:
        if block["type"] == "repeat":
            items = _resolve(block["over"], scopes)
            if items is None:
                items = []
            if not isinstance(items, list):
                raise ValueError(f"Repeat field {block['over']!r} must be a list.")
            if len(items) > 200:
                raise ValueError("A repeat can expand at most 200 rows.")
            for item in items:
                scope = item if isinstance(item, dict) else {"value": item}
                result.extend(_bind_blocks(block["blocks"], [scope, *scopes]))
            continue
        bound = copy.deepcopy(block)
        _fill_object(bound, scopes)
        if bound.get("skip_empty") and _blank(bound):
            continue
        result.append(bound)
    return result


def _preview_repeats(design):
    """Show each repeat once, with its ``{{tokens}}`` still visible."""
    out = copy.deepcopy(design)
    for band in out["bands"]:
        if band["layout"] != "flow":
            continue
        expanded = []
        for block in band["blocks"]:
            if block["type"] == "repeat":
                expanded.extend(block["blocks"])
            else:
                expanded.append(block)
        band["blocks"] = expanded
    return out


def _fill_object(block, scopes):
    if "text" in block and isinstance(block["text"], str):
        block["text"] = _fill(block["text"], scopes)
    if "title" in block and isinstance(block["title"], str):
        block["title"] = _fill(block["title"], scopes)
    if block.get("type") in ("qr", "barcode") and isinstance(block.get("data"), str):
        block["data"] = _fill(block["data"], scopes)
    if "columns" in block:
        for column in block["columns"]:
            column["text"] = _fill(column["text"], scopes)


def _fill(text, scopes):
    def replace(match):
        value = _resolve(match.group(1), scopes)
        if value is None or isinstance(value, (dict, list)):
            return ""
        text_value = str(value)
        if len(text_value) > 500:
            text_value = text_value[:500]
        return text_value

    return _TOKEN.sub(replace, text)


def _resolve(path, scopes):
    parts = path.split(".")
    for scope in scopes:
        if not isinstance(scope, dict) or parts[0] not in scope:
            continue
        value = scope
        matched = True
        for part in parts:
            if isinstance(value, dict) and part in value:
                value = value[part]
            else:
                matched = False
                break
        if matched:
            return value
    return None


def _blank(block):
    if block["type"] == "text":
        return not block["text"].strip()
    if block["type"] == "columns":
        return all(not column["text"].strip() for column in block["columns"])
    return False


def _flow_block(block, config, base_dir, roots):
    if block["type"] == "text":
        if block.get("skip_empty") and not str(block["text"]).strip():
            return None
        return Text(block["text"], _style(block))
    if block["type"] == "columns":
        if block.get("skip_empty") and _blank(block):
            return None
        width = config.columns_for(block.get("font", "a"), _style(block).width)
        lines = layout_columns(block["columns"], width)
        return Text("\n".join(lines), _style(block, align="left"))
    if block["type"] == "rule":
        return Rule(block.get("char", "-"), block.get("title", ""), _style(block, align="left"))
    if block["type"] == "feed":
        return Feed(block["lines"])
    if block["type"] == "image":
        return _picture(block, base_dir, roots)
    if block["type"] == "qr":
        if not str(block["data"]).strip():
            raise ValueError("QR data is empty after filling placeholders.")
        return Qr(block["data"], align=block.get("align", "center"), width=block.get("width", 220), ec=block.get("ec", "M"))
    if block["type"] == "barcode":
        if not str(block["data"]).strip():
            raise ValueError("Barcode data is empty after filling placeholders.")
        return Barcode(
            block["data"],
            symbology=block.get("symbology", "code128"),
            align=block.get("align", "center"),
            height=block.get("height", 120),
        )
    raise ValueError(f"Cannot print a {block['type']} block in a flow band.")


def _style(block, align=None):
    width, height = SIZES[block.get("size", "normal")]
    width = block.get("width", width)
    height = block.get("height", height)
    return Style(
        align=align or block.get("align", "left"),
        bold=bool(block.get("bold", False)),
        underline=bool(block.get("underline", False)),
        invert=bool(block.get("invert", False)),
        width=width,
        height=height,
        font=block.get("font", "a"),
    )


def _picture(block, base_dir, roots):
    kwargs = {
        "align": block.get("align", "center"),
        "width": block.get("width", "full"),
        "dither": block.get("dither", "threshold"),
        "threshold": block.get("threshold"),
    }
    if block.get("data"):
        return Picture(image=_decode_image(block["data"]), **kwargs)
    return Picture(path=str(_resolve_path(block["src"], base_dir, roots)), **kwargs)


def _paint(canvas, draw, element, paper_width, base_dir, roots):
    kind = element["type"]
    if kind == "rect":
        _shape(draw, element, oval=False)
    elif kind == "ellipse":
        _shape(draw, element, oval=True)
    elif kind == "line":
        draw.line(
            [(element["x"], element["y"]), (element["x"] + element["w"], element["y"] + element["h"])],
            fill=(0, 0, 0),
            width=element.get("stroke", 2),
        )
    elif kind == "text":
        _paint_text(canvas, element)
    elif kind == "qr":
        if not str(element["data"]).strip():
            raise ValueError("QR data is empty after filling placeholders.")
        side = max(21, min(element["w"], element["h"]))
        _paste(canvas, qr_image(element["data"], side), element)
    elif kind == "barcode":
        if not str(element["data"]).strip():
            raise ValueError("Barcode data is empty after filling placeholders.")
        _paste(canvas, barcode_image(element["data"], element.get("symbology", "code128"), element["w"], element["h"]), element)
    elif kind == "image":
        image = _load_image(element, base_dir, roots)
        image = image.convert("L").resize((element["w"], element["h"]), Image.Resampling.LANCZOS)
        if element.get("dither") == "floyd":
            image = image.convert("1", dither=Image.Dither.FLOYDSTEINBERG).convert("RGB")
        else:
            image = image.point(lambda pixel: 255 if pixel >= 128 else 0).convert("RGB")
        canvas.paste(image, (element["x"], element["y"]))
    else:
        raise ValueError(f"Cannot draw a {kind} element.")


def _shape(draw, element, oval):
    box = [element["x"], element["y"], element["x"] + element["w"] - 1, element["y"] + element["h"] - 1]
    if element.get("fill"):
        if oval:
            draw.ellipse(box, fill=(0, 0, 0))
        else:
            draw.rectangle(box, fill=(0, 0, 0))
        return
    if oval:
        draw.ellipse(box, outline=(0, 0, 0), width=element.get("stroke", 2))
    else:
        draw.rectangle(box, outline=(0, 0, 0), width=element.get("stroke", 2))


def _paint_text(canvas, element):
    style = _style(element)
    cell_w, cell_h = _FACE[style.font]
    cell_w *= style.width
    cell_h *= style.height
    tile = Image.new("RGB", (element["w"], element["h"]), "white")
    draw = ImageDraw.Draw(tile)
    font = _font(style.bold, cell_w, cell_h)
    columns = max(1, element["w"] // cell_w)
    rows = wrap_lines(sanitize(element["text"]), columns)
    ink = (255, 255, 255) if style.invert else (0, 0, 0)
    for index, row in enumerate(rows):
        y = index * cell_h
        if y + cell_h > element["h"]:
            break
        text_px = cell_w * len(row)
        if style.align == "center":
            x0 = max(0, (element["w"] - text_px) // 2)
        elif style.align == "right":
            x0 = max(0, element["w"] - text_px)
        else:
            x0 = 0
        if style.invert and row:
            draw.rectangle((x0, y, min(element["w"] - 1, x0 + text_px - 1), min(element["h"] - 1, y + cell_h - 1)), fill=(0, 0, 0))
        for char_index, char in enumerate(row):
            if char == " ":
                continue
            bbox = font.getbbox(char)
            glyph_w = bbox[2] - bbox[0]
            glyph_h = bbox[3] - bbox[1]
            x = x0 + char_index * cell_w + max(0, (cell_w - glyph_w) // 2) - bbox[0]
            glyph_y = y + max(0, (cell_h - glyph_h) // 2) - bbox[1]
            draw.text((x, glyph_y), char, font=font, fill=ink)
        if style.underline and not style.invert and row:
            line_y = min(element["h"] - 1, y + cell_h - 1)
            draw.line((x0, line_y, min(element["w"] - 1, x0 + text_px - 1), line_y), fill=ink, width=1)
    canvas.paste(tile, (element["x"], element["y"]))


def _paste(canvas, image, element):
    image = image.convert("RGB")
    if image.width > element["w"] or image.height > element["h"]:
        scale = min(element["w"] / image.width, element["h"] / image.height)
        image = image.resize((max(1, int(image.width * scale)), max(1, int(image.height * scale))), Image.Resampling.NEAREST)
    x = element["x"] + max(0, (element["w"] - image.width) // 2)
    y = element["y"] + max(0, (element["h"] - image.height) // 2)
    canvas.paste(image, (x, y))


def _load_image(element, base_dir, roots):
    if element.get("data"):
        return _decode_image(element["data"])
    path = _resolve_path(element["src"], base_dir, roots)
    with Image.open(path) as image:
        image.load()
        return image.copy()


def _decode_image(payload):
    try:
        raw = base64.b64decode(payload, validate=True)
    except ValueError as error:
        raise ValueError("Image data is not valid base64.") from error
    try:
        with Image.open(BytesIO(raw)) as image:
            image.load()
            return image.copy()
    except Exception as error:
        raise ValueError("Embedded image could not be read.") from error


def _resolve_path(src, base_dir, roots):
    path = Path(src)
    if not path.is_absolute():
        if base_dir is None:
            raise ValueError(f"Image path {src!r} needs a design folder. Embed the image, or print the design from the command line.")
        path = Path(base_dir) / path
    path = path.resolve()
    if roots is not None:
        allowed = False
        for root in roots:
            root = Path(root).resolve()
            if path == root or root in path.parents:
                allowed = True
                break
        if not allowed:
            raise ValueError(f"Image path {src!r} is outside the allowed folders.")
    if not path.is_file():
        raise ValueError(f"Image file not found: {path}")
    return path


def _column_widths(columns, total):
    widths = [None] * len(columns)
    used = 0
    flex = []
    for index, column in enumerate(columns):
        if "chars" in column:
            widths[index] = column["chars"]
            used += column["chars"]
        else:
            flex.append(index)
    if used > total:
        raise ValueError("Fixed columns are wider than the line.")
    remaining = total - used
    if not flex:
        if remaining:
            widths[-1] += remaining
        return widths
    weight = sum(columns[index].get("weight", 1) for index in flex)
    assigned = 0
    for place, index in enumerate(flex):
        if place == len(flex) - 1:
            share = remaining - assigned
        else:
            share = remaining * columns[index].get("weight", 1) // weight
            assigned += share
        if share < 1:
            raise ValueError("Not enough room for every column.")
        widths[index] = share
    return widths


def _align_cell(text, width, align):
    text = text[:width]
    gap = width - len(text)
    if align == "right":
        return (" " * gap) + text
    if align == "center":
        left = gap // 2
        return (" " * left) + text + (" " * (gap - left))
    return text + (" " * gap)


def _text(value, label, empty=True):
    if not isinstance(value, str):
        raise ValueError(f"{label} text must be a string.")
    if not empty and not value.strip():
        raise ValueError(f"{label} text is empty.")
    if len(value) > 2000:
        raise ValueError(f"{label} text is longer than 2000 characters.")
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError(f"{label} text contains a control character.")
    return value


def _flag(block, key):
    value = block.get(key, False)
    if type(value) is not bool:
        raise ValueError(f"{key} must be true or false.")
    return value


def _align(value, label):
    if value not in ("left", "center", "right"):
        raise ValueError(f"{label} alignment must be left, center, or right.")
    return value


def _optional_id(value, label):
    if value is None:
        return ""
    if not isinstance(value, str) or not value or len(value) > 40:
        raise ValueError(f"{label} id must be a short string.")
    return value


def _unknown(data, allowed, label):
    extra = sorted(set(data) - set(allowed))
    if extra:
        raise ValueError(f"Unknown {label} keys: {', '.join(extra)}.")
