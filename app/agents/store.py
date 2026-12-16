"""실행 원장·판정서 보관함·가계약·제3자 제공 내역·상담 티켓·피드백 저장소(SQLite 파일 또는 PostgreSQL). (Day014 저장소, Day060 내구성, Day085 피드백)

그래프 상태(중간 결과·대기 위치)는 LangGraph 체크포인터가, 사람이 보는 목록(검차 라인·판정서·가계약)은 이 원장이 맡는다.
DATABASE_URL(예: Neon)이 설정되면 PostgreSQL 에, 비어 있거나 연결에 실패하면 SQLite 파일(app.sqlite)에 둔다.
둘 다 서버가 재시작돼도 서명 대기 판정이 그대로 남는다. 테이블·메서드는 같고 방언만 바꾼다(PgStore).
"""
from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time

from ..config import settings

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY, customer_id TEXT, vid TEXT, appraiser TEXT, status TEXT, mode TEXT, requested_by TEXT,
  created_at REAL, updated_at REAL, headline TEXT, verdict TEXT, score INTEGER, revisions INTEGER DEFAULT 0, issues INTEGER DEFAULT 0,
  needs_audit INTEGER DEFAULT 0, report_hash TEXT, ms REAL DEFAULT 0, log TEXT DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS reports (
  report_id TEXT PRIMARY KEY, run_id TEXT, customer_id TEXT, vid TEXT, published_at TEXT, report TEXT, signed_by TEXT, audited_by TEXT
);
CREATE TABLE IF NOT EXISTS deals (
  run_id TEXT PRIMARY KEY, customer_id TEXT, vid TEXT, status TEXT, detail TEXT, ts REAL
);
CREATE TABLE IF NOT EXISTS sharing (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, customer_id TEXT, partner TEXT, provider TEXT, purpose TEXT, fields TEXT,
  status TEXT, ts REAL
);
CREATE TABLE IF NOT EXISTS tickets (
  id INTEGER PRIMARY KEY AUTOINCREMENT, customer_id TEXT, topic TEXT, transcript TEXT, status TEXT, memo TEXT, handled_by TEXT, ts REAL
);
CREATE TABLE IF NOT EXISTS feedback (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, customer_id TEXT, user TEXT, kind TEXT, score REAL, comment TEXT, ts REAL
);
CREATE TABLE IF NOT EXISTS jobs (
  job_key TEXT PRIMARY KEY, run_id TEXT, ts REAL
);
"""
STATUS_LABEL = {"running": "진단 중", "pending_appraiser": "평가사 서명 대기", "pending_audit": "품질감사 대기",
                "published": "판정서 발행", "reserved": "가계약 완료", "reserve_failed": "가계약 실패 · 환불", "declined": "고객 보류",
                "rejected": "반려", "failed": "실패", "archived": "보관 · 시연 초기화"}


class Store:
    backend = "sqlite"

    def __init__(self, path=None):
        self.path = path or settings.state_dir / "app.sqlite"
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        with self.lock:
            self.conn.executescript(SCHEMA)

    def _exec(self, q: str, args=()) -> None:
        with self.lock:
            self.conn.execute(q, args)
            self.conn.commit()

    def _all(self, q: str, args=()) -> list[sqlite3.Row]:
        with self.lock:
            return self.conn.execute(q, args).fetchall()

    # ------------------------------------------------------------------ 실행 원장
    def create(self, run_id: str, customer_id: str, vid: str, appraiser: str, mode: str, requested_by: str) -> None:
        now = time.time()
        self._exec("INSERT INTO runs(run_id, customer_id, vid, appraiser, status, mode, requested_by, created_at, updated_at) "
                   "VALUES(?,?,?,?,?,?,?,?,?)", (run_id, customer_id, vid, appraiser, "running", mode, requested_by, now, now))

    def update(self, run_id: str, **fields) -> None:
        if not fields:
            return
        if "log" in fields:
            fields["log"] = json.dumps(fields["log"], ensure_ascii=False)
        fields["updated_at"] = time.time()
        cols = ", ".join(f"{k}=?" for k in fields)
        self._exec(f"UPDATE runs SET {cols} WHERE run_id=?", (*fields.values(), run_id))

    def append_log(self, run_id: str, entry: dict) -> None:
        row = self.get(run_id)
        if row:
            self.update(run_id, log=row["log"] + [entry | {"ts": time.strftime("%H:%M:%S")}])

    def get(self, run_id: str) -> dict | None:
        r = self._all("SELECT * FROM runs WHERE run_id=?", (run_id,))
        return self._row(r[0]) if r else None

    @staticmethod
    def _row(r) -> dict:
        d = dict(r)
        d["log"] = json.loads(d.get("log") or "[]")
        d["status_label"] = STATUS_LABEL.get(d["status"], d["status"])
        return d

    def list(self, customer_id: str | None = None, appraiser: str | None = None, status: str | None = None, limit: int = 300) -> list[dict]:
        q, args = "SELECT * FROM runs WHERE 1=1", []
        for col, val in (("customer_id", customer_id), ("appraiser", appraiser), ("status", status)):
            if val is not None:
                q += f" AND {col}=?"
                args.append(val)
        q += " ORDER BY created_at DESC LIMIT ?"
        args.append(limit)
        return [self._row(r) for r in self._all(q, args)]

    # ------------------------------------------------------------------ 판정서 보관함(고객이 받는 것)
    def save_report(self, report_id: str, run_id: str, customer_id: str, vid: str, published_at: str, report: dict, signed_by: str,
                    audited_by: str = "") -> None:
        self._exec("INSERT OR REPLACE INTO reports VALUES(?,?,?,?,?,?,?,?)",
                   (report_id, run_id, customer_id, vid, published_at, json.dumps(report, ensure_ascii=False), signed_by, audited_by))

    def reports(self, customer_id: str | None = None) -> list[dict]:
        q, args = ("SELECT * FROM reports WHERE customer_id=? ORDER BY published_at DESC", (customer_id,)) if customer_id else \
            ("SELECT * FROM reports ORDER BY published_at DESC", ())
        return [dict(r) | {"report": json.loads(r["report"])} for r in self._all(q, args)]

    def report_for(self, run_id: str) -> dict | None:
        r = self._all("SELECT * FROM reports WHERE run_id=?", (run_id,))
        return dict(r[0]) | {"report": json.loads(r[0]["report"])} if r else None

    # ------------------------------------------------------------------ 가계약
    def save_deal(self, run_id: str, customer_id: str, vid: str, status: str, detail: dict) -> None:
        self._exec("INSERT OR REPLACE INTO deals VALUES(?,?,?,?,?,?)",
                   (run_id, customer_id, vid, status, json.dumps(detail, ensure_ascii=False), time.time()))

    def deals(self, customer_id: str | None = None) -> list[dict]:
        q, args = ("SELECT * FROM deals WHERE customer_id=? ORDER BY ts DESC", (customer_id,)) if customer_id else \
            ("SELECT * FROM deals ORDER BY ts DESC", ())
        return [dict(r) | {"detail": json.loads(r["detail"])} for r in self._all(q, args)]

    # ------------------------------------------------------------------ 개인정보 제3자 제공 내역
    def add_sharing(self, run_id: str, customer_id: str, partner: str, provider: str, purpose: str, fields: list[str], status: str) -> None:
        self._exec("INSERT INTO sharing(run_id, customer_id, partner, provider, purpose, fields, status, ts) VALUES(?,?,?,?,?,?,?,?)",
                   (run_id, customer_id, partner, provider, purpose, json.dumps(fields, ensure_ascii=False), status, time.time()))

    def sharing(self, customer_id: str | None = None) -> list[dict]:
        q, args = ("SELECT * FROM sharing WHERE customer_id=? ORDER BY ts DESC", (customer_id,)) if customer_id else \
            ("SELECT * FROM sharing ORDER BY ts DESC", ())
        return [dict(r) | {"fields": json.loads(r["fields"])} for r in self._all(q, args)]

    # ------------------------------------------------------------------ 상담 연결 티켓
    def add_ticket(self, customer_id: str, topic: str, transcript: list[dict]) -> int:
        with self.lock:
            cur = self.conn.execute("INSERT INTO tickets(customer_id, topic, transcript, status, memo, handled_by, ts) VALUES(?,?,?,?,?,?,?)",
                                    (customer_id, topic, json.dumps(transcript, ensure_ascii=False), "open", "", "", time.time()))
            self.conn.commit()
            return cur.lastrowid

    def tickets(self, status: str | None = None) -> list[dict]:
        q, args = ("SELECT * FROM tickets WHERE status=? ORDER BY ts DESC", (status,)) if status else ("SELECT * FROM tickets ORDER BY ts DESC", ())
        return [dict(r) | {"transcript": json.loads(r["transcript"])} for r in self._all(q, args)]

    def close_ticket(self, tid: int, memo: str, by: str) -> None:
        self._exec("UPDATE tickets SET status='closed', memo=?, handled_by=? WHERE id=?", (memo[:300], by, tid))

    # ------------------------------------------------------------------ 피드백 (Day085)
    def add_feedback(self, run_id: str, customer_id: str, user: str, kind: str, score: float, comment: str = "") -> None:
        self._exec("INSERT INTO feedback(run_id, customer_id, user, kind, score, comment, ts) VALUES(?,?,?,?,?,?,?)",
                   (run_id, customer_id, user, kind, score, comment[:300], time.time()))

    def feedback(self) -> list[dict]:
        return [dict(r) for r in self._all("SELECT * FROM feedback ORDER BY ts DESC")]

    def feedback_summary(self) -> dict:
        rows = self.feedback()
        thumbs = [r for r in rows if r["kind"] == "thumbs"]
        return {"count": len(thumbs), "positive": round(sum(r["score"] for r in thumbs) / len(thumbs), 3) if thumbs else None,
                "rejects": sum(1 for r in rows if r["kind"] == "reject"), "comments": [r for r in rows if r["comment"]][:10]}

    # ------------------------------------------------------------------ 작업 큐 멱등성
    def job_done(self, key: str) -> str | None:
        r = self._all("SELECT run_id FROM jobs WHERE job_key=?", (key,))
        return r[0]["run_id"] if r else None

    def clear_jobs(self) -> int:
        """밤사이 요청 처리 기록을 비운다(시연 초기화) — 다시 처리할 수 있게. 지운 행 수를 돌려준다."""
        n = len(self._all("SELECT job_key FROM jobs"))
        self._exec("DELETE FROM jobs")
        return n

    def reset(self) -> int:
        """실행 원장을 비운다(데모 초기화) — 지운 행 수를 돌려준다."""
        total = 0
        with self.lock:
            for tbl in ("runs", "reports", "deals", "sharing", "tickets", "feedback", "jobs"):
                total += self.conn.execute(f"DELETE FROM {tbl}").rowcount or 0
            self.conn.commit()
        return total

    def mark_job(self, key: str, run_id: str) -> None:
        self._exec("INSERT OR REPLACE INTO jobs VALUES(?,?,?)", (key, run_id, time.time()))


# ---------------------------------------------------------------------- PostgreSQL(Neon) 백엔드
PG_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY, customer_id TEXT, vid TEXT, appraiser TEXT, status TEXT, mode TEXT, requested_by TEXT,
  created_at DOUBLE PRECISION, updated_at DOUBLE PRECISION, headline TEXT, verdict TEXT, score INTEGER, revisions INTEGER DEFAULT 0,
  issues INTEGER DEFAULT 0, needs_audit INTEGER DEFAULT 0, report_hash TEXT, ms DOUBLE PRECISION DEFAULT 0, log TEXT DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS reports (
  report_id TEXT PRIMARY KEY, run_id TEXT, customer_id TEXT, vid TEXT, published_at TEXT, report TEXT, signed_by TEXT, audited_by TEXT
);
CREATE TABLE IF NOT EXISTS deals (
  run_id TEXT PRIMARY KEY, customer_id TEXT, vid TEXT, status TEXT, detail TEXT, ts DOUBLE PRECISION
);
CREATE TABLE IF NOT EXISTS sharing (
  id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY, run_id TEXT, customer_id TEXT, partner TEXT, provider TEXT, purpose TEXT,
  fields TEXT, status TEXT, ts DOUBLE PRECISION
);
CREATE TABLE IF NOT EXISTS tickets (
  id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY, customer_id TEXT, topic TEXT, transcript TEXT, status TEXT, memo TEXT,
  handled_by TEXT, ts DOUBLE PRECISION
);
CREATE TABLE IF NOT EXISTS feedback (
  id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY, run_id TEXT, customer_id TEXT, "user" TEXT, kind TEXT, score DOUBLE PRECISION,
  comment TEXT, ts DOUBLE PRECISION
);
CREATE TABLE IF NOT EXISTS jobs (
  job_key TEXT PRIMARY KEY, run_id TEXT, ts DOUBLE PRECISION
);
"""


def pg_sql(q: str) -> str:
    """SQLite 방식 자리표시자(?)를 psycopg 방식(%s)으로 바꾼다. 값은 인자로만 넘기므로 문자열 안의 ? 는 없다."""
    return q.replace("?", "%s")


class PgStore(Store):
    """같은 원장을 PostgreSQL(Neon 등)에 두는 백엔드. 테이블·메서드는 Store 와 같고 방언만 바꾼다.

    연결이 끊기면 다음 호출에서 한 번 다시 접속한다. 첫 접속 자체가 실패하면 make_store() 가 SQLite 로 내린다.
    """
    backend = "postgres"

    def __init__(self, dsn: str, connect_timeout: int = 5):
        from psycopg.rows import dict_row
        self._dsn, self._row_factory = dsn, dict_row
        self._connect_timeout = connect_timeout
        self.lock = threading.Lock()
        self.conn = self._connect()
        with self.lock:
            for stmt in PG_SCHEMA.split(";"):
                if stmt.strip():
                    self.conn.execute(stmt)
            self.conn.commit()

    def _connect(self):
        import psycopg
        return psycopg.connect(self._dsn, connect_timeout=self._connect_timeout, row_factory=self._row_factory)

    def _retry(self, fn):
        try:
            return fn()
        except Exception:
            if self.conn.closed:
                self.conn = self._connect()
                return fn()
            self.conn.rollback()        # 실패한 트랜잭션을 남기면 이후 모든 질의가 InFailedSqlTransaction 으로 막힌다
            raise

    def _exec(self, q: str, args=()) -> None:
        def go():
            self.conn.execute(pg_sql(q), args)
            self.conn.commit()
        with self.lock:
            self._retry(go)

    def _all(self, q: str, args=()) -> list:
        with self.lock:
            return self._retry(lambda: self.conn.execute(pg_sql(q), args).fetchall())

    # ------------------------------------------------------------------ 방언이 다른 메서드만 덮어쓴다
    def save_report(self, report_id: str, run_id: str, customer_id: str, vid: str, published_at: str, report: dict, signed_by: str,
                    audited_by: str = "") -> None:
        self._exec("INSERT INTO reports VALUES(%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (report_id) DO UPDATE SET "
                   "run_id=EXCLUDED.run_id, customer_id=EXCLUDED.customer_id, vid=EXCLUDED.vid, published_at=EXCLUDED.published_at, "
                   "report=EXCLUDED.report, signed_by=EXCLUDED.signed_by, audited_by=EXCLUDED.audited_by",
                   (report_id, run_id, customer_id, vid, published_at, json.dumps(report, ensure_ascii=False), signed_by, audited_by))

    def save_deal(self, run_id: str, customer_id: str, vid: str, status: str, detail: dict) -> None:
        self._exec("INSERT INTO deals VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT (run_id) DO UPDATE SET "
                   "customer_id=EXCLUDED.customer_id, vid=EXCLUDED.vid, status=EXCLUDED.status, detail=EXCLUDED.detail, ts=EXCLUDED.ts",
                   (run_id, customer_id, vid, status, json.dumps(detail, ensure_ascii=False), time.time()))

    def add_ticket(self, customer_id: str, topic: str, transcript: list[dict]) -> int:
        def go():
            cur = self.conn.execute("INSERT INTO tickets(customer_id, topic, transcript, status, memo, handled_by, ts) "
                                    "VALUES(%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                                    (customer_id, topic, json.dumps(transcript, ensure_ascii=False), "open", "", "", time.time()))
            row = cur.fetchone()
            self.conn.commit()
            return row["id"]
        with self.lock:
            return self._retry(go)

    def add_feedback(self, run_id: str, customer_id: str, user: str, kind: str, score: float, comment: str = "") -> None:
        # user 는 PostgreSQL 예약어라 인용부호로 감싼다
        self._exec('INSERT INTO feedback(run_id, customer_id, "user", kind, score, comment, ts) VALUES(?,?,?,?,?,?,?)',
                   (run_id, customer_id, user, kind, score, comment[:300], time.time()))

    def mark_job(self, key: str, run_id: str) -> None:
        self._exec("INSERT INTO jobs VALUES(%s,%s,%s) ON CONFLICT (job_key) DO UPDATE SET run_id=EXCLUDED.run_id, ts=EXCLUDED.ts",
                   (key, run_id, time.time()))


def make_store(database_url: str | None = None) -> Store:
    """DATABASE_URL 이 있으면 PostgreSQL, 없거나 첫 연결·스키마 준비가 실패하면 SQLite 파일 원장."""
    url = settings.database_url if database_url is None else database_url
    if url:
        try:
            st = PgStore(url)
            log.info("실행 원장: PostgreSQL(%s)", url.split("@")[-1].split("/")[0] if "@" in url else "postgres")
            return st
        except Exception as e:
            log.warning("PostgreSQL 연결 실패 — SQLite 파일 원장으로 대체합니다: %s", type(e).__name__)
    return Store()
