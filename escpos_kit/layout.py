"""Line wrapping and column layout shared by the encoder and the preview."""

import textwrap

MAX_TEXT = 4000

# U+20BA TURKISH LIRA SIGN is not in CP857, CP1254, or ISO-8859-9.
_REPLACEMENTS = {"₺": "TL"}


def sanitize(text, *, limit=MAX_TEXT):
    """Return text that is safe to encode and safe to place in a receipt.

    Control characters other than newlines become spaces, so a template
    cannot inject ESC/POS commands. The lira sign is written as ``TL``.
    """
    if not isinstance(text, str):
        raise ValueError("Text must be a string.")
    if len(text) > limit:
        raise ValueError(f"Text is longer than {limit} characters.")
    for source, target in _REPLACEMENTS.items():
        text = text.replace(source, target)
    text = text.replace("\t", "    ")
    cleaned = []
    for char in text:
        code = ord(char)
        if char == "\n":
            cleaned.append(char)
        elif code < 32 or code == 127:
            cleaned.append(" ")
        else:
            cleaned.append(char)
    return "".join(cleaned)


def encode_text(text, codepage):
    """Encode sanitized receipt text in the printer code page."""
    try:
        return text.encode(codepage)
    except UnicodeEncodeError as error:
        character = error.object[error.start:error.end]
        raise ValueError(
            f"Character {character!r} is not in code page {codepage}. "
            "Turkish letters print with cp857 (or cp1254). The lira sign is sent as TL."
        ) from error


def wrap_lines(text, width):
    """Wrap ``text`` to ``width`` columns. An empty input is one blank line."""
    if width < 1:
        raise ValueError("Column width must be at least 1.")
    rows = []
    for paragraph in text.split("\n"):
        wrapped = textwrap.wrap(
            paragraph,
            width=width,
            replace_whitespace=False,
            drop_whitespace=False,
            break_long_words=True,
            break_on_hyphens=False,
        )
        rows.extend(wrapped or [""])
    return rows


def pair_rows(left, right, width):
    """Lay out an item and a price on one row, wrapping the item if needed.

    The price stays on the right of the last row. When it does not fit
    beside the last fragment of the item, it moves to its own row.
    """
    if width < 1:
        raise ValueError("Column width must be at least 1.")
    left = sanitize(left).replace("\n", " ").strip()
    right = sanitize(right).replace("\n", " ").strip()
    if len(right) > width:
        right = right[-width:]
    gap = 1 if left and right else 0
    if len(left) + len(right) + gap <= width:
        pad = width - len(left) - len(right)
        return [left + (" " * pad) + right]
    rows = wrap_lines(left, width) or [""]
    if len(rows[-1]) + len(right) + 1 <= width:
        pad = width - len(rows[-1]) - len(right)
        rows[-1] = rows[-1] + (" " * pad) + right
    else:
        rows.append(right.rjust(width))
    return rows


def rule_row(char, title, width):
    """A full-width separator, optionally with a centered title."""
    if not isinstance(char, str) or len(char) != 1:
        raise ValueError("A rule character must be a single character.")
    if width < 1:
        raise ValueError("Column width must be at least 1.")
    title = sanitize(title).replace("\n", " ").strip()
    if not title:
        return char * width
    label = f" {title} "
    if len(label) >= width:
        return label[:width]
    return label.center(width, char)
