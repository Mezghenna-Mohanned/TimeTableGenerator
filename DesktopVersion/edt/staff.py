"""Give the starting data a staff of realistic size, each person with their own subjects.

    build(semesters, count)

The faculty site lists every name it has ever printed, far more people than the permanent staff.
Here the same teaching is shared between `count` placeholder teachers. A teacher keeps to one
field when possible (only Analyse, or Algorithmique and Architecture), to few modules, and to few
types: some only give TP, some only TD. The same person has the same field in both semesters.

This is simulated annealing on "shares". A share is what one person taught to one section: it stays
in one piece, so the swaps between groups that the official timetable allows are still possible.
"""
import math
import random
import re
from collections import Counter, defaultdict

from .data import TYPES, Teacher, skill

FIELDS = [(name, re.compile(words, re.I)) for name, words in (  # first match wins
    ("Sécurité", r"identity"),
    ("Bases de données et SI", r"^bdd"),
    ("Compilation et langages", r"^compil"),
    ("Langues et société", r"anglais|histoire|history|critical thinking|academic comm|rédaction|entrepre|veille|déontolog|éthique|"
                           r"techniques de (l'information|communication)|organisations|créatif|gestion de proj|project manag|management|agil"),
    ("Physique", r"mécanique|électricité|signal"),
    ("Sécurité", r"sécuri|securi|crypto|malware|hacking|forensic|contrôle d'accès|codage|coding|codes|biométrie|arithmétique mod"),
    ("Probabilités et optimisation", r"proba|statisti|recherche op|operational|optimis|ordonnanc|graphes$|décision dans|discriminante|"
                                     r"programmation linéaire|théorie des jeux|simulation|modeling|évaluation des perf|biomath|contraintes|constraint|solveurs"),
    ("Analyse", r"^analyse( math| num| \d)|\(analyse|mathématiques pour|outils de prog"),
    ("Algèbre et logique", r"algèbre|algebra|logique math"),
    ("Architecture", r"structure machine|architecture (des ord|et calc)|computer arch|parall|embarqu|embedded|multi-?c|multiproc|architectures avanc|^car$|calcul haute|iot|grilles"),
    ("Intelligence artificielle", r"\bia\b|intelligen|learning|neuro|vision|image|fouille|mining|connaissance|raisonn|reasoning|langage nat|data ana|"
                                  r"analyse de données|agents|heuristi|big data|extraction|bio|gee|recherche d'info|visuali|multim|jeux"),
    ("Réseaux", r"réseau|network|mobiles?$|cloud|client|communicants"),
    ("Systèmes", r"syst[èe]mes? d.exploit|operating|répart|distrib|scripts|mobile"),
    ("Bases de données et SI", r"bases? de données|bdd|\bbd\b|database|système.* d.info|entrep|décisionnel|intelligence|documents|\bsi\b"),
    ("Génie logiciel", r"logiciel|software|devops|web|conception|rad|services|audit|procédés|processus|ihm"),
    ("Compilation et langages", r"compil|langages|formelle"),
    ("Algorithmique", r"."),
)]
MOVES = 500_000


MIXED = {("Cours", "TD"): 6, ("Cours", "TP"): 10, ("TD", "TP"): 12, ("Cours", "TD", "TP"): 34}  # one type costs nothing

ONE_TYPE = {"TP": 0.75, "TD": 0.4}  # part of these hours given by people who do nothing else


def field_of(module):
    return next(name for name, words in FIELDS if words.search(module))


def _shares(semesters):
    out = []
    for n, f in enumerate(semesters):
        size = Counter((s.teacher, s.formation, s.section, s.module, s.type, s.name) for s in f.sessions if s.teacher)
        out += [(n, k, k[5], skill(k[4]), field_of(k[5]), c) for k, c in size.items()]
    return out


def build(semesters, count, seed=1):
    """Replace the teachers of these semesters by `count` new ones, the same people in each."""
    rng = random.Random(seed)
    shares = sorted(_shares(semesters), key=lambda x: (x[4], x[3], x[2], x[0], x[1]))
    total = Counter()
    for n, *_, c in shares:
        total[n] += c
    fair = {n: t / count for n, t in total.items()}

    # Start: each field gets people in proportion to its busiest semester.
    need = defaultdict(Counter)
    for n, _, _, _, field, c in shares:
        need[field][n] += c / fair[n]
    people = Counter({x: 1 for x in need})
    for _ in range(count - len(need)):
        people[max(need, key=lambda x: max(need[x].values()) / people[x])] += 1
    first, members = 0, {}
    fields_in_order = list(dict.fromkeys(x for x, _ in FIELDS))
    for x in fields_in_order:
        members[x] = range(first, first + people[x])
        first += people[x]

    # Some of them give a single type, as many as the hours of both semesters allow.
    hours = Counter()
    for n, _, _, kind, field, c in shares:
        hours[field, kind, n] += c / fair[n]
    only = {}
    for x, who in members.items():
        free = iter(reversed(who))
        for kind, part in ONE_TYPE.items():
            for _ in range(int(part * min(hours[x, kind, n] for n in fair))):
                only[next(free)] = kind

    load = [Counter() for _ in range(count)]
    subjects = [Counter() for _ in range(count)]  # (semester, module) -> shares
    types, fields = ([Counter() for _ in range(count)] for _ in range(2))

    def cost(t):
        c = sum(0.5 * (load[t][n] - fair[n]) ** 2 for n in fair)
        per = Counter(n for (n, _), k in subjects[t].items() if k)
        c += sum(1.5 * k * k for k in per.values())
        c += MIXED.get(tuple(k for k in TYPES if types[t][k] > 0), 0)
        c += 30 * sum(k for kind, k in types[t].items() if kind != only.get(t, kind))
        return c + (0, 0, 14, 60, 200)[min(4, sum(k > 0 for k in fields[t].values()))]

    def put(t, share, sign):
        n, _, module, kind, field, c = share
        load[t][n] += sign * c
        subjects[t][n, module] += sign
        types[t][kind] += sign
        fields[t][field] += sign
    at = []
    for share in shares:
        t = min(members[share[4]], key=lambda t: (only.get(t, share[3]) != share[3], load[t][share[0]]))
        at.append(t)
        put(t, share, 1)
    now = [cost(t) for t in range(count)]
    for step in range(MOVES):
        heat = 12 * (0.05 / 12) ** (step / MOVES)
        i = rng.randrange(len(shares))
        a, b = at[i], rng.choice(members[shares[i][4]]) if rng.random() < 0.8 else rng.randrange(count)
        if a == b:
            continue
        j = None
        if rng.random() < 0.5:  # exchange with a share of the other person
            j = rng.randrange(len(shares))
            b = at[j]
            if a == b or shares[j][0] != shares[i][0]:
                continue
            put(b, shares[j], -1), put(a, shares[j], 1)
        put(a, shares[i], -1), put(b, shares[i], 1)
        x, y = cost(a), cost(b)
        delta = x + y - now[a] - now[b]
        if delta <= 0 or rng.random() < math.exp(-delta / heat):
            now[a], now[b], at[i] = x, y, b
            if j is not None:
                at[j] = a
        else:
            put(b, shares[i], -1), put(a, shares[i], 1)
            if j is not None:
                put(a, shares[j], -1), put(b, shares[j], 1)

    # Numbered by field, then by types, so the list is easy to read.
    main = [max(fields[t], key=lambda x: (fields[t][x], x)) for t in range(count)]
    rank = sorted(range(count), key=lambda t: (fields_in_order.index(main[t]), [-types[t][k] for k in TYPES]))
    number = {t: f"T{i + 1:03d}" for i, t in enumerate(rank)}
    new = {(n, key): number[t] for (n, key, *_), t in zip(shares, at)}
    for n, f in enumerate(semesters):
        for s in f.sessions:
            if s.teacher:
                s.teacher = new[n, (s.teacher, s.formation, s.section, s.module, s.type, s.name)]
        f.teachers = {}
        for t in rank:
            i = number[t]
            f.teachers[i] = Teacher(i, f"Enseignant {i[1:]}", types=[k for k in TYPES if types[t][k] > 0],
                                    modules=sorted(m for (sem, m), k in subjects[t].items() if sem == n and k > 0))
