"""Collect public game listings from Google Play and Galaxy Store.

Both source libraries read public store pages/endpoints and are unofficial.
This script never requests reviews, account data, or user identifiers.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
GAME_TARGET = 120
MINIMUM_GAMES = 100
GOOGLE_TERMS = [
    "모바일 RPG 게임", "모바일 퍼즐 게임", "모바일 전략 게임", "모바일 액션 게임",
    "모바일 캐주얼 게임", "모바일 시뮬레이션 게임",
]
GALAXY_CATEGORY_HINTS = ("role playing", "puzzle", "strategy", "action", "arcade", "racing", "card", "casual")


def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def key(text: str) -> str:
    value = unicodedata.normalize("NFKC", text).casefold()
    return re.sub(r"[^0-9a-z가-힣]", "", value)


def as_dict(obj: Any) -> dict[str, Any]:
    if isinstance(obj, dict):
        return obj
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    if hasattr(obj, "dict"):
        return obj.dict()
    if hasattr(obj, "json"):
        return obj.json()
    if hasattr(obj, "__dict__"):
        return vars(obj)
    return {}


def pick_game_fields(raw: dict[str, Any], source: str) -> dict[str, Any]:
    if source == "Google Play":
        app_id = raw.get("appId", "")
        title = raw.get("title", "").strip()
        url = raw.get("url") or f"https://play.google.com/store/apps/details?id={app_id}&hl=ko&gl=KR"
        return {
            "source_id": app_id, "title": title, "developer": raw.get("developer", ""),
            "genre": raw.get("genre", ""), "description": raw.get("description", ""),
            "summary": raw.get("summary", ""), "score": raw.get("score"),
            "ratings_count": raw.get("ratings"), "price": raw.get("price"),
            "currency": raw.get("currency", "KRW"), "free": raw.get("free"),
            "offers_iap": raw.get("offersIAP"), "content_rating": raw.get("contentRating", ""),
            "released": raw.get("released", ""), "updated": raw.get("updated"),
            "url": url, "country": "KR", "language": "ko",
        }
    guid = raw.get("guid", "")
    title = (raw.get("name") or raw.get("title") or "").strip()
    developer = raw.get("developer", "")
    if isinstance(developer, dict):
        developer = developer.get("name", "")
    return {
        "source_id": guid or raw.get("id", ""), "title": title, "developer": developer,
        "genre": raw.get("category_name", ""), "description": raw.get("description", ""),
        "summary": raw.get("release_notes", ""), "score": raw.get("average_rating"),
        "price": raw.get("price"), "discount_price": raw.get("discount_price"),
        "currency": raw.get("currency_symbol", ""), "is_discount": raw.get("is_discount"),
        "offers_iap": raw.get("iap_support"), "content_rating": raw.get("restricted_age", ""),
        "released": raw.get("release_date", ""), "updated": raw.get("update_date", ""),
        "url": f"https://galaxystore.samsung.com/detail/{guid}" if guid else "",
        "country": "unknown", "language": "store-default",
    }


def candidates_from_stores() -> list[dict[str, Any]]:
    # Bound public store requests because these unofficial clients do not
    # consistently configure request timeouts.
    import requests
    original_request = requests.sessions.Session.request
    def request_with_timeout(self, method, url, **kwargs):
        kwargs.setdefault("timeout", 12)
        return original_request(self, method, url, **kwargs)
    requests.sessions.Session.request = request_with_timeout

    from google_play_scraper import search
    from samsung_galaxy_store import SamsungGalaxyStore

    google: list[dict[str, Any]] = []
    for term in GOOGLE_TERMS:
        try:
            for row in search(term, lang="ko", country="kr", n_hits=35):
                if row.get("appId") and row.get("title"):
                    google.append({"source": "Google Play", "lookup_id": row["appId"], "listing": row})
        except Exception as exc:
            print(f"Google Play search skipped ({term}): {type(exc).__name__}", flush=True)
        time.sleep(0.4)

    galaxy: list[dict[str, Any]] = []
    store = SamsungGalaxyStore()
    original_category_request = store._get_category_apps_request
    def korea_category_request(category_id: str, start: int, end: int) -> str:
        payload = original_category_request(category_id, start, end)
        return (payload.replace(b'mcc="310"', b'mcc="450"')
                       .replace(b'mnc="03"', b'mnc="00"')
                       .replace(b'csc="MWD"', b'csc="KOO"')
                       .replace(b'lang="EN"', b'lang="KO"'))
    store._get_category_apps_request = korea_category_request
    try:
        categories = [c for c in store.get_categories(games=True)
                      if any(hint in str(getattr(c, "name", "")).casefold() for hint in GALAXY_CATEGORY_HINTS)]
    except Exception as exc:
        print(f"Galaxy Store categories unavailable: {type(exc).__name__}", flush=True)
        categories = []
    for category in categories[:8]:
        try:
            for row_obj in store.get_category_apps(category, start=1, end=35):
                row = as_dict(row_obj)
                if row.get("guid") and row.get("name") and row.get("content_type", "game") == "game":
                    galaxy.append({"source": "Galaxy Store", "lookup_id": row["guid"], "listing": row})
        except Exception as exc:
            print(f"Galaxy category skipped ({getattr(category, 'name', '')}): {type(exc).__name__}", flush=True)
        time.sleep(0.4)

    # Interleave the stores so the resulting catalogue is not dominated by one store.
    mixed: list[dict[str, Any]] = []
    for i in range(max(len(google), len(galaxy))):
        if i < len(google):
            mixed.append(google[i])
        if i < len(galaxy):
            mixed.append(galaxy[i])
    unique: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in mixed:
        title = row["listing"].get("title") or row["listing"].get("name") or ""
        normalized = key(title)
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        unique.append(row)
        if len(unique) >= GAME_TARGET * 2:
            break
    print(f"Candidate listings: Google Play={len(google)}, Galaxy Store={len(galaxy)}, unique={len(unique)}", flush=True)
    return unique


def get_full_listing(store: Any, candidate: dict[str, Any]) -> dict[str, Any]:
    source = candidate["source"]
    if source == "Google Play":
        from google_play_scraper import app
        return app(candidate["lookup_id"], lang="ko", country="kr")
    response = store.session.get(
        f"https://galaxystore.samsung.com/api/detail/{candidate['lookup_id']}", timeout=12
    )
    response.raise_for_status()
    payload = response.json()
    detail = payload.get("DetailMain") or {}
    local_price = detail.get("localPrice") or ""
    currency = local_price[0] if local_price and not local_price[0].isdigit() else "₩"
    price = re.sub(r"[^0-9.]", "", local_price) if local_price else ""
    return {
        "guid": payload.get("appId") or candidate["lookup_id"],
        "name": detail.get("contentName") or candidate["listing"].get("name", ""),
        "developer": detail.get("sellerName") or "",
        "category_name": candidate["listing"].get("category_name", ""),
        "description": detail.get("contentDescription") or "",
        "release_notes": detail.get("contentNewDescription") or "",
        "average_rating": detail.get("ratingNumber"),
        "price": price,
        "discount_price": detail.get("discountPrice", ""),
        "currency_symbol": currency,
        "is_discount": str(detail.get("discountFlag", "N")).upper() in {"Y", "1", "TRUE"},
        "iap_support": str(detail.get("itemPurchaseFlag", "N")).upper() in {"Y", "1", "TRUE"},
        "restricted_age": detail.get("limitAgeCd", ""),
        "release_date": candidate["listing"].get("release_date", ""),
        "update_date": detail.get("modifyDate", ""),
        "url": f"https://galaxystore.samsung.com/detail/{candidate['lookup_id']}",
        "country": "KR", "language": "ko",
    }


def collect() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    from samsung_galaxy_store import SamsungGalaxyStore

    store = SamsungGalaxyStore()
    games: list[dict[str, Any]] = []
    documents: list[dict[str, Any]] = []
    seen: set[str] = set()
    collected_at = now()
    for candidate in candidates_from_stores():
        if len(games) >= GAME_TARGET:
            break
        source = candidate["source"]
        try:
            raw = get_full_listing(store, candidate)
        except Exception as exc:
            raw = candidate["listing"]
            print(f"Details fallback ({source}): {type(exc).__name__}", flush=True)
        item = pick_game_fields(raw, source)
        if not item["title"]:
            item = pick_game_fields(candidate["listing"], source)
        normalized = key(item["title"])
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        game_id = hashlib.sha1(normalized.encode("utf-8")).hexdigest()[:12]
        item["description"] = html.unescape(re.sub(r"<[^>]+>", " ", item.get("description", "")))
        item["description"] = re.sub(r"\s+", " ", item["description"]).strip()
        item["description"] = re.split(r"문의하기|고객\s*센터|contact us", item["description"], flags=re.I)[0].strip()
        item["description"] = re.sub(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b", "", item["description"]).strip()
        item.update({
            "game_id": game_id, "platform": "Android", "store": source,
            "source_type": "공식 스토어 공개 목록(비공식 수집 도구)",
            "collected_at": collected_at,
        })
        item["index_text"] = "\n".join(str(v) for v in [
            f"게임명: {item['title']}", f"장르: {item.get('genre', '')}",
            f"개발사: {item.get('developer', '')}", f"플랫폼: Android / {source}",
            f"가격: {item.get('price', '')} {item.get('currency', '')}",
            f"인앱 구매: {item.get('offers_iap', '')}",
            f"이용 등급: {item.get('content_rating', '')}",
            f"설명: {item.get('description', '')[:3500]}",
        ] if v and not v.endswith(": "))
        listing = candidate.get("listing", {})
        item["store_listing"] = {
            "category": listing.get("category_name", ""),
            "discount_price": listing.get("discount_price", ""),
            "is_discount": listing.get("is_discount", False),
            "source_listing_id": listing.get("id", ""),
        } if source == "Galaxy Store" else {
            "category": listing.get("genre", ""),
            "source_listing_id": listing.get("appId", ""),
        }
        # Do not retain support contacts, developer personal data, or user reviews.
        games.append(item)
        body = "\n".join(x for x in [
            f"게임명: {item['title']}", f"개발사: {item.get('developer', '')}",
            f"장르: {item.get('genre', '')}", f"스토어 설명: {item.get('description', '')}",
            f"업데이트/새 소식: {item.get('summary', '')}",
            f"가격: {item.get('price', '')} {item.get('currency', '')}",
            f"인앱 구매: {item.get('offers_iap', '')}",
        ] if x and not x.endswith(": "))
        documents.append({
            "doc_id": f"store-{source.lower().replace(' ', '-')}-{game_id}",
            "item_id": game_id, "title": item["title"], "text": body,
            "source_url": item.get("url", ""), "source_type": item["source_type"],
            "store": source, "language": item.get("language"),
            "country": item.get("country"), "collected_at": collected_at,
            "last_updated": item.get("updated", ""),
        })
        if len(games) % 10 == 0:
            print(f"Enriched {len(games)} / {GAME_TARGET} games", flush=True)
        time.sleep(0.35)
    return games, documents


def main() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    games, documents = collect()
    if len(games) < MINIMUM_GAMES:
        raise SystemExit(f"Only {len(games)} games collected; need at least {MINIMUM_GAMES}. No incomplete dataset was written.")
    (DATA / "games.json").write_text(json.dumps(games, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    (DATA / "store_documents.json").write_text(json.dumps(documents, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    manifest = {
        "collected_at": now(), "games": len(games), "documents": len(documents),
        "sources": ["Google Play KR", "Samsung Galaxy Store KR request parameters (public listing endpoint)"],
        "collection_method": "Unofficial Python scrapers reading public store listings; no reviews or account data",
        "limitations": ["Store listings and rankings change", "Descriptions are store-provided, not independent gameplay guides", "Galaxy Store public response format may change"],
    }
    (DATA / "collection_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"Saved {len(games)} games and {len(documents)} linked store documents in {DATA}")


if __name__ == "__main__":
    main()
