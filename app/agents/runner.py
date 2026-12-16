"""실행기 — 판정 시작·재개(서명·품질감사·가계약)·조회·밤사이 요청 처리. (Day060 체크포인터, Day061 HITL, Day017 OBO, Day090 Batch)

- 시작: 요청자 토큰(고객 본인·판정 작업자)을 인가 서버에서 '에이전트 위임 토큰'으로 교환(OBO)해 메모리에만 두고 그래프를 돌린다.
  고객이 동의한 제휴 견적(consent)은 이때 토큰 클레임으로 실린다
- 재개: 단계마다 권한을 확인한다
    · 평가사 서명: 그 매물 지점의 담당 인증 평가사(verdict:sign)만 — 다른 지점 평가사는 403
    · 품질감사: 품질감사(audit:approve)만
    · 가계약: 판정서를 받은 고객 본인(deal:approve)만, 판정 유효기간(7일) 안에서만
  최종 서명 순간에만 발행 승인 토큰을, 고객이 가계약에 동의한 순간에만 거래 승인 토큰을 받아 다음 노드에 넘긴다
- 체크포인터: DATABASE_URL 이 있으면 PostgresSaver, 없으면 SqliteSaver(파일). 서버가 재시작돼도 서명 대기·고객 결정 대기 판정이 그대로 남는다
"""
from __future__ import annotations

import concurrent.futures
import datetime as dt
import logging
import sqlite3
import time
import uuid

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from ..config import settings
from ..domain import Principal, appraiser_of, can_sign, can_view_run, customers, listings
from ..ops import tracing
from ..ops.ledger import LEDGER
from ..security.aserver import AGENT_SCOPES
from ..security.tokens import exchange
from . import verdict as vf
from .store import make_store

STORE = make_store()


def _wipe_checkpoints() -> None:
    """LangGraph 체크포인트를 비운다 — 설정된 쪽(Postgres/SQLite)만 지우고, 마이그레이션 표는 남긴다."""
    if settings.database_url:
        try:
            import psycopg
            with psycopg.connect(settings.database_url, connect_timeout=5, autocommit=True) as conn:
                for tbl in ("checkpoint_writes", "checkpoint_blobs", "checkpoints"):
                    try:
                        conn.execute(f"DELETE FROM {tbl}")
                    except Exception:
                        pass  # 아직 만들어지지 않은 표
        except Exception:
            pass  # 부팅 때 SQLite 로 넘어간 경우
    elif CHECKPOINT_DB.exists():
        conn = sqlite3.connect(CHECKPOINT_DB)
        try:
            tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name != 'sqlite_sequence'").fetchall()]
            for tbl in tables:
                conn.execute(f"DELETE FROM {tbl}")
            conn.commit()
        finally:
            conn.close()


def reset_state() -> dict:
    """데모 상태 초기화 — 실행 원장·체크포인트·모의 결제 장부를 비우고 주입된 장애를 해제한다."""
    from ..mcp import servers
    rows = STORE.reset()
    _wipe_checkpoints()
    for name in ("published", "holds", "payments", "contracts", "refunds"):
        f = settings.state_dir / f"{name}.jsonl"
        if f.exists():
            f.unlink()
    servers.FAULTS["mode"] = "none"
    servers.PRICE_OVERRIDE.clear()
    return {"ledger_rows": rows}


def archive_all(by: str) -> dict:
    """시연 초기화(cafepick 방식) — 실행을 지우지 않고 '보관'으로 돌리고, 열린 계약금은 환불·잡아 둔 차량은 해제,
    밤사이 요청 처리 기록을 비워 다시 처리할 수 있게 한다. 원장 기록은 지우지 않는다(보관·환불·해제로 남긴다)."""
    from ..mcp import servers
    st = servers.commerce_state()
    out = {"archived": 0, "refunded": 0, "refunded_won": 0, "holds_released": 0, "jobs_cleared": 0}
    for p in st["payments"]:
        if not p["refunded"]:
            servers.refund_deposit(p["payment_id"], f"시연 초기화({by})")
            out["refunded"] += 1
            out["refunded_won"] += p.get("amount", 0)
    for h in st["holds"]:
        if not h.get("released"):
            servers.release_hold(h["hold_id"], f"시연 초기화({by})")
            out["holds_released"] += 1
    for row in STORE.list():
        if row["status"] == "archived":
            continue
        STORE.update(row["run_id"], status="archived")
        STORE.append_log(row["run_id"], {"stage": "archive", "text": f"시연 초기화로 보관 — {by}"})
        out["archived"] += 1
    out["jobs_cleared"] = STORE.clear_jobs()
    servers.FAULTS["mode"] = "none"
    servers.PRICE_OVERRIDE.clear()
    return out



CHECKPOINT_DB = settings.state_dir / "checkpoints.sqlite"


def _make_checkpointer(database_url: str | None = None):
    """DATABASE_URL 이 있으면 PostgresSaver(같은 PostgreSQL), 없거나 실패하면 SqliteSaver(파일). 둘 다 재시작에 견딘다.

    PostgreSQL 은 연결 1개가 아니라 풀로 연다 — Neon 은 유휴 시 컴퓨트를 멈추며 연결을 끊는데, 연결 1개를 쥐고 있으면
    그 뒤로 모든 상태 조회가 실패한다. 풀은 꺼낼 때마다 연결을 검사해 끊긴 것을 새로 연다.
    """
    url = settings.database_url if database_url is None else database_url
    if url:
        pool = None
        try:
            import psycopg
            from langgraph.checkpoint.postgres import PostgresSaver
            from psycopg.rows import dict_row
            from psycopg_pool import ConnectionPool
            psycopg.connect(url, connect_timeout=5).close()   # 접속할 수 없으면 풀 대기(timeout) 없이 바로 SQLite 로
            pool = ConnectionPool(url, min_size=1, max_size=4, timeout=10, open=True, check=ConnectionPool.check_connection,
                                  kwargs={"autocommit": True, "prepare_threshold": None, "row_factory": dict_row, "connect_timeout": 5})
            saver = PostgresSaver(pool)
            saver.setup()
            logging.getLogger(__name__).info("LangGraph 체크포인터: PostgreSQL")
            return saver
        except Exception as e:
            if pool is not None:
                pool.close()
            logging.getLogger(__name__).warning("PostgreSQL 체크포인터 준비 실패 — SQLite 파일로 대체합니다: %s", type(e).__name__)
    conn = sqlite3.connect(CHECKPOINT_DB, check_same_thread=False)
    return SqliteSaver(conn)


GRAPH = vf.build(_make_checkpointer())


class RunError(Exception):
    def __init__(self, status: int, desc: str):
        super().__init__(desc)
        self.status, self.desc = status, desc


def _cfg(run_id: str) -> dict:
    return {"configurable": {"thread_id": run_id}}


def pending(run_id: str) -> dict | None:
    snap = GRAPH.get_state(_cfg(run_id))
    for t in snap.tasks:
        if t.interrupts:
            return t.interrupts[0].value
    return None


def _finish(run_id: str, t0: float) -> None:
    p = pending(run_id)
    row = STORE.get(run_id) or {}
    STORE.update(run_id, ms=round(row.get("ms", 0) + (time.perf_counter() - t0) * 1000, 1))
    if p:
        tracing.mark_open(run_id)
    else:
        st = GRAPH.get_state(_cfg(run_id)).values.get("status", "")
        tracing.end_trace(run_id, "ok" if st in ("reserved", "declined", "rejected", "reserve_failed") else "error", outcome=st,
                          cost_usd=LEDGER.run_cost(run_id))


def _drive(inp, run_id: str, progress=None) -> None:
    """그래프를 노드 단위로 진행시키며 진행 상황을 알린다(SSE·화면 진행 표시용, Day008 스트리밍)."""
    for upd in GRAPH.stream(inp, _cfg(run_id), stream_mode="updates"):
        if progress:
            for name in upd:
                if not name.startswith("__"):
                    progress(name)


def is_active(row: dict) -> bool:
    """아직 끝나지 않은 판정인가 — 진단 중·서명 대기·품질감사 대기이거나, 발행됐지만 유효기간(7일)이 남았거나.
    유효기간이 지났거나 고객 결정·반려·실패로 끝난 판정은 다시 받을 수 있다."""
    if row["status"] in ("running", "pending_appraiser", "pending_audit"):
        return True
    if row["status"] == "published":
        rep = STORE.report_for(row["run_id"])
        return bool(rep) and (dt.datetime.now() - dt.datetime.fromisoformat(rep["published_at"])).days < settings.report_valid_days
    return False


def active_run(customer_id: str, vid: str) -> dict | None:
    """같은 고객이 같은 매물에 대해 가진, 아직 끝나지 않은 판정."""
    return next((r for r in STORE.list(customer_id=customer_id) if r["vid"] == vid and is_active(r)), None)


def start(customer_id: str, vid: str, requester: Principal, subject_token: str, consents: list[str] | None = None,
          mode: str = "on_demand", progress=None) -> dict:
    if customer_id not in customers():
        raise RunError(404, "없는 고객")
    v = listings().get(vid)
    if not v:
        raise RunError(404, "없는 매물")
    if not v["inspection"]:
        raise RunError(409, "성능·상태점검기록부가 등록되지 않아 판정할 수 없습니다 — 기록부 등록 후 다시 요청하세요(판정 기준 제7조)")
    if active_run(customer_id, vid):
        raise RunError(409, "이 매물은 이미 진행 중이거나 유효한 판정이 있습니다 — '내 판정서'에서 확인하세요. "
                            "판정서 유효기간(7일)이 지나면 다시 받을 수 있습니다")
    if not (requester.role in ("service", "ops") or (requester.role == "customer" and requester.customer_id == customer_id)):
        raise RunError(403, "본인 판정만 요청할 수 있습니다")
    consents = sorted(set(consents or []) & {"loan", "insurance"})
    run_id = f"VD-{settings.today.strftime('%m%d')}-{vid[3:]}-{uuid.uuid4().hex[:4].upper()}"
    vf.AGENT_TOKENS[run_id] = exchange(subject_token, " ".join(sorted(AGENT_SCOPES)),
                                       consent=consents if requester.role in ("customer", "service") else None)
    STORE.create(run_id, customer_id, vid, appraiser_of(vid), mode, requester.username)
    tracing.start_trace(run_id, "verdict", customer=customer_id, vid=vid, mode=mode, requested_by=requester.username)
    t0 = time.perf_counter()
    try:
        _drive({"run_id": run_id, "customer_id": customer_id, "vid": vid, "requested_by": requester.username, "mode": mode,
                "as_of": settings.today.isoformat(), "consents": consents if requester.role in ("customer", "service") else []},
               run_id, progress)
    except Exception as e:
        STORE.update(run_id, status="failed")
        STORE.append_log(run_id, {"stage": "error", "text": f"{type(e).__name__}: {e}"[:200]})
        tracing.end_trace(run_id, "error", error=str(e)[:200])
        raise
    finally:
        vf.AGENT_TOKENS.pop(run_id, None)
    _finish(run_id, t0)
    return view(run_id)


ACTIONS = {"appraiser": {"approve", "edit", "revise", "reject"}, "audit": {"approve", "reject"}, "customer": {"reserve", "decline"}}


def resume(run_id: str, decision: dict, approver: Principal, subject_token: str, progress=None) -> dict:
    row = STORE.get(run_id)
    if not row:
        raise RunError(404, "없는 실행")
    if row["status"] == "archived":
        raise RunError(409, "시연 초기화로 보관된 실행입니다 — 새로 시작해 주세요")
    p = pending(run_id)
    if not p:
        raise RunError(409, "결정 대기 중인 실행이 아닙니다")
    stage, action = p["stage"], decision.get("action")
    if action not in ACTIONS[stage]:
        raise RunError(400, f"{stage} 단계에서 할 수 없는 동작: {action}")
    if stage == "appraiser" and not (can_sign(approver, row["vid"]) and "verdict:sign" in approver.scope):
        raise RunError(403, f"{row['vid']} 은(는) {listings()[row['vid']]['branch']} 지점 매물입니다 — 담당 인증 평가사만 서명할 수 있습니다")
    if stage == "audit" and not (approver.role == "auditor" and "audit:approve" in approver.scope):
        raise RunError(403, "품질감사만 2차 확인할 수 있습니다")
    if stage == "customer":
        if not (approver.role == "customer" and approver.customer_id == row["customer_id"] and "deal:approve" in approver.scope):
            raise RunError(403, "판정서를 받은 고객 본인만 가계약할 수 있습니다")
        rep = STORE.report_for(run_id)
        if rep and (dt.datetime.now() - dt.datetime.fromisoformat(rep["published_at"])).days >= settings.report_valid_days:
            raise RunError(409, "판정 유효기간(7일)이 지났습니다 — 판정을 다시 받아 주세요")
    vals = GRAPH.get_state(_cfg(run_id)).values
    if (stage == "appraiser" and action == "approve" and not vals.get("needs_audit")) or (stage == "audit" and action == "approve"):
        vf.APPROVAL_TOKENS[run_id] = exchange(subject_token, "commerce:publish",
                                              approval={"run_id": run_id, "report_hash": vals["report_hash"]})
    if stage == "customer" and action == "reserve":
        vf.APPROVAL_TOKENS[run_id] = exchange(subject_token, "commerce:deal",
                                              approval={"run_id": run_id, "report_hash": vals["report_hash"], "vid": row["vid"],
                                                        "amount": settings.deposit_won, "price": vals["listing"]["price"]})
    if action in ("edit", "revise"):
        vf.AGENT_TOKENS[run_id] = exchange(subject_token, " ".join(sorted(AGENT_SCOPES)))
    if tracing.TRACES.get(run_id) is None:
        tracing.load(run_id)
    with tracing.bind(run_id):
        tracing.event(f"human:{stage}:{action}", "human", by=approver.username, comment=decision.get("comment", "")[:80])
    STORE.append_log(run_id, {"stage": stage, "action": action, "by": approver.username, "comment": decision.get("comment", "")})
    t0 = time.perf_counter()
    try:
        _drive(Command(resume=decision | {"by": approver.username}), run_id, progress)
    finally:
        vf.AGENT_TOKENS.pop(run_id, None)
        vf.APPROVAL_TOKENS.pop(run_id, None)
    _finish(run_id, t0)
    return view(run_id)


def view(run_id: str) -> dict:
    row = STORE.get(run_id)
    if not row:
        raise RunError(404, "없는 실행")
    vals = GRAPH.get_state(_cfg(run_id)).values
    tin, tout = LEDGER.run_tokens(run_id)
    quotes = {k: {x: y for x, y in q.items() if x != "card"} for k, q in (vals.get("quotes") or {}).items()}
    return row | {"pending": pending(run_id), "draft": vals.get("draft"), "refs": vals.get("refs", {}), "issues": vals.get("issues", []),
                  "history": vals.get("history", []), "plan": vals.get("plan", []), "profile": vals.get("profile", {}),
                  "listing": vals.get("listing", {}), "verdict": vals.get("verdict", {}), "facts": vals.get("facts", {}),
                  "inspection": vals.get("inspection", {}), "fair": vals.get("fair", {}), "quotes": quotes, "consents": vals.get("consents", []),
                  "tainted": vals.get("tainted", False), "result": vals.get("result"), "deal": vals.get("deal"),
                  "cost_usd": LEDGER.run_cost(run_id), "tokens": {"in": tin, "out": tout}}


def visible_runs(p: Principal, status: str | None = None) -> list[dict]:
    return [r for r in STORE.list(status=status) if r["status"] != "archived" and can_view_run(p, r)]


def process_requests(requester: Principal, subject_token: str) -> list[dict]:
    """밤사이 접수된 판정 요청 처리(작업자). 같은 요청은 한 번만(job_key), 최대 3개 동시."""
    from ..domain import data
    todo = [r for r in data()["requests"]
            if not STORE.job_done(f"{settings.today}:{r['customer_id']}:{r['vid']}") and not active_run(r["customer_id"], r["vid"])]
    out = []
    with concurrent.futures.ThreadPoolExecutor(3) as ex:
        futs = {ex.submit(start, r["customer_id"], r["vid"], requester, subject_token, r["consents"], "request"): r for r in todo}
        for f in concurrent.futures.as_completed(futs):
            r = futs[f]
            try:
                v = f.result()
                STORE.mark_job(f"{settings.today}:{r['customer_id']}:{r['vid']}", v["run_id"])
                out.append({"customer_id": r["customer_id"], "vid": r["vid"], "run_id": v["run_id"], "status": v["status"]})
            except Exception as e:
                out.append({"customer_id": r["customer_id"], "vid": r["vid"], "error": str(e)[:200]})
    return sorted(out, key=lambda x: x["customer_id"])
