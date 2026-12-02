"""Server-side record-level authorisation. Every read path goes through these filters."""
from fastapi import HTTPException, status
from sqlalchemy import Select, exists, or_, select

from app.models import Assignment, Incident, User, WorkOrder, incident_departments


def incident_scope(stmt: Select, user: User) -> Select:
    if user.can("incident.read.all"):
        return stmt
    conds = []
    if user.can("incident.read.own"):
        conds.append(Incident.reporter_id == user.id)
    if user.can("incident.read.department") and user.department_id:
        conds.append(exists().where(incident_departments.c.incident_id == Incident.id,
                                    incident_departments.c.department_id == user.department_id))
        conds.append(exists().where(WorkOrder.incident_id == Incident.id, WorkOrder.department_id == user.department_id))
    if user.contractor_id:
        conds.append(exists().where(WorkOrder.incident_id == Incident.id, WorkOrder.contractor_id == user.contractor_id))
    if not conds:
        return stmt.where(False)
    return stmt.where(or_(*conds))


def work_order_scope(stmt: Select, user: User) -> Select:
    if user.can("work_order.read.all"):
        return stmt
    conds = []
    if user.can("work_order.read.department") and user.department_id:
        conds.append(WorkOrder.department_id == user.department_id)
    if user.can("work_order.read.assigned"):
        conds.append(exists().where(Assignment.work_order_id == WorkOrder.id, Assignment.assignee_id == user.id,
                                    Assignment.status != "released"))
        if user.contractor_id:
            conds.append(WorkOrder.contractor_id == user.contractor_id)
    if not conds:
        return stmt.where(False)
    return stmt.where(or_(*conds))


def can_view_incident(db, user: User, incident: Incident) -> bool:
    return db.scalar(incident_scope(select(Incident.id).where(Incident.id == incident.id), user)) is not None


def can_view_work_order(db, user: User, wo: WorkOrder) -> bool:
    return db.scalar(work_order_scope(select(WorkOrder.id).where(WorkOrder.id == wo.id), user)) is not None


def is_assignee(user: User, wo: WorkOrder) -> bool:
    if user.contractor_id and wo.contractor_id == user.contractor_id:
        return True
    return any(a.assignee_id == user.id and a.status == "active" for a in wo.assignments)


def manages_department(user: User, department_id: int) -> bool:
    return user.department_id == department_id and user.role_key in {"dept_supervisor", "dept_admin"}


def get_incident_or_404(db, user: User, incident_id_or_ref) -> Incident:
    if isinstance(incident_id_or_ref, str) and not incident_id_or_ref.isdigit():
        inc = db.scalar(select(Incident).where(Incident.ref == incident_id_or_ref.upper()))
    else:
        inc = db.get(Incident, int(incident_id_or_ref))
    if not inc or not can_view_incident(db, user, inc):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Incident not found")
    return inc


def get_work_order_or_404(db, user: User, wo_id_or_ref) -> WorkOrder:
    if isinstance(wo_id_or_ref, str) and not wo_id_or_ref.isdigit():
        wo = db.scalar(select(WorkOrder).where(WorkOrder.ref == wo_id_or_ref.upper()))
    else:
        wo = db.get(WorkOrder, int(wo_id_or_ref))
    if not wo or not can_view_work_order(db, user, wo):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Work order not found")
    return wo
