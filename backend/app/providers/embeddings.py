"""Embedding providers: deterministic local fallback, OpenAI, and Gemini."""

import hashlib
import math
import re
from collections import Counter

import httpx
import numpy as np

from app.config import Settings, get_settings
from app.providers.base import EmbeddingProvider

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "can", "did", "do", "does",
        "for", "from", "get", "had", "has", "have", "how", "i", "in", "is", "it",
        "its", "me", "my", "of", "on", "or", "our", "show", "tell", "that", "the",
        "their", "this", "to", "us", "was", "we", "were", "what", "when", "where",
        "which", "who", "will", "with", "would", "you", "your",
    }
)


def _simple_stem(token: str) -> str:
    if len(token) > 5 and token.endswith("ing"):
        return token[:-3]
    if len(token) > 4 and token.endswith("ed"):
        return token[:-2]
    if len(token) > 4 and token.endswith("es"):
        return token[:-2]
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def _hash_feature(feature: str, dim: int) -> tuple[int, float]:
    digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
    raw = int.from_bytes(digest, "little")
    idx = raw % dim
    sign = 1.0 if ((raw >> 63) & 1) == 0 else -1.0
    return idx, sign


class LocalHashEmbeddingProvider:
    """Fast, zero-dependency deterministic embedding provider for offline dev & CI.

    Uses signed feature hashing over normalized tokens, word bigrams, and character
    4-grams, producing L2-normalized dense vectors suitable for pgvector cosine search.
    """

    def __init__(self, dimension: int = 384) -> None:
        self.dimension = dimension
        self.model_name = f"local-hash-ngram-v1-{dimension}"

    def _embed_single(self, text: str) -> list[float]:
        vec = np.zeros(self.dimension, dtype=np.float32)
        raw_tokens = _TOKEN_RE.findall(text.lower())
        tokens = [_simple_stem(t) for t in raw_tokens if t not in _STOPWORDS and len(t) > 1]
        if not tokens:
            tokens = raw_tokens or ["empty"]

        counts = Counter(tokens)
        for tok, freq in counts.items():
            weight = (1.0 + math.log(freq)) * 2.2
            idx, sign = _hash_feature(f"tok:{tok}", self.dimension)
            vec[idx] += sign * weight

            # Character 4-grams capture morphology and partial keyword overlap
            if len(tok) >= 4:
                for i in range(len(tok) - 3):
                    cg = tok[i : i + 4]
                    cidx, csign = _hash_feature(f"cg:{cg}", self.dimension)
                    vec[cidx] += csign * 0.45

        for i in range(len(tokens) - 1):
            bg = f"{tokens[i]}_{tokens[i + 1]}"
            bidx, bsign = _hash_feature(f"bg:{bg}", self.dimension)
            vec[bidx] += bsign * 1.35

        norm = float(np.linalg.norm(vec))
        if norm > 0.0:
            vec /= norm
        return vec.tolist()

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_single(t) for t in texts]

    async def embed_query(self, text: str) -> list[float]:
        return self._embed_single(text)


class OpenAIEmbeddingProvider:
    def __init__(self, api_key: str, model: str, dimension: int) -> None:
        if not api_key:
            raise ValueError("OPENAI_API_KEY is required when EMBEDDING_PROVIDER=openai")
        self.api_key = api_key
        self.model_name = model
        self.dimension = dimension

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                "https://api.openai.com/v1/embeddings",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"model": self.model_name, "input": texts},
            )
            resp.raise_for_status()
            data = resp.json()["data"]
            data.sort(key=lambda item: item["index"])
            return [item["embedding"] for item in data]

    async def embed_query(self, text: str) -> list[float]:
        return (await self.embed_texts([text]))[0]


class GeminiEmbeddingProvider:
    def __init__(self, api_key: str, model: str, dimension: int) -> None:
        if not api_key:
            raise ValueError("GEMINI_API_KEY is required when EMBEDDING_PROVIDER=gemini")
        self.api_key = api_key
        self.model_name = model
        self.dimension = dimension

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        results: list[list[float]] = []
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model_name}:embedContent"
        )
        async with httpx.AsyncClient(timeout=30.0) as client:
            for text in texts:
                resp = await client.post(
                    url,
                    params={"key": self.api_key},
                    json={"content": {"parts": [{"text": text}]}},
                )
                resp.raise_for_status()
                results.append(resp.json()["embedding"]["values"])
        return results

    async def embed_query(self, text: str) -> list[float]:
        return (await self.embed_texts([text]))[0]


def get_embedding_provider(settings: Settings | None = None) -> EmbeddingProvider:
    cfg = settings or get_settings()
    if cfg.embedding_provider == "openai":
        return OpenAIEmbeddingProvider(
            api_key=cfg.openai_api_key,
            model=cfg.openai_embedding_model,
            dimension=cfg.embedding_dim,
        )
    if cfg.embedding_provider == "gemini":
        return GeminiEmbeddingProvider(
            api_key=cfg.gemini_api_key,
            model=cfg.gemini_embedding_model,
            dimension=cfg.embedding_dim,
        )
    return LocalHashEmbeddingProvider(dimension=cfg.embedding_dim)
