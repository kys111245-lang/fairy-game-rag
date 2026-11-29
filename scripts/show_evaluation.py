"""Print the five recorded comparisons without calling a model or loading embeddings."""
import json
from pathlib import Path

def main():
    path = Path(__file__).resolve().parents[1] / "docs" / "evaluation.json"
    report = json.loads(path.read_text(encoding="utf-8"))
    cases = report["cases"]
    print(f"{report['game']} | 스토어 목록 {report['catalog']['games']}건")
    for row in cases:
        before, after = ("일치" if row[k] else "불일치" for k in
                         ("without_rag_keyword_proxy", "with_rag_keyword_proxy"))
        print(f"{row['question']} | {before} → {after}")
    for name, key in [("자료 없이", "without_rag_keyword_proxy"), ("RAG 적용", "with_rag_keyword_proxy")]:
        print(f"{name}: {sum(row[key] for row in cases)}/{len(cases)} (예상 키워드 포함)")

if __name__ == "__main__":
    main()
