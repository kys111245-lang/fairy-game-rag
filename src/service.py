from __future__ import annotations

import json
import re

from langchain_core.documents import Document

from .llm import chat_model
from .prompts import CONDITION_PROMPT
from .data import load_games
from .vectorstore import metadata_store


_GENRE_ALIASES = {
    "퍼즐": ("퍼즐", "puzzle"),
    "롤플레잉": ("롤플레잉", "rpg", "role playing"),
    "액션": ("액션", "action"),
    "전략": ("전략", "strategy"),
    "어드벤처": ("어드벤처", "adventure"),
    "캐주얼": ("캐주얼", "casual"),
    "시뮬레이션": ("시뮬레이션", "simulation"),
    "보드": ("보드", "board"),
    "퀴즈": ("퀴즈", "quiz"),
}


def condition_search(query: str, limit: int = 40) -> list[dict]:
    store = metadata_store()
    candidates = store.similarity_search(query, k=limit)
    listing = "\n\n".join(f"{i}. {d.metadata.get('title')}\n{d.page_content[:1200]}" for i, d in enumerate(candidates, 1))
    response = chat_model().invoke(CONDITION_PROMPT.format(query=query, candidates=listing))
    match = re.search(r"\[[\s\S]*?\]", str(response.content))
    try:
        selected = json.loads(match.group(0)) if match else []
    except json.JSONDecodeError:
        selected = []
    requested = [aliases for label, aliases in _GENRE_ALIASES.items()
                 if label in query.casefold() or any(alias in query.casefold() for alias in aliases)]
    game_by_id = {str(g.get("game_id")): g for g in load_games()} if requested else {}
    results = [
        {"game_id": d.metadata.get("game_id"), "title": d.metadata.get("title"), "url": d.metadata.get("url"), "description": d.page_content}
        for n, d in enumerate(candidates, 1) if n in selected
    ]
    if requested:
        # The model ranks candidates, while explicit category constraints are
        # checked against the store's structured genre field before returning.
        results = [item for item in results
                   if any(alias in str(game_by_id.get(str(item.get("game_id")), {}).get("genre", "")).casefold()
                          for aliases in requested for alias in aliases)]
    return results


def baseline_answer(question: str) -> str:
    return str(chat_model().invoke(f"모바일 게임 안내자로서 다음 질문에 일반 지식만으로 답하되, 확실하지 않은 사실은 모른다고 밝혀라. 출처 자료는 제공되지 않았다.\n질문: {question}").content or "")

