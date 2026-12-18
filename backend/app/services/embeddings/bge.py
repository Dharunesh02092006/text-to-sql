"""Embedding service using a multilingual sentence-transformers model.

When the model cannot be downloaded (offline / no network), a deterministic
local embedding fallback is used so the rest of the pipeline remains runnable.
This fallback is clearly separated from the real model and is only used when
``USE_MOCK_EMBEDDINGS=true`` or model loading fails.
"""

from __future__ import annotations

import hashlib
import logging
import os
from typing import List, Optional

import numpy as np

from app.core.config import get_settings
from app.core.logging import logger

settings = get_settings()


class EmbeddingService:
    def __init__(self) -> None:
        self.model_name = settings.EMBEDDING_MODEL
        self.dimension = settings.EMBEDDING_DIMENSION
        self._model = None
        self._use_mock = settings.USE_MOCK_EMBEDDINGS
        self._load_error: Optional[str] = None

        if not self._use_mock:
            try:
                os.environ.setdefault("USE_TF", "0")
                from sentence_transformers import SentenceTransformer  # type: ignore

                self._model = SentenceTransformer(self.model_name)
                logger.info("loaded real embedding model %s", self.model_name)
            except Exception as exc:  # pragma: no cover - depends on network/model availability
                self._load_error = str(exc)
                logger.warning("failed to load embedding model %s: %s; falling back to mock", self.model_name, exc)
                self._use_mock = True

    @property
    def available(self) -> bool:
        return self._model is not None or self._use_mock

    @property
    def load_error(self) -> Optional[str]:
        return self._load_error

    @property
    def identity(self) -> str:
        backend = "deterministic-mock" if self._model is None else "sentence-transformers"
        return f"{backend}:{self.model_name}:{self.dimension}"

    def status(self) -> dict:
        using_mock = self._model is None
        if self._load_error:
            detail = "The configured embedding model failed to load; deterministic fallback embeddings are active."
        elif using_mock:
            detail = "Deterministic fallback embeddings are enabled by configuration."
        else:
            detail = None
        return {
            "available": self.available,
            "model": self.model_name,
            "dimension": self.dimension,
            "backend": "deterministic-mock" if using_mock else "sentence-transformers",
            "using_mock": using_mock,
            "identity": self.identity,
            "detail": detail,
        }

    def encode(self, texts: List[str]) -> List[List[float]]:
        """Embed a list of texts, returning vectors of length ``dimension``."""
        if self._model is not None:
            embeddings = self._model.encode(
                texts, convert_to_numpy=True, normalize_embeddings=True
            )
            arr = np.asarray(embeddings, dtype="float32")
            if arr.ndim == 1:
                arr = arr.reshape(1, -1)
            # Project/pad to the expected dimension.
            return self._to_dimension(arr).tolist()
        return [self._mock_embed(text) for text in texts]

    def encode_one(self, text: str) -> List[float]:
        return self.encode([text])[0]

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    def _to_dimension(self, arr: np.ndarray) -> np.ndarray:
        current = arr.shape[1]
        if current == self.dimension:
            return arr
        if current > self.dimension:
            return arr[:, : self.dimension]
        padded = np.zeros((arr.shape[0], self.dimension), dtype="float32")
        padded[:, :current] = arr
        return padded

    def _mock_embed(self, text: str) -> List[float]:
        """Deterministic, stable pseudo-embedding for offline use."""
        vector = [0.0] * self.dimension
        for i, ch in enumerate(text.encode("utf-8")):
            vector[i % self.dimension] += float(ch) / 255.0
        # Mix in a hash of the full text so similar texts cluster loosely.
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        for i in range(self.dimension):
            vector[i] += float(digest[i % len(digest)]) / 255.0
        # L2-normalize.
        norm = sum(v * v for v in vector) ** 0.5 or 1.0
        return [v / norm for v in vector]
