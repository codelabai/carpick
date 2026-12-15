"""Text2Cypher + 읽기 전용 Cypher 부분집합 실행기. (Day037 GraphRAG 2, Day005 과도한 권한 방지)

흐름: 질문 → 의도 분류 → Cypher 템플릿 선택(+매개변수) → 안전 검사 → 실행 → 행마다 근거 청크 id

- 템플릿 방식은 가장 안전한 Text2Cypher 다. LLM 이 Cypher 를 자유 생성하게 하더라도
  validate() 를 반드시 통과해야 실행된다(쓰기 절 금지, 스키마 밖 라벨·관계 금지, LIMIT 필수).
- 실행기는 MATCH 경로 · WHERE(비교, AND, NOT 경로) · RETURN · ORDER BY · LIMIT 만 지원하는
  교육용 부분집합이다. 문법은 표준 Cypher 라서 같은 질의를 Neo4j 에 그대로 보낼 수 있다.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from ..domain import CLASS_RANK, find_models, find_parts, find_recalls, find_vehicles
from .schema import LABELS, REL_TYPES
from .store import KnowledgeGraph

log = logging.getLogger(__name__)

# ---------------------------------------------------------------- 템플릿
RECALL_MATCH = "WHERE v.year >= r.year_from AND v.year <= r.year_to"
TEMPLATES = {
    "vehicle_recalls": ("MATCH (v:Vehicle {id: $vid})-[:IS_MODEL]->(m:Model)<-[:AFFECTS]-(r:Recall) "
                        f"{RECALL_MATCH} RETURN v.id, m.name, v.year, r.id, r.part LIMIT 10"),
    "vehicle_recalls_done": "MATCH (v:Vehicle {id: $vid})-[:RECALL_DONE]->(r:Recall) RETURN v.id, r.id LIMIT 10",
    "pending_recalls": ("MATCH (v:Vehicle)-[:IS_MODEL]->(m:Model)<-[:AFFECTS]-(r:Recall) "
                        f"{RECALL_MATCH} AND NOT (v)-[:RECALL_DONE]->(r) "
                        "RETURN v.id, m.name, v.year, r.id, r.part ORDER BY v.id LIMIT 20"),
    "recall_vehicles": ("MATCH (r:Recall {id: $rid})-[:AFFECTS]->(m:Model)<-[:IS_MODEL]-(v:Vehicle) "
                        f"{RECALL_MATCH} RETURN r.id, v.id, m.name, v.year ORDER BY v.id LIMIT 20"),
    "part_recalls": ("MATCH (p:Part {name: $part})<-[:TARGETS]-(r:Recall)-[:AFFECTS]->(m:Model) "
                     "RETURN p.name, r.id, m.name, r.year_from, r.year_to ORDER BY r.id LIMIT 10"),
    "model_parts": "MATCH (m:Model {name: $model})-[:HAS_PART]->(p:Part) RETURN m.name, p.name LIMIT 20",
    "model_vehicles": ("MATCH (m:Model {name: $model})<-[:IS_MODEL]-(v:Vehicle) "
                       "RETURN m.name, v.id, v.year, v.km, v.price ORDER BY v.id LIMIT 20"),
}


def text2cypher(question: str) -> list[tuple[str, str, dict]]:
    """질문 → [(의도, Cypher, 매개변수), ...]. 해당하는 의도가 없으면 빈 목록(→ 일반 검색으로 진행)."""
    q = question.replace(" ", "")
    vids, rids, models, parts = find_vehicles(question), find_recalls(question), find_models(question), find_parts(question)
    if rids and re.search(r"매물|차량|대상", q) and not vids:
        return [("recall_vehicles", TEMPLATES["recall_vehicles"], {"rid": rids[0]})]
    if "리콜" in q or "무상수리" in q:
        if vids:
            return [("vehicle_recalls", TEMPLATES["vehicle_recalls"], {"vid": vids[0]}),
                    ("vehicle_recalls_done", TEMPLATES["vehicle_recalls_done"], {"vid": vids[0]})]
        if re.search(r"미조치|안된|안 된|조치안|남은", question.replace(" ", "")) and re.search(r"매물|차량|차", q):
            return [("pending_recalls", TEMPLATES["pending_recalls"], {})]
        if parts and not models:
            return [("part_recalls", TEMPLATES["part_recalls"], {"part": parts[0]})]
    if models and "부품" in q and "리콜" not in q:
        return [("model_parts", TEMPLATES["model_parts"], {"model": models[0]})]
    if models and re.search(r"매물(목록|은|있|몇|전체)|매물$|재고", q):
        return [("model_vehicles", TEMPLATES["model_vehicles"], {"model": models[0]})]
    return []


# ---------------------------------------------------------------- 안전 검사
WRITE = re.compile(r"\b(CREATE|MERGE|DELETE|DETACH|SET|REMOVE|DROP|LOAD\s+CSV|CALL|FOREACH)\b", re.I)


def validate(q: str, max_limit: int = 50) -> list[str]:
    problems = []
    if WRITE.search(q):
        problems.append("쓰기·관리 명령은 실행할 수 없습니다")
    problems += [f"스키마에 없는 라벨: {l}" for l in re.findall(r"\(\w*:(\w+)", q) if l not in LABELS]
    problems += [f"스키마에 없는 관계: {r}" for r in re.findall(r"\[:(\w+)\]", q) if r not in REL_TYPES]
    m = re.search(r"\bLIMIT\s+(\d+)\s*;?\s*$", q, re.I)
    if not m:
        problems.append("LIMIT 이 필요합니다")
    elif int(m.group(1)) > max_limit:
        problems.append(f"LIMIT 은 {max_limit} 이하여야 합니다")
    return problems


# ---------------------------------------------------------------- 파서
QUERY_RE = re.compile(r"^\s*MATCH\s+(?P<pattern>.+?)(?:\s+WHERE\s+(?P<where>.+?))?\s+RETURN\s+(?P<ret>.+?)"
                      r"(?:\s+ORDER\s+BY\s+(?P<order>[\w.]+)(?:\s+(?P<dir>ASC|DESC))?)?\s+LIMIT\s+(?P<limit>\d+)\s*;?\s*$",
                      re.I | re.S)
NODE_RE = re.compile(r"\((\w*)(?::(\w+))?\s*(?:\{([^}]*)\})?\)")
REL_RE = re.compile(r"(<-|-)\[:(\w+)\](->|-)")
NOT_PATH_RE = re.compile(r"^NOT\s+\((\w+)\)(<-|-)\[:(\w+)\](->|-)\((\w+)\)$", re.I)
COND_RE = re.compile(r"^(\w+)\.(\w+)\s*(>=|<=|<>|=|<|>)\s*(.+)$")


@dataclass
class Step:
    var: str
    label: str | None
    props: dict
    rel: str | None = None       # 앞 노드에서 이 노드로 오는 관계
    forward: bool = True         # True: (앞)-[]->(이 노드), False: (앞)<-[]-(이 노드)


@dataclass
class QueryResult:
    cypher: str
    columns: list[str]
    rows: list[dict] = field(default_factory=list)
    evidence: list[list[str]] = field(default_factory=list)  # 행마다 근거 청크 id
    paths: list[list[str]] = field(default_factory=list)     # 행마다 지나간 노드 id (화면 강조용)
    error: str | None = None


def _value(raw: str, params: dict):
    raw = raw.strip()
    if raw.startswith("$"):
        return params[raw[1:]]
    if raw[:1] in "'\"":
        return raw[1:-1]
    return int(raw) if re.fullmatch(r"-?\d+", raw) else raw


def _parse_pattern(text: str, params: dict) -> list[Step]:
    steps, pos = [], 0
    text = text.strip()
    while pos < len(text):
        if steps:
            r = REL_RE.match(text, pos)
            if not r:
                raise ValueError(f"관계 구문 오류: {text[pos:pos + 20]}")
            rel, forward = r.group(2), r.group(3) == "->"
            pos = r.end()
        else:
            rel, forward = None, True
        n = NODE_RE.match(text, pos)
        if not n:
            raise ValueError(f"노드 구문 오류: {text[pos:pos + 20]}")
        props = {}
        if n.group(3):
            for kv in n.group(3).split(","):
                k, v = kv.split(":", 1)
                props[k.strip()] = _value(v, params)
        steps.append(Step(n.group(1), n.group(2), props, rel, forward))
        pos = n.end()
    return steps


def _prop(graph: KnowledgeGraph, nid: str, name: str):
    n = graph.nodes[nid]
    return n["key"] if name == "key" else n["props"].get(name)


def run(graph: KnowledgeGraph, cypher: str, params: dict | None = None, role: str | None = None) -> QueryResult:
    params = params or {}
    if getattr(graph, "neo4j_driver", None) is not None:
        try:
            return run_neo4j(graph.neo4j_driver, cypher, params, role, getattr(graph, "neo4j_scope", "carpick"))
        except Exception as e:
            log.warning("Neo4j 질의 실패 — 이 질의만 인메모리 실행기로 대체합니다: %s", type(e).__name__)
    m = QUERY_RE.match(cypher)
    cols = [c.strip() for c in m.group("ret").split(",")] if m else []
    res = QueryResult(cypher, [c.split(" AS ")[-1].strip() for c in cols])
    if problems := validate(cypher):
        res.error = "; ".join(problems)
        return res
    if not m:
        res.error = "지원하지 않는 Cypher 형태입니다 (MATCH … RETURN … LIMIT n)"
        return res
    try:
        steps = _parse_pattern(m.group("pattern"), params)
    except (ValueError, KeyError) as e:
        res.error = str(e)
        return res
    edges = graph.edges_for(role)
    out_idx: dict[tuple, list] = {}
    for e in edges:
        out_idx.setdefault((e.src, e.type), []).append(e)
        out_idx.setdefault((e.dst, f"<{e.type}"), []).append(e)

    def node_ok(nid: str, st: Step) -> bool:
        node = graph.nodes.get(nid)
        if not node or (st.label and node["label"] != st.label):
            return False
        return all(_prop(graph, nid, k) == v for k, v in st.props.items())

    matches: list[tuple[dict, list]] = []

    def walk(i: int, bound: dict, used: list):
        if i == len(steps):
            matches.append((dict(bound), list(used)))
            return
        st = steps[i]
        prev = bound[steps[i - 1].var]
        key = (prev, st.rel) if st.forward else (prev, f"<{st.rel}")
        for e in out_idx.get(key, []):
            nxt = e.dst if st.forward else e.src
            if st.var in bound and bound[st.var] != nxt:
                continue
            if not node_ok(nxt, st):
                continue
            had = st.var in bound
            bound[st.var] = nxt
            walk(i + 1, bound, used + [e])
            if not had:
                bound.pop(st.var)

    first = steps[0]
    for nid in graph.nodes:
        if node_ok(nid, first):
            walk(1, {first.var: nid}, [])

    conds = [c.strip() for c in re.split(r"\s+AND\s+", m.group("where") or "", flags=re.I) if c.strip()]

    def holds(bound: dict, cond: str) -> bool:
        if nm := NOT_PATH_RE.match(cond):
            a, left, rel, right, b = nm.groups()
            src, dst = (bound[a], bound[b]) if right == "->" else (bound[b], bound[a])
            return not any(e.src == src and e.dst == dst and e.type == rel for e in edges)
        cm = COND_RE.match(cond)
        if not cm:
            raise ValueError(f"지원하지 않는 조건: {cond}")
        left = _prop(graph, bound[cm.group(1)], cm.group(2))
        rhs = cm.group(4).strip()
        right = _prop(graph, bound[rhs.split(".")[0]], rhs.split(".")[1]) if re.fullmatch(r"\w+\.\w+", rhs) else _value(rhs, params)
        if left is None or right is None:
            return False
        op = cm.group(3)
        return {"=": left == right, "<>": left != right, ">=": left >= right, "<=": left <= right,
                ">": left > right, "<": left < right}[op]

    try:
        kept = [(b, u) for b, u in matches if all(holds(b, c) for c in conds)]
    except (ValueError, KeyError, TypeError) as e:
        res.error = str(e)
        return res
    for bound, used in kept:
        row = {}
        for c, name in zip(cols, res.columns):
            var, prop = c.split(" AS ")[0].strip().split(".")
            row[name] = _prop(graph, bound[var], prop)
        k = tuple(row.values())
        if k not in {tuple(r.values()) for r in res.rows}:
            res.rows.append(row)
            res.evidence.append(sorted({e.evidence for e in used}))
            res.paths.append(list(dict.fromkeys(bound.values())))
        else:  # 같은 행이 다른 근거로 또 나오면 근거만 합친다
            j = [tuple(r.values()) for r in res.rows].index(k)
            res.evidence[j] = sorted(set(res.evidence[j]) | {e.evidence for e in used})
    if m.group("order"):
        var_prop = m.group("order")
        name = next((n for c, n in zip(cols, res.columns) if c.split(" AS ")[0].strip() == var_prop), None)
        if name:
            order = sorted(range(len(res.rows)), key=lambda i: (res.rows[i][name] is None, res.rows[i][name]),
                           reverse=(m.group("dir") or "").upper() == "DESC")
            res.rows, res.evidence, res.paths = ([res.rows[i] for i in order], [res.evidence[i] for i in order],
                                                 [res.paths[i] for i in order])
    limit = int(m.group("limit"))
    res.rows, res.evidence, res.paths = res.rows[:limit], res.evidence[:limit], res.paths[:limit]
    return res


# ---------------------------------------------------------------- Neo4j 실행 (NEO4J_URI 가 있을 때)
NOT_PATH_NEO4J_RE = re.compile(r"NOT\s+\((\w+)\)\s*(<-|-)\[:(\w+)\]\s*(->|-)\s*\((\w+)\)")


def to_neo4j(cypher: str, filtered: bool = True) -> tuple[str, int]:
    """교육용 부분집합 Cypher 를 Neo4j 에서 실행할 Cypher 로 바꾼다. (인메모리 실행기와 같은 결과·같은 권한 규칙)

    - 무명 관계 [:TYPE] 에 이름(_r0…)을 붙인다 — 근거(evidence)·경로를 행마다 수집하려고
    - 모든 노드·관계에 scope 조건($scope)을 넣는다 — 무료 AuraDB 는 DB 가 하나라 여러 프로젝트가 나눠 쓰므로,
      scope 없이는 carpick-rag 등 같은 라벨을 쓰는 프로젝트의 노드·관계가 결과에 섞인다
    - filtered 면 관계마다 근거 청크 등급 필터(_rN.cls IN $allowed)를 WHERE 에 넣는다 — 인메모리 edges_for(role) 과 같은 규칙
    - NOT 경로 조건은 scope·등급 필터를 단 EXISTS 서브쿼리로 바꾼다(보이지 않는 조치 관계는 없는 것으로 쳐야 인메모리와 같다)
    - RETURN 에 수집용 항목(_eN 근거 · _sN/_dN 경로)을 덧붙인다. 반환: (cypher, 관계 수)
    """
    m = QUERY_RE.match(cypher)
    if not m:
        raise ValueError("지원하지 않는 Cypher 형태입니다 (MATCH … RETURN … LIMIT n)")
    pattern, where = m.group("pattern").strip(), (m.group("where") or "").strip()

    count = 0

    def name_rel(mm: re.Match) -> str:
        nonlocal count
        arrow_l, rtype, arrow_r = mm.group(1), mm.group(2), mm.group(3)
        out = f"{arrow_l}[_r{count}:{rtype}]{arrow_r}"
        count += 1
        return out

    pattern = REL_RE.sub(name_rel, pattern)
    nodevars = list(dict.fromkeys(re.findall(r"\((\w+)", pattern)))

    def exists_repl(mm: re.Match) -> str:
        a, left, rel, right, b = mm.groups()
        cond = "_x.scope = $scope" + (" AND _x.cls IN $allowed" if filtered else "")
        return f"NOT EXISTS {{ MATCH ({a}){left}[_x:{rel}]{right}({b}) WHERE {cond} }}"
    where = NOT_PATH_NEO4J_RE.sub(exists_repl, where)

    conds = [f"{v}.scope = $scope" for v in nodevars] + [f"_r{i}.scope = $scope" for i in range(count)]
    if filtered:
        conds += [f"_r{i}.cls IN $allowed" for i in range(count)]
    if conds:
        where = " AND ".join(conds) + (f" AND ({where})" if where else "")

    extras = []
    for i in range(count):
        extras += [f"_r{i}.evidence AS _e{i}", f"startNode(_r{i}).nid AS _s{i}", f"endNode(_r{i}).nid AS _d{i}"]
    ret = m.group("ret").strip() + (", " + ", ".join(extras) if extras else "")

    out = f"MATCH {pattern}"
    if where:
        out += f" WHERE {where}"
    out += f" RETURN {ret}"
    if m.group("order"):
        out += f" ORDER BY {m.group('order')}" + (f" {m.group('dir')}" if m.group("dir") else "")
    out += f" LIMIT {m.group('limit')}"
    return out, count


def run_neo4j(driver, cypher: str, params: dict, role: str | None, scope: str = "carpick") -> QueryResult:
    """검증된 Cypher 를 Neo4j 에서 실행해 인메모리 실행기와 같은 모양(rows·evidence·paths)으로 돌려준다."""
    m = QUERY_RE.match(cypher)
    cols = [c.strip() for c in m.group("ret").split(",")] if m else []
    res = QueryResult(cypher, [c.split(" AS ")[-1].strip() for c in cols])
    if problems := validate(cypher):
        res.error = "; ".join(problems)
        return res
    if not m:
        res.error = "지원하지 않는 Cypher 형태입니다 (MATCH … RETURN … LIMIT n)"
        return res
    filtered = role is not None
    q, nrels = to_neo4j(cypher, filtered)
    p = dict(params)
    p["scope"] = scope
    if filtered:
        p["allowed"] = [c for c in CLASS_RANK if CLASS_RANK[c] <= CLASS_RANK[role]]
    with driver.session() as s:
        data = s.run(q, p).data()

    keys = res.columns
    limit = int(m.group("limit"))
    for rec in data:
        row = {k: rec.get(k) for k in keys}
        t = tuple(row.values())
        ev = sorted({rec[f"_e{i}"] for i in range(nrels) if rec.get(f"_e{i}")})
        path = list(dict.fromkeys(x for i in range(nrels) for x in (rec.get(f"_s{i}"), rec.get(f"_d{i}")) if x))
        if t not in {tuple(r.values()) for r in res.rows}:
            res.rows.append(row)
            res.evidence.append(ev)
            res.paths.append(path)
        else:  # 같은 행이 다른 근거로 또 나오면 근거만 합친다 (인메모리 실행기와 같은 규칙)
            j = [tuple(r.values()) for r in res.rows].index(t)
            res.evidence[j] = sorted(set(res.evidence[j]) | set(ev))
    res.rows, res.evidence, res.paths = res.rows[:limit], res.evidence[:limit], res.paths[:limit]
    return res

