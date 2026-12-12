"""Serve the receipt designer on localhost.

The page, its script, and the preview are all on this machine. Nothing is
fetched from the network. Preview and print both compile the design with
the same function the command line uses, then the existing preview or the
configured printer does the rest.
"""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse

from escpos_kit.config import Config
from escpos_kit.design import compile_design, load_data, load_design
from escpos_kit.preview import render_preview
from escpos_kit.printer import Printer

STATIC = Path(__file__).resolve().parent / "static"
MAX_BODY = 8_000_000


def find_sample():
    """The Örnek Kafe design shipped with the repo, if this process can see it."""
    candidates = [
        Path.cwd() / "examples" / "designs" / "ornek-kafe.json",
        Path(__file__).resolve().parents[2] / "examples" / "designs" / "ornek-kafe.json",
    ]
    for directory in [Path.cwd(), *list(Path.cwd().parents)[:5]]:
        candidates.append(directory / "examples" / "designs" / "ornek-kafe.json")
    for path in candidates:
        if path.is_file():
            return path
    return None


class DesignerServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, host="127.0.0.1", port=8765, config=None):
        super().__init__((host, port), DesignerHandler)
        self.config = config or Config()
        self.sample = find_sample()


class DesignerHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            self._file(STATIC / "index.html", "text/html; charset=utf-8")
            return
        if path == "/static/designer.css":
            self._file(STATIC / "designer.css", "text/css; charset=utf-8")
            return
        if path == "/static/designer.js":
            self._file(STATIC / "designer.js", "text/javascript; charset=utf-8")
            return
        if path == "/api/sample":
            self._sample()
            return
        if path == "/api/config":
            config = self.server.config
            self._json({"paper": config.paper, "connection": config.connection, "profile": config.profile})
            return
        self._json({"error": "Not found."}, 404)

    def do_POST(self):
        path = urlparse(self.path).path
        if path not in ("/api/preview", "/api/print"):
            self._json({"error": "Not found."}, 404)
            return
        try:
            body = self._body()
            design = body["design"]
            data = body.get("data")
            if data == "":
                data = None
            base, roots = self._roots(body.get("source"))
            warnings = []
            document = compile_design(design, self.server.config, data, base, roots, warnings)
        except (KeyError, TypeError, ValueError, json.JSONDecodeError, OSError) as error:
            self._json({"error": str(error)}, 400)
            return
        if path == "/api/preview":
            try:
                image = render_preview(document, self.server.config, scale=2)
            except (ValueError, OSError, RuntimeError) as error:
                self._json({"error": str(error)}, 400)
                return
            buffer = BytesIO()
            image.save(buffer, format="PNG")
            payload = buffer.getvalue()
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(payload)))
            if warnings:
                note = " | ".join(warnings).encode("ascii", "replace").decode("ascii")
                self.send_header("X-Escpos-Warnings", note[:700])
            self.end_headers()
            self.wfile.write(payload)
            return
        try:
            sent = Printer(self.server.config).print_document(document)
        except (ValueError, OSError, RuntimeError) as error:
            self._json({"error": str(error)}, 400)
            return
        self._json({"ok": True, "bytes": len(sent), "connection": self.server.config.connection})

    def _roots(self, source):
        sample = self.server.sample
        examples = sample.parent.parent if sample is not None else None
        if source == "sample" and sample is not None:
            return sample.parent, [examples]
        roots = [Path.cwd()]
        if examples is not None:
            roots.append(examples)
        return Path.cwd(), roots

    def _sample(self):
        sample = self.server.sample
        if sample is None:
            self._json({"error": "Sample design was not found next to the program. Open a design file instead."}, 404)
            return
        data_path = sample.with_name("order.json")
        self._json(
            {
                "design": load_design(sample),
                "data": load_data(data_path) if data_path.is_file() else {},
            }
        )

    def _body(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length < 0 or length > MAX_BODY:
            raise ValueError("Request is too large.")
        raw = self.rfile.read(length)
        body = json.loads(raw.decode("utf-8"))
        if not isinstance(body, dict):
            raise ValueError("Request must be a JSON object.")
        return body

    def _file(self, path, content_type):
        if not path.is_file():
            self._json({"error": "The designer files are missing."}, 500)
            return
        payload = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def _json(self, payload, status=200):
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


def serve(port=8765, config=None, open_browser=True):
    """Run the designer until interrupted. Returns the server after it stops."""
    server = DesignerServer(port=port, config=config)
    host, actual = server.server_address
    url = f"http://{host}:{actual}/"
    print(f"Designer at {url}")
    print("Leave this running. The page talks only to this computer.")
    if open_browser:
        import webbrowser

        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return server
