"""Voice-call behaviour (spoken replies, yes/no confirmation) and multilingual support."""
from app.i18n import CODES, assistant_strings, detect_script_language


def _say(client, h, conv_id, text, call=True):
    r = client.post(f"/api/assistant/conversations/{conv_id}/messages", json={"text": text, "voice_call": call}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()["message"]


def test_voice_call_report_confirmed_by_saying_yes(client, as_user):
    h = as_user("lakshmi.iyer@example.demo")
    conv = client.post("/api/assistant/conversations", json={"language": "en"}, headers=h).json()
    m = _say(client, h, conv["id"], "There is a big pothole near the water tank in Hilltop Extension, it is dangerous")
    assert m["payload"]["draft"]["status"] == "pending"
    assert "Shall I submit" in m["payload"]["speech"] and "**" not in m["payload"]["speech"]
    m2 = _say(client, h, conv["id"], "yes please")
    assert m2["payload"].get("incident_ref", "").startswith("INC-")
    assert m2["payload"]["speech"]
    inc = client.get(f"/api/incidents/{m2['payload']['incident_id']}", headers=h).json()
    assert inc["source"] == "voice"


def test_voice_call_no_cancels_in_hindi(client, as_user):
    h = as_user("gurpreet.singh@example.demo")
    conv = client.post("/api/assistant/conversations", json={"language": "hi"}, headers=h).json()
    m = _say(client, h, conv["id"], "हिलटॉप एक्सटेंशन में कचरा जमा है, garbage near water tank")
    assert m["payload"]["draft"]["status"] == "pending"
    m2 = _say(client, h, conv["id"], "नहीं")
    assert m2["content"] == assistant_strings()["hi"]["voice_cancelled"]
    full = client.get(f"/api/assistant/conversations/{conv['id']}", headers=h).json()
    assert full["messages"][1]["payload"]["draft"]["status"] == "cancelled"


def test_agent_asks_where_then_uses_the_answer(client, as_user):
    r = client.post("/api/auth/register", json={"full_name": "New Resident", "email": "new.resident@example.demo",
                                                "password": "longpassword"})
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}  # no address on file
    conv = client.post("/api/assistant/conversations", json={"language": "en"}, headers=h).json()
    m = _say(client, h, conv["id"], "A tree has fallen and is blocking the road", call=False)
    assert m["payload"]["draft"]["lat"] is None and "Where" in m["content"]  # the assistant asks
    m2 = _say(client, h, conv["id"], "Hanuman temple", call=False)  # a bare answer
    assert m2["payload"]["draft"]["location_source"] == "landmark"
    assert m2["payload"]["revised"] is True and "Old Market" in m2["payload"]["draft"]["ward"]
    # correction while a located draft is pending
    m3 = _say(client, h, conv["id"], "no, it is near the City Hospital", call=False)
    d3 = m3["payload"]["draft"]
    assert d3["status"] == "pending" and "Station Road" in d3["ward"]
    full = client.get(f"/api/assistant/conversations/{conv['id']}", headers=h).json()
    assert any((x["payload"].get("draft") or {}).get("status") == "superseded" for x in full["messages"])


def test_assistant_speaks_first_when_work_starts(client, as_user):
    c = as_user("fatima.shaikh@example.demo")
    conv = client.post("/api/assistant/conversations", json={"language": "en"}, headers=c).json()
    m = _say(client, c, conv["id"], "Garbage is piling up at Government Girls School", call=False)
    r = client.post(f"/api/assistant/conversations/{conv['id']}/messages/{m['id']}/confirm-report", json={}, headers=c).json()
    sup, field = as_user("kavita.menon@samanvaya.demo"), as_user("ramesh.gowda@samanvaya.demo")
    wo = client.get(f"/api/incidents/{r['incident_id']}", headers=sup).json()["work_orders"][0]
    worker_id = client.get("/api/auth/me", headers=field).json()["id"]
    assert client.post(f"/api/work-orders/{wo['id']}/assign", json={"assignee_ids": [worker_id]}, headers=sup).status_code == 200
    assert client.post(f"/api/work-orders/{wo['id']}/actions/start", json={}, headers=field).status_code == 200
    msgs = client.get(f"/api/assistant/conversations/{conv['id']}", headers=c).json()["messages"]
    last = msgs[-1]
    assert last["role"] == "assistant" and last["payload"]["proactive"] is True
    assert r["incident_ref"] in last["content"] and last["payload"]["speech"]


def test_field_employee_gets_their_assigned_work_not_a_complaint_form(client, as_user):
    h = as_user("suresh.babu@samanvaya.demo")
    mine = client.get("/api/work-orders?assigned_to_me=true&open_only=true", headers=h).json()["items"]
    conv = client.post("/api/assistant/conversations", json={"language": "en"}, headers=h).json()
    for question in ("What are my complaints?", "show my assigned drainage tasks"):
        m = _say(client, h, conv["id"], question, call=False)
        assert "draft" not in m["payload"], f"'{question}' must not open a citizen report"
        assert any(t["tool"] == "list_my_work" for t in m["payload"]["tool_trace"])
        for w in mine:
            assert w["ref"] in m["content"]
    # a supervisor sees the department queue
    sup = as_user("meena.joshi@samanvaya.demo")
    conv2 = client.post("/api/assistant/conversations", json={}, headers=sup).json()
    m = _say(client, sup, conv2["id"], "What is pending in my work queue?", call=False)
    assert "Storm Water Drainage department" in m["content"]


def test_all_scheduled_languages_available(client):
    langs = client.get("/api/languages").json()
    assert len(langs) == 23 and {"as", "mni", "sat", "ks", "doi", "kok"} <= {l["code"] for l in langs}
    strings = assistant_strings()
    for code in CODES:
        assert set(strings[code]) == set(strings["en"]), f"{code} missing assistant strings"


def test_script_detection_respects_shared_scripts():
    assert detect_script_language("माझ्या गल्लीत पाणी साचले आहे", "mr") == "mr"
    assert detect_script_language("আমার রাস্তায় জল জমেছে", "as") == "as"
    assert detect_script_language("ମୋ ରାସ୍ତାରେ ପାଣି ଜମିଛି", "en") == "or"
    assert detect_script_language("എന്റെ തെരുവിൽ വെള്ളം", "en") == "ml"
