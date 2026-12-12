"""Brain contract (PLAN_Reconciled_V2 §5) plus the run contract between brain/ and executor/.

T0008 owns this file. executor/ (T0010) imports RunPlan, RunHooks types and returns RunReport.
"""

from typing import Literal

from pydantic import Field

from sensor.schema import Model, SourceRecord, Target


class ValueRef(Model):
    kind: Literal["binding", "constant", "generated", "unknown"]
    source: str | None = None  # e.g. "Leads!header=Name"
    transform: str | None = None  # identity | first_name | lower


class Candidate(Model):  # CODE-ONLY detector output
    id: str
    confidence: float
    repetitions: int
    signature: list[str]
    evidence_instance_ids: list[str]
    params: list[dict]
    remaining_entities: list[str]
    matched_skill_id: str | None = None
    match_score: float | None = None
    # T0025: which workflow (docs/multi-workflow.md §3.1-3.2); see mining.workflow_identity
    workflow_key: str | None = None
    workflow_name: str | None = None
    status_field: str | None = None  # the column this workflow marks done, e.g. "CRM"
    status_value: str | None = None  # what it writes there, e.g. "Added"


class Check(Model):
    kind: Literal["target_visible", "field_equals", "url_contains", "state_changed"]
    target: Target | None = None
    field: str | None = None
    value: str | None = None


class Rule(Model):  # evaluated in code, never by an LLM
    id: str
    field: str
    op: Literal["equals", "contains"]
    value_from: str  # e.g. "lead.company"
    added_by: Literal["sop_writer", "user"]
    uses: int = 0
    correct: int = 0


class SopNode(Model):
    id: str
    goal: str
    evidence_event_ids: list[str] = Field(default_factory=list)
    type: Literal["EXECUTE", "DECIDE", "GENERATE"]
    app_class: str | None = None
    domain: str | None = None
    verb: Literal[
        "read_field", "write_field", "focus_app", "navigate",
        "click", "input", "paste", "submit", "wait",
    ] | None = None
    target: Target | None = None
    field: str | None = None
    slot: ValueRef | None = None
    expect: list[Check] = Field(default_factory=list)
    risk: Literal["irreversible"] | None = None
    uncertain: bool = False
    candidates_from: dict | None = None
    rules: list[Rule] = Field(default_factory=list)
    learned_rules: list[Rule] = Field(default_factory=list)
    question: str | None = None
    hint: str | None = None
    max_len: int | None = None


class Subgoal(Model):
    name: str
    nodes: list[SopNode]


class Sop(Model):
    id: str
    version: int
    name: str
    when_to_use: str
    not_for: str
    trigger_apps: list[str]
    trigger_prefix: list[str]
    required_columns: list[str]
    params: list[dict]
    subgoals: list[Subgoal]
    message_template: str
    # T0025: copied from the Candidate when drafted; None in skills saved before
    workflow_key: str | None = None
    workflow_name: str | None = None
    status_field: str | None = None
    status_value: str | None = None


class Preflight(Model):
    run_id: str
    draft_version: int
    drafts: dict[str, str]  # record_id -> message
    issues: list[dict]  # [{record_id, kind: missing_input|duplicate_name, text}]
    recipients: list[dict]  # [{record_id, name, company}]


class Question(Model):
    id: str
    run_id: str
    record_id: str
    node_id: str
    reason: Literal[
        "several_matches",
        "no_match",
        "missing_input",
        "unexpected_screen",
        "budget",
        "safety_check",
    ]
    text: str
    options: list[dict]  # [{id, title, detail, matched: [...], missed: [...]}]
    suggested_option_id: str | None = None
    blocking: bool = False


class RunReport(Model):
    run_id: str
    origin: Literal["recall", "discover"]
    skill_id: str | None
    started: int
    finished: int
    verified_ids: list[str] = Field(default_factory=list)
    failed_ids: list[str] = Field(default_factory=list)
    unknown_ids: list[str] = Field(default_factory=list)
    skipped_ids: list[str] = Field(default_factory=list)
    handed_back_ids: list[str] = Field(default_factory=list)
    questions_asked: int = 0
    rules_used: int = 0
    # per-step {record_id, node_id, ok, via, note}
    results: list[dict] = Field(default_factory=list)
    summary: str = ""
    seconds_saved_estimate: int = 0


# ---- run contract: brain/ -> executor/ ----

class RunPlan(Model):
    run_id: str
    origin: Literal["recall", "discover"]
    sop: Sop
    records: list[SourceRecord]  # approved records only, in order
    drafts: dict[str, str]  # record_id -> final message text
    source_id: str  # where to write Status back, e.g. "excel:leads.xlsx!Leads"


class Progress(Model):
    """One executor step, forwarded to the pet as run:progress."""

    run_id: str
    record_id: str
    name: str  # display name of the record, e.g. "Jan Weber"
    node_id: str
    label: str  # short step label, e.g. "Message"
    # global screen points of the target, for the marble
    screen_point: tuple[float, float] | None = None
    note: str | None = None  # e.g. "used your rule"
    message: str | None = None  # the text typed for this record, shown in the pet
    verified: bool = False  # True on the step that verified this record's outcome
