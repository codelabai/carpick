"""CARPICK 화면 부품 — HTML·SVG 조각을 만든다. 모든 동적 텍스트는 html.escape 를 거친다(OWASP LLM05).

- car_side(): 매물 사진 대신 쓰는 측면 일러스트(차급별 실루엣 · 매물 색상)
- car_top(): 검차 리프트 위 차체 평면도 — 교환(X)·판금(W) 부위 (carpick-rag 의 평면도)
- cluster(): 판정서 머리의 계기판 — 점수 게이지 + 경고등(리콜·사고·침수·기록부·이력·가격·적합도)
- report(): 구매 판정서 본문(고객 화면·평가사 미리보기 공용). 근거 번호는 칩, 마우스를 올리면 출처·원문
- checklist() · timeline() · waterfall() · graph_svg(): 검차 라인 콘솔
"""
from __future__ import annotations

import base64
import datetime as dt
import html
import math
import re
from pathlib import Path

ASSETS = Path(__file__).resolve().parent / "assets"
WEEK = "월화수목금토일"
REF_RE = re.compile(r"\s*\[([A-Z]{2,}[\w\-#]*)\]")
AV_COLORS = ["#F04438", "#7A5AF8", "#2E6BD9", "#12B76A", "#F79009", "#475467", "#0BA5EC", "#E8A400"]
VCOLOR = {"추천": "#12B76A", "조건부": "#F79009", "비추천": "#F04438", "판정 불가": "#98A2B3"}
VTONE = {"추천": "green", "조건부": "amber", "비추천": "red"}
BODY = {"미드나잇 블랙": "#1F2430", "스노우 화이트": "#F2F4F7", "실버 그레이": "#B8BEC6", "오로라 블루": "#2E6BD9", "체리 레드": "#D62F3A",
        "민트 그린": "#6CCFB4", "다크 그레이": "#4B5160", "레몬 옐로": "#F6D44A"}


def esc(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


def mark_img(size: int = 34) -> str:
    b = base64.b64encode((ASSETS / "mark.svg").read_bytes()).decode()
    return f"<img src='data:image/svg+xml;base64,{b}' width='{size}' height='{size}'/>"


def avatar(name: str, size: int = 34, color: str | None = None) -> str:
    c = color or AV_COLORS[sum(map(ord, name)) % len(AV_COLORS)]
    return f"<span class='av' style='width:{size}px;height:{size}px;background:{c};font-size:{int(size * .4)}px'>{esc(name[-2:])}</span>"


def pill(text: str, tone: str = "gray", dot: bool = False) -> str:
    return f"<span class='pill {tone}'>{'<i class=dot></i>' if dot else ''}{esc(text)}</span>"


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


def car_side(segment: str, color: str, width: int = 300) -> str:
    body, glass, (w1, w2) = SHAPES.get(segment, SHAPES["중형 세단"])
    fill = BODY.get(color, "#B8BEC6")
    light = fill in ("#F2F4F7", "#F6D44A", "#6CCFB4", "#B8BEC6")
    stroke = "#98A2B3" if light else "rgba(0,0,0,.25)"
    wheels = "".join(f"<circle cx='{x}' cy='102' r='21' fill='#1A1F29'/><circle cx='{x}' cy='102' r='11' fill='#D0D5DD'/>"
                     f"<circle cx='{x}' cy='102' r='4' fill='#667085'/>" for x in (w1, w2))
    h = int(width * 140 / 320)
    return (f"<svg viewBox='0 0 320 140' width='{width}' height='{h}' xmlns='http://www.w3.org/2000/svg'>"
            f"<ellipse cx='162' cy='124' rx='150' ry='9' fill='rgba(16,24,40,.10)'/>"
            f"<path d='{body}' fill='{fill}' stroke='{stroke}' stroke-width='1.4'/>"
            f"<path d='M30 88 L300 88' stroke='rgba(255,255,255,.28)' stroke-width='2'/>"
            f"<path d='{glass}' fill='#1B2A3A' opacity='.82'/>{wheels}"
            f"<rect x='292' y='74' width='10' height='6' rx='2' fill='#FFE08A'/><rect x='18' y='78' width='8' height='6' rx='2' fill='#F97066'/></svg>")


PANELS = {"앞범퍼": (60, 18, 140, 26, 12), "후드": (66, 48, 128, 92, 10), "앞휀더(좌)": (34, 52, 28, 88, 8), "앞휀더(우)": (198, 52, 28, 88, 8),
          "앞도어(좌)": (30, 146, 30, 92, 6), "앞도어(우)": (200, 146, 30, 92, 6), "루프": (70, 176, 120, 150, 14),
          "뒤도어(좌)": (30, 244, 30, 92, 6), "뒤도어(우)": (200, 244, 30, 92, 6), "뒤휀더(좌)": (34, 342, 28, 86, 8),
          "뒤휀더(우)": (198, 342, 28, 86, 8), "트렁크리드": (66, 344, 128, 70, 10), "리어패널": (66, 418, 128, 16, 4), "뒤범퍼": (60, 438, 140, 26, 12)}


def car_top(replaced: list[str], repaired: list[str], width: int = 190) -> str:
    """검차 리프트 위 차체 평면도(carpick-rag). 빨강 X = 교환, 노랑 W = 판금·용접."""
    rep, fix = {p.replace(" ", "") for p in replaced}, {p.replace(" ", "") for p in repaired}
    shapes = []
    for name, (x, y, w, h, rx) in PANELS.items():
        st = "X" if name in rep else "W" if name in fix else ""
        fill = {"X": "#F04438", "W": "#FDB022", "": "#FFFFFF"}[st]
        shapes.append(f"<rect x='{x}' y='{y}' width='{w}' height='{h}' rx='{rx}' fill='{fill}' stroke='{'#1A1F29' if st else '#C5CBD2'}' "
                      f"stroke-width='1.6'><title>{esc(name)}{' · 교환(X)' if st == 'X' else ' · 판금(W)' if st == 'W' else ''}</title></rect>")
        if st:
            shapes.append(f"<text x='{x + w / 2}' y='{y + h / 2 + 5}' font-size='14' font-weight='900' text-anchor='middle' "
                          f"fill='{'#fff' if st == 'X' else '#1A1F29'}'>{st}</text>")
    wheels = "".join(f"<rect x='{x}' y='{y}' width='16' height='44' rx='6' fill='#333D4B'/>" for x, y in ((16, 70), (228, 70), (16, 360), (228, 360)))
    glass = ("<path d='M74 146 L186 146 L178 174 L82 174 Z' fill='#8FB3CC' opacity='.85'/>"
             "<path d='M82 328 L178 328 L186 340 L74 340 Z' fill='#8FB3CC' opacity='.85'/>")
    bay = ("<rect x='-30' y='-24' width='320' height='530' rx='22' fill='#F2F4F7'/>"
           "<text x='130' y='6' font-size='10' font-weight='700' text-anchor='middle' fill='#98A2B3' letter-spacing='2'>FRONT</text>")
    return (f"<svg viewBox='-30 -24 320 530' width='{width}' height='{int(width * 530 / 320)}' xmlns='http://www.w3.org/2000/svg'>"
            f"{bay}{wheels}<rect x='26' y='12' width='208' height='458' rx='46' fill='#FFFFFF' stroke='#98A2B3' stroke-width='1.6'/>"
            f"{''.join(shapes)}{glass}</svg>")


# ---------------------------------------------------------------- 계기판: 점수 게이지 + 경고등
ICONS = {   # 24×24 경고등 아이콘
    "recall": "M5 9h2V7h6v2h3l2 2h2v5h-2l-2 2h-3v2H8v-2H5l-1-2v-3z",
    "accident": "M5 12l2-6h10l2 6v6h-2v2h-3v-2H10v2H7v-2H5z M8 12h8l-1-4H9z",
    "flood": "M12 3c3 4.2 6 7.3 6 11a6 6 0 0 1-12 0c0-3.7 3-6.8 6-11z",
    "record": "M6 3h8l4 4v14H6z M14 3v4h4 M9 12h6 M9 16h6",
    "owner": "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8z M4 21c0-4 3.6-7 8-7s8 3 8 7",
    "price": "M3 12l9-9h8v8l-9 9z M16 8.5a1.5 1.5 0 1 0 0-.1",
    "fit": "M12 21s-7-4.5-9-9.5C1.6 7.6 4.3 4 8 4c1.8 0 3.2 1 4 2.3C12.8 5 14.2 4 16 4c3.7 0 6.4 3.6 5 7.5-2 5-9 9.5-9 9.5z",
}


def lamps(d: dict) -> list[tuple[str, str, str]]:
    """(아이콘, 상태 off/amber/red/green, 라벨) — 판정서 데이터에서 경고등을 켠다."""
    f = d.get("facts") or {}
    acc = d.get("accident", "무사고")
    out = [("recall", "amber" if f.get("pending_recalls") else "off", f"리콜 {len(f.get('pending_recalls') or [])}건 미조치" if f.get("pending_recalls") else "리콜 이상 없음"),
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
    return out


def gauge(score, verdict: str, size: int = 260) -> str:
    cx, cy, r = 130, 128, 104

    def pt(t: float, rr: float = r) -> tuple[float, float]:
        a = math.pi * (1 - t)
        return cx + rr * math.cos(a), cy - rr * math.sin(a)

    def arc(t0: float, t1: float, color: str, w: float = 16, op: float = 1.0) -> str:
        (x0, y0), (x1, y1) = pt(t0), pt(t1)
        return f"<path d='M{x0:.1f} {y0:.1f} A{r} {r} 0 0 1 {x1:.1f} {y1:.1f}' fill='none' stroke='{color}' stroke-width='{w}' opacity='{op}'/>"

    t = (score or 0) / 100
    ticks = "".join(f"<line x1='{pt(i / 10, r - 20)[0]:.1f}' y1='{pt(i / 10, r - 20)[1]:.1f}' x2='{pt(i / 10, r - 28)[0]:.1f}' "
                    f"y2='{pt(i / 10, r - 28)[1]:.1f}' stroke='#667085' stroke-width='2'/>" for i in range(11))
    nx, ny = pt(t, r - 14)
    col = VCOLOR.get(verdict, "#98A2B3")
    return (f"<svg viewBox='0 0 260 150' width='{size}'>{arc(0, .6, '#F04438', 16, .35)}{arc(.6, .8, '#F79009', 16, .35)}{arc(.8, 1, '#12B76A', 16, .35)}"
            f"{arc(0, max(t, .001), col, 6)}{ticks}"
            f"<line x1='{cx}' y1='{cy}' x2='{nx:.1f}' y2='{ny:.1f}' stroke='#fff' stroke-width='3.5' stroke-linecap='round'/>"
            f"<circle cx='{cx}' cy='{cy}' r='9' fill='#fff'/><circle cx='{cx}' cy='{cy}' r='4' fill='{col}'/>"
            f"<text x='{cx}' y='{cy - 34}' text-anchor='middle' font-size='42' font-weight='900' fill='#fff' font-family='Pretendard'>"
            f"{'-' if score is None else score}</text>"
            f"<text x='22' y='146' font-size='11' fill='#98A2B3'>0</text><text x='122' y='22' font-size='11' fill='#98A2B3'>50</text>"
            f"<text x='226' y='146' font-size='11' fill='#98A2B3'>100</text></svg>")


def cluster(d: dict, signed: dict | None = None) -> str:
    vd = d.get("verdict") or {}
    lamp_html = "".join(f"<div class='lamp {st}'><svg viewBox='0 0 24 24'><path d='{ICONS[ic]}'/></svg><span>{esc(lb)}</span></div>"
                        for ic, st, lb in lamps(d))
    sig = signed or {}
    stamp = ""
    if sig.get("signed_by"):
        stamp = (f"<div class='stamp'><b>인증 평가사 서명</b>{esc(sig['signed_by'])}"
                 + (f"<br><b>품질감사 확인</b>{esc(sig['audited_by'])}" if sig.get("audited_by") else "") + "</div>")
    return (f"<div class='cluster'><div class='cl-l'><div class='cl-k'>CARPICK 구매 판정</div><div class='cl-car'>{esc(d['model'])} {d['year']}년식</div>"
            f"<div class='cl-sub'>{plate(d['vid'], True)} {esc(d['color'])} · {d['km']:,}km · {esc(d['seller'])}</div>"
            f"<div class='cl-verdict' style='color:{VCOLOR.get(vd.get('verdict'), '#fff')}'>{esc(vd.get('label', ''))}</div>"
            f"<div class='cl-price'>{manwon(d['price'])}</div>{stamp}</div>"
            f"<div class='cl-g'>{gauge(vd.get('score'), vd.get('verdict', ''))}<div class='cl-gl'>판정 기준표 점수</div></div>"
            f"<div class='cl-lamps'>{lamp_html}</div></div>")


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
    x = lambda v: (v - lo) / (hi - lo) * 100
    return (f"<div class='fair'><div class='fair-track'><i class='band' style='left:{x(f['low']):.1f}%;width:{x(f['high']) - x(f['low']):.1f}%'></i>"
            f"<i class='fairm' style='left:{x(f['fair']):.1f}%'></i><i class='pricem' style='left:{x(price):.1f}%'><b>판매가 {price:,}</b></i></div>"
            f"<div class='fair-lbl'><span>공정가 범위 {f['low']:,}~{f['high']:,}만 원</span><span>공정가 {f['fair']:,}만 원 · {f['gap_pct']:+.1f}%</span></div></div>")


def cost_stack(c: dict) -> str:
    items = [("할부 월 납입", c.get("loan"), "#2E6BD9"), ("보험료(월)", c.get("insurance"), "#7A5AF8"), ("연료비", c.get("fuel"), "#F79009"),
             ("자동차세(월)", c.get("tax"), "#12B76A")]
    have = [(k, v, col) for k, v, col in items if v]
    total = sum(v for _, v, _ in have) or 1
    bar = "".join(f"<i style='width:{v / total * 100:.1f}%;background:{col}' title='{esc(k)} {v:,}원'></i>" for k, v, col in have)
    legend = "".join(f"<div><span class='sw' style='background:{col}'></span>{esc(k)}<b>{won(v) if v else '견적 없음'}</b></div>" for k, v, col in items)
    return f"<div class='cost'><div class='cost-total'>월 예상 {total:,.0f}원<small>견적 받은 항목만 합산</small></div><div class='cost-bar'>{bar}</div><div class='cost-lg'>{legend}</div></div>"


SEC = [("summary", "판정 요약"), ("condition", "계약 전에 꼭 확인할 조건"), ("state", "차량 상태 · 성능·상태점검기록부"), ("history", "이력 · 리콜·정비·보험"),
       ("price", "가격 · 공정가"), ("cost", "유지비 · 제휴 견적"), ("seller", "판매자 주장"), ("fit", "나에게 맞는지"), ("ask", "딜러에게 물어볼 질문"),
       ("note", "평가사 의견")]


def report(d: dict, refs: dict, meta: dict | None = None) -> str:
    if not d:
        return "<div class='card empty'>판정서가 없습니다</div>"
    meta = meta or {}
    num: dict = {}
    sec = d.get("sections", {})
    out = [cluster(d, meta)]
    vd = d.get("verdict") or {}
    if vd.get("items"):
        out.append("<div class='score-items'>" + "".join(
            f"<span class='si {'neg' if i['delta'] < 0 else 'pos'}'>{esc(i['label'])} <b>{i['delta']:+d}</b><small>{esc(i['article'])}</small></span>"
            for i in vd["items"]) + (f"<span class='si cap'>{esc(vd['capped'])}</span>" if vd.get("capped") else "") + "</div>")
    for key, title in SEC:
        lines = sec.get(key) or []
        if not lines:
            continue
        body = ""
        if key == "state" and d.get("pages"):
            pg = "".join(f"<span class='pg {'bad' if not p['readable'] else 'acc' if p['method'] == 'ocr_accurate' else ''}' title='{esc(p['title'])}'>"
                         f"{p['page']}쪽 · {esc({'ocr_fast': '1차 OCR', 'ocr_accurate': '2차 OCR', 'needs_review': '판독 불가'}.get(p['method'], p['method']))}"
                         f" {p['confidence']}</span>" for p in d["pages"])
            body += (f"<div class='state-grid'><div>{car_top(d.get('replaced', []), d.get('repaired', []))}"
                     f"<div class='legend'><span class='sw' style='background:#F04438'></span>교환 <span class='sw' style='background:#FDB022'></span>판금</div></div>"
                     f"<div><div class='muted'>점검일 {esc(d.get('inspected_at', ''))} · 스캔 페이지</div><div class='pgs'>{pg}</div>")
            body += "".join(f"<div class='ln {l['kind']}'>{line_text(l['text'], refs, num)}</div>" for l in lines) + "</div></div>"
        else:
            if key == "price":
                body += fair_bar(d.get("fair"), d["price"])
            if key == "cost":
                body += cost_stack(d.get("costs") or {})
            body += "".join(f"<div class='ln {l['kind']}{' ext' if l.get('external') else ''}'>{line_text(l['text'], refs, num)}</div>" for l in lines)
        out.append(f"<div class='rsec {key}'><div class='rsec-t'>{title}</div>{body}</div>")
    out.append(f"<div class='disclaimer'>{esc(d.get('disclaimer', ''))} 숫자 칩에 마우스를 올리면 출처와 원문을 볼 수 있습니다. "
               f"판정 기준표는 고객 공개 문서이며 점수는 사람도 AI 도 바꿀 수 없습니다.</div>")
    return "<div class='report'>" + "".join(out) + "</div>"


def ref_table(refs: dict) -> str:
    rows = []
    for rid, r in refs.items():
        cls = {"public": pill("고객 공개", "green"), "external": pill("외부", "violet")}.get(r.get("class"), pill(r.get("class", ""), "red"))
        rel = pill(f"신뢰도 {r['reliability']}", "red" if r["reliability"] == "낮음" else "gray") if r.get("reliability") else ""
        rows.append(f"<tr><td><code>{esc(rid)}</code></td><td>{cls} {rel}</td><td>{esc(r.get('source', ''))}<br>"
                    f"<span class='muted'>{esc(r.get('title', ''))} · {esc(r.get('date', ''))}</span></td></tr>")
    return "<table class='tbl'><tr><th>근거</th><th>등급</th><th>출처</th></tr>" + "".join(rows) + "</table>"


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


def checklist(issues: list[dict]) -> str:
    out = []
    for name, codes, desc in CHECKS:
        hit = [i for i in issues if i["code"] in codes]
        if not hit:
            out.append(f"<div class='check ok'><span class='i'>✓</span><div><b>{name}</b><div>{desc}</div></div></div>")
        else:
            cls = "warn" if all(i["severity"] != "high" for i in hit) else "bad"
            msg = esc(hit[0]["message"]) + (f" 외 {len(hit) - 1}건" if len(hit) > 1 else "")
            out.append(f"<div class='check {cls}'><span class='i'>{'!' if cls == 'warn' else '×'}</span><div><b>{name}</b><div>{msg}</div></div></div>")
    return "".join(out)


STAGE_KO = {"plan": "계획", "judge": "판정 기준표", "writer": "작성", "critic": "검증", "appraiser": "평가사", "audit": "품질감사", "edit": "평가사 수정",
            "publish": "발행", "customer": "고객", "reserve": "가계약", "decline": "보류", "archive": "반려"}


def timeline(history: list[dict]) -> str:
    return "<div class='tl'>" + "".join(f"<div class='e {esc(h['stage'])}'><b>{STAGE_KO.get(h['stage'], h['stage'])}</b> · {esc(h['text'])}</div>"
                                        for h in history) + "</div>"


LINE = [("진단·작성", ("running",)), ("평가사 서명", ("pending_appraiser",)), ("품질감사", ("pending_audit",)), ("발행", ("published",)),
        ("가계약", ("reserved", "reserve_failed", "declined"))]


def stagebar(status: str, needs_audit: bool) -> str:
    stages = [s for s in LINE if needs_audit or s[0] != "품질감사"]
    idx = next((i for i, (_, sts) in enumerate(stages) if status in sts), -1)
    if status == "rejected":
        idx = -1
    bars = "".join(f"<div class='{'ok' if i < idx else 'on' if i == idx else ''}'></div>" for i in range(len(stages)))
    return f"<div class='stagebar'>{bars}</div><div class='stagelbl'>{''.join(f'<span>{s}</span>' for s, _ in stages)}</div>"


# ---------------------------------------------------------------- 실행 트리 워터폴 · 워크플로우 도식
KIND_COLOR = {"chain": "#0E1726", "node": "#7A5AF8", "tool": "#2E6BD9", "llm": "#E8A400", "a2a": "#12B76A", "guard": "#F79009", "human": "#F04438"}


def waterfall(tree: list[dict], limit: int = 80) -> str:
    if not tree:
        return "<div class='muted'>추적 기록 없음</div>"
    rows = [r for r in tree if r["kind"] != "human"][:limit]
    total = max([(r["offset_ms"] + r["ms"]) for r in rows if r["depth"] > 0] or [1]) or 1
    out = ["<div class='wf'>"]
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
        nm = f"{'&nbsp;' * 3 * r['depth']}{esc(r['name'])}<span class='muted'>{esc(tag)}</span>"
        color = "#F04438" if r["status"] == "error" or a.get("denied") else KIND_COLOR.get(r["kind"], "#98A2B3")
        out.append(f"<div class='row'><div class='nm' title='{esc(r['name'])}'>{nm}</div><div class='bar'><i style='left:{left:.2f}%;width:{width:.2f}%;"
                   f"background:{color}'></i></div><div class='ms'>{r['ms']:.0f}ms</div></div>")
    legend = " ".join(f"<span class='pill outline'><i class='dot' style='color:{c}'></i>{k}</span>" for k, c in KIND_COLOR.items() if k != "human")
    return "".join(out) + f"</div><div style='margin-top:8px'>{legend}</div>"


POS = {"plan": (60, 130), "inspector": (200, 40), "historian": (200, 100), "appraiser": (200, 160), "partner": (200, 220), "judge": (330, 130),
       "writer": (450, 130), "critic": (570, 130), "sign": (690, 130), "apply_edit": (630, 230), "request_revision": (510, 230),
       "audit": (810, 60), "publish": (810, 130), "archive": (810, 220), "offer": (930, 130), "reserve": (1050, 80), "decline": (1050, 180)}
GLABEL = {"plan": "plan", "inspector": "inspector", "historian": "historian", "appraiser": "appraiser", "partner": "partner ×동의(A2A)",
          "judge": "judge(규칙)", "writer": "writer", "critic": "critic", "sign": "평가사 서명", "apply_edit": "평가사 수정", "request_revision": "재작성 요청",
          "audit": "품질감사", "publish": "publish", "archive": "archive", "offer": "고객 결정", "reserve": "가계약 saga", "decline": "보류"}
HITL = {"sign", "audit", "offer"}


def graph_svg(edges: list[dict], active: set[str] | None = None) -> str:
    active = active or set()
    parts = ["<svg viewBox='0 0 1110 260' width='100%' style='background:#fff;border:1px solid #E4E7EC;border-radius:14px'>",
             "<defs><marker id='ar' viewBox='0 0 10 10' refX='9' refY='5' markerWidth='6' markerHeight='6' orient='auto'>"
             "<path d='M0 0L10 5L0 10z' fill='#98A2B3'/></marker></defs>"]
    for e in edges:
        a, b = e["from"], e["to"]
        if a not in POS or b not in POS:
            continue
        (x1, y1), (x2, y2) = POS[a], POS[b]
        dash = "stroke-dasharray='4 3'" if e.get("conditional") else ""
        parts.append(f"<line x1='{x1 + 50}' y1='{y1}' x2='{x2 - 52}' y2='{y2}' stroke='#C9CED6' stroke-width='1.4' {dash} marker-end='url(#ar)'/>")
    for n, (x, y) in POS.items():
        fill = "#0E1726" if n in active else ("#FFF4D6" if n in HITL else "#E7F8EF" if n == "partner" else "#F2F4F7")
        txt = "#FFC72C" if n in active else "#101828"
        parts.append(f"<rect x='{x - 52}' y='{y - 16}' width='104' height='32' rx='10' fill='{fill}' stroke='{'#E8A400' if n in HITL else '#D0D5DD'}'/>"
                     f"<text x='{x}' y='{y + 4}' text-anchor='middle' font-size='11.5' font-weight='700' fill='{txt}'>{esc(GLABEL[n])}</text>")
    parts.append("<text x='14' y='252' font-size='11' fill='#667085'>점선 = 조건 분기 · 노란 테두리 = 사람 결정(interrupt) · 초록 = 다른 회사 에이전트(A2A) · "
                 "검정 = 이 실행에서 돈 노드</text></svg>")
    return "".join(parts)


def kpi(label: str, value: str, sub: str = "", hl: bool = False) -> str:
    return f"<div class='kpi{' hl' if hl else ''}'><div class='lb'>{esc(label)}</div><div class='v'>{value}</div><div class='s'>{esc(sub)}</div></div>"


def hbars(data: dict, fmt=lambda v: f"${v:.4f}") -> str:
    if not data:
        return "<div class='muted'>기록 없음</div>"
    mx = max(data.values()) or 1
    return "".join(f"<div class='hbar'><span class='l'>{esc(k)}</span><span class='b'><i style='width:{v / mx * 100:.1f}%'></i></span>"
                   f"<span class='v'>{fmt(v)}</span></div>" for k, v in data.items())


STATUS_TONE = {"running": "blue", "pending_appraiser": "amber", "pending_audit": "violet", "published": "green", "reserved": "green",
               "reserve_failed": "red", "declined": "gray", "rejected": "red", "failed": "red"}
