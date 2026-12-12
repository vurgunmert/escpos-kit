"""Printer connections.

A job is sent once. If it fails or times out, it is not retried: the printer
may already have printed, and a second attempt would make a second receipt.
"""

import os
import socket
import subprocess
from pathlib import Path
from urllib.parse import urlsplit


class NetworkBackend:
    """Raw TCP, usually port 9100."""

    def __init__(self, host, port, timeout):
        self.host = host
        self.port = port
        self.timeout = timeout

    def write(self, payload):
        try:
            with socket.create_connection((self.host, self.port), timeout=self.timeout) as sock:
                sock.sendall(payload)
                try:
                    sock.shutdown(socket.SHUT_WR)
                except OSError:
                    pass
        except OSError as error:
            raise RuntimeError(
                f"Could not send to {self.host}:{self.port}. "
                "The job was not retried; check the paper before printing again."
            ) from error


class FileBackend:
    """Write the ESC/POS bytes to a file instead of a printer."""

    def __init__(self, output):
        if not output:
            raise ValueError("connection file requires output: a path for the ESC/POS bytes.")
        self.output = Path(output)

    def write(self, payload):
        self.output.write_bytes(payload)


class CupsBackend:
    """Send a raw job through a CUPS queue (``lp -o raw``)."""

    def __init__(self, printer_name, timeout):
        if not printer_name:
            raise ValueError("connection cups requires printer_name, the CUPS queue name.")
        self.printer_name = printer_name
        self.timeout = timeout

    def write(self, payload):
        try:
            subprocess.run(
                ["lp", "-d", self.printer_name, "-o", "raw", "-t", "escpos-kit"],
                input=payload,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=self.timeout,
                check=True,
            )
        except FileNotFoundError as error:
            raise RuntimeError("The lp command was not found. Install CUPS.") from error
        except subprocess.CalledProcessError as error:
            detail = (error.stderr or b"").decode("utf-8", "replace").strip()
            message = f"CUPS rejected the raw job for {self.printer_name!r}."
            if detail:
                message = f"{message} {detail}"
            raise RuntimeError(
                message + " The job was not retried; check the paper before printing again."
            ) from error


class CupsUsbBackend:
    """macOS CUPS USB backend, the path used for a Sunlux POS-80.

    CUPS lists the printer as ``usb://Printer/POS-80``. The job is handed
    straight to ``/usr/libexec/cups/backend/usb`` so it does not need a queue.
    """

    def __init__(self, usb_host, usb_path, timeout):
        self.usb_host = usb_host
        self.usb_path = usb_path if usb_path.startswith("/") else f"/{usb_path}"
        self.timeout = timeout

    def write(self, payload):
        try:
            devices = subprocess.run(
                ["/usr/sbin/lpinfo", "--include-schemes", "usb", "-v"],
                capture_output=True,
                text=True,
                timeout=self.timeout + 5,
                check=True,
            )
        except FileNotFoundError as error:
            raise RuntimeError(
                "The macOS CUPS USB backend was not found. "
                "On Linux use connection: cups or connection: network."
            ) from error
        uris = []
        for line in devices.stdout.splitlines():
            parts = line.split(maxsplit=1)
            if len(parts) != 2 or parts[0] != "direct":
                continue
            uri = urlsplit(parts[1])
            host = uri.hostname or ""
            if uri.scheme == "usb" and host == self.usb_host.lower() and uri.path == self.usb_path:
                uris.append(parts[1])
        if len(uris) != 1:
            raise RuntimeError(
                f"Expected one USB printer at usb://{self.usb_host}{self.usb_path}, found {len(uris)}. "
                "Check the cable and `lpinfo -v`, or set usb_host and usb_path."
            )
        env = os.environ.copy()
        env["DEVICE_URI"] = uris[0]
        subprocess.run(
            ["/usr/libexec/cups/backend/usb", "1", "escpos-kit", "receipt", "1", ""],
            input=payload,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            env=env,
            timeout=self.timeout,
            check=True,
        )


class WindowsBackend:
    """One RAW spooler job via ``win32print``. ``spooler`` is injectable for tests."""

    def __init__(self, printer_name=None, spooler=None):
        self.printer_name = printer_name
        self._spooler = spooler

    def write(self, payload):
        spooler = self._module()
        handle = None
        started = False
        try:
            name = self.printer_name or spooler.GetDefaultPrinter()
            handle = spooler.OpenPrinter(name)
            spooler.StartDocPrinter(handle, 1, ("escpos-kit", None, "RAW"))
            started = True
            spooler.StartPagePrinter(handle)
            written = spooler.WritePrinter(handle, payload)
            if written != len(payload):
                raise RuntimeError(
                    "The printer accepted only part of the job. "
                    "It was not retried; check the paper before printing again."
                )
            spooler.EndPagePrinter(handle)
            spooler.EndDocPrinter(handle)
            started = False
        except Exception as error:
            if started:
                try:
                    spooler.AbortPrinter(handle)
                except Exception as abort_error:
                    raise RuntimeError(
                        "Printing failed and the Windows job could not be cancelled. "
                        "Check the paper before printing again."
                    ) from abort_error
            if isinstance(error, RuntimeError):
                raise
            raise RuntimeError(
                "Windows printing failed. The job was not retried; check the paper before printing again."
            ) from error
        finally:
            if handle is not None:
                try:
                    spooler.ClosePrinter(handle)
                except Exception as error:
                    raise RuntimeError(
                        "The Windows printer handle could not be closed. "
                        "Check the paper before printing again."
                    ) from error

    def _module(self):
        if self._spooler is not None:
            return self._spooler
        try:
            import win32print
        except ImportError as error:
            raise RuntimeError("Windows printing needs pywin32. Install it with: pip install pywin32") from error
        return win32print


def open_backend(config, spooler=None):
    """The backend selected by ``config.connection``."""
    kind = config.connection
    if kind == "network":
        return NetworkBackend(config.host, config.port, config.timeout)
    if kind == "file":
        return FileBackend(config.output)
    if kind == "cups":
        return CupsBackend(config.printer_name, config.timeout)
    if kind == "usb":
        return CupsUsbBackend(config.usb_host, config.usb_path, config.timeout)
    if kind == "windows":
        return WindowsBackend(config.printer_name, spooler=spooler)
    raise ValueError(f"Unknown connection {kind!r}.")
