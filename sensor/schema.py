"""Observation contract (PLAN_Reconciled_V2 §5). Shared by sensor/ (writes) and brain/ (reads).

Changing a field here is a cross-task change: T0007 owns the file, agree with T0008 and T0010 first.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


class Model(BaseModel):
    """camelCase on the wire, snake_case in Python."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


AppClass = Literal["browser", "spreadsheet", "mail", "chat", "docs", "other"]


class AppRef(Model):
    bundle_id: str  # "com.google.Chrome", "com.microsoft.Excel"
    name: str
    app_class: AppClass


class Target(Model):
    role: str  # button, textfield, link, cell, listitem, tab, other
    label: str | None = None  # accessible name / visible text, max 80 chars
    landmark: str | None = None  # enclosing form/pane/heading
    hints: dict | None = None  # optional driver hints: {selector?, testid?, ax_path?, field?}
    via: Literal["dom", "app", "ax", "vision"]


ObsKind = Literal[
    "focus", "click", "text_commit", "key_command", "copy", "paste",
    "selection", "navigate", "submit", "outcome", "idle",
]


class Observation(Model):
    id: str
    ts: int  # ms since epoch
    session_id: str
    actor: Literal["human", "agent"]  # agent observations go to verification only
    kind: ObsKind
    app: AppRef
    context_id: str  # session-scoped tab, window, or workbook context
    url: str | None = None
    doc_ref: str | None = None
    target: Target | None = None
    text: str | None = None  # redacted, max 200 chars
    clip_hash: str | None = None  # session-keyed digest linking copy -> paste
    value_shape: Literal["name", "email", "url", "number", "text"] | None = None
    key: str | None = None  # commands only: Cmd+C/V/S/Z, Enter, Tab, Esc
    record_ref: dict | None = None  # {source_id, record_id, field, row?} from any SourceAdapter
    click_crop: str | None = None
    frame_id: str | None = None
    outcome: dict | None = None  # {state: verified|failed|unknown, record_id, evidence}


class Scope(Model):
    """What the user allowed the pet to watch. Everything else produces zero observations."""

    workbook: str | None = None  # Excel workbook name, e.g. "leads.xlsx"
    sheet: str | None = None
    origins: list[str] = []  # allowlisted web origins, e.g. ["http://127.0.0.1:8790"]


class SourceRecord(Model):
    id: str  # stable record id (LeadID column if present, else row number)
    row: int
    fields: dict[str, str]  # header name -> cell text
    status: str | None = None


class SourceSnapshot(Model):
    source_id: str  # e.g. "excel:leads.xlsx!Leads"
    revision: str
    columns: list[str]
    records: list[SourceRecord]
