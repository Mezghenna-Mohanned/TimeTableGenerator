"""Cards, forms and small helpers shared by the dashboard and the timetable view."""
from PyQt5.QtCore import QEvent, QObject, Qt, pyqtSignal
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame, QHBoxLayout, QHeaderView,
                             QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem,
                             QVBoxLayout, QWidget)

from . import sheet as sh
from .edit import Refused

CYCLES = ("Licence", "Ingéniorat", "Master")
ROOM_TYPES = (("Cours", "Cours"), ("TD", "TD"), ("TP (laboratoire)", "TP"))


def label(text="", name=None, wrap=False):
    w = QLabel(text)
    if name:
        w.setObjectName(name)
    w.setWordWrap(wrap)
    return w


def button(text, slot, name=None):
    b = QPushButton(text)
    if name:
        b.setObjectName(name)
    b.clicked.connect(lambda: slot())
    return b


class NoWheel(QObject):
    """Scrolling the page must not change a value by accident."""

    def eventFilter(self, w, e):
        return e.type() == QEvent.Wheel and not w.hasFocus()


class TeachingDialog(QDialog):
    """Choose a module, a type and groups to give to a teacher."""

    def __init__(self, parent, faculty, name):
        super().__init__(parent)
        self.f = faculty
        self.setWindowTitle(f"Ajouter un enseignement à {name}")
        self.setMinimumWidth(460)
        self.formation, self.section, self.module, self.kind = (QComboBox() for _ in range(4))
        for code, x in faculty.formations.items():
            self.formation.addItem(x["name"], code)
        form = QFormLayout()
        for text, w in (("Formation", self.formation), ("Section", self.section), ("Module", self.module), ("Type", self.kind)):
            form.addRow(text, w)
        self.box = QVBoxLayout()
        form.addRow("Groupes", self.box)
        self.checks = []
        ok = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.ok = ok.button(QDialogButtonBox.Ok)
        self.ok.setText("Ajouter")
        ok.button(QDialogButtonBox.Cancel).setText("Annuler")
        ok.accepted.connect(self.accept)
        ok.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(label("L'enseignant actuel de ces séances est remplacé. Le module est ajouté à ceux que cet enseignant peut donner.", "soft", True))
        lay.addWidget(ok)
        self.formation.currentIndexChanged.connect(self._sections)
        self.section.currentIndexChanged.connect(self._modules)
        self.module.currentIndexChanged.connect(self._kinds)
        self.kind.currentIndexChanged.connect(self._groups)
        self._sections()

    @staticmethod
    def _fill(combo, items):
        combo.blockSignals(True)
        combo.clear()
        for text, value in items:
            combo.addItem(text, value)
        combo.blockSignals(False)

    def _mine(self):
        key = (self.formation.currentData(), self.section.currentData())
        return [s for s in self.f.sessions if (s.formation, s.section) == key and not (s.online and s.type == "En ligne")]

    def _sections(self):
        code = self.formation.currentData()
        self._fill(self.section, [(s, s) for c, s in self.f.groups if c == code])
        self._modules()

    def _modules(self):
        self._fill(self.module, sorted({(s.name, s.module) for s in self._mine()}))
        self._kinds()

    def _kinds(self):
        have = {s.type for s in self._mine() if s.module == self.module.currentData()}
        self._fill(self.kind, [(k, k) for k in ("Cours", "TD", "TP") if k in have])
        self._groups()

    def _groups(self):
        while self.box.count():
            self.box.takeAt(0).widget().deleteLater()
        now = {}
        for s in self._mine():
            if (s.module, s.type) == (self.module.currentData(), self.kind.currentData()):
                now.setdefault(s.group, []).append(self.f.teachers[s.teacher].name if s.teacher else sh.NOBODY)
        self.checks = []
        for g, names in sorted(now.items(), key=lambda x: x[0] or ""):
            c = QCheckBox(f"{g or 'Toute la section'} (actuellement {', '.join(dict.fromkeys(names))})")
            c.setChecked(len(now) == 1)
            c.toggled.connect(self._ready)
            self.box.addWidget(c)
            self.checks.append((g, c))
        self._ready()

    def _ready(self):
        self.ok.setEnabled(any(c.isChecked() for _, c in self.checks))

    def choice(self):
        groups = [g for g, c in self.checks if c.isChecked()]
        return (self.formation.currentData(), self.section.currentData(), self.module.currentData(),
                self.kind.currentData(), None if groups == [None] else groups)


class TeacherCard(QFrame):
    """Beside a teacher's timetable: name, limit, sessions given. Skills are in the dashboard."""
    changed = pyqtSignal()

    def __init__(self, work):
        super().__init__()
        self.work, self.id = work, None
        self.setFixedWidth(330)
        self.name = QLineEdit()
        self.name.editingFinished.connect(self._rename)
        self.most = QSpinBox()
        self.most.setRange(0, 30)
        self.most.setMinimumHeight(30)
        self.most.setSpecialValueText("Sans limite")
        self.most.setSuffix(" séances")
        self.most.setKeyboardTracking(False)
        self.most.valueChanged.connect(self._limit)
        self._no_wheel = NoWheel()
        self.most.installEventFilter(self._no_wheel)
        form = QFormLayout()
        form.addRow("Nom", self.name)
        form.addRow("Maximum par semaine", self.most)
        self.load = label(name="section")
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Module", "Type", "Public"])
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setWordWrap(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        head = self.table.horizontalHeader()
        head.setSectionResizeMode(0, QHeaderView.Stretch)
        head.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        head.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        head.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.add = button("Ajouter", self._add)
        self.remove = button("Retirer", self._remove)
        self.table.itemSelectionChanged.connect(lambda: self.remove.setEnabled(bool(self.table.selectedItems())))
        row = QHBoxLayout()
        row.addWidget(self.add)
        row.addWidget(self.remove)
        row.addStretch()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 12, 0)
        lay.setSpacing(10)
        lay.addLayout(form)
        lay.addSpacing(6)
        lay.addWidget(self.load)
        lay.addWidget(self.table, 1)
        lay.addLayout(row)
        lay.addWidget(label("Cliquez sur un créneau du planning pour le rendre indisponible ou disponible.", "soft", True))

    def show_teacher(self, tid):
        self.id = tid
        t = self.work.faculty.teachers[tid]
        for w, value in ((self.name, t.name), (self.most, t.max_sessions)):
            w.blockSignals(True)
            w.setText(value) if w is self.name else w.setValue(value)
            w.blockSignals(False)
        self.name.setCursorPosition(0)
        n = sum(s.teacher == tid for s in self.work.faculty.sessions)
        self.load.setText(f"{n} séance{'s' if n > 1 else ''} par semaine")
        self.rows = self.work.teaching(tid)
        names = {(s.formation, s.module): s.name for s in self.work.faculty.sessions}
        self.table.setRowCount(len(self.rows))
        for i, (code, sec, module, kind, groups) in enumerate(self.rows):
            public = f"{code} {sec}" + (f"\n{', '.join(groups)}" if groups else "")
            for c, text in enumerate((names[code, module], kind, public)):
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                self.table.setItem(i, c, item)
        self.table.clearSelection()
        self.table.resizeRowsToContents()
        self.remove.setEnabled(False)

    def _rename(self):
        t = self.work.faculty.teachers.get(self.id)
        name = " ".join(self.name.text().split())
        if t and name and name != t.name:
            self.work.rename_teacher(self.id, name)
            self.changed.emit()
        elif t:
            self.name.setText(t.name)

    def _limit(self, value):
        self.work.faculty.teachers[self.id].max_sessions = value
        self.changed.emit()

    def _add(self):
        d = TeachingDialog(self, self.work.faculty, self.work.faculty.teachers[self.id].name)
        if d.exec_():
            self.work.assign(self.id, *d.choice())
            self.changed.emit()

    def _remove(self):
        for i in sorted({x.row() for x in self.table.selectedItems()}):
            self.work.release(self.id, *self.rows[i][:4])
        self.changed.emit()


def ask(parent, title, text, yes):
    box = QMessageBox(QMessageBox.Question, title, text, parent=parent)
    ok = box.addButton(yes, QMessageBox.AcceptRole)
    box.setDefaultButton(box.addButton("Annuler", QMessageBox.RejectRole))
    box.exec_()
    return box.clickedButton() is ok


def plural(n, word):
    return f"{n} {word}{'s' if n > 1 else ''}"


def spin(low, high, value, suffix=""):
    w = QSpinBox()
    w.setRange(low, high)
    w.setValue(value)
    w.setSuffix(suffix)
    w.setMinimumHeight(28)
    return w


def table(titles, stretch=0):
    w = QTableWidget(0, len(titles))
    w.setHorizontalHeaderLabels(titles)
    w.verticalHeader().hide()
    w.verticalHeader().setDefaultSectionSize(32)
    w.setShowGrid(False)
    w.setSelectionBehavior(QTableWidget.SelectRows)
    w.setSelectionMode(QTableWidget.SingleSelection)
    w.setEditTriggers(QTableWidget.NoEditTriggers)
    head = w.horizontalHeader()
    head.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    head.setHighlightSections(False)
    for i in range(len(titles)):
        head.setSectionResizeMode(i, QHeaderView.Stretch if i == stretch else QHeaderView.ResizeToContents)
    return w


def fill(w, rows):
    w.setRowCount(len(rows))
    for i, row in enumerate(rows):
        for c, text in enumerate(row):
            item = QTableWidgetItem(str(text))
            item.setToolTip(str(text))
            w.setItem(i, c, item)
    w.clearSelection()
    w.setCurrentCell(-1, -1)


class Form(QDialog):
    """A small form that stays open, with the reason, when an entry is refused."""

    def __init__(self, parent, title, yes, rows, save, note=""):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(420)
        self._save = save
        form = QFormLayout()
        for text, w in rows:
            form.addRow(text, w)
        self.note = label(note, "soft", True)
        self.error = label("", "bad", True)
        self.error.hide()
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.ok = box.button(QDialogButtonBox.Ok)
        self.ok.setText(yes)
        box.button(QDialogButtonBox.Cancel).setText("Annuler")
        box.accepted.connect(self._try)
        box.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.setSpacing(12)
        lay.addLayout(form)
        self.note.setVisible(bool(note))
        for w in (self.note, self.error, box):
            lay.addWidget(w)

    def _try(self):
        try:
            self.result = self._save()
        except Refused as e:
            self.error.setText(str(e))
            self.error.show()
        else:
            self.accept()


def formation_fields(x=None):
    name = QLineEdit(x["name"] if x else "")
    cycle, year = QComboBox(), spin(1, 5, x["year"] if x else 1)
    cycle.addItems(CYCLES)
    cycle.setMinimumHeight(30)
    if x:
        cycle.setCurrentText(x["cycle"])
    return name, cycle, year


YEAR_NOTE = ("En 1re année, les échanges de TD et TP entre groupes restent collés. En 2e année ils sont plus souples, "
             "ensuite les séances sont libres.")


def new_formation(parent, work):
    """Returns the code of the new formation, or None."""
    code = QLineEdit(placeholderText="Par exemple L2-ACAD")
    name, cycle, year = formation_fields()
    d = Form(parent, "Nouvelle formation", "Créer", [("Code", code), ("Nom", name), ("Cycle", cycle), ("Année", year)],
             lambda: work.add_formation(code.text(), name.text(), cycle.currentText(), year.value()), YEAR_NOTE)
    return d.result if d.exec_() else None


def new_room(parent, work):
    name, kind, groups = QLineEdit(), room_types("TD"), spin(1, 12, 4, " groupes")
    kind.currentIndexChanged.connect(lambda: groups.setEnabled(kind.currentData() == "Cours"))
    groups.setEnabled(False)
    d = Form(parent, "Nouvelle salle", "Créer", [("Nom", name), ("Type", kind), ("Capacité", groups)],
             lambda: work.add_room(name.text(), kind.currentData(), groups.value()),
             "La capacité compte pour les salles de cours, où toute la section est présente.")
    return d.result if d.exec_() else None


def room_types(current):
    w = QComboBox()
    w.setMinimumHeight(30)
    for text, kind in ROOM_TYPES:
        w.addItem(text, kind)
    w.setCurrentIndex(w.findData(current))
    return w


class RoomCard(QFrame):
    """Name, type and capacity of one room."""
    changed = pyqtSignal(str)
    deleted = pyqtSignal()

    def __init__(self, work):
        super().__init__()
        self.work, self.room = work, None
        self.setFixedWidth(300)
        self.name, self.kind, self.groups = QLineEdit(), room_types("TD"), spin(1, 12, 4, " groupes")
        form = QFormLayout()
        form.addRow("Nom", self.name)
        form.addRow("Type", self.kind)
        form.addRow("Capacité", self.groups)
        self.note = label(name="soft", wrap=True)
        self.error = label("", "bad", True)
        self.save = button("Enregistrer", self._save)
        self.name.textChanged.connect(self._touched)
        self.name.returnPressed.connect(lambda: self.save.isEnabled() and self._save())
        self.kind.currentIndexChanged.connect(self._touched)
        self.groups.valueChanged.connect(self._touched)
        self._no_wheel = NoWheel()
        self.kind.installEventFilter(self._no_wheel)
        self.groups.installEventFilter(self._no_wheel)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addLayout(form)
        for w in (self.note, self.error):
            lay.addWidget(w)
        lay.addWidget(self.save, 0, Qt.AlignLeft)
        lay.addStretch()
        lay.addWidget(button("Supprimer cette salle", self._delete), 0, Qt.AlignLeft)

    def show_room(self, room):
        f = self.work.faculty
        self.room = None  # filling the fields is not an edit
        kind = self.work.room_type(room)
        self.name.setText(room)
        self.kind.setCurrentIndex(self.kind.findData(kind))
        self.groups.setValue(f.seats[room] or 4)
        owner = next((f.formations[c]["name"] for c, r in f.own_room.items() if r == room), None)
        self.kind.setEnabled(not owner)
        self.note.setText(f"Réservée à {owner}, pour toutes ses séances." if owner else
                          "Capacité : la plus grande section qui peut y suivre un cours. Le site de la faculté ne donne "
                          "pas le nombre de places.")
        self.error.clear()
        self.room = room
        self._touched()

    def _values(self):
        return self.name.text(), self.kind.currentData(), self.groups.value()

    def _touched(self):
        if self.room is None:
            return
        name, kind, groups = self._values()
        lecture = kind == "Cours"
        self.groups.setEnabled(lecture)
        f = self.work.faculty
        self.save.setEnabled(name.strip() != self.room or kind != self.work.room_type(self.room)
                             or (lecture and groups != f.seats[self.room]))

    def _save(self):
        try:
            name = self.work.change_room(self.room, *self._values())
        except Refused as e:
            self.error.setText(str(e))
        else:
            self.changed.emit(name)

    def _delete(self):
        n = sum(r == self.room for s in self.work.semesters.values() if s.plan for *_, r in s.plan.placed.values())
        text = f"Supprimer la salle {self.room} ? Elle ne servira plus dans aucun semestre."
        if n:
            text += f"\n\n{plural(n, 'séance')} des plannings actuels devront changer de salle : il faudra générer à nouveau."
        if ask(self, "Supprimer une salle", text, "Supprimer"):
            self.work.delete_room(self.room)
            self.deleted.emit()
