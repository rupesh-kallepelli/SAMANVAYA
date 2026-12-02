"""Enumerations shared by models, schemas, services and the frontend contract."""

ROLES = [
    ("citizen", "Citizen", "Residents who report issues, request services and track updates."),
    ("field_employee", "Field employee", "Municipal staff who carry out assigned work on the ground."),
    ("dept_supervisor", "Department supervisor", "Assigns work, verifies completion and manages escalations for a team."),
    ("dept_admin", "Department administrator", "Runs a department: staff, approvals, performance, configuration."),
    ("contractor", "Contractor", "Empanelled contractor executing municipal work orders."),
    ("command_operator", "Command-centre operator", "Monitors city operations and coordinates across departments."),
    ("municipal_admin", "Municipal administrator", "Commissioner's office: city-wide oversight and governance."),
    ("system_admin", "System administrator", "Platform users, roles, integrations and audit."),
]
ROLE_KEYS = [r[0] for r in ROLES]
STAFF_ROLES = {"field_employee", "dept_supervisor", "dept_admin", "command_operator", "municipal_admin", "system_admin"}
CITYWIDE_ROLES = {"command_operator", "municipal_admin", "system_admin"}

PRIORITIES = ["low", "medium", "high", "critical"]

INCIDENT_STATUSES = ["reported", "triaged", "in_progress", "resolved", "closed", "rejected", "duplicate"]
INCIDENT_OPEN = {"reported", "triaged", "in_progress"}

WORK_ORDER_STATUSES = [
    "created", "assigned", "accepted", "in_progress", "paused", "blocked",
    "pending_verification", "completed", "rejected", "cancelled",
]
WORK_ORDER_OPEN = {"created", "assigned", "accepted", "in_progress", "paused", "blocked", "pending_verification"}

INCIDENT_CATEGORIES = [
    # storm water
    "drainage", "waterlogging",
    # electrical
    "streetlight", "fallen_pole",
    # roads
    "road_damage", "footpath", "tree_fall",
    # water & sewerage
    "water_supply", "water_quality", "sewerage", "open_manhole",
    # solid waste
    "garbage", "illegal_dumping", "burning_waste",
    # public health & sanitation
    "public_health", "mosquito", "stray_animals", "dead_animal", "public_toilet", "noise", "air_pollution",
    # parks
    "park",
    # town planning & enforcement
    "encroachment", "illegal_construction", "unsafe_building", "street_vendor",
    # external authorities (coordinated, not municipal work orders)
    "traffic_signal", "power_outage",
    "other",
]

CATEGORY_GROUPS = {
    "Drains & flooding": ["drainage", "waterlogging"],
    "Streetlights & poles": ["streetlight", "fallen_pole"],
    "Roads, footpaths & trees": ["road_damage", "footpath", "tree_fall"],
    "Water & sewerage": ["water_supply", "water_quality", "sewerage", "open_manhole"],
    "Garbage & waste": ["garbage", "illegal_dumping", "burning_waste"],
    "Health, animals & sanitation": ["public_health", "mosquito", "stray_animals", "dead_animal", "public_toilet", "noise", "air_pollution"],
    "Parks & open spaces": ["park"],
    "Buildings & encroachment": ["encroachment", "illegal_construction", "unsafe_building", "street_vendor"],
    "Other authorities": ["traffic_signal", "power_outage"],
}

ASSET_TYPES = ["drain", "streetlight", "road", "water_main", "pump_station", "sensor", "manhole", "transformer"]

APPROVAL_KINDS = ["completion_verification", "resource_request", "inspection", "milestone", "extension", "payment_release"]
APPROVAL_STATUSES = ["pending", "approved", "rejected"]

EVIDENCE_KINDS = ["photo", "before", "after", "document"]

SERVICE_REQUEST_STATUSES = ["submitted", "under_review", "approved", "rejected", "completed"]

KNOWLEDGE_VISIBILITY = ["public", "staff", "department"]


def sql_in(values) -> str:
    return "(" + ",".join(f"'{v}'" for v in values) + ")"
