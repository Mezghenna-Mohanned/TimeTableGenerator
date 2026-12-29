from collections import Counter, defaultdict


def broken_rules(f, plan):
    bad, seen = [], defaultdict(list)
    days, home, teacher_of = defaultdict(set), defaultdict(set), defaultdict(set)
    count = Counter()
    for s in f.sessions:
        name = f"{s.formation} {s.section} {s.group or ''} {s.module} ({s.type})"
        who = [s.group] if s.group else f.groups[s.formation, s.section]
        for g in who:
            count[s.formation, s.section, g, s.module, s.type] += 1
        if s.id not in plan.placed:
            bad.append(f"Non placée : {name}")
            continue
        day, slot, room = plan.placed[s.id]
        if day not in range(6) or slot not in range(5):
            bad.append(f"Hors horaires : {name}")
        for g in who:
            seen["Groupe", (s.formation, s.section, g), day, slot].append(name)
        (home if s.online else days)[s.formation, s.section].add(day)
        if s.teacher:
            seen["Enseignant", s.teacher, day, slot].append(name)
            if (day, slot) in f.teachers[s.teacher].unavailable:
                bad.append(f"Enseignant indisponible : {name}")
            if s.group:
                teacher_of[s.formation, s.section, s.group, s.module, s.type].add(s.teacher)
        if s.online:
            continue
        if room is None:
            bad.append(f"Sans salle : {name}")
            continue
        seen["Salle", room, day, slot].append(name)
        kind = f.room_types.get(room)
        if kind is None:
            bad.append(f"Salle supprimée : {name} en {room}")
            continue
        if f.own_room.get(s.formation) == room:
            continue
        if kind != s.type and not (s.type == "Cours" and kind == "Conférence"):
            bad.append(f"Mauvais type de salle : {name} en {room} ({kind})")
        if s.type == "Cours" and f.seats[room] < len(f.groups[s.formation, s.section]):
            bad.append(f"Salle trop petite : {name} en {room}")
    for (kind, who, day, slot), names in seen.items():
        if len(names) > 1:
            bad.append(f"{kind} {who} : {len(names)} séances en même temps, jour {day + 1} créneau {slot + 1}")
    bad += [f"Pas de journée libre : {k}" for k in f.groups if len(days[k]) > 5]
    bad += [f"Première année le samedi : {k}" for k in f.groups if f.year(k[0]) == 1 and 0 in days[k]]
    bad += [f"Cours en ligne un jour de présence : {k}" for k in f.groups if days[k] & home[k]]
    bad += [f"Plusieurs enseignants : {k}" for k, t in teacher_of.items() if len(t) > 1]
    for (code, sec), groups in f.groups.items():
        if f.year(code) > 2:
            continue
        for m in f.formations[code]["modules"]:
            for kind, n in (("En ligne" if m["online"] else "Cours", m["cours_per_week"]), ("TD", m["td_per_group"]), ("TP", m["tp_per_group"])):
                for g in groups:
                    if count[code, sec, g, m["code"], kind] != n:
                        bad.append(f"Volume incomplet : {code} {sec} {g} {m['code']} {kind}")
    return bad


def quality(f, plan):
    group, teacher, lecture = (defaultdict(lambda: defaultdict(set)) for _ in range(3))
    rows = defaultdict(dict)
    for s in f.sessions:
        if s.id not in plan.placed:
            continue
        day, slot, _ = plan.placed[s.id]
        for g in [] if s.online else [s.group] if s.group else f.groups[s.formation, s.section]:
            group[s.formation, s.section, g][day].add(slot)
            if not s.group:
                lecture[s.formation, s.section, g][day].add(slot)
        if s.teacher:
            teacher[s.teacher][day].add(slot)
            if s.group:
                rows[s.formation, s.section, s.teacher][day, slot] = s.group

    def gaps(week):
        return sum(max(d) - min(d) + 1 - len(d) for d in week.values())
    g = [gaps(w) for w in group.values()] or [0]
    t = [gaps(w) for w in teacher.values()] or [0]
    all_days = [(k, d, v) for k, w in group.items() for d, v in w.items()]
    ordered = [all(x < min(lec) for x in v - lec) for k, d, v in all_days if (lec := lecture[k][d]) and v - lec]
    late = [(k, d) for k, d, v in all_days if 4 in v]
    section = defaultdict(set)
    for (code, sec, _), w in group.items():
        section[code, sec] |= set(w)

    def share(flags):
        flags = list(flags)
        return round(100 * sum(flags) / max(1, len(flags)))
    out = {
        "trous par groupe": round(sum(g) / len(g), 2), "pire groupe (trous)": max(g),
        "groupes avec 2 journées libres ou plus %": share(len(w) < 5 for w in group.values()),
        "sections avec 2 journées libres ou plus %": share(len(d) < 5 for d in section.values()),
        "jours finis à 16:10 par groupe": round(len(late) / max(1, len(group)), 2),
        "lendemain libre après 16:10 %": share(d + 1 not in group[k] for k, d in late),
        "jours à 5 séances": sum(len(v) == 5 for *_, v in all_days),
        "jours à 1 séance": sum(len(v) == 1 for *_, v in all_days),
        "jours finis avant 14:30 %": round(100 * sum(max(v) < 4 for *_, v in all_days) / max(1, len(all_days))),
        "jours finis avant 12:50 %": round(100 * sum(max(v) < 3 for *_, v in all_days) / max(1, len(all_days))),
        "TD/TP avant cours % des jours": round(100 * sum(ordered) / max(1, len(ordered))),
        "trous par enseignant": round(sum(t) / len(t), 2), "pire enseignant (trous)": max(t),
        "jours par enseignant": round(sum(map(len, teacher.values())) / max(1, len(teacher)), 2),
    }
    for year in (1, 2, 3):
        good = total = 0
        for (code, _, _), at in rows.items():
            if min(f.year(code), 3) == year:
                for (day, slot), grp in at.items():
                    total += 1
                    good += any(at.get((day, slot + x), grp) != grp for x in (-1, 1))
        out[f"échange année {year}{'+' if year == 3 else ''} %"] = round(100 * good / max(1, total))
    return out
