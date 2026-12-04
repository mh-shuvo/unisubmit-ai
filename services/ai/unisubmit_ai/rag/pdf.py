"""Text from an uploaded PDF, page by page."""

from typing import Any

import fitz  # PyMuPDF


def extract_pdf_pages(data: bytes) -> list[dict[str, Any]]:
    """Pages that carry machine-readable text, numbered from 1 (blocking)."""
    doc = fitz.open(stream=data, filetype="pdf")
    pages = []

    try:
        for i, page in enumerate(doc):
            text = page.get_text("text").strip()
            if text:
                pages.append({"page": i + 1, "text": text})
    finally:
        doc.close()

    return pages
