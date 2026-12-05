"""Tests for real PDF (PyMuPDF), DOCX (python-docx), TXT extraction, and heading-aware chunking."""

from __future__ import annotations

import io

import pymupdf
from docx import Document as DocxDocument

from services.document_extraction_service import DocumentExtractionService
from services.text_chunking_service import TextChunkingService


def test_pdf_extraction_and_page_preservation() -> None:
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text((72, 72), "1. Architecture Decision\nWe adopted PgBouncer on port 6543.")
    p2 = doc.new_page()
    p2.insert_text((72, 72), "2. Verification\np99 latency dropped to 11ms.")
    pdf_bytes = doc.tobytes()
    doc.close()

    extracted = DocumentExtractionService().extract("architecture.pdf", pdf_bytes)
    assert extracted.page_count == 2
    assert len(extracted.pages) == 2
    assert "PgBouncer" in extracted.pages[0].text
    assert extracted.pages[1].page_number == 2

    chunks = TextChunkingService().chunk_document(extracted, chunk_size=200, chunk_overlap=40)
    assert len(chunks) >= 2
    assert chunks[0].page_number == 1
    assert chunks[-1].page_number == 2


def test_docx_extraction_preserves_headings_and_tables() -> None:
    doc = DocxDocument()
    doc.add_heading("Database Pool Settings", level=1)
    doc.add_paragraph("Set prepare_threshold=None in psycopg3.")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Parameter"
    table.cell(0, 1).text = "Value"
    table.cell(1, 0).text = "pool_size"
    table.cell(1, 1).text = "5"
    buf = io.BytesIO()
    doc.save(buf)

    extracted = DocumentExtractionService().extract("runbook.docx", buf.getvalue())
    assert "Database Pool Settings" in extracted.full_text
    assert "prepare_threshold=None" in extracted.full_text
    assert "pool_size | 5" in extracted.full_text
