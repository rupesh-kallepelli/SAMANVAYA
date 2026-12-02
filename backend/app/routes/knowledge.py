from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require
from app.models import Department, KnowledgeDocument, User
from app.schemas.serializers import iso
from app.services import knowledge as svc
from app.services.common import audit, commit

router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])


class SearchIn(BaseModel):
    query: str = Field(min_length=2, max_length=500)
    limit: int = Field(default=5, ge=1, le=10)


def doc_out(d: KnowledgeDocument, full: bool = False) -> dict:
    out = {"id": d.id, "title": d.title, "category": d.category, "source": d.source, "is_official": d.is_official,
           "is_demo_data": d.is_demo_data, "visibility": d.visibility,
           "department": d.department.name if d.department else None, "chunks": len(d.chunks),
           "characters": len(d.content), "created_at": iso(d.created_at)}
    if full:
        out["content"] = d.content
    return out


@router.get("")
def list_docs(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(KnowledgeDocument).where(svc.visible_documents_filter(user)).order_by(KnowledgeDocument.category, KnowledgeDocument.title))
    return [doc_out(d) for d in rows]


@router.get("/{doc_id}")
def get_doc(doc_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    d = db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.id == doc_id, svc.visible_documents_filter(user)))
    if not d:
        raise HTTPException(404, "Document not found")
    return doc_out(d, full=True)


@router.post("/search")
def search(body: SearchIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"results": svc.search(db, user, body.query, body.limit)}


@router.post("/upload")
async def upload(file: UploadFile = File(...), title: str = Form(...), category: str = Form("general"),
                 visibility: Literal["public", "staff", "department"] = Form("public"), is_official: bool = Form(True),
                 source: str = Form(""), department_id: int | None = Form(None),
                 user: User = Depends(require("knowledge.upload")), db: Session = Depends(get_db)):
    data = await file.read(10 * 1024 * 1024 + 1)
    if len(data) > 10 * 1024 * 1024:
        raise HTTPException(413, "Document is larger than 10 MB.")
    text = svc.extract_text(data, file.filename or "")
    if len(text.strip()) < 40:
        raise HTTPException(422, "Could not extract readable text from this document.")
    if visibility == "department":
        department_id = department_id or user.department_id
        if not department_id or not db.get(Department, department_id):
            raise HTTPException(422, "Choose a department for department-only documents.")
    doc = KnowledgeDocument(title=title[:200], category=category[:60], source=source[:200] or file.filename or "",
                            is_official=is_official, visibility=visibility, department_id=department_id,
                            content=text, uploaded_by_id=user.id)
    db.add(doc)
    svc.index_document(db, doc)
    db.flush()
    audit(db, user, "knowledge.upload", "knowledge_document", doc.id, {"title": doc.title, "chunks": len(doc.chunks)})
    commit(db)
    return doc_out(doc)


@router.delete("/{doc_id}")
def delete_doc(doc_id: int, user: User = Depends(require("knowledge.upload")), db: Session = Depends(get_db)):
    d = db.get(KnowledgeDocument, doc_id)
    if not d:
        raise HTTPException(404, "Document not found")
    audit(db, user, "knowledge.delete", "knowledge_document", d.id, {"title": d.title})
    db.delete(d)
    commit(db)
    return {"ok": True}
