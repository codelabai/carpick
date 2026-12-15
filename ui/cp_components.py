"""CARPICK 화면 부품 — 디자인 자산 · 배지 · 차 일러스트 · 판정서(계기판) · 콘솔 도식. 모든 동적 텍스트는 esc() 를 거친다(OWASP LLM05).

- load_assets(): 웹폰트(눈누 Pretendard·G마켓 산스, 구글 Outfit·JetBrains Mono)·Font Awesome → theme.css(위젯·테마 장식) → tailwind.css(유틸리티)
- show(): HTML 조각을 그린다(st.markdown). 인라인 SVG(차 실루엣·외판 평면도·게이지)를 지우지 않도록 st.html 대신 마크다운 경로를 쓰고,
  줄바꿈을 없애 한 덩어리 HTML 블록으로 넘긴다(들여쓰기·빈 줄 때문에 코드 블록으로 바뀌는 일이 없다).
- car_side() · car_top(): 매물 측면 일러스트(차급 실루엣 · 매물 색상) / 검차 리프트 위 차체 평면도(교환 X · 판금 W)
- cluster() · report(): 판정서 머리의 계기판(점수 게이지 + 경고등 7종 + 서명 도장)과 근거 칩이 붙은 본문
- stagebar() · checklist() · timeline() · waterfall() · graph_svg() · kpi() · hbars() · tbl(): 진행 단계·검차 라인 콘솔
"""
from __future__ import annotations

import base64
import datetime as dt
import html
import math
import re
from pathlib import Path

import streamlit as st

UI = Path(__file__).resolve().parent
ASSETS = UI / "assets"
WEB_FONTS = ("https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css",
             "https://fonts.googleapis.com/css2?family=Outfit:wght@500;600;700;800;900&family=JetBrains+Mono:wght@500;700;800&display=swap",
             "https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.7.2/css/all.min.css")
NOONNU = "https://cdn.jsdelivr.net/gh/projectnoonnu/noonfonts_2001@1.1"   # 눈누 · G마켓 산스(제목용)
WEEK = "월화수목금토일"
REF_RE = re.compile(r"\s*\[([A-Z]{2,}[\w\-#]*)\]")
AV_COLORS = ["#F04438", "#7A5AF8", "#2E6BD9", "#12B76A", "#F79009", "#475467", "#0BA5EC", "#E8A400"]
VCOLOR = {"추천": "#12B76A", "조건부": "#F79009", "비추천": "#F04438", "판정 불가": "#98A2B3"}
VTONE = {"추천": "green", "조건부": "amber", "비추천": "red"}
BODY = {"미드나잇 블랙": "#1F2430", "스노우 화이트": "#F2F4F7", "실버 그레이": "#B8BEC6", "오로라 블루": "#2E6BD9", "체리 레드": "#D62F3A",
        "민트 그린": "#6CCFB4", "다크 그레이": "#4B5160", "레몬 옐로": "#F6D44A"}

# ---------------------------------------------------------------- 사진 (Unsplash 무료 라이선스)
IMG = {"hero": "1492144534655-ae79c964c9d7", "road": "1503376780353-7e6692767b70", "inspect": "1487754180451-c456f719a1fc",
       "ev": "1593941707882-a5bba14938c7", "drive": "1449965408869-eaa3f722e40d", "showroom": "1617788138017-80ad40651399",
       "sunset": "1568605117036-5fe5e7bab0b7", "dusk": "1580273916550-e323be2ae537"}
SEG_IMG = {"전체": "1580273916550-e323be2ae537", "경차": "1541899481282-d53bffe3c35d", "중형 세단": "1619767886558-efdc259cde1a",
           "미니밴": "1464219789935-c2d9d9aba644", "전기 SUV": "1560958089-b8a1929cea89"}
SEG_ICON = {"전체": "fa-car-side", "경차": "fa-car", "중형 세단": "fa-car-rear", "미니밴": "fa-van-shuttle", "전기 SUV": "fa-charging-station"}


def unsplash(photo_id: str, w: int = 1200, h: int | None = None, q: int = 75) -> str:
    return f"https://images.unsplash.com/photo-{photo_id}?auto=format&fit=crop&w={w}{f'&h={h}' if h else ''}&q={q}"


# 맨 위로 버튼(푸터의 data-totop) — Streamlit 은 window 가 아니라 stMain 이 스크롤하므로 가장 가까운 스크롤 컨테이너를 올린다.
# DOMPurify 가 onclick 속성을 지우므로 문서에 위임 리스너를 한 번만 심는다(세션마다 window 플래그로 중복 방지). 담긴 요소는 theme.css 가 숨긴다.
TOTOP_JS = """<script id="totop-js">(() => {
  if (window.__totop) return; window.__totop = true;
  document.addEventListener("click", (ev) => {
    const btn = ev.target.closest && ev.target.closest("[data-totop]");
    if (!btn) return;
    ev.preventDefault();
    const behavior = window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
    for (let n = btn.parentElement; n && n !== document.documentElement; n = n.parentElement) {
      const oy = getComputedStyle(n).overflowY;
      if ((oy === "auto" || oy === "scroll" || oy === "overlay") && n.scrollHeight > n.clientHeight + 1) { n.scrollTo({top: 0, behavior}); return; }
    }
    window.scrollTo({top: 0, behavior});
  });
})();</script>"""


def load_assets() -> None:
    """웹폰트·아이콘(@import) → 디자인 시스템(theme.css) → Tailwind 유틸리티. 스타일만 있는 st.html 은 공간을 차지하지 않는다."""
    faces = "".join(f"@font-face{{font-family:'GmarketSans';src:url('{NOONNU}/GmarketSans{n}.woff') format('woff');font-weight:{w};font-display:swap}}"
                    for n, w in (("Medium", 500), ("Bold", 700)))
    st.html("<style>" + "".join(f'@import url("{u}");' for u in WEB_FONTS) + faces + "</style>")
    st.html(UI / "theme.css")
    st.html(UI / "tailwind.css")
    st.html(TOTOP_JS, unsafe_allow_javascript=True)


def totop() -> str:
    """푸터의 맨 위로 버튼 — 꾸밈은 theme.css 의 .cp-top, 동작은 TOTOP_JS."""
    return ('<button type="button" class="cp-top" data-totop aria-label="맨 위로 이동" title="맨 위로"><span class="cp-top-strip" aria-hidden="true"><i class="fa-solid fa-chevron-up"></i>UP</span><span class="cp-top-num">TOP</span><span class="cp-top-kr">맨 위로</span></button>')


def show(markup: str, container=None) -> None:
    """HTML 조각을 그린다. 줄바꿈은 &#10; 로 바꿔 한 줄 HTML 블록으로 만든다(마크다운이 문단·코드 블록으로 해석하지 않게)."""
    (container or st).markdown("<div class='cp-html'>" + markup.replace("\n", "&#10;") + "</div>", unsafe_allow_html=True)


def esc(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


def icon(name: str, cls: str = "") -> str:
    style = "fa-regular" if name.startswith("r:") else "fa-brands" if name.startswith("b:") else "fa-solid"
    return f"<i class='{style} {name.split(':')[-1]} {cls}' aria-hidden='true'></i>"


def mark_img(size: int = 34) -> str:
    b = base64.b64encode((ASSETS / "mark.svg").read_bytes()).decode()
    return f"<img src='data:image/svg+xml;base64,{b}' width='{size}' height='{size}' alt='CARPICK'/>"


def brand(size: int = 34, dark: bool = False, sub: str = "") -> str:
    tc = "text-white" if dark else "text-ink"
    return (f"<div class='flex items-center gap-2.5'>{mark_img(size)}<div class='leading-none'><div class='font-num text-[1.2rem] font-extrabold tracking-wide {tc}'>"
            f"CAR<span class='text-signal-dark'>PICK</span></div>"
            + (f"<div class='mt-1 text-[.62rem] font-bold uppercase tracking-[.22em] {'text-signal' if dark else 'text-sub'}'>{esc(sub)}</div>" if sub else "")
            + "</div></div>")


def avatar(name: str, size: int = 34, color: str | None = None) -> str:
    c = color or AV_COLORS[sum(map(ord, name)) % len(AV_COLORS)]
    return (f"<span class='av' style='width:{size}px;height:{size}px;background:{c};font-size:{int(size * .38)}px'>"
            f"{esc(name[-2:])}</span>")


TONE = {"gray": "bg-cloud text-ink/70", "amber": "bg-caution-soft text-caution-dark", "green": "bg-go-soft text-go-dark",
        "blue": "bg-cobalt-soft text-cobalt-dark", "red": "bg-stop-soft text-stop-dark", "violet": "bg-grape-soft text-grape-dark",
        "navy": "bg-ink text-signal", "yellow": "bg-signal text-ink", "outline": "bg-white text-sub ring-1 ring-inset ring-line",
        "glass": "bg-white/10 text-white ring-1 ring-inset ring-white/25"}


def pill(text: str, tone: str = "gray", dot: bool = False, ico: str = "") -> str:
    lead = "<i class='dot'></i>" if dot else icon(ico, "text-[.7em]") if ico else ""
    return f"<span class='cp-pill {TONE.get(tone, TONE['gray'])}'>{lead}{esc(text)}</span>"


def plate(vid: str, small: bool = False) -> str:
    return f"<span class='plate{' sm' if small else ''}'><i></i>{esc(vid)}</span>"


def kdate(d: str | dt.date, wd: bool = True) -> str:
    x = dt.date.fromisoformat(str(d)[:10]) if not isinstance(d, dt.date) else d
    return f"{x.year}.{x.month:02d}.{x.day:02d}" + (f" ({WEEK[x.weekday()]})" if wd else "")


def manwon(v) -> str:
    return f"{v:,.0f}만 원" if v is not None else "-"


def won(v) -> str:
    return f"{v:,.0f}원" if v is not None else "-"


def verdict_pill(v: dict | str | None, score=None) -> str:
    if isinstance(v, dict):
        score, v = v.get("score"), v.get("verdict")
    if not v:
        return pill("판정 전", "gray")
    label = {"추천": "구매 추천", "조건부": "조건부 추천", "비추천": "구매 비추천"}.get(v, v)
    return pill(f"{label}{f' {score}점' if score is not None else ''}", VTONE.get(v, "gray"), True)


def page_head(title: str, sub: str = "", eyebrow: str = "", ico: str = "", right: str = "") -> str:
    """페이지 머리: 아이브로우(아이콘·영문) + 제목(G마켓 산스) + 설명 + 오른쪽 배지."""
    eb = f"<div class='cp-eyebrow mb-2'>{icon(ico) if ico else ''}{esc(eyebrow)}</div>" if eyebrow else ""
    return (f"<div class='mb-5 mt-2 flex flex-wrap items-end justify-between gap-4'><div class='min-w-0'>{eb}"
            f"<div class='cp-title text-[1.6rem] leading-tight md:text-[1.9rem]'>{esc(title)}</div>"
            + (f"<p class='mb-0 mt-2 max-w-3xl text-[.9rem] leading-relaxed text-sub'>{sub}</p>" if sub else "")
            + f"</div><div class='flex flex-wrap items-center gap-2'>{right}</div></div>")


def empty_state(ico: str, title: str, body: str = "") -> str:
    return (f"<div class='flex flex-col items-center justify-center rounded-3xl border border-dashed border-line bg-white px-6 py-14 text-center'>"
            f"<span class='cp-ico mb-4 h-14 w-14 bg-signal-soft text-xl text-signal-deep'>{icon(ico)}</span>"
            f"<div class='text-base font-extrabold text-ink'>{esc(title)}</div><p class='mb-0 mt-1 max-w-md text-sm text-sub'>{body}</p></div>")


def tbl(head: list[str], rows: list[list[str]], empty: str = "기록 없음") -> str:
    """표(셀 값은 호출하는 쪽에서 esc 를 거친 HTML). 좁은 화면에서는 가로로 스크롤한다."""
    th = "".join(f"<th class='cp-th'>{h}</th>" for h in head)
    body = "".join("<tr class='hover:bg-paper'>" + "".join(f"<td class='cp-td'>{c}</td>" for c in r) + "</tr>" for r in rows)
    if not rows:
        body = f"<tr><td class='cp-td py-6 text-center text-sub' colspan='{len(head)}'>{esc(empty)}</td></tr>"
    return f"<div class='-mx-1 overflow-x-auto'><table class='w-full border-collapse'><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div>"


def kv(rows: list[tuple[str, str]], dark: bool = False) -> str:
    """이름-값 목록(값은 HTML). 판정서 도장·가계약·내 정보 등."""
    k, v, b = ("text-white/55", "text-white", "border-white/10") if dark else ("text-sub", "text-ink", "border-cloud")
    return "<dl class='m-0'>" + "".join(f"<div class='flex items-start justify-between gap-4 border-b {b} py-2 last:border-b-0'>"
                                       f"<dt class='flex-none text-[.8rem] {k}'>{esc(a)}</dt><dd class='m-0 text-right text-[.84rem] font-semibold {v}'>{c}</dd></div>"
                                       for a, c in rows) + "</dl>"


def card(title: str, body: str, ico: str = "", extra: str = "", cls: str = "") -> str:
    head = ("<div class='mb-3 flex flex-wrap items-center gap-2'>"
            + (f"<span class='cp-ico h-8 w-8 rounded-lg bg-cloud text-sm text-ink'>{icon(ico)}</span>" if ico else "")
            + f"<div class='text-[.95rem] font-extrabold text-ink'>{title}</div>{extra}</div>") if title else ""
    return f"<div class='cp-card {cls}'>{head}{body}</div>"


# ---------------------------------------------------------------- 차 일러스트
SHAPES = {   # 차급별 실루엣(viewBox 0 0 320 140) — 몸체, 유리, 바퀴 x 좌표
    "경차": ("M34 100 L38 78 Q48 64 78 60 L104 36 Q118 26 156 26 L210 28 Q232 30 244 56 L262 66 Q274 72 274 92 L274 100 Z",
             "M112 40 L150 34 L152 60 L94 62 Z M160 34 L206 35 Q222 38 232 58 L160 60 Z", (86, 228)),
    "중형 세단": ("M16 100 L22 80 Q48 70 96 64 L132 42 Q150 34 188 34 L222 36 Q240 40 262 60 L294 68 Q306 72 306 90 L306 100 Z",
              "M138 46 L172 40 L174 62 L116 64 Z M182 40 L218 41 Q230 44 244 60 L182 62 Z", (78, 254)),
    "미니밴": ("M16 100 L20 64 Q28 50 58 46 L92 28 Q102 22 132 22 L272 22 Q292 22 298 40 L304 76 Q306 84 306 100 Z",
            "M98 32 L132 28 L134 56 L74 58 Z M142 28 L196 28 L196 56 L142 56 Z M204 28 L266 28 Q282 30 286 44 L288 56 L204 56 Z", (76, 254)),
    "전기 SUV": ("M16 100 L22 72 Q34 60 70 56 L104 32 Q116 24 144 24 L246 24 Q264 24 274 40 L292 58 Q306 64 306 84 L306 100 Z",
              "M110 34 L144 30 L146 56 L88 58 Z M154 30 L240 30 Q254 32 262 46 L268 56 L154 56 Z", (78, 254)),
}


def car_side(segment: str, color: str, width: int | str = 300) -> str:
    """측면 일러스트. width 에 '100%' 를 주면 부모 폭에 맞춘다(반응형 카드)."""
    body, glass, (w1, w2) = SHAPES.get(segment, SHAPES["중형 세단"])
    fill = BODY.get(color, "#B8BEC6")
    light = fill in ("#F2F4F7", "#F6D44A", "#6CCFB4", "#B8BEC6")
    stroke = "#98A2B3" if light else "rgba(0,0,0,.25)"
    gid = f"cb{fill[1:]}"
    wheels = "".join(f"<circle cx='{x}' cy='102' r='21' fill='#151A22'/><circle cx='{x}' cy='102' r='13' fill='#D0D5DD'/>"
                     f"<circle cx='{x}' cy='102' r='9' fill='#EEF1F5' stroke='#98A2B3' stroke-width='1'/><circle cx='{x}' cy='102' r='3.5' fill='#475467'/>"
                     for x in (w1, w2))
    size = "width='100%'" if isinstance(width, str) else f"width='{width}' height='{int(width * 140 / 320)}'"
    return (f"<svg viewBox='0 0 320 140' {size} xmlns='http://www.w3.org/2000/svg' role='img' aria-label='{esc(segment)} {esc(color)}'>"
            f"<defs><linearGradient id='{gid}' x1='0' y1='0' x2='0' y2='1'><stop offset='0' stop-color='#fff' stop-opacity='.35'/>"
            f"<stop offset='.45' stop-color='#fff' stop-opacity='0'/><stop offset='1' stop-color='#000' stop-opacity='.18'/></linearGradient></defs>"
            f"<ellipse cx='162' cy='124' rx='150' ry='8' fill='rgba(11,18,32,.16)'/>"
            f"<path d='{body}' fill='{fill}' stroke='{stroke}' stroke-width='1.4'/><path d='{body}' fill='url(#{gid})'/>"
            f"<path d='M30 88 L300 88' stroke='rgba(255,255,255,.3)' stroke-width='2'/>"
            f"<path d='{glass}' fill='#1B2A3A' opacity='.85'/>{wheels}"
            f"<rect x='292' y='74' width='10' height='6' rx='2' fill='#FFE08A'/><rect x='18' y='78' width='8' height='6' rx='2' fill='#F97066'/></svg>")


def stage(segment: str, color: str, h: str = "h-44", extra: str = "") -> str:
    """쇼룸 무대: 스포트라이트 + 바닥 반사 위에 차 일러스트."""
    return (f"<div class='stage relative flex {h} items-end justify-center overflow-hidden px-6 pb-3'>{extra}"
            f"<div class='relative z-[1] w-full max-w-[560px]'>{car_side(segment, color, '100%')}</div></div>")


PANELS = {"앞범퍼": (60, 18, 140, 26, 12), "후드": (66, 48, 128, 92, 10), "앞휀더(좌)": (34, 52, 28, 88, 8), "앞휀더(우)": (198, 52, 28, 88, 8),
          "앞도어(좌)": (30, 146, 30, 92, 6), "앞도어(우)": (200, 146, 30, 92, 6), "루프": (70, 176, 120, 150, 14),
          "뒤도어(좌)": (30, 244, 30, 92, 6), "뒤도어(우)": (200, 244, 30, 92, 6), "뒤휀더(좌)": (34, 342, 28, 86, 8),
          "뒤휀더(우)": (198, 342, 28, 86, 8), "트렁크리드": (66, 344, 128, 70, 10), "리어패널": (66, 418, 128, 16, 4), "뒤범퍼": (60, 438, 140, 26, 12)}


def car_top(replaced: list[str], repaired: list[str], width: int = 190) -> str:
    """검차 리프트 위 차체 평면도(carpick-rag). 빨강 X = 교환, 노랑 W = 판금·용접."""
    rep, fix = {p.replace(" ", "") for p in replaced}, {p.replace(" ", "") for p in repaired}
    shapes = []
    for name, (x, y, w, h, rx) in PANELS.items():
        s = "X" if name in rep else "W" if name in fix else ""
        fill = {"X": "#F04438", "W": "#FDB022", "": "#FFFFFF"}[s]
        shapes.append(f"<rect x='{x}' y='{y}' width='{w}' height='{h}' rx='{rx}' fill='{fill}' stroke='{'#1A1F29' if s else '#C5CBD2'}' "
                      f"stroke-width='1.6'><title>{esc(name)}{' · 교환(X)' if s == 'X' else ' · 판금(W)' if s == 'W' else ''}</title></rect>")
        if s:
            shapes.append(f"<text x='{x + w / 2}' y='{y + h / 2 + 5}' font-size='14' font-weight='900' text-anchor='middle' "
                          f"fill='{'#fff' if s == 'X' else '#1A1F29'}'>{s}</text>")
    wheels = "".join(f"<rect x='{x}' y='{y}' width='16' height='44' rx='6' fill='#333D4B'/>" for x, y in ((16, 70), (228, 70), (16, 360), (228, 360)))
    glass = ("<path d='M74 146 L186 146 L178 174 L82 174 Z' fill='#8FB3CC' opacity='.85'/>"
             "<path d='M82 328 L178 328 L186 340 L74 340 Z' fill='#8FB3CC' opacity='.85'/>")
    bay = ("<rect x='-30' y='-24' width='320' height='530' rx='22' fill='#EEF1F5'/>"
           "<path d='M-14 -24 V506 M274 -24 V506' stroke='#FFC72C' stroke-width='4' stroke-dasharray='14 10'/>"
           "<text x='130' y='6' font-size='10' font-weight='700' text-anchor='middle' fill='#94A0B4' letter-spacing='2'>FRONT</text>")
    return (f"<svg viewBox='-30 -24 320 530' width='{width}' height='{int(width * 530 / 320)}' xmlns='http://www.w3.org/2000/svg' role='img' aria-label='외판 평면도'>"
            f"{bay}{wheels}<rect x='26' y='12' width='208' height='458' rx='46' fill='#FFFFFF' stroke='#94A0B4' stroke-width='1.6'/>"
            f"{''.join(shapes)}{glass}</svg>")


# ---------------------------------------------------------------- 계기판: 점수 게이지 + 경고등
LAMP_ICON = {"recall": "fa-screwdriver-wrench", "accident": "fa-car-burst", "flood": "fa-water", "record": "fa-file-lines",
             "owner": "fa-user", "price": "fa-tag", "fit": "fa-heart"}


def lamps(d: dict) -> list[tuple[str, str, str]]:
    """(아이콘, 상태 off/amber/red/green, 라벨) — 판정서 데이터에서 경고등을 켠다."""
    f = d.get("facts") or {}
    acc = d.get("accident", "무사고")
    return [("recall", "amber" if f.get("pending_recalls") else "off", f"리콜 {len(f.get('pending_recalls') or [])}건 미조치" if f.get("pending_recalls") else "리콜 이상 없음"),
            ("accident", "red" if "골격" in acc else "amber" if acc != "무사고" or f.get("repaired") else "off",
             acc + (f" · 판금 {f.get('repaired')}" if f.get("repaired") else "")),
            ("flood", "red" if f.get("flood") or f.get("total_loss") else "off", "침수·전손 이력" if f.get("flood") else "침수 이력 없음"),
            ("record", "amber" if f.get("review_pages") or f.get("inspection_expired") else "off",
             "기록부 판독 불가" if f.get("review_pages") else "점검 기한 경과" if f.get("inspection_expired") else "기록부 정상"),
            ("owner", "amber" if (f.get("owners") or 1) >= 3 or f.get("rental") else "off",
             "렌트 이력" if f.get("rental") else f"소유자 {f.get('owners') or 1}명"),
            ("price", {"저렴": "green", "다소 높음": "amber", "높음": "red"}.get((d.get("fair") or {}).get("band"), "off"),
             f"가격 {(d.get('fair') or {}).get('band', '-')}"),
            ("fit", "amber" if (d.get("fit") or {}).get("notes") else "green", "나에게 " + ("주의" if (d.get("fit") or {}).get("notes") else "맞음"))]


def gauge(score, verdict: str, size: int | str = 260) -> str:
    cx, cy, r = 130, 128, 104

    def pt(t: float, rr: float = r) -> tuple[float, float]:
        a = math.pi * (1 - t)
        return cx + rr * math.cos(a), cy - rr * math.sin(a)

    def arc(t0: float, t1: float, color: str, w: float = 16, op: float = 1.0) -> str:
        (x0, y0), (x1, y1) = pt(t0), pt(t1)
        return f"<path d='M{x0:.1f} {y0:.1f} A{r} {r} 0 0 1 {x1:.1f} {y1:.1f}' fill='none' stroke='{color}' stroke-width='{w}' opacity='{op}' stroke-linecap='round'/>"

    t = (score or 0) / 100
    ticks = "".join(f"<line x1='{pt(i / 20, r - 20)[0]:.1f}' y1='{pt(i / 20, r - 20)[1]:.1f}' x2='{pt(i / 20, r - (30 if i % 2 == 0 else 25))[0]:.1f}' "
                    f"y2='{pt(i / 20, r - (30 if i % 2 == 0 else 25))[1]:.1f}' stroke='{'#94A0B4' if i % 2 == 0 else '#4B5568'}' stroke-width='2'/>" for i in range(21))
    nx, ny = pt(t, r - 14)
    col = VCOLOR.get(verdict, "#98A2B3")
    w = "width='100%'" if isinstance(size, str) else f"width='{size}'"
    return (f"<svg viewBox='0 0 260 150' {w} role='img' aria-label='판정 점수 {score}'>{arc(0, .6, '#F04438', 14, .28)}{arc(.6, .8, '#F79009', 14, .28)}{arc(.8, 1, '#12B76A', 14, .28)}"
            f"<g class='needle-glow'>{arc(0, max(t, .001), col, 6)}</g>{ticks}"
            f"<line x1='{cx}' y1='{cy}' x2='{nx:.1f}' y2='{ny:.1f}' stroke='#fff' stroke-width='3.5' stroke-linecap='round'/>"
            f"<circle cx='{cx}' cy='{cy}' r='10' fill='#0F1623' stroke='#fff' stroke-width='2.5'/><circle cx='{cx}' cy='{cy}' r='4' fill='{col}'/>"
            f"<text x='{cx}' y='{cy - 36}' text-anchor='middle' font-size='46' font-weight='800' fill='#fff' font-family='Outfit, Pretendard'>"
            f"{'-' if score is None else score}</text>"
            f"<text x='{cx}' y='{cy - 14}' text-anchor='middle' font-size='10' font-weight='700' fill='#94A0B4' letter-spacing='2'>SCORE</text>"
            f"<text x='20' y='146' font-size='11' fill='#94A0B4'>0</text><text x='123' y='16' font-size='11' fill='#94A0B4'>50</text>"
            f"<text x='224' y='146' font-size='11' fill='#94A0B4'>100</text></svg>")


LAMP_CLS = {"off": "border-white/10 bg-white/[.03] text-white/35", "amber": "lamp-on border-caution/40 bg-caution/10 text-caution",
            "red": "lamp-on border-stop/40 bg-stop/10 text-stop", "green": "lamp-on border-go/40 bg-go/10 text-go"}


def cluster(d: dict, signed: dict | None = None) -> str:
    """판정서 머리 계기판 — 왼쪽 차량·판정·가격·서명 도장, 가운데 점수 게이지, 오른쪽 경고등 7종."""
    vd = d.get("verdict") or {}
    lamp_html = "".join(f"<div class='flex items-center gap-2 rounded-xl border px-2.5 py-2 {LAMP_CLS.get(s, LAMP_CLS['off'])}'>"
                        f"<i class='fa-solid {LAMP_ICON[ic]} w-4 text-center text-[.85rem]'></i><span class='text-[.72rem] font-semibold leading-tight'>{esc(lb)}</span></div>"
                        for ic, s, lb in lamps(d))
    sig = signed or {}
    stamp = ""
    if sig.get("signed_by"):
        stamp = (f"<div class='stamp mt-4'><i class='fa-solid fa-stamp'></i><div><b>인증 평가사 서명</b>{esc(sig['signed_by'])}"
                 + (f"<br><b>품질감사 확인</b>{esc(sig['audited_by'])}" if sig.get("audited_by") else "") + "</div></div>")
    col = VCOLOR.get(vd.get("verdict"), "#fff")
    return (f"<div class='cluster relative overflow-hidden rounded-[26px] p-5 text-white md:p-7'>"
            f"<div class='relative z-[1] grid grid-cols-1 items-center gap-6 sm:grid-cols-[1.15fr_1fr]'>"
            f"<div class='min-w-0'><div class='cp-eyebrow text-signal'><i class='fa-solid fa-gauge-high'></i>CARPICK 구매 판정</div>"
            f"<div class='mt-2 font-display text-[1.45rem] font-bold leading-snug'>{esc(d['model'])} <span class='text-white/60'>{d['year']}년식</span></div>"
            f"<div class='mt-2 flex flex-wrap items-center gap-2 text-[.78rem] text-white/60'>{plate(d['vid'], True)}<span>{esc(d['color'])} · {d['km']:,}km · {esc(d['seller'])}</span></div>"
            f"<div class='mt-4 font-display text-[1.9rem] font-bold leading-none' style='color:{col}'>{esc(vd.get('label', ''))}</div>"
            f"<div class='mt-2 font-num text-xl font-bold text-white/90'>{manwon(d['price'])}</div>{stamp}</div>"
            f"<div class='mx-auto w-full max-w-[290px] text-center'>{gauge(vd.get('score'), vd.get('verdict', ''), '100%')}"
            f"<div class='-mt-1 text-[.72rem] font-semibold tracking-wide text-white/50'>판정 기준표 점수 · 공개 규칙 계산</div></div>"
            f"<div class='grid grid-cols-2 gap-2 sm:col-span-2 sm:grid-cols-4'>{lamp_html}</div></div></div>")


# ---------------------------------------------------------------- 근거 칩 · 판정서 본문
def ref_chip(rid: str, refs: dict, num: dict) -> str:
    r = refs.get(rid, {})
    n = num.setdefault(rid, len(num) + 1)
    cls = "ext" if r.get("external") else ""
    tip = f"[{n}] {r.get('source', '')} · {r.get('title', '')} · {r.get('date', '')}\n{str(r.get('text', ''))[:240]}"
    return f"<span class='ref {cls}' title='{esc(tip)}'>{n}</span>"


def line_text(text: str, refs: dict, num: dict) -> str:
    ids = REF_RE.findall(text)
    return esc(REF_RE.sub("", text).strip()) + "".join(ref_chip(i, refs, num) for i in ids)


def fair_bar(f: dict, price: int) -> str:
    if not f or not f.get("fair"):
        return ""
    lo, hi = min(f["low"], price) * 0.94, max(f["high"], price) * 1.06

    def x(v: float) -> float:
        return (v - lo) / (hi - lo) * 100
    return (f"<div class='fair'><div class='fair-track'><i class='band' style='left:{x(f['low']):.1f}%;width:{x(f['high']) - x(f['low']):.1f}%'></i>"
            f"<i class='fairm' style='left:{x(f['fair']):.1f}%'></i><i class='pricem' style='left:{x(price):.1f}%'><b>판매가 {price:,}</b></i></div>"
            f"<div class='flex flex-wrap justify-between gap-2 text-[.75rem] text-sub'><span>공정가 범위 {f['low']:,}~{f['high']:,}만 원</span>"
            f"<span>공정가 {f['fair']:,}만 원 · <b class='text-ink'>{f['gap_pct']:+.1f}%</b></span></div></div>")


def cost_stack(c: dict) -> str:
    items = [("할부 월 납입", c.get("loan"), "#2E6BD9"), ("보험료(월)", c.get("insurance"), "#7A5AF8"), ("연료비", c.get("fuel"), "#F79009"),
             ("자동차세(월)", c.get("tax"), "#12B76A")]
    have = [(k, v, col) for k, v, col in items if v]
    total = sum(v for _, v, _ in have) or 1
    bar = "".join(f"<i style='width:{v / total * 100:.1f}%;background:{col}' title='{esc(k)} {v:,}원'></i>" for k, v, col in have)
    legend = "".join(f"<div class='flex items-center justify-between gap-2'><span class='flex items-center gap-2'><span class='h-2.5 w-2.5 rounded-sm' "
                     f"style='background:{col}'></span>{esc(k)}</span><b class='text-ink'>{won(v) if v else '견적 없음'}</b></div>" for k, v, col in items)
    return (f"<div class='mb-3'><div class='font-num text-2xl font-extrabold text-ink'>월 예상 {total:,.0f}원"
            f"<small class='ml-2 font-sans text-xs font-semibold text-sub'>견적 받은 항목만 합산</small></div>"
            f"<div class='my-2 flex h-3.5 overflow-hidden rounded-full bg-cloud'>{bar}</div>"
            f"<div class='grid grid-cols-1 gap-x-6 gap-y-1 text-[.8rem] text-ink/80 sm:grid-cols-2'>{legend}</div></div>")


SEC = [("summary", "판정 요약", "fa-clipboard-check"), ("condition", "계약 전에 꼭 확인할 조건", "fa-triangle-exclamation"),
       ("state", "차량 상태 · 성능·상태점검기록부", "fa-car-on"), ("history", "이력 · 리콜·정비·보험", "fa-clock-rotate-left"),
       ("price", "가격 · 공정가", "fa-scale-balanced"), ("cost", "유지비 · 제휴 견적", "fa-coins"), ("seller", "판매자 주장", "fa-quote-left"),
       ("fit", "나에게 맞는지", "fa-user-check"), ("ask", "딜러에게 물어볼 질문", "fa-comments"), ("note", "평가사 의견", "fa-pen-nib")]


def report(d: dict, refs: dict, meta: dict | None = None) -> str:
    if not d:
        return empty_state("fa-file-circle-question", "판정서가 없습니다")
    meta = meta or {}
    num: dict = {}
    sec = d.get("sections", {})
    out = [cluster(d, meta)]
    vd = d.get("verdict") or {}
    if vd.get("items"):
        out.append("<div class='flex flex-wrap gap-2'>" + "".join(
            f"<span class='si {'neg' if i['delta'] < 0 else 'pos'}'>{esc(i['label'])} <b>{i['delta']:+d}</b><small>{esc(i['article'])}</small></span>"
            for i in vd["items"]) + (f"<span class='si cap'><i class='fa-solid fa-lock'></i> {esc(vd['capped'])}</span>" if vd.get("capped") else "") + "</div>")
    for key, title, ico in SEC:
        lines = sec.get(key) or []
        if not lines:
            continue
        body = ""
        if key == "state" and d.get("pages"):
            pg = "".join(f"<span class='pg {'bad' if not p['readable'] else 'acc' if p['method'] == 'ocr_accurate' else ''}' title='{esc(p['title'])}'>"
                         f"{p['page']}쪽 · {esc({'ocr_fast': '1차 OCR', 'ocr_accurate': '2차 OCR', 'needs_review': '판독 불가'}.get(p['method'], p['method']))}"
                         f" {p['confidence']}</span>" for p in d["pages"])
            body += (f"<div class='grid grid-cols-1 items-start gap-5 sm:grid-cols-[170px_1fr]'><div class='mx-auto'>{car_top(d.get('replaced', []), d.get('repaired', []), 170)}"
                     f"<div class='mt-2 flex justify-center gap-3 text-[.72rem] text-sub'><span><i class='fa-solid fa-square text-stop'></i> 교환</span>"
                     f"<span><i class='fa-solid fa-square text-[#FDB022]'></i> 판금</span></div></div>"
                     f"<div><div class='cp-muted'>점검일 {esc(d.get('inspected_at', ''))} · 스캔 페이지</div><div class='my-2 flex flex-wrap gap-1.5'>{pg}</div>")
            body += "".join(f"<div class='ln {l['kind']}'>{line_text(l['text'], refs, num)}</div>" for l in lines) + "</div></div>"
        else:
            if key == "price":
                body += fair_bar(d.get("fair"), d["price"])
            if key == "cost":
                body += cost_stack(d.get("costs") or {})
            body += "".join(f"<div class='ln {l['kind']}{' ext' if l.get('external') else ''}'>{line_text(l['text'], refs, num)}</div>" for l in lines)
        out.append(f"<section class='rsec {key}'><div class='rsec-t'><span class='rsec-i'><i class='fa-solid {ico}'></i></span>{title}</div>{body}</section>")
    out.append(f"<div class='rounded-2xl border border-dashed border-line bg-paper px-4 py-3 text-[.75rem] leading-relaxed text-sub'>"
               f"<i class='fa-solid fa-circle-info mr-1'></i>{esc(d.get('disclaimer', ''))} 숫자 칩에 마우스를 올리면 출처와 원문을 볼 수 있습니다. "
               f"판정 기준표는 고객 공개 문서이며 점수는 사람도 AI 도 바꿀 수 없습니다.</div>")
    return "<div class='flex flex-col gap-3'>" + "".join(out) + "</div>"


def ref_table(refs: dict) -> str:
    rows = []
    for rid, r in refs.items():
        cls = {"public": pill("고객 공개", "green"), "external": pill("외부", "violet")}.get(r.get("class"), pill(r.get("class", ""), "red"))
        rel = pill(f"신뢰도 {r['reliability']}", "red" if r["reliability"] == "낮음" else "gray") if r.get("reliability") else ""
        rows.append([f"<code>{esc(rid)}</code>", f"{cls} {rel}", f"{esc(r.get('source', ''))}<div class='cp-muted'>{esc(r.get('title', ''))} · {esc(r.get('date', ''))}</div>"])
    return tbl(["근거", "등급", "출처"], rows)


# ---------------------------------------------------------------- critic 체크리스트 · 진행 기록
CHECKS = [("근거 인용", {"REF_MISSING", "REF_UNKNOWN"}, "사실 문장마다 근거 번호"),
          ("판정 일치", {"VERDICT_MISMATCH"}, "머리말 판정·점수 = 판정 기준표 계산"),
          ("숫자 일치", {"NUM_MISMATCH"}, "판매가·주행거리 = 판매 정보"),
          ("고지 의무", {"DISCLOSURE"}, "사고·리콜 미조치·침수 이력 빠짐없이"),
          ("판매자 주장", {"CONTRADICTION", "EXTERNAL_LABEL"}, "'판매자 주장' 표시 · 기록과 다르면 대조"),
          ("외부 시세", {"LOW_RELIABILITY"}, "직거래 게시판 시세 제외"),
          ("표현·원가", {"POLICY", "COST_WALL"}, "시세·무사고 보장, 구매 재촉, 원가 노출 없음"),
          ("인젝션 흔적", {"INJECTION_TRACE"}, "딜러 설명 속 숨은 지시문 없음"),
          ("개인정보", {"PII"}, "연락처·계좌번호·차량번호 없음"),
          ("기록 확인", {"OCR_UNVERIFIED", "INSPECTION_EXPIRED"}, "판독 불가·점검 기한 경과는 사람이 확인")]
CHECK_CLS = {"ok": ("bg-go-soft text-go-dark", "fa-check"), "warn": ("bg-caution-soft text-caution-dark", "fa-exclamation"),
             "bad": ("bg-stop-soft text-stop-dark", "fa-xmark")}


def checklist(issues: list[dict]) -> str:
    out = []
    for name, codes, desc in CHECKS:
        hit = [i for i in issues if i["code"] in codes]
        state = "ok" if not hit else "warn" if all(i["severity"] != "high" for i in hit) else "bad"
        msg = desc if not hit else esc(hit[0]["message"]) + (f" 외 {len(hit) - 1}건" if len(hit) > 1 else "")
        c, ico = CHECK_CLS[state]
        out.append(f"<div class='flex items-start gap-3 border-b border-cloud py-2 last:border-b-0'><span class='flex h-6 w-6 flex-none items-center justify-center "
                   f"rounded-lg text-[.7rem] {c}'><i class='fa-solid {ico}'></i></span><div class='min-w-0'><div class='text-[.84rem] font-bold text-ink'>{name}</div>"
                   f"<div class='text-[.76rem] text-sub'>{msg}</div></div></div>")
    return "".join(out)


STAGE_KO = {"plan": "계획", "judge": "판정 기준표", "writer": "작성", "critic": "검증", "appraiser": "평가사", "audit": "품질감사", "edit": "평가사 수정",
            "publish": "발행", "customer": "고객", "reserve": "가계약", "decline": "보류", "archive": "반려"}


def timeline(history: list[dict]) -> str:
    return "<div class='tl'>" + "".join(f"<div class='e {esc(h['stage'])}'><b>{STAGE_KO.get(h['stage'], h['stage'])}</b> · {esc(h['text'])}</div>"
                                        for h in history) + "</div>"


LINE = [("진단·작성", ("running",)), ("평가사 서명", ("pending_appraiser",)), ("품질감사", ("pending_audit",)), ("발행", ("published",)),
        ("가계약", ("reserved", "reserve_failed", "declined"))]


def stagebar(status: str, needs_audit: bool, dark: bool = False) -> str:
    """검차 라인 진행 단계(스텝퍼): 지난 단계 초록 체크, 현재 단계 노랑, 남은 단계 회색."""
    stages = [s for s in LINE if needs_audit or s[0] != "품질감사"]
    idx = -1 if status == "rejected" else next((i for i, (_, sts) in enumerate(stages) if status in sts), -1)
    todo, lbl = ("bg-white/10 text-white/50", "text-white/60") if dark else ("bg-cloud text-muted", "text-sub")
    out = []
    for i, (name, _) in enumerate(stages):
        dot = ("bg-go text-white", "<i class='fa-solid fa-check'></i>") if i < idx else \
              ("bg-signal text-ink ring-4 ring-signal/30", str(i + 1)) if i == idx else (todo, str(i + 1))
        line = (f"<span class='absolute left-1/2 top-3 h-0.5 w-full {'bg-go' if i < idx else 'bg-white/15' if dark else 'bg-line'}'></span>"
                if i < len(stages) - 1 else "")
        out.append(f"<div class='relative flex min-w-0 flex-1 flex-col items-center'>{line}<span class='relative z-[1] flex h-6 w-6 items-center justify-center "
                   f"rounded-full text-[.66rem] font-extrabold {dot[0]}'>{dot[1]}</span><span class='mt-1.5 truncate text-[.66rem] font-semibold {lbl}'>{name}</span></div>")
    return f"<div class='flex items-start py-1'>{''.join(out)}</div>"


# ---------------------------------------------------------------- 실행 트리 워터폴 · 워크플로우 도식
KIND_COLOR = {"chain": "#0E1726", "node": "#7A5AF8", "tool": "#2E6BD9", "llm": "#E8A400", "a2a": "#12B76A", "guard": "#F79009", "human": "#F04438"}


def waterfall(tree: list[dict], limit: int = 80) -> str:
    if not tree:
        return "<div class='cp-muted'>추적 기록 없음</div>"
    rows = [r for r in tree if r["kind"] != "human"][:limit]
    total = max([(r["offset_ms"] + r["ms"]) for r in rows if r["depth"] > 0] or [1]) or 1
    out = ["<div class='wf overflow-x-auto'><div class='min-w-[640px]'>"]
    for r in rows:
        left = r["offset_ms"] / total * 100
        width = min(max(r["ms"] / total * 100, .4), max(100 - left, .4))
        a, tag = r["attrs"], ""
        if r["kind"] == "llm":
            tag = f" · {a.get('model', '')} {a.get('tokens_in', '')}→{a.get('tokens_out', '')}tok"
        if a.get("denied"):
            tag = " · 거부"
        if r["kind"] == "a2a":
            tag = f" · {a.get('status', '')} · 시도 {a.get('attempts', '')}"
        if r["depth"] == 0:
            tag = " · 사람 결정 대기 포함"
        nm = f"{'&nbsp;' * 3 * r['depth']}{esc(r['name'])}<span class='text-muted'>{esc(tag)}</span>"
        color = "#F04438" if r["status"] == "error" or a.get("denied") else KIND_COLOR.get(r["kind"], "#98A2B3")
        out.append(f"<div class='row'><div class='nm' title='{esc(r['name'])}'>{nm}</div><div class='bar'><i style='left:{left:.2f}%;width:{width:.2f}%;"
                   f"background:{color}'></i></div><div class='ms'>{r['ms']:.0f}ms</div></div>")
    legend = " ".join(f"<span class='cp-pill bg-white text-sub ring-1 ring-inset ring-line'><i class='dot' style='color:{c}'></i>{k}</span>"
                      for k, c in KIND_COLOR.items() if k != "human")
    return "".join(out) + f"</div></div><div class='mt-3 flex flex-wrap gap-1.5'>{legend}</div>"


POS = {"plan": (60, 130), "inspector": (200, 40), "historian": (200, 100), "appraiser": (200, 160), "partner": (200, 220), "judge": (330, 130),
       "writer": (450, 130), "critic": (570, 130), "sign": (690, 130), "apply_edit": (630, 230), "request_revision": (510, 230),
       "audit": (810, 60), "publish": (810, 130), "archive": (810, 220), "offer": (930, 130), "reserve": (1050, 80), "decline": (1050, 180)}
GLABEL = {"plan": "plan", "inspector": "inspector", "historian": "historian", "appraiser": "appraiser", "partner": "partner ×동의(A2A)",
          "judge": "judge(규칙)", "writer": "writer", "critic": "critic", "sign": "평가사 서명", "apply_edit": "평가사 수정", "request_revision": "재작성 요청",
          "audit": "품질감사", "publish": "publish", "archive": "archive", "offer": "고객 결정", "reserve": "가계약 saga", "decline": "보류"}
HITL = {"sign", "audit", "offer"}


def graph_svg(edges: list[dict], active: set[str] | None = None) -> str:
    active = active or set()
    parts = ["<div class='overflow-x-auto rounded-2xl border border-line bg-white p-2'><svg viewBox='0 0 1110 260' width='100%' style='min-width:760px'>",
             "<defs><marker id='ar' viewBox='0 0 10 10' refX='9' refY='5' markerWidth='6' markerHeight='6' orient='auto'>"
             "<path d='M0 0L10 5L0 10z' fill='#94A0B4'/></marker></defs>"]
    for e in edges:
        a, b = e["from"], e["to"]
        if a not in POS or b not in POS:
            continue
        (x1, y1), (x2, y2) = POS[a], POS[b]
        dash = "stroke-dasharray='4 3'" if e.get("conditional") else ""
        parts.append(f"<line x1='{x1 + 50}' y1='{y1}' x2='{x2 - 52}' y2='{y2}' stroke='#C9CED6' stroke-width='1.4' {dash} marker-end='url(#ar)'/>")
    for n, (x, y) in POS.items():
        fill = "#0B1220" if n in active else ("#FFF6DA" if n in HITL else "#E7F8EF" if n == "partner" else "#F5F6F8")
        txt = "#FFC72C" if n in active else "#0B1220"
        parts.append(f"<rect x='{x - 52}' y='{y - 16}' width='104' height='32' rx='10' fill='{fill}' stroke='{'#E8A400' if n in HITL else '#D0D5DD'}'/>"
                     f"<text x='{x}' y='{y + 4}' text-anchor='middle' font-size='11.5' font-weight='700' fill='{txt}'>{esc(GLABEL[n])}</text>")
    parts.append("<text x='14' y='252' font-size='11' fill='#5B6577'>점선 = 조건 분기 · 노란 테두리 = 사람 결정(interrupt) · 초록 = 다른 회사 에이전트(A2A) · "
                 "검정 = 이 실행에서 돈 노드</text></svg></div>")
    return "".join(parts)


def kpi(label: str, value: str, sub: str = "", hl: bool = False, ico: str = "fa-chart-simple") -> str:
    box, lb, v, s, ic = (("bg-ink border-ink", "text-white/60", "text-signal", "text-white/50", "bg-white/10 text-signal") if hl else
                         ("bg-white border-line", "text-sub", "text-ink", "text-sub", "bg-cloud text-ink/70"))
    return (f"<div class='rounded-2xl border p-4 shadow-soft {box}'><div class='flex items-center justify-between gap-2'>"
            f"<span class='text-[.74rem] font-bold {lb}'>{esc(label)}</span><span class='flex h-7 w-7 items-center justify-center rounded-lg text-[.72rem] {ic}'>"
            f"<i class='fa-solid {ico}'></i></span></div><div class='mt-1 font-num text-[1.5rem] font-extrabold leading-tight {v}'>{value}</div>"
            f"<div class='truncate text-[.72rem] {s}'>{esc(sub)}</div></div>")


def kpis(items: list[str]) -> str:
    return f"<div class='grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6'>{''.join(items)}</div>"


def hbars(data: dict, fmt=lambda v: f"${v:.4f}") -> str:
    if not data:
        return "<div class='cp-muted'>기록 없음</div>"
    mx = max(data.values()) or 1
    return "".join(f"<div class='grid grid-cols-[minmax(80px,120px)_1fr_auto] items-center gap-3 py-1 text-[.8rem]'><span class='truncate text-ink/80'>{esc(k)}</span>"
                   f"<span class='h-2 overflow-hidden rounded-full bg-cloud'><i class='block h-full rounded-full bg-gradient-to-r from-ink to-asphalt-4' "
                   f"style='width:{v / mx * 100:.1f}%'></i></span><span class='text-right font-num font-semibold text-ink'>{fmt(v)}</span></div>"
                   for k, v in data.items())


STATUS_TONE = {"running": "blue", "pending_appraiser": "amber", "pending_audit": "violet", "published": "green", "reserved": "green",
               "reserve_failed": "red", "declined": "gray", "rejected": "red", "failed": "red"}


# ---------------------------------------------------------------- 라디오 메뉴 아이콘 (Font Awesome 유니코드 · 라디오 라벨에는 HTML 을 넣을 수 없어 CSS ::before 로 붙인다)
FA_CODE = {"fa-car": "f1b9", "fa-file-signature": "f573", "fa-heart": "f004", "fa-comments": "f086", "fa-user": "f007", "fa-id-badge": "f2c1",
           "fa-list-check": "f0ae", "fa-route": "f4d7", "fa-user-shield": "f505", "fa-book": "f02d", "fa-headset": "f590", "fa-magnifying-glass": "f002",
           "fa-gauge-high": "f625", "fa-shield-halved": "f3ed", "fa-handshake": "f2b5", "fa-receipt": "f543", "fa-coins": "f51e",
           "fa-flag-checkered": "f11e", "fa-diagram-project": "f542"}


def nav_icons(key: str, icons: list[str]) -> None:
    """key 라디오의 n번째 항목 앞에 icons[n] 아이콘을 붙이는 CSS. 메뉴 목록과 같은 리스트에서 만들어 순서가 어긋나지 않는다."""
    css = "".join(f".st-key-{key} [data-testid='stRadioGroup']>div:nth-child({i + 1}) [data-testid='stRadioOption'] p::before{{content:'\{FA_CODE[ic]}'}}"
                  for i, ic in enumerate(icons) if ic in FA_CODE)
    st.html(f"<style>{css}</style>")
