from __future__ import annotations

import hashlib
import html
import ipaddress
import re
import socket
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

import requests
from ddgs import DDGS

from .settings import DATA_DIR


SOURCE_GROUPS = {
    "YouTube 공개 영상": ("youtube.com",),
    "HoYoLAB": ("hoyolab.com",),
    "Bilibili": ("bilibili.com",),
    "SKPORT": ("skport.com", "gryphline.com"),
    "인벤": ("inven.co.kr",),
    "디시인사이드": ("dcinside.com",),
    "나무위키": ("namu.wiki",),
    "루리웹": ("ruliweb.com",),
    "아카라이브": ("arca.live",),
    "게임 위키": ("fandom.com", "wiki.gg"),
}


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in {"script", "style", "noscript", "svg", "iframe"}:
            self.skip += 1
        elif tag in {"p", "br", "div", "li", "h1", "h2", "h3", "article"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript", "svg", "iframe"} and self.skip:
            self.skip -= 1
        elif tag in {"p", "li", "h1", "h2", "h3", "article"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.skip:
            self.parts.append(data)


def _valid_public_url(url: str, allowed_domains: tuple[str, ...]) -> bool:
    try:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            return False
        host = parsed.hostname.lower().rstrip(".")
        if allowed_domains and not any(host == d or host.endswith("." + d) for d in allowed_domains):
            return False
        try:
            ipaddress.ip_address(host)
            return False
        except ValueError:
            pass
        # Reject private/local DNS targets before fetching search results.
        for item in socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM):
            if not ipaddress.ip_address(item[4][0]).is_global:
                return False
        return True
    except (ValueError, OSError, socket.gaierror):
        return False


def _source_for(url: str, domains: tuple[str, ...]) -> str:
    host = (urlparse(url).hostname or "").lower()
    if not domains:
        return "일반 웹 검색 결과"
    if host == "youtube.com" or host.endswith(".youtube.com") or host == "youtu.be":
        return "YouTube 공개 영상"
    if host == "namu.wiki" or host.endswith(".namu.wiki"):
        return "나무위키(사용자 편집)"
    for name, roots in SOURCE_GROUPS.items():
        if any(host == d or host.endswith("." + d) for d in roots):
            return f"{name} 커뮤니티"
    return "외부 커뮤니티"


def _fetch_text(url: str, snippet: str, domains: tuple[str, ...]) -> str:
    if not _valid_public_url(url, domains):
        return snippet
    try:
        response = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (compatible; MobileGameArchive/1.0)"}, timeout=5, stream=True)
        response.raise_for_status()
        content_type = response.headers.get("content-type", "").lower()
        if "text/html" not in content_type:
            return snippet
        chunks = []
        size = 0
        for chunk in response.iter_content(65536):
            size += len(chunk)
            if size > 2_000_000:
                break
            chunks.append(chunk)
        raw = b"".join(chunks).decode(response.encoding or "utf-8", errors="replace")
        parser = _TextExtractor()
        parser.feed(raw)
        text = re.sub(r"\s+", " ", html.unescape(" ".join(parser.parts))).strip()
        if len(text) >= 250:
            return text[:12000]
    except (requests.RequestException, UnicodeError, ValueError):
        pass
    return snippet


def _youtube_channel(url: str) -> tuple[str, str, str]:
    """Return public YouTube oEmbed title/channel metadata when available."""
    try:
        response = requests.get(
            "https://www.youtube.com/oembed", params={"url": url, "format": "json"}, timeout=5
        )
        response.raise_for_status()
        data = response.json()
        return str(data.get("title", "")), str(data.get("author_name", "")), str(data.get("author_url", ""))
    except (requests.RequestException, ValueError):
        return "", "", ""


def _search_one(query: str, domains: tuple[str, ...], label: str) -> list[dict]:
    scoped = query if not domains else f"{query} " + " OR ".join(f"site:{domain}" for domain in domains)
    try:
        rows = DDGS(timeout=8).text(scoped, region="kr-kr", safesearch="moderate", max_results=3, backend="auto")
    except Exception:
        return []
    results = []
    for row in rows:
        url = str(row.get("href", "")).strip()
        if not _valid_public_url(url, domains):
            continue
        if label == "YouTube 공개 영상":
            parsed = urlparse(url)
            host = (parsed.hostname or "").lower()
            if host == "music.youtube.com" or not (
                parsed.path == "/watch" or parsed.path.startswith(("/live/", "/shorts/"))
                or host == "youtu.be"
            ):
                continue
        results.append({"title": str(row.get("title") or "외부 자료")[:300], "url": url,
                        "snippet": str(row.get("body") or "")[:1000], "requested_source": label})
    return results


def search_game_sources(game: dict, question: str, selected_sources: list[str], custom_domain: str = "",
                        alternative_queries: list[str] | None = None) -> list[dict]:
    """Search public result pages, fetch readable text when available, and keep source URLs."""
    requests_to_run: list[tuple[str, tuple[str, ...], str]] = []
    primary_query = f'"{game["title"]}" {question}'
    # Search a translated/expanded query on each selected domain as well as the
    # Korean question. Game community posts often use the official English title.
    query_variants = [primary_query]
    for query in alternative_queries or []:
        query = re.sub(r"\s+", " ", query).strip()
        if query and query.casefold() not in {q.casefold() for q in query_variants}:
            query_variants.append(query)
        if len(query_variants) >= 2:
            break
    for name in selected_sources:
        roots = SOURCE_GROUPS.get(name)
        if roots:
            requests_to_run.extend((query, (root,), name) for root in roots for query in query_variants)
    custom = re.sub(r"^https?://", "", custom_domain.strip().lower()).split("/")[0]
    if custom and "." in custom and not any(c in custom for c in " *@?#") and not custom.endswith((".local", ".localhost")):
        requests_to_run.extend((query, (custom,), custom) for query in query_variants)
    if "일반 웹" in selected_sources:
        requests_to_run.extend((query, (), "일반 웹") for query in query_variants)

    results_by_source: dict[str, list[tuple[dict, tuple[str, ...]]]] = {}
    with ThreadPoolExecutor(max_workers=min(8, max(1, len(requests_to_run)))) as pool:
        futures = [pool.submit(_search_one, query, domains, label) for query, domains, label in requests_to_run]
        # Map each future to its source scope; as_completed keeps the UI responsive.
        future_scopes = {f: (domains, label) for f, (_, domains, label) in zip(futures, requests_to_run)}
        # Preserve the user's source order so important sources are not dropped
        # when the result limit is reached due to whichever request finishes first.
        for future in futures:
            domains, _ = future_scopes[future]
            try:
                for result in future.result():
                    value = (result, domains)
                    bucket = results_by_source.setdefault(result.get("requested_source", ""), [])
                    if all(existing[0]["url"] != result["url"] for existing in bucket):
                        bucket.append(value)
            except Exception:
                continue

    docs = []
    # Round-robin sources so the first few enabled sites cannot crowd out all
    # later communities from the final evidence set.
    page_results = []
    selected_urls = set()
    source_names = list(dict.fromkeys(name for _, _, name in requests_to_run))
    for index in range(3):
        for name in source_names:
            bucket = results_by_source.get(name, [])
            if index < len(bucket):
                result = bucket[index]
                if result[0]["url"] not in selected_urls:
                    selected_urls.add(result[0]["url"])
                    page_results.append(result)
                    if len(page_results) >= 18:
                        break
        if len(page_results) >= 18:
            break
    with ThreadPoolExecutor(max_workers=min(8, max(1, len(page_results)))) as pool:
        futures = {pool.submit(_fetch_text, result["url"], result["snippet"], domains): (result, domains)
                   for result, domains in page_results}
        for future in futures:
            result, domains = futures[future]
            try:
                text = future.result()
            except Exception:
                text = result["snippet"]
            if len(text) < 80:
                continue
            video_title, channel_name, channel_url = ("", "", "")
            if domains and "youtube.com" in domains:
                video_title, channel_name, channel_url = _youtube_channel(result["url"])
                if video_title:
                    result["title"] = video_title
                if channel_name:
                    text = f"YouTube 채널명: {channel_name}\nYouTube 채널 링크: {channel_url}\n" + text
            docs.append({
                "doc_id": hashlib.sha256(result["url"].encode("utf-8")).hexdigest()[:24],
                "item_id": str(game["game_id"]), "title": result["title"], "url": result["url"],
                "text": f"검색어: {game['title']} {question}\n검색 결과 요약: {result['snippet']}\n페이지 내용: {text}",
                "channel_name": channel_name, "channel_url": channel_url,
                "source_type": _source_for(result["url"], domains),
            })
    return docs
