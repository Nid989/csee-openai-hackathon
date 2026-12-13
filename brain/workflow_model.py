# ruff: noqa: E501  (T0032 first cut, moved from brain/prototypes/workflow_model_PROTOTYPE.py on the t0032 branch; wrap later)
"""Recognise stored workflows live (T0032): computed evidence instead of hand-set points.

The workflows are data: recipes/apps/*.json (an app and its screens, in the terms the sensors emit) and
recipes/workflows/*.json (sources, targets, fields, steps). Nothing here knows about invoices.

    M = Model(open_db(background, load_spec("recipes")))
    live = Live(M, seq_gate=True, decider=RealDecider(M))
    live.feed({"t": 3.2, "kind": "window", "bundle": ..., "title": ..., "url": ...})   # also ax_tree, ax_value, ax_click, os_*
    live.p            -> {"none": .., "other": .., "<workflow id>": ..}   probabilities, sum 1
    live.candidates() -> every stored workflow that still matches
    live.offered      -> (t, workflow id) of the latest workflow that passed offer_at with the required steps in order

hypotheses: none | other (form work that is no stored workflow) | each stored workflow. Each event is one token;
P(token | hypothesis) comes from the workflow records and from background rates measured in a real recording.
The simulation and its results are in the prototype file named above.
"""

import json
import math
import re
import sqlite3
from pathlib import Path

SHAPE_NAMES = ["money", "date", "iban", "email", "phone", "code", "name", "text", "choice"]  # choice = picked from a dropdown
# The only free numbers left. Each has a meaning and can be measured from recordings later.
PARAMS = dict(interrupt_share=0.2,      # share of events inside a workflow that are something else (Slack, mail)
              other_form_work=0.3,      # form work that is no stored workflow, relative to all stored workflows
              stay_factor=4,            # a workflow hypothesis fades with time constant stay_factor x typical duration
              recent_s=300, paste_link_s=10,
              show_at=0.10, candidate_at=0.10, offer_at=0.80, hours_per_week=40)  # @Duysburg 13.12: Assist me on = the person wants suggestions: the list shows as soon as a workflow is a candidate (was 0.69), the offer card from 80 % (was 95 %; a wrong offer costs one X)
BG_DEFAULT = dict(measured=False, revisit=0.7, n_new=60, new_class={}, n_text=60, shape={}, n_paste=8, paste_src={}, tab=5, enter=20, tokens_per_hour=250)


SCHEMA = """
CREATE TABLE workflow (id TEXT PRIMARY KEY, name TEXT, version INTEGER, status TEXT, per_week REAL, typical_s REAL, sop_ref TEXT);
CREATE TABLE screen (id TEXT PRIMARY KEY, ord INTEGER, bundle TEXT, host TEXT, app_title TEXT, url_re TEXT, title_re TEXT, heading_re TEXT,
                     coverage REAL, doc_type TEXT, describe TEXT, ask TEXT);
CREATE TABLE screen_label (screen_id TEXT, label TEXT, shape TEXT, enum_values TEXT);          -- what the AX tree shows on the screen
CREATE TABLE workflow_screen (workflow_id TEXT, screen_id TEXT, role TEXT, weight REAL, finish_re TEXT);
CREATE TABLE field (workflow_id TEXT, screen_id TEXT, ord INTEGER, concept TEXT, label TEXT, shape TEXT, enum_value TEXT);
CREATE TABLE step (workflow_id TEXT, ord INTEGER, id TEXT, label TEXT, irreversible INTEGER);
CREATE TABLE background (key TEXT PRIMARY KEY, value TEXT);   -- rates measured from real recordings
CREATE TABLE param (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE observation (workflow_id TEXT, level TEXT, sensor TEXT, what TEXT, bits_vs_none REAL, bits_vs_rival REAL, rival TEXT);  -- generated, for reading
"""


def load_spec(folder):
    """Workflows as data: recipes/apps/*.json (an app and its screens) + recipes/workflows/*.json."""
    folder = Path(folder)
    screens, doc_other = [], "anything else"
    for f in sorted((folder / "apps").glob("*.json")):
        app = json.loads(f.read_text())
        doc_other = app.get("other_doc", doc_other)
        for sc in app["screens"]:
            labels = [(x["label"], x["shape"], x.get("enum")) for x in sc.get("labels", [])] or None
            screens.append(dict(sc, bundle=app["bundle"], host=app.get("host"), app_title=app.get("title_suffix"), labels=labels))
    workflows = [json.loads(f.read_text()) for f in sorted((folder / "workflows").glob("*.json"))]
    for w in workflows:
        for role in ("source", "target"):  # a workflow spans apps: where the information is read, where it is entered
            w[role + "s"] = {sid: wt for a in w["apps"] if a["role"] == role for sid, wt in a["screens"].items()}
        for fs in w["fields"].values():
            for f in fs:
                f.setdefault("enum", None)
    return dict(screens=screens, workflows=[w for w in workflows if w.get("status", "live") == "live"], doc_other=doc_other)


def open_db(bg, spec):
    """The stored workflows as tables (in memory; the JSON files under recipes/ are the source)."""
    con = sqlite3.connect(":memory:", check_same_thread=False)
    con.executescript(SCHEMA)
    labels = {s["id"]: s.get("labels") for s in spec["screens"]}
    for w in spec["workflows"]:  # a dedicated screen shows exactly its workflow's fields
        for sid, fs in w["fields"].items():
            if not labels.get(sid):
                labels[sid] = [(f["label"], f["shape"], None) for f in fs]
    for i, s in enumerate(spec["screens"]):
        con.execute("INSERT INTO screen VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (s["id"], i, s["bundle"], s.get("host"), s.get("app_title"), s.get("url_re"), s.get("title_re"),
                                                                           s.get("heading_re"), s.get("coverage"), s.get("doc_type"), s.get("describe"), s.get("ask")))
        for lab, shp, en in labels.get(s["id"]) or []:
            con.execute("INSERT INTO screen_label VALUES (?,?,?,?)", (s["id"], lab, shp, json.dumps(en, ensure_ascii=False) if en else None))
    for w in spec["workflows"]:
        con.execute("INSERT INTO workflow VALUES (?,?,?,?,?,?,?)", (w["id"], w["name"], 1, "live", w["per_week"], w["typical_s"], w.get("sop_ref", f"recipes/{w['id']}.json")))
        for role in ("sources", "targets"):
            for sid, wt in w[role].items():
                con.execute("INSERT INTO workflow_screen VALUES (?,?,?,?,?)", (w["id"], sid, role[:-1], wt, w["finish"].get(sid) if role == "targets" else None))
        for sid, fs in w["fields"].items():
            for i, f in enumerate(fs):
                con.execute("INSERT INTO field VALUES (?,?,?,?,?,?,?)", (w["id"], sid, i, f["concept"], f["label"], f["shape"], f["enum"]))
        for i, st in enumerate(w["steps"]):
            con.execute("INSERT INTO step VALUES (?,?,?,?,?)", (w["id"], i + 1, st["id"], st["label"], int(st.get("irreversible", False))))
    con.execute("INSERT INTO param VALUES ('doc_other', ?)", (json.dumps(spec["doc_other"]),))
    for k, v in bg.items():
        con.execute("INSERT INTO background VALUES (?,?)", (k, json.dumps(v)))
    for k, v in PARAMS.items():
        con.execute("INSERT INTO param VALUES (?,?)", (k, json.dumps(v)))
    con.commit()
    return con


class Model:
    """Everything the scorer needs, read back from the DB."""

    def __init__(self, con):
        q = con.execute
        self.par = {k: json.loads(v) for k, v in q("SELECT key,value FROM param")}
        self.bg = {k: json.loads(v) for k, v in q("SELECT key,value FROM background")}
        self.screens = {}
        for sid, bundle, host, app_title, url_re, title_re, heading_re, cov, doc_type, describe, ask in q(
                "SELECT id,bundle,host,app_title,url_re,title_re,heading_re,coverage,doc_type,describe,ask FROM screen ORDER BY ord"):
            self.screens[sid] = dict(bundle=bundle, host=host, app_title=app_title, url_re=url_re, title_re=title_re, heading_re=heading_re,
                                     coverage=0.9 if cov is None else cov, doc_type=doc_type, describe=describe, ask=ask, labels={})
        self.app_title = {s["host"]: s["app_title"] for s in self.screens.values() if s["host"]}
        self.doc_types = {s["doc_type"]: sid for sid, s in self.screens.items() if s["doc_type"]}  # what the decision model may answer
        self.doc_help = {s["doc_type"]: s["describe"] or s["doc_type"] for s in self.screens.values() if s["doc_type"]} | {"other": self.par["doc_other"]}
        for sid, lab, shp, en in q("SELECT screen_id,label,shape,enum_values FROM screen_label"):
            self.screens[sid]["labels"][lab] = (shp, json.loads(en) if en else None)
        self.hosts = sorted({s["host"] for s in self.screens.values() if s["host"]})
        self.wfs = {}
        for wid, name, per_week, typ in q("SELECT id,name,per_week,typical_s FROM workflow WHERE status='live'"):
            self.wfs[wid] = dict(name=name, per_week=per_week, typical_s=typ, sources={}, targets={}, finish={}, fields={}, apps=set(), steps=[])
        for wid, sid, role, wt, fin in q("SELECT workflow_id,screen_id,role,weight,finish_re FROM workflow_screen"):
            w = self.wfs[wid]
            w[role + "s"][sid] = wt
            if fin:
                w["finish"][sid] = fin
            if self.screens[sid]["host"] and role == "target":
                w["apps"].add("app:" + self.screens[sid]["host"])
        for wid, sid, concept, lab, shp, en in q("SELECT workflow_id,screen_id,concept,label,shape,enum_value FROM field ORDER BY ord"):
            self.wfs[wid]["fields"].setdefault(sid, []).append(dict(concept=concept, label=lab, shape=shp, enum=en))
        for wid, sid, lab, irr in q("SELECT workflow_id,id,label,irreversible FROM step ORDER BY ord"):
            self.wfs[wid]["steps"].append((sid, lab, bool(irr)))
        self.sources = [s for s in self.screens if any(s in w["sources"] for w in self.wfs.values())]  # where the information comes from
        self.targets = [s for s in self.screens if any(s in w["targets"] for w in self.wfs.values())]  # where it is entered
        self.classes = list(self.screens) + ["app:" + h for h in self.hosts] + ["other"]
        unc = {s: 1 - self.screens[s]["coverage"] for s in self.targets}
        self.other_target = {s: v / sum(unc.values()) for s, v in unc.items()}
        # how often a workflow starts, per token: from its cadence and the measured token rate
        per_token = 1 / (self.bg["tokens_per_hour"] * self.par["hours_per_week"])
        self.start = {w: d["per_week"] * per_token for w, d in self.wfs.items()}
        self.start["other"] = self.par["other_form_work"] * sum(self.start.values())

    # ---- which screen is this window?  (recorder: bundle, URL, title; AX: heading, labels)
    def classify(self, bundle, title, url, tree):
        for sid, s in self.screens.items():
            if bundle != s["bundle"]:
                continue
            if url and s["url_re"]:
                if s["host"] in url and re.search(s["url_re"], url):
                    return sid
                continue
            if s["title_re"] and re.search(s["title_re"], title or "", re.I):
                return sid
            if tree and s["heading_re"] and (re.search(s["heading_re"], tree.get("heading", ""), re.I) or len(set(tree.get("labels", [])) & set(s["labels"])) >= max(3, len(s["labels"]) - 1)):
                return sid
        for h in self.hosts:
            if (url and h in url) or (not url and title and self.app_title[h] and title.endswith(self.app_title[h])):
                return "app:" + h
        return "other"

    # ---- P(token | hypothesis) pieces
    def p_new(self, c):
        return (self.bg["new_class"].get(c, 0) + 1) / (self.bg["n_new"] + len(self.classes))

    def p_bgshape(self, h):
        return (self.bg["shape"].get(h, 0) + 1) / (self.bg["n_text"] + len(SHAPE_NAMES))

    def p_screen(self, h, c):
        if h == "other":
            if c in self.sources:
                return 0.4 / len(self.sources)
            if c in self.targets:
                return 0.5 * self.other_target[c]
            return 0.1 / max(1, len(self.hosts)) if c.startswith("app:") else 0.0
        w = self.wfs[h]
        if c in w["sources"]:
            return 0.4 * w["sources"][c]
        if c in w["targets"]:
            return 0.5 * w["targets"][c]
        host = self.screens[c]["host"] if c in self.screens else None
        if c in w["apps"] or (host and "app:" + host in w["apps"]):  # in the app, on a page this workflow does not use
            return 0.1 / len(w["apps"])
        return 0.0

    def in_wf(self, h, c):
        return self.p_screen(h, c) > 0

    @staticmethod
    def p_value(shape, enum_own, enum_all, seen_shape, seen_value):
        if shape == "enum":
            if enum_own is None:  # 'other' / 'none': any type is as likely as another
                return 1 / len(enum_all)
            return 0.97 if seen_value == enum_own else 0.03 / (len(enum_all) - 1) / 10  # a different type ends this workflow
        if shape == "text" and seen_shape == "name":  # free text often looks like a name ("Call planned")
            return 0.85
        return 0.85 if seen_shape == shape else 0.15 / (len(SHAPE_NAMES) - 1)


SHAPES = {
    "money": re.compile(r"^-?\d{1,3}([.,  ]?\d{3})*[.,]\d{2}$"),
    "date": re.compile(r"^\d{1,2}[./]\d{1,2}[./]\d{2,4}$|^\d{4}-\d{2}-\d{2}$"),
    "iban": re.compile(r"^[A-Z]{2}\d{2}( ?[A-Z0-9]{4}){3,7}( ?[A-Z0-9]{1,4})?$"),
    "email": re.compile(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", re.I),
    "code": re.compile(r"^(?=.*\d)(?=.*[A-Za-z/_-])[A-Za-z0-9][A-Za-z0-9/_.-]{3,}$"),
    "phone": re.compile(r"^\+?\d[\d /-]{6,}$"),
    "name": re.compile(r"^[A-ZÄÖÜ][\w&.'-]+( [\w&.'-]+){1,4}$"),
}


def shape(v):
    v = (v or "").strip()
    return next((k for k, rx in SHAPES.items() if rx.match(v)), "text")


# =====================================================================  2. the live filter
class Live:
    def __init__(self, M, sensors=("os", "ax"), collect=None, decider=None, seq_gate=False):
        self.M, self.sens, self.collect = M, set(sensors), collect
        self.decider, self.seq_gate = decider, seq_gate
        self.asked, self.calls, self.label_map = set(), 0, {}  # decision-model calls: once per new window
        self.ready = {w: 0 for w in M.wfs}   # fills that happened after the source document was seen
        self._pf = {w: 0 for w in M.wfs}
        self.hyp = ["none", "other", *list(M.wfs)]
        self.p = {h: 0.0 for h in self.hyp}
        self.p["none"] = 1.0
        self.t = None
        self.cur = "other"
        self.curkey = None
        self.recent = {}      # window key -> (t, class)
        self.memory = {}      # window key -> screen the AX tree recognised there
        self.ax_seen = set()  # window keys where the AX tree is available
        self.pending = None
        self.last_copy = None
        self.filled = {w: {} for w in M.wfs}   # screen -> set(labels)   (AX)
        self.fills = {w: 0 for w in M.wfs}     # fill observations (AX or OS)
        self.seen = {w: set() for w in M.wfs}  # 'source' / 'target'
        self.finished = set()
        self.after_finish = getattr(self, "after_finish", set())  # workflows offered only once the person finished one round by hand
        self.shown = self.offered = None
        self.trace = []

    # -- events in
    def feed(self, e):
        k = e["kind"]
        if self.pending is not None:
            tree = e if (k == "ax_tree" and "ax" in self.sens) else None
            self._window(self.pending, tree)
            self.pending = None
            if tree:
                return
        if k == "window":
            self.pending = e
        elif k == "os_copy" and "os" in self.sens:
            self.last_copy = (self.cur, e["t"])
        elif k == "os_text" and "os" in self.sens:
            self._text(e)
        elif k == "os_paste" and "os" in self.sens:
            self._paste(e)
        elif k == "os_key" and "os" in self.sens:
            self._key(e)
        elif k == "ax_value" and "ax" in self.sens:
            self._axvalue(e)
        elif k == "ax_click" and "ax" in self.sens:
            self._axclick(e)

    def flush(self):
        if self.pending is not None:
            self._window(self.pending, None)
            self.pending = None

    def _mix(self, on, none):  # inside a workflow, some events are interruptions
        eps = self.M.par["interrupt_share"]
        return (1 - eps) * on + eps * none

    def _ax_here(self):
        return "ax" in self.sens and self.curkey in self.ax_seen

    def _window(self, e, tree):
        M, t = self.M, e["t"]
        url = e.get("url") if "os" in self.sens else None
        key = (e.get("bundle"), e.get("title"), url)
        if tree:
            self.ax_seen.add(key)
        c, dist = self.memory.get(key), None
        if c is None:
            c = M.classify(e.get("bundle"), e.get("title"), url, tree)
            dist = self._ask(e, tree, key, c) if self.decider is not None else None
            if dist:
                top = max(dist, key=dist.get)
                if dist[top] >= 0.6:
                    c = top
                    self.memory[key] = c
        if tree and c in M.screens:
            self.memory[key] = c
        dist = dist or {c: 1.0}
        self.recent = {k: v for k, v in self.recent.items() if t - v[0] <= M.par["recent_s"]}
        revisit = key in self.recent
        m = max(1, len(self.recent))
        if self.collect is not None:
            self.collect.append(("win", c, revisit))
        r = M.bg["revisit"]
        none = r / m if revisit else (1 - r) * sum(q * M.p_new(cc) for cc, q in dist.items())
        lik = {"none": none}
        for h in self.hyp[1:]:
            if revisit:  # coming back: under a workflow, to one of its screens already open
                mine = sum(1 for _, cc in self.recent.values() if M.in_wf(h, cc))
                on = 1 / mine if M.in_wf(h, c) and mine else 0.0
            else:
                on = sum(q * M.p_screen(h, cc) for cc, q in dist.items())
            lik[h] = self._mix(on, none)
        self.recent[key] = (t, c)
        self.cur, self.curkey = c, key
        for w, d in M.wfs.items():
            if c in d["sources"]:
                self.seen[w].add("source")
            if c in d["targets"]:
                self.seen[w].add("target")
        away = not any(M.in_wf(h, cc) for h in self.hyp[2:] for cc in dist)  # a window no stored workflow uses
        if away and getattr(self, "away", False):  # still the same interruption: several windows away count once
            lik = dict.fromkeys(lik, 1.0)
        self.away = away
        self._update(t, lik, f"window {c}{' (back)' if revisit else ''}")

    def _ask(self, e, tree, key, c):
        """Patterns did not name the screen or the document: ask the decision model once, use its probabilities as evidence."""
        if key in self.asked:
            return None
        if self.M.screens.get(c, {}).get("ask") == "doc_type" and e.get("doc_text") and "ax" in self.sens:
            raw = self.decider.doc(e, self.M)
        elif tree and (c.startswith("app:") or c == "other") and len(tree.get("labels", [])) >= 3:
            raw, lmap = self.decider.screen(e, tree, self.M)
            top = max(raw, key=raw.get)
            if top in self.M.screens and raw[top] >= 0.6:
                self.label_map[key] = lmap
        else:
            return None
        self.asked.add(key)
        self.calls += 1
        dist = {}
        for k, v in raw.items():
            k = k if k in self.M.classes else c  # 'none' -> what the patterns said
            dist[k] = dist.get(k, 0.0) + v
        dist[c] = dist.get(c, 0.0) + max(0.0, 1 - sum(dist.values()))
        return dist

    def _text(self, e):
        M, s = self.M, self.cur
        h = shape(e.get("value"))
        if self.collect is not None:
            self.collect.append(("text", h))
        if s not in M.targets or self._ax_here():  # with AX on this screen, the field event carries it
            return
        none = M.p_bgshape(h)
        lik = {"none": none}
        for hy in self.hyp[1:]:
            fs = [(shp, None) for shp, _ in M.screens[s]["labels"].values()] if hy == "other" else [(f["shape"], f["enum"]) for f in M.wfs[hy]["fields"].get(s, [])]
            fs = [f for f in fs if f[0] != "enum"]
            if not fs:
                lik[hy] = none
                continue
            lik[hy] = self._mix(sum(M.p_value(shp, None, None, h, None) for shp, _ in fs) / len(fs), none)
            if hy != "other" and h in {f[0] for f in fs} and h != "text":
                self.fills[hy] += 1
        self._update(e["t"], lik, f"typed a {h} on {s}")

    def _paste(self, e):
        M, s = self.M, self.cur
        lc = self.last_copy
        src = lc[0] if lc and e["t"] - lc[1] <= M.par["paste_link_s"] else "nocopy"
        if src != "nocopy" and src not in M.sources:
            src = "elsewhere"
        if self.collect is not None:
            self.collect.append(("paste", src))
        if s not in M.targets:
            return
        k2 = len(M.sources) + 2
        none = (M.bg["paste_src"].get(src, 0) + 1) / (M.bg["n_paste"] + k2)
        lik = {"none": none}
        for hy in self.hyp[1:]:
            if hy == "other":
                lik[hy] = self._mix(0.85 / len(M.sources) if src in M.sources else 0.075, none)
                continue
            w = M.wfs[hy]
            if s not in w["targets"]:
                lik[hy] = none
                continue
            lik[hy] = self._mix(0.85 * w["sources"][src] if src in w["sources"] else 0.15 / (k2 - len(w["sources"])), none)
            if src in w["sources"]:
                self.fills[hy] += 1
        self._update(e["t"], lik, f"paste from {src} into {s}")

    def _key(self, e):
        M, s = self.M, self.cur
        if e["key"] not in ("Tab", "Enter"):
            return
        if self.collect is not None:
            self.collect.append(("key", e["key"]))
        if s not in M.targets or self._ax_here():
            return
        tab = (M.bg["tab"] + 1) / (M.bg["tab"] + M.bg["enter"] + 2)
        none = tab if e["key"] == "Tab" else 1 - tab
        on = 0.85 if e["key"] == "Tab" else 0.15
        lik = {"none": none}
        for hy in self.hyp[1:]:
            lik[hy] = self._mix(on, none) if (hy == "other" or s in M.wfs[hy]["targets"]) else none
        self._update(e["t"], lik, f"{e['key']} on {s}")

    def _axvalue(self, e):
        M, s = self.M, self.cur
        if s not in M.targets:
            return
        scr = M.screens[s]["labels"]
        lab, val = e["label"], e.get("value")
        lab = self.label_map.get(self.curkey, {}).get(lab, lab)  # a label the decision model mapped to a stored field
        seen_shape = e.get("shape") or shape(val)
        len(scr)
        if lab not in scr:  # e.g. the search box: not form filling
            lik = {"none": 0.7}
            for hy in self.hyp[1:]:
                lik[hy] = self._mix(0.03 if (hy == "other" or s in M.wfs[hy]["targets"]) else 0.7, 0.7)
            return self._update(e["t"], lik, f"field '{lab}' (not part of the form)")
        shp, enum_all = scr[lab]
        none = 0.02 * (1 / len(enum_all) if enum_all else M.p_bgshape(seen_shape))  # someone not doing form work rarely fills a form field
        lik = {"none": none, "other": 0.5 * M.p_value(shp, None, enum_all, seen_shape, val) + 0.02 * none}
        for hy, w in M.wfs.items():
            if s not in w["targets"]:
                lik[hy] = none
                continue
            fs = {f["label"]: f for f in w["fields"].get(s, [])}
            done = self.filled[hy].setdefault(s, set())
            if lab in fs:
                pl = 0.9 if lab not in done else 0.5  # this workflow fills this field; filling it again says little
                pv = M.p_value(fs[lab]["shape"], fs[lab]["enum"], enum_all, seen_shape, val)
                if pv > 0.5:
                    done.add(lab)
                    self.fills[hy] += 1
            else:  # on the form, but not a field this workflow fills
                pl, pv = 0.03, M.p_value(shp, None, enum_all, seen_shape, val)
            lik[hy] = pl * pv + 0.02 * none  # a value typed into the workflow's own form is not an "interruption"
        self._update(e["t"], lik, f"field '{lab}' = {val if enum_all else seen_shape}")

    def _axclick(self, e):
        M, s = self.M, self.cur
        if s not in M.targets or not any(re.search(w["finish"].get(s, "$^"), e["label"], re.I) for w in M.wfs.values()):
            return
        lik = {"none": 0.05, "other": 0.3}
        for hy, w in M.wfs.items():
            if s in w["targets"] and re.search(w["finish"].get(s, "$^"), e["label"], re.I):
                # over all its screens: the finish button may be on a screen without fields (search, then "Connect" on the profile)
                # a field labelled "... (optional)" may stay empty: it does not count here
                need = {f["label"] for fs in w["fields"].values() for f in fs if not f["label"].endswith("(optional)")}
                frac = len(need & {x for v in self.filled[hy].values() for x in v}) / max(1, len(need))
                lik[hy] = 0.05 + 0.75 * frac
                self.finished.add(hy)
            else:
                lik[hy] = 0.02  # another workflow's finish button: this one does not end like that
        self._update(e["t"], lik, f"click '{e['label']}'")

    # -- the update: time passes, then the evidence
    def _update(self, t, lik, what):
        M = self.M
        dt = 0.0 if self.t is None else max(0.0, t - self.t)
        self.t = t
        new, leak, p0 = {}, 0.0, self.p["none"]
        for h in self.hyp[1:]:
            tau = M.par["stay_factor"] * (M.wfs[h]["typical_s"] if h in M.wfs else 75)
            stay = math.exp(-dt / tau)
            new[h] = self.p[h] * stay + (1 - self.p[h]) * M.start[h]  # a workflow can start from anything, also from other form work
            leak += self.p[h] * (1 - stay)
        new["none"] = p0 * (1 - sum(M.start.values())) + leak
        z = 0.0
        for h in self.hyp:
            new[h] *= lik[h]
            z += new[h]
        self.p = {h: v / z for h, v in new.items()}
        for w in M.wfs:  # sequence channel: a fill only counts as "in order" once the document has been opened
            if self.fills[w] > self._pf[w] and "source" in self.seen[w]:
                self.ready[w] += 1
            self._pf[w] = self.fills[w]
        ranked = sorted(((self.p[w], w) for w in M.wfs), reverse=True)
        p_any = sum(p for p, _ in ranked)
        if self.shown is None and p_any >= M.par["show_at"]:
            self.shown = (t, self.candidates())
        top_p, top = ranked[0]
        # a workflow that is offered only after one round by hand: the person's own finish click is the confirmation, 90 % is enough
        # (min with offer_at: since offer_at is 80 %, this is 80 % too)
        # (the outreach without a typed message ends just under 95 %)
        need = min(M.par["offer_at"], 0.90) if top in self.after_finish else M.par["offer_at"]
        # the latest definitive workflow, not only the first: after X on one offer, another can still become definitive
        if ((self.offered is None or self.offered[1] != top) and top_p >= need and self.fills[top] >= 1 and (not self.seq_gate or self.ready[top] >= 1)
                and (top not in self.after_finish or top in self.finished)):
            self.offered = (t, top)
        self.trace.append((t, what, ranked[:3], self.p["none"], self.p["other"]))

    def candidates(self):
        """Every stored workflow that still matches, most likely first."""
        return [w for p, w in sorted(((self.p[w], w) for w in self.M.wfs), reverse=True) if p >= self.M.par["candidate_at"]]

    def seq_line(self, w):
        """Second channel: which required steps have happened, in order."""
        got = ["source" in self.seen[w], "target" in self.seen[w], self.ready[w] >= 1, w in self.finished]
        names = ["document", "form", "fill", "book"]
        return "  ".join(f"{n} {'yes' if g else 'no'}" for n, g in zip(names, got, strict=False)) + (f"   (fills before the document was opened: {self.fills[w] - self.ready[w]})" if self.fills[w] > self.ready[w] else "")

    def pet_line(self, w):
        """What the pet can say: the step and what is filled."""
        d, s = self.M.wfs[w], self.cur
        fs = d["fields"].get(s) or next(iter(d["fields"].values()))
        done = self.filled[w].get(s, set())
        if w in self.finished:
            step = 4
        elif self.fills[w]:
            step = 3
        elif "target" in self.seen[w]:
            step = 2
        elif "source" in self.seen[w]:
            step = 1
        else:
            return "not started"
        txt = f"step {step} of {len(d['steps'])}: {d['steps'][step - 1][1]}"
        if step == 3 and done:
            txt += f" ({', '.join(f['label'] for f in fs if f['label'] in done)} filled, {len(fs) - len(done)} left)"
        elif step == 3:
            txt += f" ({self.fills[w]} values entered)"
        return txt



class RealDecider:
    """One call per new window. Only simulated content is sent; never the organizers' recording."""

    def __init__(self, M):
        from ai import llm
        from ai.decisions import Choice
        self.llm, self.Choice, self.ms = llm, Choice, []
        self.screen_help = {}
        for sid in M.targets:
            used = [w["name"] for w in M.wfs.values() if sid in w["targets"]]
            self.screen_help[sid] = f"Form with the fields {', '.join(M.screens[sid]['labels'])}. Used for: {'; '.join(used)}."
        self.concepts = {}  # screen -> concept -> stored label
        for w in M.wfs.values():
            for sid, fs in w["fields"].items():
                for f in fs:
                    self.concepts.setdefault(sid, {})[f["concept"]] = f["label"]
        self.all_concepts = sorted({c for d in self.concepts.values() for c in d})

    def _call(self, text, qs):
        import time
        t = time.time()
        ans = self.llm.decide(text, qs)
        self.ms.append((time.time() - t) * 1000)
        return ans

    @staticmethod
    def _probs(a):
        d = {str(x["value"]): x["probability"] for x in a.probabilities if "value" in x}
        return d or {str(a.choice): a.confidence or 0.5}

    def doc(self, e, M):
        to_class = M.doc_types | {"other": "other"}
        q = self.Choice("doc_type", "What kind of business document is this?", list(to_class), descriptions=M.doc_help)
        a = self._call(f"A document is open in a PDF viewer.\nFile name: {e.get('title')}\nText on the first page: {e['doc_text']}", [q])
        return {to_class[k]: v for k, v in self._probs(a["doc_type"]).items() if k in to_class}

    def screen(self, e, tree, M):
        labels = tree.get("labels", [])[:12]
        qs = [self.Choice("screen", "Which of the stored screens does this window show? Choose none if it is a different screen, such as a list, a detail view, a search or another kind of form.",
                          [*M.targets, "none"], descriptions=self.screen_help | {"none": "none of the stored screens"})]
        qs += [self.Choice(f"l{i}", f"Which field concept does the label '{lab}' stand for? Choose none for navigation, search or anything that is not a form field.",
                           [*self.all_concepts, "none"]) for i, lab in enumerate(labels)]
        text = f"A window in a web browser.\nTitle: {e.get('title')}\nURL: {e.get('url')}\nHeading: {tree.get('heading')}\nField labels: {', '.join(labels)}"
        a = self._call(text, qs)
        dist = self._probs(a["screen"])
        top = max(dist, key=dist.get)
        lmap = {}
        for i, lab in enumerate(labels):
            c = a[f"l{i}"].choice
            if c in self.concepts.get(top, {}):
                lmap[lab] = self.concepts[top][c]
        return dist, lmap
