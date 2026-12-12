"""T0030: the applicant sheet of the recruiting site is a real Excel file. No Excel app needed."""

import asyncio

import pytest
from openpyxl import load_workbook

from demo.hr import sheet, site


@pytest.fixture
def sync(tmp_path, monkeypatch):
    monkeypatch.setattr(site, "REPLIES", False)
    site.reset()
    site.allow_excel({"auto": True})  # most tests: Lea allowed it; see "asks first" below
    s = sheet.Sync(site, tmp_path / "applicants.xlsx", prefer_excel=False)
    tick(s)
    yield s
    site.reset()


def tick(s):
    asyncio.run(s.once())
    asyncio.run(s.once())  # the second look confirms what was written


def rows(s):
    head, *body = load_workbook(s.path).active.iter_rows(values_only=True)
    return {r[head.index("ID")]: dict(zip(head, r, strict=True)) for r in body if any(r)}


def edit(s, change):
    wb = load_workbook(s.path)
    change(wb.active)
    wb.save(s.path)


def type_status(s, case, text):
    def change(ws):
        head = [c.value for c in ws[1]]
        for r in ws.iter_rows(min_row=2):
            if r[head.index("ID")].value == case:
                r[head.index("Status")].value = text
    edit(s, change)


def test_the_file_starts_with_the_people_lea_talks_to(sync):
    assert set(rows(sync)) == set(site._tracker)
    assert rows(sync)["A01"]["Status"] == "Contacted" and "A06" not in rows(sync)


def test_a_status_from_the_site_lands_in_excel(sync):
    site.act("A01", "reply_linkedin", "Tue 10:00?")
    site.act("A01", "update_tracker", "Waiting for a reply on times")
    site.act("A06", "add_to_tracker", "New, meets all must-haves")
    tick(sync)
    assert rows(sync)["A01"]["Status"] == "Waiting for a reply on times"
    assert rows(sync)["A01"]["Last contact"]
    assert rows(sync)["A06"]["Name"] == "Robert Klein"


def test_a_status_typed_in_excel_shows_on_the_site_and_is_not_written_over(sync):
    type_status(sync, "A01", "Interview on Tuesday")
    tick(sync)
    assert "Interview on Tuesday" in site.route("/applicants", {})
    assert rows(sync)["A01"]["Status"] == "Interview on Tuesday"


def test_the_site_wins_if_both_changed(sync):
    type_status(sync, "A01", "from Excel")
    site.act("A01", "update_tracker", "from the site")
    tick(sync)
    assert rows(sync)["A01"]["Status"] == site._tracker["A01"] == "from the site"


def test_moved_columns_sorted_rows_and_own_rows_are_fine(sync):
    def change(ws):
        head, *body = [list(r) for r in ws.iter_rows(values_only=True)]
        table = [head, *reversed(body), ["My own note" if h == "Name" else None for h in head]]
        for r, row in enumerate(table, 1):
            for c, v in enumerate(reversed(row), 1):
                ws.cell(r, c).value = v
    edit(sync, change)
    site.act("A01", "update_tracker", "Invited")
    site.act("A06", "add_to_tracker", "New")
    tick(sync)
    got = rows(sync)
    assert got["A01"]["Status"] == "Invited" and got["A01"]["Name"] == "Clara Winter"
    assert got["A06"]["Status"] == "New" and got["A02"]["Status"] == "Contacted"
    assert got[None]["Name"] == "My own note"


def test_a_public_name_never_becomes_a_formula(sync):
    i = site.apply({"applicant": '=HYPERLINK("http://x.example")', "role": "R1", "message": "Hi"})
    site.act(i, "add_to_tracker", "=1+1")
    tick(sync)
    assert all(c.data_type != "f" for r in load_workbook(sync.path).active for c in r)
    assert rows(sync)[i]["Status"] == "1+1"


def test_a_restart_keeps_the_sheet_and_n01_can_be_someone_else(sync):
    new = {"role": "R1", "message": "Hi"}
    site.apply({**new, "applicant": "Ada One"})
    site.act("N01", "add_to_tracker", "Hired")
    site.act("A06", "add_to_tracker", "Invited")
    tick(sync)
    site.reset()  # a restarted site: fresh memory and a fresh Sync
    again = sheet.Sync(site, sync.path, prefer_excel=False)
    tick(again)
    site.allow_excel({"auto": True})  # a restart asks again
    assert site._tracker["A06"] == "Invited"
    site.apply({**new, "applicant": "Bo Two"})
    site.act("N01", "add_to_tracker", "New")
    tick(again)
    names = [r[1] for r in load_workbook(sync.path).active.iter_rows(values_only=True)]
    assert "Ada One" in names and "Bo Two" in names and site._tracker["N01"] == "New"


def test_a_reset_sets_the_sheet_back(sync):
    site.apply({"applicant": "Ada One", "role": "R1", "message": "Hi"})
    site.act("N01", "add_to_tracker", "New")
    site.act("A06", "add_to_tracker", "New")
    site.act("A01", "reply_linkedin", "Hi")
    site.act("A01", "update_tracker", "Invited")
    tick(sync)
    site.reset()
    tick(sync)
    got = rows(sync)
    assert set(got) == set(site._tracker) and got["A01"]["Status"] == "Contacted"
    assert not got["A01"]["Last contact"]


def test_line_breaks_stop_the_sync_instead_of_writing_to_the_wrong_row(sync, monkeypatch):
    class Broken:
        name = "applescript"

        async def read(self):
            return [list(sheet.COLUMNS), ["A01", "Clara"], ["Winter", "x"]]

        async def write_many(self, cells):
            raise AssertionError("wrote")

    async def backend():
        return Broken()
    monkeypatch.setattr(sync.book, "backend", backend)
    with pytest.raises(sheet.ExcelError):
        asyncio.run(sync.once())


def add(s, **values):
    def change(ws):
        head = [c.value for c in ws[1]]
        ws.append([values.get(h) for h in head])
    edit(s, change)


def test_a_person_typed_in_excel_becomes_a_new_applicant(sync):
    add(sync, Name="Nina Vogel", Role="data engineer", Company="Kranich", Notes="met at a meetup")
    asyncio.run(sync.once())
    assert "E01" not in site.BY_ID  # maybe still being typed
    tick(sync)
    c = next(c for c in site.cases() if c["id"] == "E01")
    assert c["new"] and c["role"] == "R1" and c["notes"] == "met at a meetup"
    got = rows(sync)["E01"]
    assert got["Status"] == "Not contacted" and got["Channel"] == "LinkedIn"
    assert "Not contacted yet" in site.route("/messages", {}) and site.route("/messages/E01", {})


def test_excel_follows_the_contact_and_the_answer(sync, monkeypatch):
    add(sync, Name="Nina Vogel", Role="R1", Channel="Email")
    tick(sync)
    tick(sync)
    site.act("E01", "reply_email", "Hi Nina")
    tick(sync)
    assert rows(sync)["E01"]["Status"] == "Contacted" and rows(sync)["E01"]["Last contact"]
    assert not any(c["new"] for c in site.cases())
    site._typing["E01"] = "t"
    site.receive("E01", "Sounds good!", "t")
    tick(sync)
    assert rows(sync)["E01"]["Status"] == "Replied"


def test_known_people_and_unknown_roles_are_not_added_and_lea_is_told(sync):
    add(sync, Name="Clara Winter", Role="Data Engineer")
    add(sync, Name="Nina Vogel", Role="Pilot")
    tick(sync)
    tick(sync)
    assert not any(i.startswith("E") for i in site.BY_ID)
    assert len(sync.problems) == 2 and "Pilot" in sync.problems[1]


def test_someone_already_contacted_is_never_new(sync):
    add(sync, Name="Nina Vogel", Role="R1", Status="Had a call in May")
    tick(sync)
    tick(sync)
    assert "E01" in site.BY_ID and not site.is_new("E01")


def test_people_from_excel_survive_a_restart_and_a_reset(sync):
    add(sync, Name="Nina Vogel", Role="R1")
    tick(sync)
    tick(sync)
    site.act("E01", "reply_linkedin", "Hi Nina")
    tick(sync)
    site.reset()
    again = sheet.Sync(site, sync.path, prefer_excel=False)  # a restarted site
    tick(again)
    assert site._tracker["E01"] == "Contacted" and not site.is_new("E01")
    site.reset()
    tick(sync)  # the first site, reset: Nina is new again
    tick(sync)
    assert site.is_new("E01") and rows(sync)["E01"]["Status"] == "Not contacted"
    assert not rows(sync)["E01"]["Last contact"]


# ---- asks first ----


def waiting():
    return [(p["case"], p["to"]) for p in site._excel["pending"]]


def test_nothing_is_written_to_excel_without_an_ok(sync):
    site.allow_excel({"auto": False})
    add(sync, Name="Nina Vogel", Role="R1")
    before = sync.path.read_bytes()
    tick(sync)
    assert site.is_new("E01")
    site.act("E01", "send_connection", "")
    site.act("A06", "add_to_tracker", "New")
    tick(sync)
    assert sorted(waiting()) == [("A06", "New"), ("E01", "Contacted")]
    assert sync.path.read_bytes() == before
    assert "Nina Vogel: Contacted" in site.route("/applicants", {})


def test_an_ok_covers_one_change_of_one_person(sync):
    site.allow_excel({"auto": False})
    add(sync, Name="Nina Vogel", Role="R1")
    tick(sync)
    site.act("E01", "send_connection", "")
    site.act("A01", "update_tracker", "Invited")
    tick(sync)
    assert site.allow_excel({"cases": ["E01", "nobody"]})
    tick(sync)
    got = rows(sync)
    assert got["E01"]["Status"] == "Contacted" and got["E01"]["Last contact"]
    assert got["A01"]["Status"] == "Contacted" and waiting() == [("A01", "Invited")]
    site.act("E01", "update_tracker", "Call planned")
    tick(sync)
    assert ("E01", "Call planned") in waiting()


def test_what_lea_types_herself_wins_and_is_not_asked_about(sync):
    site.allow_excel({"auto": False})
    site.act("A01", "update_tracker", "Invited")
    tick(sync)
    type_status(sync, "A01", "Invited by phone")
    tick(sync)
    assert not waiting() and site._tracker["A01"] == "Invited by phone"


def test_a_renamed_or_deleted_row_leaves_no_ghost(sync):
    site.allow_excel({"auto": False})
    add(sync, Name="Nina Vog", Role="R1")
    tick(sync)

    def rename(ws):
        ws.cell(ws.max_row, 2).value = "Nina Vogel"
    edit(sync, rename)
    tick(sync)
    tick(sync)
    assert [c["applicant"] for c in site.cases() if c["new"]] == ["Nina Vogel"]


# ---- T0033: what a contact should have left in the sheet ----


def type_cell(s, case, column, text):
    def change(ws):
        head = [c.value for c in ws[1]]
        for r in ws.iter_rows(min_row=2):
            if r[head.index("ID")].value == case:
                r[head.index(column)].value = text
    edit(s, change)


def connected(sync, auto=False, **row):
    add(sync, Name="Nina Vogel", Role="R1", **row)
    tick(sync)
    tick(sync)
    site.allow_excel({"auto": auto})
    site.act("E01", "send_connection", "")
    tick(sync)


def test_every_open_field_waits_and_one_ok_fills_them(sync):
    connected(sync, Notes="met at a meetup")
    (p,) = site._excel["pending"]
    assert list(p["fields"]) == ["Status", "Last contact", "Notes"]
    assert p["fields"]["Notes"].startswith("met at a meetup · Follow up on ")
    assert rows(sync)["E01"]["Notes"] == "met at a meetup"
    site.allow_excel({"cases": ["E01"]})
    tick(sync)
    got = rows(sync)["E01"]
    assert {k: got[k] for k in p["fields"]} == p["fields"] and not waiting()


def test_status_typed_but_last_contact_forgotten(sync):
    connected(sync)
    type_cell(sync, "E01", "Status", "Contacted")
    tick(sync)
    (p,) = site._excel["pending"]
    assert list(p["fields"]) == ["Last contact", "Notes"]


def test_what_lea_typed_stays_and_a_note_is_added_once(sync):
    connected(sync)
    type_cell(sync, "E01", "Last contact", "yesterday")
    type_cell(sync, "E01", "Notes", "likes climbing")
    site.allow_excel({"auto": True})
    tick(sync)
    tick(sync)
    got = rows(sync)["E01"]
    assert got["Last contact"] == "yesterday"
    assert got["Notes"].startswith("likes climbing · ") and got["Notes"].count("Follow up") == 1
    type_cell(sync, "E01", "Notes", "likes climbing")  # she does not want it
    tick(sync)
    assert rows(sync)["E01"]["Notes"] == "likes climbing"


def test_a_reset_takes_the_follow_up_out_of_the_notes_again(sync):
    connected(sync, auto=True, Notes="met at a meetup")
    assert "Follow up" in rows(sync)["E01"]["Notes"]
    site.reset()
    tick(sync)
    assert rows(sync)["E01"]["Notes"] == "met at a meetup"
    assert site.BY_ID["E01"]["notes"] == "met at a meetup"


def test_the_sync_rests_while_marble_works_in_the_sheet(sync):
    connected(sync, auto=True)
    before = sync.path.read_bytes()
    site.act("E01", "update_tracker", "On hold")
    assert site.allow_excel({"hold": 60})
    tick(sync)
    assert sync.path.read_bytes() == before
    site.allow_excel({"hold": 0})
    tick(sync)
    assert sync.path.read_bytes() != before
