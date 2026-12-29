"""Run: python tests/test_window.py [donnees|semestres|enseignants]   Clicks through the window, on a temporary copy of the data."""
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from PyQt5.QtCore import QPoint, Qt, QTimer
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QDialog, QMessageBox

from edt import window as win
from edt.check import broken_rules
from edt.pages import Form, QCheckBox, QComboBox, QLineEdit, QSpinBox
from edt.sheet import Layout
from edt.store import Work


def until(test, seconds=60):
    end = time.monotonic() + seconds
    while not test():
        assert time.monotonic() < end, "trop long"
        QTest.qWait(50)


def answer(text, seen, fill=None):
    """Click the button `text` of the next dialog that opens."""
    def look():
        d = QApplication.activeModalWidget()
        if not d:
            return QTimer.singleShot(50, look)
        seen.append(d.text() if isinstance(d, QMessageBox) else d.windowTitle())
        if fill:
            fill(d)
        next(b for b in d.findChildren(win.QPushButton) if b.text().replace("&", "") == text).click()
        if d.isVisible() and isinstance(d, Form):  # refused: the form stays open and says why
            seen.append(d.error.text())
            d.reject()
    QTimer.singleShot(50, look)


def click(b):
    assert b.isEnabled() and b.isVisible(), b.text()
    QTest.mouseClick(b, Qt.LeftButton)


def put(name=None, numbers=(), online=None, code=None):
    """Fill in a small form."""
    def fill(d):
        fields = d.findChildren(QLineEdit, options=Qt.FindDirectChildrenOnly)
        for field, text in zip(fields, [x for x in (code, name) if x is not None]):
            field.setText(text)
        for box, n in zip(d.findChildren(QSpinBox, options=Qt.FindDirectChildrenOnly), numbers):
            box.setValue(n)
        if online is not None:
            d.findChild(QCheckBox).setChecked(online)
    return fill


def press(text, on):
    click(next(b for b in on.findChildren(win.QPushButton) if b.text() == text and b.isVisible()))


def editor(w, done):
    """The dashboard: formations, modules, sections and rooms."""
    f, g = (x.faculty for x in w.work.semesters.values())
    seen, board = [], w.dashboard
    w.show_view(1)
    w._open(("section", ("ING1-INFO", "A")))
    click(w.modify)
    page = board.modules
    p1, p2 = page.panels
    assert w.main.currentIndex() == 0 and page.code == "ING1-INFO" and p1.modules.rowCount() == 6 and p2.modules.rowCount() == 7
    assert p1.sections.rowCount() == 4 and not p1.module_edit.isEnabled() and p2.note.isVisible() and not p1.note.isVisible()
    n, m, start, hint = len(f.sessions), len(g.sessions), len(w.problems), p1.hint.text()

    def hours(panel, row, column):
        return panel.modules.cellWidget(row, column).findChild(QSpinBox)
    hours(p1, 0, 2).setValue(2)  # one more TD of Algebre: 16 groups
    assert len(f.sessions) == n + 16 and len(g.sessions) == m and len(w.problems) == start + 16 and p1.modules.item(0, 4).text() == "3"
    hours(p2, 0, 1).setValue(2)  # one more lecture in S2 only: 4 sections
    assert len(f.sessions) == n + 16 and len(g.sessions) == m + 4 and len(w.problems) == start + 16
    hours(p1, 0, 2).setValue(1)
    hours(p2, 0, 1).setValue(1)
    assert (len(f.sessions), len(g.sessions), len(w.problems)) == (n, m, start) and p1.hint.text() == hint
    done("changer le nombre de séances, S1 et S2 séparés")
    answer("Ajouter", seen, put("Anglais technique", (1, 1, 0)))
    press("Ajouter un module", p1)
    assert p1.modules.rowCount() == 7 and len(f.sessions) == n + 20 and len(w.problems) == start + 20 and "Anglais technique (20)" in p1.hint.text()
    answer("Ajouter", seen, put("anglais  TECHNIQUE", (1, 1, 0)))
    press("Ajouter un module", p1)
    assert "existe déjà" in seen[-1] and p1.modules.rowCount() == 7
    p1.modules.selectRow(6)
    answer("Enregistrer", seen, put("Anglais", (1, 0, 0), True))
    click(p1.module_edit)
    assert p1.modules.item(6, 0).text() == "Anglais  (en ligne)" and len(f.sessions) == n + 4 and p1.hint.text() == hint
    p1.modules.selectRow(0)
    first = p1.modules.item(0, 0).text()
    answer("Annuler", seen)
    click(p1.module_delete)
    assert first in seen[-1] and p1.modules.rowCount() == 7
    answer("Supprimer", seen)
    click(p1.module_delete)
    assert p1.modules.rowCount() == 6 and first not in [m["name"] for m in f.formations["ING1-INFO"]["modules"]] and p2.modules.rowCount() == 7
    done("modules : ajouter, refuser un doublon, modifier, supprimer")

    answer("Ajouter", seen, put("E", (3,)))
    press("Ajouter une section", p1)
    assert f.groups["ING1-INFO", "E"] == ["G1", "G2", "G3"] and p1.sections.rowCount() == 5 and p2.sections.rowCount() == 4
    p1.sections.selectRow(4)
    answer("Enregistrer", seen, put("F", (2,)))
    click(p1.section_edit)
    assert f.groups["ING1-INFO", "F"] == ["G1", "G2"] and ("ING1-INFO", "E") not in f.groups
    p1.sections.selectRow(0)
    answer("Supprimer", seen)
    click(p1.section_delete)
    assert ("ING1-INFO", "A") not in f.groups and ("ING1-INFO", "A") in g.groups
    click(page.see)  # the section on screen before is gone
    assert w.main.currentIndex() == 1 and w.view == "section" and w.key == ("ING1-INFO", "B") and w.tree.currentItem().text(0) == "Section B"
    w.show_view(0)
    done("sections et groupes")

    count = len(f.formations)
    answer("Créer", seen, put("Essai", (2,), code="ESSAI"))
    click(page.new)
    assert page.code == "ESSAI" and len(f.formations) == count + 1 and f.formations["ESSAI"]["year"] == 2 and "ESSAI" in g.formations
    answer("Ajouter", seen, put("A", (2,)))
    press("Ajouter une section", p1)
    answer("Ajouter", seen, put("Réseaux", (1, 1, 1)))
    press("Ajouter un module", p1)
    assert sum(s.formation == "ESSAI" for s in f.sessions) == 5
    answer("Enregistrer", seen, put("Essai 2", (3,)))
    click(page.edit)
    assert page.title.text() == "Essai 2" and page.tree.currentItem().text(0) == "Essai 2" and g.formations["ESSAI"]["name"] == "Essai 2"
    page.refresh("M2-IL")
    assert p2.absent.isVisible() and not p2.body.isVisible()
    click(p2.bring)
    assert p2.body.isVisible() and p2.sections.rowCount() == p1.sections.rowCount() and "M2-IL" in g.formations
    page.refresh("M1-IL")
    answer("Supprimer", seen)
    click(page.kill)
    assert "M1-IL" not in f.formations and "M1-IL" not in g.formations and page.code in f.formations
    page.search.setText("mécanique du")  # by module
    found = {i.data(0, Qt.UserRole) for i in page._items() if not i.isHidden()}
    assert found == {c for x in (f, g) for c, y in x.formations.items() if any("mécanique du" in m["name"].casefold() for m in y["modules"])} != set()
    page.search.clear()
    done("formations")

    board.setCurrentIndex(2)
    rooms, card = board.rooms, board.rooms.card
    count = rooms.table.rowCount()
    assert count == len(f.all_rooms()) and str(count) in rooms.count.text()
    answer("Créer", seen, put("Labo 9"))
    click(rooms.new)
    assert card.room == "Labo 9" and rooms.table.rowCount() == count + 1 and "Labo 9" in f.td_rooms and "Labo 9" in g.td_rooms and not card.save.isEnabled()
    card.kind.setCurrentIndex(card.kind.findData("TP"))
    card.name.setText("109t")
    click(card.save)
    assert "existe déjà" in card.error.text() and card.room == "Labo 9"
    card.name.setText("Labo 10")
    click(card.save)
    assert card.room == "Labo 10" and "Labo 10" in f.tp_rooms and "Labo 9" not in f.all_rooms() and rooms.table.item(rooms.table.currentRow(), 0).text() == "Labo 10"
    rooms.search.setText("109T")
    rooms.table.selectRow(rooms._names().index("109T"))
    card.groups.setValue(6)
    click(card.save)
    assert f.seats["109T"] == g.seats["109T"] == 6 and card.room == "109T"
    answer("Supprimer", seen)
    press("Supprimer cette salle", card)
    assert "109T" not in f.all_rooms() and "séance" in seen[-1] and any("Salle supprimée" in x for x in w.problems)
    rooms.search.clear()
    done("salles")
    board.setCurrentIndex(1)
    if f.sessions and w.work.missing():
        fix_waiting(w, seen)
    done("compléter les séances sans enseignant")


def fix_waiting(w, seen):
    page = w.dashboard.teachers
    before = len(w.work.missing())
    assert page.bar.isVisible() and f"{before} séances au S1" in page.waiting.text()
    answer("OK", seen)
    click(page.fix)
    left = w.work.missing()
    assert len(left) < before and "Générez" in seen[-1] and page.bar.isVisible() == any(s.missing() for s in w.work.semesters.values())
    print("  ", before, "séances sans enseignant, puis", len(left))


def staff(w, done):
    """The teachers page of the dashboard."""
    (s1, a), (s2, b) = ((n, x.faculty) for n, x in w.work.semesters.items())
    seen, page = [], w.dashboard.teachers
    w.show_view(0)
    w.dashboard.setCurrentIndex(1)
    card = page.card
    assert page.table.rowCount() == 150 and "150" in page.count.text() and not page.bar.isVisible()

    def shown():
        return [t for i, t in enumerate(page._ids()) if not page.table.isRowHidden(i)]
    page.kind.setCurrentIndex(page.kind.findText("TP seulement"))
    assert len(shown()) >= 15 and all(a.teachers[t].types == ["TP"] for t in shown())
    page.kind.setCurrentIndex(0)
    page.search.setText("analyse 1")
    assert shown() and all(any("Analyse 1".casefold() in m.casefold() for f in (a, b) for m in f.teachers[t].modules) for t in shown())
    page.search.clear()
    page.table.sortItems(3, Qt.DescendingOrder)  # the busiest first, as numbers
    loads = [page.table.item(i, 3).data(Qt.DisplayRole) for i in range(150)]
    assert loads == sorted(loads, reverse=True)
    done("chercher, filtrer, trier")
    page.table.selectRow(5)
    tid = card.id
    assert tid == page._ids()[5] and [card.lists[s1].item(i).text().split("  (")[0] for i in range(card.lists[s1].count())] == a.teachers[tid].modules
    mine = [s for s in a.sessions if s.teacher == tid]
    module = mine[0].name
    row = a.teachers[tid].modules.index(module)
    card.lists[s1].setCurrentRow(row)
    answer("Annuler", seen)
    click(card.remove[s1])
    assert module in a.teachers[tid].modules and "n'auront plus d'enseignant" in seen[-1]
    card.lists[s1].setCurrentRow(row)
    answer("Retirer", seen)
    click(card.remove[s1])
    lost = [s for s in mine if s.name == module]
    assert module not in a.teachers[tid].modules and all(s.teacher is None for s in lost) and card.id == tid and page.bar.isVisible()
    page.table.selectRow(page._ids().index(tid))
    card.pick[s1].setEditText("pas un module")
    answer("OK", seen)
    click(card.add[s1])
    assert "Aucun module" in seen[-1]
    card.pick[s1].setEditText(module.upper())
    click(card.add[s1])
    assert module in a.teachers[tid].modules and card.pick[s1].currentText() == ""
    fix_waiting(w, seen)
    assert not w.work.missing()
    done("modules d'un enseignant")
    kind = next(k for k in a.teachers[tid].types)
    answer("Annuler", seen)
    QTest.mouseClick(card.types[kind], Qt.LeftButton, pos=QPoint(6, card.types[kind].height() // 2))
    assert kind in a.teachers[tid].types and card.types[kind].isChecked()
    answer("Retirer", seen)
    QTest.mouseClick(card.types[kind], Qt.LeftButton, pos=QPoint(6, card.types[kind].height() // 2))
    assert kind not in a.teachers[tid].types and kind not in b.teachers[tid].types
    fix_waiting(w, seen)
    done("types donnés")
    click(page.new)
    new = card.id
    assert new == "T151" and page.table.rowCount() == 151 and card.name.hasSelectedText()
    QTest.keyClicks(card.name, "Nouveau nom")
    QTest.keyClick(card.name, Qt.Key_Return)
    assert a.teachers[new].name == b.teachers[new].name == "Nouveau nom"
    press("Planning et disponibilités", card)
    assert w.main.currentIndex() == 1 and w.view == "teacher" and w.key == new and w.title.text() == "Nouveau nom"
    w.show_view(0)
    busy = max((t for t in a.teachers), key=lambda t: sum(s.teacher == t for s in a.sessions))
    page._select(busy)
    answer("Annuler", seen)
    click(card.kill)
    assert busy in a.teachers
    answer("Supprimer", seen)
    click(card.kill)
    assert busy not in a.teachers and busy not in b.teachers and card.id in a.teachers and w.work.missing()
    fix_waiting(w, seen)
    w.show_view(1)
    assert w.view != "teacher" or w.key in a.teachers
    done("nouvel enseignant, supprimer")


def semesters(w, done):
    """The switch, and what each semester keeps for itself."""
    s1, s2 = list(w.work.semesters)
    a, b = (w.work.semesters[n].faculty for n in (s1, s2))
    w.show_view(1)
    w._open(("group", ("ING1-INFO", "A", "G2")))
    plan = w.work.plan
    w.semester.setCurrentText(s2)
    assert w.work.current == s2 and w.view == "group" and w.key == ("ING1-INFO", "A", "G2") and w.stack.currentIndex() == 1
    assert w.tree.currentItem().text(0) == "G2" and not w.pdf.isEnabled() and w.state.text() == ""
    assert w.go.text() == "Générer le S2"
    done("changer de semestre")
    click(w.go)
    assert w.computing == s2
    QTest.qWait(300)
    w.semester.setCurrentText(s1)  # leave while it is computing
    assert w.stack.currentIndex() == 0 and s2 in w.doing.text() and w.go.text() == "Générer le S1"
    w.show_view(0)  # and look at the dashboard when it ends
    until(lambda: w.thread is None)
    assert w.work.semesters[s1].plan is plan and w.work.semesters[s2].plan and w.problems == []
    w.show_view(1)
    w._open(("section", ("M2-IL", "A")))
    w.semester.setCurrentText(s2)  # no second year of Master in S2
    assert w.view == "section" and w.key[0] in b.formations and "Aucun chevauchement" in w.state.text()
    done("calcul d'un semestre pendant qu'on regarde l'autre")
    w.tabs.setCurrentIndex(1)
    tid = w.key
    w.card.name.setText("Nom partagé")
    w.card.name.editingFinished.emit()
    w.semester.setCurrentText(s1)
    assert w.view == "teacher" and w.key == tid and w.title.text() == "Nom partagé" == a.teachers[tid].name
    w.tabs.setCurrentIndex(2)
    w.semester.setCurrentText(s2)
    assert w.view == "room" and w.key in b.all_rooms()
    done("enseignants et salles")
    w._open(("section", ("ING1-INFO", "A")))
    import pymupdf
    path = Path(tempfile.mkdtemp()) / "s2.pdf"
    w.export_to(str(path), "section")
    doc = pymupdf.open(path)
    assert len(doc) == 50 and s2 in doc[0].get_text(), len(doc)  # 54 sections, 4 without modules yet
    doc.close()
    done("PDF du S2")
    again = Work(w.work.path)
    assert again.current == s2 and all(again.semesters[n].plan for n in (s1, s2))
    done("les deux semestres enregistrés")


def main():
    folder = Path(tempfile.mkdtemp())
    path = folder / "work.json"
    app = QApplication([])
    app.setStyle("Fusion")
    app.setStyleSheet(win.STYLE)

    def open_window():
        w = win.Window(Work(path), seeds=(1, 2))
        w.setAttribute(Qt.WA_DontShowOnScreen)
        w.show()
        w.duration.setItemData(1, 3)
        return w

    def done(what):
        print("ok ", what)
    w = open_window()
    f = w.work.faculty
    assert not w.pdf.isEnabled() and w.main.currentIndex() == 0 and w.go.text() == "Générer le S1"
    click(w.views.button(1))
    assert w.stack.currentIndex() == 1
    click(w.go)
    assert not w.go.isEnabled()
    QTest.qWait(3000)
    click(w.stop_button)
    t = time.monotonic()
    until(lambda: w.thread is None, 20)
    assert w.work.plan is None and w.go.isEnabled()
    done(f"arrêter ({time.monotonic() - t:.1f} s)")

    click(w.first)
    until(lambda: w.thread is None)
    assert w.work.plan and w.problems == [] and w.stack.currentIndex() == 0 and "Aucun chevauchement" in w.state.text()
    done("générer")

    if "enseignants" in sys.argv:
        staff(w, done)
        click(w.go)
        until(lambda: w.thread is None)
        assert w.problems == [], w.problems[:5]
        done("régénérer")
        return w.close()
    if "semestres" in sys.argv:
        semesters(w, done)
        return w.close()
    if "donnees" in sys.argv:  # only the data pages
        editor(w, done)
        click(w.go)
        until(lambda: w.thread is None)
        assert w.problems == [], w.problems[:5]
        done("régénérer après toutes les modifications")
        return w.close()

    # every view shows exactly the sessions of the plan
    total = {"section": 0, "teacher": 0, "room": 0}
    keys = {"section": list(f.groups), "teacher": list(f.teachers), "room": {p[2] for p in w.work.plan.placed.values() if p[2]}}
    for view, ks in keys.items():
        for k in ks:
            cells = win.sh.build(w.work, view, k).cells
            total[view] += len(cells)
            if view != "section":
                assert len({(c.day, c.slot) for c in cells}) == len(cells)
    n = len(f.sessions)
    assert total == {"section": n, "teacher": sum(bool(s.teacher) for s in f.sessions), "room": sum(not s.online for s in f.sessions)}, total
    done(f"plannings {total}")

    w.search[0].setText("master")
    shown = [w.tree.topLevelItem(0).child(j).isHidden() for j in range(9)]
    assert all(shown) and not w.tree.topLevelItem(2).isHidden()
    w.search[0].clear()
    w.tabs.setCurrentIndex(1)
    w.search[1].setText("132")
    visible = [i for i in range(w.teachers.count()) if not w.teachers.item(i).isHidden()]
    assert len(visible) == 1
    w.teachers.setCurrentRow(visible[0])
    tid = w.key
    assert w.view == "teacher" and f.teachers[tid].name == "Enseignant 132"
    done("chercher")

    w.card.name.setFocus()
    w.card.name.selectAll()
    QTest.keyClicks(w.card.name, "Nom d'essai")
    QTest.keyClick(w.card.name, Qt.Key_Return)
    assert f.teachers[tid].name == "Nom d'essai" and w.title.text() == "Nom d'essai" and w.problems == []
    w.search[1].clear()
    assert w.teachers.currentItem().text() == "Nom d'essai"
    w.card.name.setText("   ")
    w.card.name.editingFinished.emit()
    assert f.teachers[tid].name == "Nom d'essai" == w.card.name.text()
    done("renommer")

    cell = w.sheet.sheet.cells[0]
    lay = Layout(w.sheet.sheet, w.sheet.width(), w.sheet.height())
    spot = lay.slot_rect(cell.day, cell.slot).center().toPoint()
    QTest.mouseClick(w.sheet, Qt.LeftButton, pos=spot)
    assert (cell.day, cell.slot) in f.teachers[tid].unavailable and len(w.problems) == 1 and w.details.isVisible()
    seen = []
    answer("Annuler", seen)
    w.export("this")
    assert "1 problème" in seen[0]
    answer("Fermer", seen)
    click(w.details)
    done("indisponible, problème signalé")
    old = (cell.day, cell.slot)
    click(w.go)
    until(lambda: w.thread is None)
    assert w.problems == [] and not any((c.day, c.slot) == old for c in w.sheet.sheet.cells)
    done("régénérer autour de l'indisponibilité")

    load = len(w.sheet.sheet.cells)
    w.card.most.setValue(load - 1)
    assert "maximum" in w.problems[0]
    seen = []
    before = w.work.plan
    answer("OK", seen)
    click(w.go)
    until(lambda: w.thread is None)
    assert "Nom d'essai" in seen[0] and w.work.plan is before
    w.card.most.setValue(0)
    assert w.problems == []
    done("maximum impossible expliqué, ancien planning gardé")

    count = w.teachers.count()
    w.show_view(0)
    w.dashboard.setCurrentIndex(1)
    click(w.dashboard.teachers.new)
    new = w.dashboard.teachers.card.id
    press("Planning et disponibilités", w.dashboard.teachers.card)
    assert w.key == new and w.teachers.count() == count + 1 and new not in (tid,) and w.card.table.rowCount() == 0

    def fill():
        d = QApplication.activeModalWidget()
        assert isinstance(d, QDialog)
        d.formation.setCurrentIndex(d.formation.findData("ING1-INFO"))
        d.section.setCurrentIndex(d.section.findData("B"))
        d.module.setCurrentIndex(d.module.findData("ALG"))
        d.kind.setCurrentIndex(d.kind.findData("TD"))
        assert len(d.checks) == 4 and not d.ok.isEnabled()
        d.checks[0][1].setChecked(True)
        d.checks[2][1].setChecked(True)
        QTest.mouseClick(d.ok, Qt.LeftButton)
    QTimer.singleShot(200, fill)
    click(w.card.add)
    assert w.work.teaching(new) == [("ING1-INFO", "B", "ALG", "TD", ["G1", "G3"])]
    assert w.card.table.rowCount() == 1 and len(w.sheet.sheet.cells) == 2
    done("nouvel enseignant et enseignement")
    w.card.table.selectRow(0)
    click(w.card.remove)
    assert w.work.teaching(new) == [] and w.card.table.rowCount() == 0
    w.select("group", ("ING1-INFO", "B", "G1"))
    assert any(c.lines[0] == win.sh.NOBODY and c.kind == "TD" for c in w.sheet.sheet.cells)
    w.select("teacher", tid)
    w._fill_teachers()
    w.show_view(0)
    w.dashboard.teachers._select(tid)
    mine = sum(s.teacher == tid for x in w.work.semesters.values() for s in x.faculty.sessions)
    seen = []
    answer("Supprimer", seen)
    click(w.dashboard.teachers.card.kill)
    assert tid not in f.teachers and f"{mine} séances" in seen[0]
    w.show_view(1)
    assert w.key in f.teachers
    done("retirer, supprimer")
    click(w.go)
    until(lambda: w.thread is None)
    assert w.problems == []
    done("régénérer avec des séances sans enseignant")

    import pymupdf
    for what, pages in (("this", 1), ("section", 62), ("group", sum(map(len, f.groups.values())))):
        w.export_to(str(folder / f"{what}.pdf"), what)
        doc = pymupdf.open(folder / f"{what}.pdf")
        assert len(doc) == pages, (what, len(doc))
        assert "Enseignant" in "".join(p.get_text() for p in doc) or what == "this"
        doc.close()
    seen = []
    answer("OK", seen)
    w.export_to(str(folder), "this")  # a folder cannot be written as a file
    assert "ne peut pas" in seen[0]
    done("PDF")

    editor(w, done)
    click(w.go)
    until(lambda: w.thread is None)
    assert w.problems == [] == broken_rules(f, w.work.plan)
    done("régénérer après toutes les modifications")
    plan, teachers = w.work.plan, f.teachers
    w.close()
    w = open_window()
    assert w.work.plan == plan and w.work.faculty.teachers == teachers and w.problems == []
    done("rouvrir")
    click(w.go)
    QTest.qWait(1500)
    w.close()
    until(lambda: w.thread is None, 15)
    assert Work(path).plan == plan
    done("fermer pendant un calcul")
    path.write_text('{"faculty": ', encoding="utf-8")
    seen = []
    answer("OK", seen)
    assert win.open_work(path).plan is None and "conservé" in seen[0] and list(folder.glob("work-illisible-*"))
    done("fichier abîmé")
    path.write_text('{"faculty": {}, "plan": null}', encoding="utf-8")
    answer("OK", seen)
    assert win.open_work(path).plan is None and "conservé" in seen[1] and list(folder.glob("work-ancien-*"))
    done("fichier de l'ancienne version")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
