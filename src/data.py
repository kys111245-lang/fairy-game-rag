from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .settings import DATA_DIR

GAMES_FILE = DATA_DIR / "games.json"
STORE_DOCS_FILE = DATA_DIR / "store_documents.json"


def collect_game_metadata(target: int | None = None) -> list[dict[str, Any]]:
    """Run the public store collector; `target` is retained for old callers."""
    from scripts.collect_store_games import main

    main()
    games = load_games()
    if target and len(games) < target:
        raise RuntimeError(f"스토어에서 {target}개가 필요하지만 {len(games)}개만 수집했습니다.")
    return games


def load_games() -> list[dict[str, Any]]:
    if not GAMES_FILE.exists():
        return []
    data = json.loads(GAMES_FILE.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        return []
    for game in data:
        if not game.get("index_text"):
            game["index_text"] = "\n".join(str(x) for x in [
                f"게임명: {game.get('title', '')}", f"장르: {game.get('genre', '')}",
                f"개발사: {game.get('developer', '')}", f"설명: {game.get('description', '')}",
            ] if x and not x.endswith(": "))
    return data


def load_store_documents() -> list[dict[str, Any]]:
    if not STORE_DOCS_FILE.exists():
        return []
    data = json.loads(STORE_DOCS_FILE.read_text(encoding="utf-8"))
    return data if isinstance(data, list) else []


def game_document(game: dict[str, Any]):
    from langchain_core.documents import Document

    return Document(page_content=game["index_text"], metadata={
        "game_id": str(game["game_id"]), "title": game["title"], "url": game.get("url", ""),
        "source_type": "항목 메타데이터", "category": game.get("genre", ""),
    })
