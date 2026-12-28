"""The pages where the faculty changes its data: teachers, formations and rooms."""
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
        lay.addWidget(label("L'enseignant actuel de ces séances est remplacé.", "soft", True))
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
    """Everything that can be changed about one teacher."""
    changed, deleted = pyqtSignal(), pyqtSignal()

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
        self.kill = button("Supprimer cet enseignant", self._delete)
        lay.addWidget(self.kill, 0, Qt.AlignLeft)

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
            t.name = name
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

    def _delete(self):
        t = self.work.faculty.teachers[self.id]
        n = sum(s.teacher == self.id for s in self.work.faculty.sessions)
        text = f"Supprimer {t.name} ?"
        if n:
            text += f"\n\nSes {n} séances resteront au planning, avec un enseignant à désigner."
        if ask(self, "Supprimer un enseignant", text, "Supprimer"):
            self.work.delete_teacher(self.id)
            self.deleted.emit()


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
    w.setMinimumHeight(30)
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


class FormationPage(QWidget):
    """Modules with their weekly hours, and sections with their groups."""
    changed = pyqtSignal()
    deleted = pyqtSignal()
    open_section = pyqtSignal(str, str)

    def __init__(self, work):
        super().__init__()
        self.work, self.code = work, None
        self.about = label(name="soft")
        top = QHBoxLayout()
        top.addWidget(self.about)
        top.addStretch()
        top.addWidget(button("Modifier la formation", self._formation))
        top.addWidget(button("Supprimer la formation", self._delete))
        self.modules = table(["Module", "Cours", "TD", "TP", "Sans enseignant"])
        self.sections = table(["Section", "Groupes", "Sans enseignant"])
        left, self.module_edit, self.module_delete = self._block(
            "Modules, avec les séances par semaine et par groupe", self.modules, "Ajouter un module", self.add_module, self.edit_module, self.delete_module)
        right, self.section_edit, self.section_delete = self._block(
            "Sections et groupes", self.sections, "Ajouter une section", self.add_section, self.edit_section, self.delete_section)
        self.see = button("Voir le planning", lambda: self.open_section.emit(self.code, self._section()))
        right.itemAt(2).layout().insertWidget(3, self.see)
        self.sections.itemSelectionChanged.connect(lambda: self.see.setEnabled(self.sections.currentRow() >= 0))
        columns = QHBoxLayout()
        columns.setSpacing(20)
        columns.addLayout(left, 3)
        columns.addLayout(right, 2)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        lay.addLayout(top)
        lay.addLayout(columns, 1)
        self.hint = label(name="soft", wrap=True)
        lay.addWidget(self.hint)

    def _block(self, title, w, add, on_add, on_edit, on_delete):
        lay = QVBoxLayout()
        lay.setSpacing(8)
        lay.addWidget(label(title, "section"))
        lay.addWidget(w, 1)
        row = QHBoxLayout()
        edit, delete = button("Modifier", on_edit), button("Supprimer", on_delete)
        for b in (button(add, on_add), edit, delete):
            row.addWidget(b)
        row.addStretch()
        lay.addLayout(row)
        w.itemSelectionChanged.connect(lambda: [b.setEnabled(w.currentRow() >= 0) for b in (edit, delete)])
        w.cellDoubleClicked.connect(lambda *_: on_edit())
        return lay, edit, delete

    def show_formation(self, code):
        self.code = code
        x, work = self.work.faculty.formations[code], self.work
        self.about.setText(f"{x['cycle']}, année {x['year']}, code {code}")
        fill(self.modules, [(m["name"], f"{m['cours_per_week']}{' en ligne' if m['online'] else ''}", m["td_per_group"],
                             m["tp_per_group"], work.unassigned(code, m["code"]) or "") for m in x["modules"]])
        names = work.sections(code)
        missing = {s: 0 for s in names}
        for s in work.faculty.sessions:
            if s.formation == code and not s.teacher and not s.online:
                missing[s.section] += 1
        fill(self.sections, [(s, ", ".join(work.faculty.groups[code, s]), missing[s] or "") for s in names])
        for b in (self.module_edit, self.module_delete, self.section_edit, self.section_delete, self.see):
            b.setEnabled(False)
        n = sum(missing.values())
        self.hint.setText(f"{plural(n, 'séance')} sans enseignant. Pour en donner un : onglet Enseignants, puis Ajouter." if n else
                          "Ajoutez au moins une section et un module." if not names or not x["modules"] else "")

    def _module(self):
        return self.work.faculty.formations[self.code]["modules"][self.modules.currentRow()]

    def _section(self):
        return self.work.sections(self.code)[self.sections.currentRow()]

    def _run(self, dialog):
        if dialog.exec_():
            self.changed.emit()

    # ---- modules --------------------------------------------------------
    def _module_form(self, title, yes, m, save):
        name = QLineEdit(m["name"] if m else "")
        cours, td, tp = (spin(0, 10, m[k] if m else v) for k, v in
                         (("cours_per_week", 1), ("td_per_group", 1), ("tp_per_group", 0)))
        online = QCheckBox("Cours en ligne, sans salle")
        online.setChecked(bool(m and m["online"]))
        return Form(self, title, yes, [("Nom", name), ("Cours par semaine", cours), ("TD par groupe", td),
                                       ("TP par groupe", tp), ("", online)],
                    lambda: save(name.text(), cours.value(), td.value(), tp.value(), online.isChecked()),
                    "Une séance dure 1 h 30.")

    def add_module(self):
        self._run(self._module_form("Ajouter un module", "Ajouter", None, lambda *v: self.work.add_module(self.code, *v)))

    def edit_module(self):
        m = self._module()
        self._run(self._module_form("Modifier un module", "Enregistrer", m,
                                    lambda *v: self.work.change_module(self.code, m["code"], *v)))

    def delete_module(self):
        m = self._module()
        n = sum((s.formation, s.module) == (self.code, m["code"]) for s in self.work.faculty.sessions)
        if ask(self, "Supprimer un module", f"Supprimer {m['name']} ?\n\n{plural(n, 'séance')} de cette formation "
               "et leurs enseignants seront retirés. C'est définitif.", "Supprimer"):
            self.work.delete_module(self.code, m["code"])
            self.changed.emit()

    # ---- sections -------------------------------------------------------
    def add_section(self):
        name, count = QLineEdit(placeholderText="Par exemple A ou 10"), spin(1, 12, 4)
        self._run(Form(self, "Ajouter une section", "Ajouter", [("Nom", name), ("Nombre de groupes", count)],
                       lambda: self.work.add_section(self.code, name.text(), count.value()),
                       "Elle reçoit tous les modules de la formation, avec des enseignants à désigner."))

    def edit_section(self):
        old = self._section()
        groups = self.work.faculty.groups[self.code, old]
        name, count = QLineEdit(old), spin(1, 12, len(groups))
        d = Form(self, "Modifier une section", "Enregistrer", [("Nom", name), ("Nombre de groupes", count)],
                 lambda: self.work.change_section(self.code, old, name.text(), count.value()))

        def warn(n):
            gone = groups[n:]
            d.note.setText(f"Les séances de {', '.join(gone)} et leurs enseignants seront retirés. C'est définitif.")
            d.note.setVisible(bool(gone))
        count.valueChanged.connect(warn)
        self._run(d)

    def delete_section(self):
        sec = self._section()
        n = sum((s.formation, s.section) == (self.code, sec) for s in self.work.faculty.sessions)
        if ask(self, "Supprimer une section", f"Supprimer la section {sec} ?\n\n{plural(n, 'séance')} et leurs enseignants "
               "seront retirés. C'est définitif.", "Supprimer"):
            self.work.delete_section(self.code, sec)
            self.changed.emit()

    # ---- the formation itself -------------------------------------------
    def _formation(self):
        name, cycle, year = formation_fields(self.work.faculty.formations[self.code])
        self._run(Form(self, "Modifier la formation", "Enregistrer", [("Nom", name), ("Cycle", cycle), ("Année", year)],
                       lambda: self.work.change_formation(self.code, name.text(), cycle.currentText(), year.value()), YEAR_NOTE))

    def _delete(self):
        x = self.work.faculty.formations[self.code]
        if ask(self, "Supprimer une formation", f"Supprimer {x['name']} ?\n\nSes {len(x['modules'])} modules et "
               f"{len(self.work.sections(self.code))} sections seront supprimés. C'est définitif.", "Supprimer"):
            try:
                self.work.delete_formation(self.code)
            except Refused as e:
                QMessageBox.information(self, "Suppression impossible", str(e))
            else:
                self.deleted.emit()


class RoomCard(QFrame):
    """Name, type and capacity of one room."""
    changed = pyqtSignal(str)
    deleted = pyqtSignal()

    def __init__(self, work):
        super().__init__()
        self.work, self.room = work, None
        self.setFixedWidth(330)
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
        lay.setContentsMargins(0, 0, 12, 0)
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
        plan = self.work.plan
        n = sum(r == self.room for *_, r in plan.placed.values()) if plan else 0
        text = f"Supprimer la salle {self.room} ?"
        if n:
            text += f"\n\n{plural(n, 'séance')} du planning actuel devront changer de salle : il faudra générer à nouveau."
        if ask(self, "Supprimer une salle", text, "Supprimer"):
            self.work.delete_room(self.room)
            self.deleted.emit()
