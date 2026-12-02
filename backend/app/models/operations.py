from datetime import datetime

from sqlalchemy import JSON, Boolean, CheckConstraint, Column, DateTime, Float, ForeignKey, Index, Integer, String, Table, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, utcnow
from app.models.constants import (
    APPROVAL_KINDS, APPROVAL_STATUSES, ASSET_TYPES, EVIDENCE_KINDS, INCIDENT_STATUSES, PRIORITIES,
    SERVICE_REQUEST_STATUSES, WORK_ORDER_STATUSES, sql_in,
)
from app.models.identity import Contractor, Department, User

incident_assets = Table(
    "incident_assets",
    Base.metadata,
    Column("incident_id", ForeignKey("incidents.id", ondelete="CASCADE"), primary_key=True),
    Column("asset_id", ForeignKey("assets.id", ondelete="CASCADE"), primary_key=True),
)

incident_departments = Table(
    "incident_departments",
    Base.metadata,
    Column("incident_id", ForeignKey("incidents.id", ondelete="CASCADE"), primary_key=True),
    Column("department_id", ForeignKey("departments.id", ondelete="CASCADE"), primary_key=True),
)


class Asset(Base):
    __tablename__ = "assets"
    __table_args__ = (
        CheckConstraint(f"type IN {sql_in(ASSET_TYPES)}", name="ck_assets_type"),
        CheckConstraint("status IN ('operational','degraded','faulty','under_maintenance')", name="ck_assets_status"),
        Index("ix_assets_lat_lng", "lat", "lng"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)
    type: Mapped[str] = mapped_column(String(30), index=True)
    name: Mapped[str] = mapped_column(String(160))
    ward: Mapped[str] = mapped_column(String(80), default="")
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(30), default="operational")
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"), index=True)
    attributes: Mapped[dict] = mapped_column(JSON, default=dict)
    last_maintenance_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    department: Mapped[Department | None] = relationship(lazy="joined")


class Incident(Base):
    __tablename__ = "incidents"
    __table_args__ = (
        CheckConstraint(f"status IN {sql_in(INCIDENT_STATUSES)}", name="ck_incidents_status"),
        CheckConstraint(f"priority IN {sql_in(PRIORITIES)}", name="ck_incidents_priority"),
        Index("ix_incidents_lat_lng", "lat", "lng"),
        Index("ix_incidents_status_priority", "status", "priority"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    ref: Mapped[str] = mapped_column(String(24), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    original_report: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(40), index=True)
    categories: Mapped[list] = mapped_column(JSON, default=list)  # all issue types found in the report
    priority: Mapped[str] = mapped_column(String(16), default="medium")
    status: Mapped[str] = mapped_column(String(20), default="reported")
    location_text: Mapped[str] = mapped_column(String(255), default="")
    ward: Mapped[str] = mapped_column(String(80), default="", index=True)
    lat: Mapped[float | None] = mapped_column(Float)
    lng: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(30), default="citizen_app")  # citizen_app | voice | sensor | staff
    language: Mapped[str] = mapped_column(String(8), default="en")
    reporter_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    duplicate_of_id: Mapped[int | None] = mapped_column(ForeignKey("incidents.id"))
    ai_extraction: Mapped[dict] = mapped_column(JSON, default=dict)
    ai_provider: Mapped[str] = mapped_column(String(30), default="")
    supporters_count: Mapped[int] = mapped_column(Integer, default=0)
    is_demo_data: Mapped[bool] = mapped_column(Boolean, default=False)
    citizen_rating: Mapped[int | None] = mapped_column(Integer)
    citizen_feedback: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)

    reporter: Mapped[User | None] = relationship(lazy="joined", foreign_keys=[reporter_id])
    assets: Mapped[list[Asset]] = relationship(secondary=incident_assets, lazy="selectin")
    departments: Mapped[list[Department]] = relationship(secondary=incident_departments, lazy="selectin")
    work_orders: Mapped[list["WorkOrder"]] = relationship(back_populates="incident", lazy="selectin", order_by="WorkOrder.id")


class WorkOrder(Base):
    __tablename__ = "work_orders"
    __table_args__ = (
        CheckConstraint(f"status IN {sql_in(WORK_ORDER_STATUSES)}", name="ck_work_orders_status"),
        CheckConstraint(f"priority IN {sql_in(PRIORITIES)}", name="ck_work_orders_priority"),
        CheckConstraint("progress_pct BETWEEN 0 AND 100", name="ck_work_orders_progress"),
        Index("ix_work_orders_dept_status", "department_id", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    ref: Mapped[str] = mapped_column(String(24), unique=True, index=True)
    incident_id: Mapped[int | None] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"), index=True)
    contractor_id: Mapped[int | None] = mapped_column(ForeignKey("contractors.id"), index=True)
    depends_on_id: Mapped[int | None] = mapped_column(ForeignKey("work_orders.id"))
    dependency_note: Mapped[str] = mapped_column(Text, default="")
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    instructions: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(40))
    priority: Mapped[str] = mapped_column(String(16), default="medium")
    status: Mapped[str] = mapped_column(String(24), default="created")
    progress_pct: Mapped[int] = mapped_column(Integer, default=0)
    blocker: Mapped[str] = mapped_column(Text, default="")
    lat: Mapped[float | None] = mapped_column(Float)
    lng: Mapped[float | None] = mapped_column(Float)
    location_text: Mapped[str] = mapped_column(String(255), default="")
    due_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    is_demo_data: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)

    incident: Mapped[Incident | None] = relationship(back_populates="work_orders", lazy="joined")
    department: Mapped[Department] = relationship(lazy="joined")
    contractor: Mapped[Contractor | None] = relationship(lazy="joined")
    depends_on: Mapped["WorkOrder | None"] = relationship(remote_side=[id], lazy="joined")
    assignments: Mapped[list["Assignment"]] = relationship(back_populates="work_order", lazy="selectin", order_by="Assignment.id")
    evidence: Mapped[list["Evidence"]] = relationship(back_populates="work_order", lazy="selectin", order_by="Evidence.id")
    milestones: Mapped[list["WorkMilestone"]] = relationship(back_populates="work_order", lazy="selectin", order_by="WorkMilestone.id")

    @property
    def active_assignees(self) -> list[User]:
        return [a.assignee for a in self.assignments if a.status == "active"]


class Assignment(Base):
    __tablename__ = "assignments"
    __table_args__ = (CheckConstraint("status IN ('active','released','completed')", name="ck_assignments_status"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    work_order_id: Mapped[int] = mapped_column(ForeignKey("work_orders.id", ondelete="CASCADE"), index=True)
    assignee_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    assigned_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(16), default="active")
    note: Mapped[str] = mapped_column(Text, default="")
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    work_order: Mapped[WorkOrder] = relationship(back_populates="assignments")
    assignee: Mapped[User] = relationship(foreign_keys=[assignee_id], lazy="joined")
    assigned_by: Mapped[User | None] = relationship(foreign_keys=[assigned_by_id], lazy="joined")


class WorkMilestone(Base):
    __tablename__ = "work_milestones"
    __table_args__ = (CheckConstraint("status IN ('pending','in_progress','submitted','approved','rejected')", name="ck_milestones_status"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    work_order_id: Mapped[int] = mapped_column(ForeignKey("work_orders.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(16), default="pending")
    due_at: Mapped[datetime | None] = mapped_column(DateTime)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    work_order: Mapped[WorkOrder] = relationship(back_populates="milestones")


class Evidence(Base):
    __tablename__ = "evidence"
    __table_args__ = (CheckConstraint(f"kind IN {sql_in(EVIDENCE_KINDS)}", name="ck_evidence_kind"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    work_order_id: Mapped[int | None] = mapped_column(ForeignKey("work_orders.id", ondelete="CASCADE"), index=True)
    incident_id: Mapped[int | None] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    uploaded_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(16), default="photo")
    file_name: Mapped[str] = mapped_column(String(255))
    stored_name: Mapped[str] = mapped_column(String(255), unique=True)
    mime_type: Mapped[str] = mapped_column(String(60))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    caption: Mapped[str] = mapped_column(Text, default="")
    lat: Mapped[float | None] = mapped_column(Float)
    lng: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    work_order: Mapped[WorkOrder | None] = relationship(back_populates="evidence")
    uploaded_by: Mapped[User] = relationship(lazy="joined")


class Approval(Base):
    __tablename__ = "approvals"
    __table_args__ = (
        CheckConstraint(f"kind IN {sql_in(APPROVAL_KINDS)}", name="ck_approvals_kind"),
        CheckConstraint(f"status IN {sql_in(APPROVAL_STATUSES)}", name="ck_approvals_status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    work_order_id: Mapped[int | None] = mapped_column(ForeignKey("work_orders.id", ondelete="CASCADE"), index=True)
    incident_id: Mapped[int | None] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"), index=True)
    requested_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    decided_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    summary: Mapped[str] = mapped_column(Text, default="")
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    decision_note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)

    work_order: Mapped[WorkOrder | None] = relationship(lazy="joined")
    requested_by: Mapped[User] = relationship(foreign_keys=[requested_by_id], lazy="joined")
    decided_by: Mapped[User | None] = relationship(foreign_keys=[decided_by_id], lazy="joined")


class Comment(Base):
    __tablename__ = "comments"
    __table_args__ = (CheckConstraint("visibility IN ('public','internal')", name="ck_comments_visibility"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    incident_id: Mapped[int | None] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    work_order_id: Mapped[int | None] = mapped_column(ForeignKey("work_orders.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    body: Mapped[str] = mapped_column(Text)
    visibility: Mapped[str] = mapped_column(String(10), default="internal")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    author: Mapped[User] = relationship(lazy="joined")


class TimelineEvent(Base):
    """Human-readable lifecycle history for an incident and its work orders."""

    __tablename__ = "timeline_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    incident_id: Mapped[int | None] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    work_order_id: Mapped[int | None] = mapped_column(ForeignKey("work_orders.id", ondelete="CASCADE"), index=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    event_type: Mapped[str] = mapped_column(String(40))
    message: Mapped[str] = mapped_column(Text)
    public: Mapped[bool] = mapped_column(Boolean, default=True)  # visible to the reporting citizen
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)

    actor: Mapped[User | None] = relationship(lazy="joined")


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(40), default="info")
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")
    link: Mapped[str] = mapped_column(String(255), default="")
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class ServiceRequest(Base):
    __tablename__ = "service_requests"
    __table_args__ = (CheckConstraint(f"status IN {sql_in(SERVICE_REQUEST_STATUSES)}", name="ck_service_requests_status"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    ref: Mapped[str] = mapped_column(String(24), unique=True, index=True)
    citizen_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"))
    service_type: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(20), default="submitted")
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    staff_note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    department: Mapped[Department | None] = relationship(lazy="joined")
    citizen: Mapped[User] = relationship(lazy="joined")


class SensorEvent(Base):
    """Readings from infrastructure monitoring. Everything in the demo is SIMULATED and labelled so."""

    __tablename__ = "sensor_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    asset_id: Mapped[int | None] = mapped_column(ForeignKey("assets.id"), index=True)
    kind: Mapped[str] = mapped_column(String(40))
    value: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(16), default="")
    severity: Mapped[str] = mapped_column(String(16), default="info")
    message: Mapped[str] = mapped_column(Text, default="")
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    incident_id: Mapped[int | None] = mapped_column(ForeignKey("incidents.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)

    asset: Mapped[Asset | None] = relationship(lazy="joined")
