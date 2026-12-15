"""PDF -> text for bills uploaded through the API (and, under Version O, provided PDF bills).

The extractor itself only takes text (contracts/interfaces.md §3).
"""

from __future__ import annotations

import io


class PdfTextError(ValueError):
    """The bytes are not a readable PDF, or the PDF has no extractable text (e.g. a scanned image)."""


def pdf_to_text(pdf_bytes: bytes) -> str:
    """Text of every page, pages separated by a blank line. Raises PdfTextError if unreadable or empty."""
    import pdfplumber  # imported lazily: only needed for PDFs

    if not pdf_bytes or not pdf_bytes.lstrip().startswith(b"%PDF"):
        raise PdfTextError("not a PDF file")
    try:
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            pages = [(page.extract_text() or "").strip() for page in pdf.pages]
    except Exception as exc:  # pdfminer raises many types for broken files
        raise PdfTextError(f"could not read the PDF: {type(exc).__name__}") from exc
    text = "\n\n".join(p for p in pages if p)
    if not text.strip():
        raise PdfTextError("the PDF has no text layer (scanned image?)")
    return text
