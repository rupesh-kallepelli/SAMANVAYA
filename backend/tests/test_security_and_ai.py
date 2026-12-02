from app.ai import tools as toolkit
from app.ai.provider import DemoProvider
from app.core.database import SessionLocal
from app.models import AIToolLog, User
from sqlalchemy import select


def test_requires_auth(client):
    assert client.get("/api/incidents").status_code == 401
    assert client.get("/api/incidents", headers={"Authorization": "Bearer nonsense"}).status_code == 401


def test_password_login(client):
    assert client.post("/api/auth/login", json={"email": "asha.reddy@samanvaya.demo", "password": "wrong"}).status_code == 401
    r = client.post("/api/auth/login", json={"email": "asha.reddy@samanvaya.demo", "password": "demo1234"})
    assert r.status_code == 200 and r.json()["user"]["role"] == "citizen"


def test_citizen_scope(client, as_user):
    c = as_user("asha.reddy@samanvaya.demo")
    items = client.get("/api/incidents", headers=c).json()["items"]
    me = client.get("/api/auth/me", headers=c).json()
    for i in items:
        full = client.get(f"/api/incidents/{i['id']}", headers=c).json()
        assert full["reporter"]["name"] == me["name"]
    others = client.get("/api/incidents", headers=as_user("farah.ali@samanvaya.demo")).json()["items"]
    foreign = next(i for i in others if i["id"] not in {x["id"] for x in items})
    assert client.get(f"/api/incidents/{foreign['id']}", headers=c).status_code == 404
    assert client.get("/api/command/overview", headers=c).status_code == 403
    assert client.get("/api/admin/audit-logs", headers=c).status_code == 403


def test_department_isolation(client, as_user):
    h = as_user("arjun.nair@samanvaya.demo")  # ELEC supervisor
    wos = client.get("/api/work-orders", headers=h).json()["items"]
    assert wos and all(w["department"]["code"] == "ELEC" for w in wos)
    assert client.get("/api/departments/1/dashboard", headers=h).status_code == 403


def test_upload_rejects_non_images(client, as_user):
    h = as_user("asha.reddy@samanvaya.demo")
    r = client.post("/api/assistant/uploads", files={"file": ("x.png", b"<script>alert(1)</script>", "image/png")}, headers=h)
    assert r.status_code == 415


def test_ai_tools_cannot_bypass_permissions():
    db = SessionLocal()
    citizen = db.scalar(select(User).where(User.email == "asha.reddy@samanvaya.demo"))
    ctx = toolkit.ToolContext(db=db, user=citizen, provider="test")
    # role-gated tool
    out = toolkit.execute(ctx, "assign_work_order", {"work_order_ref": "WO-2026-00001", "assignee_ids": [1]})
    assert "error" in out
    # chat mode cannot create records directly
    out = toolkit.execute(ctx, "create_work_order", {"incident_ref": "INC-2026-00001", "department_code": "SWD",
                                                      "category": "drainage", "title": "x x x"})
    assert "error" in out
    # unknown tool and invalid args are rejected and logged
    assert "error" in toolkit.execute(ctx, "run_sql", {"q": "drop table users"})
    assert "error" in toolkit.execute(ctx, "get_incident_timeline", {"incident_ref": "'; drop table"})
    # cannot read someone else's incident
    out = toolkit.execute(ctx, "get_incident_timeline", {"incident_ref": "INC-2026-00002"})
    assert "error" in out
    db.commit()
    statuses = [l.status for l in db.scalars(select(AIToolLog).where(AIToolLog.provider == "test"))]
    assert statuses.count("denied") >= 2 and "invalid" in statuses
    # no approval tool exists at all
    assert not any("approve" in n and n != "request_approval" for n in toolkit.TOOLS)
    db.close()


def test_staff_write_actions_need_confirmation(client, as_user):
    h = as_user("ravi.kumar@samanvaya.demo")
    wos = client.get("/api/work-orders?assigned_to_me=true&status=assigned", headers=h).json()["items"]
    if not wos:
        return
    conv = client.post("/api/assistant/conversations", json={}, headers=h).json()
    msg = client.post(f"/api/assistant/conversations/{conv['id']}/messages",
                      json={"text": f"Please accept {wos[0]['ref']}"}, headers=h).json()["message"]
    actions = msg["payload"]["pending_actions"]
    assert actions and actions[0]["status"] == "pending"
    assert client.get(f"/api/work-orders/{wos[0]['id']}", headers=h).json()["status"] == "assigned"
    r = client.post(f"/api/assistant/conversations/{conv['id']}/messages/{msg['id']}/actions/{actions[0]['id']}",
                    json={"approve": True}, headers=h)
    assert r.status_code == 200 and r.json()["status"] == "done"
    assert client.get(f"/api/work-orders/{wos[0]['id']}", headers=h).json()["status"] == "accepted"


def test_knowledge_grounding_and_visibility(client, as_user):
    c = as_user("asha.reddy@samanvaya.demo")
    res = client.post("/api/knowledge/search", json={"query": "streetlight repair time"}, headers=c).json()["results"]
    assert res and all(r["visibility"] == "public" for r in res)
    staff = client.post("/api/knowledge/search", json={"query": "manhole gas testing harness"},
                        headers=as_user("ravi.kumar@samanvaya.demo")).json()["results"]
    assert any(r["visibility"] == "staff" for r in staff)
    conv = client.post("/api/assistant/conversations", json={}, headers=c).json()
    m = client.post(f"/api/assistant/conversations/{conv['id']}/messages",
                    json={"text": "How long does it take to repair a streetlight?"}, headers=c).json()["message"]
    assert m["payload"]["sources"] and "48 hours" in m["content"]


def test_demo_extraction_multilingual():
    p = DemoProvider()
    a = p.analyze("मेरी गली में जलभराव है और स्ट्रीट लाइट खराब है", "auto", {"role": "citizen"})
    assert a.language == "hi" and {"waterlogging", "streetlight"} <= {i.category for i in a.issues}
    b = p.analyze("Live wire sparking in water near Old Market", "en", {"role": "citizen"})
    assert b.priority == "critical"


def test_simulated_sensor(client, as_user):
    r = client.post("/api/simulation/sensor-event", json={"asset_code": "SEN-WL-0301", "value": 40},
                    headers=as_user("farah.ali@samanvaya.demo"))
    assert r.status_code == 200 and r.json()["simulated"] is True
    assert client.post("/api/simulation/sensor-event", json={}, headers=as_user("asha.reddy@samanvaya.demo")).status_code == 403


def test_audit_trail(client, as_user):
    logs = client.get("/api/admin/audit-logs?limit=500", headers=as_user("vikram.rao@samanvaya.demo")).json()
    actions = {l["action"] for l in logs["items"]}
    assert {"incident.create", "work_order.assign", "approval.approved"} <= actions
    ai = client.get("/api/admin/ai-tool-logs", headers=as_user("sysadmin@samanvaya.demo")).json()
    assert ai["total"] > 0
