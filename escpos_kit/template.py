"""Receipt documents and the YAML/JSON template language."""

from dataclasses import dataclass, field
from pathlib import Path

from escpos_kit.config import CUTS, DITHERS, load_mapping

MAX_BLOCKS = 400
SIZES = {"normal": (1, 1), "large": (2, 2), "wide": (2, 1), "tall": (1, 2)}
ALIGNS = ("left", "center", "right")
FONTS = ("a", "b")


@dataclass
class Style:
    align: str = "left"
    bold: bool = False
    underline: bool = False
    invert: bool = False
    width: int = 1
    height: int = 1
    font: str = "a"

    def __post_init__(self):
        if self.align not in ALIGNS:
            raise ValueError("Alignment must be left, center, or right.")
        if not isinstance(self.bold, bool) or not isinstance(self.underline, bool) or not isinstance(self.invert, bool):
            raise ValueError("bold, underline, and invert must be true or false.")
        if type(self.width) is not int or not 1 <= self.width <= 8:
            raise ValueError("Character width must be from 1 to 8.")
        if type(self.height) is not int or not 1 <= self.height <= 8:
            raise ValueError("Character height must be from 1 to 8.")
        self.font = str(self.font).lower()
        if self.font not in FONTS:
            raise ValueError("Font must be 'a' or 'b'.")


@dataclass
class Text:
    text: str
    style: Style = field(default_factory=Style)


@dataclass
class Columns:
    left: str
    right: str
    style: Style = field(default_factory=Style)


@dataclass
class Rule:
    char: str = "-"
    title: str = ""
    style: Style = field(default_factory=Style)


@dataclass
class Feed:
    lines: int = 1


@dataclass
class Picture:
    path: str | None = None
    image: object | None = None
    align: str = "center"
    width: object = "full"
    dither: str | None = None
    threshold: int | None = None
    resample: str = "lanczos"


@dataclass
class Qr:
    data: str
    align: str = "center"
    width: int = 280
    native: bool = False
    ec: str = "M"
    module: int = 6


@dataclass
class Barcode:
    data: str
    symbology: str = "code128"
    align: str = "center"
    height: int = 160


@dataclass
class Cut:
    mode: str = "partial"


class Document:
    """A receipt. Build it with methods, or load a template file."""

    def __init__(self, blocks=None, *, cut=None, trailing_feed=None, paper=None, codepage=None, codepage_number=None, base_dir=None):
        self.blocks = list(blocks or [])
        self.cut = cut
        self.trailing_feed = trailing_feed
        self.paper = paper
        self.codepage = codepage
        self.codepage_number = codepage_number
        self.base_dir = Path(base_dir) if base_dir is not None else None

    def text(self, text, **style):
        self.blocks.append(Text(text, _style(style)))
        return self

    def columns(self, left, right, **style):
        if "align" in style:
            raise ValueError("Item and price rows are padded, so they are always left aligned.")
        self.blocks.append(Columns(str(left), str(right), _style(style, align="left")))
        return self

    def rule(self, char="-", title="", **style):
        if "align" in style:
            raise ValueError("A rule is padded to the line width.")
        self.blocks.append(Rule(char, title, _style(style, align="left")))
        return self

    def feed(self, lines=1):
        self.blocks.append(Feed(_feed_count(lines)))
        return self

    def image(self, source, **options):
        self.blocks.append(_picture(source, options))
        return self

    def qr(self, data, **options):
        self.blocks.append(_qr(data, options))
        return self

    def barcode(self, data, **options):
        self.blocks.append(_barcode(data, options))
        return self

    def cut_here(self, mode="partial"):
        self.blocks.append(Cut(_cut_mode(mode)))
        return self


def _style(options, align=None):
    data = dict(options)
    if align is not None and "align" not in data:
        data["align"] = align
    size = data.pop("size", None)
    if size is not None:
        if size not in SIZES:
            raise ValueError("size must be normal, large, wide, or tall.")
        width, height = SIZES[size]
        data.setdefault("width", width)
        data.setdefault("height", height)
    known = {"align", "bold", "underline", "invert", "width", "height", "font"}
    unknown = sorted(set(data) - known)
    if unknown:
        raise ValueError(f"Unknown style options: {', '.join(unknown)}.")
    return Style(**data)


def _feed_count(value):
    if type(value) is not int or not 0 <= value <= 40:
        raise ValueError("feed must be an integer from 0 to 40.")
    return value


def _cut_mode(value):
    if isinstance(value, bool) or value not in CUTS:
        raise ValueError('cut must be "partial", "full", or "none". Quote none; YAML reads a bare no as false.')
    return value


def _picture(source, options):
    data = dict(options)
    align = data.pop("align", "center")
    width = data.pop("width", "full")
    method = data.pop("dither", None)
    threshold = data.pop("threshold", None)
    if method is not None and method not in DITHERS:
        raise ValueError("dither must be 'floyd' or 'threshold'.")
    if threshold is not None and (type(threshold) is not int or not 0 <= threshold <= 255):
        raise ValueError("threshold must be an integer from 0 to 255.")
    if data:
        raise ValueError(f"Unknown image options: {', '.join(sorted(data))}.")
    if hasattr(source, "mode") and hasattr(source, "size"):
        return Picture(image=source, align=align, width=width, dither=method, threshold=threshold)
    if not isinstance(source, str) or not source.strip():
        raise ValueError("Image must be a file path or a Pillow image.")
    return Picture(path=source, align=align, width=width, dither=method, threshold=threshold)


def _qr(data, options):
    extra = dict(options)
    align = extra.pop("align", "center")
    width = extra.pop("width", 280)
    native = extra.pop("native", False)
    ec = extra.pop("ec", "M")
    module = extra.pop("module", None)
    size = extra.pop("size", None)
    if module is not None and size is not None:
        raise ValueError("Use QR module or size, not both.")
    if module is None:
        module = 6 if size is None else size
    if not isinstance(native, bool):
        raise ValueError("native must be true or false.")
    if extra:
        raise ValueError(f"Unknown QR options: {', '.join(sorted(extra))}.")
    if not isinstance(width, int) or isinstance(width, bool):
        raise ValueError("QR width must be a number of dots.")
    return Qr(str(data), align=align, width=width, native=native, ec=str(ec), module=module)


def _barcode(data, options):
    extra = dict(options)
    align = extra.pop("align", "center")
    height = extra.pop("height", 160)
    symbology = extra.pop("symbology", extra.pop("type", "code128"))
    if extra:
        raise ValueError(f"Unknown barcode options: {', '.join(sorted(extra))}.")
    if type(height) is not int or not 24 <= height <= 400:
        raise ValueError("Barcode height must be from 24 to 400 dots.")
    return Barcode(str(data), symbology=str(symbology), align=align, height=height)


_CONTENT_KEYS = (
    "text",
    "left",
    "right",
    "columns",
    "rule",
    "separator",
    "feed",
    "image",
    "qr",
    "barcode",
    "cut",
)


def load_template(path):
    """Load a YAML or JSON template. Image paths are relative to the file."""
    path = Path(path)
    data = load_mapping(path)
    if isinstance(data, list):
        data = {"lines": data}
    return parse_template(data, base_dir=path.parent)


def parse_template(data, base_dir=None):
    """Parse a template mapping into a :class:`Document`."""
    if isinstance(data, list):
        data = {"lines": data}
    if not isinstance(data, dict):
        raise ValueError("A template must be a mapping or a list of lines.")
    allowed = {"lines", "cut", "feed", "paper", "codepage", "codepage_number"}
    unknown = sorted(set(data) - allowed)
    if unknown:
        raise ValueError(f"Unknown template keys: {', '.join(unknown)}.")
    lines = data.get("lines")
    if not isinstance(lines, list) or not lines:
        raise ValueError("Template lines must be a non-empty list.")
    if len(lines) > MAX_BLOCKS:
        raise ValueError(f"A template can have at most {MAX_BLOCKS} lines.")
    document = Document(
        cut=_optional_cut(data.get("cut", None), present="cut" in data),
        trailing_feed=_optional_feed(data.get("feed", None), present="feed" in data),
        paper=data.get("paper"),
        codepage=data.get("codepage"),
        codepage_number=data.get("codepage_number"),
        base_dir=base_dir,
    )
    for index, line in enumerate(lines, start=1):
        try:
            document.blocks.append(_parse_line(line))
        except ValueError as error:
            raise ValueError(f"Line {index}: {error}") from error
    return document


def _optional_cut(value, present):
    if not present:
        return None
    return _cut_mode(value)


def _optional_feed(value, present):
    if not present:
        return None
    return _feed_count(value)


def _parse_line(line):
    if isinstance(line, str):
        return Text(line, Style())
    if not isinstance(line, dict) or not line:
        raise ValueError("A line must be a string or a mapping.")
    item = dict(line)
    kinds = _kinds(item)
    if len(kinds) != 1:
        raise ValueError("A line must contain exactly one of text, columns, rule, feed, image, qr, barcode, or cut.")
    kind = kinds[0]
    if kind == "text":
        text = item.pop("text")
        if not isinstance(text, str):
            raise ValueError("text must be a string.")
        return Text(text, _style(item))
    if kind == "columns":
        left, right = _column_pair(item)
        return Columns(left, right, _style(item, align="left"))
    if kind == "rule":
        char, title = _rule_parts(item)
        return Rule(char, title, _style(item, align="left"))
    if kind == "feed":
        count = _feed_count(item.pop("feed"))
        if item:
            raise ValueError(f"Unknown feed options: {', '.join(sorted(item))}.")
        return Feed(count)
    if kind == "image":
        source = item.pop("image")
        if not isinstance(source, str):
            raise ValueError("image must be a file path.")
        return _picture(source, item)
    if kind == "qr":
        data = item.pop("qr")
        if not isinstance(data, str):
            raise ValueError("qr must be a string.")
        return _qr(data, item)
    if kind == "barcode":
        data = item.pop("barcode")
        if not isinstance(data, str):
            raise ValueError("barcode must be a string.")
        return _barcode(data, item)
    mode = item.pop("cut")
    if item:
        raise ValueError(f"Unknown cut options: {', '.join(sorted(item))}.")
    return Cut(_cut_mode(mode))


def _kinds(item):
    found = []
    if "text" in item:
        found.append("text")
    if any(key in item for key in ("left", "right", "columns")):
        found.append("columns")
    if "rule" in item or "separator" in item:
        found.append("rule")
    if "feed" in item:
        found.append("feed")
    if "image" in item:
        found.append("image")
    if "qr" in item:
        found.append("qr")
    if "barcode" in item:
        found.append("barcode")
    if "cut" in item:
        found.append("cut")
    return found


def _column_pair(item):
    if "columns" in item and ("left" in item or "right" in item):
        raise ValueError("Use either columns or left and right, not both.")
    if "columns" in item:
        columns = item.pop("columns")
        if isinstance(columns, (list, tuple)) and len(columns) == 2:
            left, right = columns
        elif isinstance(columns, dict):
            extra = set(columns) - {"left", "right"}
            if extra:
                raise ValueError(f"Unknown column keys: {', '.join(sorted(extra))}.")
            left = columns.get("left", "")
            right = columns.get("right", "")
        else:
            raise ValueError("columns must be [left, right] or a mapping with left and right.")
    else:
        left = item.pop("left", "")
        right = item.pop("right", "")
    if not isinstance(left, str) or not isinstance(right, str):
        raise ValueError("Column text must be strings.")
    if "align" in item:
        raise ValueError("Item and price rows are padded, so alignment is not used.")
    return left, right


def _rule_parts(item):
    raw = item.pop("rule", item.pop("separator", None))
    char = "-"
    title = ""
    if isinstance(raw, str):
        char = raw
    elif isinstance(raw, dict):
        extra = set(raw) - {"char", "title"}
        if extra:
            raise ValueError(f"Unknown rule keys: {', '.join(sorted(extra))}.")
        char = raw.get("char", "-")
        title = raw.get("title", "")
    elif raw is True:
        char = "-"
    else:
        raise ValueError('A rule must be a character, true, or a mapping with char and title. YAML "no" is a boolean; use "none" only for cut.')
    if "char" in item:
        char = item.pop("char")
    if "title" in item:
        title = item.pop("title")
    if not isinstance(char, str) or not isinstance(title, str):
        raise ValueError("Rule character and title must be strings.")
    if "align" in item:
        raise ValueError("A rule is padded to the line width.")
    return char, title
