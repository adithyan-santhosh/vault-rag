"""LLM providers: grounded local extractive synthesizer, OpenAI, and Gemini."""

import re

import httpx

from app.config import Settings, get_settings
from app.providers.base import LLMProvider, RetrievedChunk
from app.providers.embeddings import _STOPWORDS, _TOKEN_RE, _simple_stem

_SENT_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")

STRICT_SYSTEM_PROMPT = (
    "You are VaultRAG, a permission-aware enterprise assistant. "
    "Answer the user's question ONLY using the authorized context blocks provided below. "
    "Every factual claim MUST include an inline citation like [C1] or [C2]. "
    "If the authorized context does not contain the answer, clearly state that you do not "
    "have authorized information to answer the question. Never speculate about hidden, "
    "restricted, or missing documents."
)


def _format_context(chunks: list[RetrievedChunk]) -> str:
    blocks: list[str] = []
    for chunk in chunks:
        blocks.append(
            f"[{chunk.citation}] Source: {chunk.document_title} "
            f"(chunk #{chunk.chunk_index}, classification level {chunk.classification_level})\n"
            f"{chunk.content.strip()}"
        )
    return "\n\n".join(blocks)


def _query_terms(query: str) -> set[str]:
    return {
        _simple_stem(tok)
        for tok in _TOKEN_RE.findall(query.lower())
        if tok not in _STOPWORDS and len(tok) > 1
    }


class LocalExtractiveLLMProvider:
    """Grounded extractive synthesizer requiring zero API keys.

    Selects and cites the highest-relevance sentences strictly from authorized chunks.
    """

    provider_name = "local-extractive-v1"

    async def generate_answer(self, query: str, chunks: list[RetrievedChunk]) -> str:
        if not chunks:
            return (
                "No authorized documents matched your query. "
                "Either no relevant information exists in your tenant, or your current "
                "role, department, or clearance level does not grant access to it."
            )

        q_terms = _query_terms(query)
        scored_sentences: list[tuple[float, str, str]] = []
        seen_normalized: set[str] = set()

        for chunk in chunks:
            raw_parts = [p.strip() for p in _SENT_SPLIT_RE.split(chunk.content) if p.strip()]
            parts = [
                re.sub(r"^#{1,6}\s+", "", p).strip()
                for p in raw_parts
                if not p.startswith("#") and len(p) > 18
            ]
            if not parts:
                parts = [
                    re.sub(r"^#{1,6}\s+", "", p).strip()
                    for p in raw_parts
                    if len(p) > 18
                ] or [chunk.content.strip()]
            for sent in parts:
                norm = sent.lower()[:80]
                if norm in seen_normalized:
                    continue
                seen_normalized.add(norm)
                s_terms = _query_terms(sent)
                overlap = len(q_terms & s_terms)
                coverage = (overlap / max(len(q_terms), 1)) if q_terms else 0.0
                score = coverage * 2.0 + chunk.similarity
                # Favor concise, informative sentences
                if 30 <= len(sent) <= 320:
                    score += 0.15
                scored_sentences.append((score, sent, chunk.citation))

        scored_sentences.sort(key=lambda item: item[0], reverse=True)
        selected = scored_sentences[:4]

        lines = ["Based on the documents you are authorized to access:"]
        for _, sent, citation in selected:
            clean = sent.rstrip()
            if not clean.endswith((".", "!", "?")):
                clean += "."
            lines.append(f"- {clean} [{citation}]")

        return "\n".join(lines)


class OpenAILLMProvider:
    def __init__(self, api_key: str, model: str) -> None:
        if not api_key:
            raise ValueError("OPENAI_API_KEY is required when LLM_PROVIDER=openai")
        self.api_key = api_key
        self.model = model
        self.provider_name = f"openai:{model}"

    async def generate_answer(self, query: str, chunks: list[RetrievedChunk]) -> str:
        if not chunks:
            return (
                "No authorized documents matched your query within your current "
                "tenant and access permissions."
            )
        context = _format_context(chunks)
        async with httpx.AsyncClient(timeout=45.0) as client:
            resp = await client.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={
                    "model": self.model,
                    "temperature": 0.1,
                    "messages": [
                        {"role": "system", "content": STRICT_SYSTEM_PROMPT},
                        {
                            "role": "user",
                            "content": f"Authorized Context:\n{context}\n\nQuestion: {query}",
                        },
                    ],
                },
            )
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"].strip()


class GeminiLLMProvider:
    def __init__(self, api_key: str, model: str) -> None:
        if not api_key:
            raise ValueError("GEMINI_API_KEY is required when LLM_PROVIDER=gemini")
        self.api_key = api_key
        self.model = model
        self.provider_name = f"gemini:{model}"

    async def generate_answer(self, query: str, chunks: list[RetrievedChunk]) -> str:
        if not chunks:
            return (
                "No authorized documents matched your query within your current "
                "tenant and access permissions."
            )
        context = _format_context(chunks)
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent"
        )
        async with httpx.AsyncClient(timeout=45.0) as client:
            resp = await client.post(
                url,
                params={"key": self.api_key},
                json={
                    "system_instruction": {"parts": [{"text": STRICT_SYSTEM_PROMPT}]},
                    "contents": [
                        {
                            "parts": [
                                {
                                    "text": (
                                        f"Authorized Context:\n{context}\n\nQuestion: {query}"
                                    )
                                }
                            ]
                        }
                    ],
                    "generationConfig": {"temperature": 0.1},
                },
            )
            resp.raise_for_status()
            return resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()


def get_llm_provider(settings: Settings | None = None) -> LLMProvider:
    cfg = settings or get_settings()
    if cfg.llm_provider == "openai":
        return OpenAILLMProvider(api_key=cfg.openai_api_key, model=cfg.openai_chat_model)
    if cfg.llm_provider == "gemini":
        return GeminiLLMProvider(api_key=cfg.gemini_api_key, model=cfg.gemini_chat_model)
    return LocalExtractiveLLMProvider()
