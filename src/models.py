from __future__ import annotations

from typing import TypedDict, Any


class Source(TypedDict, total=False):
    title: str
    url: str
    text: str
    source_type: str
    item_id: str
    doc_id: str


class RAGState(TypedDict, total=False):
    item: dict[str, Any]
    question: str
    mode: str
    history: list[dict[str, str]]
    documents: list[dict[str, Any]]
    answer: str
