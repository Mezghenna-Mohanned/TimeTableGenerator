"""Build the file the app ships with: this year's S1, and an S2 to start from.

    python -m edt.semesters

The faculty has not published this year's S2 yet. The one built here has this year's formations,
sections and groups, with the modules and hours of last year's S2.
"""
import json
import random
from collections import Counter

from .data import APP_FILE, ROOT, Faculty, Teacher
from .staff import build

S1, S2 = "S1 2026-2027", "S2 2026-2027"
LAST_S1 = ROOT / "data" / "usthb_2025-2026_S1.json"
LAST_S2 = ROOT / "data" / "usthb_2025-2026_S2.json"
TEACHERS = 150  # the size of the staff, as the faculty counts it
PARTLY_PUBLISHED = {"L3-ACAD"}  # last year's S2 timetable shows only a few of its sessions
NOTE = "Modules repris du S2 2025-2026, sections et groupes de cette année. À vérifier."


def second_semester(first):
    raw = json.loads(LAST_S2.read_text(encoding="utf-8"))
    before = {f["code"] for f in json.loads(LAST_S1.read_text(encoding="utf-8"))["formations"]}
    old = {f["code"]: f for f in raw["formations"]}
    f = Faculty.__new__(Faculty)
    f.days, f.times, f.note = first.days, first.times, NOTE
    # A formation that had an S1 last year and no S2 has no lessons in S2 (second year of Master).
    # One that is new this year is kept without modules, for the faculty to fill in.
    f.formations = {c: {**x, "modules": old[c]["modules"] if c in old else []}
                    for c, x in first.formations.items() if c in old or c not in before}
    f.groups = {k: list(g) for k, g in first.groups.items() if k[0] in f.formations}
    f.empty = {k for k in f.groups if k[0] in PARTLY_PUBLISHED or k[0] not in old
               or k[1] not in {s["name"] for s in old[k[0]]["sections"]}}

    # The same person has the same number in both semesters.
    f.teachers = {t: Teacher(t, first.teachers[t].name) for t in first.alias.values()}
    last = max(int(t[1:]) for t in first.teachers)
    names = [t["name"] for t in raw["teachers"] if t["name"] not in first.alias]
    random.Random(2026).shuffle(names)
    alias = dict(first.alias)
    for name in names:
        alias[name] = f.new_teacher(last)  # the next ones follow, so no number of S1 is reused

    official = [{**r, "teacher": alias.get(r["teacher"])} for r in raw["sessions"]
                if (r["formation"], r["section"]) in f.groups]
    for code, x in f.formations.items():
        for m in x["modules"]:
            if not any((m["cours_per_week"], m["td_per_group"], m["tp_per_group"], m["online_only"])):
                seen = Counter(r["section"] for r in official if (r["formation"], r["module"], r["type"]) == (code, m["code"], "Cours"))
                m["cours_per_week"] = max(seen.values(), default=1)
    f.sessions = f._sessions(official)
    f.next_id = len(f.sessions)
    f._tidy()

    # Rooms: every room of S1 with its type, plus those only seen in S2.
    known = [{"name": r, "type": t} for r, t in first.room_types.items()]
    f._rooms(known + [r for r in raw["rooms"] if r["name"] not in first.room_types], official)
    for r, n in first.seats.items():
        f.seats[r] = max(f.seats[r], n)
    f.lecture_rooms = sorted({*f.lecture_rooms, *first.lecture_rooms})
    return f


def share_rooms(a, b):
    """The faculty has the same rooms all year."""
    for x, y in ((a, b), (b, a)):
        for r, kind in y.room_types.items():
            x.room_types.setdefault(r, kind)
        for r, n in y.seats.items():
            x.seats[r] = max(x.seats[r], n)
        for mine, more in ((x.lecture_rooms, y.lecture_rooms), (x.td_rooms, y.td_rooms), (x.tp_rooms, y.tp_rooms)):
            mine[:] = sorted({*mine, *more})


def main():
    first = Faculty()
    second = second_semester(first)
    share_rooms(first, second)
    build([first, second], TEACHERS)
    data = {S1: first.to_dict(), S2: second.to_dict()}
    APP_FILE.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(APP_FILE)


if __name__ == "__main__":
    main()
