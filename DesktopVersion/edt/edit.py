"""Changes to formations, modules, sections, groups and rooms.

Sessions follow from the weekly hours, so every change adds or removes exactly the sessions
it concerns. The others keep their teacher and their place in the current timetable.
"""
from .data import Session

HOURS = (("TD", "td_per_group"), ("TP", "tp_per_group"))


class Refused(Exception):
    """An edit that makes no sense; the message is shown to the person."""


def clean(text):
    return " ".join(text.split())


class Editor:
    """Needs self.faculty and self.plan."""

    # ---- helpers --------------------------------------------------------
    def _new(self, code, section, group, m, kind, teacher=None):
        f = self.faculty
        f.sessions.append(Session(f.next_id, code, section, group, m["code"], m["name"], kind, teacher, kind == "En ligne"))
        f.next_id += 1

    def _drop(self, unwanted):
        """Remove the sessions for which unwanted(session) is true, also from the timetable."""
        f = self.faculty
        gone = {s.id for s in f.sessions if unwanted(s)}
        f.sessions = [s for s in f.sessions if s.id not in gone]
        if self.plan:
            for i in gone:
                self.plan.placed.pop(i, None)

    def _resize(self, have, wanted, create):
        """Bring a list of similar sessions to the wanted number, last ones out first."""
        gone = {s.id for s in have[wanted:]}
        if gone:
            self._drop(lambda s: s.id in gone)
        for _ in range(wanted - len(have)):
            create(have[-1].teacher if have else None)

    def module(self, code, module):
        return next(m for m in self.faculty.formations[code]["modules"] if m["code"] == module)

    def sections(self, code):
        return [s for c, s in self.faculty.groups if c == code]

    def unassigned(self, code, module=None):
        """Sessions with a room but no teacher yet."""
        return sum(s.formation == code and module in (None, s.module) and not s.teacher and not s.online
                   for s in self.faculty.sessions)

    # ---- modules --------------------------------------------------------
    def _module_name(self, code, name, but=None):
        name = clean(name)
        if not name:
            raise Refused("Donnez un nom au module.")
        if any(m["name"].casefold() == name.casefold() and m["code"] != but for m in self.faculty.formations[code]["modules"]):
            raise Refused(f"Le module {name} existe déjà dans cette formation.")
        return name

    def add_module(self, code, name, cours, td, tp, online):
        name = self._module_name(code, name)
        modules = self.faculty.formations[code]["modules"]
        key, n = name, 2
        while any(m["code"] == key for m in modules):  # an older module may keep this key after a new name
            key, n = f"{name} ({n})", n + 1
        m = {"code": key, "name": name, "cours_per_week": 0, "td_per_group": 0, "tp_per_group": 0, "online": online}
        modules.append(m)
        self._hours(code, m, cours, td, tp, online)
        return key

    def change_module(self, code, module, name, cours, td, tp, online):
        name = self._module_name(code, name, module)
        m = self.module(code, module)
        m["name"] = name
        for s in self.faculty.sessions:
            if (s.formation, s.module) == (code, module):
                s.name = name
        self._hours(code, m, cours, td, tp, online)

    def _hours(self, code, m, cours, td, tp, online):
        f, kind = self.faculty, "En ligne" if online else "Cours"
        mine = [s for s in f.sessions if (s.formation, s.module) == (code, m["code"])]
        for sec in self.sections(code):
            lectures = [s for s in mine if s.section == sec and s.group is None]
            for s in lectures:
                s.type, s.online = kind, online
            if cours != m["cours_per_week"]:
                self._resize(lectures, cours, lambda t, sec=sec: self._new(code, sec, None, m, kind, t))
            for (practical, key), wanted in zip(HOURS, (td, tp)):
                if wanted == m[key]:
                    continue
                by_group = {g: [s for s in mine if (s.section, s.group, s.type) == (sec, g, practical)]
                            for g in f.groups[code, sec]}
                some = any(by_group.values())
                for g, have in by_group.items():
                    if some and not have:  # an option this group does not take
                        continue
                    self._resize(have, wanted, lambda t, g=g: self._new(code, sec, g, m, practical, t))
        m.update(cours_per_week=cours, td_per_group=td, tp_per_group=tp, online=online)

    def delete_module(self, code, module):
        self._drop(lambda s: (s.formation, s.module) == (code, module))
        modules = self.faculty.formations[code]["modules"]
        modules.remove(self.module(code, module))

    # ---- sections and groups --------------------------------------------
    def _section_name(self, code, name, but=None):
        name = clean(name)
        if not name:
            raise Refused("Donnez un nom à la section.")
        if any(s.casefold() == name.casefold() and s != but for s in self.sections(code)):
            raise Refused(f"La section {name} existe déjà dans cette formation.")
        return name

    def _fill_group(self, code, sec, g):
        for m in self.faculty.formations[code]["modules"]:
            for kind, key in HOURS:
                for _ in range(m[key]):
                    self._new(code, sec, g, m, kind)

    def add_section(self, code, name, count):
        name = self._section_name(code, name)
        f = self.faculty
        groups = [f"G{i + 1}" for i in range(count)]
        after = [k for k in f.groups if k[0] == code]
        items = list(f.groups.items())
        at = items.index((after[-1], f.groups[after[-1]])) + 1 if after else len(items)
        f.groups = dict(items[:at] + [((code, name), groups)] + items[at:])  # stay beside its sisters
        for m in f.formations[code]["modules"]:
            for _ in range(m["cours_per_week"]):
                self._new(code, name, None, m, "En ligne" if m["online"] else "Cours")
        for g in groups:
            self._fill_group(code, name, g)
        return name

    def change_section(self, code, section, name, count):
        name = self._section_name(code, name, section)
        f = self.faculty
        if name != section:
            old, new = (code, section), (code, name)
            f.groups = {new if k == old else k: g for k, g in f.groups.items()}
            for s in f.sessions:
                if (s.formation, s.section) == old:
                    s.section = name
            if self.plan:
                for d in (self.plan.free_days, self.plan.loosened):
                    if old in d:
                        d[new] = d.pop(old)
        groups = f.groups[code, name]
        gone = set(groups[count:])
        if gone:
            del groups[count:]
            self._drop(lambda s: (s.formation, s.section) == (code, name) and s.group in gone)
        n = 1
        while len(groups) < count:
            if f"G{n}" not in groups:
                groups.append(f"G{n}")
                self._fill_group(code, name, f"G{n}")
            n += 1
        return name

    def delete_section(self, code, section):
        self._drop(lambda s: (s.formation, s.section) == (code, section))
        del self.faculty.groups[code, section]
        if self.plan:
            for d in (self.plan.free_days, self.plan.loosened):
                d.pop((code, section), None)

    # ---- formations -----------------------------------------------------
    def add_formation(self, code, name, cycle, year):
        code, name = clean(code), clean(name)
        if not code or not name:
            raise Refused("Donnez un code et un nom à la formation.")
        if any(code.casefold() == c.casefold() for c in self.faculty.formations):
            raise Refused(f"Le code {code} est déjà pris.")
        self.faculty.formations[code] = {"code": code, "name": name, "cycle": cycle, "year": year, "modules": []}
        return code

    def change_formation(self, code, name, cycle, year):
        name = clean(name)
        if not name:
            raise Refused("Donnez un nom à la formation.")
        self.faculty.formations[code].update(name=name, cycle=cycle, year=year)

    def delete_formation(self, code):
        if len(self.faculty.formations) == 1:
            raise Refused("Il faut garder au moins une formation.")
        for sec in self.sections(code):
            self.delete_section(code, sec)
        del self.faculty.formations[code]
        self.faculty.own_room.pop(code, None)

    # ---- rooms ----------------------------------------------------------
    def room_type(self, room):
        kind = self.faculty.room_types[room]
        return "Cours" if kind == "Conférence" else kind

    def _pools(self):
        f = self.faculty
        return {"Cours": f.lecture_rooms, "TD": f.td_rooms, "TP": f.tp_rooms}

    def add_room(self, name, kind, groups):
        name, f = clean(name), self.faculty
        if not name:
            raise Refused("Donnez un nom à la salle.")
        if any(name.casefold() == r.casefold() for r in f.all_rooms()):
            raise Refused(f"La salle {name} existe déjà.")
        f.room_types[name] = kind
        if kind == "Cours":
            f.seats[name] = groups
        else:
            f.seats.pop(name, None)
        self._pools()[kind].append(name)
        self._pools()[kind].sort()
        return name

    def change_room(self, room, name, kind, groups):
        name, f = clean(name), self.faculty
        if not name:
            raise Refused("Donnez un nom à la salle.")
        if any(name.casefold() == r.casefold() and r != room for r in f.all_rooms()):
            raise Refused(f"La salle {name} existe déjà.")
        reserved = room in f.own_room.values()
        if kind != self.room_type(room) and not reserved:
            f.room_types[room] = kind
            for pool in self._pools().values():
                if room in pool:
                    pool.remove(room)
            self._pools()[kind].append(room)
            f.seats.pop(room, None)
        if kind == "Cours":
            f.seats[room] = groups
        if name != room:
            f.room_types[name] = f.room_types.pop(room)
            if room in f.seats:
                f.seats[name] = f.seats.pop(room)
            for pool in self._pools().values():
                pool[:] = [name if r == room else r for r in pool]
            for used in f.used.values():
                if room in used:
                    used[name] = used.pop(room)
            f.own_room = {c: name if r == room else r for c, r in f.own_room.items()}
            if self.plan:
                for i, (day, slot, r) in self.plan.placed.items():
                    if r == room:
                        self.plan.placed[i] = (day, slot, name)
        for pool in self._pools().values():
            pool.sort()
        return name

    def delete_room(self, room):
        f = self.faculty
        for pool in self._pools().values():
            if room in pool:
                pool.remove(room)
        f.room_types.pop(room)
        f.seats.pop(room, None)
        for used in f.used.values():
            used.pop(room, None)
        f.own_room = {c: r for c, r in f.own_room.items() if r != room}
