"""Data contracts for the after-review pipeline (T0015)."""

from typing import Literal

from pydantic import BaseModel, Field

from brain.plan import RoutinePlan
from brain.schema import Sop


class Breadcrumb(BaseModel):
    """Compact, placeholder-only summary of one segmented task instance (session)."""

    instance_id: str
    summary: str  # <= 140 chars, record values as placeholders
    intent: str  # short verb phrase from the shared vocabulary
    apps: list[str]  # app_class values
    step_keys: list[str]  # semantic tokens from L1, never from the LLM
    duration_s: int
    status: Literal["completed", "abandoned"]
    record_id: str | None = None


class Routine(BaseModel):
    """A repeated completed routine surfaced in the after-review drawer."""

    id: str
    name: str  # <= 60 chars
    summary: str = ""
    step_keys: list[str]  # shared sequence
    instance_ids: list[str]  # >= 2 distinct record IDs
    total_s: int  # total time spent across supporting instances
    offered_live: bool = False
    user_choice: str | None = None  # from the session's pet:choice events


class SopCandidate(BaseModel):
    """Filtered SOP candidate ready for user review / saving."""

    routine_id: str
    sop: Sop | None = None
    plan: RoutinePlan | None = None
    skill_md: str = ""
    removed: list[str] = Field(default_factory=list)
    refused: bool = False
    refusal_reason: str | None = None
    trace_id: str | None = None
