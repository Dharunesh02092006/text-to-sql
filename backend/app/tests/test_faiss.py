"""Tests for FAISS retrieval isolation."""

import tempfile

from app.services.embeddings.bge import EmbeddingService
from app.services.retrieval.faiss_index import FaissIndexService, VectorMeta


def _service():
    tmpdir = tempfile.mkdtemp(prefix="faiss_test_")
    return EmbeddingService(), FaissIndexService(index_dir=tmpdir)


def test_faiss_isolation_by_connection_and_database():
    embeddings, faiss = _service()
    vec_a = embeddings.encode_one("students table in college_db")
    vec_b = embeddings.encode_one("orders table in sales_db")

    faiss.add(
        "conn-1", "college_db", [vec_a],
        [VectorMeta("conn-1", "college_db", "students", None, "table", "students text")],
    )
    faiss.add(
        "conn-1", "sales_db", [vec_b],
        [VectorMeta("conn-1", "sales_db", "orders", None, "table", "orders text")],
    )
    faiss.add(
        "conn-2", "college_db", [vec_a],
        [VectorMeta("conn-2", "college_db", "students", None, "table", "students text conn2")],
    )

    query = embeddings.encode_one("students table in college_db")
    results_conn1 = faiss.search("conn-1", "college_db", query, top_k=5)
    results_conn2 = faiss.search("conn-2", "college_db", query, top_k=5)
    results_sales = faiss.search("conn-1", "sales_db", query, top_k=5)

    assert len(results_conn1) == 1
    assert results_conn1[0][0].connection_id == "conn-1"
    assert results_conn1[0][0].database == "college_db"
    assert len(results_conn2) == 1
    assert results_conn2[0][0].connection_id == "conn-2"
    # Isolation: a search scoped to sales_db must only return sales_db vectors.
    assert all(r[0].database == "sales_db" for r in results_sales)
    assert all(r[0].connection_id == "conn-1" for r in results_sales)



def test_delete_scope_removes_index():
    embeddings, faiss = _service()
    vec = embeddings.encode_one("students table")
    faiss.add(
        "conn-1", "college_db", [vec],
        [VectorMeta("conn-1", "college_db", "students", None, "table", "students text")],
    )
    assert faiss.status("conn-1", "college_db")["index_ready"] is True
    faiss.delete_scope("conn-1", "college_db")
    assert faiss.status("conn-1", "college_db")["index_ready"] is False


def test_faiss_tracks_embedding_model_identity():
    embeddings, faiss = _service()
    vector = embeddings.encode_one("students table")
    meta = VectorMeta(
        "conn-1", "college_db", "students", None, "table", "students text",
        embeddings.identity,
    )
    faiss.rebuild("conn-1", "college_db", [vector], [meta])

    assert faiss.uses_embedding_model("conn-1", "college_db", embeddings.identity)
    assert not faiss.uses_embedding_model("conn-1", "college_db", "different-model")
