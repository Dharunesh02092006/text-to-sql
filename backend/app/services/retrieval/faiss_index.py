"""FAISS-based schema retrieval with per connection/database isolation.

Each index is scoped to a (connection_id, database_name) pair so schema from
one database can never leak into another. Indexes are persisted to disk under
``FAISS_INDEX_DIR`` alongside a metadata JSON file mapping vector positions to
schema entries.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from dataclasses import dataclass, asdict
from typing import Dict, List, Optional, Tuple

import faiss  # type: ignore
import numpy as np

from app.core.config import get_settings
from app.core.logging import logger

settings = get_settings()


@dataclass
class VectorMeta:
    connection_id: str
    database: str
    table: str
    column: Optional[str]
    kind: str  # "table" | "column"
    text: str
    embedding_model: Optional[str] = None


class FaissIndexService:
    def __init__(self, index_dir: Optional[str] = None) -> None:
        self.index_dir = index_dir or settings.FAISS_INDEX_DIR
        self.dimension = settings.EMBEDDING_DIMENSION
        os.makedirs(self.index_dir, exist_ok=True)
        self._locks: Dict[str, threading.Lock] = {}
        self._global_lock = threading.Lock()

    # ------------------------------------------------------------------
    # Path helpers
    # ------------------------------------------------------------------
    def _index_path(self, connection_id: str, database: str) -> str:
        safe = self._safe_name(connection_id, database)
        return os.path.join(self.index_dir, f"{safe}.index")

    def _meta_path(self, connection_id: str, database: str) -> str:
        safe = self._safe_name(connection_id, database)
        return os.path.join(self.index_dir, f"{safe}.meta.json")

    @staticmethod
    def _safe_name(connection_id: str, database: str) -> str:
        import hashlib

        material = f"{connection_id}::{database}".encode("utf-8")
        return hashlib.sha256(material).hexdigest()[:32]

    def _scope_key(self, connection_id: str, database: str) -> str:
        return f"{connection_id}::{database}"

    def _get_lock(self, connection_id: str, database: str) -> threading.Lock:
        key = self._scope_key(connection_id, database)
        with self._global_lock:
            if key not in self._locks:
                self._locks[key] = threading.Lock()
            return self._locks[key]

    # ------------------------------------------------------------------
    # Index lifecycle
    # ------------------------------------------------------------------
    def _load_or_create(self, connection_id: str, database: str) -> faiss.IndexFlatIP:
        path = self._index_path(connection_id, database)
        if os.path.exists(path):
            try:
                return faiss.read_index(path)  # type: ignore[no-any-return]
            except Exception as exc:  # pragma: no cover - corrupted index
                logger.warning("corrupt FAISS index for %s:%s, rebuilding: %s", connection_id, database, exc)
        return faiss.IndexFlatIP(self.dimension)

    def _load_meta(self, connection_id: str, database: str) -> List[VectorMeta]:
        path = self._meta_path(connection_id, database)
        if not os.path.exists(path):
            return []
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return [VectorMeta(**item) for item in data]

    def _save_meta(self, connection_id: str, database: str, metas: List[VectorMeta]) -> None:
        path = self._meta_path(connection_id, database)
        with open(path, "w", encoding="utf-8") as f:
            json.dump([asdict(m) for m in metas], f, ensure_ascii=False, indent=2)

    def _persist(self, connection_id: str, database: str, index: faiss.IndexFlatIP) -> None:
        faiss.write_index(index, self._index_path(connection_id, database))  # type: ignore[arg-type]

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def reset(self, connection_id: str, database: str) -> None:
        """Remove all vectors for a scope (called before a rebuild)."""
        with self._get_lock(connection_id, database):
            index = faiss.IndexFlatIP(self.dimension)
            self._persist(connection_id, database, index)
            self._save_meta(connection_id, database, [])
            logger.info("reset FAISS index for %s:%s", connection_id, database)

    def add(
        self,
        connection_id: str,
        database: str,
        vectors: List[List[float]],
        metas: List[VectorMeta],
    ) -> None:
        """Add vectors to the scope's index (append)."""
        if not vectors:
            return
        with self._get_lock(connection_id, database):
            index = self._load_or_create(connection_id, database)
            existing_metas = self._load_meta(connection_id, database)
            arr = np.asarray(vectors, dtype="float32")
            index.add(arr)
            existing_metas.extend(metas)
            self._persist(connection_id, database, index)
            self._save_meta(connection_id, database, existing_metas)
            logger.info("added %d vectors to FAISS index %s:%s", len(vectors), connection_id, database)

    def rebuild(
        self,
        connection_id: str,
        database: str,
        vectors: List[List[float]],
        metas: List[VectorMeta],
    ) -> None:
        """Replace the scope's index entirely (used for schema sync)."""
        with self._get_lock(connection_id, database):
            index = faiss.IndexFlatIP(self.dimension)
            if vectors:
                arr = np.asarray(vectors, dtype="float32")
                index.add(arr)
            self._persist(connection_id, database, index)
            self._save_meta(connection_id, database, metas)
            logger.info("rebuilt FAISS index %s:%s with %d vectors", connection_id, database, len(vectors))

    def search(
        self,
        connection_id: str,
        database: str,
        query_vector: List[float],
        top_k: int = 5,
    ) -> List[Tuple[VectorMeta, float]]:
        """Search the scope's index. Returns (meta, score) sorted by relevance."""
        with self._get_lock(connection_id, database):
            path = self._index_path(connection_id, database)
            if not os.path.exists(path):
                return []
            index = faiss.read_index(path)  # type: ignore[no-any-return]
            if index.ntotal == 0:
                return []
            metas = self._load_meta(connection_id, database)
            q = np.asarray([query_vector], dtype="float32")
            scores, indices = index.search(q, min(top_k, index.ntotal))
            results: List[Tuple[VectorMeta, float]] = []
            for score, idx in zip(scores[0], indices[0]):
                if idx == -1 or idx >= len(metas):
                    continue
                results.append((metas[int(idx)], float(score)))
            return results

    def delete_scope(self, connection_id: str, database: str) -> None:
        """Delete the persisted index and metadata for a scope."""
        with self._get_lock(connection_id, database):
            for path in (self._index_path(connection_id, database), self._meta_path(connection_id, database)):
                try:
                    if os.path.exists(path):
                        os.remove(path)
                except OSError:
                    logger.warning("failed to remove %s", path)
            logger.info("deleted FAISS scope %s:%s", connection_id, database)

    def status(self, connection_id: str, database: str) -> dict:
        path = self._index_path(connection_id, database)
        if not os.path.exists(path):
            return {"index_ready": False, "vector_count": 0, "dimension": None}
        index = faiss.read_index(path)  # type: ignore[no-any-return]
        return {
            "index_ready": index.d == self.dimension,
            "vector_count": int(index.ntotal),
            "dimension": int(index.d),
        }

    def uses_embedding_model(
        self, connection_id: str, database: str, embedding_model: str
    ) -> bool:
        """Return whether every stored vector was created by this embedding backend."""
        with self._get_lock(connection_id, database):
            metas = self._load_meta(connection_id, database)
            return bool(metas) and all(
                meta.embedding_model == embedding_model for meta in metas
            )
