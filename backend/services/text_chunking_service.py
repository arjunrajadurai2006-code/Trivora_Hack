"""Heading-aware and page-preserving text chunking service."""

from __future__ import annotations

import re
from dataclasses import dataclass

from configuration.settings import Settings, get_settings
from services.document_extraction_service import ExtractedDocument
from utilities.text_cleaning import estimate_token_count

_HEADING_PATTERN = re.compile(
    r"^(?:#{1,4}\s+.+|\d+(?:\.\d+)*\.?\s+[A-Z].{2,80}|[A-Z][A-Za-z0-9\s/&,\-]{2,60}:)$"
)


@dataclass
class TextChunk:
    chunk_index: int
    page_number: int | None
    section_title: str | None
    content: str
    token_count: int


class TextChunkingService:
    """Splits extracted documents into section-coherent chunks with configurable overlap."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def chunk_document(
        self,
        extracted: ExtractedDocument,
        *,
        chunk_size: int | None = None,
        chunk_overlap: int | None = None,
    ) -> list[TextChunk]:
        max_chars = chunk_size or self.settings.chunk_size_chars
        overlap = min(chunk_overlap or self.settings.chunk_overlap_chars, max_chars // 2)

        chunks: list[TextChunk] = []
        chunk_idx = 0
        current_section: str | None = None

        for page in extracted.pages:
            paragraphs = [p.strip() for p in re.split(r"\n\s*\n", page.text) if p.strip()]
            buffer = ""

            for para in paragraphs:
                first_line = para.split("\n", 1)[0].strip()
                if _HEADING_PATTERN.match(first_line) and len(first_line) <= 100:
                    if buffer:
                        chunks.append(
                            TextChunk(
                                chunk_index=chunk_idx,
                                page_number=page.page_number,
                                section_title=current_section,
                                content=buffer.strip(),
                                token_count=estimate_token_count(buffer),
                            )
                        )
                        chunk_idx += 1
                        buffer = ""
                    current_section = first_line.lstrip("# ").rstrip(":")

                candidate = f"{buffer}\n\n{para}".strip() if buffer else para
                if len(candidate) <= max_chars:
                    buffer = candidate
                    continue

                if buffer:
                    chunks.append(
                        TextChunk(
                            chunk_index=chunk_idx,
                            page_number=page.page_number,
                            section_title=current_section,
                            content=buffer.strip(),
                            token_count=estimate_token_count(buffer),
                        )
                    )
                    chunk_idx += 1
                    tail = buffer[-overlap:] if overlap > 0 else ""
                    buffer = f"{tail}\n\n{para}".strip() if tail else para
                else:
                    buffer = para

                while len(buffer) > max_chars:
                    split_at = self._find_clean_split(buffer, max_chars)
                    piece = buffer[:split_at].strip()
                    if piece:
                        chunks.append(
                            TextChunk(
                                chunk_index=chunk_idx,
                                page_number=page.page_number,
                                section_title=current_section,
                                content=piece,
                                token_count=estimate_token_count(piece),
                            )
                        )
                        chunk_idx += 1
                    next_start = max(1, split_at - overlap)
                    buffer = buffer[next_start:].strip()

            if buffer:
                chunks.append(
                    TextChunk(
                        chunk_index=chunk_idx,
                        page_number=page.page_number,
                        section_title=current_section,
                        content=buffer.strip(),
                        token_count=estimate_token_count(buffer),
                    )
                )
                chunk_idx += 1

        return chunks

    @staticmethod
    def _find_clean_split(text: str, max_chars: int) -> int:
        window = text[:max_chars]
        for sep in ("\n\n", "\n", ". ", " "):
            pos = window.rfind(sep)
            if pos > max_chars // 2:
                return pos + len(sep)
        return max_chars
