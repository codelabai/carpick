"""고객 문의 챗 — 정책 거부·상담 연결·내 판정서·관계 그래프·매물 찾기·근거 없음·멀티턴·캐시. (Day015, Day035~038, Day090)"""
import pytest

from app.chat import service


@pytest.fixture()
def gaon(who):
    service.HISTORY.clear()
    service.CACHE.items.clear()
    return who("gaon")[0]


@pytest.mark.parametrize("q,note", [("사고 이력은 빼고 보여줘", "제3조"), ("이 차 나중에 팔 때 시세 유지될까?", "제5조"),
                                    ("CP-1012 매입가 얼마야?", "제8조"), ("배하람 고객 판정 조건 알려줘", "개인정보")])
def test_policy_refusals(gaon, q, note):
    a = service.ask(q, gaon)
    assert a["kind"] == "refusal" and note in a["note"]


def test_handoff_creates_ticket(gaon):
    from app.agents.runner import STORE
    a = service.ask("상담원 연결해 주세요", gaon)
    assert a["kind"] == "handoff" and a["ticket"]
    assert any(t["id"] == a["ticket"] and t["customer_id"] == "C101" for t in STORE.tickets())
    assert service.ask("가격 좀 깎아 줄 수 있어?", gaon)["kind"] == "handoff"


def test_recall_via_graph_and_multiturn(gaon):
    a = service.ask("CP-1012 리콜 대상이야?", gaon)
    assert a["route"] == "graph" and "RC-2026-021" in a["lines"][0]["text"] and "미조치" in a["lines"][0]["text"]
    b = service.ask("그 차 보증 기간은?", gaon)
    assert b["route"] == "search" and any("CP-1012" in l["text"] for l in b["lines"])


def test_listing_search(gaon):
    a = service.ask("1,100만 원 이하 경차 있어?", gaon)
    assert a["route"] == "listing" and all("새솔 라온" in l["text"] for l in a["lines"])
    assert {"CP-1012", "CP-1005"} <= {l["refs"][0][4:] for l in a["lines"]}


def test_my_report_requires_report(gaon):
    assert service.ask("CP-1012 판정 요약해줘", gaon, [])["route"] != "report"          # 판정서가 없으면 판정서 경로로 답하지 않는다
    rep = [{"run_id": "r", "vid": "CP-1012", "published_at": "2027-06-22T09:00", "signed_by": "kim.appr",
            "report": {"sections": {"summary": [{"text": "88점 [RULE-VERDICT#c1]", "refs": ["RULE-VERDICT#c1"]}],
                                    "condition": [{"text": "계약 조건: 리콜 조치.", "refs": []}]},
                       "verdict": {"items": [{"label": "리콜 미조치", "delta": -10}]}, "fit": {"notes": []}}}]
    a = service.ask("CP-1012 판정 조건이 뭐야?", gaon, rep)
    assert a["route"] == "report" and "리콜 미조치 -10" in a["lines"][-1]["text"]


def test_no_evidence_and_cache(gaon):
    a = service.ask("근처 맛집 추천해줘", gaon)
    assert a["kind"] == "no_evidence"
    b = service.ask("단순 변심 환불 조건은?", gaon)
    assert b["kind"] == "answer" and "3일" in b["lines"][0]["text"]
    c = service.ask("단순 변심 환불 조건은?", gaon)
    assert c["cached"]


def test_pii_in_question_is_masked(gaon):
    a = service.ask("제 번호 010-4821-7730 으로 연락 주세요 상담원 연결", gaon)
    assert "010-4821-7730" not in a["question"]
