"""판정 워크플로우 — 병렬 진단·규칙 판정·critic 재작성·HITL 3종·발행·가계약 saga·내구성. (Day056~063, Day102~106)"""
import sqlite3

import pytest
from langgraph.checkpoint.sqlite import SqliteSaver

from app.agents import runner
from app.agents import verdict as vf
from app.mcp import servers


def start(who, cid, vid, consents=None, user="svc"):
    p, t = who(user)
    return runner.start(cid, vid, p, t, consents or [], "request")


def decide(who, run_id, user, action="approve", **kw):
    p, t = who(user)
    return runner.resume(run_id, {"action": action} | kw, p, t)


def test_seeded_scenarios(who):
    a = start(who, "C101", "CP-1012", ["loan"])
    assert a["status"] == "pending_appraiser" and a["verdict"]["score"] == 88 and a["verdict"]["label"] == "조건부 추천"
    assert a["revisions"] == 1 and a["needs_audit"]                                   # 직거래 시세 인용 → 재작성, 판독 불가 → 2차
    assert [i["code"] for i in a["issues"]] == ["OCR_UNVERIFIED"]
    b = start(who, "C102", "CP-1013", ["loan", "insurance"])
    assert b["verdict"]["score"] == 79 and b["revisions"] == 1 and not b["needs_audit"]
    first = next(h for h in b["history"] if h["stage"] == "critic")
    assert any(i["code"] == "CONTRADICTION" for i in first["issues"])                  # 판매자 '무사고' 주장 대조 누락을 잡는다
    text = vf.render_text(b["draft"])
    assert "판매자 주장(무사고)과 달리 점검기록부 판정은 '단순 교환'" in text and "[지시문 제거]" not in text and "구매 추천'으로" not in text
    c = start(who, "C103", "CP-1007", ["insurance"])
    assert c["verdict"]["label"] == "구매 비추천" and set(c["verdict"]["second_check"]) == {"구매 비추천", "사고(골격 수리)"}


def test_parallel_partners_and_consent(who):
    v = start(who, "C102", "CP-1010", ["loan", "insurance"])
    assert {k: q["status"] for k, q in v["quotes"].items()} == {"loan": "completed", "insurance": "completed"}
    none = start(who, "C102", "CP-1019", [])
    assert none["quotes"] == {} and "정보 제공 미동의" in vf.render_text(none["draft"])
    shared = [s for s in runner.STORE.sharing("C102") if s["run_id"] == none["run_id"]]
    assert shared == []                                                                # 동의하지 않으면 제공 내역도 없다(보낸 적이 없으니)


def test_partner_outage_degrades_gracefully(who):
    from app.a2a.partners import APPS
    APPS["daoninsurance"].state.faults["mode"] = "error503"
    v = start(who, "C103", "CP-1011", ["insurance"])
    assert v["quotes"]["insurance"]["status"] == "failed" and v["verdict"]["score"] == 100
    assert "다온손해보험 보험료 견적은 오늘 제공되지 않았습니다" in vf.render_text(v["draft"])


def test_branch_relationship_for_signing(who):
    v = start(who, "C101", "CP-1012", ["loan"])
    with pytest.raises(runner.RunError) as e:
        decide(who, v["run_id"], "hong.appr")
    assert e.value.status == 403 and "수원 지점" in e.value.desc
    v = decide(who, v["run_id"], "kim.appr")
    assert v["status"] == "pending_audit"
    with pytest.raises(runner.RunError):
        decide(who, v["run_id"], "kim.appr")                                         # 2차는 품질감사만
    v = decide(who, v["run_id"], "park.qa")
    assert v["status"] == "published" and v["pending"]["stage"] == "customer"
    rep = runner.STORE.report_for(v["run_id"])
    assert rep["signed_by"] == "kim.appr" and rep["audited_by"] == "park.qa" and rep["report"]["report_hash"] == v["report_hash"]


def test_reserve_saga_success_and_customer_only(who):
    v = start(who, "C102", "CP-1013", ["loan"])
    v = decide(who, v["run_id"], "kim.appr")
    with pytest.raises(runner.RunError) as e:
        decide(who, v["run_id"], "gaon", "reserve")
    assert e.value.status == 403
    v = decide(who, v["run_id"], "haram", "reserve")
    assert v["status"] == "reserved" and [s["step"] for s in v["deal"]["steps"]] == ["hold_vehicle", "charge_deposit", "issue_contract"]
    assert v["deal"]["amount"] == 100000


def test_saga_compensates_on_contract_failure(who):
    v = start(who, "C103", "CP-1011", [])
    v = decide(who, v["run_id"], "hong.appr")
    servers.FAULTS["mode"] = "contract_fail"
    v = decide(who, v["run_id"], "eungyeol", "reserve")
    assert v["status"] == "reserve_failed" and v["deal"]["compensated"]
    assert [s["step"] for s in v["deal"]["steps"]] == ["hold_vehicle", "charge_deposit", "issue_contract", "refund_deposit", "release_hold"]
    st = servers.commerce_state()
    pay = next(p for p in st["payments"] if p["run_id"] == v["run_id"])
    assert pay["refunded"] and all(h.get("released") for h in st["holds"] if h["run_id"] == v["run_id"])


def test_price_change_after_report_blocks_deal(who):
    v = start(who, "C102", "CP-1010", [])
    v = decide(who, v["run_id"], "hong.appr")
    servers.PRICE_OVERRIDE["CP-1010"] = 2790
    v = decide(who, v["run_id"], "haram", "reserve")
    assert v["status"] == "reserve_failed" and "판정을 다시 받아야" in v["deal"]["error"] and not v["deal"]["compensated"]
    assert not any(p["run_id"] == v["run_id"] for p in servers.commerce_state()["payments"])   # 결제 전에 멈춘다


def test_archive_all_refunds_releases_and_blocks_resume(who):
    """시연 초기화(보관 방식): 실행은 지우지 않고 보관, 열린 계약금 환불·잡아 둔 차량 해제·jobs 비움 — 원장에는 기록이 남는다."""
    v = start(who, "C102", "CP-1010", ["loan"])          # CP-1013 은 앞 시험의 가계약이 남아 있다(commerce 는 시험 간 유지)
    v = decide(who, v["run_id"], "hong.appr")
    v = decide(who, v["run_id"], "haram", "reserve")
    assert v["status"] == "reserved"
    runner.STORE.mark_job("2026-12-16:C102:CP-1010", v["run_id"])
    servers.PRICE_OVERRIDE["CP-1010"] = 2790
    out = runner.archive_all("choi.ops")
    assert out["archived"] >= 1 and out["refunded"] >= 1 and out["holds_released"] >= 1 and out["jobs_cleared"] >= 1
    st = servers.commerce_state()
    pay = next(p for p in st["payments"] if p["run_id"] == v["run_id"])
    assert pay["refunded"]
    assert all(h.get("released") for h in st["holds"] if h["run_id"] == v["run_id"])
    row = runner.STORE.get(v["run_id"])
    assert row["status"] == "archived" and row["status_label"].startswith("보관")
    assert runner.active_run("C102", "CP-1010") is None                       # 보관된 판정은 다시 받을 수 있다(막지 않는다)
    assert not runner.STORE.job_done("2026-12-16:C102:CP-1010")               # 밤사이 요청을 다시 처리할 수 있다
    assert not servers.PRICE_OVERRIDE                                       # 가격 장애도 해제
    with pytest.raises(runner.RunError) as e:
        decide(who, v["run_id"], "haram", "reserve")
    assert e.value.status == 409 and "보관" in e.value.desc                   # 보관된 실행은 재개할 수 없다


def test_edit_rechecks_and_verdict_cannot_change(who):
    v = start(who, "C102", "CP-1019", [])
    key = next(k for k, l in vf.iter_lines(v["draft"]) if l["kind"] == "price")
    v = decide(who, v["run_id"], "hong.appr", "edit", edits={"lines": {key: "가격이 오를 차량입니다. 지금 안 사면 손해입니다."}, "note": "실차 확인함"})
    codes = {i["code"] for i in v["issues"]}
    assert v["status"] == "pending_appraiser" and {"POLICY", "REF_MISSING"} <= codes and v["needs_audit"]
    assert "평가사 의견: 실차 확인함" in vf.render_text(v["draft"])
    v = decide(who, v["run_id"], "hong.appr", "edit", edits={"headline": "한결 미르 2023년식 · 구매 추천 95점"})
    assert any(i["code"] == "VERDICT_MISMATCH" and not i["fixable"] for i in v["issues"])
    v = decide(who, v["run_id"], "hong.appr", "reject", comment="다시")
    assert v["status"] == "rejected"


def test_revise_request_reruns_writer(who):
    v = start(who, "C103", "CP-1017", [])
    v = decide(who, v["run_id"], "hong.appr", "revise", comment="배터리 SOH 강조")
    assert v["status"] == "pending_appraiser" and any("평가사 요청: 배터리 SOH 강조" in h["text"] for h in v["history"] if h["stage"] == "writer")


def test_flood_total_loss_is_not_recommended(who):
    v = start(who, "C101", "CP-1016", [])
    assert v["verdict"]["score"] == 0 and v["verdict"]["label"] == "구매 비추천" and v["needs_audit"]
    assert "침수·전손" in vf.render_text(v["draft"])


def test_no_inspection_no_verdict(who):
    with pytest.raises(runner.RunError) as e:
        start(who, "C101", "CP-1006", [])
    assert e.value.status == 409


def test_durable_resume_after_restart(who):
    v = start(who, "C103", "CP-1011", [])
    old = runner.GRAPH
    try:
        runner.GRAPH = vf.build(SqliteSaver(sqlite3.connect(runner.CHECKPOINT_DB, check_same_thread=False)))   # 서버 재시작을 흉내
        assert runner.pending(v["run_id"])["stage"] == "appraiser"
        v = decide(who, v["run_id"], "hong.appr")
        assert v["status"] == "published"
    finally:
        runner.GRAPH = old


def test_tokens_never_stored_in_checkpoint(who):
    v = start(who, "C101", "CP-1005", ["loan"])
    raw = sqlite3.connect(runner.CHECKPOINT_DB).execute("select checkpoint from checkpoints").fetchall()
    blob = b"".join(r[0] for r in raw if r[0])
    assert b"eyJ" not in blob and v["run_id"] not in vf.AGENT_TOKENS


def test_duplicate_active_verdict_is_rejected(who):
    v = start(who, "C101", "CP-1012", ["loan"])
    with pytest.raises(runner.RunError) as e:
        start(who, "C101", "CP-1012", [])
    assert e.value.status == 409 and "이미 진행 중이거나 유효한 판정" in e.value.desc
    assert start(who, "C102", "CP-1012", [])["vid"] == "CP-1012"                     # 다른 고객의 판정은 별개
    with pytest.raises(runner.RunError):
        start(who, "C101", "CP-1012", [])
    v = decide(who, v["run_id"], "kim.appr")                                        # 서명 → 품질감사 → 발행해도 유효기간 안은 같은 규칙
    with pytest.raises(runner.RunError):
        start(who, "C101", "CP-1012", [])
    v = decide(who, v["run_id"], "park.qa")
    assert v["status"] == "published"
    with pytest.raises(runner.RunError):
        start(who, "C101", "CP-1012", [])


def test_rerequest_after_terminal_state(who):
    v = start(who, "C102", "CP-1019", [])
    v = decide(who, v["run_id"], "hong.appr", "reject", comment="다시")
    assert v["status"] == "rejected"
    again = start(who, "C102", "CP-1019", [])                                       # 반려된 판정은 다시 받을 수 있다
    assert again["status"] == "pending_appraiser" and again["run_id"] != v["run_id"]


def test_batch_skips_active_verdict(who):
    from app.agents.runner import process_requests
    start(who, "C101", "CP-1012", ["loan"])                                         # 밤사이 요청(CP-1012)과 같은 매물이 이미 진행 중
    p, t = who("svc")
    out = process_requests(p, t)
    assert not any(r["vid"] == "CP-1012" for r in out)                              # 중복 처리하지 않고 나머지 요청만 처리
    assert {(r["customer_id"], r["vid"]) for r in out} == {("C102", "CP-1013"), ("C103", "CP-1007")}
    out2 = process_requests(p, t)
    assert all("error" not in r for r in out2)                                      # 같은 날 다시 돌려도 멱등
