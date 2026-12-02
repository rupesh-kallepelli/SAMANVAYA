"""Cross-cutting helpers: audit trail, notifications, timeline, realtime events, references, geo."""
import math
import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import utcnow
from app.models import AuditLog, Incident, Notification, Role, TimelineEvent, User, WorkOrder
from app.models.constants import CITYWIDE_ROLES
from app.services.realtime import hub


# ---------------------------------------------------------------- audit
def audit(db: Session, actor: User | None, action: str, entity_type: str, entity_id, details: dict | None = None,
          via_ai: bool = False, ip: str = "") -> None:
    db.add(AuditLog(actor_id=actor.id if actor else None, action=action, entity_type=entity_type,
                    entity_id=str(entity_id or ""), details=details or {}, via_ai=via_ai, ip_address=ip))


# ---------------------------------------------------------------- realtime (published after commit)
def queue_event(db: Session, user_ids, event: str, data: dict | None = None) -> None:
    db.info.setdefault("pending_events", []).append((set(user_ids), event, data or {}))


def commit(db: Session) -> None:
    db.commit()
    for user_ids, event, data in db.info.pop("pending_events", []):
        hub.publish(user_ids, event, data)


# ---------------------------------------------------------------- notifications
def notify(db: Session, user_ids, title: str, body: str = "", link: str = "", kind: str = "info") -> None:
    ids = {u for u in user_ids if u}
    for uid in ids:
        db.add(Notification(user_id=uid, title=title, body=body, link=link, kind=kind))
    queue_event(db, ids, "notification.new", {"title": title, "link": link})


def department_leads(db: Session, department_id: int) -> list[User]:
    """Supervisors and department administrators of a department."""
    return list(db.scalars(
        select(User).join(Role).where(User.department_id == department_id, User.is_active.is_(True),
                                      Role.key.in_(["dept_supervisor", "dept_admin"]))
    ))


def citywide_user_ids(db: Session) -> set[int]:
    return set(db.scalars(select(User.id).join(Role).where(Role.key.in_(CITYWIDE_ROLES), User.is_active.is_(True))))


def stakeholders(db: Session, incident: Incident | None = None, work_order: WorkOrder | None = None) -> set[int]:
    """Everyone entitled to live updates about an incident / work order."""
    ids = citywide_user_ids(db)
    dept_ids: set[int] = set()
    contractor_ids: set[int] = set()
    if incident:
        if incident.reporter_id:
            ids.add(incident.reporter_id)
        dept_ids |= {d.id for d in incident.departments}
        for wo in incident.work_orders:
            dept_ids.add(wo.department_id)
            if wo.contractor_id:
                contractor_ids.add(wo.contractor_id)
            ids |= {a.assignee_id for a in wo.assignments}
    if work_order:
        dept_ids.add(work_order.department_id)
        if work_order.contractor_id:
            contractor_ids.add(work_order.contractor_id)
        ids |= {a.assignee_id for a in work_order.assignments}
        if work_order.incident and work_order.incident.reporter_id:
            ids.add(work_order.incident.reporter_id)
    if dept_ids:
        ids |= set(db.scalars(select(User.id).join(Role).where(
            User.department_id.in_(dept_ids), Role.key.in_(["dept_supervisor", "dept_admin"]))))
    if contractor_ids:
        ids |= set(db.scalars(select(User.id).where(User.contractor_id.in_(contractor_ids))))
    return ids


# ---------------------------------------------------------------- timeline
def timeline(db: Session, message: str, event_type: str, actor: User | None = None, incident_id: int | None = None,
             work_order_id: int | None = None, public: bool = True) -> None:
    db.add(TimelineEvent(incident_id=incident_id, work_order_id=work_order_id, actor_id=actor.id if actor else None,
                         event_type=event_type, message=message, public=public))


# ---------------------------------------------------------------- references
def temp_ref() -> str:
    return "TMP-" + uuid.uuid4().hex[:16]


def make_ref(prefix: str, obj_id: int, when: datetime | None = None) -> str:
    return f"{prefix}-{(when or utcnow()).year}-{obj_id:05d}"


# ---------------------------------------------------------------- geo
def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6_371_000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def bbox(lat: float, lng: float, radius_m: float) -> tuple[float, float, float, float]:
    dlat = radius_m / 111_320
    dlng = radius_m / (111_320 * max(math.cos(math.radians(lat)), 0.01))
    return lat - dlat, lat + dlat, lng - dlng, lng + dlng
