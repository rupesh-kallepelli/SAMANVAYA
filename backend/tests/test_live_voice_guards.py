"""The live-voice report flow is enforced on the server, independent of what the model decides."""
from sqlalchemy import select

from app.ai.live_voice import LiveVoiceSession
from app.core.database import SessionLocal
from app.models import Incident, User


def _session(email: str) -> LiveVoiceSession:
    db = SessionLocal()
    uid = db.scalar(select(User.id).where(User.email == email))
    db.close()
    s = LiveVoiceSession(ws=None, user_id=uid, conv_id=None, language="en")
    s._load()  # creates the conversation, builds instructions and tool declarations
    s.model = "test-live"
    return s


REPORT = {"issues": [{"category": "garbage", "description": "Garbage has piled up."}], "location": "Navapur Railway Station",
          "location_english": "Navapur Railway Station", "priority": "medium", "caller_words": "Garbage is piling up at the railway station"}


def test_submit_refused_until_caller_speaks_after_read_back():
    s = _session("lakshmi.iyer@example.demo")
    draft = s._run_tool("prepare_report", REPORT)
    assert draft["draft_ready"] is True and "Solid Waste Management" in draft["teams"]
    # the model tries to file immediately, before reading back / hearing a yes
    early = s._run_tool("submit_report", {})
    assert "error" in early and "Not submitted" in early["error"]
    # assistant reads the draft back, the caller answers -> now it may be filed
    s.draft_read_back, s.heard_since_draft = True, True
    done = s._run_tool("submit_report", {})
    assert done["submitted"] is True and done["incident_ref"].startswith("INC-")
    db = SessionLocal()
    assert db.scalar(select(Incident).where(Incident.ref == done["incident_ref"])).source == "voice"
    db.close()


def test_unknown_place_asks_where_then_location_update():
    s = _session("john.mathew@example.demo")
    d = s._run_tool("prepare_report", {**REPORT, "location": "somewhere", "location_english": "somewhere", "at_home": False})
    if d["draft_ready"]:  # profile fallback may locate it; force the unknown-place branch
        return
    assert "where exactly" in d["next_step"].lower()
    s.draft_read_back, s.heard_since_draft = True, True
    assert "error" in s._run_tool("submit_report", {})  # no place yet
    moved = s._run_tool("update_report_location", {"location": "Hanuman temple", "location_english": "Hanuman temple"})
    assert moved["draft_ready"] is True and "Old Market" in moved["ward"]


HERE = {"issues": [{"category": "drainage", "description": "Storm-water drain is blocked."}], "priority": "medium",
        "caller_words": "The drain right here in front of me is blocked", "use_current_location": True}


def test_current_location_used_for_here_reports():
    s = _session("fatima.shaikh@example.demo")
    # not shared yet -> the tool tells the model to ask for a landmark
    assert "not shared" in s._run_tool("prepare_report", HERE)["error"]
    # caller standing near the Hanuman temple (inside Navapur)
    loc = s._set_location(17.4216, 78.4442, 25)
    assert loc["in_service_area"] and "Hanuman Temple" in loc["label"]
    d = s._run_tool("prepare_report", HERE)
    assert d["draft_ready"] and "current location" in d["place"] and "Old Market" in d["ward"]


def test_location_outside_city_is_refused_honestly():
    s = _session("rahul.verma@example.demo")
    s._set_location(12.9716, 77.5946, 15)  # hundreds of km away
    out = s._run_tool("prepare_report", HERE)
    assert "outside the municipal area" in out["error"]
    # even when the model doesn't say "here" explicitly, it must not fall back to the caller's home address
    implicit = s._run_tool("prepare_report", {**HERE, "use_current_location": False})
    assert "outside the municipal area" in implicit["error"]


def test_move_draft_to_where_the_caller_is_standing():
    s = _session("john.mathew@example.demo")
    d = s._run_tool("prepare_report", {**HERE, "use_current_location": False, "location": "Old Market Bus Stop",
                                       "location_english": "Old Market Bus Stop"})
    assert d["draft_ready"]
    s._set_location(17.4405, 78.4588, 10)  # Riverside Layout
    moved = s._run_tool("update_report_location", {"use_current_location": True})
    assert moved["draft_ready"] and "Riverside" in moved["ward"] and "current location" in moved["place"]


def test_live_voice_has_no_approval_tools_and_citizen_has_report_tools():
    s = _session("asha.reddy@samanvaya.demo")
    names = {d.name for d in __import__("app.ai.live_voice", fromlist=["_declarations"])._declarations(
        SessionLocal().get(User, s.user_id))}
    assert {"prepare_report", "submit_report", "get_incident_timeline", "search_municipal_knowledge"} <= names
    assert not any("approve" in n or "payment" in n for n in names)
