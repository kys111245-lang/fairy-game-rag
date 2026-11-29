from __future__ import annotations

import json
import re
from typing import Any

from .llm import chat_model
from .data import load_store_documents
from .settings import CONFIG
from .vectorstore import index_external_documents
from .wiki import (fetch_pages, load_cached, load_collection_cache, save_cached,
                   save_collection_cache, search_candidates)
from .web_search import search_game_sources


_CURRENT_INFO_RE = re.compile(r"최근|최신|업데이트|패치|버전|공지|이벤트|오늘|이번")


def _needs_current_web_search(question: str) -> bool:
    return bool(_CURRENT_INFO_RE.search(question))


def _json_array(text: str) -> list:
    match = re.search(r"\[[\s\S]*?\]", text or "")
    if not match:
        return []
    try:
        result = json.loads(match.group(0))
        return result if isinstance(result, list) else []
    except json.JSONDecodeError:
        return []


def extract_queries(game: dict[str, Any], question: str) -> list[str]:
    from .prompts import QUERY_PROMPT
    response = chat_model().invoke(QUERY_PROMPT.format(game=game["title"], question=question))
    queries = [str(q).strip() for q in _json_array(str(response.content)) if str(q).strip()]
    if game["title"] not in queries:
        queries.insert(0, game["title"])
    return list(dict.fromkeys(queries))[:4]


def select_candidates(game: dict, question: str, candidates: list[dict]) -> list[int]:
    from .prompts import SELECT_PROMPT
    if not candidates:
        return []
    listing = "\n".join(f"{i}. {c['title']} — {re.sub('<[^>]+>', '', c.get('snippet',''))}" for i, c in enumerate(candidates, 1))
    response = chat_model().invoke(SELECT_PROMPT.format(game=game["title"], question=question, candidates=listing))
    selected = [int(n) for n in _json_array(str(response.content)) if str(n).isdigit() and 1 <= int(n) <= len(candidates)]
    return list(dict.fromkeys(selected))[:int(CONFIG["data"]["max_wiki_documents_per_game"])]


def collect_and_index(game: dict, question: str, chunk_size: int, overlap: int,
                      web_sources: list[str] | None = None, custom_domain: str = "",
                      trace: list[dict] | None = None) -> tuple[list[dict], list[str]]:
    """Combine store facts with selected Wikipedia and live public web sources."""
    current_info = _needs_current_web_search(question)
    selected = list(web_sources or [])
    normal_ttl = int(CONFIG["data"].get("collection_cache_ttl_hours", 24)) * 3600
    current_ttl = int(CONFIG["data"].get("current_info_cache_ttl_minutes", 60)) * 60
    cached_collection = load_collection_cache(
        str(game["game_id"]), question, selected, custom_domain,
        current_ttl if current_info else normal_ttl,
    )
    if cached_collection is not None:
        cached_docs = cached_collection.get("documents", [])
        cached_queries = cached_collection.get("queries", [])
        cached_trace = cached_collection.get("diagnostics", [])
        index_external_documents(str(game["game_id"]), cached_docs, chunk_size, overlap)
        if trace is not None:
            trace.extend(cached_trace)
            trace.append({"cache": "hit", "document_count": len(cached_docs)})
        return cached_docs, cached_queries

    diagnostics: list[dict] = []
    if current_info:
        # Wikipedia is usually too slow to reflect current patches or announcements.
        queries = [f"{game['title']} 최신 업데이트 패치 버전 공식 공지"]
    else:
        queries = extract_queries(game, question)
    from .prompts import WEB_QUERY_PROMPT
    try:
        translated = chat_model().invoke(
            WEB_QUERY_PROMPT.format(game=game["title"], question=question)
        )
        english_queries = [str(q).strip() for q in _json_array(str(translated.content)) if str(q).strip()]
    except Exception:
        english_queries = []
    all_docs = [d for d in load_store_documents() if str(d.get("item_id")) == str(game["game_id"])]
    searched = list(dict.fromkeys([*queries, *english_queries])) if current_info else []
    for query in ([] if current_info else queries):
        searched.append(query)
        cached = load_cached(str(game["game_id"]), query)
        if cached is not None:
            all_docs.extend(cached)
            continue
        candidates = search_candidates(query, limit=9)
        selected_numbers = select_candidates(game, question, candidates)
        normalized_title = re.sub(r"[^0-9a-z가-힣]", "", game["title"].casefold())
        exact = [i for i, c in enumerate(candidates, 1)
                 if re.sub(r"[^0-9a-z가-힣]", "", c["title"].casefold()) == normalized_title]
        diagnostics.append({
            "query": query,
            "candidates": [{"number": i, "title": c["title"], "selected": i in selected_numbers or i in exact}
                           for i, c in enumerate(candidates, 1)],
            "selected_numbers": selected_numbers,
            "rejected_numbers": [i for i in range(1, len(candidates) + 1)
                                 if i not in selected_numbers and i not in exact],
            "exact_title_numbers": exact,
        })
        ids = [candidates[n - 1]["page_id"] for n in selected_numbers]
        # Include an exact-title encyclopedia page even if the selector rejects it.
        ids.extend(c["page_id"] for c in candidates if
                   re.sub(r"[^0-9a-z가-힣]", "", c["title"].casefold()) == normalized_title)
        ids = list(dict.fromkeys(ids))
        pages = fetch_pages(ids)
        docs = [{**p, "doc_id": p["page_id"], "source_url": p.get("url", ""),
                 "source_type": "위키백과(커뮤니티 편집)", "item_id": str(game["game_id"])} for p in pages]
        if docs:
            save_cached(str(game["game_id"]), query, docs)
        all_docs.extend(docs)
    searched.extend(q for q in english_queries if q not in searched)
    search_question = question
    if current_info:
        # Search the open web first so a default list of community sources cannot
        # crowd current official announcements out of the result limit.
        search_question = f"{question} 최신 업데이트 최신 버전 패치 공식 공지"
        selected = ["일반 웹"] + [s for s in selected if s != "일반 웹"]
    if selected or custom_domain.strip():
        web_docs = search_game_sources(game, search_question, selected, custom_domain,
                                       alternative_queries=english_queries)
        all_docs.extend(web_docs)
        diagnostics.append({
            "web_sources": selected, "custom_domain": custom_domain.strip(),
            "web_document_count": len(web_docs),
            "web_documents": [{"title": d.get("title", ""), "source_type": d.get("source_type", "문서"),
                               "url": d.get("url", "")} for d in web_docs],
        })
    unique, seen = [], set()
    for doc in all_docs:
        key = doc.get("page_id") or doc.get("url")
        if key and key not in seen:
            seen.add(key)
            unique.append(doc)
    index_external_documents(str(game["game_id"]), unique, chunk_size, overlap)
    save_collection_cache(str(game["game_id"]), question, selected, custom_domain,
                          unique, searched, diagnostics)
    if trace is not None:
        trace.extend(diagnostics)
        trace.append({"cache": "miss", "document_count": len(unique)})
    return unique, searched
