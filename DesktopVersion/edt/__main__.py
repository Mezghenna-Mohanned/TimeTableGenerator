"""python -m edt [formation section] [--seconds 60] [--semester "S2 2026-2027"]

Command line version of the window: plan the whole faculty, check it, save it to output/plan.json and print one section.
"""
import argparse
import json
import sys

from .check import broken_rules, quality
from .data import ROOT
from .planner import NoSolution, generate
from .store import Work


def grid(f, plan, code, section):
    """One table per day: a line per slot, a column per group."""
    groups = f.groups[code, section]
    cells = {}
    for s in f.sessions:
        if (s.formation, s.section) == (code, section):
            day, slot, room = plan.placed[s.id]
            who = f.teachers[s.teacher].name.replace("Enseignant ", "E") if s.teacher else "-"
            for g in [s.group] if s.group else groups:
                cells[day, slot, g] = f"{s.type} {s.module[:9]} {who} {room or 'en ligne'}"
    lines = []
    for d, day in enumerate(f.days):
        if not any(k[0] == d for k in cells):
            lines.append(f"\n{day} : LIBRE")
            continue
        lines.append(f"\n{day:<12}" + "".join(f"{g:<32}" for g in groups))
        for i, time in enumerate(f.times):
            if any((d, i, g) in cells for g in groups):
                lines.append(f"{time:<12}" + "".join(f"{cells.get((d, i, g), ''):<32}" for g in groups))
    return "\n".join(lines)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="edt")
    p.add_argument("formation", nargs="?", default="ING1-INFO")
    p.add_argument("section", nargs="?", default="A")
    p.add_argument("--seconds", type=float, default=60)
    work = Work()
    p.add_argument("--semester", choices=work.semesters, default=work.current)
    a = p.parse_args()
    f = work.semesters[a.semester].faculty
    if (a.formation, a.section) not in f.groups:
        p.error("section inconnue. Choix : " + ", ".join(" ".join(k) for k in f.groups))
    try:
        plan = generate(f, a.seconds)
    except NoSolution as e:
        sys.exit(f"Pas de solution : {e}")
    bad = broken_rules(f, plan)
    rows = [{**vars(s), "day": f.days[plan.placed[s.id][0]], "time": f.times[plan.placed[s.id][1]],
             "room": plan.placed[s.id][2]} for s in f.sessions]
    out = ROOT / "output" / "plan.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"free_days": {" ".join(k): [f.days[d] for d in ds] for k, ds in plan.free_days.items()},
                               "sessions": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(grid(f, plan, a.formation, a.section))
    print(f"\n{len(rows)} séances placées, règles non respectées : {len(bad)}")
    for line in bad:
        print("  ", line)
    for name, value in quality(f, plan).items():
        print(f"  {name:<32}{value}")
    if plan.loosened:
        print("  Sections assouplies :", ", ".join(" ".join(k) for k in plan.loosened))


if __name__ == "__main__":
    main()
