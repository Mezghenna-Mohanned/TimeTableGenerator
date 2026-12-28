"""Run: python tests/test_window.py [donnees]   Clicks through the window, on a temporary copy of the data."""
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


def editor(w, done):
    """Formations, modules, sections, groups and rooms."""
    f, seen = w.work.faculty, []

    def put(name=None, numbers=(), online=None, code=None):
        def fill(d):
            fields = d.findChildren(QLineEdit, options=Qt.FindDirectChildrenOnly)
            for field, text in zip(fields, [x for x in (code, name) if x is not None]):
                field.setText(text)
            for box, n in zip(d.findChildren(QSpinBox, options=Qt.FindDirectChildrenOnly), numbers):
                box.setValue(n)
            if online is not None:
                d.findChild(QCheckBox).setChecked(online)
        return fill

    def press(text, on=None):
        click(next(b for b in (on or w.formation).findChildren(win.QPushButton) if b.text() == text))
    w._open(("section", ("ING1-INFO", "A")))
    click(w.modify)
    page = w.formation
    assert w.view == "formation" and page.modules.rowCount() == 6 and page.sections.rowCount() == 4 and not page.module_edit.isEnabled()
    n, start = len(f.sessions), len(w.problems)
    answer("Ajouter", seen, put("Anglais technique", (1, 1, 0)))
    press("Ajouter un module")
    assert page.modules.rowCount() == 7 and len(f.sessions) == n + 20 and len(w.problems) == start + 20 and str(w.work.unassigned("ING1-INFO")) in page.hint.text()
    answer("Ajouter", seen, put("anglais  TECHNIQUE", (1, 1, 0)))
    press("Ajouter un module")
    assert "existe déjà" in seen[-1] and page.modules.rowCount() == 7
    page.modules.selectRow(6)
    answer("Enregistrer", seen, put("Anglais", (1, 0, 0), True))
    click(page.module_edit)
    assert page.modules.item(6, 0).text() == "Anglais" and page.modules.item(6, 1).text() == "1 en ligne" and len(f.sessions) == n + 4
    page.modules.selectRow(0)
    first = page.modules.item(0, 0).text()
    answer("Annuler", seen)
    click(page.module_delete)
    assert first in seen[-1] and page.modules.rowCount() == 7
    answer("Supprimer", seen)
    click(page.module_delete)
    assert page.modules.rowCount() == 6 and first not in [m["name"] for m in f.formations["ING1-INFO"]["modules"]]
    done("modules : ajouter, refuser un doublon, modifier, supprimer")

    answer("Ajouter", seen, put("E", (3,)))
    press("Ajouter une section")
    assert f.groups["ING1-INFO", "E"] == ["G1", "G2", "G3"] and page.sections.rowCount() == 5
    page.sections.selectRow(4)
    answer("Enregistrer", seen, put("F", (2,)))
    click(page.section_edit)
    assert f.groups["ING1-INFO", "F"] == ["G1", "G2"] and ("ING1-INFO", "E") not in f.groups
    page.sections.selectRow(4)
    click(page.see)
    assert w.view == "section" and w.key == ("ING1-INFO", "F") and w.tree.currentItem().text(0) == "Section F"
    click(w.modify)
    page.sections.selectRow(0)
    answer("Supprimer", seen)
    click(page.section_delete)
    assert ("ING1-INFO", "A") not in f.groups
    done("sections et groupes")

    count = len(f.formations)
    answer("Créer", seen, put("Essai", (2,), code="ESSAI"))
    click(w.new[0])
    assert w.key == "ESSAI" and len(f.formations) == count + 1 and f.formations["ESSAI"]["year"] == 2
    answer("Ajouter", seen, put("A", (2,)))
    press("Ajouter une section")
    answer("Ajouter", seen, put("Réseaux", (1, 1, 1)))
    press("Ajouter un module")
    assert sum(s.formation == "ESSAI" for s in f.sessions) == 5
    answer("Enregistrer", seen, put("Essai 2", (3,)))
    press("Modifier la formation")
    assert w.title.text() == "Essai 2" and w.tree.currentItem().text(0) == "Essai 2"
    w._open(("formation", "M1-IL"))
    answer("Supprimer", seen)
    press("Supprimer la formation")
    assert "M1-IL" not in f.formations and w.view == "formation"
    done("formations")

    w.tabs.setCurrentIndex(2)
    rooms = w.rooms.count()
    answer("Créer", seen, put("Labo 9"))
    click(w.new[2])
    assert w.key == "Labo 9" and w.rooms.count() == rooms + 1 and "Labo 9" in f.td_rooms and not w.room.save.isEnabled()
    w.room.kind.setCurrentIndex(w.room.kind.findData("TP"))
    w.room.name.setText("109t")
    click(w.room.save)
    assert "existe déjà" in w.room.error.text() and w.key == "Labo 9"
    w.room.name.setText("Labo 10")
    click(w.room.save)
    assert w.key == "Labo 10" and "Labo 10" in f.tp_rooms and "Labo 9" not in f.all_rooms() and w.rooms.currentItem().data(Qt.UserRole) == "Labo 10"
    w.rooms.setCurrentRow([w.rooms.item(i).data(Qt.UserRole) for i in range(w.rooms.count())].index("109T"))
    w.room.groups.setValue(6)
    click(w.room.save)
    assert f.seats["109T"] == 6
    answer("Supprimer", seen)
    press("Supprimer cette salle", w.room)
    assert "109T" not in f.all_rooms() and "séance" in seen[-1] and any("Salle supprimée" in x for x in w.problems)
    done("salles")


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
    assert not w.pdf.isEnabled() and w.stack.currentIndex() == 1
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
    click(w.new[1])
    new = w.key
    assert w.teachers.count() == count + 1 and new not in (tid,) and w.card.table.rowCount() == 0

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
    mine = sum(s.teacher == tid for s in f.sessions)
    seen = []
    answer("Annuler", seen)
    click(w.card.kill)
    assert tid in f.teachers and f"{mine} séances" in seen[0]
    answer("Supprimer", seen)
    click(w.card.kill)
    assert tid not in f.teachers and w.key in f.teachers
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


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
