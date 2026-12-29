"""Run: python tests/test_semesters.py [name]   Two semesters side by side."""
import json
import sys
import tempfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from edt.check import broken_rules, quality
from edt.data import APP_FILE, Faculty
from edt.edit import Refused
from edt.planner import generate
from edt.store import OldFile, Work

S1, S2 = "S1 2026-2027", "S2 2026-2027"


def work():
    return Work(Path(tempfile.mkdtemp()) / "w.json")


def test_second_semester_can_be_planned():
    f = Faculty.load(S2)
    plan = generate(f, 25, seeds=(1, 2))
    assert broken_rules(f, plan) == [] and not plan.loosened
    print("  ", len(plan.placed), quality(f, plan))


def test_semesters_are_separate():
    w = work()
    s1 = w.faculty
    w.set_plan(generate(s1, 0, seeds=(1,)))
    p1, before = w.plan, json.dumps(s1.to_dict())
    w.current = S2
    assert w.plan is None and w.faculty is not s1
    # a timetable computed for S2 lands in S2 even if S1 is on screen by then
    plan = generate(w.faculty, 0, seeds=(1,))
    w.current = S1
    w.set_plan(plan, S2)
    assert w.plan is p1 and w.semesters[S2].plan is plan
    w.current = S2
    w.delete_module("L1-INFO", w.faculty.formations["L1-INFO"]["modules"][0]["code"])
    w.delete_section("L1-INFO", "9")
    w.semesters[S2].delete_formation("M1-IL")
    w.set_skills("T003", modules=w.faculty.teachers["T003"].modules[1:])
    w.faculty.teachers["T002"].unavailable.add((0, 0))
    w.faculty.teachers["T002"].max_sessions = 9
    assert json.dumps(s1.to_dict()) == before and broken_rules(s1, p1) == []
    w.save()
    again = Work(w.path)
    assert again.current == S2
    for n in (S1, S2):
        assert json.dumps(again.semesters[n].to_dict()) == json.dumps(w.semesters[n].to_dict())


def test_staff_and_rooms_are_shared():
    w = work()
    a, b = w.semesters[S1].faculty, w.semesters[S2].faculty
    w.set_plan(generate(a, 0, seeds=(1,)))
    w.rename_teacher("T001", "Nom A")
    assert b.teachers["T001"].name == "Nom A"
    w.current = S2
    t = w.add_teacher()
    assert t == "T151" and t in a.teachers and a.teachers[t] is not b.teachers[t]
    assert all(t not in {s.teacher for s in f.sessions} for f in (a, b))
    s = next(s for s in b.sessions if s.type == "TP")
    w.set_types(t, ["TD"])
    w.assign(t, s.formation, s.section, s.module, "TP")  # the type is noted for the year, the module for S2
    assert a.teachers[t].types == b.teachers[t].types == ["TD", "TP"] and s.name in b.teachers[t].modules and not a.teachers[t].modules
    w.change_room("109T", "Amphi A", "Cours", 7)
    assert all("Amphi A" in f.lecture_rooms and "109T" not in f.all_rooms() and f.seats["Amphi A"] == 7 for f in (a, b))
    assert broken_rules(a, w.semesters[S1].plan) == []
    w.add_room("Labo X", "TP", 4)
    assert all("Labo X" in f.tp_rooms for f in (a, b))
    w.delete_room("Labo X")
    w.delete_teacher(t)
    assert all("Labo X" not in f.all_rooms() and t not in f.teachers for f in (a, b))
    for change in (lambda: w.add_room("amphi a", "TD", 4), lambda: w.change_room("Amphi A", "119t", "Cours", 4)):
        try:
            change()
        except Refused as e:
            print("  ", e)
        else:
            raise AssertionError
    assert a.all_rooms() == b.all_rooms()


def test_file_from_the_previous_version():
    """Its teachers have no modules: it is recognised, never read halfway or overwritten."""
    w = work()
    w.save()
    old = json.loads(w.path.read_text(encoding="utf-8"))
    for s in old["semesters"].values():
        for t in s["faculty"]["teachers"]:
            del t["modules"], t["types"]
    for d in (old, old["semesters"][S1]):
        text = json.dumps(d)
        w.path.write_text(text, encoding="utf-8")
        try:
            Work(w.path)
        except OldFile:
            assert w.path.read_text(encoding="utf-8") == text
        else:
            raise AssertionError


def test_shipped_file():
    shipped = json.loads(APP_FILE.read_text(encoding="utf-8"))
    assert list(shipped) == [S1, S2]
    a, b = Faculty.load(S1), Faculty.load(S2)
    assert all(x.name == f"Enseignant {t[1:]}" for f in (a, b) for t, x in f.teachers.items())
    assert {k: a.groups[k] for k in b.groups} == b.groups  # this year's sections and groups
    assert list(a.teachers) == list(b.teachers) and len(a.teachers) == 150 and a.all_rooms() == b.all_rooms()
    for f in (a, b):
        load = Counter(s.teacher for s in f.sessions if s.teacher)
        assert all(f.teachers[s.teacher].can(s) for s in f.sessions if s.teacher) and max(load.values()) <= 18 and len(load) == 150
        assert all(len(t.modules) <= 5 for t in f.teachers.values())
        assert sum(not s.teacher and not s.online for s in f.sessions) == 0
    types = Counter(tuple(t.types) for t in a.teachers.values())
    assert types["TP",] >= 15 and types["TD",] >= 20 and [t.types for t in a.teachers.values()] == [t.types for t in b.teachers.values()]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for name, test in list(globals().items()):
        if name.startswith("test_") and name.endswith(sys.argv[1] if len(sys.argv) > 1 else ""):
            test()
            print("ok ", name)
