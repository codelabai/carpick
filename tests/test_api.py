"""리소스 API — 공개 매물·인증 실패·PRM·step-up·고객 흐름·검차 라인 범위·상담·운영·SSE·웹훅. (Day006~016, Day107)"""
import json


def test_public_listing_and_overview(client):
    r = client.get("/listings").json()
    assert len(r["items"]) == 20 and "description" not in r["items"][0]
    d = client.get("/listings/CP-1013").json()
    assert d["inspection_summary"]["exists"] and d["recalls"][0]["recall"] == "RC-2024-031"
    assert client.get("/public/overview").json()["mcp_servers"] == 7


def test_auth_failures_and_prm(client, auth):
    r = client.get("/me")
    assert r.status_code == 401 and "resource_metadata=" in r.headers["www-authenticate"]
    assert client.get("/.well-known/oauth-protected-resource").json()["authorization_servers"]
    r = client.get("/audit", headers=auth("park.qa"))
    assert r.status_code == 403 and 'scope="' in r.headers["www-authenticate"] and "audit:read" in r.headers["www-authenticate"]
    assert client.get("/audit", headers=auth("park.qa", "openid report:read verdict:review audit:approve audit:read")).status_code == 200
    assert client.post("/ops/a2a/fault", json={"partner": "nuricapital", "mode": "slow"}, headers=auth("choi.ops")).status_code == 403


def test_customer_flow_via_api(client, auth):
    h = auth("eungyeol")
    r = client.post("/verdicts", json={"vid": "CP-1011", "consents": ["insurance"]}, headers=h)
    assert r.status_code == 200 and r.json()["status"] == "pending_appraiser"
    rid = r.json()["run_id"]
    assert client.post("/verdicts", json={"vid": "CP-1011"}, headers=auth("hong.appr")).status_code == 403
    d = client.post(f"/runs/{rid}/decision", json={"action": "approve"}, headers=auth("hong.appr"))
    assert d.status_code == 200 and d.json()["status"] == "published"
    reps = client.get("/my/reports", headers=h).json()["reports"]
    assert any(x["run_id"] == rid and x["awaiting"] for x in reps)
    assert all(x["customer_id"] == "C101" for x in client.get("/my/reports", headers=auth("gaon")).json()["reports"])
    sharing = client.get("/my/sharing", headers=h).json()["items"]
    assert sharing[0]["provider"] == "다온손해보험" and "age_band" in sharing[0]["fields"] and "name" not in sharing[0]["fields"]
    r = client.post(f"/runs/{rid}/deal", json={"action": "reserve"}, headers=h)
    assert r.json()["status"] == "reserved"


def test_inspection_line_scoped_by_branch(client, auth):
    client.post("/verdicts", json={"vid": "CP-1012", "consents": []}, headers=auth("gaon"))
    kim = {r["vid"] for r in client.get("/runs", headers=auth("kim.appr")).json()["runs"]}
    hong = {r["vid"] for r in client.get("/runs", headers=auth("hong.appr")).json()["runs"]}
    assert "CP-1012" in kim and "CP-1012" not in hong and not (kim & hong)
    rid = next(r["run_id"] for r in client.get("/runs", headers=auth("kim.appr")).json()["runs"] if r["vid"] == "CP-1012")
    assert client.get(f"/runs/{rid}", headers=auth("hong.appr")).status_code == 404          # 다른 지점 실행은 '없음'
    assert client.get(f"/runs/{rid}/trace", headers=auth("kim.appr")).json()["tree"]
    assert client.get("/runs", headers=auth("gaon")).status_code == 403


def test_counselor_tickets(client, auth):
    client.post("/chat", json={"question": "상담원 연결해 주세요"}, headers=auth("haram"))
    t = client.get("/tickets", headers=auth("lee.cs")).json()["tickets"]
    assert t and t[0]["customer"] == "배하람"
    assert client.post(f"/tickets/{t[0]['id']}/close", json={"memo": "통화 완료"}, headers=auth("lee.cs")).json()["ok"]
    assert client.get("/tickets", headers=auth("kim.appr")).status_code == 403


def test_ops_endpoints(client, auth):
    h = auth("choi.ops")
    o = client.get("/ops/overview", headers=h).json()
    assert set(o["a2a"]) == {"nuricapital", "daoninsurance"}
    a = client.get("/ops/a2a", headers=h).json()["partners"]
    assert a["nuricapital"]["card"]["provider"] == "누리캐피탈" and a["daoninsurance"]["trust"]["consent"] == "insurance"
    g = client.get("/ops/gateway", headers=h).json()
    assert len(g["registry"]) == 22 and all(x["status"] == "trusted" for x in g["attestation"].values())
    kg = client.post("/ops/kg", json={"question": "리콜 미조치 매물 알려줘"}, headers=h).json()
    assert len(kg["results"][0]["rows"]) == 4 and kg["dot"].startswith("digraph")
    lk = client.get("/ops/lake", headers=h).json()
    assert lk["max_class"] == "internal" and not any(d["class"] == "restricted" for d in lk["documents"])
    admin = auth("choi.ops", "openid report:read ops:read run:create lake:read ops:admin")
    assert client.post("/ops/commerce/fault", json={"mode": "price_change", "vid": "CP-1005"}, headers=admin).json()["price_override"] == {"CP-1005": 1180}
    client.post("/ops/commerce/fault", json={"mode": "none"}, headers=admin)


def test_demo_reset(client, auth):
    """데모 초기화(보관 방식): 진행 중 판정을 보관하고 환불한 뒤 밤사이 요청을 다시 처리한다 — 운영자 step-up(ops:admin) 필요."""
    gaon = auth("gaon", "openid run:create report:read consult:write")
    assert client.post("/runs", json={"customer_id": "C101", "vid": "CP-1005"}, headers=gaon).status_code == 200
    plain = auth("choi.ops")  # ops:admin 없음 — step-up 전
    assert client.post("/ops/demo/reset", headers=plain).status_code == 403
    admin = auth("choi.ops", "openid report:read ops:read run:create lake:read ops:admin")
    r = client.post("/ops/demo/reset", headers=admin)
    assert r.status_code == 200 and len(r.json()["jobs"]) == 3
    assert r.json()["archived"]["archived"] >= 1  # 지우지 않고 보관
    mine = client.get("/my/runs", headers=gaon).json()["runs"]
    assert [x["vid"] for x in mine] == ["CP-1012"]  # 고객 화면에는 다시 처리된 밤사이 요청 판정만 보인다(보관분은 숨김)
    r2 = client.post("/runs", json={"customer_id": "C101", "vid": "CP-1005"}, headers=gaon)
    assert r2.status_code == 200  # 보관된 뒤에는 같은 매물도 다시 판정을 받을 수 있다
    assert client.post("/ops/a2a/fault", json={"partner": "daoninsurance", "mode": "slow"}, headers=admin).json()["faults"]["mode"] == "slow"


def test_sse_stream(client, auth):
    with client.stream("POST", "/verdicts/stream", json={"vid": "CP-1005", "consents": ["loan"]}, headers=auth("gaon")) as r:
        events = [json.loads(line[6:]) for line in r.iter_lines() if line.startswith("data: ")]
    nodes = [e["node"] for e in events if e["event"] == "node"]
    assert {"plan", "inspector", "historian", "appraiser", "partner", "judge", "writer", "critic"} <= set(nodes)
    assert events[-1]["event"] == "done" and events[-1]["verdict"] == "구매 추천"


def test_webhook_signature(client):
    body = json.dumps({"id": "t9", "status": {"state": "completed"}, "artifacts": []}).encode()
    assert client.post("/a2a/webhook", content=body, headers={"X-A2A-Signature": "0" * 64, "X-A2A-Partner": "nuricapital"}).status_code == 401
