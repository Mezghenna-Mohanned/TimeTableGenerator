"""Week planner: give every piece of work a day and a slot, then a room.

A piece is what moves as one block. How tight the pieces are depends on the year of study:
    year 1      a whole swap (two rows, back to back)
    year 2      one row (the groups study side by side); its partner row is wanted next to it
    year 3+     one session
A lecture is always a piece of its own. If a section cannot be placed, only that section is
loosened by one step, and the result says so.

Strict rules hold at every moment, because a piece only ever moves to a place where they do.
Wishes are costs. The cost of a person is x + x*x/8, so a bad week weighs more than two
average ones: the worst schedules are repaired first, which is what makes the result fair.
"""
import math
import random
import time
from collections import Counter, defaultdict
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from dataclasses import dataclass, field
from multiprocessing import get_context

from .swap import rows_of

DAYS, SLOTS = 6, 5
FULL = (1 << SLOTS) - 1
WISHES = {
    "gap": 4.0,            # empty slot between two sessions of a group
    "over": 8.0,           # fifth session in one day
    "single": 3.0,         # coming for one session only
    "end": (0, 0, 0, 1.0, 3.0),  # a day that ends in slot 1..5
    "order": 1.0,          # TD or TP after a lecture on the same day
    "same_day": 4.0,       # two lectures of one module on the same day
    "partner": 3.0,        # swap rows that are not back to back (year 2)
    "teacher": 0.4,        # weight of a teacher compared with a group
    "teacher_gap": 2.0,
    "teacher_day": 1.0,    # each day a teacher has to come
    "teacher_single": 1.5,
    "teacher_over": 4.0,
}


class Cancelled(Exception):
    pass


_stop = None  # shared event, set in the worker processes


def _check_stop():
    if _stop is not None and _stop.is_set():
        raise Cancelled


class NoSolution(Exception):
    def __init__(self, message, section=None):
        super().__init__(message, section)
        self.section = section

    def __str__(self):
        return self.args[0]


@dataclass
class Plan:
    placed: dict  # session id -> (day, slot, room or None)
    free_days: dict  # (formation, section) -> [day]
    cost: float
    loosened: dict = field(default_factory=dict)  # sections that lost part of their swaps


def day_tables(w):
    """Cost of a day, indexed by busy slots (5 bits) + lecture slots (5 bits)."""
    group, teacher = [], []
    for key in range(1 << 2 * SLOTS):
        busy, lecture = key & FULL, key >> SLOTS
        used = [i for i in range(SLOTS) if busy >> i & 1]
        g = t = 0.0
        if used:
            gaps = used[-1] - used[0] + 1 - len(used)
            first = next((i for i in range(SLOTS) if lecture >> i & 1), SLOTS)
            late = sum(i > first and not lecture >> i & 1 for i in used)
            g = (w["gap"] * gaps + w["over"] * (len(used) > 4) + w["single"] * (len(used) == 1)
                 + w["end"][used[-1]] + w["order"] * late)
            t = (w["teacher_gap"] * gaps + w["teacher_day"] + w["teacher_single"] * (len(used) == 1)
                 + w["teacher_over"] * (len(used) > 4))
        group.append(g)
        teacher.append(t)
    return group, teacher


class Week:
    """The state of the search: where each piece stands and what everybody's days look like."""

    def __init__(self, faculty, seed, level, wishes=None):
        self.f, self.rng = faculty, random.Random(seed)
        self.w = {**WISHES, **(wishes or {})}
        self.group_table, self.teacher_table = day_tables(self.w)
        self.people, self.days, self.table, self.weight = {}, [], [], []
        self.sections = list(faculty.groups)
        self.pieces = []  # {rows, section, variants, rooms}
        self.partner = {}
        for k in self.sections:
            for g in faculty.groups[k]:
                self._person(("group", *k, g), self.group_table, 1.0)
        for t in faculty.teachers.values():
            p = self._person(("teacher", t.id), self.teacher_table, self.w["teacher"])
            for day, slot in t.unavailable:
                self.days[p * DAYS + day] |= 1 << slot + 2 * SLOTS
        self.penalty = [0.0] * len(self.table)
        self._limits()
        by_section = defaultdict(list)
        for s in faculty.sessions:
            by_section[s.formation, s.section].append(s)
        for k in self.sections:
            self._cut(k, by_section[k], level[k], seed)
        self.at = [None] * len(self.pieces)  # (day, slot, variant)
        self.owners = defaultdict(list)
        for i, piece in enumerate(self.pieces):
            for p, _, _ in piece["variants"][0]:
                self.owners[p].append(i)
        self._twins()
        # pieces per section and day: a section never opens its sixth day, so one always stays free
        self.busy_days = {k: [0] * DAYS for k in self.sections}

    # ---- building -------------------------------------------------------
    def _person(self, name, table, weight):
        if name not in self.people:
            self.people[name] = len(self.table)
            self.days += [0] * DAYS
            self.table.append(table)
            self.weight.append(weight)
        return self.people[name]

    def _limits(self):
        """Rooms available per slot. Lecture rooms are counted by minimum size."""
        f = self.f
        top = max(map(len, f.groups.values()))
        self.limit = [len(f.td_rooms), len(f.tp_rooms)]
        self.limit += [sum(f.seats[r] >= n for r in f.lecture_rooms) for n in range(1, top + 1)]
        self.rooms = [[0] * len(self.limit) for _ in range(DAYS * SLOTS)]

    def _demand(self, row):
        """[(room counter, rooms wanted)] for the sessions of one slot."""
        need = Counter()
        for s in row:
            if s.online or s.formation in self.f.own_room:
                continue
            if s.type == "Cours":
                for n in range(len(self.f.groups[s.formation, s.section])):
                    need[2 + n] += 1
            else:
                need[0 if s.type == "TD" else 1] += 1
        return list(need.items())

    def _add(self, k, rows):
        def masks(order):
            out = defaultdict(lambda: [0, 0])
            for i, row in enumerate(order):
                for s in row:
                    names = [("group", *k, g) for g in ([s.group] if s.group else self.f.groups[k])]
                    if s.teacher:
                        names.append(("teacher", s.teacher))
                    for name in names:
                        m = out[self.people[name]]
                        m[0] |= 1 << i
                        m[1] |= (not s.group) << i
            return [(p, busy, busy | lec << SLOTS) for p, (busy, lec) in out.items()]
        orders = [rows, rows[::-1]] if len(rows) == 2 else [rows]
        self.pieces.append({"section": k, "orders": orders, "variants": [masks(o) for o in orders],
                            "rooms": [[self._demand(r) for r in o] for o in orders], "length": len(rows)})
        return len(self.pieces) - 1

    def _cut(self, k, sessions, level, seed):
        practical = [s for s in sessions if s.group]
        for s in sessions:
            if not s.group:
                self._add(k, [[s]])
        if level >= 3:
            for s in practical:
                self._add(k, [[s]])
            return
        for block in rows_of(practical, seed):
            if level == 1:
                self._add(k, block)
            else:
                ids = [self._add(k, [row]) for row in block]
                if len(ids) == 2:
                    self.partner[ids[0]], self.partner[ids[1]] = ids[1], ids[0]

    def _twins(self):
        """Lectures of the same module should fall on different days."""
        same = defaultdict(list)
        for i, piece in enumerate(self.pieces):
            s = piece["orders"][0][0][0]
            if s.type == "Cours":
                same[piece["section"], s.module].append(i)
        self.twins = {i: [j for j in g if j != i] for g in same.values() for i in g if len(g) > 1}

    # ---- moving ---------------------------------------------------------
    def fits(self, i, day, slot, v):
        piece = self.pieces[i]
        if slot + piece["length"] > SLOTS:
            return False
        used = self.busy_days[piece["section"]]
        if not used[day] and used.count(0) == 1:
            return False
        days = self.days
        for p, busy, _ in piece["variants"][v]:
            m = busy << slot
            if days[p * DAYS + day] & (m | m << 2 * SLOTS):
                return False
        t = day * SLOTS + slot
        for row in piece["rooms"][v]:
            used = self.rooms[t]
            for kind, n in row:
                if used[kind] + n > self.limit[kind]:
                    return False
            t += 1
        return True

    def flip(self, i, day, slot, v, sign):
        """Put (sign 1) or take away (sign -1) a piece; returns the change of cost."""
        piece, days, change = self.pieces[i], self.days, 0.0
        self.busy_days[piece["section"]][day] += sign
        mask = 1023
        for p, _, key in piece["variants"][v]:
            d, table = p * DAYS + day, self.table[p]
            old = days[d]
            days[d] = new = old ^ key << slot
            step = table[new & mask] - table[old & mask]
            if step:
                x = self.penalty[p]
                self.penalty[p] = y = x + step
                change += self.weight[p] * (step + (y * y - x * x) / 8)
        t = day * SLOTS + slot
        for row in piece["rooms"][v]:
            used = self.rooms[t]
            for kind, n in row:
                used[kind] += sign * n
            t += 1
        links = 0.0
        for j in self.twins.get(i, ()):
            if self.at[j] and self.at[j][0] == day:
                links += self.w["same_day"]
        j = self.partner.get(i)
        if j is not None and self.at[j]:
            other = self.at[j]
            if other[0] != day or abs(other[1] - slot) != 1:
                links += self.w["partner"]
        return change + sign * links

    def put(self, i, place):
        change = self.flip(i, *place, 1)
        self.at[i] = place
        return change

    def take(self, i):
        place, self.at[i] = self.at[i], None
        return self.flip(i, *place, -1)

    def blockers(self, i, day, slot, v):
        """Pieces that share a person with piece i at that place."""
        found = set()
        for p, busy, _ in self.pieces[i]["variants"][v]:
            m = busy << slot
            if self.days[p * DAYS + day] & m:
                for j in self.owners[p]:
                    a = self.at[j]
                    if a and a[0] == day and j != i:
                        mine = next(b for q, b, _ in self.pieces[j]["variants"][a[2]] if q == p)
                        if mine << a[1] & m:
                            found.add(j)
        return found

    # ---- 1. first complete week ----------------------------------------
    def build(self, patience=3000):
        rng = self.rng
        load = Counter()
        for piece in self.pieces:
            for p, busy, _ in piece["variants"][0]:
                load[p] += bin(busy).count("1")

        def hard(i):
            piece = self.pieces[i]
            return piece["length"], len(piece["variants"][0]), max(load[p] for p, _, _ in piece["variants"][0]), rng.random()
        queue = sorted(range(len(self.pieces)), key=hard)
        history, trials = Counter(), 0
        while queue:
            i = queue.pop()
            piece = self.pieces[i]
            spots = [(d, s, v) for d in range(DAYS)
                     for s in range(SLOTS - piece["length"] + 1) for v in range(len(piece["variants"]))]
            best = None
            for spot in spots:
                if self.fits(i, *spot):
                    c = self.flip(i, *spot, 1) + rng.random()
                    self.flip(i, *spot, -1)
                    if best is None or c < best[0]:
                        best = (c, spot)
            if best:
                self.put(i, best[1])
                continue
            trials += 1
            if trials % 64 == 0:
                _check_stop()
            history[i] += 1
            if trials > patience:
                worst = max(history, key=history.get)
                raise NoSolution(self._why(worst), self.pieces[worst]["section"])
            options = []
            used = self.busy_days[piece["section"]]
            for spot in spots:
                out = self.blockers(i, *spot)
                if not used[spot[0]] and used.count(0) == 1:  # a sixth day: empty another one first
                    day = min((d for d in range(DAYS) if used[d]), key=used.__getitem__)
                    out |= {j for j in self._of(piece["section"]) if self.at[j] and self.at[j][0] == day}
                options.append((sum(self.pieces[j]["length"] + 2 * history[j] for j in out) + rng.random(), spot, out))
            for _, spot, out in sorted(options, key=lambda o: o[0]):
                away = {j: self.at[j] for j in out}
                for j in out:
                    self.take(j)
                if self.fits(i, *spot):  # false when a teacher is unavailable or rooms run out
                    self.put(i, spot)
                    queue += out
                    break
                for j, place in away.items():
                    self.put(j, place)
            else:
                raise NoSolution(self._why(i), piece["section"])

    def _why(self, i):
        s = self.pieces[i]["orders"][0][0][0]
        who = self.f.teachers[s.teacher].name if s.teacher else "sans enseignant"
        return f"{s.formation} section {s.section}, {s.name} ({s.type}, {who}) ne trouve aucun créneau"

    # ---- 2. improvement -------------------------------------------------
    def improve(self, seconds):
        """Simulated annealing over four kinds of moves."""
        rand, exp = self.rng.random, math.exp
        n, start, step = len(self.pieces), time.perf_counter(), 0
        hot, cold = 6.0, 0.25
        temp, cost, best, best_state = hot, 0.0, 0.0, self.at[:]
        while True:
            if step % 256 == 0:
                part = (time.perf_counter() - start) / seconds if seconds else 1
                if part >= 1:
                    break
                if step % 4096 == 0:
                    _check_stop()
                temp = hot * (cold / hot) ** part
            step += 1
            if step % 40 == 0:
                change = self._exchange_days(temp)
            else:
                i = int(rand() * n)
                piece = self.pieces[i]
                old = self.at[i]
                new = (int(rand() * DAYS), int(rand() * (SLOTS - piece["length"] + 1)), int(rand() * len(piece["variants"])))
                if new == old:
                    continue
                change = self.take(i)
                if self.fits(i, *new):
                    change += self.put(i, new)
                    if change > 0 and rand() >= exp(-change / temp):
                        self.take(i)
                        self.put(i, old)
                        continue
                else:
                    change = self._exchange(i, old, new, change, temp)
            cost += change
            if cost < best - 1e-6 and part > 0.5:
                best, best_state = cost, self.at[:]
        if best < cost - 1e-6:
            self._restore(best_state)
        self.steps = step

    def _exchange(self, i, old, new, change, temp):
        """Piece i (already taken) wants the place of exactly one other piece: trade places."""
        out = self.blockers(i, *new)
        if len(out) == 1:
            j = out.pop()
            other = self.at[j]
            if self.pieces[j]["length"] == self.pieces[i]["length"] or old[1] + self.pieces[j]["length"] <= SLOTS:
                change += self.take(j)
                if self.fits(i, *new):
                    change += self.put(i, new)
                    target = (old[0], old[1], other[2])
                    if self.fits(j, *target):
                        change += self.put(j, target)
                        if change <= 0 or self.rng.random() < math.exp(-change / temp):
                            return change
                        self.take(j)
                    self.take(i)
                self.put(j, other)
        self.put(i, old)
        return 0.0

    def _exchange_days(self, temp):
        """Exchange two whole days of a section."""
        k = self.rng.choice(self.sections)
        a, b = self.rng.sample(range(DAYS), 2)
        mine = [i for i in self._of(k) if self.at[i][0] in (a, b)]
        before = {i: self.at[i] for i in mine}
        change = sum(self.take(i) for i in mine)
        done = []
        for i in mine:
            d, s, v = before[i]
            place = (b if d == a else a, s, v)
            if not self.fits(i, *place):
                break
            change += self.put(i, place)
            done.append(i)
        else:
            if change <= 0 or self.rng.random() < math.exp(-change / temp):
                return change
        for i in done:
            self.take(i)
        for i in mine:
            self.put(i, before[i])
        return 0.0

    def _of(self, k):
        if not hasattr(self, "_members"):
            self._members = defaultdict(list)
            for i, piece in enumerate(self.pieces):
                self._members[piece["section"]].append(i)
        return self._members[k]

    def _restore(self, state):
        for i in range(len(self.pieces)):
            self.take(i)
        for i, place in enumerate(state):
            self.put(i, place)

    # ---- 3. result ------------------------------------------------------
    def cost(self):
        people = sum(w * (x + x * x / 8) for w, x in zip(self.weight, self.penalty))
        same = sum(self.at[i][0] == self.at[j][0] for i, g in self.twins.items() for j in g) / 2
        apart = sum(self.at[i][0] != self.at[j][0] or abs(self.at[i][1] - self.at[j][1]) != 1
                    for i, j in self.partner.items()) / 2
        return people + self.w["same_day"] * same + self.w["partner"] * apart

    def result(self):
        when = {}
        for piece, (day, slot, v) in zip(self.pieces, self.at):
            for i, row in enumerate(piece["orders"][v]):
                for s in row:
                    when[s.id] = (day, slot + i)
        rooms = assign_rooms(self.f, when)
        free = {k: [d for d in range(DAYS) if not used[d]] for k, used in self.busy_days.items()}
        return Plan({i: (*t, rooms[i]) for i, t in when.items()}, free, self.cost())


def assign_rooms(f, when):
    """Give a room to every session.

    Largest sections choose first. A smaller section accepts every room a larger one accepts,
    so this order never gets stuck once the planner has checked the number of rooms. Among the
    possible rooms: stay in the same room as the slot before, then use the formation's usual rooms.
    """
    by_id = {s.id: s for s in f.sessions}
    slots = defaultdict(list)
    for i, t in when.items():
        slots[t].append(by_id[i])
    rooms, last = {}, {}
    pools = {"Cours": f.lecture_rooms, "TD": f.td_rooms, "TP": f.tp_rooms}
    for t in sorted(slots):
        taken = set()
        size = {s.id: len(f.groups[s.formation, s.section]) if s.type == "Cours" else 0 for s in slots[t]}
        for s in sorted(slots[t], key=lambda s: (-size[s.id], s.id)):
            if s.online or s.formation in f.own_room:
                rooms[s.id] = None if s.online else f.own_room[s.formation]
                continue
            usual = f.used[s.formation, s.type]
            keep = {last.get((t[0], t[1] - 1, who)) for who in (s.teacher, (s.formation, s.section, s.group))}

            def taste(r):
                return (r in keep) * 1000 + min(usual[r], 50) * 5 - (f.seats[r] - size[s.id]) * (s.type == "Cours")
            free = [r for r in pools[s.type] if r not in taken and (s.type != "Cours" or f.seats[r] >= size[s.id])]
            rooms[s.id] = r = max(free, key=taste)
            taken.add(r)
            for who in (s.teacher, (s.formation, s.section, s.group)):
                last[t[0], t[1], who] = r
    return rooms


def check_input(f):
    """Problems no timetable can solve, in plain words. Empty when planning can start."""
    problems = [] if f.sessions else ["Aucune séance à planifier. Ajoutez des modules et des sections."]
    load = Counter(s.teacher for s in f.sessions if s.teacher)
    for t, n in load.items():
        teacher = f.teachers[t]
        free = DAYS * SLOTS - len(teacher.unavailable)
        if teacher.max_sessions and n > teacher.max_sessions:
            problems.append(f"{teacher.name} : {n} séances pour un maximum de {teacher.max_sessions}")
        if n > free:
            problems.append(f"{teacher.name} : {n} séances pour {free} créneaux disponibles")
    pools = {"Cours": f.lecture_rooms, "TD": f.td_rooms, "TP": f.tp_rooms}
    need = Counter()
    for s in f.sessions:
        if not s.online and s.formation not in f.own_room:
            need[s.type] += 1
    for kind, n in need.items():
        if n > len(pools[kind]) * DAYS * SLOTS:
            problems.append(f"Salles de {kind} : {n} séances pour {len(pools[kind]) * DAYS * SLOTS} places "
                            f"({len(pools[kind])} salles)")
    biggest = max((f.seats[r] for r in f.lecture_rooms), default=0)
    for k, groups in f.groups.items():
        lectures = any((s.formation, s.section, s.type) == (*k, "Cours") for s in f.sessions)
        if lectures and k[0] not in f.own_room and len(groups) > biggest:
            problems.append(f"{k[0]} section {k[1]} : {len(groups)} groupes, mais la plus grande salle de cours est prévue "
                            f"pour {biggest}. Augmentez la capacité d'une salle.")
        mine = [s for s in f.sessions if (s.formation, s.section) == k]
        for g in groups:
            n = sum(s.group in (None, g) for s in mine)
            if n > (DAYS - 1) * SLOTS:
                problems.append(f"{k[0]} section {k[1]} {g} : {n} séances, {(DAYS - 1) * SLOTS} au plus avec une journée libre")
    return problems


def _one(args):
    f, seconds, seed, wishes = args
    level = {k: min(f.year(k[0]), 3) for k in f.groups}
    asked = dict(level)
    while True:
        week = Week(f, seed, level, wishes)
        try:
            week.build()
            break
        except NoSolution as e:
            if level[e.section] >= 3:
                raise
            level[e.section] += 1
    week.improve(seconds)
    plan = week.result()
    plan.loosened = {k: level[k] for k in level if level[k] != asked[k]}
    return plan


def _start_worker(stop):
    global _stop
    _stop = stop


def generate(f, seconds=60, seeds=(1, 2, 3, 4), wishes=None, stopped=lambda: False):
    """Plan the whole faculty several times in parallel and keep the best week.

    `stopped` is asked five times a second; once it says True, Cancelled is raised.
    """
    problems = check_input(f)
    if problems:
        raise NoSolution("\n".join(problems))
    jobs = [(f, seconds, seed, wishes) for seed in seeds]
    if len(jobs) == 1:
        return _one(jobs[0])
    context = get_context("spawn")
    stop = context.Event()
    with ProcessPoolExecutor(len(jobs), context, _start_worker, (stop,)) as pool:
        futures = [pool.submit(_one, job) for job in jobs]
        waiting = set(futures)
        while waiting:
            if stopped():
                stop.set()
                raise Cancelled
            _, waiting = wait(waiting, 0.2, FIRST_COMPLETED)
        plans, error = [], None
        for future in futures:
            try:
                plans.append(future.result())
            except NoSolution as e:
                error = e
    if not plans:
        raise error
    return min(plans, key=lambda p: p.cost)
