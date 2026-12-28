"""The faculty's own copy: teachers, who teaches what, and the last timetable."""
import json
import os
from datetime import datetime
from pathlib import Path

from .data import ROOT, Faculty
from .edit import Editor
from .planner import Plan

WORK_FILE = ROOT / "saved" / "work.json"


class Work(Editor):
    def __init__(self, path=WORK_FILE):
        self.path = Path(path)
        self.plan, self.made = None, None
        if self.path.exists():
            d = json.loads(self.path.read_text(encoding="utf-8"))
            self.faculty = Faculty.from_dict(d["faculty"])
            if d["plan"]:
                self.made = d["made"]
                self.plan = Plan({int(i): tuple(p) for i, p in d["plan"]["placed"].items()},
                                 {(c, s): days for c, s, days in d["plan"]["free_days"]}, d["plan"]["cost"],
                                 {(c, s): n for c, s, n in d["plan"]["loosened"]})
        else:
            self.faculty = Faculty.load()

    def set_plan(self, plan):
        """Keep a new timetable. Sessions removed while it was being computed are left out."""
        now = {s.id for s in self.faculty.sessions}
        plan.placed = {i: p for i, p in plan.placed.items() if i in now}
        self.plan, self.made = plan, datetime.now().strftime("%d/%m/%Y à %H:%M")
        self.save()

    def save(self):
        p = self.plan
        d = {"faculty": self.faculty.to_dict(), "made": self.made, "plan": p and {
            "placed": p.placed, "cost": p.cost,
            "free_days": [[*k, v] for k, v in p.free_days.items()],
            "loosened": [[*k, v] for k, v in p.loosened.items()]}}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # written beside the file then swapped in, so a crash cannot leave half a file
        new = self.path.with_suffix(".tmp")
        new.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(new, self.path)

    # ---- edits ----------------------------------------------------------
    def teaching(self, teacher):
        """[(formation, section, module code, type, [groups])] taught by a teacher."""
        found = {}
        for s in self.faculty.sessions:
            if s.teacher == teacher:
                groups = found.setdefault((s.formation, s.section, s.module, s.type), [])
                if s.group and s.group not in groups:
                    groups.append(s.group)
        return [(*k, g) for k, g in found.items()]

    def assign(self, teacher, formation, section, module, kind, groups=None):
        """Give a module to a teacher (None: to nobody). Without groups, the whole section."""
        for s in self.faculty.sessions:
            if (s.formation, s.section, s.module, s.type) == (formation, section, module, kind):
                if not groups or s.group in groups:
                    s.teacher = teacher

    def release(self, teacher, formation, section, module, kind):
        """Take a module away from a teacher; other teachers of the module keep their share."""
        for s in self.faculty.sessions:
            if (s.teacher, s.formation, s.section, s.module, s.type) == (teacher, formation, section, module, kind):
                s.teacher = None

    def delete_teacher(self, teacher):
        for s in self.faculty.sessions:
            if s.teacher == teacher:
                s.teacher = None
        del self.faculty.teachers[teacher]
