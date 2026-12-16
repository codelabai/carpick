# carpick — 작업 인계 문서

중고차 구매 판정 멀티에이전트 플랫폼. 라이브: https://carpick.streamlit.app · 포트폴리오: `index.html`(GitHub Pages).

## 실행 · 검증

- 실행: `run.bat` 또는 `streamlit run ui/app.py --server.port 8501` — 인가 서버(:8051)·API(:8050)·제휴사 A2A(:8052 누리캐피탈 · :8053 다온손해보험)는 화면이 자동으로 띄운다(boot_api, `app/` 코드 해시가 다르면 그 포트의 서버를 **죽이고** 재기동).
- **같은 PC 에서 형제 프로젝트(trippick 등)가 8050~8053·8501 을 쓰고 있으면** 포트를 바꿔 띄울 것 — 그대로 띄우면 boot_api 가 남의 서버를 종료한다:
  `API_URL=http://127.0.0.1:8150 AS_URL=http://127.0.0.1:8151 CAPITAL_URL=http://127.0.0.1:8152 INSURANCE_URL=http://127.0.0.1:8153 streamlit run ui/app.py --server.port 8601`
- 테스트: `PYTHONUTF8=1 .venv/Scripts/python -m pytest tests/ -q` (93개, 약 55초). conftest 가 시험마다 실행 원장·체크포인트를 비운다 — 한 고객은 같은 매물에 활성 판정을 하나만 가질 수 있어서(중복 시 409), 앞 시험의 진행 중 판정이 뒤 시험을 막지 않게 하려는 격리다.
- 린트: `.venv/Scripts/python -m pyflakes ui/ app/ eval/ tests/`
- 평가: `PYTHONUTF8=1 .venv/Scripts/python -m eval.run_eval` — 시간 수치만 바뀌었으면 커밋하지 말 것.
- 상태 초기화: 로컬은 서버 끄고 `data/state/<날짜>` 삭제(git 무시 폴더). 라이브(Neon)는 운영 대시보드 '데모 상태 초기화' 버튼 또는 `POST /ops/demo/reset`(ops:admin step-up 필요) — 실행을 지우지 않고 **보관**(`archived`) 처리하고, 결제된 계약금은 전액 환불·잡아 둔 차량은 해제·장애 주입을 해제한 뒤 밤사이 요청을 다시 처리한다. 원장·체크포인트 기록은 지우지 않으며, 보관된 실행은 칸반·고객 화면에서 숨기고 재개(서명·가계약)는 409로 막는다(2026-12-16 보관 방식으로 교체 — 이전에는 원장을 지웠다).

## 계정 (비밀번호 전부 demo1234)

- 고객: gaon(문가온) · haram(배하람) · eungyeol(차은결)
- 직원: kim.appr(수원 평가사) · hong.appr(강서·분당·대전 수석) · park.qa(품질감사) · lee.cs(상담) · choi.ops(운영)

## UI 디자인 시스템 (2026-12 전면 개편 — '나이트 쇼룸 × 검차장')

- **구조**: `ui/app.py`(부팅·라우터) → `cp_public.landing()`(비로그인) / `cp_customer.customer_view()`(고객) / `cp_staff.staff_view()`(임직원). 공용 부품 `cp_components`, 세션·OAuth `cp_client`.
- **이동**: 고객 메뉴는 라디오 `cnav`, 상세는 `ss.vid`(매물)·`ss.rid`(판정서). 직원 메뉴는 라디오 `nav_<role>`, 칸반 선택은 `ss.sel`.
- **Tailwind**: `ui/tailwind.css` 는 미리 컴파일해 커밋한다(Streamlit Cloud 에 Node 불필요). ui/*.py 의 클래스를 바꾸면 `npm install` 후 `npm run build:css`.
  preflight 끔 · `important: "#root"`(Streamlit 마크다운 기본 스타일보다 우선) · 테마 색(ink·asphalt·signal·go·caution·stop·cobalt·grape)은 `ui/tailwind.config.js`, 공용 컴포넌트 클래스(`cp-card`·`cp-pill`·`cp-th`/`cp-td`…)는 `ui/tailwind.in.css`.
  클래스는 완전한 문자열로 쓸 것(f"bg-{tone}" 금지 — `cp_components.TONE` 같은 맵 사용).
- **theme.css**: Streamlit 위젯 재단장 + 반응형 + 테마 장식(번호판·계기판·hazard 사선·쇼룸 무대·서명 도장). st.html 로 주입되므로 **꺾쇠 문자를 쓰지 말 것**(DOMPurify 가 style 을 통째로 지움). 매 실행 다시 읽으므로 CSS 는 재시작 없이 반영.
- **HTML 은 `cp_components.show()`(= st.markdown)**. st.html 은 인라인 SVG(차 실루엣·외판 평면도·게이지)를 지우므로 쓰지 않는다. show() 는 줄바꿈을 `&#10;` 로 바꿔 한 줄 HTML 블록으로 넘긴다.
- 위젯이 들어가는 카드는 HTML 로 감싸지 말고 `st.container(key=...)` → CSS `.st-key-<키>`. 키 접두사: `hero`·`loginpanel`·`acct_`(로그인) `topnav`·`pg`(고객 셸) `filters`·`grid`·`card_`(매물) `buybox`·`dealbox`·`rc_`·`cmp_`·`chatbox`(고객) `shell`·`sidenav`·`main`·`board`·`lane_`·`k_`/`ksel_`·`panel_*`·`partner_`·`tk_`/`tkp_`(직원).
  키의 `.` 은 클래스에서 `-` 로 바뀐다(`in_kim.appr` → `.st-key-in_kim-appr`).
- **라디오 메뉴 아이콘**은 라벨에 HTML 을 못 넣으므로 `nav_icons(key, icons)` 가 Font Awesome 유니코드로 `::before` CSS 를 만든다 — 새 아이콘은 `FA_CODE` 에 코드포인트를 추가.
- **폰트·아이콘·사진**: 본문 Pretendard Variable · 제목 G마켓 산스(눈누 @font-face) · 숫자 Outfit · 번호판/코드 JetBrains Mono(구글) · Font Awesome 6.7.2 Free(free 세트에 있는 이름인지 확인) · 사진 Unsplash(`cp_components.IMG`/`SEG_IMG`, theme.css 의 히어로·차급 타일 URL). 매물 사진은 실제 색상을 지키려고 SVG 일러스트를 쓴다.
- **스크린샷 검증**: `pip install playwright` 후 설치된 Chrome(`channel="chrome"`)으로 1440 · 900 · 390 폭 확인. Streamlit 은 `stMain` 이 스크롤하므로 full_page 대신 뷰포트 높이를 크게 잡는다. `docs/images/` 중 문서가 참조하는 10장은 새 UI 로 다시 찍었다(1600×1000).
- **파이썬 UI 모듈을 고친 뒤에는 Streamlit 을 재시작**하고 확인할 것(브라우저 세션이 없을 때 고친 모듈은 다시 불러오지 않는다).

## 실제 DB 백엔드 (2026-12-15 추가 — Neon PostgreSQL · Upstash Redis · Neo4j)

- 설정이 없거나 연결에 실패하면 항목마다 자동으로 파일(SQLite)·메모리 모드. 세 DB는 서로 독립적으로 전환된다.
  - `DATABASE_URL` → 실행 원장·판정서·가계약·티켓·피드백(`PgStore` in `app/agents/store.py`) + LangGraph PostgresSaver 체크포인트(`app/agents/runner.py`). 없으면 app.sqlite·checkpoints.sqlite.
  - `REDIS_URL`(rediss:// TLS) → 챗 시맨틱 캐시·멀티턴 대화 상태(`RedisSemanticCache`·`RedisChatHistory` in `app/chat/service.py`). 없으면 프로세스 메모리. 캐시 put 은 반드시 LLM 다듬기 **뒤** — Redis 는 넣는 순간 직렬화된다.
  - `NEO4J_URI`·`NEO4J_USER`·`NEO4J_PASSWORD` → 관계 그래프를 Neo4j 에 적재하고 Text2Cypher 를 Neo4j 에서 실행(`Neo4jGraph` in `app/graph/store.py`, 변환·실행은 `app/graph/cypher.py` 의 `to_neo4j`·`run_neo4j`). 없으면 인메모리 실행기.
- 노드·관계는 scope 속성(NEO4J_SCOPE 기본 carpick)을 달고 동기화·질의 모두 scope 안에서만 — 무료 AuraDB 1개를 6개 프로젝트가 나눠 쓴다(carpick-rag 와 라벨이 같아 scope 없으면 서로 지운다).
- 권한 규칙은 양쪽 실행기가 같아야 한다: Neo4j 실행은 관계마다 `cls IN $allowed`(근거 청크 등급)를 WHERE 에 넣고, NOT 경로는 같은 필터의 EXISTS 서브쿼리로 바꾼다 — 바꾸면 인메모리 `edges_for(role)` 과 결과가 달라진다.
- 현재 백엔드는 `/ops/overview` 의 `backends`(운영 콘솔 첫 화면 '데이터 백엔드')에서 확인. `/ops/lake` 의 graph.backend 도.
- 테스트는 conftest 가 DATABASE_URL·REDIS_URL·NEO4J_URI·NEO4J_PASSWORD 를 비워 항상 파일·메모리로 돈다(LLM 키와 같은 이유 — 실제 DB 를 두드리지 않는다). 실제 DB 왕복 검증은 회귀 테스트 대신 `tests/test_db_backends.py` 의 즉시 거절(127.0.0.1:1) 대체 테스트 + fakeredis 로컬 검증으로 커버하고, **실제 Neon·Upstash·Neo4j 왕복은 아직 미검증**(Docker·인스턴스 없음). 처음 실제 연결할 때 확인할 것.
- fakeredis 는 로컬 검증용으로만 venv 에 깔았고 requirements.txt 에는 넣지 않았다.

## 로그인 (상용 구조, 2026-12-16)
- 입구가 둘이다: 고객 = 고객 로그인(랜딩)(클라이언트 `carpick-app`), 임직원 = 임직원 출입 `?entry=desk`(`carpick-desk`). 인가 서버·API 가 역할과 클라이언트를 대조한다(`app/security/clients.py`). 시연 계정 목록은 `DEMO_LOGIN=1`(기본)일 때만, 연속 5회 실패 시 5분 잠금, step-up 은 비밀번호 재입력 + 10분 토큰, 로그인 감사는 `state_dir/auth_audit.jsonl`.
- 평가는 `.env` 의 실제 LLM 키를 쓰지 않게 돌릴 것 — Git Bash 의 `GEMINI_API_KEY= ...` 는 빈 값이 전달되지 않아 실제 키로 호출된다. 파이썬 안에서 `os.environ[k] = ""` 후 `runpy.run_module("eval.run_eval")`.
