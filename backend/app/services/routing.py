"""Department routing and cross-department dependency rules.

The AI may *suggest* categories; the final routing is always validated against the configured responsibilities in
the `departments` table, so a model can never route work to an arbitrary place.

External authorities (traffic police, power utility) are not under the corporation: their issues become
coordination requests tracked on the incident, not municipal work orders.
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Department

# Work-order wording per category (titles / instructions / safety). Departments come from the DB.
CATEGORY_WORK = {
    "drainage": ("Clear blocked storm-water drain", "Inspect and desilt the drain, remove blockage, confirm water flows."),
    "waterlogging": ("Pump out waterlogging and restore drainage", "Deploy pump if required, clear inlets, confirm water has receded."),
    "streetlight": ("Repair non-working streetlight", "Check fixture, wiring and feeder. Do not work on poles in standing water."),
    "fallen_pole": ("Make safe and restore fallen/leaning pole", "Cordon off, isolate the circuit with the power utility, then remove or re-erect the pole."),
    "road_damage": ("Repair damaged road surface", "Barricade, fill and compact pothole, restore surface marking."),
    "footpath": ("Repair broken footpath / kerb", "Barricade, relay broken slabs or kerb stones, keep a safe walking path open."),
    "tree_fall": ("Remove fallen tree / branch", "Cut and clear, check for damage to lines and property."),
    "water_supply": ("Restore water supply", "Inspect main/valve, repair leak, flush and test supply."),
    "water_quality": ("Investigate contaminated water supply", "Collect samples, check for sewer cross-connection, flush and chlorinate; advise residents to boil water meanwhile."),
    "sewerage": ("Clear sewer overflow", "Jet and clear sewer line, disinfect the overflow area."),
    "open_manhole": ("Cover open / broken manhole", "Barricade immediately, then replace or fix the cover. Treat as urgent: fall hazard."),
    "garbage": ("Clear accumulated garbage", "Lift waste, clean the spot, schedule follow-up collection."),
    "illegal_dumping": ("Clear illegal dumping and record offender details", "Clear debris/waste, photograph, note vehicle or offender details for enforcement."),
    "burning_waste": ("Stop open burning of waste", "Douse the fire, clear the waste, record the source for enforcement."),
    "public_health": ("Public health inspection", "Inspect site, fog/spray if needed, advise residents."),
    "mosquito": ("Mosquito control and source reduction", "Remove stagnant water sources, larvicide, fog the area if cases are reported."),
    "stray_animals": ("Stray animal response", "Send the animal-control team; follow animal-birth-control and welfare rules. No harm to animals."),
    "dead_animal": ("Remove dead animal carcass", "Remove and dispose hygienically, disinfect the spot."),
    "public_toilet": ("Clean / repair public toilet", "Clean, restore water supply and fittings, check lighting and safety."),
    "noise": ("Inspect noise complaint", "Verify on site, measure if possible, act under local noise rules or refer to police."),
    "air_pollution": ("Inspect air pollution source", "Identify the source (dust, burning, construction), issue directions, record evidence."),
    "park": ("Park maintenance", "Repair equipment, clear waste, trim trees, fix lights or fencing in the park."),
    "encroachment": ("Inspect reported encroachment", "Verify on site and record findings for the competent officer."),
    "illegal_construction": ("Inspect possible unauthorised construction", "Check approved plans, record findings and photos for the Town Planning Officer. No action without due process."),
    "unsafe_building": ("Inspect possibly dangerous structure", "Cordon off if needed, structural inspection, notify occupants. Urgent if collapse risk."),
    "street_vendor": ("Inspect vending / footpath obstruction", "Verify against vending zones and the street-vendor scheme; keep footpaths clear without seizing goods arbitrarily."),
    "other": ("Inspect reported issue", "Inspect on site and report findings."),
}

# (upstream category, downstream category, note) — downstream work should follow upstream work.
DEPENDENCY_RULES = [
    ("waterlogging", "streetlight", "Electrical work should start only after standing water is cleared (safety)."),
    ("drainage", "streetlight", "Electrical work should start only after standing water is cleared (safety)."),
    ("drainage", "road_damage", "Road resurfacing should follow drain clearing so water does not damage new work."),
    ("waterlogging", "road_damage", "Road repair should follow removal of standing water."),
    ("water_supply", "road_damage", "Road restoration should follow the pipeline repair underneath."),
    ("sewerage", "road_damage", "Road restoration should follow sewer repair."),
    ("sewerage", "water_quality", "Contamination checks should follow clearing the sewer that may be leaking into the supply."),
    ("open_manhole", "road_damage", "Fix the manhole cover before resurfacing around it."),
    ("tree_fall", "streetlight", "Clear the fallen tree before restoring the streetlight."),
    ("tree_fall", "fallen_pole", "Clear the fallen tree before re-erecting the pole."),
    ("garbage", "mosquito", "Clear the garbage before source-reduction spraying."),
    ("illegal_dumping", "mosquito", "Clear the dumped waste before source-reduction spraying."),
]

# Some municipal work also needs an external authority informed (e.g. a fallen pole on the utility network).
ALSO_COORDINATE = {"fallen_pole": "POWER", "unsafe_building": "SDRF"}


def department_for_category(db: Session, category: str, include_external: bool = True) -> Department | None:
    """Municipal departments first; an external authority only if no municipal department owns the category."""
    depts = list(db.scalars(select(Department).order_by(Department.is_external)))
    for dept in depts:
        if category in dept.categories and (include_external or not dept.is_external):
            return dept
    return None


def plan_work_orders(db: Session, categories: list[str]) -> list[dict]:
    """Group categories into one work order per responsible municipal department (+ coordination requests for
    external authorities), then attach cross-department dependencies."""
    plan: dict[int, dict] = {}
    for cat in categories:
        dept = department_for_category(db, cat) or department_for_category(db, "other")
        if not dept:
            continue
        entry = plan.setdefault(dept.id, {"department": dept, "categories": [], "external": dept.is_external})
        if cat not in entry["categories"]:
            entry["categories"].append(cat)
        extra = ALSO_COORDINATE.get(cat)
        if extra:
            ext = db.scalar(select(Department).where(Department.code == extra))
            if ext:
                e = plan.setdefault(ext.id, {"department": ext, "categories": [], "external": True})
                if cat not in e["categories"]:
                    e["categories"].append(cat)
    items = sorted(plan.values(), key=lambda i: i["external"])  # municipal work first
    for item in items:
        cats = item["categories"]
        primary = "drainage" if len(cats) > 1 and "drainage" in cats else cats[0]
        if item["external"]:
            title = f"Coordination request to {item['department'].name}"
            instructions = "Forwarded to the external authority; the command centre follows up and updates the citizen."
        else:
            title, instructions = CATEGORY_WORK.get(primary, CATEGORY_WORK["other"])
            if len(cats) > 1:
                title += " (" + ", ".join(c.replace("_", " ") for c in cats if c != primary) + " also reported)"
                instructions += " " + " ".join(CATEGORY_WORK.get(c, CATEGORY_WORK["other"])[1] for c in cats if c != primary)
        item.update(primary=primary, title=title, instructions=instructions, depends_on_index=None, dependency_note="")
    for i, item in enumerate(items):
        if item["external"]:
            continue
        for j, other in enumerate(items):
            if i == j or other["external"]:
                continue
            for up, down, note in DEPENDENCY_RULES:
                if down in item["categories"] and up in other["categories"]:
                    item["depends_on_index"] = j
                    item["dependency_note"] = note
    return items
