"""Read the USTHB data and list every session to plan, with placeholder teachers.

Sessions come from the weekly volume of each module, so every group gets all its
lectures, TD and TP. The official timetable only tells who teaches whom and where.
"""
import json
import random
import re
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT / "data" / "usthb_2026-2027_S1.json"  # from the site, with the real names
APP_FILE = Path(__file__).resolve().parent / "faculty.json"  # {semester: data} the app ships with, no real names
TYPES = ("Cours", "TD", "TP")
DEFAULT_GROUPS = 4  # for the sections the faculty lists with an empty timetable


@dataclass
class Session:
    id: int
    formation: str
    section: str
    group: str | None  # None: the whole section attends
    module: str
    name: str
    type: str  # Cours, TD, TP or En ligne
    teacher: str | None  # teacher id
    online: bool


@dataclass
class Teacher:
    id: str
    name: str
    max_sessions: int = 0  # per week; 0 means no limit
    unavailable: set = field(default_factory=set)  # {(day, slot)}
    types: list = field(default_factory=lambda: list(TYPES))  # what this person gives: Cours, TD, TP
    modules: list = field(default_factory=list)  # names of the modules this person can teach, this semester

    def can(self, session):
        return session.name in self.modules and skill(session.type) in self.types


def skill(kind):
    """An online lecture asks for the same skill as a lecture."""
    return "Cours" if kind == "En ligne" else kind


class Faculty:
    """One semester. Built from the site data with Faculty(), or read from the app's file with Faculty.load()."""
    note = ""  # shown with the formations when the data needs a human eye

    def __init__(self, path=DATA_FILE):
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        self.days = raw["days"]
        self.times = [s["time"] for s in raw["time_slots"]]
        self.formations = {f["code"]: f for f in raw["formations"]}
        self.groups = {}  # (formation, section) -> group names
        self.empty = set()
        for code, f in self.formations.items():
            for s in f["sections"]:
                self.groups[code, s["name"]] = s["groups"] or [f"G{i + 1}" for i in range(DEFAULT_GROUPS)]
                if s["group_count"] is None:
                    self.empty.add((code, s["name"]))
        self.teachers = {}
        names = [t["name"] for t in raw["teachers"]]
        random.Random(2026).shuffle(names)  # the numbering must not follow the alphabet
        self.alias = {name: self.new_teacher() for name in names}  # real name -> placeholder; never written to a file
        official = [{**r, "teacher": self.alias.get(r["teacher"])} for r in raw["sessions"]]
        self.sessions = self._sessions(official)
        self.next_id = len(self.sessions)  # never reused, so a timetable cannot mistake a session
        self._tidy()
        self._rooms(raw["rooms"], raw["sessions"])

    def year(self, formation):
        """Year of study since the start: a first-year Master student is in year 4."""
        f = self.formations[formation]
        return f["year"] + (3 if f["cycle"] == "Master" else 0)

    def all_rooms(self):
        return sorted({*self.lecture_rooms, *self.td_rooms, *self.tp_rooms, *self.own_room.values()})

    def _tidy(self):
        """Weekly hours and online lectures, as they really are in the sessions."""
        for code, f in self.formations.items():
            first = next(s for c, s in self.groups if c == code)
            for m in f["modules"]:
                m["name"] = m["name"] or m["code"]
                mine = [s for s in self.sessions if (s.formation, s.module) == (code, m["code"]) and s.group is None]
                m["online"] = any(s.online for s in mine)
                m["cours_per_week"] = sum(s.section == first for s in mine)
                for s in mine:
                    s.type = "En ligne" if s.online else "Cours"

    # ---- teachers -------------------------------------------------------
    def new_teacher(self, after=0):
        """Add a teacher numbered after every teacher here, and after `after`."""
        tid = f"T{max([after, *(int(t[1:]) for t in self.teachers)]) + 1:03d}"
        self.teachers[tid] = Teacher(tid, f"Enseignant {tid[1:]}")
        return tid

    # ---- sessions -------------------------------------------------------
    def _sessions(self, official):
        taught = defaultdict(Counter)  # (formation, section, module, type) -> (group, teacher) counts
        count = Counter()
        online = set()
        for r in official:
            k = (r["formation"], r["section"], r["module"], r["type"])
            taught[k][r["group"], r["teacher"]] += 1
            count[k, r["group"]] += 1
            if r["online"]:
                online.add((r["formation"], r["module"], r["type"]))
        out = []

        def add(code, sec, group, m, kind, teacher):
            out.append(Session(len(out), code, sec, group, m["code"], m["name"] or m["code"], kind, teacher,
                               (code, m["code"], kind) in online))
        for (code, sec), groups in self.groups.items():
            for m in self.formations[code]["modules"]:
                if m["online_only"]:
                    kind = "En ligne" if not m["cours_per_week"] else "Cours"
                    add(code, sec, None, m, kind, None)
                    continue
                k = (code, sec, m["code"], "Cours")
                known = [t for (_, t), c in taught[k].most_common() if t for _ in range(c)]
                if m["cours_per_week"] and not known:
                    known = [self.new_teacher()]
                for i in range(m["cours_per_week"]):
                    add(code, sec, None, m, "Cours", known[min(i, len(known) - 1)])
                for kind, volume in (("TD", m["td_per_group"]), ("TP", m["tp_per_group"])):
                    if volume:
                        k = (code, sec, m["code"], kind)
                        need = self._need(k, groups, volume, count)
                        staff = self._share(need, taught[k])
                        for g, n in need.items():
                            for _ in range(n):
                                add(code, sec, g, m, kind, staff[g])
        return out

    def _need(self, k, groups, volume, count):
        """Sessions per group. A module that few groups take, from year 3, is an option: leave it so."""
        having = sum(count[k, g] > 0 for g in groups)
        option = self.year(k[0]) > 2 and k[:2] not in self.empty and having <= len(groups) / 2
        return {g: (min(volume, count[k, g]) if option else volume) for g in groups}

    def _share(self, need, taught):
        """One teacher per group: the official one, else the least busy of the module, else a new one."""
        staff, load = {}, Counter()
        for g in need:
            own = Counter({t: c for (gg, t), c in taught.items() if gg == g and t})
            if own:
                staff[g] = own.most_common(1)[0][0]
                load[staff[g]] += need[g]
        known = {t for (_, t) in taught if t}
        waiting = [g for g in need if g not in staff and need[g]]
        if waiting and not known:
            known = {self.new_teacher() for _ in range(1 + (len(waiting) > 3))}
        for g in waiting:
            staff[g] = min(sorted(known), key=lambda t: load[t])
            load[staff[g]] += need[g]
        return staff

    # ---- rooms ----------------------------------------------------------
    def _rooms(self, rooms, official):
        self.room_types = {r["name"]: r["type"] for r in rooms}
        self.used = defaultdict(Counter)  # (formation, type) -> rooms used officially
        self.seats = Counter()  # lecture room -> groups of the largest section seen in it
        for r in official:
            if r["room"]:
                self.used[r["formation"], r["type"]][r["room"]] += 1
                if r["type"] == "Cours":
                    size = len(self.groups[r["formation"], r["section"]])
                    self.seats[r["room"]] = max(self.seats[r["room"]], size)
        common = [r for r in self.room_types if not r.startswith("SIGL")]
        self.td_rooms = sorted(r for r in common if re.fullmatch(r"BM[\d-]+|\d+D?", r))
        self.tp_rooms = sorted(r for r in common if re.fullmatch(r"TP\.?C?\d+[AB]?|E\d\.\d+", r) and self.room_types[r] == "TP")
        self.lecture_rooms = sorted(r for r in common if r in self.seats and self.room_types[r] in ("Cours", "Conférence") and "salle" not in r)
        # distance-learning sections always stay in their own room
        self.own_room = {c: self.used[c, "Cours"].most_common(1)[0][0] for c in self.formations if c.endswith("SIGL")}

    # ---- the app's own file ---------------------------------------------
    def to_dict(self):
        """Everything the app needs, and nothing that names a real teacher."""
        modules = ("code", "name", "cours_per_week", "td_per_group", "tp_per_group", "online")
        return {
            "days": self.days, "times": self.times, "note": self.note,
            "formations": [{"code": c, "name": f["name"], "cycle": f["cycle"], "year": f["year"],
                            "modules": [{k: m[k] for k in modules} for m in f["modules"]]}
                           for c, f in self.formations.items()],
            "groups": [[*k, g] for k, g in self.groups.items()],
            "teachers": [{**asdict(t), "unavailable": sorted(t.unavailable)} for t in self.teachers.values()],
            "sessions": [asdict(s) for s in self.sessions], "next_id": self.next_id,
            "room_types": self.room_types, "seats": dict(self.seats), "own_room": self.own_room,
            "used": [[*k, dict(c)] for k, c in self.used.items()],
            "rooms": {"TD": self.td_rooms, "TP": self.tp_rooms, "Cours": self.lecture_rooms},
        }

    @classmethod
    def from_dict(cls, d):
        f = cls.__new__(cls)
        f.days, f.times, f.note = d["days"], d["times"], d["note"]
        f.formations = {x["code"]: x for x in d["formations"]}
        f.groups = {(c, s): g for c, s, g in d["groups"]}
        f.teachers = {t["id"]: Teacher(**{**t, "unavailable": {tuple(x) for x in t["unavailable"]}})
                      for t in d["teachers"]}
        f.sessions, f.next_id = [Session(**s) for s in d["sessions"]], d["next_id"]
        f.room_types, f.seats, f.own_room = d["room_types"], Counter(d["seats"]), d["own_room"]
        f.used = defaultdict(Counter, {(c, kind): Counter(n) for c, kind, n in d["used"]})
        f.td_rooms, f.tp_rooms, f.lecture_rooms = d["rooms"]["TD"], d["rooms"]["TP"], d["rooms"]["Cours"]
        return f

    @classmethod
    def load(cls, semester=None, path=APP_FILE):
        """A semester the app ships with; the first one by default."""
        shipped = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls.from_dict(shipped[semester or next(iter(shipped))])
