from __future__ import annotations

from functools import lru_cache

from langchain_chroma import Chroma
from langchain_core.documents import Document

from .llm import embeddings
from .settings import DB_DIR

META_COLLECTION = "mobile_game_metadata"
DOC_COLLECTION = "mobile_game_documents"


@lru_cache(maxsize=1)
def metadata_store() -> Chroma:
    return Chroma(collection_name=META_COLLECTION, embedding_function=embeddings(), persist_directory=str(DB_DIR))


@lru_cache(maxsize=1)
def document_store() -> Chroma:
    return Chroma(collection_name=DOC_COLLECTION, embedding_function=embeddings(), persist_directory=str(DB_DIR))


def collection_count(store: Chroma) -> int:
    return int(store._collection.count())


def _upsert_documents(store: Chroma, docs: list[Document], ids: list[str]) -> None:
    if not docs:
        return
    vectors = embeddings().embed_documents([d.page_content for d in docs])
    store._collection.upsert(
        ids=ids, documents=[d.page_content for d in docs],
        metadatas=[d.metadata for d in docs], embeddings=vectors,
    )


def index_metadata(games: list[dict]) -> int:
    store = metadata_store()
    if games:
        docs = [Document(page_content=g["index_text"], metadata={
            "game_id": str(g["game_id"]), "title": g["title"], "url": g.get("url", ""),
            "source_type": "스토어 메타데이터", "category": g.get("genre", ""),
        }) for g in games]
        _upsert_documents(store, docs, [str(g["game_id"]) for g in games])
    return collection_count(store)


def chunk_document(doc: dict, item_id: str, size: int, overlap: int) -> tuple[list[Document], list[str]]:
    text = (doc.get("text") or "").strip()
    step = max(1, size - overlap)
    chunks, ids = [], []
    for i, start in enumerate(range(0, len(text), step)):
        part = text[start:start + size]
        if not part:
            break
        chunks.append(Document(page_content=part, metadata={
            "title": doc.get("title", "제목 없음"), "url": doc.get("url") or doc.get("source_url", ""),
            "doc_id": str(doc.get("doc_id") or doc.get("page_id") or doc.get("title", "doc")),
            "game_id": str(item_id), "source_type": doc.get("source_type", "위키백과"), "chunk_index": i,
            "store": doc.get("store", ""), "chunk_size": size, "chunk_overlap": overlap,
            "channel_name": doc.get("channel_name", ""), "channel_url": doc.get("channel_url", ""),
        }))
        ids.append(f"{item_id}:{doc.get('doc_id') or doc.get('page_id') or doc.get('title','doc')}:{size}:{overlap}:{i}")
        if start + size >= len(text):
            break
    return chunks, ids


def index_external_documents(item_id: str, docs: list[dict], size: int, overlap: int) -> int:
    all_docs, all_ids = [], []
    for doc in docs:
        chunks, ids = chunk_document(doc, item_id, size, overlap)
        all_docs.extend(chunks)
        all_ids.extend(ids)
    if all_docs:
        _upsert_documents(document_store(), all_docs, all_ids)
    return collection_count(document_store())


def index_catalog(games: list[dict], docs: list[dict], size: int, overlap: int) -> tuple[int, int]:
    metadata_count = index_metadata(games)
    grouped: dict[str, list[dict]] = {}
    for doc in docs:
        item_id = str(doc.get("item_id", ""))
        if item_id:
            grouped.setdefault(item_id, []).append(doc)
    for item_id, item_docs in grouped.items():
        index_external_documents(item_id, item_docs, size, overlap)
    return metadata_count, collection_count(document_store())


def item_metadata(game: dict) -> list[Document]:
    store = metadata_store()
    result = store.get(ids=[str(game["game_id"])], include=["documents", "metadatas"])
    if not result.get("documents"):
        return []
    return [Document(page_content=result["documents"][0], metadata=result["metadatas"][0] or {})]


def retrieve_documents(question: str, game: dict, top_k: int, method: str = "similarity", chunk_size: int = 1000, overlap: int = 200) -> list[Document]:
    docs = item_metadata(game)  # The selected item's metadata is always included.
    store = document_store()
    filt = {"$and": [
        {"game_id": {"$eq": str(game["game_id"])}},
        {"chunk_size": {"$eq": chunk_size}},
        {"chunk_overlap": {"$eq": overlap}},
    ]}
    if collection_count(store):
        if method == "mmr":
            found = store.max_marginal_relevance_search(question, k=top_k, fetch_k=max(top_k * 3, 12), filter=filt)
        else:
            found = store.similarity_search(question, k=top_k, filter=filt)
        docs.extend(found)
    unique, seen = [], set()
    for doc in docs:
        key = " ".join(doc.page_content.split())
        if key not in seen:
            seen.add(key)
            unique.append(doc)
    return unique[:top_k + 1]

