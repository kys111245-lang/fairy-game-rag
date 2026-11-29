from __future__ import annotations

import json
import hashlib
import time
from pathlib import Path
from typing import Any

import requests

from .settings import CONFIG, DATA_DIR, WIKI_CONTACT

API = "https://ko.wikipedia.org/w/api.php"
UA = f"MobileGameArchive/1.0 ({WIKI_CONTACT})" if WIKI_CONTACT else "MobileGameArchive/1.0 (educational RAG project)"


def _get(params: dict[str, Any]) -> dict[str, Any]:
    last_error = None
    for attempt in range(4):
        try:
            response = requests.get(API, params=params, headers={"User-Agent": UA}, timeout=30)
            if response.status_code == 429 or response.status_code >= 500:
                time.sleep(min(2 ** attempt, 8))
                continue
            response.raise_for_status()
            time.sleep(float(CONFIG["data"]["wiki_request_interval"]))
            return response.json()
        except requests.RequestException as exc:
            last_error = exc
            time.sleep(min(2 ** attempt, 8))
    raise RuntimeError(f"위키백과 요청을 완료하지 못했습니다: {last_error}")


def category_titles(categories: list[str], target: int = 160) -> list[dict[str, str]]:
    """Fetch game article candidates from Korean Wikipedia categories."""
    found: dict[str, dict[str, str]] = {}
    for category in categories:
        continuation = None
        while len(found) < target:
            params: dict[str, Any] = {"action": "query", "list": "categorymembers", "cmtitle": f"분류:{category}", "cmnamespace": 0, "cmlimit": 500, "format": "json"}
            if continuation:
                params.update(continuation)
            result = _get(params)
            for row in result.get("query", {}).get("categorymembers", []):
                found.setdefault(str(row["pageid"]), {"page_id": str(row["pageid"]), "title": row["title"], "category": category})
            continuation = result.get("continue")
            if not continuation:
                break
        if len(found) >= target:
            break
    return list(found.values())


def fetch_pages(page_ids: list[str]) -> list[dict[str, Any]]:
    docs = []
    for start in range(0, len(page_ids), 20):
        batch = page_ids[start:start + 20]
        result = _get({"action": "query", "prop": "extracts|info", "inprop": "url", "explaintext": 1, "exchars": 5000, "pageids": "|".join(batch), "format": "json"})
        for page in result.get("query", {}).get("pages", {}).values():
            text = page.get("extract", "").strip()
            if not text:
                continue
            docs.append({"page_id": str(page["pageid"]), "title": page["title"], "url": page.get("fullurl", ""), "text": text})
    return docs


def search_pages(query: str, limit: int = 8) -> list[dict[str, Any]]:
    return search_candidates(query, limit)


def search_candidates(query: str, limit: int = 8) -> list[dict[str, Any]]:
    result = _get({"action": "query", "list": "search", "srsearch": query, "srnamespace": 0, "srlimit": limit, "format": "json"})
    rows = result.get("query", {}).get("search", [])
    return [{"page_id": str(r["pageid"]), "title": r["title"], "snippet": r.get("snippet", "")} for r in rows]


def cache_path(item_id: str, query_key: str) -> Path:
    digest = hashlib.sha256(query_key.casefold().strip().encode("utf-8")).hexdigest()[:24]
    return DATA_DIR / "cache" / f"{item_id}_{digest}.json"


def collection_cache_path(item_id: str, question: str, sources: list[str], custom_domain: str) -> Path:
    key = json.dumps({
        "question": " ".join(question.casefold().split()),
        "sources": list(sources),
        "custom_domain": custom_domain.casefold().strip(),
    }, ensure_ascii=False, sort_keys=True)
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]
    return DATA_DIR / "cache" / f"collection_{item_id}_{digest}.json"


def load_collection_cache(item_id: str, question: str, sources: list[str],
                          custom_domain: str, ttl_seconds: int) -> dict[str, Any] | None:
    path = collection_cache_path(item_id, question, sources, custom_domain)
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        age = time.time() - float(payload.get("created_at", 0))
        if age < 0 or age > ttl_seconds:
            return None
        return payload
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return None


def save_collection_cache(item_id: str, question: str, sources: list[str],
                          custom_domain: str, documents: list[dict[str, Any]],
                          queries: list[str], diagnostics: list[dict[str, Any]]) -> None:
    path = collection_cache_path(item_id, question, sources, custom_domain)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "created_at": time.time(), "documents": documents,
        "queries": queries, "diagnostics": diagnostics,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def load_cached(item_id: str, query_key: str) -> list[dict[str, Any]] | None:
    path = cache_path(item_id, query_key)
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return None


def save_cached(item_id: str, query_key: str, docs: list[dict[str, Any]]) -> None:
    path = cache_path(item_id, query_key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(docs, ensure_ascii=False, indent=2), encoding="utf-8")
