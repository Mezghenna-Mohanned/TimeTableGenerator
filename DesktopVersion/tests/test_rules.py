"""Run: python tests/test_rules.py [name]   (all tests, or one)"""
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from edt.check import broken_rules, quality
from edt.data import Faculty
from edt.planner import NoSolution, generate
from edt.swap import colour


def test_checker_sees_planted_errors():
    """The checker is only worth something if it notices each kind of error."""
    f = Faculty.load()
    plan = generate(f, 1, seeds=(1,))
    assert broken_rules(f, plan) == []
    by = lambda test: [s for s in f.sessions if test(s)]
    td = by(lambda s: s.type == "TD" and s.formation == "L1-INFO" and s.section == "1")
    cours = by(lambda s: s.type == "Cours" and s.formation == "L1-INFO" and s.section == "1")[0]
    p = plan.placed

    def expect(word, sid, value):
        old = p[sid]
        p[sid] = value
        found = broken_rules(f, plan)
        p[sid] = old
        assert any(word in line for line in found), (word, found)
    a = td[0]
    b = next(s for s in td if s.group == a.group and s.id != a.id)
    expect("Groupe", a.id, (*p[b.id][:2], p[a.id][2]))
    expect("Groupe", cours.id, (*p[a.id][:2], p[cours.id][2]))
    load = Counter(s.teacher for s in f.sessions if s.teacher)
    t1, t2 = by(lambda s: s.teacher == load.most_common(1)[0][0])[:2]
    expect("Enseignant", t1.id, (*p[t2.id][:2], p[t1.id][2]))
    other = next(s for s in by(lambda s: s.type == "TD") if s.id != a.id and p[s.id][:2] == p[a.id][:2])
    expect("Salle", a.id, (*p[a.id][:2], p[other.id][2]))
    expect("type de salle", a.id, (*p[a.id][:2], f.tp_rooms[0]))
    expect("trop petite", cours.id, (*p[cours.id][:2], next(r for r in f.lecture_rooms if f.seats[r] < 4)))
    mine = by(lambda s: (s.formation, s.section) == ("L1-INFO", "1"))[:6]
    before = {s.id: p[s.id] for s in mine}
    p.update({s.id: (d, *p[s.id][1:]) for d, s in enumerate(mine)})
    assert any("journée libre" in x for x in broken_rules(f, plan))
    p.update(before)
    expect("horaires", a.id, (0, 5, p[a.id][2]))
    f.teachers[a.teacher].unavailable.add(p[a.id][:2])
    assert any("indisponible" in x for x in broken_rules(f, plan))
    del p[a.id]
    assert any("Non placée" in x for x in broken_rules(f, plan))


def test_colouring():
    """Random sections: rows never repeat a group or teacher, and Koenig's minimum is reached."""
    rng = random.Random(0)
    for _ in range(3000):
        edges = [(rng.randrange(5), rng.randrange(9)) for _ in range(rng.randint(1, 40))]
        k, row = colour(edges)
        seen = defaultdict(set)
        for (g, t), r in zip(edges, row):
            assert r not in seen["g", g] and r not in seen["t", t] and 0 <= r < k
            seen["g", g].add(r)
            seen["t", t].add(r)
        assert k == max(Counter(["g%d" % g for g, _ in edges] + ["t%d" % t for _, t in edges]).values())


def test_seeds():
    f = Faculty.load()
    for seed in range(10, 16):
        plan = generate(f, 0, seeds=(seed,))
        assert broken_rules(f, plan) == [] and not plan.loosened, seed


def test_busy_teachers():
    """Extreme case: every teacher is away on two random days, plus random single slots."""
    f = Faculty.load()
    rng = random.Random(3)
    load = Counter(s.teacher for s in f.sessions)
    for t in f.teachers.values():
        for d in rng.sample(range(6), 2):
            t.unavailable |= {(d, s) for s in range(5)}
        if load[t.id] < 12:
            t.unavailable |= {(rng.randrange(6), rng.randrange(5)) for _ in range(3)}
    plan = generate(f, 15, seeds=(1,))
    assert broken_rules(f, plan) == []
    print("   assouplies :", plan.loosened, quality(f, plan))


def test_some_teachers_away():
    """Likely case: one teacher in three is away one full day."""
    f = Faculty.load()
    rng = random.Random(5)
    for t in f.teachers.values():
        if rng.random() < 1 / 3:
            d = rng.randrange(6)
            t.unavailable |= {(d, s) for s in range(5)}
    plan = generate(f, 15, seeds=(1,))
    assert broken_rules(f, plan) == []
    print("   assouplies :", plan.loosened, quality(f, plan))


def test_few_labs():
    """Only 20 labs: 507 TP for 600 places."""
    f = Faculty.load()
    f.tp_rooms = f.tp_rooms[:20]
    plan = generate(f, 5, seeds=(1,))
    assert broken_rules(f, plan) == []
    assert {plan.placed[s.id][2] for s in f.sessions if s.type == "TP" and s.formation not in f.own_room} <= set(f.tp_rooms)


def test_impossible_is_said():
    f = Faculty.load()
    f.tp_rooms = f.tp_rooms[:14]  # 420 places, too few
    for change in ("labs", "max", "slots"):
        if change == "max":
            f = Faculty.load()
            next(iter(f.teachers.values())).max_sessions = 1
        if change == "slots":
            f = Faculty.load()
            t = Counter(s.teacher for s in f.sessions if s.teacher).most_common(1)[0][0]
            f.teachers[t].unavailable = {(d, s) for d in range(4) for s in range(5)}
        try:
            generate(f, 0, seeds=(1,))
        except NoSolution as e:
            print("  ", change, ":", str(e).splitlines()[0])
        else:
            raise AssertionError(change)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for name, test in list(globals().items()):
        if name.startswith("test_") and name.endswith(sys.argv[1] if len(sys.argv) > 1 else ""):
            test()
            print("ok ", name)
