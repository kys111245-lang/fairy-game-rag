# Fairy | 출처를 확인하는 모바일 게임 검색

게임을 고르는 질문과 한 게임의 사실을 묻는 질문은 다릅니다. Fairy는 “퍼즐 게임을 찾고 있어”에는 **조건에 맞는 게임 목록**을, “이 게임의 전투 방식은 뭐야?”에는 **근거 번호와 원문 링크가 붙은 답변**을 보여 줍니다. SSAFY AI 코어 프로젝트 2회차에서 만든 RAG(검색 증강 생성) 서비스입니다.

![Fairy에서 게임과 질문 모드, 검색 자료를 고르는 화면](docs/screenshots/explore.webp)

[RAG 파이프라인 설계](docs/design/pipeline.md) · [웹 API 명세](docs/design/web-api.md) · [수집 데이터 분포와 한계](docs/design/data-audit.md) · [구현 코드](src/)

## 검색과 답변은 어떻게 연결되나

| 사용자의 질문 | Fairy의 처리 방식 |
| --- | --- |
| 조건에 맞는 게임을 찾을 때 | 스토어 메타데이터에서 후보를 검색하고 모델이 조건에 맞는 항목을 고릅니다. 명시한 장르는 원래 스토어의 장르 필드와 다시 대조합니다. |
| 한 게임에 대해 물을 때 | 선택한 게임 ID로 검색 범위를 좁히고 스토어 정보와 관련 문서를 가져옵니다. LangGraph에서 검색 → 답변 생성을 거치고, 웹 화면은 응답에 인용된 번호에 해당하는 원문 링크를 표시합니다. |

자료는 **1,000자**로 나누고 앞뒤 **200자**를 겹칩니다. 기본 설정에서는 게임의 메타데이터와 관련 문서 **최대 6개**를 사용합니다. [검색 코드](src/vectorstore.py) · [질의 흐름](src/graph.py) · [설정](config.toml)

| 답변에서 근거 확인 | 조건으로 게임 찾기 |
| --- | --- |
| ![게임 질문의 답변과 번호별 출처](docs/screenshots/answer-and-sources.webp) | ![자연어 조건 검색으로 반환된 게임 목록](docs/screenshots/filters.webp) |

## RAG를 쓰면 무엇이 달라졌나

제출 당시 수집한 스토어 목록은 **120개**(Galaxy Store 62개, Google Play 58개)였습니다. 그중 **붕괴: 스타레일** 한 게임의 등록 개발사·장르·이용 등급·가격·전투 방식에 대해 같은 질문을 자료 없이 한 번, 검색한 자료와 함께 한 번씩 보냈습니다.

| 당시 비교 기준 | 자료 없이 | RAG 적용 |
| --- | ---: | ---: |
| 답변에 예상한 스토어 값 또는 키워드가 포함된 문항 | 3/5 | 5/5 |

한 게임의 다섯 문항에서 측정한 **문자열 포함 여부**입니다. 전체 게임에 대한 정답률이나 인용의 정확성을 뜻하지 않습니다. [문항별 기록](docs/evaluation.json) · [평가 코드](scripts/evaluate_rag.py)

## 실행

**기록만 확인:** Python 3.11 이상에서 아래 명령으로 문항별 비교를 볼 수 있습니다. 패키지 설치나 API 키가 필요 없습니다.

```sh
python scripts/show_evaluation.py
```

**앱 실행:** 아래는 Windows PowerShell 기준입니다. `.env`에 실행자가 사용할 수 있는 GMS 키와 모델을 설정합니다. 웹 검색·스토어 수집은 네트워크가 필요하며, 스토어 원문·개인 키·로컬 벡터 DB는 저장소에 포함하지 않습니다.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item .env.example .env
# .env 설정 후
.\.venv\Scripts\python -m scripts.collect_games
.\.venv\Scripts\python -m scripts.index_data
.\.venv\Scripts\python -m streamlit run app.py
```

Streamlit 화면은 `http://localhost:8501`, 별도 HTML 화면은 `.\.venv\Scripts\python api_server.py` 실행 후 `http://localhost:8502`에서 열립니다. 재수집 시 게임·가격·검색 결과와 문서 수는 달라질 수 있습니다.
