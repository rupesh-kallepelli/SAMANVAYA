"""The hackathon 'definition of done' flow, end to end through the public API."""
from tests.conftest import PNG

CITIZEN = "asha.reddy@samanvaya.demo"
SWD_SUP = "meena.joshi@samanvaya.demo"
ELEC_SUP = "arjun.nair@samanvaya.demo"
SWD_FIELD = "ravi.kumar@samanvaya.demo"
ELEC_FIELD = "imran.khan@samanvaya.demo"
OPS = "farah.ali@samanvaya.demo"

REPORT = "There is heavy waterlogging near my street. The drainage is blocked and the streetlight is not working."


def test_full_lifecycle(client, as_user):
    c = as_user(CITIZEN)
    # 1-4: citizen reports through the assistant, AI extracts, draft returned (nothing created yet)
    conv = client.post("/api/assistant/conversations", json={"language": "en"}, headers=c).json()
    r = client.post(f"/api/assistant/conversations/{conv['id']}/messages", json={"text": REPORT}, headers=c)
    assert r.status_code == 200, r.text
    msg = r.json()["message"]
    draft = msg["payload"]["draft"]
    assert set(draft["categories"]) == {"waterlogging", "drainage", "streetlight"}
    assert draft["priority"] == "high"
    assert draft["location_source"] == "profile" and draft["lat"]
    assert len(draft["planned_work_orders"]) == 2
    assert {p["department_code"] for p in draft["planned_work_orders"]} == {"SWD", "ELEC"}
    assert draft["duplicates"] == []
    tools_called = [t["tool"] for t in msg["payload"]["tool_trace"]]
    assert {"check_existing_incidents", "get_nearby_assets", "search_municipal_knowledge"} <= set(tools_called)
    assert msg["payload"]["provider"] == "demo" and msg["payload"]["live_ai"] is False

    # 5-6: confirm → parent incident + two linked work orders with a dependency
    r = client.post(f"/api/assistant/conversations/{conv['id']}/messages/{msg['id']}/confirm-report", json={}, headers=c)
    assert r.status_code == 200, r.text
    inc_id = r.json()["incident_id"]
    inc = client.get(f"/api/incidents/{inc_id}", headers=as_user(OPS)).json()
    assert inc["status"] == "triaged" and len(inc["work_orders"]) == 2
    swd = next(w for w in inc["work_orders"] if w["department"]["code"] == "SWD")
    elec = next(w for w in inc["work_orders"] if w["department"]["code"] == "ELEC")
    assert elec["depends_on"]["ref"] == swd["ref"]
    # confirming twice is refused
    again = client.post(f"/api/assistant/conversations/{conv['id']}/messages/{msg['id']}/confirm-report", json={}, headers=c)
    assert again.status_code == 409

    # 8: supervisors notified
    notes = client.get("/api/notifications?unread_only=true", headers=as_user(SWD_SUP)).json()
    assert any(swd["ref"] in n["title"] for n in notes["items"])

    # 7-9: supervisors assign their own department's work only
    ravi_id = client.get("/api/auth/me", headers=as_user(SWD_FIELD)).json()["id"]
    imran_id = client.get("/api/auth/me", headers=as_user(ELEC_FIELD)).json()["id"]
    assert client.post(f"/api/work-orders/{elec['id']}/assign", json={"assignee_ids": [ravi_id]}, headers=as_user(SWD_SUP)).status_code in (403, 404)
    assert client.post(f"/api/work-orders/{swd['id']}/assign", json={"assignee_ids": [ravi_id]}, headers=as_user(SWD_SUP)).status_code == 200
    assert client.post(f"/api/work-orders/{elec['id']}/assign", json={"assignee_ids": [imran_id]}, headers=as_user(ELEC_SUP)).status_code == 200

    # 10-12: field workers accept, start, progress, upload evidence, request verification
    for wo, worker in ((swd, SWD_FIELD), (elec, ELEC_FIELD)):
        h = as_user(worker)
        tasks = client.get("/api/work-orders?assigned_to_me=true", headers=h).json()["items"]
        assert any(t["id"] == wo["id"] for t in tasks)
        # verification before evidence is refused
        for action in ("accept", "start"):
            assert client.post(f"/api/work-orders/{wo['id']}/actions/{action}", json={}, headers=h).status_code == 200
        assert client.post(f"/api/work-orders/{wo['id']}/progress", json={"progress_pct": 60, "note": "Halfway"}, headers=h).status_code == 200
        r = client.post(f"/api/work-orders/{wo['id']}/approvals", json={"kind": "completion_verification", "summary": "Done"}, headers=h)
        assert r.status_code == 422  # needs a photo first
        r = client.post(f"/api/work-orders/{wo['id']}/evidence", files={"file": ("after.png", PNG, "image/png")},
                        data={"kind": "after", "caption": "Cleared"}, headers=h)
        assert r.status_code == 200, r.text
        r = client.post(f"/api/work-orders/{wo['id']}/approvals", json={"kind": "completion_verification", "summary": "Work complete"}, headers=h)
        assert r.status_code == 200, r.text

    assert client.get(f"/api/incidents/{inc_id}", headers=c).json()["status"] == "in_progress"

    # 13-15: supervisors verify; the incident resolves only when both are verified
    def verify(sup):
        h = as_user(sup)
        pending = client.get("/api/approvals?status=pending", headers=h).json()["items"]
        appr = next(a for a in pending if a["work_order"]["incident_ref"] == inc["ref"])
        r = client.post(f"/api/approvals/{appr['id']}/decide", json={"approve": True, "note": "Verified"}, headers=h)
        assert r.status_code == 200, r.text

    verify(SWD_SUP)
    assert client.get(f"/api/incidents/{inc_id}", headers=c).json()["status"] == "in_progress"
    verify(ELEC_SUP)
    final = client.get(f"/api/incidents/{inc_id}", headers=c).json()
    assert final["status"] == "resolved"
    assert all(w["status"] == "completed" for w in final["work_orders"])

    # 16: citizen gets one consolidated update; citizen view hides internal events
    notes = client.get("/api/notifications", headers=c).json()["items"]
    assert any("resolved" in n["title"] for n in notes)
    assert all(e["public"] for e in final["timeline"])

    # 17: command centre sees the lifecycle
    ov = client.get("/api/command/overview", headers=as_user(OPS)).json()
    assert ov["kpis"]["total_incidents"] >= 21

    # grounded answer about the incident
    r = client.post(f"/api/assistant/conversations/{conv['id']}/messages",
                    json={"text": f"What is the status of {inc['ref']}?"}, headers=c).json()["message"]
    assert inc["ref"] in r["content"] and "resolved" in r["content"].lower()
    assert any(t["tool"] == "get_incident_timeline" for t in r["payload"]["tool_trace"])

    # rating closes it
    r = client.post(f"/api/incidents/{inc_id}/feedback", json={"rating": 5, "feedback": "Thanks"}, headers=c)
    assert r.status_code == 200 and r.json()["status"] == "closed"


def test_duplicate_suggestion_and_human_merge(client, as_user):
    c = as_user("rahul.verma@example.demo")
    conv = client.post("/api/assistant/conversations", json={}, headers=c).json()
    msg = client.post(f"/api/assistant/conversations/{conv['id']}/messages",
                      json={"text": "Waterlogging near Old Market Bus Stop, the drain is overflowing"}, headers=c).json()["message"]
    dups = msg["payload"]["draft"]["duplicates"]
    assert dups, "seeded open waterlogging incident should be suggested"
    r = client.post(f"/api/assistant/conversations/{conv['id']}/messages/{msg['id']}/confirm-report",
                    json={"duplicate_of": dups[0]["ref"]}, headers=c)
    assert r.status_code == 200 and r.json()["status"] == "merged"
