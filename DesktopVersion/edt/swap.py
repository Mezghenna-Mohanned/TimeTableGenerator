"""Group swaps: arrange the TD and TP of one section into rows.

A row is one slot where the groups study side by side, each with its own teacher.
Two rows form a swap when the same teachers stay and the groups change places:

    row 1:  G1 Analyse (A)   G2 Algebre (C)   G3 Analyse (B)   G4 Algebre (D)
    row 2:  G1 Algebre (C)   G2 Analyse (A)   G3 Algebre (D)   G4 Analyse (B)

This is an edge colouring. Groups and teachers are the two sides of a bipartite graph,
each session is an edge and each row a colour: neither a group nor a teacher may meet the
same colour twice. Koenig's theorem says the number of rows needed is exactly the largest
number of sessions held by one group or one teacher, so no slot is wasted.

The colouring is then improved with Kempe chains: exchanging two rows along a connected
chain of groups and teachers always leaves a valid colouring.
"""
import math
import random
from collections import Counter, defaultdict


def colour(edges):
    """edges: [(group, teacher)]. Returns (rows needed, row of each edge)."""
    degree = Counter()
    for g, t in edges:
        degree["g", g] += 1
        degree["t", t] += 1
    k = max(degree.values(), default=0)
    at = defaultdict(dict)  # vertex -> {row: edge}
    row = [None] * len(edges)
    for e, (g, t) in enumerate(edges):
        u, v = ("g", g), ("t", t)
        a = next(c for c in range(k) if c not in at[u])
        b = next(c for c in range(k) if c not in at[v])
        if a != b:  # free row a at v by flipping the a/b chain that starts there
            _flip(chain(at, edges, v, a, b), row, at, edges, a, b)
        row[e] = a
        at[u][a] = at[v][a] = e
    return k, row


def chain(at, edges, start, a, b):
    """Edges of the path or cycle of rows a and b through `start`, beginning with row a."""
    found, vertex, want = [], start, a
    while want in at[vertex]:
        e = at[vertex][want]
        if found and e == found[0]:
            break
        found.append(e)
        g, t = edges[e]
        vertex = ("t", t) if vertex == ("g", g) else ("g", g)
        want = b if want == a else a
    return found


def _flip(chained, row, at, edges, a, b):
    for e in chained:
        for v in (("g", edges[e][0]), ("t", edges[e][1])):
            if at[v].get(row[e]) == e:
                del at[v][row[e]]
    for e in chained:
        row[e] = b if row[e] == a else a
    for e in chained:
        at["g", edges[e][0]][row[e]] = e
        at["t", edges[e][1]][row[e]] = e


def rows_of(sessions, seed=0, effort=6000):
    """Arrange the TD/TP sessions of one section.

    Returns a list of blocks; a block is one or two rows; a row is a list of sessions.
    """
    if not sessions:
        return []
    rng = random.Random(seed)
    edges = [(s.group, s.teacher or f"none-{s.id}") for s in sessions]
    k, row = colour(edges)
    at = defaultdict(dict)
    for e, (g, t) in enumerate(edges):
        at["g", g][row[e]] = at["t", t][row[e]] = e
    groups = sorted({g for g, _ in edges})
    teachers = sorted({t for _, t in edges})

    def score(b):
        """Quality of the block made of rows 2b and 2b+1."""
        x, y = 2 * b, 2 * b + 1
        s = 0.0
        for t in teachers:
            s += 3 * (x in at["t", t] and y in at["t", t])
        size = [0, 0]
        for g in groups:
            ex, ey = at["g", g].get(x), at["g", g].get(y)
            size[0] += ex is not None
            size[1] += ey is not None
            if ex is not None and ey is not None:
                s += 1
                if sessions[ex].module == sessions[ey].module:
                    s -= 4  # the same module twice in a row is not a swap
        return s + 0.5 * (size[0] == len(groups)) + 0.5 * (size[1] == len(groups))
    scores = [score(b) for b in range(k // 2)]
    best, best_row = sum(scores), row[:]
    if k > 1:
        for step in range(effort):
            temp = 3.0 * (0.05 / 3.0) ** (step / effort)
            a, b = rng.sample(range(k), 2)
            start = ("g", rng.choice(groups)) if rng.random() < 0.7 else ("t", rng.choice(teachers))
            path = chain(at, edges, start, a, b)
            tail = chain(at, edges, start, b, a)
            path += [e for e in tail if e not in path]
            if not path:
                continue
            touched = {c // 2 for c in (a, b) if c // 2 < k // 2}
            _flip(path, row, at, edges, a, b)
            new = {c: score(c) for c in touched}
            delta = sum(new.values()) - sum(scores[c] for c in touched)
            if delta >= 0 or rng.random() < math.exp(delta / temp):
                for c, v in new.items():
                    scores[c] = v
                if sum(scores) > best + 1e-9:
                    best, best_row = sum(scores), row[:]
            else:
                _flip(path, row, at, edges, a, b)
    lines = [[] for _ in range(k)]
    for e, c in enumerate(best_row):
        lines[c].append(sessions[e])
    return [lines[i:i + 2] for i in range(0, k, 2)]


def swap_share(blocks):
    """(sessions inside a real swap, sessions): both rows keep that teacher and the group changes."""
    good = total = 0
    for block in blocks:
        total += sum(len(r) for r in block)
        if len(block) == 2:
            stay = {s.teacher for s in block[0]} & {s.teacher for s in block[1]}
            good += sum(s.teacher in stay for r in block for s in r)
    return good, total
