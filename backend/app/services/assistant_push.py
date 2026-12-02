"""Proactive assistant messages: the assistant speaks first when something changes on the citizen's report.

The update is appended to the citizen's most recent assistant conversation (in that conversation's language) and
pushed over the WebSocket, so an open chat shows it immediately and voice mode reads it aloud.
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.i18n import assistant_strings
from app.models import Conversation, Incident, Message, User
from app.services.common import queue_event


def _text(lang: str, key: str, **kw) -> str:
    strings = assistant_strings()
    template = strings.get(lang, {}).get(key) or strings["en"][key]
    return template.format(**kw)


def push_update(db: Session, incident: Incident, key: str, **kw) -> None:
    if not incident.reporter_id:
        return
    reporter = db.get(User, incident.reporter_id)
    if not reporter or reporter.role_key != "citizen":
        return
    conv = db.scalar(select(Conversation).where(Conversation.user_id == reporter.id)
                     .order_by(Conversation.updated_at.desc()).limit(1))
    if not conv:
        lang = reporter.profile.preferred_language if reporter.profile else "en"
        conv = Conversation(user_id=reporter.id, language=lang, title=f"Updates on {incident.ref}")
        db.add(conv)
        db.flush()
    text = _text(conv.language, key, ref=incident.ref, **kw)
    msg = Message(conversation_id=conv.id, role="assistant", content=text,
                  payload={"proactive": True, "incident_id": incident.id, "incident_ref": incident.ref,
                           "speech": text.replace("**", ""), "provider": "system", "provider_label": "SAMANVAYA update"})
    db.add(msg)
    db.flush()
    queue_event(db, {reporter.id}, "assistant.message",
                {"conversation_id": conv.id, "message_id": msg.id, "speech": msg.payload["speech"], "incident_id": incident.id})
