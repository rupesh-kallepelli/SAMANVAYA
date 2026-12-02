"""Seed FICTIONAL demo data: roles, departments, people, assets, knowledge, history and the waterlogging scenario.

Run:  python -m app.seed          (drops nothing; refuses if data exists)
      python -m app.seed --reset  (deletes the SQLite file / truncates and re-seeds)
Everything created here is fictional and flagged is_demo_data / is_demo / is_simulated where applicable.
"""
import hashlib
import random
import struct
import sys
import zlib
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select, text

from app.core.config import BACKEND_DIR, get_settings
from app.core.database import Base, SessionLocal, engine, utcnow
from app.core.permissions import PERMISSIONS, ROLE_PERMISSIONS
from app.core.security import hash_password
from app.demo_city import PLACES, WARDS
from app.models import (
    Approval, ApprovalRule, Asset, Contractor, Department, EscalationPolicy, Evidence, Incident, Integration,
    KnowledgeDocument, Notification, Permission, Profile, Role, SensorEvent, ServiceConfig, ServiceRequest,
    TimelineEvent, User, WorkOrder,
)
from app.models.constants import ROLES
from app.services import incidents as incident_svc
from app.services import knowledge as knowledge_svc
from app.services import work_orders as wo_svc
from app.services.common import make_ref

rng = random.Random(2026)
PASSWORD = "demo1234"
REPO = BACKEND_DIR.parent


# ------------------------------------------------------------------------------------ tiny PNG writer
def make_png(width: int, height: int, scene: str) -> bytes:
    """Generates a simple illustrative placeholder photo (no text) so evidence records have real files."""
    rows = []
    for y in range(height):
        row = bytearray([0])
        for x in range(width):
            if scene == "drain_after":
                if y < height * 0.45:
                    c = (196, 220, 232)
                elif abs(y - height * 0.7) < height * 0.06:
                    c = (110, 150, 170) if (x // 6) % 2 else (90, 130, 150)
                else:
                    c = (150, 140, 120)
            elif scene == "drain_before":
                if y < height * 0.4:
                    c = (170, 180, 185)
                else:
                    c = (120, 110, 80) if (x + y) % 9 else (95, 85, 60)
            elif scene == "light_after":
                dx, dy = x - width * 0.5, y - height * 0.25
                glow = max(0, 255 - int((dx * dx + dy * dy) ** 0.5 * 3))
                base = (40, 48, 70) if y < height * 0.75 else (70, 70, 70)
                c = tuple(min(255, b + glow) for b in base)
                if abs(x - width * 0.5) < 3 and y > height * 0.25:
                    c = (60, 60, 60)
            else:
                c = (220, 232, 217)
            row += bytes(c)
        rows.append(bytes(row))
    raw = b"".join(rows)

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def store_png(scene: str) -> tuple[str, bytes]:
    data = make_png(240, 160, scene)
    s = get_settings()
    s.upload_dir.mkdir(parents=True, exist_ok=True)
    name = f"seed-{hashlib.sha256(data).hexdigest()[:16]}-{rng.randint(0, 1_000_000)}.png"
    (s.upload_dir / name).write_bytes(data)
    return name, data


def write_demo_assets() -> None:
    out = REPO / "docs" / "demo-assets"
    out.mkdir(parents=True, exist_ok=True)
    for scene, name in [("drain_before", "drain-before.png"), ("drain_after", "drain-after-cleared.png"),
                        ("light_after", "streetlight-repaired.png")]:
        (out / name).write_bytes(make_png(480, 320, scene))


# ------------------------------------------------------------------------------------ reference data
DEPARTMENTS = [
    ("SWD", "Storm Water Drainage", "Drains, culverts, waterlogging response and pump stations.", "drainage,waterlogging", "#2F6F8F", "040-0000-1001"),
    ("ELEC", "Electrical & Street Lighting", "Streetlights, poles, feeder pillars and public lighting.", "streetlight,fallen_pole", "#C9A227", "040-0000-1002"),
    ("ROADS", "Roads & Engineering", "Roads, potholes, footpaths, markings and roadside trees.", "road_damage,footpath,tree_fall", "#7A5C3E", "040-0000-1003"),
    ("WATER", "Water Supply & Sewerage", "Drinking water supply and quality, leaks, sewers and manholes.", "water_supply,water_quality,sewerage,open_manhole", "#3D7EA6", "040-0000-1004"),
    ("SWM", "Solid Waste Management", "Garbage collection, sweeping, illegal dumping and open burning of waste.", "garbage,illegal_dumping,burning_waste", "#5E8C4A", "040-0000-1005"),
    ("HEALTH", "Public Health & Sanitation", "Vector control, stray animals, dead animals, public toilets, noise and air nuisance; registrar of births and deaths.",
     "public_health,mosquito,stray_animals,dead_animal,public_toilet,noise,air_pollution", "#B5544B", "040-0000-1006"),
    ("PARKS", "Parks & Gardens", "Parks, playgrounds, open spaces and avenue greenery.", "park", "#4A8C5C", "040-0000-1008"),
    ("TOWN", "Town Planning & Enforcement", "Building permissions, unauthorised construction, dangerous buildings, encroachments and vending zones.",
     "encroachment,illegal_construction,unsafe_building,street_vendor,other", "#6B5B8C", "040-0000-1007"),
    ("REVENUE", "Revenue & Licensing", "Property tax, trade licences and fees (service requests, not field complaints).", "", "#8C6B3E", "040-0000-1009"),
]
EXTERNAL = [
    ("POWER", "State Power Distribution Co. (external, simulated)", "Electricity supply network and transformers - external authority.", "power_outage", "#8A8A8A"),
    ("TRAFFIC", "City Traffic Police (external, simulated)", "Traffic signals, diversions and parking enforcement - external authority.", "traffic_signal", "#8A8A8A"),
    ("SDRF", "State Disaster Response Force (external, simulated)", "Flood rescue and structural collapse response - external authority.", "", "#8A8A8A"),
]
NEW_STAFF = [  # added by sync for departments created after the first seed
    ("lata.pillai@samanvaya.demo", "Lata Pillai", "dept_supervisor", "PARKS", "Horticulture Officer, Parks & Gardens"),
    ("babu.rao@samanvaya.demo", "Babu Rao", "field_employee", "PARKS", "Gardener / Park Maintenance"),
    ("nisha.kapoor@samanvaya.demo", "Nisha Kapoor", "dept_supervisor", "REVENUE", "Revenue Officer"),
    ("salim.qureshi@samanvaya.demo", "Salim Qureshi", "field_employee", "HEALTH", "Animal Control Team"),
]
SERVICES = [
    # key, name, description, dept, sla_days, fields
    ("water_connection", "New water connection", "Apply for a domestic water connection.", "WATER", 15,
     [("address", "Property address", True), ("property_id", "Property tax ID", True), ("notes", "Notes", False)]),
    ("sewer_connection", "New sewer connection", "Connect your property to the municipal sewer line.", "WATER", 15,
     [("address", "Property address", True), ("property_id", "Property tax ID", True)]),
    ("bulk_waste_pickup", "Bulk waste pickup", "Schedule collection of furniture or garden waste.", "SWM", 3,
     [("address", "Pickup address", True), ("items", "What needs to be collected", True)]),
    ("tree_trimming", "Tree trimming request", "Request trimming of trees touching wires or blocking light.", "ROADS", 10,
     [("location", "Location / landmark", True), ("details", "Details", False)]),
    ("fogging", "Mosquito fogging request", "Request fogging in your lane.", "HEALTH", 5, [("location", "Lane / landmark", True)]),
    ("birth_certificate", "Birth certificate copy", "Request a certified copy of a registered birth.", "HEALTH", 7,
     [("name", "Name on the certificate", True), ("date", "Date of birth", True), ("place", "Hospital / place of birth", True)]),
    ("death_certificate", "Death certificate copy", "Request a certified copy of a registered death.", "HEALTH", 7,
     [("name", "Name of the deceased", True), ("date", "Date of death", True), ("relation", "Your relation", True)]),
    ("property_tax", "Property tax assessment / correction", "New assessment, name transfer or correction of property tax details.", "REVENUE", 21,
     [("property_id", "Property tax ID (if any)", False), ("address", "Property address", True), ("request", "What do you need?", True)]),
    ("trade_licence", "Trade licence", "Apply for or renew a trade licence for a shop or business.", "REVENUE", 15,
     [("business", "Business name and type", True), ("address", "Business address", True)]),
    ("building_permission", "Building permission enquiry", "Start a building permission application or check its status.", "TOWN", 30,
     [("address", "Plot address", True), ("details", "Type of construction", True)]),
    ("pet_licence", "Pet dog licence", "Register a pet dog with vaccination details.", "HEALTH", 7,
     [("owner", "Owner name and address", True), ("vaccination", "Anti-rabies vaccination date", True)]),
]


def _read_knowledge_file(path):
    raw = path.read_text(encoding="utf-8")
    meta, body = {}, raw
    if raw.startswith("---"):
        head, body = raw[3:].split("---", 1)
        for line in head.strip().splitlines():
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
    return meta, body.strip()


def sync_reference_data(db) -> list[str]:
    """Idempotently bring departments, responsibilities, staff, services and knowledge documents up to date.
    Safe on an existing database: it only adds or updates reference data, never deletes user records."""
    changes: list[str] = []
    depts = {d.code: d for d in db.scalars(select(Department))}
    for code, name, desc, resp, color, phone in DEPARTMENTS:
        d = depts.get(code)
        if not d:
            d = Department(code=code, name=name, description=desc, responsibilities=resp, color=color,
                           contact_phone=phone + " (fictional)", contact_email=f"{code.lower()}@navapur.demo")
            db.add(d)
            depts[code] = d
            changes.append(f"department {code} added")
        elif (d.responsibilities, d.name, d.description) != (resp, name, desc):
            d.responsibilities, d.name, d.description = resp, name, desc
            changes.append(f"department {code} updated")
    for code, name, desc, resp, color in EXTERNAL:
        d = depts.get(code)
        if not d:
            d = Department(code=code, name=name, description=desc, responsibilities=resp, color=color, is_external=True,
                           is_simulated=True, contact_phone="(simulated)", contact_email=f"{code.lower()}@external.demo")
            db.add(d)
            depts[code] = d
            changes.append(f"external {code} added")
        elif d.responsibilities != resp or d.description != desc:
            d.responsibilities, d.description = resp, desc
            changes.append(f"external {code} updated")
    db.flush()
    roles = {r.key: r for r in db.scalars(select(Role))}
    pw = None
    for email, name, role, dept, title in NEW_STAFF:
        if db.scalar(select(User).where(User.email == email)):
            continue
        pw = pw or hash_password(PASSWORD)
        u = User(email=email, password_hash=pw, role_id=roles[role].id, department_id=depts[dept].id)
        db.add(u)
        db.flush()
        db.add(Profile(user_id=u.id, full_name=name, title=title, phone=f"9{rng.randint(100000000, 999999999)} (fictional)"))
        changes.append(f"staff {email} added")
    for key, name, desc, dept, sla, fields in SERVICES:
        cfg = db.scalar(select(ServiceConfig).where(ServiceConfig.key == key))
        flist = [{"key": k, "label": lbl, "required": req} for k, lbl, req in fields]
        if not cfg:
            db.add(ServiceConfig(key=key, name=name, description=desc, department_id=depts[dept].id, sla_days=sla, fields=flist))
            changes.append(f"service {key} added")
        elif cfg.department_id != depts[dept].id:
            cfg.department_id = depts[dept].id
            changes.append(f"service {key} re-routed")
    admin_id = db.scalar(select(User.id).where(User.email == "sysadmin@samanvaya.demo"))
    for path in sorted((REPO / "database" / "knowledge").glob("*.md")):
        meta, body = _read_knowledge_file(path)
        title = meta.get("title", path.stem)
        doc = db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.title == title))
        if doc and doc.content == body:
            continue
        if not doc:
            doc = KnowledgeDocument(title=title, is_demo_data=True, uploaded_by_id=admin_id, content="")
            db.add(doc)
            changes.append(f"document added: {title}")
        else:
            changes.append(f"document updated: {title}")
        doc.category, doc.source = meta.get("category", "general"), meta.get("source", path.name)
        doc.is_official = meta.get("official", "true") == "true"
        doc.visibility, doc.content = meta.get("visibility", "public"), body
        knowledge_svc.index_document(db, doc)
    db.flush()
    return changes


DEMO_USERS = [
    # email, name, role, dept, title, ward/address
    ("asha.reddy@samanvaya.demo", "Asha Reddy", "citizen", None, "Resident", "3rd cross, gulmohar colony"),
    ("ravi.kumar@samanvaya.demo", "Ravi Kumar", "field_employee", "SWD", "Field Technician, Drainage", "gulmohar colony"),
    ("imran.khan@samanvaya.demo", "Imran Khan", "field_employee", "ELEC", "Lineman, Street Lighting", "lakshmi nagar"),
    ("meena.joshi@samanvaya.demo", "Meena Joshi", "dept_supervisor", "SWD", "Assistant Engineer, Storm Water Drainage", None),
    ("arjun.nair@samanvaya.demo", "Arjun Nair", "dept_supervisor", "ELEC", "Assistant Engineer, Street Lighting", None),
    ("priya.sharma@samanvaya.demo", "Priya Sharma", "dept_admin", "SWD", "Executive Engineer, Storm Water Drainage", None),
    ("kiran.patel@aquaflow.demo", "Kiran Patel", "contractor", "SWD", "Site Manager, AquaFlow Drain Services", None),
    ("farah.ali@samanvaya.demo", "Farah Ali", "command_operator", None, "Command Centre Operator", None),
    ("vikram.rao@samanvaya.demo", "Vikram Rao", "municipal_admin", None, "Additional Commissioner", None),
    ("sysadmin@samanvaya.demo", "Neha Kulkarni", "system_admin", None, "Platform Administrator", None),
]
OTHER_STAFF = [
    ("suresh.babu@samanvaya.demo", "Suresh Babu", "field_employee", "SWD", "Field Technician, Drainage"),
    ("anil.yadav@samanvaya.demo", "Anil Yadav", "field_employee", "SWD", "Pump Operator"),
    ("deepak.singh@samanvaya.demo", "Deepak Singh", "field_employee", "ELEC", "Electrician"),
    ("sunita.das@samanvaya.demo", "Sunita Das", "dept_supervisor", "ROADS", "Assistant Engineer, Roads"),
    ("mohan.lal@samanvaya.demo", "Mohan Lal", "field_employee", "ROADS", "Road Maintenance Worker"),
    ("joseph.thomas@samanvaya.demo", "Joseph Thomas", "dept_supervisor", "WATER", "Assistant Engineer, Water Supply"),
    ("venkat.rao@samanvaya.demo", "Venkat Rao", "field_employee", "WATER", "Plumber"),
    ("kavita.menon@samanvaya.demo", "Kavita Menon", "dept_supervisor", "SWM", "Sanitary Inspector"),
    ("ramesh.gowda@samanvaya.demo", "Ramesh Gowda", "field_employee", "SWM", "Sanitation Worker"),
    ("ayesha.siddiqui@samanvaya.demo", "Dr. Ayesha Siddiqui", "dept_supervisor", "HEALTH", "Medical Officer of Health"),
    ("prakash.jain@samanvaya.demo", "Prakash Jain", "field_employee", "HEALTH", "Health Worker"),
    ("ritu.saxena@samanvaya.demo", "Ritu Saxena", "dept_supervisor", "TOWN", "Town Planning Officer"),
]
CITIZENS = [
    ("rahul.verma@example.demo", "Rahul Verma", "old market"),
    ("fatima.shaikh@example.demo", "Fatima Shaikh", "lakshmi nagar"),
    ("john.mathew@example.demo", "John Mathew", "riverside layout"),
    ("lakshmi.iyer@example.demo", "Lakshmi Iyer", "station road"),
    ("gurpreet.singh@example.demo", "Gurpreet Singh", "hilltop extension"),
]

# (categories, place, priority, final state, age in days, short title, description)
HISTORY = [
    (["waterlogging", "drainage"], "old market bus stop", "high", "in_progress", 0.3, "Waterlogging, Blocked drain",
     "Water standing near the bus stop after last night's rain; drain inlet choked with plastic."),
    (["road_damage"], "station road", "medium", "blocked", 2.5, "Road damage",
     "Large pothole in front of the railway station causing traffic slowdowns."),
    (["streetlight"], "riverside bridge", "medium", "pending_verification", 1.2, "Streetlight outage",
     "Three lights on the bridge approach are off."),
    (["garbage"], "gulmohar park", "medium", "assigned", 0.6, "Garbage accumulation",
     "Garbage bin overflowing at the park gate for two days."),
    (["water_supply"], "hilltop extension", "high", "created", 0.2, "Water supply issue",
     "No water supply in the lane behind the water tank since morning."),
    (["sewerage"], "hanuman temple", "high", "overdue", 4.0, "Sewer overflow",
     "Manhole overflowing on the temple road; foul smell."),
    (["public_health"], "government girls school", "medium", "in_progress", 1.0, "Public health concern",
     "Mosquito breeding in stagnant water near the school wall."),
    (["drainage"], "riverside layout", "medium", "contractor", 1.5, "Blocked drain",
     "Drain along Riverside Layout main road silted up."),
    (["tree_fall", "streetlight"], "lakshmi nagar main road", "high", "completed", 6, "Fallen tree, Streetlight outage",
     "Branch fell on the streetlight pole during the storm."),
    (["drainage", "waterlogging"], "gulmohar colony", "high", "closed", 12, "Blocked drain, Waterlogging",
     "Waterlogging at the colony entrance (resolved earlier this month)."),
    (["streetlight"], "sai baba temple", "medium", "closed", 9, "Streetlight outage", "Light outside the temple not working."),
    (["road_damage"], "old market", "low", "completed", 15, "Road damage", "Faded zebra crossing and small potholes."),
    (["garbage"], "station road", "medium", "completed", 8, "Garbage accumulation", "Illegal dumping near the parking lot."),
    (["water_supply"], "lakshmi nagar", "high", "completed", 18, "Water supply issue", "Pipeline leak flooding the lane."),
    (["sewerage"], "riverside layout", "medium", "completed", 21, "Sewer overflow", "Sewer line choke near the community hall."),
    (["drainage"], "hilltop extension", "medium", "completed", 25, "Blocked drain", "Culvert under the hill road blocked."),
    (["streetlight"], "city hospital", "high", "completed", 4, "Streetlight outage", "Dark stretch on the hospital access road."),
    (["public_health"], "old market", "medium", "completed", 11, "Public health concern", "Dead animal on the roadside."),
    (["garbage"], "lakshmi nagar", "low", "completed", 27, "Garbage accumulation", "Garden waste not collected."),
    (["encroachment"], "old market", "low", "created", 3, "Encroachment", "Shop extension blocking the footpath."),
    (["stray_animals"], "government girls school", "high", "in_progress", 0.8, "Stray animals",
     "A pack of stray dogs chases children outside the school gate every morning."),
    (["open_manhole"], "station road", "high", "assigned", 0.25, "Open manhole", "Manhole cover missing on Station Road near the bus bay."),
    (["water_quality"], "riverside layout", "high", "in_progress", 0.7, "Contaminated water",
     "Tap water has been brown and smelly for two days in three streets."),
    (["park"], "gulmohar park", "medium", "created", 1.1, "Park maintenance", "Two swings are broken and the park lights do not work."),
    (["illegal_dumping"], "hilltop extension", "medium", "completed", 9, "Illegal dumping", "Construction debris dumped on the hill road."),
    (["mosquito"], "old market", "medium", "completed", 13, "Mosquito breeding", "Stagnant water in old tyres behind the market."),
    (["traffic_signal", "road_damage"], "city hospital", "medium", "assigned", 1.6, "Traffic signal, Road damage",
     "Signal at the hospital junction is off and there is a pothole at the crossing."),
    (["unsafe_building"], "old market", "high", "created", 0.4, "Unsafe building", "Old two-storey building has a large crack in the front wall."),
    (["public_toilet"], "navapur railway station", "medium", "completed", 5, "Public toilet", "Public toilet near the station has no water."),
    (["burning_waste"], "lakshmi nagar", "medium", "completed", 3, "Waste burning", "Garbage is burnt every evening on the vacant plot."),
]


def _place(name: str):
    lat, lng, ward = PLACES[name]
    return lat + rng.uniform(-0.0004, 0.0004), lng + rng.uniform(-0.0004, 0.0004), ward


def seed() -> None:
    db = SessionLocal()
    if db.scalar(select(Role).limit(1)):
        changes = sync_reference_data(db)  # keep existing data; only add/update reference data
        db.commit()
        db.close()
        print("Database already seeded; reference data synced: " + ("; ".join(changes) if changes else "no changes"))
        return
    now = utcnow()

    # roles & permissions
    perms = {k: Permission(key=k, description=v) for k, v in PERMISSIONS.items()}
    db.add_all(perms.values())
    roles = {}
    for key, name, desc in ROLES:
        roles[key] = Role(key=key, name=name, description=desc, permissions=[perms[p] for p in ROLE_PERMISSIONS[key]])
        db.add(roles[key])

    # departments
    depts = {}
    for code, name, desc, resp, color, phone in DEPARTMENTS:
        depts[code] = Department(code=code, name=name, description=desc, responsibilities=resp, color=color,
                                 contact_phone=phone + " (fictional)", contact_email=f"{code.lower()}@navapur.demo")
    for code, name, desc, resp, color in EXTERNAL:
        depts[code] = Department(code=code, name=name, description=desc, responsibilities=resp, color=color, is_external=True,
                                 is_simulated=True, contact_phone="(simulated)", contact_email=f"{code.lower()}@external.demo")
    db.add_all(depts.values())
    db.flush()

    contractors = {
        "aquaflow": Contractor(company_name="AquaFlow Drain Services", registration_no="NMC/CON/2024/0117", contact_name="Kiran Patel",
                               phone="98000 00117 (fictional)", specialization="Drain desilting, culvert repair, dewatering",
                               rating=4.4, department_id=depts["SWD"].id),
        "greenline": Contractor(company_name="GreenLine Infra Works", registration_no="NMC/CON/2023/0089", contact_name="Sanjay Mehta",
                                phone="98000 00089 (fictional)", specialization="Road resurfacing and footpaths", rating=4.1,
                                department_id=depts["ROADS"].id),
        "brightpath": Contractor(company_name="BrightPath Electricals", registration_no="NMC/CON/2025/0203", contact_name="Anita Roy",
                                 phone="98000 00203 (fictional)", specialization="LED streetlight installation and repair",
                                 rating=4.6, department_id=depts["ELEC"].id),
    }
    db.add_all(contractors.values())
    db.flush()

    pw = hash_password(PASSWORD)
    users: dict[str, User] = {}

    def add_user(email, name, role, dept=None, title="", place=None, demo=False, contractor=None):
        u = User(email=email, password_hash=pw, role_id=roles[role].id, department_id=depts[dept].id if dept else None,
                 contractor_id=contractor.id if contractor else None, is_demo=demo)
        db.add(u)
        db.flush()
        lat = lng = None
        ward = address = ""
        if place:
            lat, lng, ward = PLACES[place]
            address = place.title()
            if place == "3rd cross, gulmohar colony":
                address = "14, 3rd Cross, Gulmohar Colony"
        db.add(Profile(user_id=u.id, full_name=name, title=title, ward=ward, address=address, lat=lat, lng=lng,
                       phone=f"9{rng.randint(100000000, 999999999)} (fictional)",
                       preferred_language="en"))
        users[email] = u
        return u

    for email, name, role, dept, title, place in DEMO_USERS:
        add_user(email, name, role, dept, title, place, demo=True,
                 contractor=contractors["aquaflow"] if role == "contractor" else None)
    for email, name, role, dept, title in OTHER_STAFF:
        add_user(email, name, role, dept, title)
    add_user("anita.roy@brightpath.demo", "Anita Roy", "contractor", "ELEC", "Proprietor, BrightPath Electricals",
             contractor=contractors["brightpath"])
    add_user("sanjay.mehta@greenline.demo", "Sanjay Mehta", "contractor", "ROADS", "Director, GreenLine Infra Works",
             contractor=contractors["greenline"])
    for email, name, place in CITIZENS:
        add_user(email, name, "citizen", None, "Resident", place)
    db.flush()
    for u in users.values():
        db.refresh(u)

    # assets
    asset_rows = [
        ("DRN-1203", "drain", "Gulmohar 3rd Cross storm-water drain", 17.43572, 78.44683, "SWD", "operational", {"length_m": 180, "width_mm": 600}),
        ("SL-1207", "streetlight", "Streetlight pole 3rd Cross #7", 17.43552, 78.44641, "ELEC", "operational", {"lamp": "LED 40W", "feeder": "FP-12A"}),
        ("SL-1208", "streetlight", "Streetlight pole 3rd Cross #8", 17.43581, 78.44702, "ELEC", "operational", {"lamp": "LED 40W", "feeder": "FP-12A"}),
        ("PS-12", "pump_station", "Gulmohar dewatering pump station", 17.43660, 78.44800, "SWD", "operational", {"capacity_lps": 120}),
        ("SEN-WL-1201", "sensor", "Water-level sensor, Gulmohar 3rd Cross (SIMULATED)", 17.43580, 78.44700, "SWD", "operational",
         {"alert_threshold": 30, "unit": "cm", "simulated": True}),
        ("MH-1204", "manhole", "Manhole 3rd Cross junction", 17.43540, 78.44690, "WATER", "operational", {"depth_m": 2.4}),
        ("TR-12", "transformer", "Distribution transformer Gulmohar (utility-owned, simulated)", 17.43500, 78.44620, "ELEC", "operational",
         {"owner": "State Power Distribution Co. (external)"}),
        ("SEN-WL-0301", "sensor", "Water-level sensor, Old Market underpass (SIMULATED)", 17.42230, 78.44300, "SWD", "operational",
         {"alert_threshold": 25, "unit": "cm", "simulated": True}),
        ("PS-03", "pump_station", "Old Market pump station", 17.42180, 78.44260, "SWD", "degraded", {"capacity_lps": 90}),
    ]
    type_prefix = {"drain": "DRN", "streetlight": "SL", "road": "RD", "water_main": "WM", "manhole": "MH"}
    type_dept = {"drain": "SWD", "streetlight": "ELEC", "road": "ROADS", "water_main": "WATER", "manhole": "WATER"}
    for idx, (ward, (lat, lng)) in enumerate(WARDS.items()):
        wnum = int(ward.split()[1])
        for t, count in [("drain", 3), ("streetlight", 5), ("road", 2), ("water_main", 1), ("manhole", 2)]:
            for n in range(count):
                code = f"{type_prefix[t]}-{wnum:02d}{n + 20:02d}"
                alat, alng = lat + rng.uniform(-0.0035, 0.0035), lng + rng.uniform(-0.0035, 0.0035)
                if t in ("drain", "streetlight") and abs(alat - 17.4356) < 0.003 and abs(alng - 78.4466) < 0.003:
                    alat += 0.004  # keep the demo street clear of noise
                status = rng.choice(["operational"] * 6 + ["degraded", "faulty"])
                names = {"drain": "storm drain", "streetlight": "streetlight", "road": "road segment", "water_main": "water main", "manhole": "manhole"}
                asset_rows.append((code, t, f"{ward.split('–')[1].strip()} {names[t]} {n + 1}", alat, alng, type_dept[t], status, {}))
    assets = {}
    for code, t, name, lat, lng, dept, status, attrs in asset_rows:
        a = Asset(code=code, type=t, name=name, lat=lat, lng=lng, department_id=depts[dept].id, status=status, attributes=attrs,
                  ward=min(WARDS, key=lambda w: (WARDS[w][0] - lat) ** 2 + (WARDS[w][1] - lng) ** 2),
                  last_maintenance_at=now - timedelta(days=rng.randint(10, 200)))
        db.add(a)
        assets[code] = a
    db.flush()

    # governance
    db.add_all([
        ApprovalRule(approval_kind="completion_verification", approver_roles=["dept_supervisor", "dept_admin"], requires_evidence=True,
                     description="Supervisor verifies completion photos before a work order is closed."),
        ApprovalRule(approval_kind="resource_request", approver_roles=["dept_supervisor", "dept_admin"],
                     description="Extra equipment, labour or materials."),
        ApprovalRule(approval_kind="inspection", approver_roles=["dept_supervisor", "dept_admin"], description="Contractor inspection request."),
        ApprovalRule(approval_kind="milestone", approver_roles=["dept_supervisor", "dept_admin"], description="Contractor milestone sign-off."),
        ApprovalRule(approval_kind="extension", approver_roles=["dept_admin", "municipal_admin"], description="Time extension on a work order."),
        ApprovalRule(approval_kind="payment_release", approver_roles=["dept_admin", "municipal_admin"], requires_evidence=True,
                     description="Contractor payment release — human officials only; never automated."),
        EscalationPolicy(priority="critical", response_hours=2, resolution_hours=6, escalate_to_role="command_operator",
                         description="Immediate danger to life."),
        EscalationPolicy(priority="high", response_hours=4, resolution_hours=24, escalate_to_role="dept_admin", description="Hazards and essential services."),
        EscalationPolicy(priority="medium", response_hours=8, resolution_hours=72, escalate_to_role="dept_supervisor", description="Normal faults."),
        EscalationPolicy(priority="low", response_hours=24, resolution_hours=168, escalate_to_role="dept_supervisor", description="Minor issues."),
        Integration(key="gemini", name="Google Gemini", kind="ai", status="inactive", description="Language understanding, extraction, tool calling, summaries.",
                    config={"model_env": "GEMINI_MODEL", "key_env": "GEMINI_API_KEY (server only)"}),
        Integration(key="osm", name="OpenStreetMap tiles (Leaflet)", kind="gis", status="active", description="Basemap for the infrastructure map.",
                    config={"tiles": "tile.openstreetmap.org", "attribution": "© OpenStreetMap contributors"}),
        Integration(key="sensors", name="Water-level sensor network", kind="sensors", status="active", is_simulated=True,
                    description="SIMULATED sensor feed. Use the command centre to inject readings."),
        Integration(key="power_utility", name="State Power Distribution Co. request API", kind="external_authority", status="inactive",
                    is_simulated=True, description="SIMULATED coordination channel with the electricity utility."),
        Integration(key="traffic_police", name="City Traffic Police diversion requests", kind="external_authority", status="inactive",
                    is_simulated=True, description="SIMULATED coordination channel."),
        Integration(key="sms_gateway", name="SMS / WhatsApp notifications", kind="messaging", status="inactive", is_simulated=True,
                    description="Not connected in the demo; in-app notifications are used."),
    ])

    # departments for later phases, staff, citizen services and knowledge documents (shared with --sync)
    sync_reference_data(db)

    # history
    sup_by_dept = {u.department_id: u for u in users.values() if u.role_key == "dept_supervisor"}
    field_by_dept: dict[int, list[User]] = {}
    for u in users.values():
        if u.role_key == "field_employee":
            field_by_dept.setdefault(u.department_id, []).append(u)
    citizens = [u for u in users.values() if u.role_key == "citizen" and u.email != "asha.reddy@samanvaya.demo"]
    asha = users["asha.reddy@samanvaya.demo"]

    def evidence(wo: WorkOrder, who: User, scene: str, kind: str):
        name, data = store_png(scene)
        db.add(Evidence(work_order_id=wo.id, incident_id=wo.incident_id, uploaded_by_id=who.id, kind=kind,
                        file_name=f"{kind}-{wo.ref}.png", stored_name=name, mime_type="image/png", size_bytes=len(data),
                        sha256=hashlib.sha256(data).hexdigest(), caption="Sample photo (generated placeholder)"))
        db.flush()

    for i, (cats, place, prio, state, age, title, desc) in enumerate(HISTORY):
        reporter = asha if place == "gulmohar colony" else citizens[i % len(citizens)]
        lat, lng, ward = _place(place)
        inc = incident_svc.create_incident_with_work_orders(
            db, reporter, categories=cats, title=title, description=desc, original_report=desc, priority=prio,
            location_text=place.title(), ward=ward, lat=lat, lng=lng, source="citizen_app", ai_provider="seed")
        inc.is_demo_data = True
        db.flush()
        for wo in inc.work_orders:
            wo.is_demo_data = True
            sup = sup_by_dept.get(wo.department_id)
            workers = field_by_dept.get(wo.department_id, [])
            if state == "created" or not sup:
                continue
            if state == "contractor":
                wo_svc.assign(db, sup, wo, contractor_id=contractors["aquaflow"].id, note="Awarded under annual desilting contract")
                kiran = users["kiran.patel@aquaflow.demo"]
                wo_svc.transition(db, kiran, wo, "start")
                wo_svc.update_progress(db, kiran, wo, 45, "Silt removal 45% complete")
                continue
            worker = workers[i % len(workers)] if workers else None
            if not worker:
                continue
            wo_svc.assign(db, sup, wo, assignee_ids=[worker.id])
            if state == "assigned":
                continue
            wo_svc.transition(db, worker, wo, "accept")
            wo_svc.transition(db, worker, wo, "start")
            if state == "blocked":
                wo_svc.transition(db, worker, wo, "block", "Road cut needs traffic diversion permission from City Traffic Police (external, simulated).")
                continue
            if state in ("in_progress", "overdue"):
                wo_svc.update_progress(db, worker, wo, rng.choice([30, 50, 60]), "Work ongoing")
                continue
            scene = "light_after" if wo.category == "streetlight" else "drain_after"
            evidence(wo, worker, "drain_before" if wo.category != "streetlight" else "light_after", "before")
            evidence(wo, worker, scene, "after")
            db.refresh(wo)
            wo_svc.request_approval(db, worker, wo, "completion_verification", "Work completed, photos attached.")
            if state == "pending_verification":
                continue
            appr = db.scalar(select(Approval).where(Approval.work_order_id == wo.id, Approval.status == "pending"))
            wo_svc.decide_approval(db, sup, appr, True, "Verified from photographs.")
        db.flush()
        db.refresh(inc)
        if state == "closed":
            inc.status, inc.citizen_rating = "closed", rng.choice([4, 5])
            inc.citizen_feedback = "Fixed quickly, thank you."
        # shift history into the past so dashboards and performance charts have a realistic spread
        base = now - timedelta(days=age)
        span = timedelta(hours=min(age * 24 * 0.8, 30 if prio == "high" else 60))
        inc.created_at = base
        inc.updated_at = base + span
        if inc.resolved_at:
            inc.resolved_at = base + span
        events = db.scalars(select(TimelineEvent).where(TimelineEvent.incident_id == inc.id).order_by(TimelineEvent.id)).all()
        for n, e in enumerate(events):
            e.created_at = base + span * (n / max(len(events), 1))
        for wo in inc.work_orders:
            wo.created_at = base + timedelta(minutes=3)
            wo.updated_at = base + span
            hours = {"critical": 6, "high": 24, "medium": 72, "low": 168}[wo.priority]
            wo.due_at = wo.created_at + timedelta(hours=hours)
            if state == "overdue":
                wo.due_at = now - timedelta(hours=20)
            if wo.started_at:
                wo.started_at = base + span * 0.2
            if wo.completed_at:
                wo.completed_at = base + span
            for a in wo.assignments:
                a.created_at = base + span * 0.1
            for ev in wo.evidence:
                ev.created_at = base + span * 0.9
        for appr in db.scalars(select(Approval).where(Approval.incident_id == inc.id)):
            appr.created_at = base + span * 0.92
            if appr.decided_at:
                appr.decided_at = base + span
    db.flush()

    # simulated sensor readings
    for hours_ago, value in [(6, 12.0), (3, 19.5), (1, 27.0), (0.3, 31.5)]:
        sev = "warning" if value >= 30 else "info"
        db.add(SensorEvent(asset_id=assets["SEN-WL-1201"].id, kind="water_level", value=value, unit="cm", severity=sev,
                           message=f"[SIMULATED] {assets['SEN-WL-1201'].name}: water level {value}cm (threshold 30cm)",
                           is_simulated=True, created_at=now - timedelta(hours=hours_ago)))
    db.add(SensorEvent(asset_id=assets["SEN-WL-0301"].id, kind="water_level", value=34.0, unit="cm", severity="warning",
                       message="[SIMULATED] Old Market underpass: water level 34cm (threshold 25cm)", is_simulated=True,
                       created_at=now - timedelta(hours=7)))

    # a service request
    sr = ServiceRequest(ref="TMP-sr1", citizen_id=asha.id, department_id=depts["SWM"].id, service_type="Bulk waste pickup",
                        status="under_review", details={"address": "14, 3rd Cross, Gulmohar Colony", "items": "Old sofa and garden waste"},
                        created_at=now - timedelta(days=2))
    db.add(sr)
    db.flush()
    sr.ref = make_ref("SR", sr.id)

    # seeded notifications are history: mark read, then add a few fresh ones
    for n in db.scalars(select(Notification)):
        n.is_read = True
        n.created_at = n.created_at - timedelta(days=1)
    db.add(Notification(user_id=users["farah.ali@samanvaya.demo"].id, kind="sensor", title="[SIMULATED] Rising water level at Gulmohar 3rd Cross",
                        body="Sensor SEN-WL-1201 crossed 30 cm. Watch for citizen reports.", link="/command"))
    db.add(Notification(user_id=asha.id, kind="info", title="Welcome to SAMANVAYA",
                        body="Describe any civic problem in your own words — by voice or text.", link="/citizen/assistant"))
    db.commit()
    print(f"Seeded: {len(users)} users, {len(depts)} departments, {len(assets)} assets, {len(HISTORY)} incidents.")
    print(f"Demo password for every account: {PASSWORD}")
    db.close()


def reset() -> None:
    s = get_settings()
    if s.is_sqlite:
        engine.dispose()
        path = Path(s.database_url.replace("sqlite:///", ""))
        for suffix in ("", "-wal", "-shm"):
            p = Path(str(path) + suffix)
            if p.exists():
                p.unlink()
    else:
        with engine.begin() as conn:
            for table in reversed(Base.metadata.sorted_tables):
                conn.execute(text(f'TRUNCATE TABLE "{table.name}" RESTART IDENTITY CASCADE'))
    for f in s.upload_dir.glob("*") if s.upload_dir.exists() else []:
        f.unlink()


def migrate() -> None:
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.upgrade(cfg, "head")


if __name__ == "__main__":
    if "--reset" in sys.argv:
        reset()
    migrate()
    write_demo_assets()
    seed()
