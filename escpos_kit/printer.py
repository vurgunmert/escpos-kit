"""Send a document, image, QR code, or barcode to the configured printer."""

from escpos_kit.backends import open_backend
from escpos_kit.config import Config
from escpos_kit.encode import encode_document
from escpos_kit.preview import save_preview
from escpos_kit.template import Document, load_template


class Printer:
    """A configured printer. Each call encodes the whole job, then sends it once."""

    def __init__(self, config=None, spooler=None):
        self.config = config or Config()
        self._spooler = spooler

    def encode(self, document):
        return encode_document(document, self.config)

    def send(self, payload):
        open_backend(self.config, spooler=self._spooler).write(payload)
        return payload

    def print_document(self, document):
        return self.send(self.encode(document))

    def print_template(self, path):
        return self.print_document(load_template(path))

    def print_image(self, source, **options):
        document = Document()
        document.image(source, **options)
        return self.print_document(document)

    def print_qr(self, data, **options):
        document = Document()
        document.qr(data, **options)
        return self.print_document(document)

    def print_barcode(self, data, **options):
        document = Document()
        document.barcode(data, **options)
        return self.print_document(document)

    def preview(self, document, path, scale=1):
        return save_preview(document, path, self.config, scale=scale)
