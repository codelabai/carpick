"""그래프 저장소 — 인메모리(기본) 또는 Neo4j. (Day019 그래프 모델, Day036~037)

NEO4J_URI·NEO4J_USER·NEO4J_PASSWORD 가 설정되면 그래프를 Neo4j(AuraDB 등)에 싣고 Text2Cypher 질의도 Neo4j 에서 실행한다(Neo4jGraph).
비어 있거나 연결·적재에 실패하면 같은 모델(라벨·관계·속성)을 파이썬 dict 로 들고 있는 인메모리 저장소로 자동 대체된다.
인메모리여도 to_cypher_script() 의 MERGE 문을 Neo4j Browser 에 붙여 넣으면 같은 그래프를 만들 수 있다.

모든 관계는 근거 청크 id(evidence)를 가진다. 질의 결과에서 원문 청크로 바로 이동할 수 있고,
열람 등급 밖 청크가 근거인 관계는 보이지 않게 거른다(carpick: 역할 대신 Knowledge Lake 분류 등급).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from pydantic import ValidationError

from ..config import settings
from ..domain import CLASS_RANK, find_models, find_parts, find_recalls, find_vehicles
from .extract import extract
from .schema import Edge, Node

log = logging.getLogger(__name__)


@dataclass
class KnowledgeGraph:
    backend = "memory"
    nodes: dict[str, dict] = field(default_factory=dict)      # "Label:key" → {"label", "key", "props"}
    edges: list[Edge] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)         # 스키마 검증에서 버린 항목과 이유
    visible: dict[str, str] = field(default_factory=dict)      # chunk_id → 근거 청크 분류(public/internal/restricted)

    # ---------------------------------------------------------------- 구성
    def add_node(self, raw: dict) -> None:
        n = Node(**raw)
        nid = f"{n.label}:{n.key}"
        cur = self.nodes.setdefault(nid, {"label": n.label, "key": n.key, "props": {}})
        cur["props"].update(n.props)

    def add_edge(self, raw: dict) -> None:
        e = Edge(**raw)
        e.check_direction()
        if not any(x.type == e.type and x.src == e.src and x.dst == e.dst and x.evidence == e.evidence for x in self.edges):
            self.edges.append(e)

    # ---------------------------------------------------------------- 권한
    def edge_visible(self, e: Edge, role: str | None) -> bool:
        """role = 열람 등급(max_class). None 이면 제한 없음(그래프 구축·운영 점검용)."""
        return role is None or CLASS_RANK[self.visible.get(e.evidence, "restricted")] <= CLASS_RANK[role]

    def edges_for(self, role: str | None) -> list[Edge]:
        return [e for e in self.edges if self.edge_visible(e, role)]

    # ---------------------------------------------------------------- 조회
    def find_entities_in(self, text: str) -> list[str]:
        ids = [f"Vehicle:{v}" for v in find_vehicles(text)] + [f"Recall:{r}" for r in find_recalls(text)]
        ids += [f"Model:{m}" for m in find_models(text)] + [f"Part:{p}" for p in find_parts(text)]
        return [i for i in ids if i in self.nodes]

    def neighbors(self, nid: str, role: str | None = None) -> list[Edge]:
        return [e for e in self.edges_for(role) if nid in (e.src, e.dst)]

    def stats(self) -> dict:
        by_label: dict[str, int] = {}
        for n in self.nodes.values():
            by_label[n["label"]] = by_label.get(n["label"], 0) + 1
        by_rel: dict[str, int] = {}
        for e in self.edges:
            by_rel[e.type] = by_rel.get(e.type, 0) + 1
        return {"nodes": len(self.nodes), "edges": len(self.edges), "by_label": by_label, "by_rel": by_rel,
                "rejected": len(self.rejected)}

    # ---------------------------------------------------------------- 내보내기
    def to_cypher_script(self) -> str:
        """Neo4j 에 그대로 넣을 수 있는 MERGE 스크립트. 근거 청크 id 를 관계 속성으로 남긴다."""
        def lit(v):
            return str(v) if isinstance(v, (int, float)) else "'" + str(v).replace("'", "\\'") + "'"
        out = ["// carpick 지식 그래프 — Neo4j Browser 에 붙여 넣어 실행 (교육용 가상 데이터)"]
        for nid, n in sorted(self.nodes.items()):
            props = {"key": n["key"], **n["props"]}
            out.append(f"MERGE (:{n['label']} {{{', '.join(f'{k}: {lit(v)}' for k, v in props.items())}}});")
        for e in self.edges:
            sl, sk = e.src.split(":", 1)
            dl, dk = e.dst.split(":", 1)
            out.append(f"MATCH (a:{sl} {{key: {lit(sk)}}}), (b:{dl} {{key: {lit(dk)}}}) "
                       f"MERGE (a)-[:{e.type} {{evidence: {lit(e.evidence)}}}]->(b);")
        return "\n".join(out) + "\n"

    def to_dot(self, focus: list[str] | None = None, role: str | None = None, hops: int = 2,
               highlight: set[str] | None = None) -> str:
        """화면용 Graphviz DOT. focus 가 있으면 그 주변 hops 단계만 그린다."""
        edges = self.edges_for(role)
        keep = set(focus or [])
        if focus:
            for _ in range(hops):
                keep |= {x for e in edges if e.src in keep or e.dst in keep for x in (e.src, e.dst)}
            edges = [e for e in edges if e.src in keep and e.dst in keep]
        nodes = {x for e in edges for x in (e.src, e.dst)} | keep
        style = {"Vehicle": ("#0b6b46", "box"), "Model": ("#0b5cad", "ellipse"), "Maker": ("#4a525c", "ellipse"),
                 "Part": ("#c2620a", "component"), "Recall": ("#d7262e", "octagon")}
        hl = highlight or set()
        lines = ['digraph G { rankdir=LR; bgcolor="transparent"; size="9,5.5"; ratio=compress; nodesep=0.25; ranksep=0.5; node [fontname="sans-serif", fontsize=11, style=filled, fontcolor=white]; edge [fontname="sans-serif", fontsize=9, color="#8a94a6", fontcolor="#5b6b7c"];']
        for nid in sorted(nodes):
            label = nid.split(":", 1)[0]
            color, shape = style.get(label, ("#888", "ellipse"))
            pen = ', penwidth=3, color="#ffc72c"' if nid in hl else ""
            lines.append(f'"{nid}" [label="{nid.split(":", 1)[1]}", fillcolor="{color}", shape={shape}{pen}];')
        seen = set()
        for e in edges:
            if (e.src, e.type, e.dst) in seen:
                continue
            seen.add((e.src, e.type, e.dst))
            bold = ', color="#ffc72c", penwidth=2.2' if e.src in hl and e.dst in hl else ""
            lines.append(f'"{e.src}" -> "{e.dst}" [label="{e.type}"{bold}];')
        return "\n".join(lines) + "\n}"


class Neo4jGraph(KnowledgeGraph):
    """Neo4j 에 실린 그래프. 노드·관계의 사본은 화면(DOT)·엔티티 찾기용으로 메모리에도 두지만,
    Text2Cypher 질의는 cypher.run() 이 Neo4j 에 보낸다(실패하면 그 질의만 인메모리 실행기로 대체)."""
    backend = "neo4j"

    def __init__(self, driver, scope: str = "carpick"):
        super().__init__()
        self.neo4j_driver = driver
        self.neo4j_scope = scope


def _connect_neo4j(uri: str, user: str, password: str, timeout: float = 5.0):
    from neo4j import GraphDatabase
    driver = GraphDatabase.driver(uri, auth=(user, password), connection_timeout=timeout, max_transaction_retry_time=2.0)
    driver.verify_connectivity()
    return driver


def _sync_neo4j(driver, g: KnowledgeGraph, scope: str = "carpick") -> None:
    """그래프를 자기 scope 안에 새로 싣는다. 노드는 nid(Label:key)·scope 속성을, 관계는 evidence·cls(근거 청크 등급)·scope 속성을 가진다.

    무료 AuraDB 인스턴스는 DB 가 하나라 여러 예시 프로젝트가 나눠 쓴다 — 지우는 것은 자기 scope 안에서만이다.
    (carpick-rag 와 라벨·키가 같으므로 scope 없이 지우면 서로의 그래프를 없앤다.)
    라벨·관계 이름은 schema.py 의 고정 집합에서만 오므로 문자열 보간이 안전하다.
    """
    with driver.session() as s:
        s.run("MATCH ()-[r]->() WHERE r.scope = $scope DELETE r", scope=scope).consume()
        s.run("MATCH (n) WHERE n.scope = $scope DELETE n", scope=scope).consume()
        for nid, n in g.nodes.items():
            s.run(f"CREATE (x:{n['label']} $props)", props={"nid": nid, "key": n["key"], "scope": scope, **n["props"]}).consume()
        for e in g.edges:
            sl, _sk = e.src.split(":", 1)
            dl, _dk = e.dst.split(":", 1)
            s.run(f"MATCH (a:{sl} {{nid: $src, scope: $scope}}), (b:{dl} {{nid: $dst, scope: $scope}}) "
                  f"CREATE (a)-[:{e.type} {{evidence: $ev, cls: $cls, scope: $scope}}]->(b)",
                  src=e.src, dst=e.dst, ev=e.evidence, cls=g.visible.get(e.evidence, "restricted"), scope=scope).consume()


def build_graph(chunks) -> KnowledgeGraph:
    g = KnowledgeGraph()
    for c in chunks:
        g.visible[c.chunk_id] = c.cls
        raw = extract(c)
        for n in raw["nodes"]:
            try:
                g.add_node(n)
            except ValidationError as e:
                g.rejected.append({"item": n, "chunk": c.chunk_id, "reason": e.errors()[0]["msg"]})
        for e in raw["edges"]:
            try:
                g.add_edge(e)
            except (ValidationError, ValueError) as err:
                reason = err.errors()[0]["msg"] if isinstance(err, ValidationError) else str(err)
                g.rejected.append({"item": e, "chunk": c.chunk_id, "reason": reason})
    if settings.neo4j_uri:
        try:
            driver = _connect_neo4j(settings.neo4j_uri, settings.neo4j_user, settings.neo4j_password)
            _sync_neo4j(driver, g, settings.neo4j_scope)
            ng = Neo4jGraph(driver, settings.neo4j_scope)
            ng.nodes, ng.edges, ng.rejected, ng.visible = g.nodes, g.edges, g.rejected, g.visible
            log.info("관계 그래프: Neo4j(%s) — 노드 %d·관계 %d", settings.neo4j_uri.split("//")[-1].split(".")[0], len(g.nodes), len(g.edges))
            return ng
        except Exception as e:
            log.warning("Neo4j 연결·적재 실패 — 인메모리 그래프로 대체합니다: %s", type(e).__name__)
    return g
