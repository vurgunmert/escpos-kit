"""Small ESC/POS toolkit for thermal receipt printers.

The library builds a receipt document, encodes it as ESC/POS bytes, and
either sends those bytes to a printer or renders a PNG preview.
"""

from escpos_kit.config import Config, load_config
from escpos_kit.design import compile_design, load_design
from escpos_kit.encode import encode_document
from escpos_kit.preview import render_preview
from escpos_kit.printer import Printer
from escpos_kit.template import (
    Barcode,
    Columns,
    Cut,
    Document,
    Feed,
    Picture,
    Qr,
    Rule,
    Text,
    load_template,
    parse_template,
)

__version__ = "0.1.0"

__all__ = [
    "Barcode",
    "Columns",
    "Config",
    "Cut",
    "Document",
    "Feed",
    "Picture",
    "Printer",
    "Qr",
    "Rule",
    "Text",
    "compile_design",
    "encode_document",
    "load_config",
    "load_design",
    "load_template",
    "parse_template",
    "render_preview",
]
