from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from src.data import load_games, load_store_documents
from src.settings import DATA_DIR


def distribution(values: list[str]) -> list[dict[str, str | int | float]]:
    counts = Counter(value.strip() or "미분류" for value in values)
    total = sum(counts.values())
    return [
        {"name": name, "count": count, "share_percent": round(count / total * 100, 2) if total else 0}
        for name, count in counts.most_common()
    ]


def normalize_genre(value: str) -> str:
    key = value.strip().casefold()
    aliases = {
        "puzzle": "퍼즐", "퍼즐": "퍼즐",
        "action/adventure": "액션/어드벤처", "액션/어드벤처": "액션/어드벤처",
        "role-playing": "롤플레잉", "role playing": "롤플레잉", "rpg": "롤플레잉", "롤플레잉": "롤플레잉",
        "action": "액션", "액션": "액션", "adventure": "어드벤처", "어드벤처": "어드벤처",
        "strategy": "전략", "전략": "전략", "casual": "캐주얼", "캐주얼": "캐주얼",
        "education": "학습", "educational": "학습", "학습": "학습",
        "trivia": "퀴즈", "quiz": "퀴즈", "퀴즈": "퀴즈",
        "board": "보드", "보드": "보드", "simulation": "시뮬레이션", "시뮬레이션": "시뮬레이션",
    }
    return aliases.get(key, value.strip() or "미분류")


def main() -> int:
    games = load_games()
    docs = load_store_documents()
    ids = [str(game.get("game_id", "")).strip() for game in games]
    id_counts = Counter(ids)
    required = ("game_id", "title", "genre", "description", "url", "store")
    missing = {field: sum(not str(game.get(field, "")).strip() for game in games) for field in required}
    docs_by_id = Counter(str(doc.get("item_id", "")).strip() for doc in docs)
    game_id_set = {game_id for game_id in ids if game_id}
    orphan_docs = sum(not doc_id or doc_id not in game_id_set for doc_id in docs_by_id.elements())
    no_doc_games = sum(docs_by_id[game_id] == 0 for game_id in game_id_set)
    genres = distribution([str(game.get("genre", "")) for game in games])
    normalized_genres = distribution([normalize_genre(str(game.get("genre", ""))) for game in games])
    stores = distribution([str(game.get("store", "")) for game in games])
    source_types = distribution([str(doc.get("source_type", "스토어 문서")) for doc in docs])
    duplicate_ids = {key: count for key, count in id_counts.items() if key and count > 1}
    duplicate_titles = {key: count for key, count in Counter(str(g.get("title", "")).strip().casefold() for g in games).items() if key and count > 1}
    hhi = round(sum((row["count"] / len(games)) ** 2 for row in normalized_genres), 4) if games else 0

    report = {
        "audited_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "games": len(games), "store_documents": len(docs),
        "unique_game_ids": len(game_id_set), "duplicate_game_ids": duplicate_ids,
        "duplicate_titles_case_insensitive": duplicate_titles,
        "missing_required_fields": missing,
        "games_without_store_document": no_doc_games, "orphan_store_documents": orphan_docs,
        "stores": stores, "genres_raw_labels": genres, "genres_normalized": normalized_genres,
        "document_source_types": source_types,
        "genre_hhi_0_to_1": hhi,
        "genre_top_1_share_percent": normalized_genres[0]["share_percent"] if normalized_genres else 0,
        "genre_top_3_share_percent": round(sum(row["share_percent"] for row in normalized_genres[:3]), 2),
    }
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    (DATA_DIR / "collection_audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest_path = DATA_DIR / "collection_manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["validation"] = {
            "audited_at": report["audited_at"], "unique_game_ids": len(game_id_set),
            "duplicate_game_ids": len(duplicate_ids), "duplicate_titles": len(duplicate_titles),
            "missing_required_fields": missing, "games_without_store_document": no_doc_games,
            "orphan_store_documents": orphan_docs, "store_distribution": stores,
            "genre_distribution_raw_labels": genres,
            "genre_distribution_normalized": normalized_genres,
            "genre_top_1_share_percent": report["genre_top_1_share_percent"],
            "genre_top_3_share_percent": report["genre_top_3_share_percent"],
            "genre_hhi_0_to_1": hhi,
        }
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# 게임 데이터 수집·편중 감사", "",
        f"- 점검 시각: {report['audited_at']}",
        f"- 게임 항목: {len(games)}건 / 고유 ID {len(game_id_set)}개",
        f"- 연결 스토어 문서: {len(docs)}건 / 문서 없는 게임 {no_doc_games}개 / 연결되지 않은 문서 {orphan_docs}건",
        f"- 장르 편중 지표: 최다 장르 {report['genre_top_1_share_percent']}%, 상위 3개 장르 합계 {report['genre_top_3_share_percent']}%, HHI {hhi}",
        "", "## 스토어별 분포", "", "| 스토어 | 건수 | 비율 |", "|---|---:|---:|",
    ]
    lines.extend(f"| {r['name']} | {r['count']} | {r['share_percent']}% |" for r in stores)
    lines += ["", "## 장르별 분포 (표기 원본)", "", "| 장르 표기 | 건수 | 비율 |", "|---|---:|---:|"]
    lines.extend(f"| {r['name']} | {r['count']} | {r['share_percent']}% |" for r in genres)
    lines += ["", "## 장르별 분포 (영어·한국어 동의어 통합)", "", "| 통합 장르 | 건수 | 비율 |", "|---|---:|---:|"]
    lines.extend(f"| {r['name']} | {r['count']} | {r['share_percent']}% |" for r in normalized_genres)
    lines += ["", "## 문서 유형 분포", "", "| 출처 유형 | 문서 수 | 비율 |", "|---|---:|---:|"]
    lines.extend(f"| {r['name']} | {r['count']} | {r['share_percent']}% |" for r in source_types)
    lines += ["", "## 품질 검사", "", "| 검사 | 결과 |", "|---|---:|"]
    lines.extend(f"| `{field}` 누락 | {count}건 |" for field, count in missing.items())
    lines += [
        f"| 중복 게임 ID | {len(duplicate_ids)}개 |",
        f"| 대소문자 무시 중복 제목 | {len(duplicate_titles)}개 |",
        "", "## 해석", "",
        "스토어 비율은 이번 수집 결과 안에서 각 스토어가 차지하는 비중이며, 실제 전체 스토어 카탈로그의 대표성을 뜻하지 않습니다.",
        "장르 비율은 수집된 표본의 편중을 보여줍니다. 검색어·스토어 카테고리 범위가 제한되어 있으므로 전체 모바일 게임 시장의 장르 비율로 해석하지 않습니다.",
        "HHI는 장르별 점유율 제곱합(0~1)으로, 값이 클수록 일부 장르에 항목이 모여 있습니다. 이 값만으로 표본이 대표적이라고 판단하지 않습니다.",
    ]
    (DATA_DIR.parent / "docs").mkdir(parents=True, exist_ok=True)
    (DATA_DIR.parent / "docs" / "data_audit.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({key: report[key] for key in (
        "games", "store_documents", "unique_game_ids", "duplicate_game_ids",
        "missing_required_fields", "games_without_store_document", "orphan_store_documents",
        "stores", "genres_raw_labels", "genres_normalized", "document_source_types", "genre_top_1_share_percent",
        "genre_top_3_share_percent", "genre_hhi_0_to_1")}, ensure_ascii=False, indent=2))
    return 0 if len(games) >= 100 and not any(missing.values()) and not duplicate_ids and not no_doc_games and not orphan_docs else 1


if __name__ == "__main__":
    raise SystemExit(main())
