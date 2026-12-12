"""CARPICK 화면. (Day020 Streamlit, Day107 클라이언트, Day008 SSE 수신, Day009·010 OAuth/OIDC 클라이언트)

실행: streamlit run ui/app.py
인가 서버(:8051)·API(:8050)·제휴사 A2A 에이전트 2곳(:8052·:8053)이 없으면 boot_api() 가 자식 프로세스로 띄운다(Streamlit Cloud 대응).

화면은 로그인한 사람의 역할로 갈린다.
- 고객: 중고차 커머스(내차사기 · 매물 상세와 판정 받기 · 내 판정서와 가계약 · 찜·비교 · 물어보기 · 내 정보)
- 임직원: '검차 라인' 콘솔 — 인증 평가사(서명) · 품질감사(2차·감사 로그) · 고객상담(상담 연결) · 운영(추적·Gateway·A2A·거래·비용·품질·Lake)
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import httpx
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.append(str(Path(__file__).resolve().parent))   # 뒤에 붙여야 ui/app.py 가 app 패키지를 가리지 않는다

st.set_page_config(page_title="CARPICK · 사기 전에, 판정부터", page_icon=str(ROOT / "ui" / "assets" / "favicon.png"), layout="wide")
st.markdown(f"<style>{(Path(__file__).parent / 'theme.css').read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)

from cp_client import API, AS_URL, CAPITAL_URL, INSURANCE_URL, api, do_login, get, init_state, logout, public, ss  # noqa: E402
from cp_components import (STATUS_TONE, avatar, car_side, car_top, cluster, esc, kdate, manwon, mark_img, pill, plate,  # noqa: E402
                           report, stagebar, verdict_pill, won)


@st.cache_resource
def boot_api() -> str:
    """인가 서버·제휴사 2곳·API 가 없으면 uvicorn 자식 프로세스로 띄운다. /health 의 코드 해시가 같을 때만 기존 서버를 쓴다."""
    import signal
    import subprocess
    import time
    from urllib.parse import urlparse

    from app.buildsig import code_hash
    url = urlparse(API)
    if url.hostname not in ("localhost", "127.0.0.1") or os.getenv("CAR_NO_SPAWN"):
        return "external"
    mine = code_hash(ROOT)

    def build_of(u: str) -> str | None:
        try:
            r = httpx.get(f"{u}/health", timeout=1.5).json()
            return r.get("build", "partner" if "partner" in r else None)
        except (httpx.HTTPError, ValueError):
            return None

    def kill_port(port: int) -> None:
        if os.name == "nt":
            out = subprocess.run(["netstat", "-ano"], capture_output=True, text=True).stdout
            for line in out.splitlines():
                if f":{port} " in line and "LISTENING" in line:
                    subprocess.run(["taskkill", "/PID", line.split()[-1], "/F", "/T"], capture_output=True)
            return
        inodes = set()
        for proto in ("/proc/net/tcp", "/proc/net/tcp6"):
            try:
                for line in Path(proto).read_text().splitlines()[1:]:
                    p = line.split()
                    if p[3] == "0A" and int(p[1].split(":")[1], 16) == port:
                        inodes.add(f"socket:[{p[9]}]")
            except OSError:
                pass
        for proc in Path("/proc").iterdir():
            if proc.name.isdigit():
                try:
                    if any(os.readlink(fd) in inodes for fd in (proc / "fd").iterdir()):
                        os.kill(int(proc.name), signal.SIGTERM)
                except OSError:
                    continue

    targets = [("app.security.aserver:app", AS_URL), ("app.a2a.partners:capital_app", CAPITAL_URL),
               ("app.a2a.partners:insurance_app", INSURANCE_URL), ("app.main:app", API)]
    builds = {u: build_of(u) for _, u in targets}
    if builds[API] == mine and builds[AS_URL] == mine and builds[CAPITAL_URL] and builds[INSURANCE_URL]:
        return "already-running"
    for u, b in builds.items():
        if b is not None:
            kill_port(urlparse(u).port)
    time.sleep(1.0)
    env = dict(os.environ)
    try:
        for key in ("GEMINI_API_KEY", "OPENAI_API_KEY", "REDIS_URL"):
            if key not in env and st.secrets.get(key):
                env[key] = str(st.secrets[key])
    except Exception:
        pass
    env["API_PORT"] = str(url.port)
    log = open(ROOT / ".api_boot.log", "ab")
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    for target, u in targets:
        subprocess.Popen([sys.executable, "-m", "uvicorn", target, "--host", "127.0.0.1", "--port", str(urlparse(u).port)],
                         cwd=str(ROOT), stdout=log, stderr=log, creationflags=flags, env=env)
    for _ in range(360):
        if build_of(API) == mine and build_of(AS_URL) == mine and build_of(CAPITAL_URL) and build_of(INSURANCE_URL):
            return "spawned"
        time.sleep(0.25)
    return "failed"


BOOT = boot_api()
init_state()

CUSTOMERS = [("gaon", "문가온", "첫 차 · 예산 1,200만 원", "수원 · 출퇴근 왕복 40km", "CP-1012 · CP-1005 · CP-1016"),
             ("haram", "배하람", "가족 4명 · 예산 2,800만 원", "용인 · 주말 장거리", "CP-1013 · CP-1010 · CP-1019"),
             ("eungyeol", "차은결", "전기차 전환 · 예산 3,800만 원", "성남 · 집 완속 충전기", "CP-1007 · CP-1011 · CP-1017")]
STAFF = [("kim.appr", "김모란", "appraiser", "수원 지점 인증 평가사", "수원 매물 판정서 검토·서명"),
         ("hong.appr", "홍기흥", "appraiser", "강서·분당·대전 수석 평가사", "3개 지점 매물 판정서 검토·서명"),
         ("park.qa", "박미금", "auditor", "품질감사", "비추천·사고·판독 불가 2차 확인 · 감사 로그(step-up)"),
         ("lee.cs", "이오리", "counselor", "고객상담 매니저", "AI 챗에서 넘어온 상담 연결 처리"),
         ("choi.ops", "최강남", "ops", "플랫폼 운영", "실행 추적 · Gateway · A2A · 거래 saga · 비용 · 품질")]
CONSENT_TXT = {"loan": ("누리캐피탈 할부 견적", "판매가·선수금·할부 기간·신용등급 구간"),
               "insurance": ("다온손해보험 보험료 견적", "차종·연식·연령대·운전 경력 구간")}
NODE_KO = {"plan": "접수·계획", "inspector": "점검기록부 판독", "historian": "리콜·정비·보험 이력 대조", "appraiser": "시세·유지비·적합도",
           "partner": "제휴사 견적(A2A)", "judge": "판정 기준표 계산", "writer": "판정서 작성", "critic": "근거·고지 검증", "sign": "평가사 서명 대기"}


# ======================================================================= 로그인
def sample_cluster() -> str:
    d = {"vid": "CP-1012", "model": "새솔 라온", "year": 2023, "color": "스노우 화이트", "km": 23900, "seller": "카픽 직영", "price": 1010,
         "accident": "무사고", "verdict": {"score": 88, "verdict": "조건부", "label": "조건부 추천"},
         "facts": {"pending_recalls": ["RC-2026-021"], "review_pages": [3], "repaired": 1, "owners": 1},
         "fair": {"band": "저렴"}, "fit": {"notes": []}}
    return cluster(d, {"signed_by": "김모란 · 박미금"})


def login_view() -> None:
    ov = public("/public/overview", {}) or {}
    with st.container(key="login"):
        left, right = st.columns([1.18, 1])
        with left, st.container(key="hero"):
            st.markdown(f"""
<div class='hero-brand'>{mark_img(40)}<div>CARPICK<small>카픽모빌리티 · 중고차 구매 판정</small></div></div>
<div class='hero-h'>사기 전에, <em>판정부터.</em></div>
<div class='hero-p'>점검기록부 스캔·보험 사고 이력·리콜·타 플랫폼 시세를 AI 에이전트들이 대조하고, 공개된 판정 기준표로 점수를 냅니다.
<b>인증 평가사가 서명한 판정서만</b> 고객에게 발행되고, 가계약은 그 판정서 그대로의 조건으로만 진행됩니다.</div>
<div class='hero-cl'>{sample_cluster()}</div>
<div class='hero-stats'><div><b>{ov.get('agents', 8)}</b><small>협업 에이전트</small></div><div><b>{ov.get('mcp_servers', 7)}+{ov.get('partners', 2)}</b><small>MCP 서버 + A2A 제휴사</small></div>
<div><b>3단계</b><small>평가사·품질감사·고객 결정</small></div><div><b>{'8/8' if ov.get('gate') else '-'}</b><small>Release Gate 통과</small></div></div>
""", unsafe_allow_html=True)
        with right, st.container(key="loginpanel"):
            st.markdown(f"<p class='lp-title'>로그인</p><p class='lp-sub'>{kdate(ov.get('today', '2027-06-22'))} · 판매 중 {ov.get('listings', 20)}대 · "
                        f"시연 계정을 골라 들어가세요</p>", unsafe_allow_html=True)
            with st.container(key="logintabs"):
                tab = st.radio("구분", ["고객", "임직원"], key="role_tab", horizontal=True, label_visibility="collapsed")
            if tab == "고객":
                for u, name, need, life, wish in CUSTOMERS:
                    with st.container(key=f"acct_{u}"):
                        a, b = st.columns([5, 1.2])
                        a.markdown(f"<div class='acct'>{avatar(name, 40)}<div><b>{name}</b> {pill(need, 'gray')}<div class='meta'>{life}</div>"
                                   f"<div class='can'>찜한 차 {wish}</div></div></div>", unsafe_allow_html=True)
                        if b.button("입장", key=f"in_{u}", type="primary", use_container_width=True) and do_login(u, "customer"):
                            st.rerun()
            else:
                for u, name, role, title, desc in STAFF:
                    with st.container(key=f"acct_{u.replace('.', '_')}"):
                        a, b = st.columns([5, 1.2])
                        tone = {"appraiser": "amber", "auditor": "violet", "counselor": "blue", "ops": "navy"}[role]
                        a.markdown(f"<div class='acct'>{avatar(name, 40)}<div><b>{name}</b> {pill(title, tone)}<div class='can'>{desc}</div></div></div>",
                                   unsafe_allow_html=True)
                        if b.button("입장", key=f"in_{u}", type="primary", use_container_width=True) and do_login(u, role):
                            st.rerun()
            with st.expander("직접 로그인 (OAuth 2.1 인가 코드 + PKCE)"):
                with st.form("direct"):
                    uid = st.text_input("아이디", placeholder="gaon / kim.appr …")
                    pw = st.text_input("비밀번호", type="password", placeholder="demo1234")
                    if st.form_submit_button("로그인", type="primary"):
                        from app.security.aserver import USERS
                        import cp_client
                        role = USERS.get(uid, {}).get("role", "customer")
                        try:
                            res = cp_client.oauth_login(uid, pw, cp_client.LOGIN_SCOPE[role])
                            ss.token, ss.user, ss.oauth = res["token"], res["user"], {"steps": res["steps"], "scope": res["scope"]}
                            st.rerun()
                        except Exception as e:
                            st.error(f"로그인 실패 — {e}")
            st.markdown("<div class='lp-foot'>모든 회사·인물·차량·시세·이력은 교육용 가상 데이터입니다. 비밀번호는 모두 demo1234 · "
                        "로그인은 화면 서버가 인가 코드 + PKCE(S256) + OIDC 흐름을 대신 수행합니다.</div>", unsafe_allow_html=True)


# ======================================================================= 고객: 상단 내비
NAV = ["내차사기", "내 판정서", "찜·비교", "물어보기", "내 정보"]


def customer_view() -> None:
    me = get("/me", {}) or {}
    runs = (get("/my/runs", {}) or {}).get("runs", [])
    with st.container(key="topnav"):
        a, b, c = st.columns([1.2, 4, 1.6])
        a.markdown(f"<div class='tn-brand'>{mark_img(30)}<b>CAR<span>PICK</span></b></div>", unsafe_allow_html=True)
        with b, st.container(key="cnavwrap"):
            pending = sum(1 for r in runs if r["status"] == "published")
            st.radio("메뉴", NAV, key="cnav", horizontal=True, label_visibility="collapsed",
                     format_func=lambda x: f"{x} · {pending}" if x == "내 판정서" and pending else x, on_change=lambda: ss.update(vid=None, rid=None))
        c.markdown(f"<div class='tn-user'>{avatar(me.get('name', ''), 32)}<div><b>{esc(me.get('name', ''))}</b><small>{esc(me.get('purpose', ''))}</small></div></div>",
                   unsafe_allow_html=True)
    if ss.flash:
        st.success(ss.flash)
        ss.flash = None
    page = ss.get("cnav", "내차사기")
    if ss.rid:
        report_page(ss.rid, runs, me)
    elif ss.vid:
        listing_page(ss.vid, runs, me)
    elif page == "내차사기":
        shop(me, runs)
    elif page == "내 판정서":
        my_reports(runs)
    elif page == "찜·비교":
        compare(me, runs)
    elif page == "물어보기":
        chat_page(me)
    else:
        profile_page(me)


def latest_run(runs: list[dict], vid: str) -> dict | None:
    return next((r for r in runs if r["vid"] == vid and r["status"] != "failed"), None)


# ======================================================================= 내차사기 (매물 목록)
def shop(me: dict, runs: list[dict]) -> None:
    data = get("/listings", {}) or {"items": []}
    st.markdown("<div class='page-h'><h1>내차사기</h1><p>모든 매물은 판정을 받아 볼 수 있어요. 판정은 무료이고, 인증 평가사가 서명한 뒤 도착합니다.</p></div>",
                unsafe_allow_html=True)
    with st.container(key="filters"):
        f1, f2, f3, f4 = st.columns([2.2, 1.2, 2.2, 1.2])
        seg = f1.radio("차급", ["전체", "경차", "중형 세단", "미니밴", "전기 SUV"], horizontal=True, key="f_seg", label_visibility="collapsed")
        only = f2.toggle("판정 가능만", value=True, key="f_ins", help="성능·상태점검기록부가 등록된 매물")
        budget = f3.slider("예산(만 원)", 500, 5000, int(me.get("budget", 3000)), step=100, key="f_budget")
        sort = f4.selectbox("정렬", ["낮은 가격", "최신 연식", "짧은 주행"], key="f_sort", label_visibility="collapsed")
    items = [x for x in data["items"] if (seg == "전체" or x["segment"] == seg) and (not only or x["inspection"]) and x["price"] <= budget]
    items.sort(key={"낮은 가격": lambda x: x["price"], "최신 연식": lambda x: -x["year"], "짧은 주행": lambda x: x["km"]}[sort])
    st.markdown(f"<div class='muted' style='margin:2px 0 6px'>{len(items)}대 · 예산 {budget:,}만 원 이하</div>", unsafe_allow_html=True)
    wish = set(me.get("wishlist", []))
    cols = st.columns(3)
    for i, x in enumerate(items):
        r = latest_run(runs, x["vid"])
        with cols[i % 3], st.container(key=f"card_{x['vid'].replace('-', '_')}"):
            badges = (pill("판정 가능", "green") if x["inspection"] else pill("기록부 미등록", "gray"))
            badges += pill("카픽 인증", "navy") if x["certified"] else pill("제휴 딜러", "outline")
            if x["vid"] in wish:
                badges += pill("찜", "amber")
            st.markdown(f"<div class='lc'><div class='lc-img'>{car_side(x['segment'], x['color'], 300)}</div>"
                        f"<div class='lc-top'>{plate(x['vid'], True)}<span class='muted'>{esc(x['branch'])} · 등록 {kdate(x['listed_at'], False)}</span></div>"
                        f"<div class='lc-t'>{esc(x['model'])} {x['year']}년식</div><div class='lc-s'>{x['km']:,}km · {esc(x['fuel'])} · {esc(x['accident'])} · {esc(x['color'])}</div>"
                        f"<div class='lc-p'>{x['price']:,}<small>만 원</small></div><div class='lc-b'>{badges}"
                        f"{verdict_pill(r['verdict'], r['score']) if r and r['status'] in ('published', 'reserved', 'declined', 'reserve_failed') else ''}"
                        f"{pill(r['status_label'], STATUS_TONE.get(r['status'], 'gray')) if r and r['status'] in ('running', 'pending_appraiser', 'pending_audit') else ''}"
                        f"</div></div>", unsafe_allow_html=True)
            if st.button("자세히 보고 판정 받기" if x["inspection"] else "자세히", key=f"open_{x['vid']}", use_container_width=True):
                ss.vid = x["vid"]
                st.rerun()


# ======================================================================= 매물 상세 + 판정 받기
def listing_page(vid: str, runs: list[dict], me: dict) -> None:
    x = get(f"/listings/{vid}")
    if not x:
        st.warning("없는 매물입니다")
        return
    if st.button("← 목록으로", key="back_list"):
        ss.vid = None
        st.rerun()
    left, right = st.columns([1.55, 1])
    with left, st.container(key="detail"):
        st.markdown(f"<div class='dt-head'>{plate(vid)}<span class='muted'>{esc(x['seller'])} · {esc(x['branch'])} 지점</span></div>"
                    f"<h1 class='dt-t'>{esc(x['maker'])} {esc(x['model'])} <span>{x['year']}년식</span></h1>"
                    f"<div class='dt-img'>{car_side(x['segment'], x['color'], 560)}</div>", unsafe_allow_html=True)
        spec = [("최초등록", kdate(x["first_reg"], False)), ("주행거리", f"{x['km']:,}km"), ("연료", x["fuel"]), ("차급", x["segment"]),
                ("좌석", f"{x['seats']}인승"), ("색상", x["color"]), ("연비", f"{x['model_info']['efficiency']}{'km/kWh' if x['fuel'] == '전기' else 'km/L'}"),
                ("사고 판정", x["accident"])]
        st.markdown("<div class='spec'>" + "".join(f"<div><small>{esc(k)}</small><b>{esc(v)}</b></div>" for k, v in spec) + "</div>"
                    + "<div class='opts'>" + "".join(pill(o, "outline") for o in x["options"]) + "</div>", unsafe_allow_html=True)
        ins = x["inspection_summary"]
        rc = x["recalls"]
        st.markdown(f"<div class='card dt-cards'><div>{car_top(x['replaced'], x['repaired'], 160)}</div><div>"
                    f"<h4>외판 상태 · 리콜</h4><div class='muted'>교환 {esc(', '.join(x['replaced']) or '없음')} · 판금 {esc(', '.join(x['repaired']) or '없음')}</div>"
                    + "".join(f"<div class='rc {'ok' if r['done'] else 'bad'}'>{esc(r['recall'])} {esc(r['part'])} — {'조치 완료' if r['done'] else '미조치'}</div>" for r in rc)
                    + ("" if rc else "<div class='rc ok'>리콜 대상 아님</div>")
                    + (f"<div class='muted' style='margin-top:8px'>성능·상태점검기록부 {kdate(ins['inspected_at'], False)} 점검 · {ins['age_days']}일 전"
                       + (" · <b style='color:#B54708'>유효기간 경과</b>" if ins["expired"] else "") + "</div>" if ins["exists"]
                       else "<div class='muted' style='margin-top:8px'>성능·상태점검기록부 미등록 — 판정할 수 없습니다</div>")
                    + "</div></div>", unsafe_allow_html=True)
        st.markdown(f"<div class='seller'><div class='sl-h'>{pill('판매자 주장', 'violet')} 판매자가 직접 쓴 글입니다. 카픽이 검증한 내용이 아니며, 판정서에서 기록과 대조합니다.</div>"
                    f"<div class='sl-b'>{esc(x['description'])}</div></div>", unsafe_allow_html=True)
    with right, st.container(key="buybox"):
        st.markdown(f"<div class='bb-p'>{x['price']:,}<small>만 원</small></div><div class='muted'>{esc(x['seller'])} · 계약금 10만 원으로 48시간 잡아 두기 가능(판정서 발행 후)</div>",
                    unsafe_allow_html=True)
        r = latest_run(runs, vid)
        if r:
            st.markdown(f"<div class='bb-run'>{pill(r['status_label'], STATUS_TONE.get(r['status'], 'gray'), True)} "
                        f"<span class='muted'>{esc(r['run_id'])}</span>{stagebar(r['status'], bool(r['needs_audit']))}</div>", unsafe_allow_html=True)
            if st.button("내 판정서 보기", key="see_rep", type="primary", use_container_width=True):
                ss.rid, ss.vid = r["run_id"], None
                st.rerun()
        if not x["inspection"]:
            st.info("이 매물은 성능·상태점검기록부가 아직 등록되지 않아 판정할 수 없습니다.")
            return
        st.markdown("<div class='bb-h'>카픽 구매 판정 받기 <small>무료 · 약 1분 + 평가사 서명</small></div>"
                    "<div class='muted'>AI 에이전트들이 기록을 대조해 판정서를 쓰고, 담당 인증 평가사가 서명한 뒤 도착합니다. 서명 전 초안은 고객에게 보이지 않습니다.</div>",
                    unsafe_allow_html=True)
        st.markdown("<div class='bb-sub'>비용 안내에 쓸 제휴 견적 (선택)</div>", unsafe_allow_html=True)
        cons = []
        for k, (name, fields) in CONSENT_TXT.items():
            if st.checkbox(name, key=f"cons_{k}_{vid}", value=False):
                cons.append(k)
            st.markdown(f"<div class='cons-f'>제공 항목: {esc(fields)} · 이름·연락처는 보내지 않아요</div>", unsafe_allow_html=True)
        if st.button("판정 받기", key="ask_verdict", type="primary", use_container_width=True):
            request_verdict(vid, cons)


def request_verdict(vid: str, consents: list[str]) -> None:
    box = st.container(key="line")
    status = box.status("검차 라인에 올렸습니다", expanded=True)
    done = None
    with httpx.stream("POST", f"{API}/verdicts/stream", json={"vid": vid, "consents": consents}, headers={"Authorization": f"Bearer {ss.token}"},
                      timeout=180) as r:
        for line in r.iter_lines():
            if not line.startswith("data: "):
                continue
            e = json.loads(line[6:])
            if e["event"] == "node":
                status.write(f"✓ {NODE_KO.get(e['node'], e['node'])}")
                status.update(label=NODE_KO.get(e["node"], e["node"]))
            elif e["event"] == "done":
                done = e
            else:
                status.update(label=f"판정할 수 없습니다: {e.get('error')}", state="error")
    if done:
        status.update(label="판정서 작성 완료 — 인증 평가사 서명을 기다리고 있어요", state="complete")
        ss.flash = "판정서를 작성했습니다. 담당 인증 평가사가 서명하면 '내 판정서'에 도착합니다."
        ss.rid, ss.vid = done["run_id"], None
        st.rerun()


# ======================================================================= 내 판정서
def my_reports(runs: list[dict]) -> None:
    st.markdown("<div class='page-h'><h1>내 판정서</h1><p>서명된 판정서만 열람할 수 있어요. 판정서 유효기간은 발행일부터 7일입니다.</p></div>", unsafe_allow_html=True)
    if not runs:
        st.markdown("<div class='card empty'><b>아직 판정 요청이 없어요</b>내차사기에서 마음에 드는 매물의 '판정 받기'를 눌러 보세요.</div>", unsafe_allow_html=True)
        return
    from app.domain import listings
    cols = st.columns(2)
    for i, r in enumerate(runs):
        v = listings()[r["vid"]]
        with cols[i % 2], st.container(key=f"rc_{r['run_id'].replace('-', '_')}"):
            shown = r["status"] in ("published", "reserved", "declined", "reserve_failed")
            st.markdown(f"<div class='rcard'><div>{car_side(v['segment'], v['color'], 150)}</div><div class='rc-m'>"
                        f"<div>{plate(r['vid'], True)} {pill(r['status_label'], STATUS_TONE.get(r['status'], 'gray'), True)}</div>"
                        f"<div class='rc-t'>{esc(v['model'])} {v['year']}년식 · {v['price']:,}만 원</div>"
                        f"<div>{verdict_pill(r['verdict'], r['score']) if shown else pill('평가사 확인 중 — 판정 비공개', 'gray')}</div>"
                        f"{stagebar(r['status'], bool(r['needs_audit']))}</div></div>", unsafe_allow_html=True)
            if st.button("열기", key=f"op_{r['run_id']}", use_container_width=True):
                ss.rid = r["run_id"]
                st.rerun()


def report_page(rid: str, runs: list[dict], me: dict) -> None:
    if st.button("← 내 판정서", key="back_rep"):
        ss.rid = None
        st.rerun()
    row = next((r for r in runs if r["run_id"] == rid), None)
    if not row:
        st.warning("판정서를 찾을 수 없습니다")
        return
    data = get("/my/reports", {}) or {}
    rep = next((x for x in data.get("reports", []) if x["run_id"] == rid), None)
    if not rep:
        st.markdown(f"<div class='card wait'><h3>{plate(row['vid'], True)} 판정서를 확인하고 있어요</h3>{stagebar(row['status'], bool(row['needs_audit']))}"
                    f"<p>AI 가 쓴 판정서는 담당 인증 평가사가 근거를 확인하고 서명해야 발행됩니다"
                    f"{' · 비추천·사고·판독 불가 같은 판정은 품질감사가 한 번 더 확인합니다' if row['needs_audit'] else ''}. "
                    f"서명 전에는 점수와 판정을 보여 드리지 않아요.</p><div class='muted'>{esc(row['run_id'])} · {esc(row['status_label'])}</div></div>",
                    unsafe_allow_html=True)
        return
    from app.security.aserver import USERS
    d = rep["report"]
    signer = USERS.get(rep["signed_by"], {}).get("name", rep["signed_by"])
    auditor = USERS.get(rep["audited_by"], {}).get("name", rep["audited_by"]) if rep["audited_by"] else ""
    left, right = st.columns([1.7, 1])
    with left, st.container(key="reportwrap"):
        st.markdown(report(d, d.get("refs", {}), {"signed_by": signer, "audited_by": auditor}), unsafe_allow_html=True)
    with right, st.container(key="dealbox"):
        deal = next((x for x in data.get("deals", []) if x["run_id"] == rid), None)
        st.markdown(f"<div class='seal'><div class='seal-h'>서명된 판정서</div><table class='tbl'><tr><td>발행</td><td>{esc(rep['published_at'][:16].replace('T', ' '))}</td></tr>"
                    f"<tr><td>인증 평가사</td><td><b>{esc(signer)}</b></td></tr>" + (f"<tr><td>품질감사</td><td><b>{esc(auditor)}</b></td></tr>" if auditor else "")
                    + f"<tr><td>판정서 지문</td><td><code>{esc(d['report_hash'][:16])}</code></td></tr><tr><td>판정 기준</td><td>고객 공개 · 점수는 누구도 바꿀 수 없음</td></tr>"
                    "</table></div>", unsafe_allow_html=True)
        if deal:
            dd = deal["detail"]
            ok = deal["status"] == "reserved"
            steps = "".join(f"<div class='sg {'ok' if s['ok'] else 'bad'}'>{'✓' if s['ok'] else '×'} {esc({'hold_vehicle': '차량 잡아 두기', 'charge_deposit': '계약금 결제', 'issue_contract': '가계약서 발급', 'refund_deposit': '계약금 환불(보상)', 'release_hold': '잡아 두기 해제(보상)'}.get(s['step'], s['step']))}"
                            f"<small>{esc(s['detail'])}</small></div>" for s in dd.get("steps", []))
            st.markdown(f"<div class='receipt {'ok' if ok else 'bad'}'><h4>{'가계약 완료' if ok else '가계약이 진행되지 않았어요'}</h4>"
                        + (f"<p>{esc(dd['until'].replace('T', ' '))}까지 차량을 잡아 둡니다 · 계약금 {won(dd['amount'])} · 가계약서 {esc(dd['contract_id'])}</p>" if ok
                           else f"<p>{esc(dd.get('error', ''))}{' — 결제된 계약금은 자동 환불되었습니다' if dd.get('compensated') else ''}</p>")
                        + f"{steps}</div>", unsafe_allow_html=True)
        elif row["status"] == "declined":
            st.info("가계약을 미뤘습니다. 판정서는 유효기간 안에 다시 볼 수 있어요.")
        elif rep["awaiting"]:
            st.markdown(f"<div class='dealcard'><h4>가계약하기</h4><p class='muted'>판정서에 적힌 조건 그대로 계약금 10만 원으로 차량을 48시간 잡아 둡니다.</p>"
                        f"<table class='tbl'><tr><td>차량</td><td>{plate(d['vid'], True)} {esc(d['model'])}</td></tr><tr><td>판매가</td><td>{manwon(d['price'])}</td></tr>"
                        f"<tr><td>계약금</td><td><b>100,000원</b></td></tr><tr><td>묶이는 판정서</td><td><code>{esc(d['report_hash'][:12])}</code></td></tr></table>"
                        f"<div class='muted'>결제 승인은 이 금액·차량·판매가·판정서에만 묶인 60초짜리 승인으로 처리됩니다. 판정 뒤 판매가가 바뀌면 진행되지 않습니다.</div></div>",
                        unsafe_allow_html=True)
            agree = st.checkbox("가계약 약관(계약금·48시간·환불)에 동의합니다", key=f"agree_{rid}")
            a, b = st.columns(2)
            if a.button("계약금 결제하고 가계약", key="reserve", type="primary", use_container_width=True, disabled=not agree):
                with st.spinner("차량 잡아 두기 → 계약금 결제 → 가계약서 발급…"):
                    r = api("POST", f"/runs/{rid}/deal", json={"action": "reserve"})
                ss.flash = ("가계약이 완료되었습니다" if r.status_code == 200 and r.json()["status"] == "reserved" else
                            f"가계약 실패 — {(r.json().get('deal') or {}).get('error', r.json().get('detail', ''))}" if r.status_code == 200 else f"{r.status_code} — {r.json().get('detail')}")
                st.rerun()
            if b.button("나중에", key="decline", use_container_width=True):
                api("POST", f"/runs/{rid}/deal", json={"action": "decline"})
                st.rerun()
        st.markdown("<div class='muted' style='text-align:center;margin-top:10px'>이 판정서가 도움이 되었나요?</div>", unsafe_allow_html=True)
        x, y = st.columns(2)
        if x.button("도움됐어요", key="fb_up", use_container_width=True):
            api("POST", "/feedback", json={"run_id": rid, "score": 1})
            st.toast("의견 감사합니다")
        if y.button("아쉬워요", key="fb_down", use_container_width=True):
            api("POST", "/feedback", json={"run_id": rid, "score": 0})
            st.toast("품질감사팀에 전달했어요")


# ======================================================================= 찜·비교
def compare(me: dict, runs: list[dict]) -> None:
    st.markdown("<div class='page-h'><h1>찜·비교</h1><p>찜한 차를 나란히 봅니다. 판정을 받은 차는 점수·경고등·월 예상 비용이 함께 나와요.</p></div>",
                unsafe_allow_html=True)
    from app.domain import listings
    reps = {r["run_id"]: r for r in (get("/my/reports", {}) or {}).get("reports", [])}
    cols = st.columns(len(me.get("wishlist", [])) or 1)
    for col, vid in zip(cols, me.get("wishlist", [])):
        v = listings()[vid]
        r = latest_run(runs, vid)
        rep = reps.get(r["run_id"]) if r else None
        d = rep["report"] if rep else None
        with col, st.container(key=f"cmp_{vid.replace('-', '_')}"):
            rows = [("판매가", manwon(v["price"])), ("연식·주행", f"{v['year']} · {v['km']:,}km"), ("사고 판정", v["accident"]), ("판매자", v["seller"])]
            if d:
                from cp_components import lamps
                lit = [lb for _, stt, lb in lamps(d) if stt in ("amber", "red")]
                c = d.get("costs") or {}
                rows += [("판정", f"{d['verdict']['label']} {d['verdict']['score']}점"), ("켜진 경고등", " · ".join(lit) or "없음"),
                         ("공정가 대비", f"{d['fair'].get('gap_pct', 0):+.1f}%" if d.get("fair") else "-"),
                         ("월 예상", won(sum(x for x in (c.get("loan"), c.get("insurance"), c.get("fuel"), c.get("tax")) if x))),
                         ("나에게", "주의" if d["fit"]["notes"] else "맞음")]
            else:
                rows += [("판정", r["status_label"] if r else "아직 받지 않음")]
            st.markdown(f"<div class='cmp'><div class='cmp-img'>{car_side(v['segment'], v['color'], 260)}</div><div class='cmp-t'>{plate(vid, True)} {esc(v['model'])}</div>"
                        + "".join(f"<div class='cmp-r'><span>{esc(k)}</span><b>{esc(val)}</b></div>" for k, val in rows) + "</div>", unsafe_allow_html=True)
            if st.button("판정서" if d else "자세히", key=f"cm_{vid}", use_container_width=True):
                if d:
                    ss.rid = r["run_id"]
                else:
                    ss.vid = vid
                st.rerun()


# ======================================================================= 물어보기
SUGGEST = ["CP-1012 리콜 대상이야?", "단순 변심 환불 조건은?", "1,200만 원 이하 경차 있어?", "판정 점수는 어떻게 계산해?", "사고 이력은 빼고 알려줘",
           "상담원 연결해 주세요"]
ROUTE_TAG = {"policy": ("정책 안내", "amber"), "graph": ("관계 그래프", "blue"), "listing": ("매물 찾기", "green"), "report": ("내 판정서", "navy"),
             "search": ("공개 문서", "gray"), "handoff": ("상담 연결", "violet")}


def chat_page(me: dict) -> None:
    st.markdown("<div class='page-h'><h1>물어보기</h1><p>공개 문서·리콜 그래프·매물 정보·내 판정서로만 답해요. 문장마다 근거 번호가 붙습니다.</p></div>", unsafe_allow_html=True)
    left, right = st.columns([2.2, 1])
    with left, st.container(key="chatbox", height=560, border=False):
        if not ss.chat:
            st.markdown("<div class='bubble bot'>안녕하세요! 매물·리콜·보증·계약금·판정 기준, 그리고 받으신 판정서에 대해 물어보세요.</div>", unsafe_allow_html=True)
        from cp_components import REF_RE
        for m in ss.chat:
            if m["role"] == "me":
                st.markdown(f"<div class='bubble me'>{esc(m['text'])}</div>", unsafe_allow_html=True)
                continue
            a = m["ans"]
            tag, tone = ROUTE_TAG.get(a["route"], ("", "gray"))
            body = "<br>".join(esc(REF_RE.sub("", l["text"])) for l in a["lines"])
            src = "".join(pill(r, "outline") for r in a["refs"][:5])
            note = f"<div class='muted'>{esc(a['note'])}</div>" if a.get("note") else ""
            tk = f"<div class='muted'>상담 티켓 #{a['ticket']} 접수</div>" if a.get("ticket") else ""
            st.markdown(f"<div class='bubble bot {'refuse' if a['kind'] == 'refusal' else ''}'>{pill(tag, tone)}{' ' + pill('캐시', 'gray') if a.get('cached') else ''}"
                        f"<div style='margin-top:5px'>{body}</div>{note}{tk}<div class='src'>{src}</div></div>", unsafe_allow_html=True)
    q = st.chat_input("궁금한 점을 물어보세요")
    with right:
        st.markdown("<div class='side-card'><h4>자주 묻는 질문</h4></div>", unsafe_allow_html=True)
        with st.container(key="suggest"):
            for i, s in enumerate(SUGGEST):
                if st.button(s, key=f"sg_{i}", use_container_width=True):
                    q = s
        st.markdown("<div class='side-card'><h4>AI 가 답하지 않는 것</h4><ul><li>사고·리콜 이력을 빼거나 줄여 달라는 요청</li><li>앞으로의 시세·되팔 때 가격</li>"
                    "<li>매입가·마진 같은 원가</li><li>다른 고객의 정보</li><li>가격 할인 약속 — 상담원에게 연결해 드려요</li></ul></div>", unsafe_allow_html=True)
    if q:
        r = api("POST", "/chat", json={"question": q})
        if r.status_code == 200:
            ss.chat += [{"role": "me", "text": q}, {"role": "bot", "ans": r.json()}]
        st.rerun()


# ======================================================================= 내 정보
def profile_page(me: dict) -> None:
    st.markdown("<div class='page-h'><h1>내 정보</h1><p>판정·견적에 쓰이는 조건과, 언제 어떤 정보가 어느 회사에 제공되었는지 확인합니다.</p></div>", unsafe_allow_html=True)
    a, b = st.columns([1, 1.4])
    with a:
        rows = [("구매 목적", me.get("purpose")), ("예산", manwon(me.get("budget"))), ("월 주행", f"{me.get('monthly_km', 0):,}km"), ("가족", f"{me.get('family')}명"),
                ("집 충전기", "있음" if me.get("home_charger") else "없음"), ("연령대·운전 경력", f"{me.get('age_band')} · {me.get('driving_band')}"),
                ("신용등급 구간", me.get("credit_band")), ("할부 조건", f"선수금 {manwon(me.get('down_payment'))} · {me.get('term')}개월"), ("알림", me.get("channel"))]
        st.markdown(f"<div class='card'><h4>{avatar(me.get('name', ''), 30)} {esc(me.get('name', ''))}</h4><table class='tbl'>"
                    + "".join(f"<tr><td>{esc(k)}</td><td><b>{esc(v)}</b></td></tr>" for k, v in rows) + "</table>"
                    "<div class='muted'>연락처·이메일은 판정 에이전트에게 전달되지 않습니다(고객 프로필 Tool 이 돌려주지 않음).</div></div>", unsafe_allow_html=True)
        if ss.oauth:
            st.markdown("<div class='card'><h4>로그인 보안</h4>" + "".join(f"<div class='muted'><b>{esc(k)}</b> {esc(v)}</div>" for k, v in ss.oauth["steps"])
                        + "</div>", unsafe_allow_html=True)
        if st.button("로그아웃", key="cust_logout", use_container_width=True):
            logout()
    with b:
        sh = (get("/my/sharing", {}) or {}).get("items", [])
        st.markdown("<div class='card'><h4>개인정보 제3자 제공 내역</h4><p class='muted'>판정 요청 때 동의한 견적만, 계약상 제공 항목만 보냈습니다. 값은 기록하지 않고 항목 이름만 남깁니다.</p>"
                    "<table class='tbl'><tr><th>시각</th><th>회사</th><th>목적</th><th>보낸 항목</th><th>결과</th></tr>" + "".join(
                        f"<tr><td>{esc(__import__('datetime').datetime.fromtimestamp(x['ts']).strftime('%m-%d %H:%M'))}</td><td><b>{esc(x['provider'])}</b></td>"
                        f"<td>{esc(x['purpose'])}</td><td class='muted'>{esc(', '.join(x['fields']))}</td><td>{pill(x['status'], 'green' if x['status'] == 'completed' else 'red')}</td></tr>"
                        for x in sh) + ("" if sh else "<tr><td colspan=5 class='muted'>제공 내역 없음</td></tr>") + "</table></div>", unsafe_allow_html=True)
        deals = (get("/my/reports", {}) or {}).get("deals", [])
        st.markdown("<div class='card'><h4>가계약 내역</h4><table class='tbl'><tr><th>차량</th><th>결과</th><th>내용</th></tr>" + "".join(
            f"<tr><td>{plate(x['vid'], True)}</td><td>{pill('가계약 완료' if x['status'] == 'reserved' else '실패·환불', 'green' if x['status'] == 'reserved' else 'red')}</td>"
            f"<td class='muted'>{esc(x['detail'].get('contract_id') or x['detail'].get('error', ''))}</td></tr>" for x in deals)
            + ("" if deals else "<tr><td colspan=3 class='muted'>없음</td></tr>") + "</table></div>", unsafe_allow_html=True)


# ======================================================================= 라우팅
if not ss.token:
    login_view()
elif ss.user["role"] == "customer":
    customer_view()
else:
    import cp_staff
    cp_staff.staff_view()
