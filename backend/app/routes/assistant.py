from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.agent import Assistant
from app.ai.provider import get_provider
from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import get_current_user, rate_limit, require
from app.models import Conversation, Message, User
from app.schemas.serializers import evidence_out, iso
from app.services import evidence as evidence_svc
from app.services.common import commit

router = APIRouter(prefix="/api/assistant", tags=["assistant"], dependencies=[Depends(require("assistant.use"))])


class ConversationIn(BaseModel):
    language: str = Field(default="en", max_length=8)

    @field_validator("language")
    @classmethod
    def _known(cls, v: str) -> str:
        from app.i18n import CODES
        return v if v in CODES else "en"


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    photo_ids: list[int] = Field(default_factory=list, max_length=5)
    via_voice: bool = False
    voice_call: bool = False


class ConfirmReportIn(BaseModel):
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    location_text: str | None = Field(default=None, max_length=255)
    priority: Literal["low", "medium", "high", "critical"] | None = None
    duplicate_of: str | None = Field(default=None, pattern=r"^INC-\d{4}-\d{3,6}$")
    via_voice: bool = False


class ActionDecisionIn(BaseModel):
    approve: bool


def message_out(m: Message) -> dict:
    return {"id": m.id, "role": m.role, "content": m.content, "payload": m.payload or {}, "created_at": iso(m.created_at)}


def _conv(db: Session, user: User, conv_id: int) -> Conversation:
    conv = db.get(Conversation, conv_id)
    if not conv or conv.user_id != user.id:
        raise HTTPException(404, "Conversation not found")
    return conv


def _msg(db: Session, conv: Conversation, mid: int) -> Message:
    m = db.get(Message, mid)
    if not m or m.conversation_id != conv.id:
        raise HTTPException(404, "Message not found")
    return m


@router.get("/status")
def status():
    p = get_provider()
    return {"provider": p.name, "label": p.label, "live_ai": p.live, "model": getattr(p, "model", None) if p.live else None,
            "live_voice": get_settings().gemini_enabled,
            "live_voice_model": get_settings().gemini_live_model,
            "voice": {"browser_speech": True, "server_transcription": p.live,
                      "live_api": False, "note": "Speech-to-text runs in the browser (Web Speech API). With a Gemini key, "
                                                 "recorded audio can also be transcribed server-side by Gemini."}}


@router.get("/conversations")
def conversations(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Conversation).where(Conversation.user_id == user.id).order_by(Conversation.updated_at.desc()).limit(50))
    return [{"id": c.id, "title": c.title, "language": c.language, "updated_at": iso(c.updated_at),
             "message_count": len(c.messages)} for c in rows]


@router.post("/conversations")
def new_conversation(body: ConversationIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conv = Conversation(user_id=user.id, language=body.language or (user.profile.preferred_language if user.profile else "en"))
    db.add(conv)
    commit(db)
    return {"id": conv.id, "title": conv.title, "language": conv.language, "messages": []}


@router.get("/conversations/{conv_id}")
def get_conversation(conv_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conv = _conv(db, user, conv_id)
    return {"id": conv.id, "title": conv.title, "language": conv.language, "messages": [message_out(m) for m in conv.messages]}


@router.patch("/conversations/{conv_id}")
def set_language(conv_id: int, body: ConversationIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conv = _conv(db, user, conv_id)
    conv.language = body.language
    commit(db)
    return {"id": conv.id, "language": conv.language}


@router.post("/conversations/{conv_id}/messages",
             dependencies=[Depends(rate_limit("assistant", "assistant_rate_limit_per_minute"))])
def send_message(conv_id: int, body: MessageIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conv = _conv(db, user, conv_id)
    msg = Assistant(db, user).handle(conv, body.text, body.lat, body.lng, body.photo_ids, body.via_voice, body.voice_call)
    db.refresh(conv)
    return {"message": message_out(msg), "conversation": {"id": conv.id, "title": conv.title}}


@router.post("/conversations/{conv_id}/messages/{mid}/confirm-report")
def confirm_report(conv_id: int, mid: int, body: ConfirmReportIn, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    conv = _conv(db, user, conv_id)
    m = _msg(db, conv, mid)
    overrides = body.model_dump(exclude_none=True)
    if body.via_voice or (m.payload.get("draft") or {}).get("via_voice"):
        overrides["source"] = "voice"
    return Assistant(db, user).confirm_draft(conv, m, overrides)


@router.post("/conversations/{conv_id}/messages/{mid}/cancel-report")
def cancel_report(conv_id: int, mid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conv = _conv(db, user, conv_id)
    Assistant(db, user).cancel_draft(_msg(db, conv, mid))
    return {"ok": True}


@router.post("/conversations/{conv_id}/messages/{mid}/actions/{action_id}")
def decide_action(conv_id: int, mid: int, action_id: str, body: ActionDecisionIn, user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    conv = _conv(db, user, conv_id)
    return Assistant(db, user).confirm_action(conv, _msg(db, conv, mid), action_id, body.approve)


@router.post("/uploads")
async def stage_upload(file: UploadFile = File(...), caption: str = Form(""), user: User = Depends(get_current_user),
                       db: Session = Depends(get_db)):
    """Stage a photo in the conversation. It is attached to an incident/work order only after confirmation."""
    ev = await evidence_svc.save_evidence(db, user, file, kind="photo", caption=caption)
    commit(db)
    return evidence_out(ev)


@router.post("/transcribe", dependencies=[Depends(rate_limit("assistant", "assistant_rate_limit_per_minute"))])
async def transcribe(file: UploadFile = File(...), language: str = Form("en"), user: User = Depends(get_current_user)):
    p = get_provider()
    if not p.live:
        raise HTTPException(501, "Server transcription needs a Gemini API key. Your browser's microphone input still works.")
    data = await file.read(10 * 1024 * 1024 + 1)
    if len(data) > 10 * 1024 * 1024:
        raise HTTPException(413, "Recording is too long.")
    mime = (file.content_type or "audio/webm").split(";")[0]
    if not mime.startswith("audio/"):
        raise HTTPException(415, "Audio files only.")
    try:
        return {"text": p.transcribe(data, mime, language), "provider": p.name}
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"Transcription failed ({e.__class__.__name__}).")
