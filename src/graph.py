from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from .llm import chat_model
from .models import RAGState
from .prompts import ANSWER_PROMPT
from .settings import CHAT_MODEL, EMBEDDING_MODEL
from .vectorstore import retrieve_documents


def build_graph(top_k: int = 6, search_method: str = "similarity", chunk_size: int = 1000, overlap: int = 200):
    def retrieve_node(state: RAGState) -> dict:
        docs = retrieve_documents(state["question"], state["item"], top_k, search_method, chunk_size, overlap)
        return {"documents": [d.model_dump() if hasattr(d, "model_dump") else {"page_content": d.page_content, "metadata": d.metadata} for d in docs]}

    def generate_node(state: RAGState) -> dict:
        docs = state.get("documents", [])
        context = "\n\n".join(
            f"[근거 {i}] [{d.get('metadata',{}).get('source_type','문서')}] {d.get('metadata',{}).get('title','항목 정보')}\n{d.get('page_content','')}"
            for i, d in enumerate(docs, 1)
        )
        history = "\n".join(f"{m.get('role')}: {m.get('content','')}" for m in state.get("history", [])[-8:])
        runtime_context = (
            f"대화 모델: {CHAT_MODEL}\n"
            f"임베딩 모델: {EMBEDDING_MODEL}\n"
            "자료 찾기: 선택한 게임의 스토어 설명은 기본 자료로 넣고, 질문에서 최대 4개의 검색어를 만들어 Wikipedia를 조회합니다. "
            "사용자가 선택한 공개 웹사이트와 일반 웹도 검색합니다. 공개 페이지 본문을 읽을 수 있으면 저장하고, 차단되거나 동적이면 검색 결과 요약만 저장합니다. "
            f"저장 문서는 청크 {chunk_size}자, 중복 {overlap}자로 나눈 뒤 선택 게임의 자료에서 {search_method} 방식으로 최대 {top_k}개를 찾고, 답변에 쓴 근거 번호와 원문 링크를 보여줍니다."
        )
        prompt = ANSWER_PROMPT.format(
            context=context or "(검색된 근거 없음)", runtime_context=runtime_context,
            question=state["question"], mode=state.get("mode", "일반 질의응답"))
        if history:
            prompt += f"\n\n이전 대화(문맥 파악에만 사용하고 사실 근거로 인용하지 말 것):\n{history}"
        result = chat_model().invoke(prompt)
        return {"answer": str(result.content or ""), "documents": docs}

    graph = StateGraph(RAGState)
    graph.add_node("retrieve", retrieve_node)
    graph.add_node("generate", generate_node)
    graph.add_edge(START, "retrieve")
    graph.add_edge("retrieve", "generate")
    graph.add_edge("generate", END)
    return graph.compile()
