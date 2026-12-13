"""Deterministic routine mining (rules 1-3, 5, 8): zero LLM calls.

event_token(o)                      -> semantic token "app_class|kind|role:label"
sessionize(observations, gap_ms)    -> list[Session]
prefixspan(sequences, ...)          -> list[Pattern] (closed frequent patterns)
extract_params(pattern, sessions)   -> list[Param]
rank(patterns, sessions)            -> list[RoutineCandidate]
match_prefix(live_tokens, known)    -> PrefixMatch | None
to_candidate(rc, snapshot)          -> brain.schema.Candidate
"""

import hashlib
import re
from dataclasses import dataclass
from dataclasses import field as dc_field
from urllib.parse import urlsplit

from brain.schema import Candidate, Sop
from sensor.schema import Observation, SourceSnapshot

NOISE_KINDS = frozenset({"focus", "idle", "selection", "navigate"})
DEFAULT_ALLOWED_APPS = frozenset({"browser", "spreadsheet", "mail", "chat", "docs"})
DONE_STATUSES = frozenset(
    {"sent", "done", "pending", "in progress", "added", "booked", "posted"}
)  # T0025: CRM, ERP sidecar, notes

# T0025: browser tokens carry the site (`browser@crm|…`), so routines on different sites stay
# apart. Local mock apps by port; any other origin is named host:port.
SITES = {8790: "network", 8791: "crm", 8792: "erp", 3792: "erp", 8793: "hr"}
_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})

_SENSITIVE_RE = re.compile(
    r"\b(password|passwd|passcode|secret|api[-_]?key|cvv|cvc|one[-_]?time[-_]?code)\b",
    re.IGNORECASE,
)
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_URL_RE = re.compile(r"https?://\S+")
_DATA_TESTID_RE = re.compile(r'data-testid=["\']([^"\']+)["\']')


@dataclass
class Session:
    id: str
    observations: list[Observation]
    tokens: list[str]
    start_ts: int
    end_ts: int
    duration_ms: int = 0

    def __post_init__(self) -> None:
        if self.observations and not self.duration_ms:
            self.duration_ms = max(0, self.end_ts - self.start_ts)

    @property
    def duration(self) -> int:
        return self.duration_ms

    @property
    def duration_s(self) -> float:
        return self.duration_ms / 1000.0


@dataclass
class Pattern:
    tokens: list[str]
    support: int
    session_indices: list[int]
    positions: dict[int, list[int]]


@dataclass
class Param:
    name: str
    position: int
    values: list[str] = dc_field(default_factory=list)
    source: str | None = None
    field: str | None = None
    positions: list[int] = dc_field(default_factory=list)


@dataclass
class RoutineCandidate:
    id: str
    pattern: Pattern
    tokens: list[str]
    support: int
    mean_duration_s: float
    score: float
    params: list[Param]
    session_indices: list[int]
    apps: list[str]
    key: str


@dataclass
class PrefixMatch:
    routine: RoutineCandidate | Sop | list[str]
    tokens: list[str]
    matched_len: int
    matched_prefix: list[str]
    index: int
    id: str | None = None


# ---- privacy / password filtering ------------------------------------------------------------


def is_password_observation(o: Observation) -> bool:
    """Return True if the observation touches a password or other sensitive field."""
    if o.text == "[REDACTED]":
        return True
    if o.record_ref and _SENSITIVE_RE.search(str(o.record_ref.get("field", ""))):
        return True
    t = o.target
    if not t:
        return False
    if (t.role or "").lower() == "password":
        return True
    if t.label and _SENSITIVE_RE.search(t.label):
        return True
    hints = t.hints or {}
    if hints.get("sensitive") is True or str(hints.get("type", "")).lower() == "password":
        return True
    ac = str(hints.get("autocomplete", "")).lower()
    if ac.startswith("cc-") or "password" in ac or ac == "one-time-code":
        return True
    return any(
        isinstance(v, str) and _SENSITIVE_RE.search(v)
        for k, v in hints.items()
        if k not in ("row", "col")
    )


# ---- semantic event tokenization (rule 1) ----------------------------------------------------


def _extract_testid(o: Observation) -> str:
    hints = (o.target.hints if o.target else None) or {}
    testid = str(hints.get("testid") or "").strip()
    if testid:
        return testid.lower()
    selector = str(hints.get("selector") or "")
    m = _DATA_TESTID_RE.search(selector)
    return m.group(1).strip().lower() if m else ""


def _looks_like_person_name(text: str) -> bool:
    words = [w for w in text.strip().split() if w]
    if len(words) < 2:
        return False
    cap = sum(1 for w in words if w.isalpha() and w[0].isupper())
    return cap >= 2


def _mask_label(o: Observation, raw_label: str) -> str:
    ref_field = str((o.record_ref or {}).get("field") or "").strip()
    role = (o.target.role if o.target else "").lower()
    if ref_field and (o.app.app_class == "spreadsheet" or role == "cell"):
        return f"<{ref_field}>"
    label = raw_label.strip()
    if not label:
        return ""
    if o.text and len(o.text.strip()) >= 2:
        label = re.sub(re.escape(o.text.strip()), "<value>", label, flags=re.IGNORECASE)
    label = _EMAIL_RE.sub("<email>", label)
    label = _URL_RE.sub("<url>", label)
    if role in ("link", "listitem") and (" · " in label or _looks_like_person_name(label)):
        return "<item>"
    if role == "cell" and _looks_like_person_name(label):
        return "<value>"
    if o.kind in ("copy", "paste") and o.value_shape in ("name", "email") and role == "cell":
        return f"<{o.value_shape}>"
    label = re.sub(r"\d", "#", label)
    parts = re.split(r"(<[^<>]+>)", label)
    masked = "".join(p if p.startswith("<") else p.lower() for p in parts)
    return re.sub(r"\s+", " ", masked).strip()[:40]


def site_of(url: str | None) -> str | None:
    """T0025: the site name of a page (`crm`, `network`, …), host:port for unknown origins."""
    if not url:
        return None
    try:
        u = urlsplit(url)
        host, port = (u.hostname or "").lower(), u.port
    except ValueError:
        return None
    if not host:
        return None
    if host in _LOCAL_HOSTS and port in SITES:
        return SITES[port]
    return f"{host}:{port}" if port else host


def token_app(tok: str) -> str:
    """T0025: the app class of a token, without the site (`browser@crm|…` -> `browser`)."""
    return tok.split("|", 1)[0].split("@", 1)[0]


def token_site(tok: str) -> str | None:
    """T0025: the site of a browser token (`browser@crm|…` -> `crm`), else None."""
    app = tok.split("|", 1)[0]
    return app.split("@", 1)[1] if "@" in app else None


def canon_tokens(tokens: list[str]) -> list[str]:
    """Tokens saved before paste and typing were one step: a browser paste is a text_commit, and
    the commit that follows a paste into the same field is the same step."""
    out: list[str] = []
    for t in tokens:
        app, _, rest = t.partition("|")
        if token_app(app) != "spreadsheet" and rest.startswith("paste|"):
            t = f"{app}|text_commit|{rest[len('paste|') :]}"
        if not out or out[-1] != t:
            out.append(t)
    return out


SUBMIT_TRIGGER_MS = 1000


def _submit_triggers(obs: list[Observation]) -> set[str]:
    """The Enter key or the button click that fired a form submit is that submit: one step,
    however the person triggered it (ids of the trigger events to drop)."""
    out: set[str] = set()
    for i, o in enumerate(obs):
        if o.kind != "submit":
            continue
        for j in (i - 1, i + 1):
            if not 0 <= j < len(obs):
                continue
            t = obs[j]
            near = abs(t.ts - o.ts) <= SUBMIT_TRIGGER_MS and t.app == o.app
            enter = t.kind == "key_command" and (t.key or "").lower() in ("enter", "return")
            button = t.kind == "click" and t.target is not None and t.target.role == "button"
            if near and (enter or button):
                out.add(t.id)
    return out


def _same_value_entry(prev: Observation, o: Observation) -> bool:
    """A paste fires its own commit on blur: the same field, the same value, one step."""
    return (
        prev.kind == "paste"
        and o.kind == "text_commit"
        and prev.app == o.app
        and prev.target == o.target
    )


def event_token(o: Observation, site: str | None = None) -> str:
    """Build a value-free semantic token `app_class|kind|role:label` from DOM/AX targets only.
    T0025: a browser token is `browser@<site>|…` when the page's site is known (`site` is the
    fallback for an observation without a url)."""
    if is_password_observation(o):
        return ""
    app = o.app.app_class
    kind = o.kind
    if app == "browser" and (s := site_of(o.url) or site):
        app = f"browser@{s}"
    if kind == "outcome":
        state = str((o.outcome or {}).get("state", "unknown")).strip().lower()
        return f"{app}|outcome|outcome:{state}"
    if kind == "paste" and app != "spreadsheet":
        kind = "text_commit"  # pasted or typed, the field got the value: one step (canon_tokens)

    role = (o.target.role if o.target else "").strip().lower()
    if not role and kind == "key_command":
        role = "key"

    testid = _extract_testid(o)
    if testid and role in ("link", "listitem") and "-" in testid:
        testid = testid.split("-", 1)[0] + "-<item>"  # result-p-anna-keller: one item of a list
    label_part = testid if testid else _mask_label(o, o.target.label if o.target else "")
    if kind == "key_command" and o.key:
        key_norm = o.key.strip().lower()
        label_part = f"{label_part}+{key_norm}" if label_part else key_norm
    return f"{app}|{kind}|{role}:{label_part}"


# ---- sessionization (rule 2) -----------------------------------------------------------------


def _is_completed_outcome(o: Observation) -> bool:
    if o.kind != "outcome":
        return False
    state = (o.outcome or {}).get("state", "verified")
    return state == "verified"


BLUR_MS = 300


def _commit_before_click(obs: list[Observation]) -> list[Observation]:
    """A field's text_commit fires on blur, i.e. when the next thing is clicked, and can be stamped
    just after that click. It belongs before it, so two rounds tokenize in the same order."""
    out = list(obs)
    for i in range(len(out) - 1):
        a, b = out[i], out[i + 1]
        if (
            a.kind == "click"
            and b.kind == "text_commit"
            and a.app.app_class == b.app.app_class
            and 0 <= b.ts - a.ts <= BLUR_MS
            and a.target != b.target
        ):
            out[i], out[i + 1] = b, a
    return out


def _record_of(o: Observation) -> str | None:
    rid = (o.record_ref or {}).get("record_id")
    return str(rid) if rid else None


def _closes_round(o: Observation, cur_obs: list[Observation]) -> bool:
    """A sheet write (text_commit with a field) on the record this session worked on."""
    if o.kind != "text_commit" or not (o.record_ref or {}).get("field"):
        return False
    rid = _record_of(o)
    return bool(rid) and rid in {_record_of(x) for x in cur_obs}


def sessionize(
    observations: list[Observation],
    gap_ms: int = 30000,
    allowed_apps: set[str] | frozenset[str] | None = None,
) -> list[Session]:
    """Segment an observation stream into sessions at idle gaps and app-switch boundaries."""
    kept = [
        o
        for o in observations
        if o.actor == "human" and o.kind not in NOISE_KINDS and not is_password_observation(o)
    ]
    kept.sort(key=lambda o: (o.ts, o.id))
    kept = _commit_before_click(kept)
    triggers = _submit_triggers(kept)
    kept = [o for o in kept if o.id not in triggers]
    if not kept:
        return []

    sessions: list[Session] = []
    cur_obs: list[Observation] = []
    cur_tokens: list[str] = []
    start_app: str | None = None
    has_outcome = False
    closing = False
    last_site: str | None = None  # T0025: for browser events without a url

    def flush() -> None:
        nonlocal cur_obs, cur_tokens, start_app, has_outcome, closing
        if not cur_obs:
            return
        idx = len(sessions) + 1
        sessions.append(
            Session(
                id=f"s-{idx}",
                observations=cur_obs,
                tokens=cur_tokens,
                start_ts=cur_obs[0].ts,
                end_ts=cur_obs[-1].ts,
                duration_ms=max(0, cur_obs[-1].ts - cur_obs[0].ts),
            )
        )
        cur_obs = []
        cur_tokens = []
        start_app = None
        has_outcome = False
        closing = False

    for o in kept:
        if o.app.app_class == "browser":
            last_site = site_of(o.url) or last_site
        tok = event_token(o, last_site)
        if not tok:
            continue
        cur_app = o.app.app_class
        if cur_obs and _same_value_entry(cur_obs[-1], o):
            continue  # the paste already is this step
        if cur_obs:
            prev = cur_obs[-1]
            prev_app = prev.app.app_class
            idle_cut = (o.ts - prev.ts) >= gap_ms
            switched_app = cur_app != prev_app
            returned_after_outcome = switched_app and has_outcome and cur_app == start_app
            # the round's own bookkeeping (Status = Sent on the same record) still belongs to it;
            # the next event after that bookkeeping starts a new session
            if returned_after_outcome and not idle_cut and _closes_round(o, cur_obs):
                cur_obs.append(o)
                cur_tokens.append(tok)
                closing = True
                continue
            if idle_cut or returned_after_outcome or closing:
                flush()

        if not cur_obs:
            start_app = cur_app
        cur_obs.append(o)
        cur_tokens.append(tok)
        if _is_completed_outcome(o):
            has_outcome = True

    flush()
    return sessions


# ---- PrefixSpan (rule 3) ---------------------------------------------------------------------


def _is_subsequence(small: tuple[str, ...] | list[str], big: tuple[str, ...] | list[str]) -> bool:
    if len(small) > len(big):
        return False
    it = iter(big)
    return all(tok in it for tok in small)


def prefixspan(
    sequences: list[list[str]],
    min_support: int = 2,
    min_len: int = 3,
    max_gap: int | None = None,
) -> list[Pattern]:
    """Mine closed frequent sequential patterns via projected databases."""
    if not sequences or len(sequences) < min_support:
        return []
    min_support = max(1, min_support)
    min_len = max(1, min_len)

    # raw_patterns: list of (prefix_tuple, support, sid -> positions_tuple)
    raw_patterns: list[tuple[tuple[str, ...], int, dict[int, tuple[int, ...]]]] = []

    def canonical_by_sid(
        proj_db: list[tuple[int, tuple[int, ...]]],
    ) -> dict[int, tuple[int, ...]]:
        best: dict[int, tuple[int, ...]] = {}
        for sid, pos_tuple in proj_db:
            if sid not in best or pos_tuple < best[sid]:
                best[sid] = pos_tuple
        return best

    def expand(prefix: tuple[str, ...], proj_db: list[tuple[int, tuple[int, ...]]]) -> None:
        by_sid = canonical_by_sid(proj_db)
        support = len(by_sid)
        if support < min_support:
            return
        if len(prefix) >= min_len:
            raw_patterns.append((prefix, support, by_sid))

        # T0025: every supporting round continues with the same step -> any pattern that skips
        # it is contained in one that takes it, with the same sessions (not closed). Expand only
        # with that step: two identical 17-step form rounds no longer enumerate 2^17 subsequences.
        if max_gap is None and len(proj_db) == support:
            nexts = {
                sequences[sid][pos[-1] + 1] if pos[-1] + 1 < len(sequences[sid]) else None
                for sid, pos in proj_db
            }
            if len(nexts) == 1 and (only := nexts.pop()) is not None:
                expand((*prefix, only), [(sid, (*pos, pos[-1] + 1)) for sid, pos in proj_db])
                return

        # Collect frequent next items within the projected suffix window.
        item_sids: dict[str, set[int]] = {}
        for sid, pos_tuple in proj_db:
            seq = sequences[sid]
            start = pos_tuple[-1] + 1
            end = len(seq) if max_gap is None else min(len(seq), start + max_gap + 1)
            seen_in_entry: set[str] = set()
            for p in range(start, end):
                tok = seq[p]
                if tok not in seen_in_entry:
                    seen_in_entry.add(tok)
                    item_sids.setdefault(tok, set()).add(sid)

        for tok, sids in item_sids.items():
            if len(sids) < min_support:
                continue
            next_proj: list[tuple[int, tuple[int, ...]]] = []
            seen_end: set[tuple[int, int]] = set()
            for sid, pos_tuple in proj_db:
                seq = sequences[sid]
                start = pos_tuple[-1] + 1
                end = len(seq) if max_gap is None else min(len(seq), start + max_gap + 1)
                for p in range(start, end):
                    if seq[p] == tok:
                        if (sid, p) not in seen_end:
                            seen_end.add((sid, p))
                            next_proj.append((sid, (*pos_tuple, p)))
                        if max_gap is None:
                            break  # earliest position dominates all later positions
            expand((*prefix, tok), next_proj)

    # Initial 1-item frequent prefixes
    first_sids: dict[str, set[int]] = {}
    for sid, seq in enumerate(sequences):
        for tok in set(seq):
            first_sids.setdefault(tok, set()).add(sid)

    for tok, sids in first_sids.items():
        if len(sids) < min_support:
            continue
        init_proj: list[tuple[int, tuple[int, ...]]] = []
        for sid, seq in enumerate(sequences):
            if sid not in sids:
                continue
            for p, item in enumerate(seq):
                if item == tok:
                    init_proj.append((sid, (p,)))
                    if max_gap is None:
                        break
        expand((tok,), init_proj)

    # Filter to closed frequent sequential patterns: no strict super-pattern with equal support.
    closed: list[Pattern] = []
    # Sort longer patterns first to make closedness checks fast and output deterministic.
    raw_patterns.sort(key=lambda item: (-len(item[0]), -item[1], item[0]))
    # A super-pattern with equal support is supported by exactly the same sessions (its sessions
    # are a subset of ours), so only patterns with the same session set need comparing. T0025: a
    # 16-step form routine next to another routine took seconds when compared against everything.
    by_sessions: dict[frozenset[int], list[tuple[str, ...]]] = {}
    for pref, sup, by_sid in raw_patterns:
        group = by_sessions.setdefault(frozenset(by_sid), [])
        is_closed = not any(
            len(other) > len(pref) and _is_subsequence(pref, other) for other in group
        )
        group.append(pref)
        if is_closed:
            s_indices = sorted(by_sid.keys())
            closed.append(
                Pattern(
                    tokens=list(pref),
                    support=sup,
                    session_indices=s_indices,
                    positions={sid: list(by_sid[sid]) for sid in s_indices},
                )
            )
    return closed


# ---- Parameter extraction (rule 3) -----------------------------------------------------------


def _build_clip_map(sessions: list[Session]) -> dict[str, tuple[str | None, str]]:
    """Map clip_hash -> (bound_field, raw_value) from copy observations."""
    clips: dict[str, tuple[str | None, str]] = {}
    for s in sessions:
        for o in s.observations:
            if is_password_observation(o):
                continue
            if o.kind == "copy" and o.clip_hash:
                fld = (o.record_ref or {}).get("field")
                raw = o.text or (o.target.label if o.target else None) or ""
                clips[o.clip_hash] = (str(fld) if fld else None, raw)
    return clips


def _raw_value_and_field(
    o: Observation, clips: dict[str, tuple[str | None, str]]
) -> tuple[str, str | None, str | None]:
    """Return (raw_value, bound_field, source_id) for one observation."""
    if is_password_observation(o):
        return "", None, None
    ref = o.record_ref or {}
    fld = str(ref["field"]) if ref.get("field") else None
    src_id = str(ref["source_id"]) if ref.get("source_id") else None

    if o.kind == "copy":
        raw = o.text or (o.target.label if o.target else None) or ""
        return raw, fld, src_id
    if o.kind == "paste":
        clip_field, clip_val = clips.get(o.clip_hash or "", (None, ""))
        raw = o.text or clip_val or ""
        return raw, fld or clip_field, src_id
    if o.kind == "text_commit":
        raw = o.text if o.text is not None else ((o.target.label if o.target else None) or "")
        return raw, fld, src_id
    if fld:
        raw = o.text or (o.target.label if o.target else None) or ""
        return raw, fld, src_id
    raw = (o.target.label if o.target else None) or o.text or ""
    return raw, None, src_id


def _param_source(field_name: str | None, source_ids: list[str]) -> str:
    if field_name:
        sheet = "Sheet"
        for sid in source_ids:
            if "!" in sid:
                sheet = sid.split("!", 1)[1]
                break
        return f"{sheet}!header={field_name}"
    return "observed"


def extract_params(pattern: Pattern, sessions: list[Session]) -> list[Param]:
    """Compare masked raw values across supporting sessions; varying values become parameters."""
    clips = _build_clip_map(sessions)
    params: list[Param] = []
    by_field: dict[str, Param] = {}
    anon_idx = 0

    for pos_idx in range(len(pattern.tokens)):
        raw_vals: list[str] = []
        fields: list[str] = []
        source_ids: list[str] = []
        for sid in pattern.session_indices:
            obs_idx = pattern.positions[sid][pos_idx]
            o = sessions[sid].observations[obs_idx]
            raw, fld, src_id = _raw_value_and_field(o, clips)
            raw_vals.append(raw.strip())
            if fld:
                fields.append(fld)
            if src_id:
                source_ids.append(src_id)

        distinct = {v for v in raw_vals if v}
        if len(distinct) <= 1:
            continue  # same everywhere -> constant

        bound_field = fields[0] if fields else None
        if bound_field:
            if bound_field in by_field:
                if pos_idx not in by_field[bound_field].positions:
                    by_field[bound_field].positions.append(pos_idx)
                continue
            p = Param(
                name=bound_field,
                position=pos_idx,
                values=raw_vals,
                source=_param_source(bound_field, source_ids),
                field=bound_field,
                positions=[pos_idx],
            )
            by_field[bound_field] = p
            params.append(p)
        else:
            anon_idx += 1
            params.append(
                Param(
                    name=f"param_{anon_idx}",
                    position=pos_idx,
                    values=raw_vals,
                    source="observed",
                    field=None,
                    positions=[pos_idx],
                )
            )
    return params


# ---- Ranking & matching (rule 5) -------------------------------------------------------------


def _routine_key(tokens: list[str]) -> str:
    return hashlib.sha1("\n".join(tokens).encode()).hexdigest()[:12]


def rank(patterns: list[Pattern], sessions: list[Session]) -> list[RoutineCandidate]:
    """Score patterns by support * mean_duration_s and drop subsets of higher-ranked ones."""
    scored: list[RoutineCandidate] = []
    for pat in patterns:
        durs = [sessions[i].duration_s for i in pat.session_indices if 0 <= i < len(sessions)]
        mean_dur = (sum(durs) / len(durs)) if durs else 0.0
        score = pat.support * mean_dur
        apps: list[str] = []
        for tok in pat.tokens:
            app = token_app(tok)
            if app and app not in apps:
                apps.append(app)
        key = _routine_key(pat.tokens)
        scored.append(
            RoutineCandidate(
                id=f"cand-{key}",
                pattern=pat,
                tokens=list(pat.tokens),
                support=pat.support,
                mean_duration_s=mean_dur,
                score=score,
                params=extract_params(pat, sessions),
                session_indices=list(pat.session_indices),
                apps=apps,
                key=key,
            )
        )

    scored.sort(key=lambda rc: (-rc.score, -len(rc.tokens), -rc.support, rc.key))

    kept: list[RoutineCandidate] = []
    for rc in scored:
        if any(_is_subsequence(rc.tokens, hi.tokens) for hi in kept):
            continue
        kept.append(rc)
    return kept


def _known_tokens_and_id(item: RoutineCandidate | Sop | list[str]) -> tuple[list[str], str | None]:
    if isinstance(item, RoutineCandidate):
        return item.tokens, item.id
    if isinstance(item, Sop):
        return canon_tokens(list(item.trigger_prefix)), item.id  # skills saved before the merge
    if isinstance(item, (list, tuple)):
        return list(item), None
    if isinstance(item, dict):
        toks = item.get("tokens") or item.get("trigger_prefix") or []
        return list(toks), item.get("id")
    return [], None


def match_prefix(
    live_tokens: list[str],
    known: list[RoutineCandidate | Sop | list[str]],
    k_min: int = 2,
    k_max: int = 3,
) -> PrefixMatch | None:
    """Offer when the last k (k_min..k_max) live tokens uniquely match a known routine prefix."""
    if not live_tokens or not known:
        return None
    upper = min(k_max, len(live_tokens))
    for k in range(upper, k_min - 1, -1):
        suffix = live_tokens[-k:]
        hits: list[PrefixMatch] = []
        for idx, item in enumerate(known):
            toks, rid = _known_tokens_and_id(item)
            if len(toks) >= k and toks[:k] == suffix:
                hits.append(
                    PrefixMatch(
                        routine=item,
                        tokens=toks,
                        matched_len=k,
                        matched_prefix=list(suffix),
                        index=idx,
                        id=rid,
                    )
                )
        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            return None  # tie -> stay quiet
    return None


# ---- Adapter to brain.schema.Candidate -------------------------------------------------------


# ---- Workflow identity (T0025) ---------------------------------------------------------------

_VERIFIED_TAIL = "|outcome|outcome:verified"
_SHEET_WRITE_RE = re.compile(r"^spreadsheet\|text_commit\|cell:<(.+)>$")


def _source_of(source_id: str | None) -> tuple[str, str]:
    """(kind, display name) of a record source: excel:leads.xlsx!Leads -> (sheet, Leads)."""
    sid = source_id or ""
    if sid.startswith("notes:"):
        return "notes", sid[len("notes:") :] or "Notes"
    if sid.startswith("pdf:"):
        base = sid[len("pdf:") :].rstrip("/").rsplit("/", 1)[-1] or "invoices"
        return "pdf", base.replace("_", " ").replace("-", " ").title()
    if "!" in sid:
        return "sheet", sid.split("!", 1)[1]
    if sid:
        stem = sid.split(":", 1)[-1].rsplit("/", 1)[-1].rsplit(".", 1)[0]
        return "sheet", stem.replace("_", " ").title()
    return "source", "Records"


def _site_display(site: str) -> str:
    return site.upper() if len(site) <= 3 and site.isalpha() else site


def is_done(value: str | None, status_value: str | None = None) -> bool:
    v = (value or "").strip().lower()
    return bool(v) and (v in DONE_STATUSES or v == (status_value or "").strip().lower())


def workflow_identity(rc: RoutineCandidate, sessions: list[Session] | None = None) -> dict:
    """T0025: which workflow a routine is (docs/multi-workflow.md §3.1, §3.2).

    workflow_key  = source kind | destination site | last consequential step ("sheet|crm|submit|…")
    workflow_name = "<Source> → <Destination>" ("Leads → CRM")
    status_field  = the column of the final sheet write that is the same in every round ("CRM")
    status_value  = what that write put there ("Added"); both None without such a write
    """
    toks = rc.tokens
    sessions = sessions or []
    source_id = None
    for i in rc.session_indices:
        if 0 <= i < len(sessions):
            source_id = next(
                (
                    str(o.record_ref["source_id"])
                    for o in sessions[i].observations
                    if (o.record_ref or {}).get("source_id")
                ),
                None,
            )
            if source_id:
                break
    kind, source_name = _source_of(source_id)

    end = next((i for i, t in enumerate(toks) if t.endswith(_VERIFIED_TAIL)), len(toks))
    site, action = None, None
    for t in reversed(toks[:end]):
        if token_site(t) is None:
            continue
        site = site or token_site(t)
        if t.split("|")[1] in ("submit", "click"):
            action = t.split("|", 1)[1]
            break
    if site is None:
        site = next((token_site(t) for t in reversed(toks) if token_site(t)), None)

    status_field = status_value = None
    param_pos = {pos for p in rc.params for pos in (p.positions or [p.position])}
    for pos in range(len(toks) - 1, end, -1):
        m = _SHEET_WRITE_RE.match(toks[pos])
        if not m or pos in param_pos:
            continue
        status_field = m.group(1)
        for i in rc.session_indices:
            if 0 <= i < len(sessions) and i in rc.pattern.positions:
                o = sessions[i].observations[rc.pattern.positions[i][pos]]
                status_value = (o.text or "").strip() or None
                break
        break

    key = name = None
    if site:
        key = f"{kind}|{site}|{action or 'outcome'}"
        name = f"{source_name} → {_site_display(site)}"
    return {
        "workflow_key": key,
        "workflow_name": name,
        "status_field": status_field,
        "status_value": status_value,
    }


def _eligible_records(
    snapshot: SourceSnapshot | None,
    exclude: set[str],
    status_field: str | None = None,
    status_value: str | None = None,
) -> list[str]:
    """Records not done yet. T0025: with a status_field, only that column counts (a lead Sent by
    outreach is still open for the CRM); without one, the record's Status as before."""
    if not snapshot:
        return []
    want = (status_field or "").strip().lower()
    out: list[str] = []
    for r in snapshot.records:
        if want:
            value = next((v for k, v in r.fields.items() if k.strip().lower() == want), "")
        else:
            value = r.status or next(
                (v for k, v in r.fields.items() if k.strip().lower() == "status"), ""
            )
        if r.id in exclude or is_done(value, status_value):
            continue
        out.append(r.id)
    return out


def to_candidate(
    rc: RoutineCandidate,
    snapshot: SourceSnapshot | None = None,
    sessions: list[Session] | None = None,
    matched_skill_id: str | None = None,
    match_score: float | None = None,
) -> Candidate:
    """Convert a RoutineCandidate into brain.schema.Candidate for gate/offer compatibility."""
    seen_records: set[str] = set()
    evidence_ids: list[str] = []
    for idx in rc.session_indices:
        if sessions and 0 <= idx < len(sessions):
            s = sessions[idx]
            evidence_ids.append(s.id)
            for o in s.observations:
                rid = (o.record_ref or {}).get("record_id")
                if rid:
                    seen_records.add(str(rid))
        else:
            evidence_ids.append(f"s-{idx + 1}")

    confidence = round(min(1.0, 0.8 + 0.05 * rc.support), 3)
    ident = workflow_identity(rc, sessions)  # T0025
    return Candidate(
        id=rc.id,
        confidence=confidence,
        repetitions=rc.support,
        signature=list(rc.tokens),
        evidence_instance_ids=evidence_ids,
        params=[{"name": p.name, "source": p.source or "observed"} for p in rc.params],
        remaining_entities=_eligible_records(
            snapshot, seen_records, ident["status_field"], ident["status_value"]
        ),
        matched_skill_id=matched_skill_id,
        match_score=match_score,
        **ident,
    )
