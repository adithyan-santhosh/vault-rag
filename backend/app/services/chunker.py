"""Text extraction (.txt, .md, .pdf) and paragraph-aware overlapping chunker."""

import io
import re
from dataclasses import dataclass

from pypdf import PdfReader

_WHITESPACE_RE = re.compile(r"[ \t]+")
_BLANK_LINES_RE = re.compile(r"\n{3,}")


@dataclass(frozen=True)
class TextChunk:
    index: int
    content: str
    token_count: int


def estimate_tokens(text: str) -> int:
    return max(1, len(text.split()))


def extract_text_from_bytes(filename: str, content_bytes: bytes, content_type: str = "") -> str:
    lower = filename.lower()
    if lower.endswith(".pdf") or content_type == "application/pdf":
        reader = PdfReader(io.BytesIO(content_bytes))
        pages = [page.extract_text() or "" for page in reader.pages]
        text = "\n\n".join(p.strip() for p in pages if p.strip())
    elif lower.endswith((".txt", ".md", ".markdown", ".csv", ".json")) or content_type.startswith(
        "text/"
    ):
        text = content_bytes.decode("utf-8", errors="replace")
    else:
        raise ValueError(
            f"Unsupported file type for '{filename}'. Allowed formats: .txt, .md, .pdf"
        )

    return normalize_text(text)


def normalize_text(text: str) -> str:
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = "\n".join(_WHITESPACE_RE.sub(" ", line).strip() for line in cleaned.split("\n"))
    cleaned = _BLANK_LINES_RE.sub("\n\n", cleaned).strip()
    return cleaned


def chunk_text(text: str, chunk_size: int = 700, chunk_overlap: int = 120) -> list[TextChunk]:
    """Split text into paragraph-aware overlapping chunks measured in characters."""
    normalized = normalize_text(text)
    if not normalized:
        return []

    if chunk_overlap >= chunk_size:
        chunk_overlap = max(0, chunk_size // 4)

    paragraphs = [p.strip() for p in normalized.split("\n\n") if p.strip()]
    units: list[str] = []

    # Break oversized single paragraphs on sentence boundaries or hard slices
    for para in paragraphs:
        if len(para) <= chunk_size:
            units.append(para)
            continue
        sentences = re.split(r"(?<=[.!?])\s+", para)
        buf = ""
        for sent in sentences:
            if not sent:
                continue
            if len(sent) > chunk_size:
                if buf:
                    units.append(buf.strip())
                    buf = ""
                step = max(1, chunk_size - chunk_overlap)
                for start in range(0, len(sent), step):
                    units.append(sent[start : start + chunk_size].strip())
            elif len(buf) + len(sent) + 1 <= chunk_size:
                buf = f"{buf} {sent}".strip()
            else:
                if buf:
                    units.append(buf.strip())
                buf = sent
        if buf:
            units.append(buf.strip())

    chunks: list[TextChunk] = []
    current = ""
    idx = 0

    for unit in units:
        candidate = f"{current}\n\n{unit}".strip() if current else unit
        if len(candidate) <= chunk_size:
            current = candidate
            continue

        if current:
            chunks.append(TextChunk(index=idx, content=current, token_count=estimate_tokens(current)))
            idx += 1
            overlap_tail = current[-chunk_overlap:].lstrip() if chunk_overlap > 0 else ""
            # Snap overlap start to a word boundary when possible
            space_pos = overlap_tail.find(" ")
            if space_pos > 0 and space_pos < len(overlap_tail) // 2:
                overlap_tail = overlap_tail[space_pos + 1 :]
            current = f"{overlap_tail}\n\n{unit}".strip() if overlap_tail else unit
            if len(current) > chunk_size:
                current = unit[:chunk_size].strip()
        else:
            chunks.append(TextChunk(index=idx, content=unit, token_count=estimate_tokens(unit)))
            idx += 1
            current = ""

    if current:
        chunks.append(TextChunk(index=idx, content=current, token_count=estimate_tokens(current)))

    return chunks
