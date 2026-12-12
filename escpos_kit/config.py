"""Printer configuration.

Profiles capture paper size and the code page that matches a printer family.
Explicit keys in the config file always win over the profile.
"""

import json
from dataclasses import dataclass, fields
from pathlib import Path

import yaml

PAPER = {
    "80mm": {"width_dots": 576, "columns": 42},
    "58mm": {"width_dots": 384, "columns": 32},
}

# Sunlux RP8020 (POS-80, 576 dots) does not list PC857 in its published
# command table. Turkish installer charts select that table with ESC t 79.
# Epson TM printers select PC857 with ESC t 13. Both use the same byte values.
PROFILES = {
    "sunlux-80": {
        "paper": "80mm",
        "codepage": "cp857",
        "codepage_number": 79,
        "image_mode": "column",
        "usb_host": "Printer",
        "usb_path": "/POS-80",
    },
    "sunlux-58": {
        "paper": "58mm",
        "codepage": "cp857",
        "codepage_number": 79,
        "image_mode": "column",
        "usb_host": "Printer",
        "usb_path": "/POS-80",
    },
    "epson-80": {
        "paper": "80mm",
        "columns": 48,
        "codepage": "cp857",
        "codepage_number": 13,
        "image_mode": "raster",
    },
}

CONNECTIONS = ("usb", "cups", "windows", "network", "file")
CUTS = ("partial", "full", "none")
DITHERS = ("floyd", "threshold")
IMAGE_MODES = ("column", "raster", "graphics")
TEXT_MODES = ("auto", "native", "raster")

_KEYS = {
    "profile",
    "connection",
    "printer_name",
    "host",
    "port",
    "timeout",
    "usb_host",
    "usb_path",
    "output",
    "paper",
    "width_dots",
    "columns",
    "codepage",
    "codepage_number",
    "dither",
    "threshold",
    "image_mode",
    "text_mode",
    "column_spacing",
    "feed",
    "cut",
}


def _as_int(value, name):
    if type(value) is not int:
        raise ValueError(f"{name} must be an integer.")
    return value


@dataclass
class Config:
    """How to reach the printer and how wide the paper is."""

    connection: str = "usb"
    profile: str = "sunlux-80"
    printer_name: str | None = None
    host: str = "192.0.2.10"
    port: int = 9100
    timeout: float = 20
    usb_host: str = "Printer"
    usb_path: str = "/POS-80"
    output: str | None = None
    paper: str = "80mm"
    width_dots: int | None = None
    columns: int | None = None
    codepage: str = "cp857"
    codepage_number: int = 79
    dither: str = "floyd"
    threshold: int = 128
    # column: ESC * 24-dot bands. This Sunlux printed GS v 0 as text.
    image_mode: str = "column"
    # auto: a line with ş Ş ğ Ğ ı İ is a bitmap, so those letters print
    # even when ESC t is ignored. native: code-page bytes only.
    # raster: every text line is a bitmap.
    text_mode: str = "auto"
    column_spacing: int = 24
    feed: int = 4
    cut: str = "partial"

    def __post_init__(self):
        self._validate()

    @classmethod
    def from_profile(cls, name, **overrides):
        data = _profile_values(name)
        data.update(overrides)
        data["profile"] = name
        return cls(**data)

    def paper_width(self):
        if self.width_dots is not None:
            return self.width_dots
        return PAPER[self.paper]["width_dots"]

    def text_columns(self):
        if self.columns is not None:
            return self.columns
        return PAPER[self.paper]["columns"]

    def columns_for(self, font, width_scale):
        """Character cells for a font and a horizontal size multiplier.

        Font B is the 9-dot face. Its column count is 4/3 of Font A, which
        is 56 columns when Font A is the 42-column Sunlux default.
        """
        if font not in ("a", "b"):
            raise ValueError("Font must be 'a' or 'b'.")
        if type(width_scale) is not int or not 1 <= width_scale <= 8:
            raise ValueError("Character width must be from 1 to 8.")
        base = self.text_columns()
        if font == "b":
            base = base * 4 // 3
        return max(1, base // width_scale)

    def _validate(self):
        if self.profile not in PROFILES:
            names = ", ".join(sorted(PROFILES))
            raise ValueError(f"Unknown profile {self.profile!r}. Use one of: {names}.")
        if self.connection not in CONNECTIONS:
            raise ValueError(f"Unknown connection {self.connection!r}. Use: {', '.join(CONNECTIONS)}.")
        if self.paper not in PAPER:
            raise ValueError("Paper must be '80mm' or '58mm'.")
        if self.width_dots is not None:
            width = _as_int(self.width_dots, "width_dots")
            if not 64 <= width <= 2048 or width % 8 != 0:
                raise ValueError("width_dots must be a multiple of 8, from 64 to 2048.")
        if self.columns is not None:
            columns = _as_int(self.columns, "columns")
            if not 8 <= columns <= 96:
                raise ValueError("columns must be from 8 to 96.")
        if not isinstance(self.codepage, str) or not self.codepage:
            raise ValueError("codepage must be a Python codec name, such as cp857.")
        try:
            "A".encode(self.codepage)
        except LookupError as error:
            raise ValueError(f"Unknown code page {self.codepage!r}.") from error
        number = _as_int(self.codepage_number, "codepage_number")
        if not 0 <= number <= 255:
            raise ValueError("codepage_number must be from 0 to 255.")
        if self.dither not in DITHERS:
            raise ValueError("dither must be 'floyd' or 'threshold'.")
        threshold = _as_int(self.threshold, "threshold")
        if not 0 <= threshold <= 255:
            raise ValueError("threshold must be from 0 to 255.")
        if self.image_mode not in IMAGE_MODES:
            raise ValueError("image_mode must be 'column', 'raster', or 'graphics'.")
        if self.text_mode == "image":
            self.text_mode = "raster"
        if self.text_mode not in TEXT_MODES:
            raise ValueError("text_mode must be 'auto', 'native', or 'raster'.")
        spacing = _as_int(self.column_spacing, "column_spacing")
        if not 1 <= spacing <= 255:
            raise ValueError("column_spacing must be from 1 to 255.")
        feed = _as_int(self.feed, "feed")
        if not 0 <= feed <= 20:
            raise ValueError("feed must be from 0 to 20.")
        if self.cut not in CUTS:
            raise ValueError("cut must be 'partial', 'full', or 'none'.")
        port = _as_int(self.port, "port")
        if not 1 <= port <= 65535:
            raise ValueError("port must be from 1 to 65535.")
        if isinstance(self.timeout, bool) or not isinstance(self.timeout, (int, float)):
            raise ValueError("timeout must be a number of seconds.")
        if not 0 < float(self.timeout) <= 120:
            raise ValueError("timeout must be from 1 to 120 seconds.")
        self.timeout = float(self.timeout)
        _text(self.host, "host")
        _text(self.usb_host, "usb_host")
        _text(self.usb_path, "usb_path")
        _optional_text(self.printer_name, "printer_name")
        _optional_text(self.output, "output")


def _text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string.")


def _optional_text(value, name):
    if value is not None and (not isinstance(value, str) or not value.strip()):
        raise ValueError(f"{name} must be a non-empty string, or null.")


def _profile_values(name):
    if name not in PROFILES:
        names = ", ".join(sorted(PROFILES))
        raise ValueError(f"Unknown profile {name!r}. Use one of: {names}.")
    return dict(PROFILES[name])


def config_from_mapping(data):
    """Build a :class:`Config` from a dict loaded out of YAML or JSON."""
    if not isinstance(data, dict):
        raise ValueError("Configuration must be a mapping.")
    unknown = sorted(set(data) - _KEYS)
    if unknown:
        raise ValueError(f"Unknown configuration keys: {', '.join(unknown)}.")
    profile = data.get("profile", "sunlux-80")
    merged = _profile_values(profile)
    for key, value in data.items():
        if key != "profile":
            merged[key] = value
    merged["profile"] = profile
    known = {item.name for item in fields(Config)}
    return Config(**{key: value for key, value in merged.items() if key in known})


def load_mapping(path):
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    try:
        if path.suffix.lower() == ".json":
            data = json.loads(text)
        else:
            data = yaml.safe_load(text)
    except (json.JSONDecodeError, yaml.YAMLError) as error:
        raise ValueError(f"Could not parse {path.name}: {error}") from error
    if data is None:
        data = {}
    return data


def default_config_path(directory=None):
    """The first config file in the working directory or the user config dir."""
    directory = Path.cwd() if directory is None else Path(directory)
    names = ("escpos-kit.yaml", "escpos-kit.yml", "escpos-kit.json")
    candidates = [directory / name for name in names]
    home = Path.home() / ".config" / "escpos-kit"
    candidates.extend(home / name for name in ("config.yaml", "config.yml", "config.json"))
    for path in candidates:
        if path.is_file():
            return path
    return None


def load_config(path=None):
    """Load ``path``, or the default file, or the built-in Sunlux profile."""
    if path is None:
        path = default_config_path()
    if path is None:
        return Config()
    return config_from_mapping(load_mapping(path))
