"""고객 화면 — 중고차 커머스. 상단바(메뉴) → 내차사기 · 매물 상세와 판정 받기(SSE) · 내 판정서와 가계약 · 찜·비교 · 물어보기 · 내 정보.

이동: 메뉴는 라디오 cnav, 상세는 ss.vid(매물) · ss.rid(판정서). 메뉴를 바꾸면 둘 다 비운다.
"""
from __future__ import annotations

import datetime as dt
import json

import httpx
import streamlit as st

from cp_client import API, api, get, logout, ss
from cp_components import (IMG, REF_RE, SEG_ICON, STATUS_TONE, avatar, brand, car_top, card, empty_state, esc, icon, kdate, kv, lamps, manwon, nav_icons,
                           page_head, pill, plate, report, show, stage, stagebar, tbl, unsplash, verdict_pill, won)

NAV = ["내차사기", "내 판정서", "찜·비교", "물어보기", "내 정보"]
NAV_ICON = ["fa-car", "fa-file-signature", "fa-heart", "fa-comments", "fa-user"]
SEGMENTS = ["전체", "경차", "중형 세단", "미니밴", "전기 SUV"]
SORTS = {"낮은 가격": lambda x: x["price"], "최신 연식": lambda x: -x["year"], "짧은 주행": lambda x: x["km"]}
SHOWN = ("published", "reserved", "declined", "reserve_failed")
CONSENT_TXT = {"loan": ("누리캐피탈 할부 견적", "판매가·선수금·할부 기간·신용등급 구간"),
               "insurance": ("다온손해보험 보험료 견적", "차종·연식·연령대·운전 경력 구간")}
NODE_KO = {"plan": "접수·계획", "inspector": "점검기록부 판독", "historian": "리콜·정비·보험 이력 대조", "appraiser": "시세·유지비·적합도",
           "partner": "제휴사 견적(A2A)", "judge": "판정 기준표 계산", "writer": "판정서 작성", "critic": "근거·고지 검증", "sign": "평가사 서명 대기"}
DEAL_STEP = {"hold_vehicle": "차량 잡아 두기", "charge_deposit": "계약금 결제", "issue_contract": "가계약서 발급",
             "refund_deposit": "계약금 환불(보상)", "release_hold": "잡아 두기 해제(보상)"}


def customer_view() -> None:
    me = get("/me", {}) or {}
    runs = (get("/my/runs", {}) or {}).get("runs", [])
    topnav(me, runs)
    with st.container(key="pg"):
        if ss.flash:
            st.success(ss.flash, icon=":material/check_circle:")
            ss.flash = None
        page = ss.get("cnav", NAV[0])
        if ss.rid:
            report_page(ss.rid, runs)
        elif ss.vid:
            listing_page(ss.vid, runs)
        elif page == "내차사기":
            shop(me, runs)
        elif page == "내 판정서":
            my_reports(runs)
        elif page == "찜·비교":
            compare(me, runs)
        elif page == "물어보기":
            chat_page()
        else:
            profile_page(me)


def topnav(me: dict, runs: list[dict]) -> None:
    pending = sum(1 for r in runs if r["status"] == "published")
    with st.container(key="topnav"):
        a, b, c = st.columns([1.25, 4.2, 1.9], vertical_alignment="center")
        show(brand(32), a)
        with b:
            nav_icons("cnav", NAV_ICON)
            st.radio("메뉴", NAV, key="cnav", horizontal=True, label_visibility="collapsed",
                     format_func=lambda x: f"{x} · {pending}" if x == "내 판정서" and pending else x, on_change=lambda: ss.update(vid=None, rid=None))
        with c:
            x, y = st.columns([3, 1], vertical_alignment="center")
            show(f"<div class='flex items-center justify-end gap-2.5'>{avatar(me.get('name', ''), 34)}<div class='min-w-0 leading-tight'>"
                 f"<div class='truncate text-[.86rem] font-extrabold text-ink'>{esc(me.get('name', ''))}</div>"
                 f"<div class='truncate text-[.7rem] text-sub'>{esc(me.get('purpose', ''))}</div></div></div>", x)
            if y.button("", key="cust_logout_top", icon=":material/logout:", help="로그아웃", type="tertiary"):
                logout()


def latest_run(runs: list[dict], vid: str) -> dict | None:
    return next((r for r in runs if r["vid"] == vid and r["status"] != "failed"), None)


def back(label: str, key: str) -> bool:
    return st.button(label, key=key, icon=":material/arrow_back:", type="tertiary")


# ======================================================================= 내차사기 (매물 목록)
def shop(me: dict, runs: list[dict]) -> None:
    data = get("/listings", {}) or {"items": []}
    all_items = data["items"]
    show(f"<div class='relative mt-2 overflow-hidden rounded-[28px] bg-asphalt px-6 pb-20 pt-9 text-white md:px-10 md:pb-24 md:pt-12'>"
         f"<div class='photo absolute inset-0 opacity-60' style=\"background-image:url('{unsplash(IMG['road'], 1800, 700)}')\"></div>"
         f"<div class='absolute inset-0 bg-gradient-to-r from-ink via-ink/85 to-ink/30'></div>"
         f"<div class='relative max-w-2xl'><div class='cp-eyebrow text-signal'>{icon('fa-car-side')}TODAY'S LINE-UP</div>"
         f"<div class='mt-2 font-display text-[1.7rem] font-bold leading-snug md:text-[2.3rem]'>{esc(me.get('name', ''))}님, 사기 전에 <span class='text-signal'>판정부터</span></div>"
         f"<p class='mb-0 mt-3 text-[.92rem] leading-relaxed text-white/70'>모든 매물은 판정을 받아 볼 수 있어요. 판정은 무료이고, 인증 평가사가 서명한 뒤 도착합니다.</p>"
         f"<div class='mt-5 flex flex-wrap gap-2'>{pill('판정 무료', 'glass', ico='fa-gift')}{pill('평가사 서명 후 발행', 'glass', ico='fa-stamp')}"
         f"{pill('계약금 10만 원 · 48시간 잡아 두기', 'glass', ico='fa-handshake')}</div></div>"
         f"<div class='absolute right-8 top-9 hidden text-right md:block md:top-12'><div class='font-num text-[3.2rem] font-extrabold leading-none text-signal'>{len(all_items)}</div>"
         f"<div class='text-[.75rem] text-white/60'>판매 중 매물</div></div></div>")
    with st.container(key="filters"):
        seg = st.radio("차급", SEGMENTS, horizontal=True, key="f_seg", label_visibility="collapsed")
        f2, f3, f4 = st.columns([1.1, 2.4, 1.2], vertical_alignment="bottom")
        only = f2.toggle("판정 가능만", value=True, key="f_ins", help="성능·상태점검기록부가 등록된 매물")
        budget = f3.slider("예산(만 원)", 500, 5000, int(me.get("budget", 3000)), step=100, key="f_budget")
        sort = f4.selectbox("정렬", list(SORTS), key="f_sort")
    items = [x for x in all_items if (seg == "전체" or x["segment"] == seg) and (not only or x["inspection"]) and x["price"] <= budget]
    items.sort(key=SORTS[sort])
    show(f"<div class='mb-1 mt-6 flex flex-wrap items-end justify-between gap-2'><div class='text-[1.15rem] font-extrabold text-ink'>{esc(seg)} "
         f"<span class='font-num text-signal-dark'>{len(items)}</span>대</div><div class='text-[.8rem] text-sub'>{icon('fa-wallet', 'mr-1')}예산 {budget:,}만 원 이하 · {esc(sort)} 순</div></div>")
    if not items:
        show(empty_state("fa-magnifying-glass", "조건에 맞는 매물이 없어요", "예산을 올리거나 차급·‘판정 가능만’ 조건을 바꿔 보세요."))
        return
    wish = set(me.get("wishlist", []))
    with st.container(key="grid"):
        for x in items:
            listing_card(x, latest_run(runs, x["vid"]), x["vid"] in wish)


def listing_card(x: dict, r: dict | None, wished: bool) -> None:
    with st.container(key=f"card_{x['vid'].replace('-', '_')}"):
        badges = (pill("판정 가능", "green", ico="fa-circle-check") if x["inspection"] else pill("기록부 미등록", "gray"))
        badges += pill("카픽 인증", "navy", ico="fa-award") if x["certified"] else pill("제휴 딜러", "outline")
        heart = (f"<span class='absolute right-3 top-3 z-[2] flex h-9 w-9 items-center justify-center rounded-full bg-white/90 shadow-soft "
                 f"{'text-stop' if wished else 'text-muted'}'>{icon('fa-heart' if wished else 'r:fa-heart')}</span>")
        status = ""
        if r and r["status"] in SHOWN:
            status = verdict_pill(r["verdict"], r["score"])
        elif r and r["status"] in ("running", "pending_appraiser", "pending_audit"):
            status = pill(r["status_label"], STATUS_TONE.get(r["status"], "gray"), True)
        specs = [("fa-road", f"{x['km']:,}km"), ("fa-gas-pump", x["fuel"]), ("fa-car-burst", x["accident"]), ("fa-palette", x["color"])]
        show(stage(x["segment"], x["color"], "h-44", f"<div class='absolute left-3 top-3 z-[2] flex flex-wrap gap-1.5'>{badges}</div>{heart}")
             + f"<div class='px-5 pt-4'><div class='flex items-center justify-between gap-2'>{plate(x['vid'], True)}"
             f"<span class='truncate text-[.72rem] text-sub'>{icon('fa-location-dot', 'mr-1')}{esc(x['branch'])} · {kdate(x['listed_at'], False)} 등록</span></div>"
             f"<div class='mt-2.5 truncate text-[1.05rem] font-extrabold text-ink'>{esc(x['model'])} <span class='font-semibold text-sub'>{x['year']}년식</span></div>"
             f"<div class='mt-2 grid grid-cols-2 gap-x-3 gap-y-1 text-[.76rem] text-sub'>"
             + "".join(f"<span class='truncate'>{icon(ic, 'mr-1.5 w-3.5 text-center text-muted')}{esc(t)}</span>" for ic, t in specs)
             + f"</div><div class='mt-3 flex min-h-[34px] items-end justify-between gap-2 border-t border-cloud pt-3'>"
             f"<div class='font-num text-[1.65rem] font-extrabold leading-none text-ink'>{x['price']:,}<small class='ml-1 font-sans text-[.78rem] font-bold text-sub'>만 원</small></div>"
             f"<div class='flex flex-wrap justify-end gap-1'>{status}</div></div></div>")
        if st.button("자세히 보고 판정 받기" if x["inspection"] else "자세히 보기", key=f"open_{x['vid']}", width="stretch"):
            ss.vid = x["vid"]
            st.rerun()


# ======================================================================= 매물 상세 + 판정 받기
def listing_page(vid: str, runs: list[dict]) -> None:
    if back("목록으로", "back_list"):
        ss.vid = None
        st.rerun()
    x = get(f"/listings/{vid}")
    if not x:
        st.warning("없는 매물입니다")
        return
    left, right = st.columns([1.6, 1], gap="large")
    with left:
        badges = (pill("카픽 인증", "navy", ico="fa-award") if x["certified"] else pill("제휴 딜러", "outline")) + pill(x["segment"], "outline", ico=SEG_ICON.get(x["segment"], "fa-car"))
        show("<div class='overflow-hidden rounded-[28px] border border-line bg-white shadow-soft'>"
             + stage(x["segment"], x["color"], "h-64 md:h-80", f"<div class='absolute left-5 top-5 z-[2] flex flex-wrap items-center gap-2'>{plate(vid)}{badges}</div>")
             + f"<div class='px-6 pb-6 pt-5'><div class='text-[.8rem] text-sub'>{icon('fa-store', 'mr-1')}{esc(x['seller'])} · {esc(x['branch'])} 지점</div>"
             f"<div class='cp-title mt-1 text-[1.6rem] md:text-[2rem]'>{esc(x['maker'])} {esc(x['model'])} <span class='text-sub'>{x['year']}년식</span></div>"
             f"<div class='mt-5 grid grid-cols-2 gap-3 md:grid-cols-4'>"
             + "".join(f"<div class='rounded-2xl bg-paper px-4 py-3'><div class='text-[.72rem] text-sub'>{icon(ic, 'mr-1.5 text-muted')}{esc(k)}</div>"
                       f"<div class='mt-1 text-[.92rem] font-extrabold text-ink'>{esc(v)}</div></div>" for ic, k, v in (
                           ("fa-calendar", "최초등록", kdate(x["first_reg"], False)), ("fa-road", "주행거리", f"{x['km']:,}km"), ("fa-gas-pump", "연료", x["fuel"]),
                           ("fa-car-side", "차급", x["segment"]), ("fa-users", "좌석", f"{x['seats']}인승"), ("fa-palette", "색상", x["color"]),
                           ("fa-bolt", "연비", f"{x['model_info']['efficiency']}{'km/kWh' if x['fuel'] == '전기' else 'km/L'}"), ("fa-car-burst", "사고 판정", x["accident"])))
             + "</div><div class='mt-4 flex flex-wrap gap-1.5'>" + "".join(pill(o, "outline", ico="fa-check") for o in x["options"]) + "</div></div></div>")
        ins, rc = x["inspection_summary"], x["recalls"]
        recalls = "".join(f"<div class='mt-2 flex items-center gap-2 rounded-xl px-3 py-2 text-[.82rem] font-semibold "
                          f"{'bg-go-soft text-go-dark' if r['done'] else 'bg-stop-soft text-stop-dark'}'>{icon('fa-circle-check' if r['done'] else 'fa-triangle-exclamation')}"
                          f"{esc(r['recall'])} {esc(r['part'])} — {'조치 완료' if r['done'] else '미조치'}</div>" for r in rc) \
            or f"<div class='mt-2 flex items-center gap-2 rounded-xl bg-go-soft px-3 py-2 text-[.82rem] font-semibold text-go-dark'>{icon('fa-circle-check')}리콜 대상 아님</div>"
        insp = (f"<div class='mt-4 rounded-xl bg-paper px-3 py-2.5 text-[.8rem] text-sub'>{icon('fa-file-lines', 'mr-1.5')}성능·상태점검기록부 "
                f"{kdate(ins['inspected_at'], False)} 점검 · {ins['age_days']}일 전" + (" · <b class='text-caution-dark'>유효기간 경과</b>" if ins["expired"] else "") + "</div>"
                if ins["exists"] else f"<div class='mt-4 rounded-xl bg-stop-soft px-3 py-2.5 text-[.8rem] font-semibold text-stop-dark'>{icon('fa-ban', 'mr-1.5')}"
                                      "성능·상태점검기록부 미등록 — 판정할 수 없습니다</div>")
        show(card("외판 상태 · 리콜", f"<div class='grid grid-cols-1 items-start gap-6 sm:grid-cols-[170px_1fr]'><div class='mx-auto'>{car_top(x['replaced'], x['repaired'], 170)}</div><div>"
                  f"<div class='grid grid-cols-2 gap-2'><div class='rounded-xl bg-paper px-3 py-2.5'><div class='text-[.72rem] text-sub'>교환(X)</div>"
                  f"<div class='text-[.88rem] font-bold text-ink'>{esc(', '.join(x['replaced']) or '없음')}</div></div><div class='rounded-xl bg-paper px-3 py-2.5'>"
                  f"<div class='text-[.72rem] text-sub'>판금(W)</div><div class='text-[.88rem] font-bold text-ink'>{esc(', '.join(x['repaired']) or '없음')}</div></div></div>"
                  f"{recalls}{insp}</div></div>", "fa-car-on"))
        show(f"<div class='rounded-3xl border border-grape/20 bg-grape-soft/50 p-5'><div class='flex flex-wrap items-center gap-2 text-[.8rem] text-grape-dark'>"
             f"{pill('판매자 주장', 'violet', ico='fa-quote-left')}판매자가 직접 쓴 글입니다. 카픽이 검증한 내용이 아니며, 판정서에서 기록과 대조합니다.</div>"
             f"<div class='mt-3 whitespace-pre-wrap text-[.92rem] leading-[1.8] text-ink/80'>{esc(x['description'])}</div></div>")
    with right, st.container(key="buybox"):
        buy_box(vid, x, latest_run(runs, vid))


def buy_box(vid: str, x: dict, r: dict | None) -> None:
    show(f"<div class='text-[.78rem] font-semibold text-sub'>판매가</div><div class='font-num text-[2.4rem] font-extrabold leading-none text-ink'>{x['price']:,}"
         f"<small class='ml-1 font-sans text-base font-bold text-sub'>만 원</small></div>"
         f"<div class='mt-2 text-[.78rem] text-sub'>{icon('fa-store', 'mr-1')}{esc(x['seller'])} · 판정서 발행 후 계약금 10만 원으로 48시간 잡아 두기</div>")
    if r:
        show(f"<div class='rounded-2xl border border-line bg-paper p-4'><div class='mb-2 flex flex-wrap items-center justify-between gap-2'>"
             f"{pill(r['status_label'], STATUS_TONE.get(r['status'], 'gray'), True)}<code>{esc(r['run_id'])}</code></div>{stagebar(r['status'], bool(r['needs_audit']))}</div>")
        if st.button("내 판정서 보기", key="see_rep", type="primary", width="stretch", icon=":material/description:"):
            ss.rid, ss.vid = r["run_id"], None
            st.rerun()
    if not x["inspection"]:
        st.info("이 매물은 성능·상태점검기록부가 아직 등록되지 않아 판정할 수 없습니다.", icon=":material/info:")
        return
    if r and r.get("active"):
        st.info("이 매물은 이미 진행 중이거나 유효한 판정이 있습니다. 판정서 유효기간(7일)이 지나면 다시 받을 수 있습니다.", icon=":material/info:")
        return
    show(f"<div class='mt-1 border-t border-cloud pt-4'><div class='flex items-center gap-2 text-[1.05rem] font-extrabold text-ink'>"
         f"<span class='cp-ico h-8 w-8 rounded-lg bg-ink text-sm text-signal'>{icon('fa-gauge-high')}</span>카픽 구매 판정 받기</div>"
         f"<div class='mt-1 text-[.78rem] text-sub'>무료 · 약 1분 + 평가사 서명. AI 에이전트들이 기록을 대조해 판정서를 쓰고, 담당 인증 평가사가 서명한 뒤 도착합니다. "
         f"서명 전 초안은 고객에게 보이지 않습니다.</div><div class='mt-4 text-[.78rem] font-bold text-ink'>비용 안내에 쓸 제휴 견적 (선택)</div></div>")
    cons = []
    for k, (name, fields) in CONSENT_TXT.items():
        if st.checkbox(name, key=f"cons_{k}_{vid}", value=False, help=f"제공 항목: {fields} · 이름·연락처는 보내지 않아요"):
            cons.append(k)
    if st.button("판정 받기", key="ask_verdict", type="primary", width="stretch", icon=":material/speed:"):
        request_verdict(vid, cons)
    show("<div class='grid gap-2 text-[.75rem] text-sub'>"
         + "".join(f"<div class='flex items-center gap-2'>{icon(ic, 'w-4 text-center text-go')}{t}</div>" for ic, t in (
             ("fa-scale-balanced", "공개된 판정 기준표로 점수 계산"), ("fa-stamp", "인증 평가사 서명 후에만 발행"), ("fa-rotate-left", "가계약 실패 시 자동 환불")))
         + "</div>")


def request_verdict(vid: str, consents: list[str]) -> None:
    box = st.container(key="line")
    status = box.status("검차 라인에 올렸습니다", expanded=True)
    done, error = None, None
    try:
        with httpx.stream("POST", f"{API}/verdicts/stream", json={"vid": vid, "consents": consents},
                          headers={"Authorization": f"Bearer {ss.token}"}, timeout=180) as r:
            if r.status_code != 200:
                r.read()
                try:
                    error = r.json().get("detail", r.status_code)
                except ValueError:
                    error = r.status_code
            else:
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
                        error = e.get("error")
    except httpx.HTTPError as e:
        error = f"서버 연결 실패 — {e}"
    if done:
        status.update(label="판정서 작성 완료 — 인증 평가사 서명을 기다리고 있어요", state="complete")
        ss.flash = "판정서를 작성했습니다. 담당 인증 평가사가 서명하면 '내 판정서'에 도착합니다."
        ss.rid, ss.vid = done["run_id"], None
        st.rerun()
    status.update(label=f"판정할 수 없습니다: {error or '응답 없음'}", state="error")


# ======================================================================= 내 판정서
def my_reports(runs: list[dict]) -> None:
    show(page_head("내 판정서", "서명된 판정서만 열람할 수 있어요. 판정서 유효기간은 발행일부터 7일입니다.", "MY REPORTS", "fa-file-signature",
                   pill(f"전체 {len(runs)}건", "outline") + pill(f"열람 가능 {sum(r['status'] in SHOWN for r in runs)}", "green", True)))
    if not runs:
        show(empty_state("fa-file-circle-question", "아직 판정 요청이 없어요", "내차사기에서 마음에 드는 매물의 ‘판정 받기’를 눌러 보세요."))
        return
    from app.domain import listings
    with st.container(key="grid"):
        for r in runs:
            v = listings()[r["vid"]]
            shown = r["status"] in SHOWN
            with st.container(key=f"rc_{r['run_id'].replace('-', '_')}"):
                show(stage(v["segment"], v["color"], "h-36", f"<div class='absolute left-3 top-3 z-[2]'>{pill(r['status_label'], STATUS_TONE.get(r['status'], 'gray'), True)}</div>")
                     + f"<div class='px-5 pt-4'><div class='flex items-center justify-between gap-2'>{plate(r['vid'], True)}<code>{esc(r['run_id'])}</code></div>"
                     f"<div class='mt-2 text-[1rem] font-extrabold text-ink'>{esc(v['model'])} <span class='font-semibold text-sub'>{v['year']}년식 · {v['price']:,}만 원</span></div>"
                     f"<div class='mt-2'>{verdict_pill(r['verdict'], r['score']) if shown else pill('평가사 확인 중 — 판정 비공개', 'gray', ico='fa-lock')}</div>"
                     f"<div class='mt-3'>{stagebar(r['status'], bool(r['needs_audit']))}</div></div>")
                if st.button("판정서 열기" if shown else "진행 상황 보기", key=f"op_{r['run_id']}", width="stretch"):
                    ss.rid = r["run_id"]
                    st.rerun()


def report_page(rid: str, runs: list[dict]) -> None:
    if back("내 판정서", "back_rep"):
        ss.rid = None
        st.rerun()
    row = next((r for r in runs if r["run_id"] == rid), None)
    if not row:
        st.warning("판정서를 찾을 수 없습니다")
        return
    data = get("/my/reports", {}) or {}
    rep = next((x for x in data.get("reports", []) if x["run_id"] == rid), None)
    if not rep:
        show(f"<div class='mx-auto max-w-3xl overflow-hidden rounded-[28px] border border-line bg-white shadow-soft'>"
             f"<div class='relative h-44 bg-asphalt'><div class='photo absolute inset-0 opacity-50' style=\"background-image:url('{unsplash(IMG['inspect'], 1200, 400)}')\"></div>"
             f"<div class='absolute inset-0 bg-gradient-to-t from-ink to-transparent'></div><div class='absolute bottom-5 left-6 flex items-center gap-3 text-white'>"
             f"<span class='cp-ico bg-signal text-ink'>{icon('fa-hourglass-half')}</span><div><div class='font-display text-xl font-bold'>판정서를 확인하고 있어요</div>"
             f"<div class='text-[.8rem] text-white/60'>{plate(row['vid'], True)} <code>{esc(row['run_id'])}</code></div></div></div></div>"
             f"<div class='p-6'>{stagebar(row['status'], bool(row['needs_audit']))}<p class='mb-0 mt-4 text-[.9rem] leading-relaxed text-sub'>AI 가 쓴 판정서는 담당 인증 평가사가 "
             f"근거를 확인하고 서명해야 발행됩니다{' · 비추천·사고·판독 불가 같은 판정은 품질감사가 한 번 더 확인합니다' if row['needs_audit'] else ''}. "
             f"서명 전에는 점수와 판정을 보여 드리지 않아요.</p><div class='mt-3'>{pill(row['status_label'], STATUS_TONE.get(row['status'], 'gray'), True)}</div></div></div>")
        return
    from app.security.aserver import USERS
    d = rep["report"]
    signer = USERS.get(rep["signed_by"], {}).get("name", rep["signed_by"])
    auditor = USERS.get(rep["audited_by"], {}).get("name", rep["audited_by"]) if rep["audited_by"] else ""
    left, right = st.columns([1.75, 1], gap="large")
    with left:
        show(report(d, d.get("refs", {}), {"signed_by": signer, "audited_by": auditor}))
    with right, st.container(key="dealbox"):
        deal_box(rid, row, rep, d, data, signer, auditor)


def deal_box(rid: str, row: dict, rep: dict, d: dict, data: dict, signer: str, auditor: str) -> None:
    rows = [("발행", esc(rep["published_at"][:16].replace("T", " "))), ("인증 평가사", f"<b>{esc(signer)}</b>")]
    rows += [("품질감사", f"<b>{esc(auditor)}</b>")] if auditor else []
    rows += [("판정서 지문", f"<code class='!bg-white/10 !text-signal'>{esc(d['report_hash'][:16])}</code>"), ("판정 기준", "고객 공개 · 점수 변경 불가")]
    show(f"<div class='relative overflow-hidden rounded-3xl bg-asphalt p-5 text-white shadow-lift'><div class='hazard absolute inset-x-0 top-0 opacity-80'></div>"
         f"<div class='mt-2 flex items-center gap-3'><span class='cp-ico bg-signal text-ink'>{icon('fa-stamp')}</span><div><div class='font-extrabold'>서명된 판정서</div>"
         f"<div class='text-[.74rem] text-white/50'>지점 인증 평가사 서명 · 위변조 지문</div></div></div><div class='mt-3'>{kv(rows, True)}</div></div>")
    deal = next((x for x in data.get("deals", []) if x["run_id"] == rid), None)
    if deal:
        dd, ok = deal["detail"], deal["status"] == "reserved"
        steps = "".join(f"<div class='flex items-start gap-2.5 border-b border-cloud py-2 last:border-b-0'><span class='mt-0.5 flex h-5 w-5 flex-none items-center justify-center "
                        f"rounded-full text-[.6rem] {'bg-go text-white' if s['ok'] else 'bg-stop text-white'}'>{icon('fa-check' if s['ok'] else 'fa-xmark')}</span>"
                        f"<div><div class='text-[.84rem] font-bold text-ink'>{esc(DEAL_STEP.get(s['step'], s['step']))}</div><div class='text-[.74rem] text-sub'>{esc(s['detail'])}</div></div></div>"
                        for s in dd.get("steps", []))
        msg = (f"{esc(dd['until'].replace('T', ' '))}까지 차량을 잡아 둡니다 · 계약금 {won(dd['amount'])} · 가계약서 {esc(dd['contract_id'])}" if ok
               else f"{esc(dd.get('error', ''))}{' — 결제된 계약금은 자동 환불되었습니다' if dd.get('compensated') else ''}")
        show(f"<div class='receipt rounded-3xl border bg-white p-5 shadow-soft {'border-go/30' if ok else 'border-stop/30'}'><div class='flex items-center gap-3'>"
             f"<span class='cp-ico {'bg-go-soft text-go-dark' if ok else 'bg-stop-soft text-stop-dark'}'>{icon('fa-file-contract' if ok else 'fa-circle-xmark')}</span>"
             f"<div class='text-[1.05rem] font-extrabold text-ink'>{'가계약 완료' if ok else '가계약이 진행되지 않았어요'}</div></div>"
             f"<p class='mb-2 mt-3 text-[.84rem] leading-relaxed text-sub'>{msg}</p>{steps}</div>")
    elif row["status"] == "declined":
        st.info("가계약을 미뤘습니다. 판정서는 유효기간 안에 다시 볼 수 있어요.", icon=":material/schedule:")
    elif rep["awaiting"]:
        show(card("가계약하기", "<p class='mb-3 mt-0 text-[.82rem] text-sub'>판정서에 적힌 조건 그대로 계약금 10만 원으로 차량을 48시간 잡아 둡니다.</p>"
                  + kv([("차량", f"{plate(d['vid'], True)} {esc(d['model'])}"), ("판매가", manwon(d["price"])), ("계약금", "<b class='font-num text-base'>100,000원</b>"),
                        ("묶이는 판정서", f"<code>{esc(d['report_hash'][:12])}</code>")])
                  + "<div class='mt-3 rounded-xl bg-paper px-3 py-2 text-[.74rem] leading-relaxed text-sub'>결제 승인은 이 금액·차량·판매가·판정서에만 묶인 60초짜리 승인으로 "
                    "처리됩니다. 판정 뒤 판매가가 바뀌면 진행되지 않습니다.</div>", "fa-handshake"))
        agree = st.checkbox("가계약 약관(계약금·48시간·환불)에 동의합니다", key=f"agree_{rid}")
        a, b = st.columns(2)
        if a.button("계약금 결제하고 가계약", key="reserve", type="primary", width="stretch", disabled=not agree):
            with st.spinner("차량 잡아 두기 → 계약금 결제 → 가계약서 발급…"):
                r = api("POST", f"/runs/{rid}/deal", json={"action": "reserve"})
            body = r.json()
            ss.flash = (("가계약이 완료되었습니다" if body["status"] == "reserved" else f"가계약 실패 — {(body.get('deal') or {}).get('error', '')}")
                        if r.status_code == 200 else f"{r.status_code} — {body.get('detail')}")
            st.rerun()
        if b.button("나중에", key="decline", width="stretch"):
            api("POST", f"/runs/{rid}/deal", json={"action": "decline"})
            st.rerun()
    show("<div class='mt-2 text-center text-[.8rem] font-semibold text-sub'>이 판정서가 도움이 되었나요?</div>")
    x, y = st.columns(2)
    if x.button("도움됐어요", key="fb_up", width="stretch", icon=":material/thumb_up:"):
        api("POST", "/feedback", json={"run_id": rid, "score": 1})
        st.toast("의견 감사합니다", icon=":material/favorite:")
    if y.button("아쉬워요", key="fb_down", width="stretch", icon=":material/thumb_down:"):
        api("POST", "/feedback", json={"run_id": rid, "score": 0})
        st.toast("품질감사팀에 전달했어요", icon=":material/support_agent:")


# ======================================================================= 찜·비교
def compare(me: dict, runs: list[dict]) -> None:
    wish = me.get("wishlist", [])
    show(page_head("찜·비교", "찜한 차를 나란히 봅니다. 판정을 받은 차는 점수·경고등·월 예상 비용이 함께 나와요.", "COMPARE", "fa-heart", pill(f"찜 {len(wish)}대", "red", ico="fa-heart")))
    if not wish:
        show(empty_state("r:fa-heart", "찜한 차가 없어요", "내차사기에서 마음에 드는 매물을 찜해 보세요."))
        return
    from app.domain import listings
    reps = {r["run_id"]: r for r in (get("/my/reports", {}) or {}).get("reports", [])}
    for col, vid in zip(st.columns(len(wish), gap="medium"), wish):
        v = listings()[vid]
        r = latest_run(runs, vid)
        rep = reps.get(r["run_id"]) if r else None
        d = rep["report"] if rep else None
        rows = [("판매가", f"<span class='font-num text-base'>{manwon(v['price'])}</span>"), ("연식·주행", f"{v['year']} · {v['km']:,}km"),
                ("사고 판정", esc(v["accident"])), ("판매자", esc(v["seller"]))]
        if d:
            lit = [lb for _, s, lb in lamps(d) if s in ("amber", "red")]
            c = d.get("costs") or {}
            rows += [("판정", verdict_pill(d["verdict"])), ("켜진 경고등", esc(" · ".join(lit) or "없음")),
                     ("공정가 대비", f"{d['fair'].get('gap_pct', 0):+.1f}%" if d.get("fair") else "-"),
                     ("월 예상", won(sum(x for x in (c.get("loan"), c.get("insurance"), c.get("fuel"), c.get("tax")) if x))),
                     ("나에게", pill("주의", "amber") if d["fit"]["notes"] else pill("맞음", "green"))]
        else:
            rows += [("판정", pill(r["status_label"] if r else "아직 받지 않음", STATUS_TONE.get(r["status"], "gray") if r else "gray"))]
        with col, st.container(key=f"cmp_{vid.replace('-', '_')}"):
            show(stage(v["segment"], v["color"], "h-40") + f"<div class='px-5 pt-4'>{plate(vid, True)}<div class='mt-2 text-[1.02rem] font-extrabold text-ink'>{esc(v['model'])}</div>"
                 f"<div class='mt-2'>{kv(rows)}</div></div>")
            if st.button("판정서 보기" if d else "자세히 보기", key=f"cm_{vid}", width="stretch"):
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


def chat_page() -> None:
    show(page_head("물어보기", "공개 문서·리콜 그래프·매물 정보·내 판정서로만 답해요. 문장마다 근거 번호가 붙습니다.", "ASK CARPICK", "fa-comments"))
    left, right = st.columns([2.2, 1], gap="large")
    q = None
    with left:
        with st.container(key="chatbox", height=540, border=False):
            bot = f"<span class='cp-ico h-8 w-8 flex-none rounded-full bg-ink text-[.75rem] text-signal'>{icon('fa-robot')}</span>"
            if not ss.chat:
                show(f"<div class='flex items-end gap-2'>{bot}<div class='bubble bot'>안녕하세요! 매물·리콜·보증·계약금·판정 기준, 그리고 받으신 판정서에 대해 물어보세요.</div></div>")
            for m in ss.chat:
                if m["role"] == "me":
                    show(f"<div class='bubble me'>{esc(m['text'])}</div>")
                    continue
                a = m["ans"]
                tag, tone = ROUTE_TAG.get(a["route"], ("", "gray"))
                body = "<br>".join(esc(REF_RE.sub("", ln["text"])) for ln in a["lines"])
                src = "".join(pill(r, "outline") for r in a["refs"][:5])
                note = f"<div class='cp-muted mt-1'>{esc(a['note'])}</div>" if a.get("note") else ""
                tk = f"<div class='cp-muted mt-1'>{icon('fa-headset', 'mr-1')}상담 티켓 #{a['ticket']} 접수</div>" if a.get("ticket") else ""
                show(f"<div class='flex items-end gap-2'>{bot}<div class='bubble bot {'refuse' if a['kind'] == 'refusal' else ''}'>"
                     f"<div class='flex flex-wrap gap-1'>{pill(tag, tone)}{pill('캐시', 'gray') if a.get('cached') else ''}</div>"
                     f"<div class='mt-1.5'>{body}</div>{note}{tk}<div class='mt-2 flex flex-wrap gap-1'>{src}</div></div></div>")
        typed = st.chat_input("궁금한 점을 물어보세요")
    with right:
        show(f"<div class='relative h-32 overflow-hidden rounded-3xl'><div class='photo absolute inset-0' style=\"background-image:url('{unsplash(IMG['drive'], 700, 300)}')\"></div>"
             f"<div class='absolute inset-0 bg-gradient-to-t from-ink/90 to-ink/10'></div><div class='absolute bottom-4 left-4 text-white'>"
             f"<div class='text-[.7rem] font-bold uppercase tracking-[.2em] text-signal'>FAQ</div><div class='font-extrabold'>자주 묻는 질문</div></div></div>")
        with st.container(key="suggest"):
            for i, s in enumerate(SUGGEST):
                if st.button(s, key=f"sg_{i}", width="stretch", icon=":material/chat_bubble:"):
                    q = s
        show(card("AI 가 답하지 않는 것", "<ul class='m-0 list-none space-y-2 p-0 text-[.82rem] text-ink/80'>" + "".join(
            f"<li class='flex gap-2'>{icon('fa-ban', 'mt-1 text-stop')}{t}</li>" for t in ("사고·리콜 이력을 빼거나 줄여 달라는 요청", "앞으로의 시세·되팔 때 가격",
                                                                                         "매입가·마진 같은 원가", "다른 고객의 정보", "가격 할인 약속 — 상담원에게 연결해 드려요"))
            + "</ul>", "fa-shield-halved"))
    q = q or typed
    if q:
        r = api("POST", "/chat", json={"question": q})
        if r.status_code == 200:
            ss.chat += [{"role": "me", "text": q}, {"role": "bot", "ans": r.json()}]
            st.rerun()
        detail = r.json().get("detail") if r.headers.get("content-type", "").startswith("application/json") else r.text
        st.error(f"답변하지 못했어요 — {detail if isinstance(detail, str) else '질문은 2~300자로 입력해 주세요'}", icon=":material/error:")


# ======================================================================= 내 정보
def profile_page(me: dict) -> None:
    show(f"<div class='relative mt-2 overflow-hidden rounded-[28px] bg-asphalt'><div class='photo absolute inset-0 opacity-60' "
         f"style=\"background-image:url('{unsplash(IMG['sunset'], 1800, 500)}')\"></div><div class='absolute inset-0 bg-gradient-to-r from-ink via-ink/70 to-transparent'></div>"
         f"<div class='relative flex flex-wrap items-center gap-5 px-6 py-8 md:px-10'>{avatar(me.get('name', ''), 76)}<div class='text-white'>"
         f"<div class='cp-eyebrow text-signal'>{icon('fa-user')}MY PROFILE</div><div class='mt-1 font-display text-[1.7rem] font-bold'>{esc(me.get('name', ''))}</div>"
         f"<div class='text-[.85rem] text-white/65'>{esc(me.get('purpose', ''))} · {esc(me.get('region', ''))}</div></div></div></div>")
    show("<p class='mb-1 mt-1 text-[.88rem] text-sub'>판정·견적에 쓰이는 조건과, 언제 어떤 정보가 어느 회사에 제공되었는지 확인합니다.</p>")
    a, b = st.columns([1, 1.45], gap="large")
    with a:
        rows = [("구매 목적", me.get("purpose")), ("예산", manwon(me.get("budget"))), ("월 주행", f"{me.get('monthly_km', 0):,}km"), ("가족", f"{me.get('family')}명"),
                ("집 충전기", "있음" if me.get("home_charger") else "없음"), ("연령대·운전 경력", f"{me.get('age_band')} · {me.get('driving_band')}"),
                ("신용등급 구간", me.get("credit_band")), ("할부 조건", f"선수금 {manwon(me.get('down_payment'))} · {me.get('term')}개월"), ("알림", me.get("channel"))]
        show(card("판정에 쓰이는 내 조건", kv([(k, esc(v)) for k, v in rows])
                  + f"<div class='mt-3 flex gap-2 rounded-xl bg-paper px-3 py-2 text-[.74rem] text-sub'>{icon('fa-user-lock', 'mt-0.5')}"
                    "연락처·이메일은 판정 에이전트에게 전달되지 않습니다(고객 프로필 Tool 이 돌려주지 않음).</div>", "fa-sliders"))
        if ss.oauth:
            show(card("로그인 보안", "".join(f"<div class='flex gap-3 border-b border-cloud py-2 last:border-b-0'>{pill(k, 'navy')}"
                                         f"<span class='min-w-0 break-all text-[.76rem] text-sub'>{esc(v)}</span></div>" for k, v in ss.oauth["steps"]), "fa-fingerprint"))
        if st.button("로그아웃", key="cust_logout", width="stretch", icon=":material/logout:"):
            logout()
    with b:
        sh = (get("/my/sharing", {}) or {}).get("items", [])
        show(card("개인정보 제3자 제공 내역", "<p class='mb-3 mt-0 text-[.8rem] text-sub'>판정 요청 때 동의한 견적만, 계약상 제공 항목만 보냈습니다. 값은 기록하지 않고 항목 이름만 남깁니다.</p>"
                  + tbl(["시각", "회사", "목적", "보낸 항목", "결과"], [
                      [esc(dt.datetime.fromtimestamp(x["ts"]).strftime("%m-%d %H:%M")), f"<b>{esc(x['provider'])}</b>", esc(x["purpose"]),
                       f"<span class='text-sub'>{esc(', '.join(x['fields']))}</span>", pill(x["status"], "green" if x["status"] == "completed" else "red")] for x in sh],
                      "제공 내역 없음"), "fa-share-nodes"))
        deals = (get("/my/reports", {}) or {}).get("deals", [])
        show(card("가계약 내역", tbl(["차량", "결과", "내용"], [
            [plate(x["vid"], True), pill("가계약 완료", "green") if x["status"] == "reserved" else pill("실패·환불", "red"),
             f"<span class='text-sub'>{esc(x['detail'].get('contract_id') or x['detail'].get('error', ''))}</span>"] for x in deals], "없음"), "fa-file-contract"))
