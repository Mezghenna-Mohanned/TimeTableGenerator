"""Run: python tests/test_edit.py   Random edits of the data, with the consequences checked each time."""
import random
import sys
import tempfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from edt.check import broken_rules, quality
from edt.edit import Refused
from edt.planner import NoSolution, check_input, generate
from edt.sheet import build
from edt.store import Work


def refused(call, *args):
    try:
        call(*args)
    except Refused:
        return True
    return False


def consistent(w):
    """Everything still refers to things that exist, and hours match the sessions."""
    f = w.faculty
    assert len({s.id for s in f.sessions}) == len(f.sessions) and all(s.id < f.next_id for s in f.sessions)
    count = Counter()
    for s in f.sessions:
        m = w.module(s.formation, s.module)
        assert s.name == m["name"] and (s.group is None or s.group in f.groups[s.formation, s.section])
        assert s.teacher is None or f.teachers[s.teacher].can(s)
        count[s.formation, s.section, s.group, s.module, "C" if s.group is None else s.type] += 1
    for (code, sec), groups in f.groups.items():
        assert len(set(groups)) == len(groups) > 0
        for m in f.formations[code]["modules"]:
            assert count[code, sec, None, m["code"], "C"] == m["cours_per_week"], (code, sec, m)
            for kind, key in (("TD", "td_per_group"), ("TP", "tp_per_group")):
                n = [count[code, sec, g, m["code"], kind] for g in groups]
                assert all(x <= m[key] for x in n) and (f.year(code) > 2 or set(n) == {m[key]}), (code, sec, m, n)
    names = {m["name"] for x in f.formations.values() for m in x["modules"]}
    assert all(set(t.modules) <= names and len(set(t.modules)) == len(t.modules) for t in f.teachers.values())
    others = [x.faculty for x in w.semesters.values()]
    assert all(set(x.teachers) == set(f.teachers) and x.all_rooms() == f.all_rooms() for x in others)
    assert all(x.teachers[t].name == y.name and x.teachers[t].types == y.types for x in others for t, y in f.teachers.items())
    pools = [*f.lecture_rooms, *f.td_rooms, *f.tp_rooms]
    assert len(set(pools)) == len(pools) and all(r in f.room_types for r in f.all_rooms())
    if w.plan:
        assert set(w.plan.placed) <= {s.id for s in f.sessions}


def test_random_edits():
    rng = random.Random(1)
    w = Work(Path(tempfile.mkdtemp()) / "w.json")
    w.set_plan(generate(w.faculty, 0, seeds=(1,)))
    done = Counter()
    for step in range(600):
        f = w.faculty
        code = rng.choice(list(f.formations))
        secs, mods = w.sections(code), f.formations[code]["modules"]
        hours = (rng.randint(0, 2), rng.randint(0, 2), rng.randint(0, 1), rng.random() < 0.1)
        do = rng.choice(["add_module", "change_module", "delete_module", "add_section", "change_section", "delete_section",
                         "add_formation", "delete_formation", "change_formation", "add_room", "change_room", "delete_room",
                         "add_teacher", "delete_teacher", "set_types", "set_skills", "assign", "complete"])
        try:
            if do == "add_module":
                w.add_module(code, rng.choice(["Test", "Réseaux", f"M{step}"]), *hours)
            elif do == "change_module" and mods:
                m = rng.choice(mods)
                w.change_module(code, m["code"], rng.choice([m["name"], f"N{step}"]), *hours)
            elif do == "delete_module" and len(mods) > 3:
                w.delete_module(code, rng.choice(mods)["code"])
            elif do == "add_section":
                w.add_section(code, rng.choice("ABCDEZ"), rng.randint(1, 4))
            elif do == "change_section" and secs:
                w.change_section(code, rng.choice(secs), rng.choice("ABCDEZ"), rng.randint(1, 4))
            elif do == "delete_section" and secs:
                w.delete_section(code, rng.choice(secs))
            elif do == "add_formation":
                w.add_formation(f"X{step}", f"Formation {step}", "Licence", rng.randint(1, 3))
            elif do == "delete_formation" and len(f.formations) > 25:
                w.delete_formation(code)
            elif do == "change_formation":
                w.change_formation(code, "Nom", "Master", 1)
            elif do == "add_teacher":
                w.add_teacher()
            elif do in ("delete_teacher", "set_types", "set_skills", "assign"):
                t = rng.choice(list(f.teachers))
                if do == "delete_teacher":
                    w.delete_teacher(t)
                elif do == "set_types":
                    w.set_types(t, rng.sample(["Cours", "TD", "TP"], rng.randint(0, 3)))
                elif do == "set_skills":
                    w.set_skills(t, modules=rng.sample(w.module_names(), 3))
                else:
                    s = rng.choice(f.sessions)
                    w.assign(t, s.formation, s.section, s.module, s.type, [s.group])
            elif do == "complete":
                w.complete()
            else:
                r = rng.choice(f.all_rooms())
                kind = rng.choice(["Cours", "TD", "TP"])
                if do == "add_room":
                    w.add_room(f"R{step}", kind, 4)
                elif do == "change_room":
                    w.change_room(r, rng.choice([r, f"S{step}"]), kind if r not in f.own_room.values() else w.room_type(r), 4)
                elif do == "delete_room":
                    w.delete_room(r)
        except Refused:
            done["refused"] += 1
        done[do] += 1
        consistent(w)
        if step % 60 == 0:
            broken_rules(w.faculty, w.plan), quality(w.faculty, w.plan)
            for k in w.faculty.groups:
                build(w, "section", k)
            w.save()
            again = Work(w.path)
            assert again.faculty.to_dict() == w.faculty.to_dict() and again.plan == w.plan
    print("  ", dict(done))


def test_skills():
    w = Work(Path(tempfile.mkdtemp()) / "w.json")
    f, g = (s.faculty for s in w.semesters.values())
    assert len(f.teachers) == 150 and not w.missing()
    load = Counter(s.teacher for s in f.sessions if s.teacher)
    # someone who stops giving TP loses exactly the TP, in both semesters, and others take them
    t = next(t for t, x in f.teachers.items() if set(x.types) == {"Cours", "TP"} and all(
        any(s.teacher == t and s.type == "TP" for s in y.sessions) for y in (f, g)))
    lost = [s for y in (f, g) for s in y.sessions if s.teacher == t and s.type == "TP"]
    kept = sum(s.teacher == t for y in (f, g) for s in y.sessions) - len(lost)
    w.set_types(t, ["Cours"])
    assert all(s.teacher is None for s in lost) and kept == sum(s.teacher == t for y in (f, g) for s in y.sessions)
    left = [s for x in w.semesters.values() for s in x.complete()]
    assert all(s.teacher != t for s in lost) and all(s.teacher or s in left for s in lost)
    for s in left:  # only when nobody else can
        y = f if s in f.sessions else g
        now = Counter(x.teacher for x in y.sessions)
        same = {x.teacher for x in y.sessions if (x.formation, x.section, x.group, x.module, x.type) == (s.formation, s.section, s.group, s.module, s.type)}
        assert not [x for x in y.teachers.values() if x.can(s) and now[x.id] < 14 and same == {None}], s
    consistent(w)
    # a deleted teacher: the sessions go to qualified people, one per group, within limits
    t = load.most_common(1)[0][0]
    w.delete_teacher(t)
    w.complete()
    consistent(w)
    who = {}
    for s in f.sessions:
        if s.group and s.teacher:
            who.setdefault((s.formation, s.section, s.group, s.module, s.type), set()).add(s.teacher)
    assert all(len(x) == 1 for x in who.values()) and max(Counter(s.teacher for s in f.sessions if s.teacher).values()) <= 18
    # a new name follows the people who give the module
    code, m = "ING1-INFO", w.module("ING1-INFO", "ALG")
    givers = {s.teacher for s in f.sessions if (s.formation, s.module) == (code, "ALG")} - {None}
    w.change_module(code, "ALG", "Algèbre nouvelle", *(m[k] for k in ("cours_per_week", "td_per_group", "tp_per_group", "online")))
    assert givers and all("Algèbre nouvelle" in f.teachers[t].modules for t in givers)
    consistent(w)
    # one more TD: same person as before
    m = w.module(code, "ALG")
    w.change_module(code, "ALG", m["name"], m["cours_per_week"], m["td_per_group"] + 1, m["tp_per_group"], m["online"])
    consistent(w)
    t = w.add_teacher()
    w.set_skills(t, modules=["Algèbre nouvelle"])
    w.delete_module(code, "ALG")
    assert f.teachers[t].modules == []


def test_formation_in_the_other_semester():
    w = Work(Path(tempfile.mkdtemp()) / "w.json")
    s1, s2 = w.semesters
    b = w.semesters[s2]
    assert "M2-IL" not in b.faculty.formations
    w.bring_formation("M2-IL", s2)
    assert b.faculty.groups["M2-IL", "A"] == w.faculty.groups["M2-IL", "A"] and b.faculty.formations["M2-IL"]["modules"] == []
    b.add_module("M2-IL", "Stage", 1, 0, 0, False)
    assert "Stage" not in w.module_names() and len(b.missing()) == 1
    w.delete_formation("M2-IL")
    assert "M2-IL" not in w.formation_codes()


def test_exact_effects():
    w = Work(Path(tempfile.mkdtemp()) / "w.json")
    f = w.faculty
    w.set_plan(generate(f, 0, seeds=(1,)))
    n, before = len(f.sessions), {s.id: s.teacher for s in f.sessions}
    w.add_module("ING1-INFO", "Anglais", 1, 1, 0, False)
    assert len(f.sessions) == n + 4 + 16 and w.unassigned("ING1-INFO", "Anglais") == 20
    assert all(before[s.id] == s.teacher for s in f.sessions if s.id in before)
    assert sum("Non placée" in x for x in broken_rules(f, w.plan)) == 20
    plan = generate(f, 2, seeds=(1,))
    assert broken_rules(f, plan) == []
    w.set_plan(plan)
    w.change_module("ING1-INFO", "Anglais", "Anglais", 1, 0, 0, True)
    assert len(f.sessions) == n + 4 and all(s.online for s in f.sessions if (s.formation, s.module) == ("ING1-INFO", "Anglais"))
    w.delete_module("ING1-INFO", "Anglais")
    assert len(f.sessions) == n and broken_rules(f, plan) == []
    # one group less, then back: the other groups do not move
    others = {i: p for i, p in plan.placed.items()}
    w.change_section("L1-INFO", "1", "1", 3)
    assert broken_rules(f, plan) == [] and all(others[i] == p for i, p in plan.placed.items())
    w.change_section("L1-INFO", "1", "1", 4)
    assert len(broken_rules(f, plan)) == 7
    # an option keeps its groups when its hours change
    code, mod, kind, have = next((s.formation, s.module, s.type, g) for s in f.sessions if s.group and f.year(s.formation) > 2
                                 for g in [{x.group for x in f.sessions if (x.formation, x.module, x.type) == (s.formation, s.module, s.type)}]
                                 if len(g) < len(f.groups[s.formation, s.section]))
    m = w.module(code, mod)
    w.change_module(code, mod, m["name"], m["cours_per_week"], *(2 if k == kind else m[key] for k, key in
                                                                 (("TD", "td_per_group"), ("TP", "tp_per_group"))), m["online"])
    assert {x.group for x in f.sessions if (x.formation, x.module, x.type) == (code, mod, kind)} == have
    assert refused(w.add_section, "L1-INFO", " 2 ", 4) and refused(
        w.add_module, "L1-INFO", f.formations["L1-INFO"]["modules"][0]["name"].upper(), 1, 0, 0, False)
    assert refused(w.add_formation, "l1-info", "x", "Licence", 1) and refused(w.add_room, "109t", "TD", 0)


def test_rooms_and_messages():
    w = Work(Path(tempfile.mkdtemp()) / "w.json")
    f = w.faculty
    w.set_plan(generate(f, 0, seeds=(1,)))
    used = Counter(r for *_, r in w.plan.placed.values())
    w.change_room("109T", "Amphi A", "Cours", 4)
    assert broken_rules(f, w.plan) == [] and sum(r == "Amphi A" for *_, r in w.plan.placed.values()) == used["109T"]
    lab = max(f.tp_rooms, key=lambda r: used[r])
    w.delete_room(lab)
    assert sum("Salle supprimée" in x for x in broken_rules(f, w.plan)) == used[lab]
    w.change_section("L1-INFO", "2", "2", 5)
    assert "5 groupes" in "".join(check_input(f))
    w.change_room("Amphi A", "Amphi A", "Cours", 5)
    assert check_input(f) == []
    w.add_formation("NEW", "Nouvelle", "Licence", 1)  # no section yet
    w.add_section("NEW", "A", 2)  # no module yet
    w.add_module("NEW", "Réseaux", 2, 1, 1, False)
    w.delete_room("SIGL")  # this formation now uses the common rooms
    plan = generate(f, 2, seeds=(1,))
    assert broken_rules(f, plan) == []
    for r in f.tp_rooms[12:]:
        w.delete_room(r)
    try:
        generate(f, 0, seeds=(1,))
    except NoSolution as e:
        print("  ", e)
    else:
        raise AssertionError


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for name, test in list(globals().items()):
        if name.startswith("test_") and name.endswith(sys.argv[1] if len(sys.argv) > 1 else ""):
            test()
            print("ok ", name)
