"""The desktop window. Start it with `python -m edt.window` or EmploiDuTemps.bat."""
import copy
import sys
import time
import traceback

from PyQt5.QtCore import Qt, QThread, QTimer, pyqtSignal
from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import (QApplication, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLineEdit, QListWidget,
                             QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
                             QScrollArea, QShortcut, QStackedWidget, QTabWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
                             QWidget)

from . import sheet as sh
from .check import broken_rules, quality
from .pages import FormationPage, RoomCard, TeacherCard, ask, button, label, new_formation, new_room, plural
from .planner import Cancelled, NoSolution, generate
from .store import WORK_FILE, Work

DURATIONS = [("Rapide, 15 s", 15), ("Normal, 45 s", 45), ("Soigné, 2 min", 120)]
STYLE = """
* { font-family: 'Segoe UI'; font-size: 13px; color: #1E2420; }
QMainWindow, QDialog, QMessageBox { background: #F3F5F2; }
#bar { background: #FFFFFF; border-bottom: 1px solid #D5DAD4; }
#app { font-size: 16px; font-weight: 600; }
#title { font-size: 20px; font-weight: 600; }
#soft { color: #5E6962; }
#section { font-weight: 600; }
#status { background: #FFFFFF; border-top: 1px solid #D5DAD4; }
#bad { color: #A3211A; font-weight: 600; }
#good { color: #17543A; font-weight: 600; }
QPushButton { background: #FFFFFF; border: 1px solid #BCC4BC; border-radius: 4px; padding: 6px 14px; }
QPushButton:hover { background: #EAEEE9; }
QPushButton:focus { border: 1px solid #1B4272; }
QPushButton:disabled { color: #98A09A; background: #F3F5F2; border-color: #D5DAD4; }
QPushButton#main { background: #1B4272; border-color: #1B4272; color: #FFFFFF; font-weight: 600; padding: 7px 18px; }
QPushButton#main:hover { background: #245390; }
QPushButton#main:disabled { background: #9FAEC0; border-color: #9FAEC0; color: #FFFFFF; }
QPushButton#link { border: none; background: transparent; color: #1B4272; padding: 4px 2px; text-decoration: underline; }
QPushButton::menu-indicator { subcontrol-position: right center; right: 6px; }
QLineEdit { background: #FFFFFF; border: 1px solid #BCC4BC; border-radius: 4px; padding: 5px 7px; min-height: 18px; }
QLineEdit:focus { border-color: #1B4272; }
QTreeWidget, QListWidget, QTableWidget, QPlainTextEdit { background: #FFFFFF; border: 1px solid #D5DAD4; outline: 0; }
QTreeWidget::item, QListWidget::item { padding: 4px 2px; border: none; }
QTreeWidget::item:selected, QListWidget::item:selected, QTableWidget::item:selected { background: #D9E5F4; color: #1E2420; }
QTableWidget::item { padding: 0 8px; border: none; }
QHeaderView::section { background: #F3F5F2; border: none; border-bottom: 1px solid #D5DAD4; padding: 5px 8px; color: #5E6962; }
QTabWidget::pane { border: none; }
QTabBar::tab { padding: 7px 12px; border-bottom: 2px solid transparent; color: #5E6962; }
QTabBar::tab:selected { color: #1B4272; border-bottom-color: #1B4272; }
QScrollArea { border: 1px solid #D5DAD4; background: #FFFFFF; }
QProgressBar { border: 1px solid #BCC4BC; border-radius: 4px; background: #FFFFFF; height: 8px; }
QProgressBar::chunk { background: #1B4272; border-radius: 3px; }
QToolTip { background: #FFFFFF; color: #1E2420; border: 1px solid #BCC4BC; padding: 5px; }
"""


class Planner(QThread):
    """Runs the planner without freezing the window. It works on a copy, so editing stays possible."""
    done, failed = pyqtSignal(object), pyqtSignal(str)

    def __init__(self, faculty, seconds, seeds):
        super().__init__()
        self.faculty, self.seconds, self.seeds, self.stop = copy.deepcopy(faculty), seconds, seeds, False

    def run(self):
        try:
            self.done.emit(generate(self.faculty, self.seconds, self.seeds, stopped=lambda: self.stop))
        except Cancelled:
            self.failed.emit("")
        except NoSolution as e:
            self.failed.emit(str(e))
        except Exception as e:  # the window must come back whatever happens in a worker
            self.failed.emit(f"Erreur inattendue : {type(e).__name__} {e}")


class Window(QMainWindow):
    def __init__(self, work=None, seeds=(1, 2, 3, 4)):
        super().__init__()
        self.work = work or Work()
        self.seeds, self.thread, self.view, self.key = seeds, None, None, None
        self.setWindowTitle("Emplois du temps, Faculté d'Informatique USTHB")
        self.resize(1360, 860)
        self.setMinimumSize(1080, 640)
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self._top())
        middle = QHBoxLayout()
        middle.setContentsMargins(16, 12, 16, 12)
        middle.setSpacing(16)
        middle.addWidget(self._side())
        middle.addWidget(self._center(), 1)
        lay.addLayout(middle, 1)
        lay.addWidget(self._bottom())
        self.setCentralWidget(body)
        self.timer = QTimer(self, interval=200)
        self.timer.timeout.connect(self._tick)
        QShortcut(QKeySequence("Ctrl+G"), self, self.generate)
        QShortcut(QKeySequence("Ctrl+F"), self, lambda: self.search[self.tabs.currentIndex()].setFocus())
        self._fill_lists()
        self._open(("section", next(iter(self.work.faculty.groups), None)))
        self._check()

    # ---- parts of the window --------------------------------------------
    def _top(self):
        bar = QFrame(objectName="bar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(16, 10, 16, 10)
        row.setSpacing(10)
        row.addWidget(label("Emplois du temps", "app"))
        row.addWidget(label("Faculté d'Informatique, USTHB", "soft"))
        row.addStretch()
        self.progress = QProgressBar(textVisible=False)
        self.progress.setFixedWidth(200)
        self.doing = label(name="soft")
        self.stop_button = button("Arrêter", self.stop)
        self.duration = QComboBox()
        self.duration.setToolTip("Plus la recherche est longue, plus les emplois du temps sont confortables")
        for text, seconds in DURATIONS:
            self.duration.addItem(text, seconds)
        self.duration.setCurrentIndex(1)
        self.duration.setMinimumHeight(32)
        self.go = button("Générer", self.generate, "main")
        self.go.setToolTip("Planifier toutes les sections (Ctrl+G)")
        self.pdf = QPushButton("Exporter en PDF  ")
        menu = QMenu(self.pdf)
        menu.addAction("Ce planning", lambda: self.export("this"))
        menu.addSeparator()
        menu.addAction("Toutes les sections", lambda: self.export("section"))
        menu.addAction("Tous les groupes", lambda: self.export("group"))
        menu.addAction("Tous les enseignants", lambda: self.export("teacher"))
        menu.addAction("Toutes les salles", lambda: self.export("room"))
        self.pdf.setMenu(menu)
        for w in (self.doing, self.progress, self.stop_button, self.duration, self.go, self.pdf):
            row.addWidget(w)
        self._running(False)
        return bar

    def _side(self):
        self.tabs = QTabWidget()
        self.tabs.setFixedWidth(290)
        self.tree, self.teachers, self.rooms = QTreeWidget(), QListWidget(), QListWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.search = []
        self.new = []
        for name, w, hint, add, action in (
                ("Formations", self.tree, "Chercher une formation", "Nouvelle formation", self.add_formation),
                ("Enseignants", self.teachers, "Chercher un enseignant", "Nouvel enseignant", self.add_teacher),
                ("Salles", self.rooms, "Chercher une salle", "Nouvelle salle", self.add_room)):
            page = QWidget()
            lay = QVBoxLayout(page)
            lay.setContentsMargins(0, 8, 0, 0)
            field = QLineEdit(placeholderText=hint, clearButtonEnabled=True)
            field.textChanged.connect(self._filter)
            self.search.append(field)
            lay.addWidget(field)
            lay.addWidget(w, 1)
            self.new.append(button(add, action))
            lay.addWidget(self.new[-1])
            self.tabs.addTab(page, name)
        self.tree.currentItemChanged.connect(lambda item, _: item and self._picked(item.data(0, Qt.UserRole)))
        self.teachers.currentItemChanged.connect(lambda item, _: item and self._picked(("teacher", item.data(Qt.UserRole))))
        self.rooms.currentItemChanged.connect(lambda item, _: item and self._picked(("room", item.data(Qt.UserRole))))
        self.tabs.currentChanged.connect(self._tab)
        return self.tabs

    def _center(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        head = QHBoxLayout()
        self.title = label(name="title")
        head.addWidget(self.title)
        self.modify = button("Modifier les modules et les groupes", lambda: self._open(("formation", self.key[0])), "link")
        head.addSpacing(8)
        head.addWidget(self.modify)
        head.addStretch()
        self.legend = []
        for kind, (back, ink) in sh.KINDS.items():
            tag = label(kind)
            tag.setStyleSheet(f"background:{back}; color:{ink}; border-radius:3px; padding:3px 8px;")
            head.addWidget(tag)
            self.legend.append(tag)
        lay.addLayout(head)
        self.card = TeacherCard(self.work)
        self.card.changed.connect(self._edited)
        self.card.deleted.connect(self._deleted)
        self.room = RoomCard(self.work)
        self.room.changed.connect(self._room_changed)
        self.room.deleted.connect(self._room_deleted)
        self.formation = FormationPage(self.work)
        self.formation.changed.connect(self._formation_changed)
        self.formation.deleted.connect(self._formation_deleted)
        self.formation.open_section.connect(lambda code, sec: self._open(("section", (code, sec))))
        self.sheet = sh.SheetView()
        self.sheet.slot_clicked.connect(self._toggle)
        scroll = QScrollArea(widgetResizable=True)
        scroll.setWidget(self.sheet)
        empty = QWidget()
        box = QVBoxLayout(empty)
        box.addStretch()
        for w in (label("Aucun emploi du temps pour le moment", "title"),
                  label("Un clic planifie toutes les sections et tous les groupes, sans chevauchement.", "soft")):
            w.setAlignment(Qt.AlignCenter)
            box.addWidget(w)
        self.first = button("Générer", self.generate, "main")
        box.addSpacing(8)
        box.addWidget(self.first, 0, Qt.AlignCenter)
        box.addStretch()
        self.stack = QStackedWidget()
        self.stack.addWidget(scroll)
        self.stack.addWidget(empty)
        self.stack.addWidget(self.formation)
        row = QHBoxLayout()
        row.setSpacing(0)
        row.addWidget(self.card)
        row.addWidget(self.room)
        row.addWidget(self.stack, 1)
        lay.addLayout(row, 1)
        return page

    def _bottom(self):
        bar = QFrame(objectName="status")
        row = QHBoxLayout(bar)
        row.setContentsMargins(16, 6, 16, 6)
        self.state, self.numbers = label(), label(name="soft")
        self.details = button("Voir la liste", self._show_problems, "link")
        row.addWidget(self.state)
        row.addWidget(self.details)
        row.addStretch()
        row.addWidget(self.numbers)
        bar.setFixedHeight(40)
        return bar

    # ---- lists ----------------------------------------------------------
    def _fill_lists(self):
        self._fill_tree()
        self._fill_rooms()
        self._fill_teachers()

    def _items(self, item=None):
        """Every line of the tree."""
        top = item or self.tree.invisibleRootItem()
        for i in range(top.childCount()):
            yield top.child(i)
            yield from self._items(top.child(i))

    def _fill_tree(self):
        f = self.work.faculty
        opened = {str(i.data(0, Qt.UserRole)) for i in self._items() if i.isExpanded()}
        self.tree.blockSignals(True)
        self.tree.clear()
        cycles = {}
        for code, x in f.formations.items():
            if x["cycle"] not in cycles:
                cycles[x["cycle"]] = QTreeWidgetItem(self.tree, [x["cycle"]])
                cycles[x["cycle"]].setFlags(Qt.ItemIsEnabled)
                cycles[x["cycle"]].setExpanded(True)
            top = QTreeWidgetItem(cycles[x["cycle"]], [x["name"]])
            top.setToolTip(0, x["name"])
            top.setData(0, Qt.UserRole, ("formation", code))
            for sec in self.work.sections(code):
                item = QTreeWidgetItem(top, [f"Section {sec}"])
                item.setData(0, Qt.UserRole, ("section", (code, sec)))
                for g in f.groups[code, sec]:
                    QTreeWidgetItem(item, [g]).setData(0, Qt.UserRole, ("group", (code, sec, g)))
        for i in self._items():
            data = i.data(0, Qt.UserRole)
            if data and str(data) in opened:
                i.setExpanded(True)
            if data == (self.view, self.key):
                self.tree.setCurrentItem(i)
        self.tree.blockSignals(False)
        self._filter()

    def _fill_rooms(self):
        self.rooms.blockSignals(True)
        self.rooms.clear()
        for r in self.work.faculty.all_rooms():
            item = QListWidgetItem(f"{r}   {self.work.room_type(r)}", self.rooms)
            item.setData(Qt.UserRole, r)
            if self.view == "room" and r == self.key:
                self.rooms.setCurrentItem(item)
        self.rooms.blockSignals(False)
        self._filter()

    def _open(self, data):
        """Show a line of the tree, whichever tab is in front."""
        if data[1] is None:
            data = ("formation", next(iter(self.work.faculty.formations)))
        item = next(i for i in self._items() if i.data(0, Qt.UserRole) == data)
        self.tabs.blockSignals(True)
        self.tabs.setCurrentIndex(0)
        self.tabs.blockSignals(False)
        self.tree.setCurrentItem(item)
        if item.parent():
            item.parent().setExpanded(True)
        self.tree.scrollToItem(item)
        self.select(*data)

    def _fill_teachers(self):
        self.teachers.blockSignals(True)
        self.teachers.clear()
        for t in sorted(self.work.faculty.teachers.values(), key=lambda t: t.name.casefold()):
            item = QListWidgetItem(t.name, self.teachers)
            item.setData(Qt.UserRole, t.id)
            if self.view == "teacher" and t.id == self.key:
                self.teachers.setCurrentItem(item)
        self.teachers.blockSignals(False)
        self._filter()

    def _filter(self):
        for w, field in ((self.teachers, self.search[1]), (self.rooms, self.search[2])):
            text = field.text().casefold().strip()
            for i in range(w.count()):
                w.item(i).setHidden(text not in w.item(i).text().casefold())
        text = self.search[0].text().casefold().strip()
        for i in range(self.tree.topLevelItemCount()):
            cycle = self.tree.topLevelItem(i)
            for j in range(cycle.childCount()):
                x = cycle.child(j)
                code = x.data(0, Qt.UserRole)[1]
                x.setHidden(text not in f"{cycle.text(0)} {x.text(0)} {code}".casefold())
            cycle.setHidden(all(cycle.child(j).isHidden() for j in range(cycle.childCount())))

    def _picked(self, data):
        if data:
            self.select(*data)

    def _tab(self, i):
        """Changing tab shows what is selected there, or the first line."""
        if i == 0:
            item = self.tree.currentItem()
            self._open(item and item.data(0, Qt.UserRole) or ("section", next(iter(self.work.faculty.groups), None)))
            return
        w = self.teachers if i == 1 else self.rooms
        if w.currentItem():
            self._picked(("teacher" if i == 1 else "room", w.currentItem().data(Qt.UserRole)))
        elif w.count():
            w.setCurrentRow(0)

    # ---- showing --------------------------------------------------------
    def select(self, view, key):
        self.view, self.key = view, key
        self.refresh()

    def refresh(self):
        teacher, formation = self.view == "teacher", self.view == "formation"
        self.card.setVisible(teacher)
        self.room.setVisible(self.view == "room")
        self.modify.setVisible(self.view in ("section", "group"))
        for tag in self.legend:
            tag.setVisible(not formation)
        if formation:
            self.title.setText(self.work.faculty.formations[self.key]["name"])
            self.formation.show_formation(self.key)
            self.stack.setCurrentIndex(2)
            return
        sheet = sh.build(self.work, self.view, self.key)
        self.title.setText(sheet.title)
        if self.view == "room":
            self.room.show_room(self.key)
        if teacher:
            self.card.show_teacher(self.key)
        self.sheet.show_sheet(sheet, clickable=teacher)
        self.stack.setCurrentIndex(0 if self.work.plan or teacher or self.view == "room" else 1)

    def _check(self):
        plan = self.work.plan
        self.pdf.setEnabled(bool(plan))
        self.problems = broken_rules(self.work.faculty, plan) if plan else []
        if plan:
            for t in self.work.faculty.teachers.values():
                n = sum(s.teacher == t.id for s in self.work.faculty.sessions) if t.max_sessions else 0
                if n > t.max_sessions > 0:
                    self.problems.append(f"{t.name} : {n} séances pour un maximum de {t.max_sessions}")
        n = len(self.problems)
        self.details.setVisible(bool(n))
        if not plan:
            self.state.setText("")
            self.numbers.setText("")
            return
        self.state.setObjectName("bad" if n else "good")
        self.state.setText(f"{n} problème{'s' if n > 1 else ''} après vos modifications. Générez à nouveau." if n
                           else f"Aucun chevauchement, {len(plan.placed)} séances placées")
        self.state.setStyleSheet("")  # apply the colour of the new name
        self.state.style().unpolish(self.state)
        self.state.style().polish(self.state)
        q = quality(self.work.faculty, plan)
        gaps = f"{q['trous par groupe']:.2f}".replace(".", ",")
        self.numbers.setText(f"Trous par groupe et par semaine : {gaps}     Journées finies à 12:50 : "
                             f"{q['jours finis avant 12:50 %']} %     Établi le {self.work.made}")

    def _show_problems(self):
        d = QDialog(self)
        d.setWindowTitle("Problèmes du planning actuel")
        d.resize(720, 380)
        text = QPlainTextEdit("\n".join(self._readable(x) for x in self.problems), readOnly=True)
        lay = QVBoxLayout(d)
        lay.addWidget(text)
        lay.addWidget(button("Fermer", d.accept), 0, Qt.AlignRight)
        d.exec_()

    def _readable(self, line):
        """The checker writes teacher ids; people read names."""
        words = line.split(" ")
        if words[0] == "Enseignant" and words[1] in self.work.faculty.teachers:
            words[:2] = [self.work.faculty.teachers[words[1]].name]
        return " ".join(words)

    # ---- editing --------------------------------------------------------
    def _save(self):
        try:
            self.work.save()
        except OSError as e:
            QMessageBox.warning(self, "Enregistrement impossible", f"Les modifications ne sont pas enregistrées.\n\n{e}")

    def _edited(self):
        self._save()
        self._fill_teachers()
        self.refresh()
        self._check()

    def _toggle(self, day, slot):
        self.work.faculty.teachers[self.key].unavailable ^= {(day, slot)}
        self._edited()

    # Each of these is called after the data changed: keep it, then show it again.
    def _formation_changed(self):
        self._save()
        self._fill_tree()
        self.refresh()
        self._check()

    def _formation_deleted(self):
        self._save()
        self.view, self.key = None, None
        self._fill_tree()
        self._open(("formation", None))
        self._check()

    def add_formation(self):
        code = new_formation(self, self.work)
        if code:
            self.search[0].clear()
            self._save()
            self._fill_tree()
            self._open(("formation", code))
            self._check()

    def _room_changed(self, name):
        self.key = name
        self._save()
        self._fill_rooms()
        self.refresh()
        self._check()

    def _room_deleted(self):
        row = self.rooms.currentRow()
        self.view, self.key = None, None
        self._save()
        self._fill_rooms()
        if self.rooms.count():
            self.rooms.setCurrentRow(max(0, min(row, self.rooms.count() - 1)))
        else:
            self._open(("formation", None))
        self._check()

    def add_room(self):
        name = new_room(self, self.work)
        if name:
            self.search[2].clear()
            self.view = "room"
            self._room_changed(name)
            self.rooms.scrollToItem(self.rooms.currentItem())

    def add_teacher(self):
        tid = self.work.faculty.new_teacher()
        self.search[1].clear()
        self.view, self.key = "teacher", tid
        self._edited()
        self.teachers.scrollToItem(self.teachers.currentItem())
        self.card.name.setFocus()
        self.card.name.selectAll()

    def _deleted(self):
        row = self.teachers.currentRow()
        self.view, self.key = None, None
        self._save()
        self._fill_teachers()
        if self.teachers.count():
            self.teachers.setCurrentRow(max(0, min(row, self.teachers.count() - 1)))
        else:
            self._open(("formation", None))
        self._check()

    # ---- generating -----------------------------------------------------
    def _running(self, on):
        for w in (self.doing, self.progress, self.stop_button):
            w.setVisible(on)
        self.duration.setVisible(not on)
        self.go.setEnabled(not on)
        if hasattr(self, "first"):
            self.first.setEnabled(not on)

    def generate(self):
        if self.thread:
            return
        self.setFocus()  # a name still being typed is saved first
        self.started, self.length = time.monotonic(), self.duration.currentData()
        self.thread = Planner(self.work.faculty, self.length, self.seeds)
        self.thread.done.connect(self._done)
        self.thread.failed.connect(self._failed)
        self.thread.finished.connect(self._finished)
        self._running(True)
        self._tick()
        self.timer.start()
        self.thread.start()

    def _tick(self):
        spent, total = time.monotonic() - self.started, self.length + 8  # 8 s to prepare the swaps
        self.progress.setRange(0, 0 if spent >= total else 1000)
        self.progress.setValue(int(1000 * spent / total))
        left = total - spent
        self.doing.setText("Arrêt en cours" if self.thread and self.thread.stop else
                           f"Encore {int(left) + 1} s" if left > 0 else "Dernières vérifications")

    def stop(self):
        if self.thread:
            self.thread.stop = True
            self.stop_button.setEnabled(False)

    def _done(self, plan):
        try:
            self.work.set_plan(plan)
        except OSError as e:
            QMessageBox.warning(self, "Enregistrement impossible", f"Le planning n'est pas enregistré.\n\n{e}")
        self.refresh()
        self._check()
        if plan.loosened:
            names = ", ".join(" ".join(k) for k in plan.loosened)
            QMessageBox.information(self, "Planning établi", "Aucun chevauchement. Pour ces sections, les échanges de "
                                    f"TD et TP entre groupes ne sont pas tous possibles :\n\n{names}")

    def _failed(self, why):
        if why:
            QMessageBox.warning(self, "Planning impossible", why + "\n\nLe planning précédent est conservé."
                                if self.work.plan else why)

    def _finished(self):
        self.timer.stop()
        self.thread = None
        self.stop_button.setEnabled(True)
        self._running(False)

    def closeEvent(self, e):
        self.setFocus()
        if self.thread:
            self.stop()
            self.thread.wait(10000)
        e.accept()

    # ---- PDF ------------------------------------------------------------
    def sheets(self, what):
        f = self.work.faculty
        if what == "this":
            return [sh.build(self.work, self.view, self.key)]
        if what == "formation":
            return [s for sec in self.work.sections(self.key) if (s := sh.build(self.work, "section", (self.key, sec))).cells]
        keys = {"section": list(f.groups), "group": [(*k, g) for k, groups in f.groups.items() for g in groups],
                "teacher": sorted(f.teachers, key=lambda t: f.teachers[t].name.casefold()),
                "room": [self.rooms.item(i).data(Qt.UserRole) for i in range(self.rooms.count())]}[what]
        return [s for s in (sh.build(self.work, what, k) for k in keys) if s.cells]

    def export(self, what):
        if what == "this" and self.view == "formation":  # no timetable on this page: take its sections
            what = "formation"
        n = len(self.problems)
        if n and not ask(self, "Planning à refaire", f"Le planning actuel a {n} problème{'s' if n > 1 else ''} depuis vos "
                         "modifications. L'exporter quand même ?", "Exporter"):
            return
        names = {"section": "Sections", "group": "Groupes", "teacher": "Enseignants", "room": "Salles"}
        name = names.get(what) or self.title.text().replace(",", "").replace("/", "-")
        path, _ = QFileDialog.getSaveFileName(self, "Exporter en PDF", f"{name}.pdf", "PDF (*.pdf)")
        if path:
            self.export_to(path, what)

    def export_to(self, path, what):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            sheets = self.sheets(what)
            if sheets:
                sh.export_pdf(path, sheets, self.work.made)
            error = None if sheets else "Ce planning est vide."
        except OSError as e:
            error = f"Le fichier ne peut pas être écrit. Est-il ouvert ailleurs ?\n\n{e}"
        finally:
            QApplication.restoreOverrideCursor()
        if error:
            QMessageBox.warning(self, "Export impossible", error)
        else:
            self.numbers.setText(f"PDF enregistré : {path}")


def _show_error(kind, error, trace):
    """Without a console an error would close the window without a word."""
    text = "".join(traceback.format_exception(kind, error, trace))
    box = QMessageBox(QMessageBox.Critical, "Erreur inattendue", "L'action n'a pas abouti. Vos données enregistrées sont intactes.")
    box.setDetailedText(text)
    box.exec_()


def open_work(path=WORK_FILE):
    """Open the saved work. An unreadable file is kept aside, never overwritten."""
    try:
        return Work(path)
    except (ValueError, KeyError, TypeError):
        aside = path.with_name(f"work-illisible-{int(time.time())}.json")
        path.replace(aside)
        QMessageBox.warning(None, "Fichier illisible", "Le travail enregistré ne peut pas être lu. L'application repart des "
                            f"données de départ.\n\nL'ancien fichier est conservé :\n{aside}")
        return Work(path)


def main():
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    sys.excepthook = _show_error
    window = Window(open_work())
    window.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
