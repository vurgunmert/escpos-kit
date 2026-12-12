import socket
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from escpos_kit.backends import CupsBackend, CupsUsbBackend, FileBackend, NetworkBackend, WindowsBackend, open_backend
from escpos_kit.config import Config


class BackendTest(unittest.TestCase):
    def test_network_sends_once(self):
        received = []
        server = socket.socket()
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        port = server.getsockname()[1]

        def accept():
            connection, _addr = server.accept()
            data = b""
            while True:
                chunk = connection.recv(4096)
                if not chunk:
                    break
                data += chunk
            received.append(data)
            connection.close()

        thread = threading.Thread(target=accept)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.close)
        NetworkBackend("127.0.0.1", port, timeout=2).write(b"\x1b@abc")
        thread.join(2)
        self.assertEqual(received, [b"\x1b@abc"])
        server.close()
        with self.assertRaises(RuntimeError):
            NetworkBackend("127.0.0.1", port, timeout=1).write(b"x")

    def test_file_backend_overwrites(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "job.bin"
            FileBackend(path).write(b"one")
            FileBackend(path).write(b"two")
            self.assertEqual(path.read_bytes(), b"two")

    def test_cups_raw_command(self):
        with patch("escpos_kit.backends.subprocess.run") as run:
            CupsBackend("POS-80", timeout=5).write(b"\x1b@")
            self.assertEqual(
                run.call_args.args[0],
                ["lp", "-d", "POS-80", "-o", "raw", "-t", "escpos-kit"],
            )
            self.assertEqual(run.call_args.kwargs["input"], b"\x1b@")
        with self.assertRaises(ValueError):
            CupsBackend(None, timeout=5).write(b"x")

    def test_usb_command_and_single_device(self):
        uri = "usb://Printer/POS-80?serial=TEST"
        with patch("escpos_kit.backends.subprocess.run") as run:
            run.side_effect = [SimpleNamespace(stdout=f"direct {uri}\n", returncode=0), None]
            CupsUsbBackend("Printer", "/POS-80", timeout=5).write(b"\x1b@Test")
            self.assertEqual(run.call_count, 2)
            self.assertEqual(
                run.call_args_list[0].args[0],
                ["/usr/sbin/lpinfo", "--include-schemes", "usb", "-v"],
            )
            self.assertEqual(
                run.call_args.args[0],
                ["/usr/libexec/cups/backend/usb", "1", "escpos-kit", "receipt", "1", ""],
            )
            self.assertEqual(run.call_args.kwargs["env"]["DEVICE_URI"], uri)
            self.assertEqual(run.call_args.kwargs["input"], b"\x1b@Test")
        for output in ("", "direct usb://Other/POS-80\n", f"direct {uri}\ndirect {uri}\n"):
            with self.subTest(output=output), patch("escpos_kit.backends.subprocess.run") as run:
                run.return_value.stdout = output
                with self.assertRaises(RuntimeError):
                    CupsUsbBackend("Printer", "POS-80", timeout=5).write(b"x")
                run.assert_called_once()
        with patch("escpos_kit.backends.subprocess.run") as run:
            run.side_effect = [
                SimpleNamespace(stdout=f"direct {uri}\n"),
                subprocess.TimeoutExpired("usb", 5),
            ]
            with self.assertRaises(subprocess.TimeoutExpired):
                CupsUsbBackend("Printer", "/POS-80", timeout=5).write(b"x")
            self.assertEqual(run.call_count, 2)

    def test_windows_raw_job_and_no_retry(self):
        spooler = Mock()
        spooler.GetDefaultPrinter.return_value = "Default"
        spooler.OpenPrinter.return_value = 42
        spooler.WritePrinter.return_value = 3
        WindowsBackend("Kitchen", spooler).write(b"abc")
        self.assertEqual(
            spooler.mock_calls,
            [
                call.OpenPrinter("Kitchen"),
                call.StartDocPrinter(42, 1, ("escpos-kit", None, "RAW")),
                call.StartPagePrinter(42),
                call.WritePrinter(42, b"abc"),
                call.EndPagePrinter(42),
                call.EndDocPrinter(42),
                call.ClosePrinter(42),
            ],
        )
        spooler.reset_mock()
        WindowsBackend(spooler=spooler).write(b"abc")
        spooler.GetDefaultPrinter.assert_called_once_with()
        spooler.OpenPrinter.assert_called_once_with("Default")

        spooler.reset_mock()
        spooler.WritePrinter.return_value = 2
        with self.assertRaises(RuntimeError):
            WindowsBackend(spooler=spooler).write(b"abc")
        self.assertEqual(spooler.WritePrinter.call_count, 1)
        spooler.AbortPrinter.assert_called_once_with(42)
        spooler.EndDocPrinter.assert_not_called()

    def test_open_backend_uses_config(self):
        backend = open_backend(Config(connection="network", host="192.0.2.10", port=9100))
        self.assertIsInstance(backend, NetworkBackend)
        self.assertEqual((backend.host, backend.port), ("192.0.2.10", 9100))


if __name__ == "__main__":
    unittest.main()
