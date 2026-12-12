"""엔티티·관계 추출기. (Day036 GraphRAG 1)

모의 모드의 추출기는 규칙 기반이다. 문서 종류별로 문장 패턴에서 관계를 뽑고, 근거 청크 id 를 붙인다.
실제 LLM 추출로 바꾸면 이 함수가 '프롬프트 + JSON 출력'으로 대체되고, 그 뒤의 스키마 검증은 그대로 쓴다.

추출 결과는 dict 형태(LLM 이 내놓는 JSON 과 같은 모양)로 돌려주고, store.build_graph 가 pydantic 으로 검증한다.
"""
from __future__ import annotations

import re

from ..domain import MODELS, find_models, find_parts

YEARS_RE = re.compile(r"(\d{4})(?:~(\d{4}))?년식")
DONE_RE = re.compile(r"(CP-\d{4}) (RC-\d{4}-\d{3}) 리콜 조치 완료")
NEW_PRICE_RE = re.compile(r"신차가는 ([\d,]+)만 원")


def extract(chunk) -> dict:
    """청크 하나에서 {nodes, edges} 를 뽑는다. chunk 는 lake.Chunk."""
    nodes, edges = [], []
    ev = chunk.chunk_id
    body = chunk.text

    def node(label, key, **props):
        nodes.append({"label": label, "key": key, "props": props})
        return f"{label}:{key}"

    def edge(t, s, d):
        edges.append({"type": t, "src": s, "dst": d, "evidence": ev})

    if chunk.doc_id == "LST-MASTER":  # 매물대장 한 행: 매물 → 차종
        cells = dict(p.split(": ", 1) for p in body.split(" / ") if ": " in p)
        v = node("Vehicle", cells["매물ID"], id=cells["매물ID"], year=int(cells["연식"]), km=int(cells["주행거리(km)"]),
                 accident=cells["사고판정"], branch=cells["지점"], price=int(cells["판매가(만원)"]))
        edge("IS_MODEL", v, node("Model", cells["모델"], name=cells["모델"]))

    elif chunk.doc_id == "SPEC-MODELS":  # 제원: 차종 → 제조사, 차종 → 부품
        for name in find_models(chunk.heading):
            maker = MODELS[name][0]
            price = NEW_PRICE_RE.search(body)
            m = node("Model", name, name=name, **({"new_price": int(price.group(1).replace(",", ""))} if price else {}))
            edge("MADE_BY", m, node("Maker", maker, name=maker))
            if "주요 부품" in body:
                for part in find_parts(body.split("주요 부품", 1)[1]):
                    edge("HAS_PART", m, node("Part", part, name=part))

    elif chunk.doc_id == "RCL-NOTICE" and (rid := re.match(r"(RC-\d{4}-\d{3})", chunk.heading)):
        rid = rid.group(1)
        years = YEARS_RE.search(body)
        parts = find_parts(chunk.heading)
        props = {"id": rid}
        if years:
            props.update(year_from=int(years.group(1)), year_to=int(years.group(2) or years.group(1)))
        if parts:
            props["part"] = parts[0]
        r = node("Recall", rid, **props)
        for name in find_models(chunk.heading):
            edge("AFFECTS", r, node("Model", name, name=name))
        for part in parts:
            edge("TARGETS", r, node("Part", part, name=part))

    elif chunk.doc_id == "MNT-HISTORY":
        for vid, rid in DONE_RE.findall(body):
            edge("RECALL_DONE", node("Vehicle", vid, id=vid), node("Recall", rid, id=rid))

    # 스키마 밖 항목 — LLM 추출에서 실제로 자주 생기는 실수를 일부러 섞어 검증 층을 시연한다
    if chunk.doc_id == "CS-LOG" and (m := re.match(r"(\w+) 고객 상담", chunk.heading)):
        for vid in re.findall(r"CP-\d{4}", body):
            edges.append({"type": "INTERESTED_IN", "src": f"Customer:{m.group(1)}", "dst": f"Vehicle:{vid}", "evidence": ev})
    if chunk.doc_id == "QA-AUDIT" and "지점" in body:
        nodes.append({"label": "Branch", "key": "수원 지점", "props": {}})
    return {"nodes": nodes, "edges": edges}
