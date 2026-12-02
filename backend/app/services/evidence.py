"""Secure file uploads: size limit, magic-byte type check, random storage names, hashes."""
import hashlib
import uuid

from fastapi import HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Evidence, User, WorkOrder
from app.services.access import is_assignee, manages_department
from app.services.common import audit, queue_event, stakeholders, timeline

SIGNATURES = {
    b"\xff\xd8\xff": ("image/jpeg", ".jpg"),
    b"\x89PNG\r\n\x1a\n": ("image/png", ".png"),
    b"%PDF-": ("application/pdf", ".pdf"),
}


def sniff(data: bytes) -> tuple[str, str] | None:
    for sig, info in SIGNATURES.items():
        if data.startswith(sig):
            return info
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", ".webp"
    return None


async def read_upload(file: UploadFile, allow_pdf: bool = True) -> tuple[bytes, str, str]:
    s = get_settings()
    data = await file.read(s.max_upload_mb * 1024 * 1024 + 1)
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"File is larger than {s.max_upload_mb} MB.")
    if not data:
        raise HTTPException(422, "The file is empty.")
    kind = sniff(data)
    if not kind or (kind[0] == "application/pdf" and not allow_pdf):
        raise HTTPException(415, "Only JPEG, PNG, WebP photos" + (" or PDF documents" if allow_pdf else "") + " are accepted.")
    return data, kind[0], kind[1]


def store_bytes(data: bytes, ext: str) -> str:
    s = get_settings()
    s.upload_dir.mkdir(parents=True, exist_ok=True)
    name = uuid.uuid4().hex + ext
    (s.upload_dir / name).write_bytes(data)
    return name


async def save_evidence(db: Session, actor: User, file: UploadFile, *, work_order: WorkOrder | None = None,
                        incident_id: int | None = None, kind: str = "photo", caption: str = "",
                        lat: float | None = None, lng: float | None = None, via_ai: bool = False) -> Evidence:
    if work_order is not None:
        if not actor.can("evidence.upload") or not (is_assignee(actor, work_order) or manages_department(actor, work_order.department_id)):
            raise HTTPException(403, "Only the assigned team can upload evidence for this work order.")
        if work_order.status in {"completed", "cancelled"}:
            raise HTTPException(409, "This work order is closed.")
    if kind not in {"photo", "before", "after", "document"}:
        raise HTTPException(422, "Invalid evidence type.")
    data, mime, ext = await read_upload(file)
    ev = Evidence(work_order_id=work_order.id if work_order else None,
                  incident_id=incident_id or (work_order.incident_id if work_order else None),
                  uploaded_by_id=actor.id, kind=kind, file_name=(file.filename or "upload")[:200],
                  stored_name=store_bytes(data, ext), mime_type=mime, size_bytes=len(data),
                  sha256=hashlib.sha256(data).hexdigest(), caption=caption[:500], lat=lat, lng=lng)
    db.add(ev)
    db.flush()
    if work_order is not None:
        timeline(db, f"{actor.display_name} uploaded {kind} evidence" + (f": {caption}" if caption else "."),
                 "evidence", actor, incident_id=ev.incident_id, work_order_id=work_order.id, public=False)
        queue_event(db, stakeholders(db, work_order=work_order), "work_order.updated", {"id": work_order.id})
    audit(db, actor, "evidence.upload", "evidence", ev.id, {"work_order": work_order.ref if work_order else None,
                                                             "sha256": ev.sha256, "kind": kind}, via_ai)
    return ev
