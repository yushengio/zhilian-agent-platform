import asyncio
from typing import Any

from src.core.config import get_settings

_client: Any = None


def _get_client():
    global _client
    if _client is None:
        from pymilvus import MilvusClient

        settings = get_settings()
        kwargs = {"uri": settings.MILVUS_URI}
        if settings.MILVUS_TOKEN:
            kwargs["token"] = settings.MILVUS_TOKEN
        _client = MilvusClient(**kwargs)
    return _client


def _collection_name(kb_id: int) -> str:
    return f"{get_settings().MILVUS_COLLECTION_PREFIX}{kb_id}"


def _ensure_collection(kb_id: int, dim: int) -> None:
    from pymilvus import DataType, Function, FunctionType

    client = _get_client()
    name = _collection_name(kb_id)
    if client.has_collection(name):
        return
    schema = client.create_schema(auto_id=False, enable_dynamic_field=False)
    schema.add_field("segment_id", DataType.INT64, is_primary=True, auto_id=False)
    schema.add_field("document_id", DataType.INT64)
    schema.add_field(
        "content",
        DataType.VARCHAR,
        max_length=8192,
        enable_analyzer=True,
        analyzer_params={"type": "chinese"},
    )
    schema.add_field("dense", DataType.FLOAT_VECTOR, dim=dim)
    schema.add_field("sparse", DataType.SPARSE_FLOAT_VECTOR)
    schema.add_function(
        Function(
            name="content_bm25",
            input_field_names=["content"],
            output_field_names=["sparse"],
            function_type=FunctionType.BM25,
        )
    )
    indexes = client.prepare_index_params()
    indexes.add_index(
        field_name="dense",
        index_type="HNSW",
        metric_type="COSINE",
        params={"M": 16, "efConstruction": 200},
    )
    indexes.add_index(
        field_name="sparse", index_type="SPARSE_INVERTED_INDEX", metric_type="BM25"
    )
    client.create_collection(collection_name=name, schema=schema, index_params=indexes)
    client.load_collection(collection_name=name)


async def ensure_collection(kb_id: int, dim: int) -> None:
    await asyncio.to_thread(_ensure_collection, kb_id, dim)


def _drop_collection(kb_id: int) -> None:
    client = _get_client()
    name = _collection_name(kb_id)
    if client.has_collection(name):
        client.drop_collection(name)


async def drop_collection(kb_id: int) -> None:
    await asyncio.to_thread(_drop_collection, kb_id)


def _upsert_segments(kb_id: int, rows: list[dict[str, Any]]) -> None:
    if rows:
        _get_client().upsert(collection_name=_collection_name(kb_id), data=rows)


async def upsert_segments(kb_id: int, rows: list[dict[str, Any]]) -> None:
    await asyncio.to_thread(_upsert_segments, kb_id, rows)


def _delete_by_segment_ids(kb_id: int, ids: list[int]) -> None:
    if ids:
        _get_client().delete(collection_name=_collection_name(kb_id), ids=ids)


async def delete_by_segment_ids(kb_id: int, ids: list[int]) -> None:
    await asyncio.to_thread(_delete_by_segment_ids, kb_id, ids)


def _delete_by_document(kb_id: int, document_id: int) -> None:
    if _get_client().has_collection(_collection_name(kb_id)):
        _get_client().delete(
            collection_name=_collection_name(kb_id),
            filter=f"document_id == {int(document_id)}",
        )


async def delete_by_document(kb_id: int, document_id: int) -> None:
    await asyncio.to_thread(_delete_by_document, kb_id, document_id)


def _search_dense(kb_id: int, vector: list[float], limit: int) -> list[dict[str, Any]]:
    client = _get_client()
    name = _collection_name(kb_id)
    if not client.has_collection(name):
        return []
    result = client.search(
        collection_name=name,
        data=[vector],
        anns_field="dense",
        limit=limit,
        search_params={"metric_type": "COSINE", "params": {"ef": max(64, limit * 4)}},
        output_fields=["segment_id", "document_id", "content"],
        consistency_level="Strong",
    )
    return result[0] if result else []


async def search_dense(
    kb_id: int, vector: list[float], limit: int
) -> list[dict[str, Any]]:
    return await asyncio.to_thread(_search_dense, kb_id, vector, limit)


def _search_sparse(kb_id: int, query: str, limit: int) -> list[dict[str, Any]]:
    client = _get_client()
    name = _collection_name(kb_id)
    if not client.has_collection(name):
        return []
    result = client.search(
        collection_name=name,
        data=[query],
        anns_field="sparse",
        limit=limit,
        search_params={"metric_type": "BM25", "params": {"drop_ratio_search": 0.0}},
        output_fields=["segment_id", "document_id", "content"],
        consistency_level="Strong",
    )
    return result[0] if result else []


async def search_sparse(kb_id: int, query: str, limit: int) -> list[dict[str, Any]]:
    return await asyncio.to_thread(_search_sparse, kb_id, query, limit)


def _search_hybrid(
    kb_id: int, vector: list[float], query: str, limit: int
) -> list[dict[str, Any]]:
    from pymilvus import AnnSearchRequest, RRFRanker

    client = _get_client()
    name = _collection_name(kb_id)
    if not client.has_collection(name):
        return []
    requests = [
        AnnSearchRequest(
            data=[vector],
            anns_field="dense",
            param={"metric_type": "COSINE", "params": {"ef": max(64, limit * 4)}},
            limit=limit,
        ),
        AnnSearchRequest(
            data=[query],
            anns_field="sparse",
            param={"metric_type": "BM25", "params": {"drop_ratio_search": 0.0}},
            limit=limit,
        ),
    ]
    return client.hybrid_search(
        collection_name=name,
        reqs=requests,
        ranker=RRFRanker(k=60),
        limit=limit,
        output_fields=["segment_id", "document_id", "content"],
        consistency_level="Strong",
    )[0]


async def search_hybrid(
    kb_id: int, vector: list[float], query: str, limit: int
) -> list[dict[str, Any]]:
    return await asyncio.to_thread(_search_hybrid, kb_id, vector, query, limit)


def _health() -> bool:
    return bool(_get_client().list_collections() is not None)


async def health() -> bool:
    try:
        return await asyncio.to_thread(_health)
    except Exception:
        return False
