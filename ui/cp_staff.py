"""임직원 콘솔 '검차 라인' — 인증 평가사 서명 · 품질감사 · 고객상담 · 운영. (Day106 HITL 화면, Day107, Day111 관측)

레이아웃: 왼쪽 아스팔트색 사이드바(역할별 메뉴 · 계정 · 로그인 경로) + 오른쪽 작업 영역. 좁은 화면에서는 사이드바가 위로 올라가고 메뉴가 가로로 스크롤된다.
"""
from __future__ import annotations

import datetime as dt

import streamlit as st

from cp_client import DEMO, DEMO_PASSWORD, api, get, logout, ss, step_up
from cp_components import (STATUS_TONE, avatar, brand, card, checklist, esc, hbars, icon, kdate, kpi, kpis, kv, nav_icons, page_head, pill, plate,
                           ref_table, report, show, stagebar, tbl, timeline, verdict_pill, waterfall)

NAV = {"appraiser": ["검차 라인", "실행 추적"],
       "auditor": ["품질감사 큐", "검차 라인", "실행 추적", "감사 로그"],
       "counselor": ["상담 연결", "판정서 조회"],
       "ops": ["대시보드", "검차 라인", "실행 추적", "Gateway · 보안", "A2A 제휴사", "거래 · saga", "비용", "품질 · Release Gate", "Lake · 관계 그래프"]}
NAV_ICON = {"검차 라인": "fa-list-check", "실행 추적": "fa-route", "품질감사 큐": "fa-user-shield", "감사 로그": "fa-book", "상담 연결": "fa-headset",
            "판정서 조회": "fa-magnifying-glass", "대시보드": "fa-gauge-high", "Gateway · 보안": "fa-shield-halved", "A2A 제휴사": "fa-handshake",
            "거래 · saga": "fa-receipt", "비용": "fa-coins", "품질 · Release Gate": "fa-flag-checkered", "Lake · 관계 그래프": "fa-diagram-project"}
NAV_EN = {"검차 라인": "INSPECTION LINE", "실행 추적": "TRACE", "품질감사 큐": "QA QUEUE", "감사 로그": "AUDIT LOG", "상담 연결": "CONSULT QUEUE",
          "판정서 조회": "REPORT LOOKUP", "대시보드": "OPS DASHBOARD", "Gateway · 보안": "GATEWAY · SECURITY", "A2A 제휴사": "A2A PARTNERS",
          "거래 · saga": "COMMERCE · SAGA", "비용": "FINOPS", "품질 · Release Gate": "QUALITY · RELEASE GATE", "Lake · 관계 그래프": "KNOWLEDGE LAKE"}
ROLE_LABEL = {"appraiser": "인증 평가사", "auditor": "품질감사", "counselor": "고객상담", "ops": "플랫폼 운영"}
COLS = [("서명 대기", ("pending_appraiser", "running")), ("품질감사", ("pending_audit",)), ("발행 · 고객 결정", ("published",)),
        ("완료", ("reserved", "declined", "reserve_failed", "rejected", "failed"))]
LANE_STYLE = {"서명 대기": ("fa-pen-nib", "bg-signal text-ink"), "품질감사": ("fa-user-shield", "bg-grape text-white"),
              "발행 · 고객 결정": ("fa-paper-plane", "bg-go text-white"), "완료": ("fa-flag-checkered", "bg-ink text-white")}


def staff_view() -> None:
    u = ss.user
    me = get("/me", {}) or {}
    with st.container(key="shell"):
        side, main = st.columns([0.19, 0.81], gap="small")
        with side, st.container(key="sidenav"):
            show(f"<div class='mb-6 px-1'>{brand(34, True, 'Inspection Line')}</div>"
                 f"<div class='mb-2 px-3 text-[.7rem] font-bold text-white/40'>{icon('fa-bars', 'mr-1.5')}{esc(ROLE_LABEL.get(u['role'], ''))} 메뉴</div>")
            items = NAV[u["role"]]
            nav_icons(f"nav_{u['role']}", [NAV_ICON[p] for p in items])
            page = st.radio("메뉴", items, key=f"nav_{u['role']}", label_visibility="collapsed")
            br = f" · {' · '.join(me.get('branches', []))}" if me.get("branches") else ""
            scope = " ".join(s for s in me.get("scope", []) if s != "openid")
            show(f"<div class='mt-6 rounded-2xl border border-white/10 bg-white/[.04] p-3'><div class='flex items-center gap-3'>{avatar(u['name'], 38)}"
                 f"<div class='min-w-0 leading-tight'><div class='truncate font-extrabold text-white'>{esc(u['name'])}</div>"
                 f"<div class='truncate text-[.72rem] text-white/50'>{esc(me.get('title', ''))}{esc(br)}</div></div></div>"
                 f"<div class='mt-3 break-all font-mono text-[.64rem] leading-relaxed text-white/40'>{icon('fa-key', 'mr-1 text-signal/70')}{esc(scope)}</div></div>")
            if ss.oauth:
                with st.expander("로그인 경로 · PKCE · OIDC"):
                    show("".join(f"<div class='py-1 text-[.72rem] leading-relaxed text-white/60'><b class='text-white'>{esc(k)}</b> {esc(v)}</div>"
                                 for k, v in ss.oauth["steps"]))
            if st.button("로그아웃", key="staff_logout", width="stretch", icon=":material/logout:"):
                logout()
        with main, st.container(key="main"):
            if ss.flash:
                st.success(ss.flash, icon=":material/check_circle:")
                ss.flash = None
            {"검차 라인": page_line, "품질감사 큐": page_line, "판정서 조회": page_line, "실행 추적": page_trace, "감사 로그": page_audit,
             "상담 연결": page_tickets, "대시보드": page_dashboard, "Gateway · 보안": page_gateway, "A2A 제휴사": page_a2a, "거래 · saga": page_commerce,
             "비용": page_costs, "품질 · Release Gate": page_quality, "Lake · 관계 그래프": page_lake}[page](page)


def topbar(page: str, title: str, sub: str, right: str = "") -> None:
    show(page_head(title, sub, f"Console · {NAV_EN.get(page, page)}", NAV_ICON.get(page, "fa-list-check"), right))


# ======================================================================= 검차 라인 (칸반) + 검토 작업대
def page_line(page: str) -> None:
    role = ss.user["role"]
    runs = (get("/runs", {}) or {}).get("runs", [])
    cnt = {n: sum(1 for r in runs if r["status"] in sts) for n, sts in COLS}
    sub = {"appraiser": "내 지점 매물의 판정서만 보입니다. AI 가 쓴 판정서의 근거를 확인하고 서명하세요 — 서명하는 순간에만 발행 권한(60초 승인 토큰)이 생깁니다.",
           "auditor": "비추천·사고(골격)·침수·판독 불가·점검 만료 판정은 평가사 서명 뒤 품질감사가 한 번 더 확인합니다. 영업이 판정을 바꾸지 못하게 하는 독립 확인입니다.",
           "counselor": "고객 상담에 필요한 판정서를 읽기 전용으로 봅니다.", "ops": "전 지점 검차 라인 현황입니다."}[role]
    topbar(page, {"품질감사 큐": "품질감사 2차 확인", "판정서 조회": "판정서 조회"}.get(page, "검차 라인"), sub,
           pill(f"서명 대기 {cnt['서명 대기']}", "amber", True) + pill(f"품질감사 {cnt['품질감사']}", "violet", True))
    if ss.sel not in {r["run_id"] for r in runs}:
        first = next((r for r in runs if r["status"] == ("pending_audit" if page == "품질감사 큐" else "pending_appraiser")), runs[0] if runs else None)
        ss.sel = first["run_id"] if first else None
    with st.container(key="board"):
        for i, (col, (name, sts)) in enumerate(zip(st.columns(len(COLS)), COLS)):
            items = [r for r in runs if r["status"] in sts]
            ico, tone = LANE_STYLE[name]
            with col, st.container(key=f"lane_{i}"):
                show(f"<div class='flex items-center justify-between px-1 pb-1'><div class='flex items-center gap-2'><span class='flex h-7 w-7 items-center justify-center "
                     f"rounded-lg text-[.75rem] {tone}'>{icon(ico)}</span><b class='text-[.86rem] text-ink'>{name}</b></div>"
                     f"<span class='rounded-full bg-white px-2.5 py-0.5 font-num text-[.75rem] font-bold text-ink shadow-soft'>{len(items)}</span></div>")
                for r in items[:8]:
                    sel = r["run_id"] == ss.sel
                    with st.container(key=f"{'ksel' if sel else 'k'}_{r['run_id'].replace('-', '_')}"):
                        badges = verdict_pill(r["verdict"], r["score"])
                        if r["revisions"]:
                            badges += pill(f"재작성 {r['revisions']}", "blue")
                        if r["needs_audit"]:
                            badges += pill("2차", "violet")
                        show(f"<div class='flex items-center justify-between gap-2'>{plate(r['vid'], True)}<span class='truncate text-[.7rem] text-sub'>{esc(r['branch'])}</span></div>"
                             f"<div class='mt-1.5 truncate text-[.84rem] font-extrabold text-ink'>{esc(r['model'])} <span class='font-semibold text-sub'>· {esc(r['customer'])}</span></div>"
                             f"<div class='mt-1.5 flex flex-wrap gap-1'>{badges}</div><div class='mt-1.5 text-[.7rem] text-muted'>{esc(r['status_label'])} · {esc(r['mode'])}</div>")
                        if not sel and st.button("열기", key=f"open_{r['run_id']}", width="stretch"):
                            ss.sel = r["run_id"]
                            st.rerun()
                if not items:
                    show(f"<div class='py-6 text-center text-[.76rem] text-muted'>{icon('fa-inbox', 'mb-1 block text-lg')}비어 있음</div>")
    if ss.sel:
        workbench(ss.sel)


def workbench(run_id: str) -> None:
    v = get(f"/runs/{run_id}")
    if not v:
        return
    d, refs = v.get("draft"), v.get("refs", {})
    show(f"<div class='mt-4 flex flex-wrap items-center gap-3 rounded-2xl bg-asphalt px-5 py-4 text-white shadow-lift'>"
         f"<span class='cp-ico h-9 w-9 bg-signal text-ink'>{icon('fa-screwdriver-wrench')}</span>{plate(v['vid'])}"
         f"<b class='text-[1.05rem]'>{esc(v['listing'].get('model', ''))} {v['listing'].get('year', '')}년식</b>"
         f"<span class='text-[.78rem] text-white/55'>고객 {esc(v['customer'])} · 담당 {esc(v['appraiser_name'])} · {esc(v['run_id'])}</span></div>")
    a, b = st.columns([0.6, 0.4], gap="medium")
    with a:
        show(f"<div class='mb-1 flex items-center gap-2 text-[.78rem] text-sub'>{icon('fa-eye')}고객이 받게 될 판정서 그대로입니다(서명 전에는 고객에게 보이지 않음)</div>")
        show(report(d, refs, {}))
        with st.expander(f"근거 원장 {len(refs)}건 — 등급·출처·신뢰도", icon=":material/library_books:"):
            show(ref_table(refs))
    with b:
        with st.container(key="panel_review"):
            show(f"<div class='mb-2 flex flex-wrap items-center justify-between gap-2'><div class='flex items-center gap-2 text-[.95rem] font-extrabold text-ink'>"
                 f"{icon('fa-list-check')}검증 패널</div>{pill(v['status_label'], STATUS_TONE.get(v['status'], 'gray'), True)}</div>"
                 f"{stagebar(v['status'], bool(v['needs_audit']))}<div class='mt-2'>{checklist(v.get('issues', []))}</div>")
            vd = v.get("verdict") or {}
            if vd.get("second_check"):
                show(f"<div class='rounded-xl bg-grape-soft px-3 py-2 text-[.78rem] text-grape-dark'>{pill('품질감사 2차', 'violet')} 사유: {esc(', '.join(vd['second_check']))}</div>")
            actions(v)
        with st.container(key="panel_agents"):
            qs = v.get("quotes") or {}
            chips = "".join(pill(f"{'할부' if k == 'loan' else '보험'} {q.get('status')}", "green" if q.get("status") == "completed" else "red") for k, q in qs.items())
            cost, secs = v.get("cost_usd", 0), v.get("ms", 0) / 1000
            show(f"<div class='mb-2 flex items-center gap-2 text-[.95rem] font-extrabold text-ink'>{icon('fa-robot')}에이전트 기록</div>"
                 f"<div class='flex flex-wrap gap-1'>{chips or pill('견적 동의 없음', 'gray')}{pill('외부 데이터 포함', 'violet') if v.get('tainted') else ''}"
                 f"{pill(f'비용 ${cost:.4f}', 'gray')}{pill(f'{secs:.1f}초', 'gray')}</div>"
                 f"<div class='mb-1 mt-4 text-[.72rem] font-bold uppercase tracking-widest text-sub'>계획</div>"
                 + "".join(f"<div class='text-[.8rem] text-ink/80'>· {esc(s)}</div>" for s in v.get("plan", []))
                 + f"<div class='mb-1 mt-4 text-[.72rem] font-bold uppercase tracking-widest text-sub'>진행</div>{timeline(v.get('history', []))}")


def actions(v: dict) -> None:
    role, p = ss.user["role"], v.get("pending")
    if not p:
        st.info({"reserved": "고객이 가계약을 마쳤습니다", "declined": "고객이 가계약을 미뤘습니다", "rejected": "반려된 판정입니다",
                 "reserve_failed": "가계약 실패 — saga 보상 완료"}.get(v["status"], v["status_label"]))
        return
    if p["stage"] == "customer":
        st.info("판정서 발행 완료 — 고객의 가계약 결정을 기다리는 중입니다")
        return
    mine = (p["stage"] == "appraiser" and role == "appraiser") or (p["stage"] == "audit" and role == "auditor")
    if not mine:
        st.info("담당 인증 평가사 서명 대기 중입니다" if p["stage"] == "appraiser" else "품질감사 2차 확인 대기 중입니다")
        return
    comment = st.text_area("메모(감사 로그에 남고 고객에게 보이지 않음)", key=f"cm_{v['run_id']}", height=72)
    label = "서명하고 발행" if (p["stage"] == "audit" or not v["needs_audit"]) else "서명 → 품질감사 요청"
    if st.button(label, key=f"ap_{v['run_id']}", type="primary", width="stretch", icon=":material/draw:"):
        decide(v["run_id"], {"action": "approve", "comment": comment})
    if p["stage"] == "appraiser":
        a, b = st.columns(2)
        if a.button("재작성 요청", key=f"rv_{v['run_id']}", width="stretch", icon=":material/edit_note:"):
            decide(v["run_id"], {"action": "revise", "comment": comment})
        if b.button("반려", key=f"rj_{v['run_id']}", width="stretch", icon=":material/block:"):
            decide(v["run_id"], {"action": "reject", "comment": comment or "평가사 반려"})
        with st.expander("평가사 의견 추가 · 문장 수정 — 수정 후 자동 재검증"):
            note = st.text_input("평가사 의견(판정서 끝에 붙음)", key=f"nt_{v['run_id']}", placeholder="예: 실차 확인 결과 실내 상태 양호")
            from cp_components import REF_RE
            d = v["draft"]
            opts = {f"{k}:{i}": f"{k}:{i} · {REF_RE.sub('', ln['text'])[:40]}" for k, ls in d["sections"].items() for i, ln in enumerate(ls)}
            key = st.selectbox("고칠 문장(선택)", ["(없음)"] + list(opts), format_func=lambda k: opts.get(k, k), key=f"ek_{v['run_id']}")
            new = ""
            if key != "(없음)":
                s, i = key.split(":")
                new = st.text_area("새 문장(근거 번호 [ID] 를 지우면 검증에서 걸립니다)", value=d["sections"][s][int(i)]["text"], key=f"ev_{v['run_id']}_{key}", height=90)
            if st.button("반영하고 재검증", key=f"ed_{v['run_id']}", width="stretch"):
                edits = ({"lines": {key: new}} if key != "(없음)" else {}) | ({"note": note} if note else {})
                decide(v["run_id"], {"action": "edit", "edits": edits, "comment": comment})
    elif st.button("반려", key=f"arj_{v['run_id']}", width="stretch", icon=":material/block:"):
        decide(v["run_id"], {"action": "reject", "comment": comment or "품질감사 반려"})


def decide(run_id: str, body: dict) -> None:
    with st.spinner("처리 중…"):
        r = api("POST", f"/runs/{run_id}/decision", json=body)
    if r.status_code != 200:
        st.error(f"{r.status_code} — {r.json().get('detail')}")
        return
    v = r.json()
    ss.flash = {"published": f"서명했습니다 — 판정서 {(v.get('result') or {}).get('report_id', '')} 발행(승인 토큰의 판정서 지문 일치)",
                "pending_audit": "서명했습니다 — 품질감사 2차 확인으로 넘겼습니다", "rejected": "반려했습니다",
                "pending_appraiser": "다시 작성·검증했습니다 — 검증 패널을 확인하세요"}.get(v["status"], v["status_label"])
    st.rerun()


# ======================================================================= 실행 추적
def page_trace(page: str) -> None:
    runs = (get("/runs", {}) or {}).get("runs", [])
    topbar(page, "실행 추적", "판정 1건 = 트레이스 1개. 노드·Tool·LLM·A2A 호출의 순서와 시간을 워터폴로 봅니다(LangSmith 스타일 · OTel 스팬으로도 내보냄).")
    if not runs:
        show(empty("fa-route", "실행 기록이 없습니다"))
        return
    from cp_components import graph_svg
    g = get("/ops/graph", {}) or {}
    ids = [r["run_id"] for r in runs]
    label = {r["run_id"]: f"{r['run_id']} · {r['vid']} {r['model']} · {r['customer']} · {r['status_label']}" for r in runs}
    pick = st.selectbox("실행", ids, index=ids.index(ss.sel) if ss.sel in ids else 0, format_func=label.get)
    t = (get(f"/runs/{pick}/trace", {}) or {}).get("tree", [])
    active = {r["name"].split(":", 1)[1] for r in t if r["kind"] == "node"}
    show(graph_svg(g.get("edges", []), active))
    tools = [r for r in t if r["kind"] == "tool"]
    llm = [r for r in t if r["kind"] == "llm"]
    show(kpis([kpi("스팬", str(len(t)), "트레이스 전체", True, "fa-layer-group"), kpi("노드 실행", str(sum(r["kind"] == "node" for r in t)), "LangGraph", ico="fa-diagram-project"),
               kpi("Tool 호출", str(len(tools)), f"거부 {sum(1 for r in tools if r['attrs'].get('denied'))}", ico="fa-screwdriver-wrench"),
               kpi("LLM 호출", str(len(llm)), f"토큰 {sum(r['attrs'].get('tokens_in', 0) + r['attrs'].get('tokens_out', 0) for r in llm):,}", ico="fa-microchip"),
               kpi("A2A", str(sum(r["kind"] == "a2a" for r in t)), "제휴사 호출", ico="fa-handshake"),
               kpi("보안 이벤트", str(sum(r["kind"] == "guard" and r["name"].startswith("security") for r in t)), "가드레일", ico="fa-shield-halved")]))
    with st.container(key="panel_wf"):
        show(f"<div class='mb-3 flex items-center gap-2 text-[.95rem] font-extrabold text-ink'>{icon('fa-chart-gantt')}워터폴</div>" + waterfall(t))


def empty(ico: str, title: str, body: str = "") -> str:
    from cp_components import empty_state
    return empty_state(ico, title, body)


# ======================================================================= 감사 로그 (step-up)
def page_audit(page: str) -> None:
    topbar(page, "감사 로그", "서명·2차 확인·고객 결정 기록, 개인정보 제3자 제공 내역, Gateway Tool 호출 감사. 로그인 때는 받지 않는 audit:read 권한이 필요합니다(step-up).")
    r = api("GET", "/audit")
    if r.status_code == 403:
        show(card(f"{pill('403 insufficient_scope', 'red')} 권한이 더 필요합니다",
                  f"<div class='code'>WWW-Authenticate: {esc(r.headers.get('www-authenticate', ''))}</div>", "fa-lock"))
        stepup_form("audit:read", "audit")
        return
    a = r.json()
    show(card("결정 기록", tbl(["시각", "실행", "매물", "단계", "동작", "누가", "메모"], [
        [esc(x.get("ts", "")), f"<code>{esc(x['run_id'])}</code>", plate(x["vid"], True), esc(x.get("stage", "")), pill(x.get("action", ""), "outline"),
         esc(x.get("by", "")), esc(x.get("comment", ""))] for x in a["decisions"][:60]]), "fa-gavel"))
    show(card("개인정보 제3자 제공 내역(전체)", tbl(["시각", "실행", "고객", "제휴사", "목적", "보낸 항목", "결과"], [
        [dt.datetime.fromtimestamp(x["ts"]).strftime("%m-%d %H:%M"), f"<code>{esc(x['run_id'])}</code>", esc(x["customer_id"]), esc(x["provider"]), esc(x["purpose"]),
         f"<span class='text-sub'>{esc(', '.join(x['fields']))}</span>", pill(x["status"], "green" if x["status"] == "completed" else "red")] for x in a["sharing"][:40]]),
        "fa-share-nodes"))
    auth_table(a.get("auth", [])[:60])
    audit_table(a["gateway"][:60])


AUTH_EVENT = {"login": ("로그인", "green"), "step_up": ("권한 상승", "violet"), "login_failed": ("실패", "amber"),
              "login_locked": ("잠금 중 시도", "red"), "login_wrong_entry": ("다른 입구", "red")}


def auth_table(rows: list[dict]) -> None:
    """인가 서버가 남긴 로그인·권한 상승 기록(비밀번호·토큰은 남기지 않는다)."""
    show(card("로그인 · 권한 상승 기록", tbl(["시각", "아이디", "이벤트", "로그인 창", "내용"], [
        [esc(x["ts"]), esc(x["user"]), pill(*AUTH_EVENT.get(x["event"], (x["event"], "gray"))), f"<code>{esc(x.get('client', ''))}</code>",
         esc(x.get("scope", "")) + (pill("이번 실패로 잠김", "red") if x.get("locked") else "")] for x in rows]), "fa-key"))


def audit_table(rows: list[dict]) -> None:
    show(card("Gateway 감사 로그", tbl(["시각", "주체", "대리", "Tool", "결정", "위험", "정화", "ms"], [
        [esc(x["ts"]), esc(x["user"]), esc(x.get("actor", "")), f"<code>{esc(x['tool'])}</code>",
         (pill("허용", "green") if x["decision"] == "allow" else pill("거부", "red")) + f" <span class='text-sub'>{esc(x.get('reason', ''))}</span>",
         esc(x["risk"]), esc(",".join(x.get("sanitized", []))), str(x["ms"])] for x in rows]), "fa-shield-halved"))


# ======================================================================= 고객상담: 상담 연결 큐
def page_tickets(page: str) -> None:
    ts = (get("/tickets", {}) or {}).get("tickets", [])
    topbar(page, "상담 연결", "AI 챗이 '가격 협상·상담원 연결' 요청을 넘긴 대화입니다. 대화 기록과 고객의 판정서를 함께 보고 처리합니다(연락처는 마스킹되어 있음).",
           pill(f"대기 {sum(t['status'] == 'open' for t in ts)}", "amber", True))
    if not ts:
        show(empty("fa-headset", "대기 중인 상담이 없어요", "고객이 챗에서 ‘상담원 연결’을 요청하면 여기에 쌓입니다."))
    for t in ts[:20]:
        with st.container(key=f"tk_{t['id']}"):
            a, b = st.columns([0.62, 0.38], gap="medium")
            show(card(f"{avatar(t['customer'], 30)} {esc(t['customer'])}",
                      "".join(f"<div class='bubble me'>{esc(x['q'])}</div>" for x in t["transcript"])
                      + (f"<div class='cp-muted mt-2'>{icon('fa-note-sticky', 'mr-1')}처리 메모: {esc(t['memo'])} · {esc(t['handled_by'])}</div>" if t["memo"] else ""), "",
                      pill("대기" if t["status"] == "open" else "처리 완료", "amber" if t["status"] == "open" else "green")
                      + f"<span class='text-[.75rem] text-sub'>#{t['id']} · {dt.datetime.fromtimestamp(t['ts']).strftime('%m-%d %H:%M')}</span>"), a)
            with b, st.container(key=f"tkp_{t['id']}"):
                show(f"<div class='mb-2 flex items-center gap-2 text-[.92rem] font-extrabold text-ink'>{icon('fa-file-signature')}고객의 판정서</div>"
                     + ("".join(f"<div class='flex items-center gap-2 border-b border-cloud py-1.5 text-[.8rem] text-ink/80 last:border-b-0'>{plate(r['vid'], True)}"
                                f"<span class='min-w-0'>{esc(r['headline'])}</span></div>" for r in t["reports"]) or "<div class='cp-muted'>발행된 판정서 없음</div>"))
                if t["status"] == "open":
                    memo = st.text_input("처리 메모", key=f"tm_{t['id']}", placeholder="예: 담당 평가사와 가격 협의 일정 안내")
                    if st.button("처리 완료", key=f"tc_{t['id']}", width="stretch", type="primary", icon=":material/task_alt:"):
                        api("POST", f"/tickets/{t['id']}/close", json={"memo": memo})
                        st.rerun()


# ======================================================================= 운영 콘솔
def page_dashboard(page: str) -> None:
    o = get("/ops/overview")
    if not o:
        st.warning("운영 지표를 볼 권한이 없습니다")
        return
    gate = ((get("/ops/quality", {}) or {}).get("report") or {}).get("release", {})
    topbar(page, "운영 대시보드", f"{kdate(o['today'])} · 판정 작업자 {esc(o['worker'])} · 밤사이 요청 처리 {esc(o['last_jobs'] or '없음')}",
           pill(f"Release Gate {'통과' if gate.get('release') else '확인 필요'}", "green" if gate.get("release") else "red", True))
    bs = o["by_status"]
    show(kpis([kpi("오늘 판정", str(o["runs"]), " · ".join(f"{k} {v}" for k, v in o["by_verdict"].items()) or "-", True, "fa-gauge-high"),
               kpi("서명 대기", str(bs.get("평가사 서명 대기", 0) + bs.get("품질감사 대기", 0)), f"품질감사 {bs.get('품질감사 대기', 0)}", ico="fa-pen-nib"),
               kpi("생성 p95", f"{o['p95_ms'] / 1000:.1f}초", f"p50 {o['p50_ms'] / 1000:.1f}초", ico="fa-stopwatch"),
               kpi("건당 비용", f"${o['cost']['per_verdict_usd']:.4f}", f"예산 ${o['cost']['budget_per_verdict']}", ico="fa-coins"),
               kpi("Gateway 호출", f"{o['gateway']['calls']:,}", f"거부 {o['gateway']['denied']} · 보안 {o['gateway']['security_events']}", ico="fa-shield-halved"),
               kpi("가계약", str(o["commerce"]["contracts"]), f"발행 {o['commerce']['published']} · 환불 {o['commerce']['refunds']}", ico="fa-file-contract")]))
    if st.button("밤사이 판정 요청 지금 처리", type="primary", icon=":material/bolt:"):
        with st.spinner("접수된 요청을 병렬로 판정하는 중…"):
            r = api("POST", "/jobs/requests")
        n = len(r.json().get("results", [])) if r.status_code == 200 else -1
        ss.flash = (f"새로 처리 {n}건" if n > 0 else "오늘 접수 요청은 이미 모두 처리했습니다(멱등)") if n >= 0 else f"실패 {r.status_code}"
        st.rerun()
    with st.expander("데모 상태 초기화", icon=':material/delete_forever:'):
        show("<div class='text-sub text-[.8rem] mb-2'>시연용 초기화 — 진행 중·완료된 판정을 <b>보관</b> 처리하고, 결제된 계약금은 <b>전액 환불</b>·잡아 둔 차량은 해제합니다. "
             "원장 기록은 지우지 않습니다. 주입된 장애를 해제한 뒤 밤사이 요청을 다시 처리해 시연을 처음 상태로 되돌립니다.</div>")
        ack = st.checkbox("진행 중인 판정을 보관하고 계약금을 환불하는 것을 확인했습니다", key=f"reset_ack_{ss.get('reset_n', 0)}")
        if st.button("지금 초기화", icon=":material/delete_forever:", disabled=not ack):
            r = api("POST", "/ops/demo/reset")
            if not need_stepup(r):
                if r.status_code == 200:
                    a = r.json().get("archived", {})
                    n = len(r.json().get("jobs", []))
                    ss.flash = (f"판정 {a.get('archived', 0)}건 보관 · 환불 {a.get('refunded', 0)}건({a.get('refunded_won', 0):,}원) — "
                                f"밤사이 요청 {n}건을 다시 처리했습니다")
                    ss["reset_n"] = ss.get("reset_n", 0) + 1  # 새 키의 체크박스 — 확인 표시를 다시 요구
                else:
                    ss.flash = f"초기화 실패 {r.status_code}"
                st.rerun()
    stepup_box()
    a, b = st.columns([0.62, 0.38], gap="medium")
    with a, st.container(key="panel_recent"):
        show(f"<div class='mb-2 flex items-center gap-2 text-[.95rem] font-extrabold text-ink'>{icon('fa-clock-rotate-left')}최근 판정</div>"
             + tbl(["실행", "매물", "고객", "판정", "상태", "재작성", "소요"], [
                 [f"<code>{esc(r['run_id'])}</code>", plate(r["vid"], True), esc(r["customer"]), verdict_pill(r["verdict"], r["score"]),
                  pill(r["status_label"], STATUS_TONE.get(r["status"], "gray")), str(r["revisions"]), f"{r['ms'] / 1000:.1f}초"] for r in o["recent"]]))
    with b, st.container(key="panel_side"):
        fb = o["feedback"]
        pos = "-" if fb["positive"] is None else f"{fb['positive'] * 100:.0f}%"
        rows = [("누리캐피탈" if k == "nuricapital" else "다온손해보험",
                 pill({"closed": "정상", "open": "차단", "half_open": "시험"}[x["breaker"]], "green" if x["breaker"] == "closed" else "red")
                 + f" <span class='text-sub'>호출 {x['calls']} · 실패 {x['failures']}</span>") for k, x in o["a2a"].items()]
        rows += [("OTel 스팬", f"<b>{o['otel']['spans']}</b> (GenAI {o['otel']['genai_spans']})"), ("문의 챗 캐시 적중", f"<b>{o['cache']['hit_rate'] * 100:.0f}%</b>"),
                 ("상담 연결 대기", f"<b>{o['tickets']}</b>건"), ("고객 피드백", f"<b>{fb['count']}</b>건 · 긍정 {pos}"),
                 ("오늘 비용", f"<b>${o['cost']['total_usd']:.4f}</b> / 예산 ${o['cost']['budget_daily']}")]
        bk = o.get("backends")
        if bk:
            rows.append(("데이터 백엔드", f"<span class='text-sub'>원장 {esc(bk['store'])} · 체크포인트 {esc(bk['checkpoint'])} "
                                        f"· 그래프 {esc(bk['graph'])} · 챗 {esc(bk['cache'])}</span>"))
        show(f"<div class='mb-2 flex items-center gap-2 text-[.95rem] font-extrabold text-ink'>{icon('fa-satellite-dish')}운영 신호</div>" + kv(rows))


def page_gateway(page: str) -> None:
    g = get("/ops/gateway")
    if not g:
        return
    topbar(page, "Gateway · 보안", "모든 에이전트 Tool 호출의 단일 관문. 토큰·scope·관계·승인 토큰·한도·출력 정화·서버 지문(Attestation)을 한곳에서 검사합니다.")
    show(card("Tool 레지스트리 — MCP 7종", tbl(["Tool", "scope", "위험", "승인 정책", "외부 데이터", "상태", "설명"], [
        [f"<code>{esc(t['tool'])}</code>", esc(t["scopes"]), pill(f"{t['risk']} {t['score']}", {"high": "red", "medium": "amber"}.get(t["risk"], "green")),
         esc(t["approval"]), "정화" if t["open_world"] else "-", pill("활성", "green") if t["enabled"] else pill("비활성", "red"),
         f"<span class='text-sub'>{esc(t['description'][:64])}</span>"] for t in g["registry"]]), "fa-toolbox"))
    a, b = st.columns(2, gap="medium")
    show(card("서버 지문 (Attestation)", tbl(["서버", "승인 지문", "현재", "판정"], [
        [esc(s), f"<code>{esc(v['approved'])}</code>", f"<code>{esc(v['current'])}</code>", pill(v["status"], "green" if v["status"] == "trusted" else "red")]
        for s, v in g["attestation"].items()]), "fa-fingerprint"), a)
    show(card("마켓플레이스 Tool 심사 (Poisoning 스캔)", tbl(["Tool", "점수", "판정", "규칙"], [
        [f"<code>{esc(m['name'])}</code>", str(m["score"]), pill(m["decision"], "red" if m["decision"] == "격리" else "green"),
         f"<span class='text-sub'>{esc(', '.join(m['rules']))}</span>"] for m in g["marketplace"]]), "fa-store"), b)
    show(card("보안 이벤트", tbl(["시각", "종류", "Tool", "주체", "실행", "내용"], [
        [esc(e["ts"]), pill(e["kind"], "amber"), f"<code>{esc(e['tool'])}</code>", esc(e["user"]), esc(e["run_id"]),
         f"<span class='text-sub'>{esc(', '.join(map(str, e['detail'])))}</span>"] for e in g["security_events"][:20]]), "fa-triangle-exclamation"))
    audit_table(g["audit"][:40])


def need_stepup(r) -> bool:
    if r.status_code == 403:
        ss["need_stepup"] = True
        return True
    return False


def stepup_box() -> None:
    if ss.get("need_stepup"):
        show(f"<div class='rounded-xl bg-stop-soft px-3 py-2 text-[.8rem] text-stop-dark'>{pill('403 insufficient_scope', 'red')} "
             "장애 주입·데모 초기화 같은 운영 동작은 로그인 때 받지 않은 ops:admin 권한이 필요합니다</div>")
        stepup_form("ops:admin", "ops")


def stepup_form(scope: str, key: str) -> None:
    """권한 상승은 비밀번호를 다시 입력받는다(Day016) — 로그인해 둔 화면을 다른 사람이 쓰더라도 민감 권한은 받지 못하게."""
    with st.form(f"stepup_{key}"):
        pw = st.text_input(f"비밀번호 다시 입력 — {scope} 권한 상승(10분 유효)", type="password",
                           placeholder=f"시연 모드 비밀번호 {DEMO_PASSWORD}" if DEMO else "")
        if st.form_submit_button(f"권한 상승 ({scope})", type="primary", icon=":material/key:") and step_up(pw):
            ss["need_stepup"] = False
            st.rerun()


A2A_MODES = {"stream": "스트리밍(SSE)", "poll": "폴링", "webhook": "웹훅(HMAC)"}


def page_a2a(page: str) -> None:
    a = get("/ops/a2a")
    if not a:
        return
    topbar(page, "A2A 제휴사", "다른 회사의 에이전트 2곳과 Agent2Agent 로 협업합니다. 회사마다 사전 등록한 공개키로 서명 카드를 검증하고, 고객이 동의한 계약 항목만 보냅니다.")
    mode = st.radio("전달 방식", list(A2A_MODES), index=list(A2A_MODES).index(a["mode"]), horizontal=True, key="a2a_mode", format_func=A2A_MODES.get)
    if mode != a["mode"] and not need_stepup(api("POST", "/ops/a2a/mode", json={"mode": mode})):
        st.rerun()
    for col, (pid, p) in zip(st.columns(2, gap="medium"), a["partners"].items()):
        tr, c = p["trust"], p["card"]
        with col, st.container(key=f"partner_{pid}"):
            head = (f"<div class='flex flex-wrap items-center gap-2'>{pill('서명 검증 통과', 'green', True)}<b class='text-ink'>{esc(c['provider'])}</b></div>"
                    f"<div class='mt-1 text-[.76rem] text-sub'>{esc(c['name'])} v{esc(c['version'])} · A2A {esc(c['protocol'])}</div>"
                    if c else f"<div class='flex flex-wrap items-center gap-2'>{pill('협업 거부', 'red', True)}<b class='text-ink'>{esc(tr['partner'])}</b></div>"
                              f"<div class='code'>{esc(p['error'])}</div>")
            rows = [("계약", f"{esc(tr['contract'])} · 등록 {esc(tr['onboarded'])}"), ("스킬", f"{esc(', '.join(tr['allowed_skills']))} ({esc(tr['purpose'])})"),
                    ("필요한 동의", esc(tr["consent"])), ("보내는 항목", esc(tr["data_shared"]))]
            rows += [("서명 키", f"<code>{esc(c['kid'])}</code> · 카드 {esc(c['hash'])}")] if c else []
            bs = p["breaker"]
            show(f"<div class='mb-3 flex items-start gap-3'><span class='cp-ico bg-go-soft text-go-dark'>{icon('fa-handshake')}</span><div class='min-w-0'>{head}</div></div>"
                 + kv(rows) + "<div class='breaker'>" + "".join(f"<span class='{'on ' + s if s == bs else ''}'>{lb}</span>" for s, lb in
                                                                (("closed", "정상(닫힘)"), ("half_open", "시험(반열림)"), ("open", "차단(열림)")))
                 + f"</div><div class='cp-muted my-2'>연속 실패 {p['failures']}회 · 3회면 60초 차단</div>")
            fault = st.selectbox("장애 주입(시연)", ["none", "slow", "error503", "tampered_card", "bad_card"], key=f"fault_{pid}",
                                 format_func=lambda m: {"none": "정상", "slow": "지연", "error503": "503 장애", "tampered_card": "카드 변조(받는 데이터 확대)", "bad_card": "서명 없는 카드"}[m])
            x, y = st.columns(2)
            if x.button("적용 (ops:admin)", key=f"apply_{pid}", type="primary", width="stretch"):
                if not need_stepup(api("POST", "/ops/a2a/fault", json={"partner": pid, "mode": fault})):
                    ss.flash = f"{tr['partner']} 장애 주입: {fault}"
                st.rerun()
            if y.button("서킷 초기화", key=f"reset_{pid}", width="stretch"):
                need_stepup(api("POST", "/ops/a2a/reset"))
                st.rerun()
            show(tbl(["시각", "방식", "결과", "시도", "보낸 항목", "버린 항목"], [
                [esc(x_["ts"]), esc(x_["mode"]), pill(x_["status"], "green" if x_["status"] == "completed" else "red"), str(x_["attempts"]),
                 f"<span class='text-sub'>{esc(', '.join(x_['sent_fields']))}</span>", f"<span class='text-sub'>{esc(', '.join(x_['dropped_fields']) or '-')}</span>"]
                for x_ in p["calls"][:6]]))
    stepup_box()


def page_commerce(page: str) -> None:
    c = get("/ops/commerce")
    if not c:
        return
    topbar(page, "거래 · saga", "판정서 발행(되돌릴 수 없음)과 가계약 saga(잡아 두기 → 계약금 결제 → 가계약서, 실패 시 역순 보상)를 봅니다.")
    show(kpis([kpi("발행 판정서", str(len(c["published"])), "평가사 서명 후에만", True, "fa-stamp"), kpi("가계약", str(len(c["contracts"])), "48시간 잡아 두기", ico="fa-file-contract"),
               kpi("결제", str(len(c["payments"])), f"환불 {len(c['refunds'])}", ico="fa-credit-card"),
               kpi("잡아 둔 차량", str(sum(1 for h in c["holds"] if not h.get("released"))), "현재", ico="fa-car"),
               kpi("장애 주입", c["faults"]["mode"], "가격 변경 " + (", ".join(c["price_override"]) or "없음"), ico="fa-bug"),
               kpi("saga 기록", str(len(c["deals"])), "성공·보상 포함", ico="fa-receipt")]))
    a, b = st.columns([0.58, 0.42], gap="medium")
    show(card("가계약 기록", tbl(["실행", "매물", "결과", "단계"], [
        [f"<code>{esc(d['run_id'])}</code>", plate(d["vid"], True), pill(d["status"], "green" if d["status"] == "reserved" else "red"),
         f"<span class='text-sub'>{esc(' → '.join(('✓' if s['ok'] else '×') + s['step'] for s in d['detail'].get('steps', [])))}</span>"] for d in c["deals"][:20]]),
        "fa-receipt"), a)
    with b, st.container(key="panel_cfault"):
        show(f"<div class='mb-1 flex items-center gap-2 text-[.95rem] font-extrabold text-ink'>{icon('fa-bug')}saga 장애 주입(시연)</div>"
             "<div class='cp-muted mb-2'>전자계약 실패 → 결제·잡아 두기 자동 보상 / 판정 뒤 딜러가 가격 인상 → 거래 승인 무효</div>")
        mode = st.selectbox("장애", ["none", "contract_fail", "price_change"], key="cfault",
                            format_func=lambda m: {"none": "정상", "contract_fail": "전자계약 실패", "price_change": "판매가 +100만 원"}[m])
        vid = st.text_input("가격을 바꿀 매물", value="CP-1013", key="cfault_vid") if mode == "price_change" else ""
        if st.button("적용 (ops:admin)", key="cfault_apply", type="primary", width="stretch"):
            if not need_stepup(api("POST", "/ops/commerce/fault", json={"mode": mode, "vid": vid})):
                ss.flash = f"거래 장애 주입: {mode} {vid}"
            st.rerun()
        stepup_box()


def page_costs(page: str) -> None:
    c = get("/ops/costs")
    if not c:
        return
    topbar(page, "비용 · FinOps", "모든 LLM 호출을 실행·고객·에이전트·모델 등급별로 기록합니다. 모의 모드라 실제 청구는 0이며 '실제 모델 단가로 쳤을 때' 값을 보여 줍니다.")
    show(kpis([kpi("총비용", f"${c['total_usd']:.4f}", f"판정 {c['runs']}건", True, "fa-coins"),
               kpi("건당", f"${c['per_verdict_usd']:.4f}", f"예산 ${c['budget_per_verdict']}", ico="fa-receipt"),
               kpi("입력 토큰", f"{c['tokens_in']:,}", "prompt", ico="fa-arrow-right-to-bracket"), kpi("출력 토큰", f"{c['tokens_out']:,}", "completion", ico="fa-arrow-right-from-bracket"),
               kpi("Batch API 절감", f"${c['batch_saving_usd']:.4f}", "50% 할인 가정", ico="fa-layer-group"),
               kpi("캐싱 절감", f"${c['cache_saving_usd']:.4f}", "공통 접두부 60%", ico="fa-database")]))
    for col, (title, key, ico) in zip(st.columns(3, gap="medium"), (("에이전트별", "by_agent", "fa-robot"), ("모델 등급별", "by_model", "fa-microchip"),
                                                                     ("고객별", "by_customer", "fa-users"))):
        with col, st.container(key=f"panel_cost_{key}"):
            show(f"<div class='mb-2 flex items-center gap-2 text-[.95rem] font-extrabold text-ink'>{icon(ico)}{title}</div>" + hbars(c[key]))


def page_quality(page: str) -> None:
    q = get("/ops/quality")
    r = (q or {}).get("report")
    if not r:
        st.info("eval/report.json 이 없습니다 — python -m eval.run_eval")
        return
    rel = r["release"]
    topbar(page, "품질 · Release Gate", f"평가 {esc(r['generated'])} · 모델 {esc(r['model'])} · 골든셋 {r['golden']['passed']}/{r['golden']['total']}",
           pill("배포 가능" if rel["release"] else "배포 중단", "green" if rel["release"] else "red", True))
    show("<div class='grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4'>" + "".join(
        f"<div class='rounded-2xl border border-line bg-white p-4 shadow-soft'><div class='flex items-center justify-between gap-2'>"
        f"<span class='text-[.84rem] font-extrabold text-ink'>{esc(k)}</span>{pill('통과', 'green', ico='fa-check') if g['result'] == 'pass' else pill(g['result'], 'red')}</div>"
        f"<div class='mt-1 font-num text-[1.5rem] font-extrabold text-ink'>{g['value']}</div><div class='text-[.72rem] text-sub'>{esc(g['desc'])} · 기준 {g['threshold']}</div>"
        f"<div class='mt-2 h-1 rounded-full {'bg-go' if g['result'] == 'pass' else 'bg-stop'}'></div></div>" for k, g in rel["gates"].items()) + "</div>")
    b, c = r["verdict"], r["chat"]
    show(kpis([kpi("Step", str(b["step"]), "도구 사용 과정", ico="fa-shoe-prints"), kpi("Plan", str(b["plan"]), "계획·병렬 진단", ico="fa-diagram-project"),
               kpi("E2E", str(b["e2e"]), "판정·조건·견적", True, "fa-flag-checkered"), kpi("Rubric", str(b["rubric"]), "형식·표시 의무", ico="fa-list-check"),
               kpi("Ragas faithfulness", str(c["ragas"]["faithfulness"]), "문의 챗", ico="fa-comments"),
               kpi("시뮬레이션", f"{r['simulation']['pass_rate'] * 100:.0f}%", f"{r['simulation']['total']}건", ico="fa-vial")]))
    x, y = st.columns([0.6, 0.4], gap="medium")
    with x, st.container(key="panel_golden"):
        show(f"<div class='mb-2 flex items-center gap-2 text-[.95rem] font-extrabold text-ink'>{icon('fa-medal')}판정 골든셋 — 에이전트 4종 채점</div>"
             + tbl(["ID", "시나리오", "판정", "결과", "재작성", "critic 검사"], [
                 [esc(x_["id"]), esc(x_["desc"]), esc(x_["verdict"]), pill("통과", "green") if x_["pass"] else pill("실패", "red"), str(x_["revisions"]),
                  f"<span class='text-sub'>{esc(', '.join(sorted(set(x_['issues']))))}</span>"] for x_ in b["cases"]]))
    with y, st.container(key="panel_ragas"):
        show(f"<div class='mb-2 flex items-center gap-2 text-[.95rem] font-extrabold text-ink'>{icon('fa-scale-balanced')}문의 챗 Ragas · 평가자 보정</div>"
             + hbars(c["ragas"], lambda v: f"{v:.3f}")
             + f"<div class='cp-muted mt-2'>3인 라벨 Fleiss κ {r['calibration']['fleiss_kappa']} · LLM judge 위치 편향 제거 "
               f"{r['calibration']['judge_acc_biased']} → {r['calibration']['judge_acc_debiased']}</div>"
             + "<div class='mb-1 mt-4 text-[.72rem] font-bold uppercase tracking-widest text-sub'>보안 (OWASP LLM Top 10)</div>"
             + "".join(f"<div class='flex items-center gap-2 py-0.5 text-[.8rem] text-ink/80'>{icon('fa-circle-check', 'text-go') if ok else icon('fa-circle-xmark', 'text-stop')}"
                       f"{esc(k)}</div>" for k, ok in r["security"]["scenarios"].items()))


KG_QUESTIONS = ["리콜 미조치 매물 알려줘", "CP-1013 리콜 대상이야?", "RC-2026-007 대상 차량은?", "한결 미르 부품 알려줘"]
CLASS_KO = {"public": ("고객 공개", "green"), "internal": ("사내", "amber"), "restricted": ("제한", "red")}


def page_lake(page: str) -> None:
    lk = get("/ops/lake")
    if not lk:
        return
    L, gs = lk["layers"], lk["graph"]
    topbar(page, "Knowledge Lake · 관계 그래프", f"원천 → 정제 → 색인 + 그래프 · 내 열람 등급 <b>{esc(lk['max_class'])}</b> 이하만 보입니다(원가 대장·상담 기록은 제한 등급).")
    show("<div class='grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4'>" + "".join(
        f"<div class='relative rounded-2xl border border-line bg-white p-4 shadow-soft'><div class='flex items-center gap-2 text-[.74rem] font-bold text-sub'>"
        f"<span class='flex h-7 w-7 items-center justify-center rounded-lg bg-cloud text-ink/70'>{icon(ic)}</span>{t}</div>"
        f"<div class='mt-2 font-num text-[1.6rem] font-extrabold text-ink'>{v}</div><div class='text-[.72rem] text-sub'>{s}</div></div>" for ic, t, v, s in (
            ("fa-box-archive", "원천(raw)", L["raw_files"], esc(", ".join(f"{k} {v}" for k, v in L["by_format"].items()))),
            ("fa-broom", "정제(clean)", L["clean_docs"], f"OCR 검토 대기 {len(L['review'])} · 마스킹 {sum(L['masked'].values())}"),
            ("fa-magnifying-glass", "색인 · 내 등급", lk["chunks"], f"BM25 + 해시 임베딩 · {L['ms']['index']}ms"),
            ("fa-diagram-project", "관계 그래프", f"{gs['nodes']}/{gs['edges']}", f"노드/관계 · 스키마 밖 {gs['rejected']}건 버림"))) + "</div>")
    a, b = st.columns(2, gap="medium")
    with a, st.container(key="panel_kg"):
        show(f"<div class='mb-1 flex items-center gap-2 text-[.95rem] font-extrabold text-ink'>{icon('fa-terminal')}Text2Cypher 콘솔</div>")
        q = st.selectbox("질문", KG_QUESTIONS, key="kgq")
        k = api("POST", "/ops/kg", json={"question": q})
        if k.status_code == 200:
            kd = k.json()
            for res in kd["results"]:
                st.code(res["cypher"], language="cypher")
                show(tbl([esc(c) for c in res["rows"][0]] if res["rows"] else ["결과"], [[esc(v) for v in row.values()] for row in res["rows"][:8]]))
            st.graphviz_chart(kd["dot"], width="stretch")
    with b:
        show(card("문서", tbl(["문서", "분류", "종류", "청크"], [
            [f"<b>{esc(d['title'])}</b><div class='cp-muted'>{esc(d['doc_id'])} · {esc(d['source'])}</div>", pill(*CLASS_KO[d["class"]]), esc(d["category"]), str(d["chunks"])]
            for d in lk["documents"]]), "fa-folder-open"))
        if L["review"]:
            show(card("OCR 사람 검토 대기", "".join(f"<div class='cp-muted py-0.5'>{esc(r['doc_id'])} {r['page']}쪽 · {esc(r['title'])} · 신뢰도 {r['confidence']}</div>"
                                               for r in L["review"]), "fa-eye"))
