"""비로그인 화면 — 랜딩(나이트 쇼룸 히어로 + 로그인 패널) · 검차 라인 4단계 · 판정서 미리보기 · 차급 · 신뢰 · AI 가 하지 않는 것 · 푸터.

로그인은 화면 서버가 OAuth 2.1 인가 코드 + PKCE(S256) + OIDC 흐름을 대신 수행한다(cp_client.oauth_login).
"""
from __future__ import annotations

import streamlit as st

from cp_client import DEMO, DEMO_PASSWORD, login, public, ss
from cp_components import (IMG, SEG_IMG, avatar, brand, cluster, esc, icon, kdate, pill, show, totop, unsplash)

CUSTOMERS = [("gaon", "문가온", "첫 차 · 예산 1,200만 원", "수원 · 출퇴근 왕복 40km", "CP-1012 · CP-1005 · CP-1016"),
             ("haram", "배하람", "가족 4명 · 예산 2,800만 원", "용인 · 주말 장거리", "CP-1013 · CP-1010 · CP-1019"),
             ("eungyeol", "차은결", "전기차 전환 · 예산 3,800만 원", "성남 · 집 완속 충전기", "CP-1007 · CP-1011 · CP-1017")]
STAFF = [("kim.appr", "김모란", "appraiser", "수원 지점 인증 평가사", "수원 매물 판정서 검토·서명"),
         ("hong.appr", "홍기흥", "appraiser", "강서·분당·대전 수석 평가사", "3개 지점 매물 판정서 검토·서명"),
         ("park.qa", "박미금", "auditor", "품질감사", "비추천·사고·판독 불가 2차 확인 · 감사 로그(step-up)"),
         ("lee.cs", "이오리", "counselor", "고객상담 매니저", "AI 챗에서 넘어온 상담 연결 처리"),
         ("choi.ops", "최강남", "ops", "플랫폼 운영", "실행 추적 · Gateway · A2A · 거래 saga · 비용 · 품질")]
ROLE_TONE = {"appraiser": "amber", "auditor": "violet", "counselor": "blue", "ops": "navy"}

STEPS = [("fa-hand-pointer", "판정 요청", "마음에 드는 매물에서 ‘판정 받기’. 할부·보험 견적은 동의한 항목만 제휴사로 보냅니다."),
         ("fa-robot", "AI 에이전트 대조", "점검기록부 스캔 OCR·보험 사고 이력·리콜·정비·타 플랫폼 시세를 8개 에이전트가 나눠 대조합니다."),
         ("fa-file-signature", "인증 평가사 서명", "critic 이 근거·고지 의무를 검증하고, 담당 평가사가 서명해야 발행됩니다. 위험 판정은 품질감사 2차."),
         ("fa-handshake", "가계약 48시간", "판정서에 적힌 조건 그대로 계약금 10만 원으로 차량을 잡아 둡니다. 실패하면 자동 환불.")]
TRUST = [("fa-scale-balanced", "공개된 판정 기준표", "점수는 고객에게 공개된 기준표로 규칙이 계산합니다. 사람도 AI 도 점수를 바꿀 수 없어요."),
         ("fa-triangle-exclamation", "고지 의무 자동 검증", "사고·리콜 미조치·침수 이력이 판정서에서 빠지면 발행이 막힙니다."),
         ("fa-user-lock", "개인정보 최소 제공", "제휴 견적에는 계약상 항목만 보냅니다. 이름·연락처는 에이전트에게도 전달되지 않아요."),
         ("fa-rotate-left", "실패하면 자동 환불", "가계약 단계가 하나라도 실패하면 결제·차량 잡아 두기를 역순으로 되돌립니다(saga).")]
NEVER = ["사고·리콜 이력을 빼거나 줄여 달라는 요청", "앞으로의 시세·되팔 때 가격 예측", "매입가·마진 같은 원가 공개", "다른 고객의 정보", "가격 할인 약속"]


def sample_cluster() -> str:
    d = {"vid": "CP-1012", "model": "새솔 라온", "year": 2023, "color": "스노우 화이트", "km": 23900, "seller": "카픽 직영", "price": 1010,
         "accident": "무사고", "verdict": {"score": 88, "verdict": "조건부", "label": "조건부 추천"},
         "facts": {"pending_recalls": ["RC-2026-021"], "review_pages": [3], "repaired": 1, "owners": 1},
         "fair": {"band": "저렴"}, "fit": {"notes": []}}
    return cluster(d, {"signed_by": "김모란 · 박미금"})


def landing() -> None:
    ov = public("/public/overview", {}) or {}
    items = (public("/listings", {}) or {}).get("items", [])
    with st.container(key="landing"):
        with st.container(key="hero"):
            show(f"<div class='mb-10 flex items-center justify-between gap-4'>{brand(36, True, '카픽모빌리티 · 중고차 구매 판정')}"
                 "<nav class='hidden items-center gap-7 text-[.85rem] font-semibold text-white/70 lg:flex'>"
                 "<a class='text-white/70 no-underline hover:text-signal' href='#how'>판정 과정</a><a class='text-white/70 no-underline hover:text-signal' href='#preview'>판정서</a>"
                 "<a class='text-white/70 no-underline hover:text-signal' href='#segments'>차급별 매물</a><a class='text-white/70 no-underline hover:text-signal' href='#trust'>믿을 수 있는 이유</a></nav>"
                 f"<span class='cp-pill bg-white/10 text-white ring-1 ring-inset ring-white/20'>{icon('fa-flask')} 교육용 가상 데이터</span></div>")
            left, right = st.columns([1.12, 1], gap="large")
            with left:
                show(hero_copy(ov, items))
            with right, st.container(key="loginpanel"):
                login_panel(ov)
        show(sections(items))


def hero_copy(ov: dict, items: list[dict]) -> str:
    stats = [(str(ov.get("listings", len(items) or 20)), "판매 중 매물"), (str(ov.get("inspected", sum(x["inspection"] for x in items))), "판정 가능"),
             (str(ov.get("agents", 8)), "협업 AI 에이전트"), ("8/8" if ov.get("gate") else "-", "Release Gate")]
    return (f"<div class='text-white'><span class='cp-pill bg-signal/15 text-signal ring-1 ring-inset ring-signal/30'>{icon('fa-shield-halved')} "
            f"AI 멀티에이전트 판정 · 인증 평가사 서명</span>"
            f"<div class='mt-5 font-display text-[2.6rem] font-bold leading-[1.15] tracking-tight sm:text-[3.4rem] xl:text-[4rem]'>사기 전에,<br>"
            f"<span class='text-signal'>판정부터.</span></div>"
            f"<div class='mt-3 font-num text-lg font-semibold italic text-white/50'>Inspect before you buy.</div>"
            f"<p class='mt-5 max-w-xl text-[1rem] leading-[1.85] text-white/75'>점검기록부 스캔·보험 사고 이력·리콜·타 플랫폼 시세를 AI 에이전트들이 대조하고, "
            f"공개된 판정 기준표로 점수를 냅니다. <b class='text-white'>인증 평가사가 서명한 판정서만</b> 고객에게 발행되고, 가계약은 그 판정서 그대로의 조건으로만 진행됩니다.</p>"
            f"<div class='mt-7 flex flex-wrap gap-3'><a href='#how' class='inline-flex items-center gap-2 rounded-xl bg-signal px-5 py-3 text-[.92rem] font-extrabold text-ink no-underline "
            f"shadow-glow transition hover:-translate-y-0.5'>{icon('fa-route')} 판정 과정 보기</a>"
            f"<a href='#preview' class='inline-flex items-center gap-2 rounded-xl border border-white/30 px-5 py-3 text-[.92rem] font-bold text-white no-underline transition "
            f"hover:border-white hover:bg-white/10'>판정서 미리보기 {icon('fa-arrow-right')}</a></div>"
            f"<div class='mt-10 grid max-w-xl grid-cols-2 gap-x-6 gap-y-5 border-t border-white/15 pt-6 sm:grid-cols-4'>"
            + "".join(f"<div><div class='font-num text-[1.9rem] font-extrabold leading-none text-signal'>{esc(v)}</div><div class='mt-1.5 text-[.75rem] text-white/55'>{esc(k)}</div></div>"
                      for v, k in stats) + "</div></div>")


def login_panel(ov: dict) -> None:
    """고객 로그인. 임직원은 입구가 다른 '임직원 출입' 화면(?entry=desk)으로 간다 — 인가 서버가 다른 입구의 계정을 거부한다.
    시연 모드(DEMO_LOGIN, 기본 켜짐)에서만 시연 계정 목록이 펼침 칸에 보인다 — 목록 버튼도 같은 로그인 경로를 탄다."""
    note = f" · 시연 모드(비밀번호 {DEMO_PASSWORD})" if DEMO else ""
    show(f"<div id='login' class='flex items-start justify-between gap-3'><div><div class='cp-eyebrow'>{icon('fa-key')}LOGIN</div>"
         f"<div class='mt-1 font-display text-[1.35rem] font-bold text-ink'>고객 로그인</div>"
         f"<div class='mt-1 text-[.8rem] text-sub'>{kdate(ov.get('today', '2027-06-22'))} · 판매 중 {ov.get('listings', 20)}대{esc(note)}</div></div>"
         f"<span class='cp-ico h-11 w-11 bg-signal-soft text-signal-deep'>{icon('fa-car-side')}</span></div>")
    login_form("app")
    if DEMO:
        demo_accounts("app")
    show("<div class='mt-1 flex gap-2 text-[.72rem] leading-relaxed text-muted'><i class='fa-solid fa-id-badge mt-0.5'></i>"
         "<span>임직원(평가사·품질감사·상담·운영)은 입구가 다른 <b>임직원 출입</b> 화면에서 로그인합니다. 고객 계정은 그곳에서, 임직원 계정은 여기서 로그인되지 않아요.</span></div>")
    if st.button("임직원 출입 화면으로", key="to_desk", icon=":material/badge:", width="stretch"):
        st.query_params["entry"] = "desk"
        st.rerun()
    show("<div class='mt-1 flex gap-2 text-[.72rem] leading-relaxed text-muted'><i class='fa-solid fa-circle-info mt-0.5'></i>"
         "<span>모든 회사·인물·차량·시세·이력은 교육용 가상 데이터입니다. 로그인은 화면 서버가 인가 코드 + PKCE(S256) + OIDC 흐름을 대신 수행합니다.</span></div>")


def login_form(entry: str) -> None:
    with st.form(f"login_{entry}", border=False):
        uid = st.text_input("아이디", key=f"uid_{entry}", placeholder="gaon" if entry == "app" else "kim.appr")
        pw = st.text_input("비밀번호", key=f"pw_{entry}", type="password")
        if st.form_submit_button("로그인", type="primary", width="stretch") and login(uid.strip(), pw, entry):
            st.rerun()


def demo_accounts(entry: str) -> None:
    """시연 모드 전용 — 실제 서비스에는 없는 계정 목록. 버튼은 시연 비밀번호로 같은 로그인 경로를 탄다."""
    rows = CUSTOMERS if entry == "app" else STAFF
    with st.expander(f"시연 계정 {len(rows)}개 — 시연 모드에서만 보여요", icon=":material/science:"):
        show(f"<div class='mb-1 text-[.74rem] text-sub'>비밀번호는 모두 {esc(DEMO_PASSWORD)} · 상용 화면에는 이 목록이 없어요(DEMO_LOGIN=0)</div>")
        if entry == "app":
            for u, name, need, life, wish in CUSTOMERS:
                account_row(u, entry, f"{avatar(name, 38)}<div class='min-w-0'><div class='flex flex-wrap items-center gap-1.5'><b class='text-[.95rem] text-ink'>{name}</b>"
                                      f"{pill(need, 'gray')}</div><div class='mt-0.5 text-[.76rem] text-sub'>{icon('fa-location-dot', 'mr-1 text-muted')}{life}</div></div>")
        else:
            for u, name, role, title, desc in STAFF:
                account_row(u, entry, f"{avatar(name, 38)}<div class='min-w-0'><div class='flex flex-wrap items-center gap-1.5'><b class='text-[.95rem] text-ink'>{name}</b>"
                                      f"{pill(title, ROLE_TONE[role])}</div><div class='mt-0.5 truncate text-[.74rem] text-sub'>{desc}</div></div>")


def account_row(username: str, entry: str, body: str) -> None:
    with st.container(key=f"acct_{username}"):
        a, b = st.columns([5, 1.25], vertical_alignment="center")
        show(f"<div class='flex items-center gap-3'>{body}</div>", a)
        if b.button("입장", key=f"in_{username}", type="primary", width="stretch") and login(username, DEMO_PASSWORD, entry):
            st.rerun()


DESK_ROLES = [("fa-file-signature", "인증 평가사", "담당 지점 매물의 판정서 검토 · 서명", "text-signal"),
              ("fa-user-shield", "품질감사", "위험 판정 2차 확인 · 감사 로그", "text-grape"),
              ("fa-headset", "고객상담", "AI 챗에서 넘어온 상담 연결", "text-cobalt"),
              ("fa-gauge-high", "플랫폼 운영", "실행 추적 · Gateway · A2A · 비용", "text-go")]
DESK_GUARDS = [("fa-key", "OAuth 2.1 + PKCE"), ("fa-lock", "5회 실패 시 5분 잠금"), ("fa-user-check", "민감 메뉴 재인증(10분)"),
               ("fa-clipboard-list", "로그인 감사 기록")]


@st.cache_data(ttl=30, show_spinner=False)
def desk_status() -> list[tuple[str, bool]]:
    """사내 시스템 상태 — 각 서버의 /health 를 짧게 확인한다(30초 캐시)."""
    import httpx

    from cp_client import API, AS_URL, CAPITAL_URL, INSURANCE_URL

    def up(url: str) -> bool:
        try:
            return httpx.get(f"{url}/health", timeout=1.5).status_code == 200
        except httpx.HTTPError:
            return False
    return [("판정 API", up(API)), ("인가 서버", up(AS_URL)), ("제휴 A2A", up(CAPITAL_URL) and up(INSURANCE_URL))]


def desk_login() -> None:
    """임직원 전용 출입 화면(?entry=desk) — 사내 포털형 좌우 분할. 왼쪽은 업무 안내·시스템 상태, 오른쪽은 로그인.
    상용에서는 별도 도메인·사내 SSO·2단계 인증·사내망 제한이 붙는 자리다(docs/06 상용 전환)."""
    with st.container(key="desk"):
        side, main = st.columns([1.1, 1], gap=None)
        with side, st.container(key="deskside"):
            show(f"<div class='flex items-center justify-between gap-4'>{brand(34, True, '카픽모빌리티 · 사내 시스템')}"
                 f"<span class='cp-pill bg-white/10 text-white ring-1 ring-inset ring-white/20'>{icon('fa-building-shield')} STAFF WORKSPACE</span></div>")
            show("<div class='py-10'>"
                 f"<div class='cp-eyebrow text-signal'>{icon('fa-warehouse')}CARPICK INSPECTION DESK</div>"
                 "<div class='mt-4 font-display text-[2.1rem] font-bold leading-[1.2] tracking-tight text-white xl:text-[2.7rem]'>판정서의 마지막 서명은<br>"
                 "<span class='text-signal'>사람</span>이 합니다.</div>"
                 "<p class='mt-4 max-w-lg text-[.95rem] leading-[1.85] text-white/65'>AI 에이전트가 대조한 근거를 평가사가 검토·서명하고, 위험 판정은 품질감사가 한 번 더 확인합니다. "
                 "역할마다 보이는 메뉴와 권한이 다르며, 다른 지점·다른 역할의 업무는 열리지 않습니다.</p>"
                 "<div class='mt-8 grid max-w-xl grid-cols-1 gap-3 sm:grid-cols-2'>"
                 + "".join(f"<div class='desk-role'><span class='desk-role-ico {tc}'>{icon(ic)}</span><div class='min-w-0'>"
                           f"<div class='text-[.92rem] font-bold text-white'>{esc(t)}</div><div class='mt-0.5 text-[.76rem] leading-snug text-white/55'>{esc(d)}</div></div></div>"
                           for ic, t, d, tc in DESK_ROLES)
                 + "</div></div>")
            status = desk_status()
            ok = all(v for _, v in status)
            dots = "".join(f"<span class='inline-flex items-center gap-1.5'><i class='desk-dot {'on' if v else 'off'}'></i>{esc(n)}</span>" for n, v in status)
            show("<div class='border-0 border-t border-solid border-white/10 pt-5'>"
                 "<div class='flex flex-wrap items-center gap-x-5 gap-y-2 text-[.78rem] font-semibold text-white/70'>"
                 f"<span class='text-[.7rem] font-bold uppercase tracking-[.18em] {'text-go' if ok else 'text-caution'}'>{'All systems normal' if ok else 'Degraded'}</span>{dots}</div>"
                 "<div class='mt-4 flex flex-wrap gap-2'>"
                 + "".join(f"<span class='cp-pill bg-white/5 text-white/70 ring-1 ring-inset ring-white/10'>{icon(ic)} {esc(t)}</span>" for ic, t in DESK_GUARDS)
                 + "</div></div>")
        with main, st.container(key="deskmain"):
            if st.button("고객 사이트로", key="to_app", type="tertiary", icon=":material/arrow_back:"):
                st.query_params.clear()
                st.rerun()
            with st.container(key="deskform"):
                show(f"<div class='mb-6 sm:hidden'>{brand(30, False, '카픽모빌리티 · 사내 시스템')}</div>"
                     f"<span class='cp-ico h-12 w-12 bg-ink text-signal'>{icon('fa-id-badge')}</span>"
                     "<div class='mt-5 font-display text-[1.7rem] font-bold tracking-tight text-ink'>임직원 로그인</div>"
                     "<div class='mt-1.5 text-[.88rem] text-sub'>카픽모빌리티 사내 계정으로 로그인하세요. 고객 계정은 이 입구에서 쓸 수 없어요.</div>"
                     "<div class='desk-sso mt-6' aria-disabled='true'><span class='flex items-center gap-2.5'>"
                     f"{icon('fa-building', 'text-sub')}<b class='text-[.9rem] text-ink'>사내 SSO로 로그인</b></span>{pill('상용 전환 시 제공', 'outline')}</div>"
                     "<div class='desk-or'><span>또는 사내 계정</span></div>")
                if ss.flash:
                    st.info(ss.flash)
                    ss.flash = None
                login_form("desk")
                show("<div class='mt-1 flex items-start gap-2 text-[.76rem] leading-relaxed text-sub'>"
                     f"{icon('fa-circle-question', 'mt-0.5 text-muted')}<span>비밀번호 분실 · 계정 잠금 해제는 <b class='text-ink'>IT 헬프데스크(내선 1500)</b>로 문의하세요. "
                     "5회 연속 실패하면 5분간 잠깁니다.</span></div>")
                if DEMO:
                    demo_accounts("desk")
                show("<div class='mt-6 border-0 border-t border-solid border-line pt-4 text-[.72rem] leading-relaxed text-muted'>"
                     f"{icon('fa-triangle-exclamation', 'mr-1')}인가된 임직원만 접근할 수 있는 사내 시스템입니다. 모든 접속과 권한 상승은 감사 로그에 기록됩니다.<br>"
                     "© 2027 카픽모빌리티 · 회사·인물·차량·이력은 교육용 가상 데이터입니다.</div>")


def sections(items: list[dict]) -> str:
    seg_count = {s: sum(1 for x in items if x["segment"] == s) for s in SEG_IMG if s != "전체"}
    steps = "".join(f"<div class='group relative rounded-3xl border border-line bg-white p-6 shadow-soft transition hover:-translate-y-1 hover:shadow-lift'>"
                    f"<div class='flex items-center justify-between'><span class='cp-ico h-12 w-12 bg-ink text-lg text-signal transition group-hover:bg-signal group-hover:text-ink'>{icon(ic)}</span>"
                    f"<span class='font-num text-[2.4rem] font-extrabold leading-none text-cloud'>0{i + 1}</span></div>"
                    f"<div class='mt-5 text-[1.05rem] font-extrabold text-ink'>{t}</div><p class='mb-0 mt-2 text-[.86rem] leading-relaxed text-sub'>{d}</p></div>"
                    for i, (ic, t, d) in enumerate(STEPS))
    segs = "".join(f"<div class='group relative h-60 overflow-hidden rounded-3xl bg-asphalt shadow-soft'>"
                   f"<div class='photo absolute inset-0 transition duration-500 group-hover:scale-105' style=\"background-image:url('{unsplash(SEG_IMG[s], 700, 520)}')\"></div>"
                   f"<div class='absolute inset-0 bg-gradient-to-t from-ink/90 via-ink/30 to-transparent'></div>"
                   f"<div class='absolute inset-x-0 bottom-0 p-5 text-white'><div class='text-[.72rem] font-bold uppercase tracking-[.2em] text-signal'>{en}</div>"
                   f"<div class='mt-1 flex items-end justify-between'><span class='font-display text-xl font-bold'>{s}</span>"
                   f"<span class='rounded-full bg-white/15 px-3 py-1 text-[.75rem] font-bold backdrop-blur'>{n}대</span></div></div></div>"
                   for (s, n), en in zip(seg_count.items(), ("CITY CAR", "SEDAN", "MINIVAN", "ELECTRIC SUV")))
    trust = "".join(f"<div class='flex gap-4'><span class='cp-ico h-11 w-11 bg-signal-soft text-signal-deep'>{icon(ic)}</span><div>"
                    f"<div class='font-extrabold text-ink'>{t}</div><p class='mb-0 mt-1 text-[.86rem] leading-relaxed text-sub'>{d}</p></div></div>" for ic, t, d in TRUST)
    never = "".join(f"<div class='flex items-center gap-3 rounded-2xl border border-white/10 bg-white/[.04] px-4 py-3.5'>"
                    f"<span class='flex h-8 w-8 flex-none items-center justify-center rounded-full bg-stop/15 text-stop'>{icon('fa-ban')}</span>"
                    f"<span class='text-[.88rem] font-semibold text-white/85'>{n}</span></div>" for n in NEVER)
    lamps = [("fa-screwdriver-wrench", "리콜 미조치"), ("fa-car-burst", "사고·판금"), ("fa-water", "침수·전손"), ("fa-file-lines", "기록부 판독"),
             ("fa-user", "소유자·렌트"), ("fa-tag", "공정가 대비"), ("fa-heart", "나에게 맞는지")]
    lamp_list = "".join(f"<span class='cp-pill bg-white text-ink ring-1 ring-inset ring-line'>{icon(ic, 'text-caution')}{t}</span>" for ic, t in lamps)
    return (
        "<div class='hazard'></div>"
        # 검차 라인 4단계
        "<section id='how' class='mx-auto max-w-site px-5 py-20 md:px-8'>"
        f"<div class='cp-eyebrow'>{icon('fa-route')}HOW IT WORKS</div>"
        "<div class='mt-2 flex flex-wrap items-end justify-between gap-4'><div class='cp-title text-[1.9rem] leading-tight md:text-[2.4rem]'>검차 라인을 통과한<br class='sm:hidden'> 판정서만 도착합니다</div>"
        "<p class='mb-0 max-w-md text-[.92rem] text-sub'>판정은 무료이고 약 1분 + 평가사 서명. 서명 전 초안은 고객에게 보이지 않습니다.</p></div>"
        "<div class='relative mt-10'><div class='lane-line absolute left-6 right-6 top-[46px] hidden lg:block'></div>"
        f"<div class='relative grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4'>{steps}</div></div></section>"
        # 판정서 미리보기
        "<section id='preview' class='bg-white py-20'><div class='mx-auto grid max-w-site grid-cols-1 items-center gap-12 px-5 md:px-8 lg:grid-cols-[.85fr_1.15fr]'>"
        f"<div><div class='cp-eyebrow'>{icon('fa-gauge-high')}VERDICT CLUSTER</div>"
        "<div class='cp-title mt-2 text-[1.9rem] leading-tight md:text-[2.3rem]'>판정서는 자동차 계기판처럼,<br>한눈에 읽힙니다</div>"
        "<p class='mt-4 text-[.95rem] leading-[1.85] text-sub'>판정 기준표 점수는 게이지로, 꼭 알아야 할 위험은 경고등으로 켜집니다. 문장마다 붙은 근거 번호에 마우스를 올리면 "
        "점검기록부·보험 이력·리콜 공지 원문이 나옵니다.</p>"
        f"<div class='mt-5 flex flex-wrap gap-2'>{lamp_list}</div></div>"
        f"<div class='relative'><div class='absolute -inset-4 -z-0 rounded-[36px] bg-gradient-to-br from-signal/30 via-transparent to-cobalt/20 blur-2xl'></div>"
        f"<div class='relative'>{sample_cluster()}</div></div></div></section>"
        # 차급
        "<section id='segments' class='mx-auto max-w-site px-5 py-20 md:px-8'>"
        f"<div class='cp-eyebrow'>{icon('fa-car-side')}BROWSE BY CLASS</div>"
        "<div class='cp-title mt-2 text-[1.9rem] leading-tight md:text-[2.3rem]'>어떤 차를 찾으세요?</div>"
        f"<div class='mt-8 grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4'>{segs}</div></section>"
        # 신뢰
        "<section id='trust' class='bg-white py-20'><div class='mx-auto grid max-w-site grid-cols-1 items-center gap-12 px-5 md:px-8 lg:grid-cols-2'>"
        f"<div class='relative h-[340px] overflow-hidden rounded-[32px] shadow-lift md:h-[460px]'><div class='photo absolute inset-0' "
        f"style=\"background-image:url('{unsplash(IMG['inspect'], 1100, 900)}')\"></div>"
        "<div class='absolute inset-0 bg-gradient-to-t from-ink/80 to-transparent'></div>"
        "<div class='absolute bottom-5 left-5 right-5 flex items-center gap-3 rounded-2xl bg-white/95 p-4 shadow-lift backdrop-blur'>"
        f"<span class='cp-ico bg-go-soft text-go-dark'>{icon('fa-stamp')}</span><div><div class='text-[.9rem] font-extrabold text-ink'>지점 인증 평가사 서명</div>"
        "<div class='text-[.76rem] text-sub'>서명하는 순간에만 60초짜리 발행 승인 토큰이 생깁니다</div></div></div></div>"
        f"<div><div class='cp-eyebrow'>{icon('fa-shield-halved')}WHY CARPICK</div>"
        "<div class='cp-title mt-2 text-[1.9rem] leading-tight md:text-[2.3rem]'>판정을 믿을 수 있는 이유</div>"
        f"<div class='mt-8 grid gap-6'>{trust}</div></div></div></section>"
        # AI 가 하지 않는 것
        "<section class='relative overflow-hidden bg-asphalt py-20'>"
        f"<div class='photo absolute inset-0 opacity-20' style=\"background-image:url('{unsplash(IMG['road'], 1800, 900)}')\"></div>"
        "<div class='relative mx-auto grid max-w-site grid-cols-1 gap-10 px-5 md:px-8 lg:grid-cols-[.9fr_1.1fr]'>"
        f"<div><div class='cp-eyebrow text-signal'>{icon('fa-robot')}GUARDRAILS</div>"
        "<div class='mt-2 font-display text-[1.9rem] font-bold leading-tight text-white md:text-[2.3rem]'>AI 가 하지 않는 것도<br>분명히 정해 두었습니다</div>"
        "<p class='mt-4 text-[.95rem] leading-[1.85] text-white/60'>정책을 벗어난 요청은 거절하고, 가격 협상은 상담원에게 연결합니다. 딜러 설명 속 숨은 지시문(프롬프트 인젝션)은 critic 이 걸러 냅니다.</p></div>"
        f"<div class='grid grid-cols-1 gap-3 sm:grid-cols-2'>{never}</div></div></section>"
        # CTA
        "<section class='mx-auto max-w-site px-5 py-16 md:px-8'><div class='relative overflow-hidden rounded-[32px] bg-ink px-6 py-14 text-center md:px-14'>"
        f"<div class='photo absolute inset-0 opacity-30' style=\"background-image:url('{unsplash(IMG['showroom'], 1600, 700)}')\"></div>"
        "<div class='absolute inset-0 bg-gradient-to-r from-ink via-ink/80 to-ink/40'></div>"
        "<div class='relative'><div class='font-display text-[1.7rem] font-bold leading-snug text-white md:text-[2.2rem]'>오늘 본 그 차, <span class='text-signal'>판정부터</span> 받아 보세요</div>"
        "<p class='mx-auto mt-3 max-w-xl text-[.95rem] text-white/65'>시연 계정 3개(고객)와 임직원 5개로 판정 요청부터 평가사 서명, 가계약까지 전 과정을 체험할 수 있습니다.</p>"
        f"<a href='#login' class='mt-7 inline-flex items-center gap-2 rounded-xl bg-signal px-6 py-3.5 text-[.95rem] font-extrabold text-ink no-underline shadow-glow transition "
        f"hover:-translate-y-0.5'>{icon('fa-key')} 시연 계정으로 시작하기</a></div></div></section>"
        # 푸터
        "<div role='contentinfo' class='bg-asphalt'><div class='hazard opacity-80'></div><div class='mx-auto grid max-w-site grid-cols-1 gap-8 px-5 py-12 md:grid-cols-[1.4fr_1fr_1fr] md:px-8'>"
        f"<div>{brand(34, True, 'Inspect before you buy')}<p class='mt-4 max-w-sm text-[.8rem] leading-relaxed text-white/45'>LG CNS AI캠퍼스 「MCP 기반 Agentic AI」 최종 프로젝트 예시. "
        "모든 회사·인물·차량·시세·이력은 교육용 가상 데이터입니다.</p></div>"
        "<div><div class='text-[.78rem] font-bold uppercase tracking-widest text-white/40'>Platform</div><ul class='mt-3 list-none space-y-2 p-0 text-[.85rem] text-white/70'>"
        "<li>LangGraph 멀티에이전트 8</li><li>MCP Gateway 7종</li><li>A2A 제휴사 2곳</li><li>HITL 3단계 서명</li></ul></div>"
        "<div><div class='text-[.78rem] font-bold uppercase tracking-widest text-white/40'>Credits</div><ul class='mt-3 list-none space-y-2 p-0 text-[.85rem] text-white/70'>"
        "<li>Photos · Unsplash</li><li>Icons · Font Awesome Free</li><li>Fonts · Pretendard · G마켓 산스(눈누) · Outfit(Google)</li></ul></div></div>"
        "<div class='border-t border-white/10'><div class='mx-auto flex max-w-site flex-wrap items-center justify-between gap-3 px-5 py-5 text-[.75rem] text-white/35 md:px-8'>"
        f"<span>© 2027 CARPICK Mobility (가상) · 사기 전에, 판정부터.</span>{totop()}</div></div></div>")
