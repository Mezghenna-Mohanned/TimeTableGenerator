"""The faculty's own copy: every semester with its data and its last timetable.

The semesters are different programmes: modules, hours, sections, who teaches what and the
timetable belong to one semester. The people, what types they give, the rooms and the list of
formations are the same all year, so changing them here changes every semester.
"""
import json
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .data import APP_FILE, ROOT, Faculty, Teacher
from .edit import Editor, Refused, clean
from .planner import Plan

WORK_FILE = ROOT / "saved" / "work.json"


class OldFile(Exception):
    """Saved before teachers had their own modules."""


@dataclass
class Semester(Editor):
    faculty: Faculty
    plan: Plan | None = None
    made: str | None = None  # when the timetable was computed

    @classmethod
    def from_dict(cls, d):
        p = d.get("plan")
        return cls(Faculty.from_dict(d["faculty"]), p and Plan(
            {int(i): tuple(x) for i, x in p["placed"].items()}, {(c, s): days for c, s, days in p["free_days"]},
            p["cost"], {(c, s): n for c, s, n in p["loosened"]}), d.get("made"))

    def to_dict(self):
        p = self.plan
        return {"faculty": self.faculty.to_dict(), "made": self.made, "plan": p and {
            "placed": p.placed, "cost": p.cost,
            "free_days": [[*k, v] for k, v in p.free_days.items()],
            "loosened": [[*k, v] for k, v in p.loosened.items()]}}


def _of_current(name):
    """An attribute of Work that is really the current semester's."""
    return property(lambda self: getattr(self.semesters[self.current], name),
                    lambda self, value: setattr(self.semesters[self.current], name, value))


class Work(Editor):
    faculty, plan, made = _of_current("faculty"), _of_current("plan"), _of_current("made")

    def __init__(self, path=WORK_FILE):
        self.path = Path(path)
        shipped = json.loads(APP_FILE.read_text(encoding="utf-8"))
        first = next(iter(shipped))
        saved = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {"semesters": {}}
        if "semesters" not in saved or any("modules" not in t for x in saved["semesters"].values() for t in x["faculty"]["teachers"]):
            raise OldFile
        self.semesters = {n: Semester.from_dict(saved["semesters"].get(n) or {"faculty": f}) for n, f in shipped.items()}
        for n, d in saved["semesters"].items():
            if n not in self.semesters:
                self.semesters[n] = Semester.from_dict(d)
        self.current = saved.get("current", first)

    def others(self):
        return [s for n, s in self.semesters.items() if n != self.current]

    def set_plan(self, plan, semester=None):
        """Keep a new timetable. Sessions removed while it was being computed are left out."""
        s = self.semesters[semester or self.current]
        now = {x.id for x in s.faculty.sessions}
        plan.placed = {i: p for i, p in plan.placed.items() if i in now}
        s.plan, s.made = plan, datetime.now().strftime("%d/%m/%Y à %H:%M")
        self.save()

    def save(self):
        d = {"current": self.current, "semesters": {n: s.to_dict() for n, s in self.semesters.items()}}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # written beside the file then swapped in, so a crash cannot leave half a file
        new = self.path.with_suffix(".tmp")
        new.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(new, self.path)

    # ---- the staff, the same all year -----------------------------------
    def add_teacher(self):
        last = max(int(t[1:]) for s in self.semesters.values() for t in s.faculty.teachers or ["T0"])
        tid = self.faculty.new_teacher(last)
        for s in self.others():
            s.faculty.teachers[tid] = Teacher(tid, self.faculty.teachers[tid].name)
        return tid

    def rename_teacher(self, teacher, name):
        for s in self.semesters.values():
            s.faculty.teachers[teacher].name = name

    def set_types(self, teacher, types):
        for s in self.semesters.values():
            s.set_skills(teacher, types=types)

    def assign(self, teacher, *what):
        super().assign(teacher, *what)
        if teacher:
            self.set_types(teacher, self.faculty.teachers[teacher].types)

    def delete_teacher(self, teacher):
        for s in self.semesters.values():
            s.delete_teacher(teacher)

    # ---- rooms, the same all year ---------------------------------------
    def add_room(self, name, kind, groups):
        return [s.add_room(name, kind, groups) for s in self.semesters.values()][0]

    def change_room(self, room, name, kind, groups):
        return [s.change_room(room, name, kind, groups) for s in self.semesters.values()][0]

    def delete_room(self, room):
        for s in self.semesters.values():
            s.delete_room(room)

    # ---- formations: listed all year, taught or not in a semester -------
    def formation_codes(self):
        return list(dict.fromkeys(c for s in self.semesters.values() for c in s.faculty.formations))

    def formation(self, code):
        return next(s.faculty.formations[code] for s in self.semesters.values() if code in s.faculty.formations)

    def _having(self, code):
        return [s for s in self.semesters.values() if code in s.faculty.formations]

    def add_formation(self, code, name, cycle, year):
        if any(clean(code).casefold() == c.casefold() for c in self.formation_codes()):
            raise Refused(f"Le code {clean(code)} est déjà pris.")
        return [s.add_formation(code, name, cycle, year) for s in self.semesters.values()][0]

    def change_formation(self, code, name, cycle, year):
        for s in self._having(code):
            s.change_formation(code, name, cycle, year)

    def delete_formation(self, code):
        if any(len(s.faculty.formations) == 1 for s in self._having(code)):
            raise Refused("Il faut garder au moins une formation par semestre.")
        for s in self._having(code):
            s.delete_formation(code)

    def bring_formation(self, code, semester):
        """Start teaching a formation in a semester that had nothing for it: same sections, no modules yet."""
        x, target = self.formation(code), self.semesters[semester]
        source = self._having(code)[0]
        target.add_formation(code, x["name"], x["cycle"], x["year"])
        for sec in source.sections(code):
            target.add_section(code, sec, len(source.faculty.groups[code, sec]))
