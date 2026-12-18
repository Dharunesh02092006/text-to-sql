import os
import sys
from types import SimpleNamespace

import numpy as np

from app.services.embeddings import bge


def test_real_embedding_backend_uses_configured_model_and_normalized_vectors(monkeypatch):
    observed = {}

    class FakeSentenceTransformer:
        def __init__(self, model_name):
            observed["model_name"] = model_name
            observed["use_tf"] = os.environ.get("USE_TF")

        def encode(self, texts, **kwargs):
            observed["encode_kwargs"] = kwargs
            return np.asarray([[3.0, 4.0, 0.0]], dtype="float32")

    settings = SimpleNamespace(
        EMBEDDING_MODEL="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        EMBEDDING_DIMENSION=3,
        USE_MOCK_EMBEDDINGS=False,
    )
    monkeypatch.setattr(bge, "settings", settings)
    monkeypatch.delenv("USE_TF", raising=False)
    monkeypatch.setitem(
        sys.modules,
        "sentence_transformers",
        SimpleNamespace(SentenceTransformer=FakeSentenceTransformer),
    )

    service = bge.EmbeddingService()
    vector = service.encode_one("Find the student table")

    assert observed["model_name"] == settings.EMBEDDING_MODEL
    assert observed["use_tf"] == "0"
    assert observed["encode_kwargs"]["normalize_embeddings"] is True
    assert len(vector) == settings.EMBEDDING_DIMENSION
    assert service.status()["backend"] == "sentence-transformers"
    assert service.status()["using_mock"] is False
