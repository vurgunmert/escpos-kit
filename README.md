# escpos-kit

[Türkçe](README.tr.md)

Small toolkit for ESC/POS thermal receipt printers. It prints text templates, logos, QR codes, and barcodes, and it can draw the same job as a PNG when no printer is attached. The defaults target a Sunlux 80 mm receipt printer (576 dots wide, the POS-80 class). A 58 mm roll is a config change.

![Sample receipt](examples/previews/receipt.png)

The picture above is a preview, not a scan of paper. The gray dashed line is where the cutter runs; it is not printed.

## What it prints

- Text with alignment, bold, underline, white-on-black, Font A/B, and double width or height
- Item and price columns
- Separators, blank lines, and a cut
- PNG and JPEG pictures, as `ESC *` 24-dot bands on Sunlux (or `GS v 0` / `GS ( L` when configured), with Floyd–Steinberg dithering or a threshold
- QR codes and Code 128, Code 39, EAN-13, and EAN-8, drawn as images so a flaky native QR command is not required
- Native ESC/POS QR as an option
- A local visual designer (`escpos-kit designer`) that saves a JSON design the CLI can print

Turkish letters (ç ğ ı İ ö ş ü and the capitals) go out as IBM code page 857 after `FS .` and `ESC t`. Lines with `ş Ş ğ Ğ ı İ` are bitmaps unless a tested code page is selected. See [Turkish letters](#turkish-letters).

## Install

Python 3.10 or newer.

```sh
python -m venv .venv
source .venv/bin/activate
pip install -e .
```

On Windows, install the spooler extra too:

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[windows]"
```

Preview uses a monospace font that includes Turkish letters. Debian and Ubuntu: `sudo apt install fonts-dejavu-core`. macOS and Windows already ship Courier New or Consolas, which the preview will use.

## Try it without a printer

```sh
escpos-kit preview examples/receipt.yaml -o receipt.png
escpos-kit preview examples/logo-qr.yaml -o logo-qr.png
escpos-kit preview examples/full-showcase.yaml -o full-showcase.png
```

`--scale 2` (the default) draws two pixels per printer dot so the PNG is easy to read. `--scale 1` is one pixel per dot.

![Logo, QR, and barcode](examples/previews/logo-qr.png)

`examples/full-showcase.yaml` is one Örnek Kafe ticket that uses every layout feature: logo, both fonts, bold, underline, white-on-black, double width, double height, and the two together, three column styles of separator, wrapping item rows, a QR code, and a barcode. ![Full showcase](examples/previews/full-showcase.png)

```sh
escpos-kit print-text examples/full-showcase.yaml
```

## Configure the printer

Copy the example and edit it:

```sh
cp examples/escpos-kit.example.yaml escpos-kit.yaml
```

The program reads `./escpos-kit.yaml`, then `./escpos-kit.json`, then `~/.config/escpos-kit/config.yaml`. `escpos-kit.yaml` is gitignored, so a printer address stays on your machine.

```yaml
profile: sunlux-80
connection: usb   # usb, cups, windows, network, or file
paper: 80mm
codepage: cp857
codepage_number: 79
```

| `connection` | Where the bytes go |
| --- | --- |
| `usb` | macOS CUPS USB backend. A Sunlux POS-80 shows up as `usb://Printer/POS-80`. No print queue required. |
| `cups` | A CUPS queue on macOS or Linux: `lp -d NAME -o raw`. Set `printer_name`. |
| `windows` | One RAW spooler job via pywin32. Set `printer_name`, or leave it null to use the default printer. |
| `network` | Raw TCP, usually port 9100. Set `host`. |
| `file` | Write the ESC/POS bytes to `output`. |

`192.0.2.10` in the example is a documentation address ([RFC 5737](https://www.rfc-editor.org/rfc/rfc5737)), not a printer. Replace it.

Profiles:

| Profile | Paper | Dots | Font A columns | Code page |
| --- | --- | --- | --- | --- |
| `sunlux-80` | 80 mm | 576 | 42 | CP857, `ESC t 79` |
| `sunlux-58` | 58 mm | 384 | 32 | CP857, `ESC t 79` |
| `epson-80` | 80 mm | 576 | 48 | CP857, `ESC t 13` |

Font A on a 576-dot head is 12×24, so 48 columns fill the paper. The Sunlux default of 42 leaves a small right margin; set `columns: 48` to use the full line. Font B (9 dots wide) gets 4/3 as many columns (56 when Font A is 42).

A job is sent once. If it times out, look at the paper before printing again. A second send can produce a second receipt.

## Commands

```sh
escpos-kit print-text examples/receipt.yaml
escpos-kit print-text examples/full-showcase.yaml
escpos-kit print-design examples/designs/ornek-kafe.json --data examples/designs/order.json
escpos-kit designer
escpos-kit print-image examples/logo.png --dither threshold
escpos-kit qr "https://example.com/menu"
escpos-kit qr "https://example.com/menu" --native
escpos-kit barcode ORNEK001 --type code128
escpos-kit print-text examples/receipt.yaml --preview /tmp/receipt.png
escpos-kit codepage-test
```

`--config`, `--connection`, `--host`, `--port`, `--printer-name`, `--paper`, `--codepage`, `--codepage-number`, `--text-mode`, `--image-mode`, and `--column-spacing` override the file for one run. `--no-cut` leaves the paper uncut.

## Pictures

Logos, QR codes, and barcodes are the same 1-bit image. Three commands can carry it:

| `image_mode` | Command | When |
| --- | --- | --- |
| `column` | `ESC *` mode 33, in bands of 24 dots | Sunlux default. Each band is `1B 2A 21`, then a line feed. |
| `raster` | `GS v 0`, in bands of at most 255 rows | Epson, and Sunlux firmware that actually executes it. |
| `graphics` | `GS ( L` store, then print | Epson-style. The Sunlux manual does not list this command. |

On the Sunlux POS-80 used for the first hardware test, `GS v 0` was not executed. The bitmap bytes printed as CP857 characters (runs of `n`, `a`, `L`, blocks). The bytes were intact: a text receipt on the same connection, with the same `0x00` bytes inside `ESC` commands, printed correctly. `ESC *` is the other picture command in that printer's manual, so it is the default. Bands are 24 dots so one picture cannot overflow a small receive buffer.

`column_spacing` is the `ESC 3` value between bands. 24 abuts them when that value is in dots. Overlapping slices mean the feed is too short: try 30, then 43 (43 is 24 dots if `ESC 3` uses the manual's 1/360 inch unit). A white line between slices means the feed is too long: try 16.

## Template

YAML or JSON, same keys. A string line is plain text.

```yaml
lines:
  - text: "ÖRNEK KAFE"
    align: center      # left, center, right
    bold: true
    underline: true
    size: large        # normal, large, wide, tall
    font: a            # a or b
    invert: true       # white on black (GS B)
  - left: "Çay"
    right: "15 TL"
    bold: true
  - rule: "-"
  - rule:
      title: "Ödeme"
  - feed: 1
  - image: logo.png    # path relative to the template file
    width: 576         # dots, or full, or native
    dither: threshold  # floyd or threshold
  - qr: "https://example.com/menu"
    width: 260
    # native: true
  - barcode: "ORNEK001"
    type: code128      # code128, code39, ean13, ean8
```

`size: large` is double width and double height. `width` and `height` are each 1 to 8 when a named size is not enough. Item rows are padded so the price sits on the right; they are not centered. EAN-13 accepts 12 digits (the check digit is added) or 13 digits (the check digit is verified).

`invert: true` sends `GS B`. The printer ignores underline while that is on, and the preview does the same. A line taller than normal (`size: tall`, `size: large`, or `height` above 1) is preceded by `ESC J` and printed under `ESC 3`, because `GS !` does not increase the line pitch and the extra dots grow upward into the previous line. `ESC 2` restores the pitch afterwards. Turkish letters are one byte in CP857, so a double-width line simply fits half as many characters.

The same document as JSON:

```json
{"lines": [{"text": "ÖRNEK KAFE", "align": "center", "bold": true, "size": "large"}]}
```

In YAML, write `cut: "none"`. A bare `no` is a boolean, and the parser rejects it.

## Designer

`escpos-kit designer` starts a page at `http://127.0.0.1:8765/` and opens it in the browser. The page is served from this program. It does not load anything from the internet, and it does not need Node or a build step. `--listen 8765` changes the port. `--no-open` leaves the browser closed.

The paper is 576 dots on 80 mm and 384 on 58 mm. Add text, rows of columns, a repeating item row, pictures, a QR code, a barcode, separators, and blank lines. Those sit in a **flow** band and print as native text commands (pictures, QR, and barcodes still use the picture command). A flow line that contains ş Ş ğ Ğ ı İ is a bitmap instead, unless `text_mode` is `native`. **Free** bands are a dot canvas: drag a text, picture, QR, barcode, box, ellipse, or line, and resize it. A new QR is a square that fits on the paper. The band grows taller as you add or drag, and the bottom edge of the band can be dragged to add blank paper. Dragging stays inside the paper width. The page measures the canvas on screen, so a zoomed browser still moves elements by dots. A box that would hang off the paper is pulled back in, the element is marked, and the preview still draws. A free band is one bitmap sent with `ESC *`, the same path that already prints logos on the Sunlux. A receipt can mix the two: flow lines, then a boxed stamp, then more flow lines.

`{{table}}`, `{{total}}`, and `{{items}}` are placeholders. A block with `"type": "repeat", "over": "items"` is printed once per object in that list, so quantity, name, and price stay in columns while the name wraps. `skip_empty: true` drops a note line when the note is blank. The designer shows the print preview from the same renderer the CLI uses.

Save downloads a JSON file. Print sends it to the printer in `escpos-kit.yaml`.

```sh
escpos-kit print-design examples/designs/ornek-kafe.json --data examples/designs/order.json
```

`examples/designs/ornek-kafe.json` is the Örnek Kafe showcase: logo, styles, Turkish letters, item rows, QR, barcode, and a free-placement stamp at the bottom. Image paths in a design are relative to the design file. In the browser, an uploaded picture is stored inside the JSON.

The page opens in Turkish. The English button switches the labels.

## Library

```python
from escpos_kit import Config, Printer, load_template

config = Config.from_profile("sunlux-80", connection="network", host="192.0.2.10")
printer = Printer(config)
printer.print_template("examples/receipt.yaml")
printer.print_image("examples/logo.png", dither="threshold")
printer.print_qr("https://example.com/menu")

document = load_template("examples/receipt.yaml")
payload = printer.encode(document)          # bytes, nothing is sent
printer.preview(document, "receipt.png", scale=2)
```

You can also build a document in code:

```python
from escpos_kit import Document

document = Document()
document.text("ÖRNEK KAFE", align="center", bold=True, size="large")
document.columns("Çay", "15 TL")
document.qr("https://example.com/menu")
```

## Turkish letters

Text is encoded with Python's `cp857` codec. After `ESC @`, the job sends `FS .` (`1C 2E`) and then `ESC t n` (`1B 74 n`). `FS .` cancels Chinese/Kanji mode. On Sunlux and Xprinter clones that mode is often on, and while it is on the printer ignores `ESC t` and stays on CP437.

| | CP857 | How CP437 draws that byte |
| --- | --- | --- |
| ç ğ ı İ ö ş ü | `87 A7 8D 98 94 9F 81` | ç º ì ÿ ö ƒ ü |
| Ç Ğ Ö Ş Ü | `80 A6 99 9E 9A` | Ç ª Ö ₧ Ü |

ç ö ü and their capitals use the same bytes in CP437 and CP857, so those letters look right even when the page did not change. `ş` (`9F`) drawn as `ƒ`, `İ` (`98`) drawn as `ÿ`, and `ğ` (`A7`) drawn as `º` means the printer is still on CP437. `Çiğ` is `80 69 A7`. It is not the ASCII word `Cig`.

The production print bridge did not select a code page. It folded Turkish to ASCII (`İstanbul` became `Istanbul`, `Çiğ` became `Cig`) and sent those bytes to the default face. That is why those receipts looked readable. This program keeps the letters. It does not fold them.

`text_mode` decides what happens to a line:

- `auto` (the default). A line that contains `ş Ş ğ Ğ ı İ` is drawn with a monospace font and sent as a bitmap on the same `ESC *` path as logos. Other lines stay native text. Turkish prints even when no code page works.
- `native`. Every line is code-page bytes. Use this after `codepage-test` finds an index that draws `şŞğĞıİ` correctly.
- `raster`. Every text line is a bitmap.

```yaml
text_mode: auto
codepage: cp857
codepage_number: 13
```

Find the index with one slip. The number and `857` or `1254` are ASCII, so they stay readable. `857` lines are CP857 bytes. `1254` lines are Windows-1254 bytes.

```sh
escpos-kit codepage-test
```

Set `codepage_number` to the `n` whose sample looks right. If that line says `1254`, also set `codepage: cp1254`. Then set `text_mode: native` if you want those letters as printer text instead of bitmaps. `--pages 13,34,79` prints only those indexes.

The Turkish lira sign is not in CP857, CP1254, or ISO-8859-9, so `₺` is sent as `TL`. Any other character the code page cannot hold aborts the job before a single byte is sent.

Known indexes, which the slip covers:

- **Epson TM:** PC857 is **13**. WPC1254 is **34**.
- **Some installer charts:** PC857 as **79**. The tested Sunlux ignored 79 and stayed on CP437.
- **Another chart's WPC1254:** **48**. The slip sends CP1254 bytes for 16, 33, 34, 35, 47, 48, and 49.

To read the index from the printer: switch it off, hold FEED, switch it on, and release FEED when the self-test starts. Use the number printed next to PC857, WPC1254, or Turkish.

## On a Sunlux printer

Preview the sample first (`escpos-kit preview …`). Then print one copy and read the paper before printing another.

### macOS, USB

This is the path that already drives a Sunlux POS-80: the CUPS USB backend, not a PDF queue.

1. Connect the printer and turn it on.
2. `lpinfo --include-schemes usb -v` should show one `direct usb://Printer/POS-80…` line. Several matches are refused, so unplug the extra printer.
3. In `escpos-kit.yaml` set `connection: usb`, `usb_host: Printer`, `usb_path: /POS-80`.
4. `escpos-kit print-text examples/receipt.yaml`
5. Check ç ğ ı İ ö ş ü, bold, the large title, the cut, then `escpos-kit print-image examples/logo.png` and `escpos-kit qr "https://example.com/menu"`.

If the printer is already a CUPS queue, `connection: cups` and `printer_name` work too (`lp -o raw`).

### Windows

1. Install a queue that accepts raw ESC/POS. A PDF or office driver will not print these bytes.
2. `pip install pywin32`
3. List queues:

   ```powershell
   py -c "import win32print; print([p[2] for p in win32print.EnumPrinters(2)])"
   ```

4. Set `connection: windows` and `printer_name` to that name (null uses the default printer). In JSON or YAML, backslashes in a name are escaped.
5. Print the sample receipt and check the paper.

### Network

Set `connection: network`, `host` to the printer, and `port: 9100`. Many Sunlux units listen on 9100. The example host is not a real printer.

### 58 mm

`profile: sunlux-58`, or `paper: 58mm`. That is 384 dots and 32 Font A columns.

## Tests

```sh
python -m unittest discover -s tests -v
```

GitHub Actions runs this on Python 3.11 and 3.12. The tests check ESC/POS bytes, templates, raster packing, QR and barcodes, the PNG preview, and the backends with a fake Windows spooler and a local TCP socket. They do not talk to a printer.

## License

[MIT](LICENSE).
