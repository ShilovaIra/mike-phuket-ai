from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Protocol, Sequence

logger = logging.getLogger(__name__)

DEFAULT_EMBEDDING_MODEL = "text-embedding-3-small"
DEFAULT_EMBEDDING_DIMENSIONS = 1536
DEFAULT_TIMEOUT_SECONDS = 20.0
DEFAULT_RETRIES = 2


class EmbeddingError(Exception):
    pass


class Embedder(Protocol):
    model: str
    dimensions: int

    async def embed_query(self, text: str) -> list[float]:
        ...

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        ...


def embedding_model_name() -> str:
    return (os.environ.get("EMBEDDING_MODEL") or DEFAULT_EMBEDDING_MODEL).strip()


def embedding_dimensions() -> int:
    raw = (os.environ.get("EMBEDDING_DIMENSIONS") or "").strip()
    if not raw:
        return DEFAULT_EMBEDDING_DIMENSIONS
    return int(raw)


class OpenAIEmbedder:
    def __init__(
        self,
        client=None,
        *,
        model: str | None = None,
        dimensions: int | None = None,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        retries: int = DEFAULT_RETRIES,
    ) -> None:
        self.model = model or embedding_model_name()
        self.dimensions = dimensions or embedding_dimensions()
        self.timeout = timeout
        self.retries = retries
        self._client = client

    def _openai(self):
        if self._client is not None:
            return self._client
        from bot import client

        return client

    async def embed_query(self, text: str) -> list[float]:
        vectors = await self.embed_documents([text])
        return vectors[0]

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        last_error: Exception | None = None
        for attempt in range(self.retries + 1):
            started = time.perf_counter()
            try:
                response = await asyncio.wait_for(
                    asyncio.to_thread(
                        self._openai().embeddings.create,
                        model=self.model,
                        input=list(texts),
                    ),
                    timeout=self.timeout,
                )
                vectors = [list(item.embedding) for item in response.data]
                for vector in vectors:
                    if len(vector) != self.dimensions:
                        raise EmbeddingError(
                            f"embedding dimension {len(vector)} != {self.dimensions}"
                        )
                logger.info(
                    "embedding_generated",
                    extra={
                        "count": len(vectors),
                        "model": self.model,
                        "latency_ms": int((time.perf_counter() - started) * 1000),
                    },
                )
                return vectors
            except Exception as exc:  # noqa: BLE001 - retry then surface
                last_error = exc
                logger.warning(
                    "embedding_attempt_failed",
                    extra={"attempt": attempt + 1, "error": type(exc).__name__},
                )
                if attempt < self.retries:
                    await asyncio.sleep(0.2 * (attempt + 1))
        raise EmbeddingError(str(last_error) if last_error else "embedding failed")


def embedder_from_env() -> OpenAIEmbedder | None:
    key = (os.environ.get("OPENAI_API_KEY") or "").strip()
    if not key or key == "test":
        return None
    return OpenAIEmbedder()
