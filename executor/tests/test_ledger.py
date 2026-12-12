from executor.ledger import Ledger


def test_pending_blocks_a_second_send(tmp_path):
    led = Ledger(tmp_path / "l.json")
    assert led.can_send("r1", "L003")
    led.mark("r1", "L003", "pending", target="p-1")
    assert not led.can_send("r1", "L003")
    assert led.can_send("r1", "L004")  # other record
    assert led.can_send("r2", "L003")  # other run


def test_survives_a_restart(tmp_path):
    path = tmp_path / "l.json"
    Ledger(path).mark("r1", "L003", "verified", status_written=True)
    again = Ledger(path)
    e = again.get("r1", "L003")
    assert e["state"] == "verified" and e["status_written"] is True
    assert not again.can_send("r1", "L003")


def test_mark_merges_and_discard_forgets(tmp_path):
    led = Ledger(tmp_path / "l.json")
    led.mark("r1", "L003", "pending", text="hi", target="p-1")
    led.mark("r1", "L003", "verified")
    assert led.get("r1", "L003")["text"] == "hi"
    led.discard("r1", "L003")
    assert led.can_send("r1", "L003")


def test_corrupt_file_starts_empty(tmp_path):
    path = tmp_path / "l.json"
    path.write_text("{not json")
    assert Ledger(path).can_send("r1", "x")


def test_earlier_sees_what_any_other_run_left(tmp_path):
    led = Ledger(tmp_path / "l.json")
    led.mark("run-a", "L1", "pending", source="excel:x!S", record="L1")
    assert led.earlier("excel:x!S", "L1", "run-b")["state"] == "pending"  # maybe delivered
    led.mark("run-a", "L1", "verified")
    led.mark("run-c", "L1", "unknown", source="excel:x!S", record="L1")
    assert led.earlier("excel:x!S", "L1", "run-b")["state"] == "verified"  # beats unknown
    assert led.earlier("excel:x!S", "L1", "run-a")["state"] == "unknown"  # own entry
    assert led.earlier("excel:other!S", "L1", "run-b") is None
