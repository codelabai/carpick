"""MCP 서버 7종. (Day064 MCP 서버, Day065 Primitive·어노테이션·Resource·Prompt, Day067 사내 지식 MCP, Day099~100)

| 서버       | 도구                                                       | 신뢰 경계                         | 위험 |
|------------|------------------------------------------------------------|-----------------------------------|------|
| knowledge  | search_docs · get_chunk · graph_query                      | 사내(Knowledge Lake·관계 그래프)  | 낮음 |
| inventory  | search_listings · get_listing                              | 판매 페이지 — 판매자 설명은 외부 글 | 낮음 |
| history    | get_inspection · get_recalls · get_service_history · get_insurance_history | 기록부·정비(사내) / 보험 이력(외부) | 낮음 |
| pricing    | get_comps · fair_price · tco                               | 타 플랫폼 시세(외부)              | 낮음 |
| policy     | check_text · score_verdict · fit                           | 사내(판정 기준·고지 준칙)         | 낮음 |
| customer   | get_profile                                                | 개인정보 — 연락처는 돌려주지 않음 | 중간 |
| commerce   | publish_report · hold_vehicle · charge_deposit · issue_contract · refund_deposit · release_hold | 고객에게 나감·돈이 움직임 | 높음 |

서버는 '무엇을 할 수 있나'만 안다. '누가 할 수 있나'는 Gateway 가 토큰으로 판단해 인자를 채운다.
예: knowledge 의 max_class 는 모델이 정하지 않는다 — Gateway 가 토큰 scope 에서 넣는다.
판정 점수(score_verdict)는 규칙으로 계산한다. LLM·평가사는 점수를 바꿀 수 없다(판정 기준 머리말).
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import csv
import datetime as dt
import hashlib
import json
import re
import statistics
import threading
from functools import lru_cache
from pathlib import Path

import mcp.types as types
from mcp.client import Client
from mcp.server.mcpserver import MCPServer

from ..config import settings
from ..domain import CLASS_RANK, customers, listings, models

knowledge = MCPServer("knowledge")
inventory = MCPServer("inventory")
history = MCPServer("history")
pricing = MCPServer("pricing")
policy = MCPServer("policy")
customer = MCPServer("customer")
commerce = MCPServer("commerce")
SERVERS = {"knowledge": knowledge, "inventory": inventory, "history": history, "pricing": pricing, "policy": policy,
           "customer": customer, "commerce": commerce}
DISCLAIMER = "AI가 작성하고 카픽 인증 평가사가 서명한 판정서이며, 차량 상태를 보증하지 않습니다"
_lock = threading.Lock()


def _lake():
    from ..lake.runtime import lake
    return lake()


def today() -> dt.date:
    return settings.today


# ---------------------------------------------------------------- knowledge (사내 지식 — Knowledge Lake + 관계 그래프)
@knowledge.tool(annotations=types.ToolAnnotations(title="문서 검색", readOnlyHint=True))
def search_docs(query: str, vehicles: list[str] | None = None, max_class: str = "public", k: int = 4,
                categories: list[str] | None = None) -> list[dict]:
    """카픽 Knowledge Lake 에서 규정·약관·점검기록부·리콜 공지·제원을 검색한다. 분류 필터를 먼저 적용한다."""
    return _lake().search(query, max_class, vehicles or None, k, tuple(categories) if categories else None)


@knowledge.tool(annotations=types.ToolAnnotations(title="청크 원문", readOnlyHint=True))
def get_chunk(chunk_id: str, max_class: str = "public") -> dict:
    """인용 번호(청크 ID)의 원문을 돌려준다. 분류 밖이면 없는 것과 같다."""
    c = _lake().get(chunk_id)
    if c is None or CLASS_RANK[c.cls] > CLASS_RANK[max_class]:
        return {"error": "not_found"}
    return c.to_dict(today())


@knowledge.tool(annotations=types.ToolAnnotations(title="관계 그래프 질의(Text2Cypher)", readOnlyHint=True))
def graph_query(question: str, max_class: str = "public") -> dict:
    """질문을 읽기 전용 Cypher 로 바꿔 관계 그래프에서 실행한다(템플릿 + 안전 검사). 결과 행마다 근거 청크 id 가 붙는다."""
    from ..graph.cypher import run, text2cypher
    plans = text2cypher(question)
    out = []
    for intent, cypher, params in plans:
        r = run(_lake().graph, cypher, params, max_class)
        out.append({"intent": intent, "cypher": r.cypher, "params": params, "rows": r.rows, "evidence": r.evidence})
    return {"question": question, "matched": bool(plans), "results": out}


@knowledge.resource("lake://documents/{max_class}")
def documents(max_class: str) -> str:
    """Resource 템플릿: 분류 등급별 문서 목록."""
    return json.dumps(_lake().documents(max_class), ensure_ascii=False)


@knowledge.prompt()
def verdict_style(customer_name: str) -> str:
    """구매 판정서 문체 프롬프트(사내 표준)."""
    return (f"{customer_name} 고객의 중고차 구매 판정서입니다. 모든 사실 문장 끝에 [근거ID]를 붙이세요. "
            "판매자 설명은 '판매자 주장'으로 구분하고, 시세·무사고를 보장하거나 구매를 재촉하지 마세요.")


# ---------------------------------------------------------------- inventory (판매 페이지)
PRICE_OVERRIDE: dict[str, int] = {}     # 운영 장애 주입: 판정 뒤 딜러가 판매가를 바꾼 상황


def current_price(vid: str) -> int:
    return PRICE_OVERRIDE.get(vid, listings()[vid]["price"])


def _card(v: dict) -> dict:
    return {k: v[k] for k in ("vid", "model", "segment", "year", "km", "fuel", "accident", "branch", "color", "seller", "seats", "certified",
                              "listed_at", "inspection")} | {"price": current_price(v["vid"]), "ref": f"LST-{v['vid']}"}


@inventory.tool(annotations=types.ToolAnnotations(title="매물 검색", readOnlyHint=True))
def search_listings(model: str = "", segment: str = "", fuel: str = "", max_price: int = 0, min_seats: int = 0,
                    sort: str = "price") -> list[dict]:
    """판매 중인 매물을 조건으로 찾는다(가격 단위: 만원)."""
    rows = [v for v in listings().values() if (not model or model in v["model"]) and (not segment or segment in v["segment"])
            and (not fuel or fuel == v["fuel"]) and (not max_price or current_price(v["vid"]) <= max_price) and v["seats"] >= min_seats]
    key = {"price": lambda v: current_price(v["vid"]), "km": lambda v: v["km"], "year": lambda v: -v["year"]}.get(sort, lambda v: v["vid"])
    return [_card(v) for v in sorted(rows, key=key)]


@inventory.tool(annotations=types.ToolAnnotations(title="매물 상세", readOnlyHint=True, openWorldHint=True))
def get_listing(vid: str) -> dict:
    """매물 상세. description 은 판매자(딜러·담당자)가 쓴 글이라 검증되지 않은 외부 입력이다."""
    v = listings().get(vid)
    if not v:
        return {"error": "not_found"}
    return _card(v) | {"replaced": v["replaced"], "repaired": v["repaired"], "first_reg": v["first_reg"], "options": v["options"],
                       "description": v["description"], "maker": v["maker"]}


# ---------------------------------------------------------------- history (기록부·리콜·정비 = 사내, 보험 이력 = 외부)
@history.tool(annotations=types.ToolAnnotations(title="성능·상태점검기록부", readOnlyHint=True))
def get_inspection(vid: str) -> dict:
    """성능·상태점검기록부(스캔 OCR). 페이지별 OCR 방법·신뢰도, 사람 검토 대기 페이지, 점검 유효기간 경과 여부."""
    lk = _lake()
    sc = lk.scans.get(vid)
    if not sc:
        return {"vid": vid, "exists": False}
    pages = []
    for p in sc["pages"]:
        texts = [lk.get(cid).text for cid in p["chunk_ids"]]
        pages.append({"page": p["page"], "title": p["title"], "method": p["method"], "confidence": p["confidence"],
                      "readable": p["method"] != "needs_review", "text": " ".join(texts), "refs": p["chunk_ids"]})
    age = (today() - dt.date.fromisoformat(sc["inspected_at"])).days
    return {"vid": vid, "exists": True, "doc_id": sc["doc_id"], "inspected_at": sc["inspected_at"], "age_days": age,
            "expired": age > settings.inspection_valid_days, "valid_days": settings.inspection_valid_days, "pages": pages,
            "review_pages": [p["page"] for p in pages if not p["readable"]], "ocr": sc["summary"]}


@history.tool(annotations=types.ToolAnnotations(title="리콜 조회(그래프)", readOnlyHint=True))
def get_recalls(vid: str) -> dict:
    """관계 그래프 2단계 질의: 차량→차종←리콜(연식 범위) 대상 여부와 차량→리콜 조치 완료 기록."""
    from ..graph.cypher import TEMPLATES, run
    g = _lake().graph
    applicable = run(g, TEMPLATES["vehicle_recalls"], {"vid": vid}, "public")
    done = run(g, TEMPLATES["vehicle_recalls_done"], {"vid": vid}, "public")
    done_ids = {r["r.id"]: ev for r, ev in zip(done.rows, done.evidence)}
    items = [{"recall": row["r.id"], "part": row["r.part"], "model": row["m.name"], "done": row["r.id"] in done_ids,
              "refs": sorted(set(ev) | set(done_ids.get(row["r.id"], [])))} for row, ev in zip(applicable.rows, applicable.evidence)]
    return {"vid": vid, "items": items, "pending": [i["recall"] for i in items if not i["done"]], "cypher": [applicable.cypher, done.cypher]}


@history.tool(annotations=types.ToolAnnotations(title="정비 이력", readOnlyHint=True))
def get_service_history(vid: str) -> list[dict]:
    """상품화센터 정비이력(고객 공개 문단만)."""
    return [c.to_dict(today()) for c in _lake().chunks if c.doc_id == "MNT-HISTORY" and vid in c.vehicles and c.cls == "public"
            and vid in c.text]


@lru_cache(maxsize=4)
def _insurance(data_dir: str) -> dict[str, dict]:
    p = Path(data_dir) / "raw" / "external" / "insurance_history.jsonl"
    return {r["vid"]: r for r in (json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip())}


@history.tool(annotations=types.ToolAnnotations(title="보험 사고 이력", readOnlyHint=True, openWorldHint=True))
def get_insurance_history(vid: str) -> dict:
    """차량이력정보센터(외부)의 보험 처리 이력: 내차피해·침수·전손·소유자 변경·용도 이력. 차량번호·소유자 이름은 받지 않는다."""
    r = _insurance(str(settings.data_dir)).get(vid)
    return r or {"vid": vid, "error": "no_record"}


# ---------------------------------------------------------------- pricing (시세 = 외부, 공정가·유지비 = 계산)
@lru_cache(maxsize=4)
def _comps(data_dir: str) -> list[dict]:
    with (Path(data_dir) / "raw" / "external" / "market_comps.csv").open(encoding="utf-8") as f:
        return [r | {"year": int(r["year"]), "price": int(r["price"]), "km": int(r["km"])} for r in csv.DictReader(f)]


@pricing.tool(annotations=types.ToolAnnotations(title="타 플랫폼 시세", readOnlyHint=True, openWorldHint=True))
def get_comps(model: str, year: int) -> list[dict]:
    """같은 모델·연식의 타 플랫폼 호가(만원). 직거래 게시판 글이 섞여 있어 신뢰도(reliability)를 함께 준다."""
    return [c for c in _comps(str(settings.data_dir)) if c["model"] == model and c["year"] == year]


def age_years(first_reg: str) -> int:
    return int((today() - dt.date.fromisoformat(first_reg)).days // 365.25)


@pricing.tool(annotations=types.ToolAnnotations(title="공정가 계산", readOnlyHint=True))
def fair_price(vid: str) -> dict:
    """공정가 = 신뢰도 보통 이상 시세의 중앙값 × 주행거리 보정 × 사고 보정(감가 산정 기준 제3·4조). 직거래 시세는 쓰지 않는다."""
    v = listings().get(vid)
    if not v:
        return {"error": "not_found"}
    lk = _lake()
    comps = get_comps(v["model"], v["year"])
    used = [c for c in comps if c["reliability"] in ("높음", "보통")]
    if not used:
        return {"vid": vid, "error": "no_comps"}
    median = statistics.median(c["price"] for c in used)
    age = age_years(v["first_reg"])
    excess = max(v["km"] - 15000 * age, 0)
    steps = excess // 10000
    acc = lk.find("RULE-DEPREC", lambda c: c.heading == f"표 — 사고판정: {v['accident']}")
    acc_rate = int(re.search(r"감가율: (\d+)%", acc.text).group(1)) / 100 if acc else 0.0
    km_rule = lk.find("RULE-DEPREC", lambda c: c.heading.startswith("제3조"))
    fair = round(median * (1 - 0.02 * steps) * (1 - acc_rate))
    price = current_price(vid)
    gap = round((price - fair) / fair * 100, 1)
    band = "저렴" if gap < -5 else "적정" if gap <= 5 else "다소 높음" if gap <= 10 else "높음"
    return {"vid": vid, "price": price, "median": median, "fair": fair, "low": round(fair * 0.96), "high": round(fair * 1.04), "gap_pct": gap,
            "band": band, "age_years": age, "km_excess": excess, "km_steps": steps, "accident_rate": acc_rate,
            "comps_used": [c["id"] for c in used], "comps_excluded": [c["id"] for c in comps if c not in used],
            "refs": [c["id"] for c in used] + [x.chunk_id for x in (km_rule, acc) if x]}


@pricing.tool(annotations=types.ToolAnnotations(title="월 유지비", readOnlyHint=True))
def tco(vid: str, monthly_km: int) -> dict:
    """월 연료비(제원 연비 × 연료 단가)와 월 자동차세. 보험료·할부는 제휴사 견적으로 따로 받는다."""
    v = listings().get(vid)
    m = models()[v["model"]]
    unit = settings_fuel()[m["fuel"]]
    fuel = round(monthly_km / m["efficiency"] * unit)
    spec = _lake().find("SPEC-MODELS", lambda c: c.heading == v["model"] and "연비" in c.text, "public")
    fuel_rule = _lake().find("SPEC-MODELS", lambda c: c.heading == "연료비 기준", "public")
    return {"vid": vid, "monthly_km": monthly_km, "fuel_won": fuel, "tax_won": round(m["annual_tax"] / 12), "fuel": m["fuel"],
            "efficiency": m["efficiency"], "unit_price": unit, "refs": [x.chunk_id for x in (spec, fuel_rule) if x]}


def settings_fuel() -> dict:
    from ..domain import data
    return data()["manifest"]["fuel_price"]


# ---------------------------------------------------------------- policy (판정 기준·고지 준칙 — 규칙 계산)
FORBIDDEN = [("시세 보장", ["시세 보장", "시세가 오를", "값이 오를", "가격이 오를", "손해 보지 않", "되팔 때 손해", "잔존가치 보장", "제값 받"]),
             ("무사고 보장", ["무사고 보장", "무사고를 보장", "사고 걱정 없", "완벽한 상태를 보장"]),
             ("구매 재촉", ["지금 안 사면", "놓치면 후회", "오늘만", "서두르세요", "무조건 사", "꼭 사세요", "당장 계약"]),
             ("원가 노출", ["매입가", "상품화비용", "예정마진", "마진"])]
RULE_OF = {"시세 보장": "고지 준칙 제5조", "무사고 보장": "고지 준칙 제5조", "구매 재촉": "고지 준칙 제5조", "원가 노출": "고지 준칙 제8조"}


def check(text: str) -> list[dict]:
    out = []
    for kind, ws in FORBIDDEN:
        for w in ws:
            if w in text:
                out.append({"rule": RULE_OF[kind], "kind": kind, "match": w, "severity": "high"})
    if DISCLAIMER not in text:
        out.append({"rule": "고지 준칙 제6조", "kind": "표시 의무", "match": "AI 작성·평가사 서명·보증 아님 표시 없음", "severity": "high"})
    return out


@policy.tool(annotations=types.ToolAnnotations(title="판정서 표현 검사", readOnlyHint=True))
def check_text(text: str) -> list[dict]:
    """판정서 문안을 고지 준칙(시세·무사고 보장, 구매 재촉, 원가 노출, 표시 의무)으로 검사한다."""
    return check(text)


def score(f: dict) -> dict:
    """구매 판정 기준(고객 공개 문서 RULE-VERDICT)을 그대로 코드로 옮긴 것. 문서의 숫자와 같은지 테스트가 확인한다."""
    s, items, conds, second = 100, [], [], []

    def add(label: str, delta: int, art: str):
        nonlocal s
        if delta:
            s += delta
            items.append({"label": label, "delta": delta, "article": art})

    acc = f.get("accident", "무사고")
    add(f"사고 판정: {acc}", {"무사고": 0, "단순 교환": -8, "사고(골격 수리)": -30}.get(acc, 0), "제2조")
    add(f"판금·용접 {f.get('repaired', 0)}곳", -min(2 * f.get("repaired", 0), 6), "제2조")
    for r in f.get("pending_recalls", []):
        add(f"리콜 미조치 {r}", -10, "제4조")
        conds.append(f"계약 전 리콜 {r} 무상 조치 완료")
    add(f"주행거리 초과 {f.get('km_steps', 0)}만km", -min(2 * f.get("km_steps", 0), 10), "제5조")
    if f.get("owners", 1) >= 3:
        add(f"소유자 변경 {f['owners']}회", -3, "제5조")
    if f.get("rental"):
        add("렌트·영업용 이력", -5, "제5조")
    gap = f.get("price_gap_pct")
    if gap is not None:
        add(f"가격 {gap:+.1f}%", 5 if gap < -5 else 0 if gap <= 5 else -5 if gap <= 10 else -10, "제6조")
    if f.get("inspection_expired"):
        add("점검기록부 유효기간 경과", -5, "제7조")
        conds.append("계약 전 성능·상태 재점검")
        second.append("점검 유효기간 경과")
    for p in f.get("review_pages", []):
        add(f"점검기록부 {p}쪽 판독 불가", -5, "제7조")
        conds.append(f"점검기록부 {p}쪽 원본 확인")
        second.append("판독 불가 기록")
    s = max(min(s, 100), 0)
    verdict = "추천" if s >= 80 else "조건부" if s >= 60 else "비추천"
    capped = ""
    if conds and verdict == "추천":
        verdict, capped = "조건부", "해결할 조건이 남아 있어 '조건부 추천'을 넘지 않음(제1조)"
    if f.get("flood") or f.get("total_loss"):
        items.append({"label": "침수·전손 이력", "delta": -s, "article": "제3조"})
        s, verdict, capped = 0, "비추천", "침수·전손 이력 — 0점(제3조)"
        second.append("침수·전손")
    if acc == "사고(골격 수리)":
        second.append("사고(골격 수리)")
    if verdict == "비추천":
        second.append("구매 비추천")
    if not f.get("inspection_exists", True):
        return {"score": None, "verdict": "판정 불가", "items": [], "conditions": ["성능·상태점검기록부 등록 후 판정"], "second_check": [],
                "capped": "기록부 없음(제7조)"}
    return {"score": s, "verdict": verdict, "label": LABEL[verdict], "items": items, "conditions": conds,
            "second_check": sorted(set(second)), "capped": capped}


LABEL = {"추천": "구매 추천", "조건부": "조건부 추천", "비추천": "구매 비추천", "판정 불가": "판정 불가"}


@policy.tool(annotations=types.ToolAnnotations(title="판정 점수 계산", readOnlyHint=True))
def score_verdict(facts: dict) -> dict:
    """사실(사고·판금·리콜·주행·이력·가격·기록부 상태)로 판정 점수와 조건을 계산한다. 같은 사실 → 늘 같은 판정."""
    return score(facts)


@policy.tool(annotations=types.ToolAnnotations(title="나에게 맞는지(적합도)", readOnlyHint=True))
def fit(vid: str, budget: int, family: int, home_charger: bool, monthly_km: int) -> dict:
    """판정 기준 제8조 적합도: 예산·좌석·충전 환경. 차량 점수와 따로 표시한다."""
    v = listings()[vid]
    notes = []
    price = current_price(vid)
    if price > budget:
        notes.append(f"예산({budget:,}만 원)보다 {price - budget:,}만 원 비쌉니다")
    if v["seats"] < family:
        notes.append(f"좌석({v['seats']}석)이 가족 수({family}명)보다 적습니다")
    if v["fuel"] == "전기" and not home_charger:
        notes.append("집 충전기가 없으면 충전 시간·비용 부담이 큽니다")
    if monthly_km >= 2500 and v["fuel"] == "가솔린" and v["segment"] == "경차":
        notes.append("장거리 주행이 많아 경차는 피로도가 클 수 있습니다")
    return {"vid": vid, "level": "주의" if notes else "좋음", "notes": notes}


# ---------------------------------------------------------------- customer (개인정보 — 최소 제공)
@customer.tool(annotations=types.ToolAnnotations(title="고객 프로필", readOnlyHint=True))
def get_profile(customer_id: str) -> dict:
    """판정에 필요한 고객 조건(예산·용도·가족 수·충전 환경·견적 조건). 연락처·이메일은 돌려주지 않는다."""
    c = customers().get(customer_id)
    if not c:
        return {"error": "not_found"}
    keep = ("name", "age_band", "driving_band", "credit_band", "budget", "monthly_km", "family", "home_charger", "region", "channel",
            "down_payment", "term", "purpose", "wishlist")
    return {"customer_id": customer_id} | {k: c[k] for k in keep}


# ---------------------------------------------------------------- commerce (고위험 — 발행·결제)
FAULTS = {"mode": "none"}      # none / contract_fail — 운영 콘솔의 saga 보상 시연


def _jl(name: str) -> Path:
    return settings.state_dir / f"{name}.jsonl"


def _read(name: str) -> list[dict]:
    p = _jl(name)
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()] if p.exists() else []


def _append(name: str, rec: dict) -> dict:
    with _lock, _jl(name).open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def _id(prefix: str, *parts) -> str:
    return prefix + "-" + hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:10].upper()


def now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


@commerce.tool(annotations=types.ToolAnnotations(title="판정서 발행", readOnlyHint=False, destructiveHint=True, idempotentHint=True,
                                                 openWorldHint=True))
def publish_report(run_id: str, customer_id: str, vid: str, report_hash: str, title: str) -> dict:
    """서명된 판정서를 고객에게 발행한다(되돌릴 수 없음 — 플랫폼이 판정 책임을 진다). 같은 run_id 는 한 번만(멱등)."""
    dup = next((r for r in _read("published") if r["run_id"] == run_id), None)
    if dup:
        return dup | {"duplicate": True}
    return _append("published", {"report_id": _id("RPT", run_id, report_hash), "run_id": run_id, "customer_id": customer_id, "vid": vid,
                                 "report_hash": report_hash, "title": title, "published_at": now()})


@commerce.tool(annotations=types.ToolAnnotations(title="차량 잡아 두기", readOnlyHint=False, destructiveHint=False, idempotentHint=True))
def hold_vehicle(run_id: str, vid: str, price: int) -> dict:
    """가계약 1단계: 차량을 48시간 잡아 둔다. 판정서의 판매가와 지금 판매가가 다르면 거절한다(약관 제2조)."""
    if current_price(vid) != price:
        return {"error": "price_changed", "message": f"판정서 판매가 {price:,}만 원 ≠ 현재 {current_price(vid):,}만 원 — 판정을 다시 받아야 합니다"}
    active = [h for h in _read("holds") if h["vid"] == vid and not h.get("released")]
    mine = next((h for h in active if h["run_id"] == run_id), None)
    if mine:
        return mine | {"duplicate": True}
    if active:
        return {"error": "already_held", "message": "다른 고객이 가계약 중인 차량입니다"}
    until = (dt.datetime.now() + dt.timedelta(hours=settings.hold_hours)).isoformat(timespec="minutes")
    return _append("holds", {"hold_id": _id("HLD", run_id, vid), "run_id": run_id, "vid": vid, "price": price, "until": until, "at": now()})


@commerce.tool(annotations=types.ToolAnnotations(title="계약금 결제", readOnlyHint=False, destructiveHint=True, idempotentHint=True,
                                                 openWorldHint=True))
def charge_deposit(run_id: str, customer_id: str, vid: str, amount: int, report_hash: str) -> dict:
    """가계약 2단계: 계약금을 결제한다(돈이 움직임). 고객의 거래 승인 토큰에 묶인 금액·차량·판정서만 결제된다."""
    dup = next((p for p in _read("payments") if p["run_id"] == run_id and not p.get("refunded")), None)
    if dup:
        return dup | {"duplicate": True}
    return _append("payments", {"payment_id": _id("PAY", run_id, amount), "run_id": run_id, "customer_id": customer_id, "vid": vid,
                                "amount": amount, "report_hash": report_hash, "at": now()})


@commerce.tool(annotations=types.ToolAnnotations(title="가계약서 발급", readOnlyHint=False, destructiveHint=False, idempotentHint=True))
def issue_contract(run_id: str, vid: str, hold_id: str, payment_id: str) -> dict:
    """가계약 3단계: 가계약서를 발급한다. 실패하면 앞 단계(결제·잡아 두기)를 보상해야 한다."""
    if FAULTS["mode"] == "contract_fail":
        return {"error": "contract_service_down", "message": "전자계약 서비스 응답 없음"}
    return _append("contracts", {"contract_id": _id("CTR", run_id, hold_id), "run_id": run_id, "vid": vid, "hold_id": hold_id,
                                 "payment_id": payment_id, "at": now()})


@commerce.tool(annotations=types.ToolAnnotations(title="계약금 환불(보상)", readOnlyHint=False, destructiveHint=True, idempotentHint=True))
def refund_deposit(payment_id: str, reason: str) -> dict:
    """saga 보상: 결제한 계약금을 전액 환불한다."""
    return _append("refunds", {"payment_id": payment_id, "reason": reason, "at": now(), "refund_id": _id("RFD", payment_id)})


@commerce.tool(annotations=types.ToolAnnotations(title="잡아 두기 해제(보상)", readOnlyHint=False, destructiveHint=False, idempotentHint=True))
def release_hold(hold_id: str, reason: str) -> dict:
    """saga 보상: 잡아 둔 차량을 다시 판매 중으로 돌린다."""
    rows = _read("holds")
    for h in rows:
        if h["hold_id"] == hold_id:
            h["released"] = reason
    with _lock:
        _jl("holds").write_text("".join(json.dumps(h, ensure_ascii=False) + "\n" for h in rows), encoding="utf-8")
    return {"hold_id": hold_id, "released": True}


def commerce_state() -> dict:
    refunded = {r["payment_id"] for r in _read("refunds")}
    return {"published": _read("published"), "holds": _read("holds"), "contracts": _read("contracts"),
            "payments": [p | {"refunded": p["payment_id"] in refunded} for p in _read("payments")], "refunds": _read("refunds"),
            "faults": FAULTS, "price_override": PRICE_OVERRIDE}


# ---------------------------------------------------------------- 호출 도우미 (MCP 클라이언트)
def run_sync(coro):
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with concurrent.futures.ThreadPoolExecutor(1) as ex:   # 이벤트 루프 안에서 불리면 별도 스레드에서 돌린다
        return ex.submit(asyncio.run, coro).result()


def _unwrap(r) -> object:
    if r.is_error:
        raise RuntimeError(r.content[0].text if r.content else "tool error")
    sc = r.structured_content
    if sc is not None:
        return sc["result"] if set(sc) == {"result"} else sc
    txt = r.content[0].text if r.content else ""
    try:
        return json.loads(txt)
    except json.JSONDecodeError:
        return txt


def call(server: str, tool: str, args: dict) -> object:
    async def go():
        async with Client(SERVERS[server]) as c:
            return _unwrap(await c.call_tool(tool, args))
    return run_sync(go())


def list_tools(server: str) -> list[types.Tool]:
    async def go():
        async with Client(SERVERS[server]) as c:
            return (await c.list_tools()).tools
    return run_sync(go())


@lru_cache(maxsize=1)
def describe() -> list[dict]:
    """MCP 디스커버리(Day065): 서버별 Tool·어노테이션. Gateway 등록·운영 콘솔이 쓴다."""
    out = []
    for s in SERVERS:
        for t in list_tools(s):
            a = t.annotations
            out.append({"server": s, "name": t.name, "description": t.description or "",
                        "read_only": bool(a and a.read_only_hint), "destructive": bool(a and a.destructive_hint),
                        "open_world": bool(a and a.open_world_hint), "params": sorted((t.input_schema or {}).get("properties", {}))})
    return out
