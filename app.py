from __future__ import annotations

import re
import streamlit as st

from src.collection import collect_and_index
from src.data import collect_game_metadata, load_games, load_store_documents
from src.graph import build_graph
from src.llm import require_key
from src.pdf_ingest import pdf_to_documents
from src.service import baseline_answer, condition_search
from src.settings import CHAT_MODEL, CONFIG, EMBEDDING_MODEL, GMS_KEY
from src.vectorstore import collection_count, document_store, index_catalog, index_external_documents, metadata_store
from src.web_search import SOURCE_GROUPS


def citations(answer: str, docs: list[dict]) -> list[tuple[int, dict]]:
    nums = {int(n) for group in re.findall(r"\[근거\s*([\d,\s]+)\]", answer) for n in group.split(",") if n.strip().isdigit()}
    return [(i, doc) for i, doc in enumerate(docs, 1) if i in nums]


def show_sources(answer: str, docs: list[dict]) -> None:
    used = citations(answer, docs)
    if not used:
        st.caption("ⓘ 답변에 인용된 근거가 없습니다.")
        return
    with st.expander(f"답변에 사용한 근거 {len(used)}건"):
        for number, doc in used:
            meta = doc.get("metadata", {})
            title, url = meta.get("title", "자료"), meta.get("url", "")
            source_type = meta.get("source_type", "문서")
            link = f" · [원문]({url})" if url.startswith("http") else (f" · {url}" if url else "")
            channel_name, channel_url = meta.get("channel_name", ""), meta.get("channel_url", "")
            channel = f" · 채널 [{channel_name}]({channel_url})" if channel_name and channel_url.startswith("http") else ""
            st.markdown(f"**[근거 {number}] {title}** · `{source_type}`{channel}{link}")


st.set_page_config(page_title="Fairy | 모바일 게임 아카이브", page_icon="🧚", layout="wide")
with st.sidebar:
    st.markdown('<div class="fairy-brand">🧚 Fairy</div><div class="fairy-brand-sub">모바일 게임 지식 아카이브</div>', unsafe_allow_html=True)
    theme_mode = st.radio("화면 모드", ["☀️ 라이트", "🌙 다크"], horizontal=True, label_visibility="collapsed", key="theme_mode")
dark_mode = "다크" in theme_mode
palette = {
    "bg": "#22242A" if dark_mode else "#F6F7FC",
    "surface": "#2B2E35" if dark_mode else "#FFFFFF",
    "sidebar": "#272A31" if dark_mode else "#FBFBFF",
    "ink": "#E5E7EB" if dark_mode else "#20233A",
    "muted": "#B3B7C0" if dark_mode else "#747993",
    "border": "#3B3F48" if dark_mode else "#E8E9F2",
    "header": "rgba(34,36,42,.96)" if dark_mode else "rgba(246,247,252,.88)",
}
st.markdown(f"""
<style>
:root {{ --fairy-ink: {palette["ink"]}; --fairy-muted: {palette["muted"]}; --fairy-violet: #9A8FFF; --fairy-mint: #39C5A2; }}
[data-testid="stAppViewContainer"] {{ background: {palette["bg"]}; color: var(--fairy-ink); }}
[data-testid="stHeader"] {{ background: {palette["header"]}; }}
.block-container {{ max-width: 1440px; padding-top: 2rem; padding-bottom: 3rem; }}
[data-testid="stSidebar"] {{ background: {palette["sidebar"]}; border-right: 1px solid {palette["border"]}; }}
[data-testid="stSidebar"] h1, [data-testid="stSidebar"] h2, [data-testid="stSidebar"] h3 {{ color: var(--fairy-ink); }}
[data-testid="stMetric"], [data-testid="stChatMessage"], [data-testid="stExpander"], [data-testid="stVerticalBlockBorderWrapper"] {{ background: {palette["surface"]}; border: 1px solid {palette["border"]}; border-radius: 16px; }}
[data-testid="stMetric"] {{ padding: 12px 16px; }}
[data-testid="stTabs"] [role="tablist"] {{ gap: 10px; border-bottom: 1px solid {palette["border"]}; }}
[data-testid="stTabs"] button[role="tab"] {{ border-radius: 12px 12px 0 0; padding: .7rem 1rem; }}
[data-testid="stTabs"] button[aria-selected="true"] {{ color: var(--fairy-violet); border-bottom-color: var(--fairy-violet); }}
[data-testid="stChatMessage"] {{ padding: 1rem; }}
div[data-testid="stButton"] button[kind="primary"] {{ background: #7568E8; border-color: #7568E8; border-radius: 12px; color: white; }}
div[data-testid="stButton"] button {{ border-radius: 12px; }}
div[data-baseweb="select"] > div {{ border-radius: 12px; background: {palette["surface"]}; }}
[data-testid="stChatInput"] textarea {{ border-radius: 14px; }}
[data-testid="stTextInput"] input, [data-testid="stTextArea"] textarea, [data-testid="stChatInput"] textarea {{ background: {palette["surface"]}; color: var(--fairy-ink) !important; }}
[data-testid="stAppViewContainer"], [data-testid="stAppViewContainer"] [data-testid="stMarkdownContainer"], [data-testid="stAppViewContainer"] [data-testid="stWidgetLabel"], [data-testid="stAppViewContainer"] [data-testid="stCaptionContainer"], [data-testid="stAppViewContainer"] [data-testid="stMetricLabel"], [data-testid="stAppViewContainer"] [data-testid="stMetricValue"], [data-testid="stAppViewContainer"] [data-testid="stExpander"] summary, [data-testid="stSidebar"] {{ color: {palette["ink"]} !important; }}
[data-testid="stAppViewContainer"] [data-testid="stMarkdownContainer"] p, [data-testid="stAppViewContainer"] [data-testid="stMarkdownContainer"] li, [data-testid="stAppViewContainer"] label, [data-testid="stAppViewContainer"] [data-testid="stWidgetLabel"] p, [data-testid="stAppViewContainer"] [data-testid="stCaptionContainer"] p, [data-testid="stAppViewContainer"] [data-testid="stMetricLabel"], [data-testid="stAppViewContainer"] [data-testid="stMetricValue"] {{ color: {palette["ink"]} !important; }}
[data-testid="stAppViewContainer"] [data-testid="stCaptionContainer"] p {{ color: {palette["muted"]} !important; }}
[data-testid="stAppViewContainer"] a {{ color: {"#AFA5FF" if dark_mode else "#5145C5"} !important; }}
[data-testid="stAppViewContainer"] [data-testid="stTabs"] button[role="tab"] {{ color: {palette["muted"]} !important; }}
[data-testid="stAppViewContainer"] [data-testid="stTabs"] button[role="tab"][aria-selected="true"] {{ color: {"#B8AEFF" if dark_mode else "#5D52C6"} !important; }}
[data-testid="stAppViewContainer"] [data-baseweb="select"] > div, [data-testid="stAppViewContainer"] [data-testid="stTextInput"] input, [data-testid="stAppViewContainer"] [data-testid="stTextArea"] textarea, [data-testid="stAppViewContainer"] [data-testid="stChatInput"] textarea {{ background-color: {palette["surface"]} !important; color: {palette["ink"]} !important; border-color: {palette["border"]} !important; }}
[data-testid="stAppViewContainer"] input::placeholder, [data-testid="stAppViewContainer"] textarea::placeholder {{ color: {palette["muted"]} !important; opacity: 1; }}
[data-testid="stAppViewContainer"] [data-testid="stFileUploader"] section {{ background: {palette["surface"]} !important; border-color: {palette["border"]} !important; }}
[data-testid="stAppViewContainer"] [data-testid="stFileUploader"] section, [data-testid="stAppViewContainer"] [data-testid="stFileUploader"] section * {{ color: {palette["ink"]} !important; }}
[data-testid="stSidebar"] * {{ color: {palette["ink"]} !important; }}
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] p {{ color: {palette["muted"]} !important; }}
[data-testid="stSidebar"] [data-testid="stExpander"] {{ background: {palette["surface"]}; border-color: {palette["border"]}; }}
[data-testid="stExpander"] details > summary, [data-testid="stExpander"] details > summary * {{ background-color: {palette["surface"]} !important; color: {palette["ink"]} !important; }}
[data-testid="stAppViewContainer"] code {{ background: {palette["surface"]} !important; color: {"#D4CCFF" if dark_mode else "#5145C5"} !important; }}
[data-testid="stAppViewContainer"] div[data-testid="stButton"] button:not([kind="primary"]), [data-testid="stAppViewContainer"] [data-testid="stFileUploader"] button {{ background: {palette["surface"]} !important; color: {palette["ink"]} !important; border-color: {palette["border"]} !important; }}
[data-testid="stAppViewContainer"] [data-testid="stChatInput"] {{ background: {palette["surface"]} !important; border: 1px solid {palette["border"]} !important; border-radius: 16px !important; }}
[data-testid="stAppViewContainer"] [data-testid="stChatInput"] textarea {{ background: {palette["surface"]} !important; color: {palette["ink"]} !important; }}
[data-testid="stAppViewContainer"] input[aria-autocomplete="list"] {{ background: {palette["surface"]} !important; color: {palette["ink"]} !important; border-color: {palette["border"]} !important; }}
[data-testid="stAppViewContainer"] [role="combobox"] {{ background: {palette["surface"]} !important; color: {palette["ink"]} !important; border-color: {palette["border"]} !important; }}
[data-testid="stAppViewContainer"] [data-testid="stSelectbox"] [role="group"], [data-testid="stAppViewContainer"] [data-testid="stMultiSelect"] [role="group"] {{ background: {palette["surface"]} !important; border-color: {palette["border"]} !important; }}
[data-testid="stAppViewContainer"] [data-testid="stSelectbox"] button, [data-testid="stAppViewContainer"] [data-testid="stMultiSelect"] button {{ background: {palette["surface"]} !important; color: {palette["ink"]} !important; }}
[data-testid="stAppViewContainer"] [data-testid="stChatInput"] > div {{ background: {palette["surface"]} !important; }}
[data-testid="stAppViewContainer"] [data-testid="stMultiSelect"] [data-baseweb="tag"] {{ background-color: {"#45424D" if dark_mode else "#7568E8"} !important; color: #F4F5F7 !important; border-color: transparent !important; }}
[data-testid="stAppViewContainer"] [role="listbox"], [data-testid="stAppViewContainer"] [role="option"] {{ background-color: {palette["surface"]} !important; color: {palette["ink"]} !important; }}
[data-testid="stAppViewContainer"] [role="option"]:hover {{ background-color: {palette["border"]} !important; }}
.fairy-brand {{ color: var(--fairy-ink); font-size: 2rem; font-weight: 850; letter-spacing: -.04em; padding: .35rem 0 0; }}
.fairy-brand-sub {{ color: var(--fairy-muted); font-size: .82rem; margin: -.15rem 0 .7rem; }}
.fairy-kicker {{ color: {"#B8AEFF" if dark_mode else "#5D52C6"}; font-size: .82rem; font-weight: 800; letter-spacing: .14em; text-transform: uppercase; }}
.fairy-title {{ color: var(--fairy-ink); font-size: 2.35rem; font-weight: 800; line-height: 1.15; margin: .35rem 0 .4rem; }}
.fairy-subtitle {{ color: var(--fairy-muted); font-size: 1rem; margin-bottom: 1.4rem; }}
</style>
""", unsafe_allow_html=True)
st.markdown('<div class="fairy-kicker">FAIRY · GAME KNOWLEDGE ARCHIVE</div><div class="fairy-title">게임 탐험을 더 똑똑하게</div><div class="fairy-subtitle">게임을 찾고, 스토어와 공개 자료를 근거로 답을 확인하세요.</div>', unsafe_allow_html=True)

games = load_games()
if not games:
    st.warning("게임 목록이 아직 없습니다. 먼저 공개 스토어 목록을 수집하세요.")
    if not GMS_KEY:
        st.info("스토어 데이터 수집은 키 없이 됩니다. 벡터 색인과 AI 답변에는 `.env`의 GMS_KEY가 필요합니다.")
    if st.button("Google Play·Galaxy Store에서 게임 목록 수집", type="primary"):
        try:
            with st.status("스토어의 공개 게임 목록을 수집합니다...", expanded=True) as status:
                games = collect_game_metadata()
                status.update(label=f"게임 {len(games)}개와 연결 문서 수집 완료", state="complete")
            if GMS_KEY:
                require_key()
                metadata_count, doc_count = index_catalog(games, load_store_documents(), chunk_size=int(CONFIG["rag"]["chunk_size"]), overlap=int(CONFIG["rag"]["chunk_overlap"]))
                st.success(f"수집과 색인을 마쳤습니다. 게임 {metadata_count}개 · 문서 청크 {doc_count}개")
            else:
                st.success("수집이 끝났습니다. `.env`에 GMS 키를 넣으면 색인할 수 있습니다.")
            st.rerun()
        except Exception as exc:
            st.error(f"수집에 실패했습니다: {type(exc).__name__}. 인터넷 연결이나 스토어 응답을 확인하세요.")
    st.stop()
if len(games) < int(CONFIG["data"]["minimum_games"]):
    st.warning(f"현재 확보된 항목은 {len(games)}건입니다. 명세서 기준 100건 이상이 필요합니다. 분류 범위를 보강하세요.")

if st.session_state.get("pending_game_id"):
    st.session_state["selected_game"] = st.session_state.pop("pending_game_id")

if "histories" not in st.session_state:
    st.session_state.histories = {}
if "search_results" not in st.session_state:
    st.session_state.search_results = []

with st.sidebar:
    with st.expander("프로젝트 상태", expanded=True):
        st.caption(f"대화 모델: `{CHAT_MODEL}`")
        st.caption(f"임베딩 모델: `{EMBEDDING_MODEL}`")
        if not GMS_KEY:
            st.info("GMS API 키가 없습니다. 프로젝트 폴더의 .env에 GMS_KEY를 설정한 뒤 앱을 다시 실행하세요.")
        try:
            meta_count = collection_count(metadata_store())
            doc_count = collection_count(document_store())
            st.metric("게임 메타데이터", meta_count)
            st.metric("외부 문서 청크", doc_count)
            if GMS_KEY and (meta_count == 0 or doc_count == 0):
                st.info("색인 자료가 없습니다. 데이터 관리에서 메타데이터를 색인하거나 먼저 질문해 자료를 수집하세요.")
        except Exception:
            if GMS_KEY:
                st.warning("색인 상태를 확인하지 못했습니다. GMS 설정과 Chroma 저장소를 확인하세요.")
    with st.expander("검색 설정", expanded=False):
        chunk_size = st.slider("청크 크기", 300, 1800, int(CONFIG["rag"]["chunk_size"]), 100)
        overlap = st.slider("청크 중복 길이", 0, min(500, chunk_size - 1), int(CONFIG["rag"]["chunk_overlap"]), 50)
        top_k = st.slider("근거 수 Top-k", 2, 12, int(CONFIG["rag"]["top_k"]))
        search_method = st.radio("검색 방식", ["similarity", "mmr"], format_func=lambda x: "유사도 검색" if x == "similarity" else "MMR 다양성 검색")
    with st.expander("데이터 관리", expanded=False):
        if st.button("스토어 데이터 새로 받기", use_container_width=True):
            try:
                with st.spinner("Google Play와 Galaxy Store 공개 목록을 수집합니다..."):
                    games = collect_game_metadata()
                st.success(f"게임 {len(games)}개 수집 완료. 다시 색인하세요.")
                st.rerun()
            except Exception as exc:
                st.error(f"수집 실패: {type(exc).__name__}")
        if st.button("메타데이터 다시 색인", use_container_width=True):
            try:
                require_key()
                with st.spinner("게임 메타데이터를 색인합니다..."):
                    metadata_count, docs_count = index_catalog(games, load_store_documents(), chunk_size, overlap)
                st.success(f"색인 완료: 게임 {metadata_count}개 · 문서 청크 {docs_count}개")
            except Exception:
                st.error("색인에 실패했습니다. GMS 설정과 연결을 확인하세요.")

games_by_id = {str(g["game_id"]): g for g in games}
game_options = list(games_by_id.keys())
with st.container(border=True):
    select_col, detail_col = st.columns([1.15, 2.4])
    with select_col:
        selected_id = st.selectbox("질문할 게임", game_options, format_func=lambda gid: games_by_id[gid]["title"], key="selected_game")
    game = games_by_id[selected_id]
    with detail_col:
        st.markdown(f"### 🎮 {game['title']}")
        st.caption(f"{game.get('genre', '장르 미분류')}  ·  {game.get('store', '')}  ·  수집일 {game.get('collected_at', '기록 없음')}")
        if game.get("url", "").startswith("http"):
            st.markdown(f"[스토어 정보 보기 ↗]({game['url']})")
st.caption("가격·할인·이벤트는 수집 시점에 따라 달라질 수 있어요. 결제 전 스토어 원문을 확인하세요.")
if game.get("is_discount") or game.get("store_listing", {}).get("is_discount"):
    st.info(f"스토어 수집 시 할인 표시가 확인됐습니다. 가격은 수집 시점 기준이며 결제 전 스토어에서 다시 확인하세요. ({game.get('collected_at', '')})")

if selected_id not in st.session_state.histories:
    st.session_state.histories[selected_id] = []
messages = st.session_state.histories[selected_id]

tab_chat, tab_discover, tab_compare, tab_about = st.tabs(["💬 게임에 질문", "🔎 게임 찾기", "🧪 답변 비교", "ℹ️ 사이트 정보"])

with tab_chat:
    st.markdown("#### 게임에 대해 무엇이 궁금하세요?")
    st.caption("게임 정보, 업데이트, 공략을 물어보고 답변 아래 근거에서 원문을 확인할 수 있어요.")
    feature = st.selectbox("답변 방식", ["일반 질의응답", "초보자 시작 가이드", "게임 운영·업데이트 요약"], key="feature_mode")
    web_options = list(SOURCE_GROUPS) + ["일반 웹"]
    preferred_web_sources = ["HoYoLAB", "Bilibili", "SKPORT", "인벤", "게임 위키", "일반 웹"]
    default_web_sources = [source for source in preferred_web_sources if source in web_options]
    with st.container(border=True):
        st.markdown("#### 🔎 검색 자료")
        site_col, pdf_col = st.columns([1.35, 1])
        with site_col:
            web_sources = st.multiselect(
            "함께 검색할 사이트",
            web_options,
            default=default_web_sources,
            help="커뮤니티 글은 이용자 작성 공략·경험담·의견으로 표시합니다. YouTube는 공개 영상 제목·요약을 검색하며 전체 자막이나 공식 인증 여부는 확인하지 않습니다.",
            )
            custom_domain = st.text_input("직접 추가할 사이트 (선택)", placeholder="예: arknights.wiki 또는 example.com")
        with pdf_col:
            uploaded_pdf = st.file_uploader("이 게임의 PDF 자료 추가", type=["pdf"], key=f"pdf_{selected_id}")
            if uploaded_pdf and st.button("PDF 자료 색인", key=f"index_pdf_{selected_id}"):
                try:
                    require_key()
                    docs = pdf_to_documents(uploaded_pdf.name, uploaded_pdf.getvalue(), selected_id)
                    count = index_external_documents(selected_id, docs, chunk_size, overlap)
                    st.success(f"PDF {len(docs)}쪽 처리 완료 · 외부 문서 청크 {count}건")
                except Exception:
                    st.error("PDF 색인에 실패했습니다. 스캔 이미지 PDF는 글자를 읽지 못할 수 있습니다.")

    for message in messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
            if message["role"] == "assistant":
                show_sources(message["content"], message.get("sources", []))

    question = st.chat_input(f"{game['title']}에 대해 질문하세요")
    if question:
        messages.append({"role": "user", "content": question})
        with st.chat_message("user"):
            st.markdown(question)
        with st.chat_message("assistant"):
            try:
                require_key()
                trace = []
                with st.status("관련 문서를 찾고 색인합니다...", expanded=True) as status:
                    docs, queries = collect_and_index(game, question, chunk_size, overlap, web_sources, custom_domain, trace)
                    status.write("검색어: " + " · ".join(queries))
                    for entry in trace:
                        if entry.get("cache") == "hit":
                            status.write(f"같은 질문의 저장된 조사 결과를 재사용했습니다. (자료 {entry.get('document_count', 0)}건)")
                        elif entry.get("candidates"):
                            kept = [f"{c['number']}. {c['title']}" for c in entry["candidates"] if c.get("selected")]
                            dropped = [f"{c['number']}. {c['title']}" for c in entry["candidates"] if not c.get("selected")]
                            status.write("선택한 후보: " + (" · ".join(kept) if kept else "없음"))
                            status.write("제외한 후보: " + (" · ".join(dropped) if dropped else "없음"))
                        elif "web_document_count" in entry:
                            status.write(f"선택한 외부 출처에서 자료 {entry['web_document_count']}건을 찾았습니다.")
                    status.write("자료: " + (" · ".join(f"{d['title']} ({d.get('source_type','자료')})" for d in docs) if docs else "자료 없음"))
                    status.update(label=f"스토어·위키·선택한 외부 사이트에서 자료 {len(docs)}건 확보 및 색인 완료", state="complete")
                with st.spinner("근거를 검색하고 답변을 생성합니다..."):
                    pipeline = build_graph(top_k=top_k, search_method=search_method, chunk_size=chunk_size, overlap=overlap)
                    result = pipeline.invoke({"item": game, "question": question, "mode": feature, "history": messages[:-1]})
                answer, sources = result.get("answer", ""), result.get("documents", [])
                if answer:
                    st.markdown(answer)
                    show_sources(answer, sources)
                    if not sources:
                        st.info("색인된 근거가 없습니다. 자료를 추가하거나 다시 색인하세요.")
                    messages.append({"role": "assistant", "content": answer, "sources": sources})
                else:
                    st.warning("답변을 생성하지 못했습니다.")
            except Exception:
                st.error("처리에 실패했습니다. GMS 키, 색인 상태, 인터넷 연결을 확인하세요. 상세 오류는 화면에 표시하지 않습니다.")
        st.session_state.histories[selected_id] = messages
    if st.button("이 게임 대화 지우기", key=f"clear_{selected_id}"):
        st.session_state.histories[selected_id] = []
        st.rerun()

with tab_discover:
    st.markdown("자연어 조건으로 게임 메타데이터를 검색합니다. 조건에 명시된 내용만 결과에 포함합니다.")
    if not GMS_KEY:
        st.info("조건 검색에는 GMS API 키가 필요합니다. 프로젝트 폴더의 .env에 GMS_KEY를 설정하세요.")
    condition = st.text_input("찾고 싶은 게임 조건", placeholder="예: 한국어를 지원하고 협동 플레이가 가능한 모바일 RPG")
    if st.button("조건에 맞는 게임 찾기", type="primary") and condition.strip():
        try:
            require_key()
            with st.spinner("후보 게임을 찾고 조건에 맞는지 확인합니다..."):
                st.session_state.search_results = condition_search(condition, limit=50)
        except Exception:
            st.error("조건 검색에 실패했습니다. 데이터와 GMS 연결을 확인하세요.")
    results = st.session_state.search_results
    if condition and not results:
        st.info("조건에 맞는 게임을 찾지 못했습니다. 표현을 바꿔 다시 검색해 보세요.")
    for result in results:
        with st.container(border=True):
            st.markdown(f"### {result['title']}")
            st.write(result["description"][:450] + "…")
            st.link_button("원문 확인", result["url"] or "https://ko.wikipedia.org/")
            if st.button("이 게임으로 질문하기", key=f"choose_{result['game_id']}"):
                st.session_state.pending_game_id = str(result["game_id"])
                st.rerun()

with tab_compare:
    st.markdown("같은 질문에 대해 일반 LLM 답변과 RAG 답변을 나란히 비교합니다. 제출용 품질 평가에서는 대표 질문 5개 이상을 직접 기록하세요.")
    compare_q = st.text_input("비교할 대표 질문", key="compare_question")
    if st.button("RAG 전후 비교", key="compare_run") and compare_q.strip():
        try:
            require_key()
            left, right = st.columns(2)
            with left:
                st.markdown("#### RAG 사용 전")
                with st.spinner("일반 답변 생성 중..."):
                    st.write(baseline_answer(compare_q))
            with right:
                st.markdown("#### RAG 사용 후")
                with st.spinner("근거 수집과 RAG 답변 생성 중..."):
                    collect_and_index(game, compare_q, chunk_size, overlap, web_sources, custom_domain)
                    result = build_graph(top_k, search_method, chunk_size, overlap).invoke({"item": game, "question": compare_q, "mode": "일반 질의응답"})
                    st.write(result.get("answer", ""))
                    show_sources(result.get("answer", ""), result.get("documents", []))
        except Exception:
            st.error("비교 실행에 실패했습니다. 설정과 색인 상태를 확인하세요.")

with tab_about:
    st.markdown("### Fairy 소개")
    st.write("Fairy는 모바일 게임 정보를 찾고, 수집한 문서를 근거로 질문에 답하는 게임 지식 아카이브입니다.")
    info1, info2 = st.columns(2)
    with info1:
        st.markdown("#### 데이터와 출처")
        st.write("게임 목록과 설명은 Google Play 한국 스토어와 Galaxy Store의 공개 정보를 수집해 연결합니다. Wikipedia와 공개 웹 검색 결과, 사용자가 추가한 PDF도 게임별 자료로 활용합니다.")
        st.write("커뮤니티 자료는 작성자 개인의 공략·경험·의견일 수 있습니다. 이벤트·할인·결제 정보는 답변에 연결된 원문에서 확인하세요. PDF는 사용 권한이 있는 자료만 추가해 주세요.")
    with info2:
        st.markdown("#### AI와 검색 방식")
        st.write(f"대화 모델: `{CHAT_MODEL}` · 임베딩 모델: `{EMBEDDING_MODEL}`")
        st.write("선택한 게임 및 질문에 맞는 공개 자료를 검색하고, 문서를 청크로 나누어 벡터 색인에 저장한 뒤 관련성이 높은 근거를 찾아 답변을 생성합니다.")
        st.write(f"현재 청크 크기 {CONFIG['rag']['chunk_size']}자 · 중복 {CONFIG['rag']['chunk_overlap']}자 · 기본 Top-k {CONFIG['rag']['top_k']}. API 키는 로컬 `.env`에서 읽습니다.")
    st.caption("사이트 정보는 구현된 자료 수집 범위를 설명합니다. 검색 대상이나 웹사이트 제공 방식에 따라 수집되지 않는 페이지가 있을 수 있습니다.")
