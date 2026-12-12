from brain.skills import SkillStore
from demo.reset import clear_skills


def test_clean_reset_empties_the_skill_store_from_env(tmp_path, monkeypatch):
    monkeypatch.setenv("PET_SKILLS_DIR", str(tmp_path))
    (tmp_path / "outreach").mkdir()
    (tmp_path / "outreach" / "sop.json").write_text("{}")
    (tmp_path / "suppressed.json").write_text("[]")
    (tmp_path / "README.txt").write_text("keep me")
    assert SkillStore().root == tmp_path
    assert clear_skills() == ["outreach", "suppressed.json"]
    assert [p.name for p in tmp_path.iterdir()] == ["README.txt"]
