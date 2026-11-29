from src.data import load_games, load_store_documents
from src.settings import CONFIG
from src.vectorstore import document_store, index_external_documents, index_metadata
from src.settings import DATA_DIR
import json


def main():
    games = load_games()
    if not games:
        raise SystemExit("data/games.json이 없습니다. 먼저 python scripts/collect_games.py를 실행하세요.")
    meta_count = index_metadata(games)
    grouped = {}
    for doc in load_store_documents():
        grouped.setdefault(str(doc.get("item_id", "")), []).append(doc)
    for item_id, docs in grouped.items():
        index_external_documents(item_id, docs, int(CONFIG["rag"]["chunk_size"]), int(CONFIG["rag"]["chunk_overlap"]))
    cache_dir = DATA_DIR / "cache"
    if cache_dir.exists():
        for path in cache_dir.glob("*.json"):
            item_id = path.name.split("_", 1)[0]
            docs = json.loads(path.read_text(encoding="utf-8"))
            index_external_documents(item_id, docs, int(CONFIG["rag"]["chunk_size"]), int(CONFIG["rag"]["chunk_overlap"]))
    docs_count = document_store()._collection.count()
    print(f"게임 메타데이터 색인: {meta_count}건")
    print(f"외부 문서 청크 색인: {docs_count}건")


if __name__ == "__main__":
    main()
