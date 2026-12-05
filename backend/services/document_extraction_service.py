"""Document text extraction for PDF (PyMuPDF + OCR fallback), DOCX, and TXT/MD."""

from __future__ import annotations

import csv
import io
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf
from docx import Document as DocxDocument

from utilities.text_cleaning import clean_extracted_text

logger = logging.getLogger(__name__)


@dataclass
class ExtractedPage:
    page_number: int | None
    text: str
    used_ocr: bool = False


@dataclass
class ExtractedDocument:
    filename: str
    full_text: str
    pages: list[ExtractedPage] = field(default_factory=list)
    page_count: int = 1
    ocr_pages: int = 0


class DocumentExtractionService:
    """Extracts structured, page-attributed text from PDF, DOCX, and plain-text documents."""

    def extract(self, filename: str, payload: bytes) -> ExtractedDocument:
        ext = Path(filename).suffix.lower()
        if ext == ".pdf":
            return self._extract_pdf(filename, payload)
        if ext == ".docx":
            return self._extract_docx(filename, payload)
        if ext in {".txt", ".md"}:
            return self._extract_text(filename, payload)
        if ext == ".csv":
            return self._extract_csv(filename, payload)
        if ext == ".json":
            return self._extract_json(filename, payload)
        raise ValueError(f"Unsupported file extension for extraction: {ext}")

    def _extract_pdf(self, filename: str, payload: bytes) -> ExtractedDocument:
        pages: list[ExtractedPage] = []
        ocr_pages = 0

        with pymupdf.open(stream=payload, filetype="pdf") as doc:
            total_pages = len(doc)
            for idx, page in enumerate(doc, start=1):
                raw = page.get_text("text") or ""
                cleaned = clean_extracted_text(raw)
                used_ocr = False

                if len(cleaned) < 25:
                    ocr_text = self._ocr_pdf_page(page)
                    if ocr_text:
                        cleaned = clean_extracted_text(ocr_text)
                        used_ocr = True
                        ocr_pages += 1

                if cleaned:
                    pages.append(ExtractedPage(page_number=idx, text=cleaned, used_ocr=used_ocr))

        full_text = "\n\n".join(p.text for p in pages)
        return ExtractedDocument(
            filename=filename,
            full_text=full_text,
            pages=pages,
            page_count=max(1, total_pages),
            ocr_pages=ocr_pages,
        )

    def _ocr_pdf_page(self, page: pymupdf.Page) -> str:
        """Attempt OCR on scanned PDF pages using Tesseract if installed."""
        try:
            import pytesseract
            from PIL import Image

            pix = page.get_pixmap(dpi=200)
            img = Image.open(io.BytesIO(pix.tobytes("png")))
            return pytesseract.image_to_string(img) or ""
        except Exception as exc:
            logger.debug("OCR fallback unavailable or skipped on page: %s", type(exc).__name__)
            return ""

    def _extract_docx(self, filename: str, payload: bytes) -> ExtractedDocument:
        doc = DocxDocument(io.BytesIO(payload))
        parts: list[str] = []

        for para in doc.paragraphs:
            text = para.text.strip()
            if not text:
                continue
            style_name = (getattr(para.style, "name", "") or "").lower()
            if "heading" in style_name:
                parts.append(f"## {text}")
            else:
                parts.append(text)

        for table in doc.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells if c.text and c.text.strip()]
                if cells:
                    parts.append(" | ".join(cells))

        full_text = clean_extracted_text("\n\n".join(parts))
        pages = [ExtractedPage(page_number=1, text=full_text)] if full_text else []
        return ExtractedDocument(
            filename=filename,
            full_text=full_text,
            pages=pages,
            page_count=1,
            ocr_pages=0,
        )

    def _extract_text(self, filename: str, payload: bytes) -> ExtractedDocument:
        decoded = payload.decode("utf-8", errors="replace")
        cleaned = clean_extracted_text(decoded)
        pages = [ExtractedPage(page_number=1, text=cleaned)] if cleaned else []
        return ExtractedDocument(
            filename=filename,
            full_text=cleaned,
            pages=pages,
            page_count=1,
            ocr_pages=0,
        )

    def _extract_csv(self, filename: str, payload: bytes) -> ExtractedDocument:
        decoded = payload.decode("utf-8", errors="replace")
        rows = list(csv.reader(io.StringIO(decoded)))
        lines = [" | ".join(cell.strip() for cell in row if cell.strip()) for row in rows]
        cleaned = clean_extracted_text("\n".join(line for line in lines if line))
        pages = [ExtractedPage(page_number=1, text=cleaned)] if cleaned else []
        return ExtractedDocument(
            filename=filename,
            full_text=cleaned,
            pages=pages,
            page_count=1,
            ocr_pages=0,
        )

    def _extract_json(self, filename: str, payload: bytes) -> ExtractedDocument:
        decoded = payload.decode("utf-8", errors="replace")
        try:
            parsed = json.loads(decoded)
            formatted = json.dumps(parsed, indent=2, ensure_ascii=False)
        except Exception:
            formatted = decoded
        cleaned = clean_extracted_text(formatted)
        pages = [ExtractedPage(page_number=1, text=cleaned)] if cleaned else []
        return ExtractedDocument(
            filename=filename,
            full_text=cleaned,
            pages=pages,
            page_count=1,
            ocr_pages=0,
        )
