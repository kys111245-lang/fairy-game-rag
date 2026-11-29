"""Small same-origin JSON API for Fairy's optional HTML/CSS/JS interface."""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from src.collection import collect_and_index
from src.data import load_games
from src.graph import build_graph
from src.llm import require_key
from src.service import condition_search
from src.settings import CONFIG, GMS_KEY
from src.vectorstore import collection_count, document_store, metadata_store

ROOT = Path(__file__).resolve().parent
FRONTEND = ROOT / "frontend"
MAX_BODY = 32_000
ALLOWED_STATIC = {"/", "/index.html", "/style.css", "/app.js"}


class FairyHandler(BaseHTTPRequestHandler):
    server_version = "FairyAPI/1.0"

    def log_message(self, fmt: str, *args) -> None:
        # Avoid writing user questions or request payloads into server logs.
        super().log_message(fmt, *args)

    def _json(self, status: int, payload: dict) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length < 1 or length > MAX_BODY:
            raise ValueError("요청 크기가 올바르지 않습니다.")
        try:
            parsed = json.loads(self.rfile.read(length))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ValueError("JSON 요청 형식이 올바르지 않습니다.") from exc
        if not isinstance(parsed, dict):
            raise ValueError("요청은 JSON 객체여야 합니다.")
        return parsed

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path == "/api/health":
            try:
                counts = {"games": len(load_games()),
                          "metadata": collection_count(metadata_store()) if GMS_KEY else 0,
                          "document_chunks": collection_count(document_store()) if GMS_KEY else 0}
            except Exception:
                counts = {"games": len(load_games()), "metadata": None, "document_chunks": None}
            return self._json(200, {"ok": True, "api_key_configured": bool(GMS_KEY), "counts": counts})
        if path == "/api/games":
            games = [{"game_id": str(g.get("game_id", "")), "title": g.get("title", "게임"),
                      "genre": g.get("genre", "장르 미분류"), "store": g.get("store", ""),
                      "url": g.get("url", ""), "description": g.get("description", "")}
                     for g in load_games()]
            return self._json(200, {"games": games})
        if path in ALLOWED_STATIC:
            file = FRONTEND / ("index.html" if path == "/" else path.lstrip("/"))
            try:
                data = file.read_bytes()
            except OSError:
                return self._json(404, {"error": "화면 파일을 찾을 수 없습니다."})
            self.send_response(200)
            content_type = {".html": "text/html", ".css": "text/css", ".js": "text/javascript"}.get(
                file.suffix.lower(), "application/octet-stream")
            self.send_header("Content-Type", content_type + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)
            return
        self._json(404, {"error": "요청한 경로가 없습니다."})

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        try:
            body = self._body()
            if path == "/api/chat":
                return self._chat(body)
            if path == "/api/condition":
                return self._condition(body)
            self._json(404, {"error": "요청한 경로가 없습니다."})
        except ValueError as exc:
            self._json(400, {"error": str(exc)})
        except RuntimeError as exc:
            # Return configured-user guidance, never exception details or secrets.
            message = str(exc)
            if "GMS_KEY" in message:
                self._json(503, {"error": "AI 키가 설정되지 않았습니다. 프로젝트의 .env 설정을 확인하세요."})
            else:
                self._json(503, {"error": "요청을 처리할 수 없습니다. 설정과 색인 상태를 확인하세요."})
        except Exception:
            self._json(500, {"error": "요청 처리 중 오류가 발생했습니다. 잠시 후 다시 시도하세요."})

    def _chat(self, body: dict) -> None:
        game_id = str(body.get("game_id", ""))
        question = str(body.get("question", "")).strip()
        if not 1 <= len(question) <= 3000:
            return self._json(400, {"error": "질문은 1~3000자로 입력하세요."})
        games = {str(g.get("game_id")): g for g in load_games()}
        game = games.get(game_id)
        if not game:
            return self._json(400, {"error": "게임 목록에서 게임을 선택하세요."})
        require_key()
        sources = body.get("web_sources", [])
        if not isinstance(sources, list) or any(not isinstance(x, str) for x in sources):
            return self._json(400, {"error": "검색 사이트 선택 형식이 올바르지 않습니다."})
        custom_domain = str(body.get("custom_domain", ""))[:200]
        chunk_size = int(CONFIG["rag"]["chunk_size"])
        overlap = int(CONFIG["rag"]["chunk_overlap"])
        trace: list[dict] = []
        docs, _ = collect_and_index(game, question, chunk_size, overlap, sources, custom_domain, trace)
        result = build_graph(top_k=int(CONFIG["rag"]["top_k"]), search_method="similarity",
                             chunk_size=chunk_size, overlap=overlap).invoke(
            {"item": game, "question": question, "mode": str(body.get("mode", "일반 질의응답"))[:80], "history": []})
        answer = str(result.get("answer", ""))
        used_docs = result.get("documents", [])
        citations = []
        import re
        used = {int(n) for group in re.findall(r"\[근거\s*([\d,\s]+)\]", answer)
                for n in group.split(",") if n.strip().isdigit()}
        for n, doc in enumerate(used_docs, 1):
            if n not in used:
                continue
            meta = doc.get("metadata", {})
            citations.append({"number": n, "title": meta.get("title", "게임 자료"),
                              "source_type": meta.get("source_type", "문서"),
                              "url": meta.get("url", "")})
        return self._json(200, {"answer": answer, "citations": citations,
                                "collection_cache": next((x.get("cache") for x in trace if "cache" in x), "unknown"),
                                "collected_document_count": len(docs)})

    def _condition(self, body: dict) -> None:
        query = str(body.get("query", "")).strip()
        if not 2 <= len(query) <= 500:
            return self._json(400, {"error": "검색 조건은 2~500자로 입력하세요."})
        require_key()
        results = condition_search(query, limit=40)[:20]
        return self._json(200, {"results": results})


def main() -> None:
    host = "127.0.0.1"
    port = 8502
    server = ThreadingHTTPServer((host, port), FairyHandler)
    print(f"Fairy front end: http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
