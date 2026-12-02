"""Structured outputs the AI layer must produce. Everything is validated before it touches the database."""
from typing import Literal

from pydantic import BaseModel, Field

from app.models.constants import INCIDENT_CATEGORIES

Category = Literal[tuple(INCIDENT_CATEGORIES)]  # type: ignore[valid-type]  # single source of truth
Priority = Literal["low", "medium", "high", "critical"]
Intent = Literal["report_issue", "status_query", "knowledge_question", "service_request", "staff_action", "greeting", "other"]


class ExtractedIssue(BaseModel):
    category: Category
    description: str = Field(description="One short sentence describing this specific issue")
    confidence: float = Field(ge=0, le=1)


class MessageAnalysis(BaseModel):
    intent: Intent
    language: str = Field(description="ISO 639-1 code of the user's language, e.g. en, hi, te")
    issues: list[ExtractedIssue] = Field(default_factory=list)
    location_text: str = Field(default="", description="Location exactly as described by the user, empty if none")
    location_english: str = Field(default="", description="The same location rendered in English/Latin script (for map lookup), empty if none")
    uses_home_location: bool = Field(default=False, description="True if the user says 'my street', 'near my house' etc.")
    priority: Priority = "medium"
    priority_reason: str = ""
    safety_hazards: list[str] = Field(default_factory=list)
    title: str = Field(default="", description="Short neutral incident title, max 80 characters")
    incident_ref: str = Field(default="", description="Incident reference like INC-2026-00012 if mentioned")
    clarification_question: str = Field(default="", description="Question to ask if essential info is missing")
    confirmation: Literal["yes", "no", "none"] = Field(default="none", description="If the assistant just asked a yes/no question (e.g. 'shall I submit?'), whether this message answers yes or no; otherwise none")


class ToolCallRecord(BaseModel):
    tool: str
    arguments: dict
    status: str
    summary: str = ""
    duration_ms: int = 0
