"""실제 DB 백엔드(Neon PostgreSQL · Upstash Redis · Neo4j) 선택·대체 규칙. (Day014, Day036~037, Day090)

DB 주소가 없거나 연결할 수 없으면 파일(SQLite)·메모리 백엔드로 자동 대체돼야 한다 — 테스트는 실제 DB 없이 돌아야 한다.
"""
import pytest

from app.agents.store import Store, make_store, pg_sql
from app.chat.service import ChatHistory, RedisChatHistory, RedisSemanticCache, SemanticCache, make_chat_stores
from app.graph.cypher import TEMPLATES, to_neo4j

DEAD_PG = "postgresql://nobody@127.0.0.1:1/none"       # 1번 포트 — 즉시 거절돼 테스트가 느려지지 않는다
DEAD_REDIS = "redis://127.0.0.1:1/0"
DEAD_NEO4J = "bolt://127.0.0.1:1"


# ------------------------------------------------------------------ PostgreSQL(Neon) — 실행 원장
def test_store_defaults_to_sqlite_without_database_url():
    st = make_store(database_url="")
    assert type(st) is Store and st.backend == "sqlite"


def test_store_falls_back_to_sqlite_when_postgres_unreachable():
    st = make_store(database_url=DEAD_PG)
    assert type(st) is Store and st.backend == "sqlite"
    st.create("rb-1", "gaon", "V001", "kim.appr", "on_demand", "gaon")   # 대체된 SQLite 원장은 바로 쓸 수 있어야 한다
    assert st.get("rb-1")["run_id"] == "rb-1"


def test_pg_sql_placeholder_translation():
    assert pg_sql("SELECT * FROM runs WHERE run_id=? AND status=?") == "SELECT * FROM runs WHERE run_id=%s AND status=%s"


def test_checkpointer_falls_back_to_sqlite_when_postgres_unreachable():
    from app.agents.runner import _make_checkpointer
    assert type(_make_checkpointer(DEAD_PG)).__name__ == "SqliteSaver"     # 1번 포트는 즉시 거절 — 풀 대기 없이 대체


def test_postgres_backends_recover_after_server_drops_connections(tmp_path):
    """Neon 이 유휴 컴퓨트를 멈추며 연결을 끊은 뒤에도 원장·체크포인터가 다시 접속해야 한다.

    pgserver(내장 PostgreSQL)가 설치된 환경에서만 실제 서버로 검사한다."""
    import psycopg
    pgserver = pytest.importorskip("pgserver")
    from app.agents.runner import _make_checkpointer
    srv = pgserver.get_server(tmp_path / "pg", cleanup_mode="stop")
    uri = srv.get_uri()
    st, saver = make_store(database_url=uri), _make_checkpointer(uri)
    assert st.backend == "postgres" and type(saver).__name__ == "PostgresSaver"
    cfg = {"configurable": {"thread_id": "VD-drop", "checkpoint_ns": ""}}
    st.add_feedback("VD-drop", "gaon", "gaon", "thumbs", 1.0)          # user 는 PostgreSQL 예약어 — 스키마·INSERT 가 인용해야 한다
    assert st.feedback()[0]["user"] == "gaon"
    with psycopg.connect(uri, autocommit=True) as c:
        c.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE pid <> pg_backend_pid() AND datname = current_database()")
    assert saver.get_tuple(cfg) is None                     # 예전에는 OperationalError 가 영구히 났다
    assert st.list(None, None) == [] and len(st.feedback()) == 1
    saver.conn.close()
    st.conn.close()


# ------------------------------------------------------------------ Redis(Upstash) — 챗 캐시·대화 상태
def test_chat_stores_default_to_memory_without_redis_url():
    cache, history = make_chat_stores(redis_url="")
    assert type(cache) is SemanticCache and cache.backend == "memory"
    assert type(history) is ChatHistory and history.backend == "memory"


def test_chat_stores_fall_back_to_memory_when_redis_unreachable():
    cache, history = make_chat_stores(redis_url=DEAD_REDIS)
    assert type(cache) is SemanticCache and cache.backend == "memory"
    assert type(history) is ChatHistory and history.backend == "memory"


def test_redis_backends_survive_connection_loss_mid_operation():
    """연결은 됐다가 중간에 끊긴 경우: 캐시는 미스·건너뜀으로, 대화 상태는 빈 이력으로 — 예외가 밖으로 새지 않아야 한다."""
    def boom(*a, **k):
        raise ConnectionError("down")
    dead = type("DeadRedis", (), {"lrange": staticmethod(boom), "pipeline": staticmethod(boom)})()
    cache = RedisSemanticCache(dead)
    assert cache.get("gaon", "CP-1012 리콜 있어?") is None          # 예외 없이 미스
    cache.put("gaon", "CP-1012 리콜 있어?", {"kind": "answer"})      # 예외 없이 건너뜀
    history = RedisChatHistory(dead)
    assert history.get("gaon") == []
    history.append("gaon", {"q": "그 차 어때?"})


# ------------------------------------------------------------------ Neo4j — 관계 그래프 Text2Cypher 변환
@pytest.mark.parametrize("intent", sorted(TEMPLATES))
def test_to_neo4j_names_relations_and_adds_class_filter(intent):
    q, nrels = to_neo4j(TEMPLATES[intent])
    assert nrels >= 1
    for i in range(nrels):
        assert f"[_r{i}:" in q                                   # 무명 관계에 이름이 붙는다
        assert f"_r{i}.cls IN $allowed" in q                     # 근거 청크 등급 필터 — 인메모리 edges_for(role) 과 같은 규칙
        assert f"_r{i}.scope = $scope" in q                     # 공유 AuraDB 분리 — 다른 프로젝트 관계 배제
        assert f"_r{i}.evidence AS _e{i}" in q                   # 행마다 근거 청크 id 수집
    assert "LIMIT" in q


def test_to_neo4j_not_path_becomes_filtered_exists():
    """미조치 리콜 템플릿의 NOT 경로는 등급 필터가 있는 EXISTS 서브쿼리로 — 보이지 않는 조치 관계는 없는 것으로 친다."""
    q, _ = to_neo4j(TEMPLATES["pending_recalls"])
    assert "NOT EXISTS { MATCH (v)-[_x:RECALL_DONE]->(r) WHERE _x.scope = $scope AND _x.cls IN $allowed }" in q


def test_to_neo4j_unfiltered_has_no_class_filter():
    q, _ = to_neo4j(TEMPLATES["vehicle_recalls"], filtered=False)
    assert "$allowed" not in q and "NOT EXISTS" not in q
    assert ".scope = $scope" in q                                # 역할이 없어도 scope 는 항상 — 공유 DB 분리는 구조적 문제


def test_neo4j_falls_back_to_memory_when_unreachable():
    """bolt 연결 실패 시 build_graph 는 인메모리 그래프를 돌려준다 — 질의는 인메모리 실행기로 계속된다."""
    from app.config import settings
    object.__setattr__(settings, "neo4j_uri", DEAD_NEO4J)
    try:
        from app.graph.store import build_graph
        from app.lake.runtime import lake
        g = build_graph(lake().chunks)
        assert type(g).__name__ == "KnowledgeGraph" and g.backend == "memory"
        assert g.stats()["nodes"] > 0
    finally:
        object.__setattr__(settings, "neo4j_uri", "")
