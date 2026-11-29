# Fairy HTML/CSS/JavaScript 화면과 API

별도 화면은 `frontend/index.html`, `frontend/style.css`, `frontend/app.js`로 구성하고, `api_server.py`가 정적 파일과 JSON API를 같은 출처에서 제공합니다. 기본 Streamlit 화면은 기존처럼 8501 포트에서 실행하고, 별도 화면은 8502 포트를 사용합니다.

| 경로 | 요청 | 응답 |
|---|---|---|
| `GET /api/health` | 없음 | 실행 상태, 키 설정 여부(참/거짓만), 게임·색인 건수 |
| `GET /api/games` | 없음 | 게임 ID, 제목, 장르, 스토어, 원문 링크 |
| `POST /api/chat` | 게임 ID, 질문, 답변 모드, 외부 검색 사이트 | 답변, 인용 근거 번호·제목·유형·URL, 캐시 여부 |
| `POST /api/condition` | 자연어 조건 | 조건에 맞는 게임 후보 |

요청 본문은 32KB로 제한합니다. 질문과 조건 글자 수, 선택 게임 ID, 요청 자료 형식을 확인합니다. 잘못된 요청은 400, 설정·처리 오류는 일반 안내문과 함께 503 또는 500으로 반환합니다. API 키, 프롬프트 전문, 예외 추적은 응답에 담지 않습니다. 경로 이동은 허용하지 않고 로컬호스트에서만 서비스합니다.

제출 당시 HTTP 점검 결과는 [검증 기록](api-checks.json)에서 확인할 수 있습니다.
