"""Command line for escpos-kit."""

import argparse
import subprocess
import sys
from pathlib import Path

from escpos_kit import __version__
from escpos_kit.config import Config, default_config_path, load_config
from escpos_kit.design import compile_design, load_data, load_design
from escpos_kit.preview import save_preview
from escpos_kit.printer import Printer
from escpos_kit.template import Document, load_template


def main(argv=None):
    try:
        return _main(argv)
    except KeyboardInterrupt:
        return 130
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


def _main(argv):
    parser = argparse.ArgumentParser(
        prog="escpos-kit",
        description="Print text, images, QR codes, and barcodes on an ESC/POS receipt printer.",
    )
    parser.add_argument("--version", action="version", version=f"escpos-kit {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    text = commands.add_parser("print-text", help="Print a YAML or JSON receipt template")
    text.add_argument("template", type=Path)
    _common(text)

    image = commands.add_parser("print-image", help="Print a PNG or JPEG")
    image.add_argument("image", type=Path)
    image.add_argument("--dither", choices=("floyd", "threshold"))
    image.add_argument("--threshold", type=int)
    image.add_argument("--width", help="Dots, 'full', or 'native'. Default: full")
    _common(image)

    qr = commands.add_parser("qr", help="Print a QR code as an image")
    qr.add_argument("data")
    qr.add_argument("--native", action="store_true", help="Use the printer QR command instead of an image")
    qr.add_argument("--width", type=int, help="Width in dots for the image QR")
    qr.add_argument("--module", type=int, help="Module size for --native (1-16)")
    qr.add_argument("--ec", default="M", help="Error correction: L, M, Q, or H")
    _common(qr)

    barcode = commands.add_parser("barcode", help="Print a barcode as an image")
    barcode.add_argument("data")
    barcode.add_argument("--type", default="code128", dest="symbology", help="code128, code39, ean13, or ean8")
    _common(barcode)

    design = commands.add_parser("print-design", help="Print a JSON receipt design")
    design.add_argument("design", type=Path)
    design.add_argument("--data", type=Path, help="JSON object that fills {{placeholders}}")
    _common(design)

    designer = commands.add_parser("designer", help="Open the visual receipt designer in a browser")
    designer.add_argument("--listen", type=int, default=8765, help="Local port (default 8765)")
    designer.add_argument("--no-open", action="store_true", help="Do not open a browser")
    designer.add_argument("--config", type=Path)

    pages = commands.add_parser(
        "codepage-test",
        help="Print şŞğĞıİ under several ESC t indexes on one slip",
    )
    pages.add_argument("--pages", help="Comma-separated ESC t indexes. Default: a Turkish candidate list")
    _common(pages)

    preview = commands.add_parser("preview", help="Render a template to a PNG, with no printer")
    preview.add_argument("template", type=Path)
    preview.add_argument("-o", "--output", type=Path, required=True)
    preview.add_argument("--scale", type=int, default=2, help="Pixels per printer dot (default 2)")
    preview.add_argument("--config", type=Path)
    preview.add_argument("--paper", choices=("80mm", "58mm"))

    args = parser.parse_args(argv)
    if args.command == "designer":
        from escpos_kit.designer.server import serve

        serve(port=args.listen, config=_config(args, warn=False), open_browser=not args.no_open)
        return 0
    if args.command == "codepage-test":
        from escpos_kit.encode import codepage_test_bytes

        config = _config(args, warn=True)
        if args.preview:
            raise ValueError("codepage-test sends bytes to the printer. Use --connection file to keep them.")
        payload = codepage_test_bytes(_page_list(args.pages), cut=not args.no_cut)
        Printer(config).send(payload)
        print(f"Sent {len(payload)} bytes via {config.connection}.")
        print("Read the slip. Set codepage_number to the n whose şŞğĞıİ look right, and text_mode: native.")
        return 0
    if args.command == "preview":
        config = _config(args, warn=False)
        document = load_template(args.template)
        if args.paper:
            document.paper = args.paper
        save_preview(document, args.output, config, scale=args.scale)
        print(f"Wrote {args.output}")
        return 0

    config = _config(args, warn=not args.preview)
    if args.command == "print-design":
        data = load_data(args.data) if args.data else None
        document = compile_design(load_design(args.design), config, data, args.design.parent)
        if args.paper:
            document.paper = args.paper
        if args.no_cut:
            document.cut = "none"
    else:
        document = _document(args)
    if args.preview:
        save_preview(document, args.preview, config, scale=args.scale)
        print(f"Wrote {args.preview}")
        return 0
    payload = Printer(config).print_document(document)
    print(f"Sent {len(payload)} bytes via {config.connection}.")
    return 0


def _common(parser):
    parser.add_argument("--config", type=Path, help="Config file. Default: ./escpos-kit.yaml")
    parser.add_argument("--connection", choices=("usb", "cups", "windows", "network", "file"))
    parser.add_argument("--host")
    parser.add_argument("--port", type=int)
    parser.add_argument("--printer-name")
    parser.add_argument("--paper", choices=("80mm", "58mm"))
    parser.add_argument("--codepage", help="Python codec, such as cp857")
    parser.add_argument("--codepage-number", type=int, help="ESC t n value. Sunlux charts often say 79; Epson PC857 is 13")
    parser.add_argument("--text-mode", choices=("auto", "native", "raster"), help="auto rasters şŞğĞıİ; native uses ESC t")
    parser.add_argument("--output", help="File path for connection: file")
    parser.add_argument("--preview", type=Path, help="Write a PNG instead of printing")
    parser.add_argument("--scale", type=int, default=2, help="Preview pixels per dot (default 2)")
    parser.add_argument("--image-mode", choices=("column", "raster", "graphics"))
    parser.add_argument("--column-spacing", type=int, help="ESC 3 value between ESC * bands (default 24)")
    parser.add_argument("--no-cut", action="store_true")


def _config(args, warn):
    path = args.config
    found = path if path is not None else default_config_path()
    if found is None:
        config = Config()
        if warn:
            print("No escpos-kit.yaml found; using Sunlux 80mm USB defaults.", file=sys.stderr)
    else:
        config = load_config(found)
    overrides = {}
    for name in ("connection", "host", "port", "paper", "codepage"):
        value = getattr(args, name, None)
        if value is not None:
            overrides[name] = value
    if args.command != "preview" and getattr(args, "output", None):
        overrides["output"] = args.output
    if getattr(args, "printer_name", None):
        overrides["printer_name"] = args.printer_name
    if getattr(args, "codepage_number", None) is not None:
        overrides["codepage_number"] = args.codepage_number
    if getattr(args, "image_mode", None):
        overrides["image_mode"] = args.image_mode
    if getattr(args, "text_mode", None):
        overrides["text_mode"] = args.text_mode
    if getattr(args, "column_spacing", None) is not None:
        overrides["column_spacing"] = args.column_spacing
    if not overrides:
        return config
    return Config.from_profile(config.profile, **{**_public(config), **overrides})


def _public(config):
    return {
        "connection": config.connection,
        "printer_name": config.printer_name,
        "host": config.host,
        "port": config.port,
        "timeout": config.timeout,
        "usb_host": config.usb_host,
        "usb_path": config.usb_path,
        "output": config.output,
        "paper": config.paper,
        "width_dots": config.width_dots,
        "columns": config.columns,
        "codepage": config.codepage,
        "codepage_number": config.codepage_number,
        "dither": config.dither,
        "threshold": config.threshold,
        "image_mode": config.image_mode,
        "text_mode": config.text_mode,
        "column_spacing": config.column_spacing,
        "feed": config.feed,
        "cut": config.cut,
    }


def _document(args):
    if args.command == "print-text":
        document = load_template(args.template)
    elif args.command == "print-image":
        options = {}
        if args.dither:
            options["dither"] = args.dither
        if args.threshold is not None:
            options["threshold"] = args.threshold
        if args.width is not None:
            options["width"] = _width(args.width)
        document = Document()
        document.image(str(args.image), **options)
    elif args.command == "qr":
        options = {"ec": args.ec, "native": args.native}
        if args.width is not None:
            options["width"] = args.width
        if args.module is not None:
            options["module"] = args.module
        document = Document()
        document.qr(args.data, **options)
    elif args.command == "barcode":
        document = Document()
        document.barcode(args.data, symbology=args.symbology)
    else:
        raise ValueError(f"Unknown command {args.command}.")
    if args.paper:
        document.paper = args.paper
    if args.no_cut:
        document.cut = "none"
    return document


def _page_list(value):
    if not value:
        return None
    pages = []
    for piece in value.replace(" ", ",").split(","):
        piece = piece.strip()
        if not piece:
            continue
        if not piece.isdigit():
            raise ValueError("ESC t indexes must be integers from 0 to 255.")
        pages.append(int(piece))
    if not pages:
        raise ValueError("codepage-test needs at least one ESC t index.")
    return pages


def _width(value):
    if value in ("full", "native"):
        return value
    if value.isdigit():
        return int(value)
    raise ValueError("Image width must be a number of dots, 'full', or 'native'.")
