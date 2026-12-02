"""Every municipal issue type has an owner, and issues owned by other authorities are coordinated, not dropped."""
from app.core.database import SessionLocal
from app.models.constants import INCIDENT_CATEGORIES
from app.services import routing

EXPECTED = {
    "drainage": "SWD", "waterlogging": "SWD", "streetlight": "ELEC", "fallen_pole": "ELEC", "road_damage": "ROADS",
    "footpath": "ROADS", "tree_fall": "ROADS", "water_supply": "WATER", "water_quality": "WATER", "sewerage": "WATER",
    "open_manhole": "WATER", "garbage": "SWM", "illegal_dumping": "SWM", "burning_waste": "SWM", "public_health": "HEALTH",
    "mosquito": "HEALTH", "stray_animals": "HEALTH", "dead_animal": "HEALTH", "public_toilet": "HEALTH", "noise": "HEALTH",
    "air_pollution": "HEALTH", "park": "PARKS", "encroachment": "TOWN", "illegal_construction": "TOWN",
    "unsafe_building": "TOWN", "street_vendor": "TOWN", "traffic_signal": "TRAFFIC", "power_outage": "POWER", "other": "TOWN",
}


def test_every_category_has_a_responsible_department():
    db = SessionLocal()
    assert set(EXPECTED) == set(INCIDENT_CATEGORIES)
    for cat, code in EXPECTED.items():
        dept = routing.department_for_category(db, cat)
        assert dept is not None and dept.code == code, f"{cat} -> {dept.code if dept else None}, expected {code}"
        assert dept.is_external or cat in routing.CATEGORY_WORK  # external issues are coordination requests
    db.close()


def test_mixed_report_creates_work_orders_and_coordination(client, as_user):
    c = as_user("lakshmi.iyer@example.demo")
    conv = client.post("/api/assistant/conversations", json={"language": "en"}, headers=c).json()
    m = client.post(f"/api/assistant/conversations/{conv['id']}/messages", headers=c, json={
        "text": "At City Hospital the traffic signal is not working, there is a big pothole and stray dogs are chasing people"}).json()["message"]
    d = m["payload"]["draft"]
    assert {"traffic_signal", "road_damage", "stray_animals"} <= set(d["categories"])
    planned = {p["department_code"]: p for p in d["planned_work_orders"]}
    assert planned["TRAFFIC"]["external"] is True and planned["ROADS"]["external"] is False and "HEALTH" in planned
    r = client.post(f"/api/assistant/conversations/{conv['id']}/messages/{m['id']}/confirm-report", json={}, headers=c).json()
    inc = client.get(f"/api/incidents/{r['incident_id']}", headers=as_user("farah.ali@samanvaya.demo")).json()
    # municipal work orders only for municipal departments
    assert {w["department"]["code"] for w in inc["work_orders"]} == {"ROADS", "HEALTH"}
    # the traffic police are tracked on the incident and the citizen is told
    assert "TRAFFIC" in {d["code"] for d in inc["departments"]}
    assert any(e["type"] == "external_request" and "Traffic Police" in e["message"] for e in inc["timeline"])
    ops = client.get("/api/notifications", headers=as_user("farah.ali@samanvaya.demo")).json()["items"]
    assert any("Coordination needed" in n["title"] for n in ops)


def test_new_services_and_documents_available(client, as_user):
    services = {s["key"] for s in client.get("/api/services").json()}
    assert {"birth_certificate", "property_tax", "trade_licence", "building_permission", "pet_licence"} <= services
    h = as_user("asha.reddy@samanvaya.demo")
    for q, title in [("stray dog bite anti-rabies", "Public Health"), ("contaminated water boil", "Water Supply"),
                     ("open burning of garbage", "Solid Waste"), ("traffic signal not working", "Other Authorities")]:
        res = client.post("/api/knowledge/search", json={"query": q}, headers=h).json()["results"]
        assert res and title.split()[0].lower() in res[0]["title"].lower(), (q, [r["title"] for r in res])
