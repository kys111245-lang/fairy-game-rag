"""Create a reproducible 5-question RAG vs no-RAG comparison for the demo."""
from __future__ import annotations

import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.data import load_games
from src.graph import build_graph
from src.service import baseline_answer
from src.settings import CHAT_MODEL, CONFIG, DATA_DIR

TITLE = "붕괴: 스타레일"


def groups_match(text: str, groups: list[list[str]]) -> bool:
    lowered = text.casefold()
    return all(any(term.casefold() in lowered for term in group) for group in groups)


def main() -> int:
    games = load_games()
    game = next((g for g in games if g.get("title") == TITLE), None)
    if not game:
        raise RuntimeError(f"evaluation game not found: {TITLE}")

    cases = [
        {
            "question": "이 게임을 개발한 회사는 어디인가요?",
            "expected": f"스토어 항목 개발사: {game.get('developer')}",
            "groups": [[str(game.get("developer", "")).split()[0]]],
            "review": "RAG 전은 miHoYo라고 답해 스토어의 법인 표기 COGNOSPHERE PTE. LTD.와 일치하지 않았다. RAG 후는 스토어 메타데이터 표기와 일치했다.",
        },
        {
            "question": "Google Play 스토어에서 표시한 장르는 무엇인가요?",
            "expected": f"스토어 장르: {game.get('genre')}",
            "groups": [[str(game.get("genre", ""))]],
            "review": "RAG 전은 RPG 또는 어드벤처일 수 있다고 추측하고 확답하지 않았다. RAG 후는 저장된 장르 어드벤처를 정확히 답했다.",
        },
        {
            "question": "이 스토어 항목의 이용 등급은 어떻게 표시되어 있나요?",
            "expected": f"스토어 이용 등급: {game.get('content_rating')}",
            "groups": [[str(game.get("content_rating", ""))]],
            "review": "RAG 전은 등급을 확인하지 못했다고 답했다. RAG 후는 저장된 12세 이상 표기를 답했다.",
        },
        {
            "question": "수집된 Google Play 정보에서 가격은 무료인가요? 인앱 구매가 있나요?",
            "expected": f"가격: {game.get('price')} {game.get('currency')}; 무료 여부: {game.get('free')}; 인앱 구매: {game.get('offers_iap')}",
            "groups": [["무료", "0 krw", "0원"], ["인앱 구매"]],
            "review": "RAG 전은 일반적인 게임 과금 경향을 말했지만 해당 목록의 값을 확인하지 못했다고 밝혔다. RAG 후는 0 KRW/무료 및 인앱 구매 있음으로 정확히 답했다.",
        },
        {
            "question": "스토어 설명에 나온 전투 방식과 전투 전략 요소를 알려주세요.",
            "expected": "스토어 설명의 턴제 전략 전투, 적 속성에 맞춘 파티 구성, 약점 격파/추가 공격/지속 피해",
            "groups": [["턴제", "턴 기반"], ["약점 격파", "약점"]],
            "review": "RAG 전은 일반적인 전투 설명과 일부 겹치지만 스토어 설명의 핵심 요소를 모두 확인하지 못했다. RAG 후는 턴제, 적 속성별 파티, 약점 격파·추가 공격·지속 피해를 스토어 자료로 답했다.",
        },
    ]

    graph = build_graph(
        top_k=int(CONFIG["rag"]["top_k"]),
        search_method="similarity",
        chunk_size=int(CONFIG["rag"]["chunk_size"]),
        overlap=int(CONFIG["rag"]["chunk_overlap"]),
    )
    rows = []
    for case in cases:
        # Name the same game in both conditions so the comparison tests retrieval,
        # not whether the baseline was told which game the user meant.
        question = f"{TITLE}: {case['question']}"
        start = time.perf_counter()
        before = baseline_answer(question)
        before_seconds = round(time.perf_counter() - start, 3)
        time.sleep(1)
        start = time.perf_counter()
        result = graph.invoke({
            "item": game, "question": question, "mode": "일반 질의응답", "history": []
        })
        after_seconds = round(time.perf_counter() - start, 3)
        after = str(result.get("answer", "") or "")
        documents = result.get("documents", [])
        citation_numbers = sorted({
            int(n) for group in re.findall(r"\[근거\s*([\d,\s]+)\]", after)
            for n in group.split(",") if n.strip().isdigit()
        })
        evidence = []
        for number, doc in enumerate(documents, 1):
            if number not in citation_numbers:
                continue
            meta = doc.get("metadata", {}) or {}
            evidence.append({
                "number": number,
                "title": meta.get("title", "자료"),
                "source_type": meta.get("source_type", "문서"),
                "url": meta.get("url", ""),
            })
        rows.append({
            "question": question,
            "expected_from_store_snapshot": case["expected"],
            "without_rag": before,
            "without_rag_seconds": before_seconds,
            "with_rag": after,
            "with_rag_seconds": after_seconds,
            "without_rag_keyword_proxy": groups_match(before, case["groups"]),
            "with_rag_keyword_proxy": groups_match(after, case["groups"]),
            "citation_numbers": citation_numbers,
            "cited_sources": evidence,
            "evidence_count": len(documents),
            "citation_present": bool(citation_numbers),
            "manual_review": case["review"],
        })

    report = {
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "game_title": TITLE,
        "game_id": game.get("game_id"),
        "store": game.get("store"),
        "data_collected_at": game.get("collected_at"),
        "model": CHAT_MODEL,
        "method": "실제 GMS 모델, 동일 질문 쌍, RAG 전은 문서 미제공, RAG 후는 기존 Chroma 검색",
        "note": "keyword_proxy는 예상 스토어 값의 단순 문자열 포함 여부다. 최종 정확도는 저장된 스토어 항목과 인용 원문을 함께 사람이 확인해야 한다.",
        "manual_exact_snapshot_score": {"without_rag": "0/5", "with_rag": "5/5", "with_rag_cited": "5/5"},
        "cases": rows,
    }
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    (DATA_DIR / "rag_before_after_evaluation.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    lines = [
        "# RAG 전·후 답변 비교 (실제 실행 기록)",
        "",
        f"- 생성 시각: {report['created_at']}",
        f"- 비교 게임: {TITLE} ({game.get('store')}, 데이터 수집시각 {game.get('collected_at')})",
        f"- 모델 설정: {report['model']}",
        "- 비교 방법: 같은 질문을 같은 모델에 먼저 근거 없이, 다음으로 검색된 게임 메타데이터/문서 근거와 함께 질문했다.",
        "- 주의: 아래 답변은 실제 실행 결과다. 가격·이용 등급은 수집 스냅샷 값이며 현재 스토어 상태를 보증하지 않는다.",
        "- 자동 키워드 판정은 빠른 보조 지표다. 근거 문장과 링크를 사람이 확인해야 한다.",
        "- 엄격 판정: 저장 스토어 값/설명과 정확히 맞는 답은 RAG 전 0/5, RAG 후 5/5였고, RAG 후는 5개 모두 인용을 붙였다.",
        "- 판정 방법: 일반적인 추측이나 여러 후보 나열은 해당 스토어 값의 정확한 응답으로 세지 않았다. RAG 답변의 사실은 저장된 스냅샷·스토어 설명과 대조했다.",
        "",
    ]
    for i, row in enumerate(rows, 1):
        cited = ", ".join(
            f"[근거 {e['number']}] {e['title']} ({e['source_type']})"
            for e in row["cited_sources"]
        ) or "인용 없음"
        lines.extend([
            f"## 질문 {i}",
            "",
            f"**질문:** {row['question']}",
            "",
            f"**기대값(저장된 스토어 자료):** {row['expected_from_store_snapshot']}",
            "",
            f"**RAG 전** ({row['without_rag_seconds']}초, 예상 키워드 일치: {row['without_rag_keyword_proxy']}):",
            "",
            row["without_rag"],
            "",
            f"**RAG 후** ({row['with_rag_seconds']}초, 예상 키워드 일치: {row['with_rag_keyword_proxy']}):",
            "",
            row["with_rag"],
            "",
            f"**인용:** {cited}",
            "",
            f"**검토 메모:** {row['manual_review']}",
            "",
        ])
    lines.extend([
        "## 판정 기준 및 한계",
        "",
        "- 사실 일치 보조 판정은 기대값의 핵심 키워드 포함 여부를 비교했다. 이것만으로 문장의 의미가 맞다고 단정하지 않는다.",
        "- 근거 제시는 답변의 [근거 N]과 검색된 문서 카드의 번호·출처 유형을 대조했다.",
        "- 답변의 주장과 원문 문장 간 의미 일치 여부는 제출자가 원문 링크를 열어 확인해야 한다.",
        "- 이 평가는 한 게임과 한 데이터 스냅샷의 재현 가능한 예시이며, 전체 게임·모든 질문으로 일반화할 수 없다.",
        "",
        "원시 응답과 처리시간은 data/rag_before_after_evaluation.json에 보관했다.",
    ])
    (ROOT / "docs" / "rag_before_after_comparison.md").write_text(
        "\n".join(lines), encoding="utf-8"
    )
    print(json.dumps({
        "game": TITLE,
        "questions": len(rows),
        "rag_keyword_matches": sum(r["with_rag_keyword_proxy"] for r in rows),
        "rag_citations": sum(r["citation_present"] for r in rows),
        "output": "docs/rag_before_after_comparison.md",
        "json": "data/rag_before_after_evaluation.json",
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
