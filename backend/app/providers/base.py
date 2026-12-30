"""Pluggable embedding and LLM provider interfaces."""

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True)
class RetrievedChunk:
    citation: str
    chunk_id: UUID
    document_id: UUID
    document_title: str
    source_filename: str
    chunk_index: int
    content: str
    similarity: float
    classification_level: int
    allowed_roles: tuple[str, ...]
    allowed_departments: tuple[str, ...]


class EmbeddingProvider(Protocol):
    model_name: str
    dimension: int

    async def embed_texts(self, texts: list[str]) -> list[list[float]]: ...

    async def embed_query(self, text: str) -> list[float]: ...


class LLMProvider(Protocol):
    provider_name: str

    async def generate_answer(self, query: str, chunks: list[RetrievedChunk]) -> str: ...
