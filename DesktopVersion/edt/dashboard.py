"""The dashboard: what each formation studies in each semester, who can teach what, and the rooms."""
from collections import Counter

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QCompleter, QFormLayout, QFrame, QHBoxLayout, QHeaderView,
                             QLineEdit, QListWidget, QMessageBox, QScrollArea, QTableWidgetItem, QTabWidget, QTreeWidget,
                             QTreeWidgetItem, QVBoxLayout, QWidget)

from .data import TYPES
from .edit import Refused
from .pages import (YEAR_NOTE, Form, NoWheel, RoomCard, ask, button, fill, formation_fields, label, new_formation, new_room,
                    plural, spin, table)

HOURS = ("cours_per_week", "td_per_group", "tp_per_group")
PLACES = 30  # 6 days of 5 slots


def short(semester):
    """S1 for "S1 2026-2027"."""
    return semester.split()[0]


def cell(value, key=None, tip=None):
    """A table cell. Numbers stay numbers, so a column sorts correctly."""
    item = QTableWidgetItem()
    item.setData(Qt.DisplayRole, value)
    item.setToolTip(str(value) if tip is None else tip)
    if key is not None:
        item.setData(Qt.UserRole, key)
    return item


def widths(w, sizes):
    """Fixed columns: measuring every cell at each refresh would take seconds on a long list."""
    for c, size in sizes.items():
        w.horizontalHeader().setSectionResizeMode(c, QHeaderView.Interactive)
        w.setColumnWidth(c, size)
    w.setWordWrap(False)


class SemesterPanel(QWidget):
    """One formation in one semester: its modules with their weekly sessions, and its sections."""
    changed = pyqtSignal()

    def __init__(self, work, semester):
        super().__init__()
        self.work, self.semester, self.code = work, semester, None
        self._no_wheel = NoWheel()
        self.count = label(name="soft")
        head = QHBoxLayout()
        head.addWidget(label(semester, "section"))
        head.addStretch()
        head.addWidget(self.count)
        self.note = label(name="note", wrap=True)
        self.modules = table(["Module", "Cours", "TD", "TP", "Total"])
        self.modules.verticalHeader().setDefaultSectionSize(36)
        widths(self.modules, {1: 56, 2: 56, 3: 56, 4: 50})
        self.modules.setTextElideMode(Qt.ElideMiddle)  # the number at the end of a name matters
        self.sections = table(["Section", "Groupes"], stretch=1)
        self.sections.setMinimumHeight(100)
        self.hint = label(name="soft", wrap=True)
        self.body = QWidget()
        lay = QVBoxLayout(self.body)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        lay.addWidget(self.modules, 5)
        row, self.module_edit, self.module_delete = self._buttons(
            self.modules, "Ajouter un module", self.add_module, self.edit_module, self.delete_module)
        lay.addLayout(row)
        lay.addWidget(self.hint)
        lay.addSpacing(4)
        lay.addWidget(self.sections, 2)
        row, self.section_edit, self.section_delete = self._buttons(
            self.sections, "Ajouter une section", self.add_section, self.edit_section, self.delete_section)
        lay.addLayout(row)
        self.absent = QWidget()
        lay = QVBoxLayout(self.absent)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(label(f"Cette formation n'a pas de cours au {short(semester)}.", "soft"))
        self.bring = button(f"L'ajouter au {short(semester)}", self._bring)
        lay.addWidget(self.bring, 0, Qt.AlignLeft)
        lay.addStretch()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        lay.addLayout(head)
        lay.addWidget(self.note)
        lay.addWidget(self.body, 1)
        lay.addWidget(self.absent, 1)

    @property
    def data(self):
        return self.work.semesters[self.semester]

    @staticmethod
    def _buttons(w, add, on_add, on_edit, on_delete):
        row = QHBoxLayout()
        edit, delete = button("Modifier", on_edit), button("Supprimer", on_delete)
        for b in (button(add, on_add), edit, delete):
            row.addWidget(b)
        row.addStretch()
        w.itemSelectionChanged.connect(lambda: [b.setEnabled(w.currentRow() >= 0) for b in (edit, delete)])
        w.cellDoubleClicked.connect(lambda *_: on_edit())
        return row, edit, delete

    def show_formation(self, code):
        self.code = code
        here = code in self.data.faculty.formations
        self.body.setVisible(here)
        self.absent.setVisible(not here)
        self.note.setText(self.data.faculty.note)
        self.note.setVisible(here and bool(self.data.faculty.note))
        if not here:
            self.count.setText("")
            return
        modules = self.data.faculty.formations[code]["modules"]
        fill(self.modules, [(m["name"], "", "", "", 0) for m in modules])
        for i, m in enumerate(modules):
            for c, key in enumerate(HOURS, 1):
                w = spin(0, 10, m[key])
                w.setKeyboardTracking(False)
                w.setAlignment(Qt.AlignCenter)
                w.setFocusPolicy(Qt.StrongFocus)
                w.installEventFilter(self._no_wheel)
                w.setAccessibleName(f"{m['name']}, {TYPES[c - 1]} par semaine")
                w.valueChanged.connect(lambda n, module=m["code"], key=key: self._hours(module, key, n))
                around = QWidget()
                box = QHBoxLayout(around)
                box.setContentsMargins(4, 3, 4, 3)
                box.addWidget(w)
                self.modules.setCellWidget(i, c, around)
        fill(self.sections, [(s, ", ".join(self.data.faculty.groups[code, s])) for s in self.data.sections(code)])
        for b in (self.module_edit, self.module_delete, self.section_edit, self.section_delete):
            b.setEnabled(False)
        self.show_counts()

    def show_counts(self):
        """Everything that follows from the hours, without touching the fields being typed in."""
        if self.code not in self.data.faculty.formations:
            return
        modules = self.data.faculty.formations[self.code]["modules"]
        for i, m in enumerate(modules):
            self.modules.item(i, 0).setText(m["name"] + ("  (en ligne)" if m["online"] else ""))
            self.modules.item(i, 4).setText(str(sum(m[k] for k in HOURS)))
        self.count.setText(f"{plural(len(modules), 'module')}, {plural(sum(m[k] for m in modules for k in HOURS), 'séance')} "
                           "par semaine et par groupe")
        waiting = Counter(s.name for s in self.data.missing() if s.formation == self.code)
        self.hint.setText("Sans enseignant : " + ", ".join(f"{m} ({n})" for m, n in waiting.items()) if waiting else
                          "Ajoutez au moins une section et un module." if not modules or not self.data.sections(self.code) else "")
        self.hint.setVisible(bool(self.hint.text()))

    def _hours(self, module, key, n):
        m = self.data.module(self.code, module)
        hours = {**{k: m[k] for k in HOURS}, key: n}
        self.data.change_module(self.code, module, m["name"], *hours.values(), m["online"])
        self.show_counts()
        self.changed.emit()

    def _bring(self):
        self.work.bring_formation(self.code, self.semester)
        self._again()

    def _again(self):
        self.show_formation(self.code)
        self.changed.emit()

    def _run(self, dialog):
        if dialog.exec_():
            self._again()

    # ---- modules --------------------------------------------------------
    def _module(self):
        return self.data.faculty.formations[self.code]["modules"][self.modules.currentRow()]

    def _module_form(self, title, yes, m, save):
        name = QLineEdit(m["name"] if m else "")
        if not m:  # a name that exists elsewhere already has teachers
            name.setCompleter(completer(self.data.module_names(), name))
        cours, td, tp = (spin(0, 10, m[k] if m else v) for k, v in zip(HOURS, (1, 1, 0)))
        online = QCheckBox("Cours en ligne, sans salle")
        online.setChecked(bool(m and m["online"]))
        return Form(self, f"{title}, {short(self.semester)}", yes, [("Nom", name), ("Cours par semaine", cours), ("TD par groupe", td),
                                                                    ("TP par groupe", tp), ("", online)],
                    lambda: save(name.text(), cours.value(), td.value(), tp.value(), online.isChecked()),
                    "Une séance dure 1 h 30. Toutes les sections de la formation suivent les mêmes modules.")

    def add_module(self):
        self._run(self._module_form("Ajouter un module", "Ajouter", None, lambda *v: self.data.add_module(self.code, *v)))

    def edit_module(self):
        m = self._module()
        self._run(self._module_form("Modifier un module", "Enregistrer", m,
                                    lambda *v: self.data.change_module(self.code, m["code"], *v)))

    def delete_module(self):
        m = self._module()
        n = sum((s.formation, s.module) == (self.code, m["code"]) for s in self.data.faculty.sessions)
        if ask(self, "Supprimer un module", f"Supprimer {m['name']} du {short(self.semester)} ?\n\n{plural(n, 'séance')} de cette "
               "formation et leurs enseignants seront retirés. C'est définitif.", "Supprimer"):
            self.data.delete_module(self.code, m["code"])
            self._again()

    # ---- sections -------------------------------------------------------
    def _section(self):
        return self.data.sections(self.code)[self.sections.currentRow()]

    def add_section(self):
        name, count = QLineEdit(placeholderText="Par exemple A ou 10"), spin(1, 12, 4)
        self._run(Form(self, f"Ajouter une section, {short(self.semester)}", "Ajouter", [("Nom", name), ("Nombre de groupes", count)],
                       lambda: self.data.add_section(self.code, name.text(), count.value()),
                       "Elle reçoit tous les modules de la formation, avec des enseignants à désigner."))

    def edit_section(self):
        old = self._section()
        groups = self.data.faculty.groups[self.code, old]
        name, count = QLineEdit(old), spin(1, 12, len(groups))
        d = Form(self, "Modifier une section", "Enregistrer", [("Nom", name), ("Nombre de groupes", count)],
                 lambda: self.data.change_section(self.code, old, name.text(), count.value()))

        def warn(n):
            gone = groups[n:]
            d.note.setText(f"Les séances de {', '.join(gone)} et leurs enseignants seront retirés. C'est définitif.")
            d.note.setVisible(bool(gone))
        count.valueChanged.connect(warn)
        self._run(d)

    def delete_section(self):
        sec = self._section()
        n = sum((s.formation, s.section) == (self.code, sec) for s in self.data.faculty.sessions)
        if ask(self, "Supprimer une section", f"Supprimer la section {sec} du {short(self.semester)} ?\n\n{plural(n, 'séance')} et "
               "leurs enseignants seront retirés. C'est définitif.", "Supprimer"):
            self.data.delete_section(self.code, sec)
            self._again()


def completer(names, parent):
    c = QCompleter(names, parent)
    c.setCaseSensitivity(Qt.CaseInsensitive)
    c.setFilterMode(Qt.MatchContains)
    return c


class ModulesPage(QWidget):
    """A formation on the left, its semesters side by side."""
    changed = pyqtSignal()
    open_section = pyqtSignal(str)

    def __init__(self, work):
        super().__init__()
        self.work, self.code = work, None
        self.search = QLineEdit(placeholderText="Chercher une formation ou un module", clearButtonEnabled=True)
        self.search.textChanged.connect(self._filter)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.tree.currentItemChanged.connect(lambda item, _: item and item.data(0, Qt.UserRole) and self.show_formation(item.data(0, Qt.UserRole)))
        self.new = button("Nouvelle formation", self.add_formation)
        left = QVBoxLayout()
        for w in (self.search, self.tree, self.new):
            left.addWidget(w)
        side = QWidget()
        side.setFixedWidth(270)
        side.setLayout(left)
        left.setContentsMargins(0, 0, 0, 0)
        self.title, self.about = label(name="title"), label(name="soft")
        top = QHBoxLayout()
        top.addWidget(self.title)
        top.addSpacing(8)
        top.addWidget(self.about)
        top.addStretch()
        self.see = button("Voir le planning", lambda: self.open_section.emit(self.code), "link")
        self.edit = button("Modifier la formation", self._edit)
        self.kill = button("Supprimer la formation", self._delete)
        for w in (self.see, self.edit, self.kill):
            top.addWidget(w)
        self.panels = [SemesterPanel(work, n) for n in work.semesters]
        columns = QHBoxLayout()
        columns.setSpacing(20)
        for p in self.panels:
            p.changed.connect(self.changed)
            columns.addWidget(p, 1)
        right = QVBoxLayout()
        right.setSpacing(12)
        right.addLayout(top)
        right.addLayout(columns, 1)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 12, 0, 0)
        lay.setSpacing(16)
        lay.addWidget(side)
        lay.addLayout(right, 1)

    def refresh(self, code=None):
        code = code or self.code
        self.tree.blockSignals(True)
        self.tree.clear()
        cycles = {}
        for c in self.work.formation_codes():
            x = self.work.formation(c)
            if x["cycle"] not in cycles:
                cycles[x["cycle"]] = QTreeWidgetItem(self.tree, [x["cycle"]])
                cycles[x["cycle"]].setFlags(Qt.ItemIsEnabled)
                cycles[x["cycle"]].setExpanded(True)
            item = QTreeWidgetItem(cycles[x["cycle"]], [x["name"]])
            item.setToolTip(0, x["name"])
            item.setData(0, Qt.UserRole, c)
        self.tree.blockSignals(False)
        self._filter()
        items = {i.data(0, Qt.UserRole): i for i in self._items()}
        self.tree.setCurrentItem(items.get(code) or next(iter(items.values())))
        self.tree.scrollToItem(self.tree.currentItem())

    def _items(self):
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            yield from (top.child(j) for j in range(top.childCount()))

    def _filter(self):
        text = self.search.text().casefold().strip()
        for item in self._items():
            code = item.data(0, Qt.UserRole)
            words = [code, item.text(0), item.parent().text(0)]
            words += [m["name"] for s in self.work.semesters.values() for m in s.faculty.formations.get(code, {"modules": ()})["modules"]]
            item.setHidden(not any(text in w.casefold() for w in words))
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            top.setHidden(all(top.child(j).isHidden() for j in range(top.childCount())))

    def show_formation(self, code):
        self.code = code
        x = self.work.formation(code)
        self.title.setText(x["name"])
        self.about.setText(f"{x['cycle']}, année {x['year']}, code {code}")
        self.see.setEnabled(bool(self.work.sections(code)))
        for p in self.panels:
            p.show_formation(code)

    def add_formation(self):
        code = new_formation(self, self.work)
        if code:
            self.search.clear()
            self.refresh(code)
            self.changed.emit()

    def _edit(self):
        name, cycle, year = formation_fields(self.work.formation(self.code))
        if Form(self, "Modifier la formation", "Enregistrer", [("Nom", name), ("Cycle", cycle), ("Année", year)],
                lambda: self.work.change_formation(self.code, name.text(), cycle.currentText(), year.value()), YEAR_NOTE).exec_():
            self.refresh()
            self.changed.emit()

    def _delete(self):
        x = self.work.formation(self.code)
        if ask(self, "Supprimer une formation", f"Supprimer {x['name']} ?\n\nSes modules et ses sections seront supprimés dans tous "
               "les semestres. C'est définitif.", "Supprimer"):
            try:
                self.work.delete_formation(self.code)
            except Refused as e:
                QMessageBox.information(self, "Suppression impossible", str(e))
            else:
                self.refresh()
                self.changed.emit()


class SkillCard(QFrame):
    """What one teacher gives: types for the year, modules for each semester."""
    changed, deleted = pyqtSignal(), pyqtSignal()
    see = pyqtSignal(str)

    def __init__(self, work):
        super().__init__()
        self.work, self.id = work, None
        self.name = QLineEdit()
        self.name.editingFinished.connect(self._rename)
        self.types = {k: QCheckBox(k) for k in TYPES}
        row = QHBoxLayout()
        for k, w in self.types.items():
            w.clicked.connect(self._types)
            row.addWidget(w)
        row.addStretch()
        form = QFormLayout()
        form.addRow("Nom", self.name)
        form.addRow("Donne", row)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        lay.addLayout(form)
        self.lists, self.pick, self.head, self.add, self.remove = {}, {}, {}, {}, {}
        for n in work.semesters:
            self.head[n] = label(name="section")
            self.lists[n] = w = QListWidget()
            w.setSelectionMode(QAbstractItemView.ExtendedSelection)
            self.pick[n] = c = QComboBox()
            c.setEditable(True)
            c.setInsertPolicy(QComboBox.NoInsert)
            c.setMinimumHeight(30)
            c.setMinimumContentsLength(12)
            c.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            c.lineEdit().setPlaceholderText("Module à ajouter")
            c.lineEdit().returnPressed.connect(lambda n=n: self._add(n))
            self.add[n] = button("Ajouter", lambda n=n: self._add(n))
            self.remove[n] = button("Retirer", lambda n=n: self._remove(n))
            w.itemSelectionChanged.connect(lambda n=n: self.remove[n].setEnabled(bool(self.lists[n].selectedItems())))
            row = QHBoxLayout()
            row.addWidget(c, 1)
            row.addWidget(self.add[n])
            row.addWidget(self.remove[n])
            lay.addSpacing(6)
            lay.addWidget(self.head[n])
            lay.addWidget(w, 1)
            lay.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(button("Planning et disponibilités", lambda: self.see.emit(self.id)))
        self.kill = button("Supprimer", self._delete)
        row.addWidget(self.kill)
        row.addStretch()
        lay.addSpacing(6)
        lay.addLayout(row)

    def show_teacher(self, tid):
        self.id = tid
        self.setEnabled(tid is not None)
        if tid is None:
            return
        t = self.work.faculty.teachers[tid]
        self.name.setText(t.name)
        self.name.setCursorPosition(0)
        for k, w in self.types.items():
            w.setChecked(k in t.types)
        for n, s in self.work.semesters.items():
            mine = s.faculty.teachers[tid].modules
            load = Counter(x.name for x in s.faculty.sessions if x.teacher == tid)
            self.head[n].setText(f"Modules au {short(n)}, {plural(sum(load.values()), 'séance')} par semaine")
            self.lists[n].clear()
            for m in mine:
                self.lists[n].addItem(f"{m}  ({load[m]})")
            self.remove[n].setEnabled(False)
            c, names = self.pick[n], [m for m in s.module_names() if m not in mine]
            c.clear()
            c.addItems(names)
            c.setCompleter(completer(names, c))
            c.setCurrentIndex(-1)
            c.setEditText("")

    def _rename(self):
        t, name = self.work.faculty.teachers.get(self.id), " ".join(self.name.text().split())
        if t and name and name != t.name:
            self.work.rename_teacher(self.id, name)
            self.changed.emit()
        elif t:
            self.name.setText(t.name)

    def _sure(self, lost):
        """Removing a skill in use leaves sessions without anyone: say how many first."""
        n = len(lost)
        return not n or ask(self, "Retirer un enseignement", f"{plural(n, 'séance')} de {self.work.faculty.teachers[self.id].name} "
                            "n'auront plus d'enseignant. Le bouton Compléter pourra leur en trouver un autre.", "Retirer")

    def _types(self):
        types = [k for k, w in self.types.items() if w.isChecked()]
        if self._sure([x for s in self.work.semesters.values() for x in s.outside(self.id, types=types)]):
            self.work.set_types(self.id, types)
            self.changed.emit()
        else:
            self.show_teacher(self.id)

    def _add(self, n):
        s, text = self.work.semesters[n], self.pick[n].currentText().casefold().strip()
        name = next((m for m in s.module_names() if m.casefold() == text), None)
        if name:
            s.set_skills(self.id, modules=[*s.faculty.teachers[self.id].modules, name])
            self.changed.emit()
        elif text:
            QMessageBox.information(self, "Module inconnu", f"Aucun module du {short(n)} ne porte ce nom. Choisissez-le dans la liste, "
                                    "ou créez-le d'abord dans l'onglet Modules.")

    def _remove(self, n):
        s = self.work.semesters[n]
        mine = s.faculty.teachers[self.id].modules
        gone = {mine[i.row()] for i in self.lists[n].selectedIndexes()}
        left = [m for m in mine if m not in gone]
        if self._sure(s.outside(self.id, modules=left)):
            s.set_skills(self.id, modules=left)
            self.changed.emit()

    def _delete(self):
        t = self.work.faculty.teachers[self.id]
        n = sum(x.teacher == self.id for s in self.work.semesters.values() for x in s.faculty.sessions)
        text = f"Supprimer {t.name} ?"
        if n:
            text += f"\n\nSes {plural(n, 'séance')} de l'année n'auront plus d'enseignant. Le bouton Compléter pourra leur en trouver un autre."
        if ask(self, "Supprimer un enseignant", text, "Supprimer"):
            self.work.delete_teacher(self.id)
            self.deleted.emit()


class TeachersPage(QWidget):
    """Everyone on one page: what they give, and how busy they are in each semester."""
    changed = pyqtSignal()
    KINDS = (("Tous les types", None), ("Donne des cours", {"Cours"}), ("Donne des TD", {"TD"}), ("Donne des TP", {"TP"}),
             ("TD seulement", ["TD"]), ("TP seulement", ["TP"]))

    def __init__(self, work):
        super().__init__()
        self.work = work
        self.search = QLineEdit(placeholderText="Chercher un nom ou un module", clearButtonEnabled=True)
        self.search.setFixedWidth(280)
        self.kind = QComboBox()
        self.kind.setMinimumHeight(30)
        for text, value in self.KINDS:
            self.kind.addItem(text, value)
        self.search.textChanged.connect(self._filter)
        self.kind.currentIndexChanged.connect(self._filter)
        self.count = label(name="soft")
        self.new = button("Nouvel enseignant", self.add_teacher)
        top = QHBoxLayout()
        for w in (self.search, self.kind, self.count):
            top.addWidget(w)
        top.addStretch()
        top.addWidget(self.new)
        self.waiting = label(name="note", wrap=True)
        self.fix = button("Compléter", self._complete)
        self.fix.setToolTip("Donner ces séances aux enseignants les moins chargés parmi ceux qui peuvent les donner")
        self.bar = QWidget()
        row = QHBoxLayout(self.bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.waiting, 1)
        row.addWidget(self.fix)
        titles = ["Nom", "Donne"]
        for n in work.semesters:
            titles += [f"Modules {short(n)}", f"Séances {short(n)}"]
        self.table = table(titles, stretch=2)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        widths(self.table, {0: 130, 1: 112, 3: 86, 5: 86})
        self.table.itemSelectionChanged.connect(self._picked)
        self.card = SkillCard(work)
        self.card.setFixedWidth(360)
        self.card.changed.connect(self._changed)
        self.card.deleted.connect(self._deleted)
        body = QHBoxLayout()
        body.setSpacing(16)
        body.addWidget(self.table, 1)
        body.addWidget(self.card)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 12, 0, 0)
        lay.setSpacing(10)
        lay.addLayout(top)
        lay.addWidget(self.bar)
        lay.addLayout(body, 1)

    def refresh(self, tid=None):
        tid = tid or self.card.id
        semesters = self.work.semesters.values()
        loads = [Counter(s.teacher for s in x.faculty.sessions) for x in semesters]
        t = self.table
        t.blockSignals(True)
        t.setSortingEnabled(False)
        people = list(self.work.faculty.teachers.values())
        t.setRowCount(len(people))
        for i, x in enumerate(people):
            t.setItem(i, 0, cell(x.name, x.id))
            t.setItem(i, 1, cell(", ".join(x.types)))
            for c, (s, load) in enumerate(zip(semesters, loads)):
                modules = s.faculty.teachers[x.id].modules
                t.setItem(i, 2 + 2 * c, cell(", ".join(modules), tip="\n".join(modules)))
                t.setItem(i, 3 + 2 * c, cell(load[x.id]))
        if not t.property("sorted"):
            t.sortByColumn(0, Qt.AscendingOrder)
            t.setProperty("sorted", True)
        t.setSortingEnabled(True)
        t.blockSignals(False)
        self._filter()
        self._select(tid)
        left = [(short(n), len(s.missing())) for n, s in self.work.semesters.items() if s.missing()]
        self.bar.setVisible(bool(left))
        self.waiting.setText("Sans enseignant : " + ", ".join(f"{plural(k, 'séance')} au {n}" for n, k in left))

    def _ids(self):
        return [self.table.item(i, 0).data(Qt.UserRole) for i in range(self.table.rowCount())]

    def _select(self, tid):
        ids = self._ids()
        row = ids.index(tid) if tid in ids else next((i for i in range(len(ids)) if not self.table.isRowHidden(i)), -1)
        self.table.blockSignals(True)
        self.table.setCurrentCell(row, 0)
        self.table.blockSignals(False)
        self.card.show_teacher(ids[row] if row >= 0 else None)

    def _picked(self):
        if self.table.currentRow() >= 0:
            self.card.show_teacher(self._ids()[self.table.currentRow()])

    def _filter(self):
        text, kind = self.search.text().casefold().strip(), self.kind.currentData()
        teachers, shown = self.work.faculty.teachers, 0
        for i, tid in enumerate(self._ids()):
            types = teachers[tid].types
            fits = kind is None or (types == kind if isinstance(kind, list) else kind <= set(types))
            there = fits and any(text in self.table.item(i, c).text().casefold() for c in (0, 2, 4))
            self.table.setRowHidden(i, not there)
            shown += there
        total = self.table.rowCount()
        self.count.setText(plural(total, "enseignant") if shown == total else f"{shown} sur {plural(total, 'enseignant')}")

    def _changed(self):
        self.refresh()
        self.changed.emit()

    def _deleted(self):
        row = self.table.currentRow()
        self.card.id = None
        self.refresh()
        ids = self._ids()
        if ids:
            self._select(ids[min(row, len(ids) - 1)])
        self.changed.emit()

    def add_teacher(self):
        tid = self.work.add_teacher()
        self.search.clear()
        self.kind.setCurrentIndex(0)
        self.refresh(tid)
        self.table.scrollToItem(self.table.currentItem())
        self.changed.emit()
        self.card.name.setFocus()
        self.card.name.selectAll()

    def _complete(self):
        before = sum(len(s.missing()) for s in self.work.semesters.values())
        left = {n: s.complete() for n, s in self.work.semesters.items()}
        self._changed()
        rest = Counter((short(n), x.name, x.type) for n, xs in left.items() for x in xs)
        done = before - sum(rest.values())
        text = f"{plural(done, 'séance')} {'ont' if done > 1 else 'a'} maintenant un enseignant. Générez à nouveau le planning." if done else ""
        if rest:
            lines = [f"{n}, {m}, {k} : {plural(c, 'séance')}" for (n, m, k), c in sorted(rest.items())]
            text += ("\n\n" if text else "") + "Aucun enseignant libre ne peut donner :\n\n" + "\n".join(lines[:15])
            text += f"\n… et {len(lines) - 15} autres" if len(lines) > 15 else ""
            text += "\n\nAjoutez ces modules à un enseignant, puis recommencez."
        QMessageBox.information(self, "Compléter les enseignants", text)


class RoomsPage(QWidget):
    """The rooms of the faculty, and how much each one is used."""
    changed = pyqtSignal()

    def __init__(self, work):
        super().__init__()
        self.work = work
        self.search = QLineEdit(placeholderText="Chercher une salle", clearButtonEnabled=True)
        self.search.setFixedWidth(280)
        self.kind = QComboBox()
        self.kind.setMinimumHeight(30)
        for text, value in (("Tous les types", None), ("Cours", "Cours"), ("TD", "TD"), ("TP", "TP")):
            self.kind.addItem(text, value)
        self.search.textChanged.connect(self._filter)
        self.kind.currentIndexChanged.connect(self._filter)
        self.count = label(name="soft")
        self.new = button("Nouvelle salle", self.add_room)
        top = QHBoxLayout()
        for w in (self.search, self.kind, self.count):
            top.addWidget(w)
        top.addStretch()
        top.addWidget(self.new)
        self.table = table(["Salle", "Type", "Capacité", *(f"Créneaux occupés {short(n)}" for n in work.semesters),
                            "Réservée à"], stretch=2 + len(work.semesters) + 1)
        widths(self.table, {0: 120, 1: 80, 2: 90, 3: 170, 4: 170})
        self.table.itemSelectionChanged.connect(self._picked)
        self.card = RoomCard(work)
        self.card.changed.connect(self._changed)
        self.card.deleted.connect(self._deleted)
        body = QHBoxLayout()
        body.setSpacing(16)
        body.addWidget(self.table, 1)
        body.addWidget(self.card)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 12, 0, 0)
        lay.setSpacing(10)
        lay.addLayout(top)
        lay.addLayout(body, 1)

    def refresh(self, room=None):
        room = room or self.card.room
        f, t = self.work.faculty, self.table
        used = [s.plan and Counter(r for *_, r in s.plan.placed.values()) for s in self.work.semesters.values()]
        owner = {r: f.formations[c]["name"] for c, r in f.own_room.items() if c in f.formations}
        t.blockSignals(True)
        t.setSortingEnabled(False)
        rooms = f.all_rooms()
        t.setRowCount(len(rooms))
        for i, r in enumerate(rooms):
            kind = self.work.room_type(r)
            t.setItem(i, 0, cell(r, r))
            t.setItem(i, 1, cell(kind))
            t.setItem(i, 2, cell(plural(f.seats[r], "groupe") if kind == "Cours" else ""))
            for c, u in enumerate(used, 3):
                t.setItem(i, c, cell(f"{u[r]:2d} sur {PLACES}" if u else "Pas encore de planning"))
            t.setItem(i, 3 + len(used), cell(owner.get(r, "")))
        if not t.property("sorted"):
            t.sortByColumn(0, Qt.AscendingOrder)
            t.setProperty("sorted", True)
        t.setSortingEnabled(True)
        t.blockSignals(False)
        kinds = Counter(self.work.room_type(r) for r in rooms)
        self.total = f"{plural(len(rooms), 'salle')} : {kinds['Cours']} de cours, {kinds['TD']} de TD, {kinds['TP']} de TP"
        self._filter()
        self._select(room)

    def _names(self):
        return [self.table.item(i, 0).data(Qt.UserRole) for i in range(self.table.rowCount())]

    def _select(self, room):
        names = self._names()
        row = names.index(room) if room in names else next((i for i in range(len(names)) if not self.table.isRowHidden(i)), -1)
        self.table.blockSignals(True)
        self.table.setCurrentCell(row, 0)
        self.table.blockSignals(False)
        self.card.setEnabled(row >= 0)
        if row >= 0:
            self.card.show_room(names[row])

    def _picked(self):
        if self.table.currentRow() >= 0:
            self.card.show_room(self._names()[self.table.currentRow()])

    def _filter(self):
        text, kind, shown = self.search.text().casefold().strip(), self.kind.currentData(), 0
        for i, r in enumerate(self._names()):
            there = text in r.casefold() and kind in (None, self.work.room_type(r))
            self.table.setRowHidden(i, not there)
            shown += there
        self.count.setText(self.total if shown == self.table.rowCount() else f"{shown} sur {plural(self.table.rowCount(), 'salle')}")

    def _changed(self, name):
        self.refresh(name)
        self.changed.emit()

    def _deleted(self):
        row = self.table.currentRow()
        self.card.room = None
        self.refresh()
        names = self._names()
        if names:
            self._select(names[min(row, len(names) - 1)])
        self.changed.emit()

    def add_room(self):
        name = new_room(self, self.work)
        if name:
            self.search.clear()
            self.kind.setCurrentIndex(0)
            self._changed(name)
            self.table.scrollToItem(self.table.currentItem())


class Dashboard(QTabWidget):
    changed = pyqtSignal()
    open_section, open_teacher = pyqtSignal(str), pyqtSignal(str)

    def __init__(self, work):
        super().__init__()
        self.modules, self.teachers, self.rooms = ModulesPage(work), TeachersPage(work), RoomsPage(work)
        for name, page in (("Modules", self.modules), ("Enseignants", self.teachers), ("Salles", self.rooms)):
            self.addTab(page, name)
            page.changed.connect(self.changed)
        self.modules.open_section.connect(self.open_section)
        self.teachers.card.see.connect(self.open_teacher)
        self.currentChanged.connect(lambda _: self.refresh())
        self.refresh()

    def refresh(self):
        """Pages depend on each other's data, so a page is filled when it comes to the front."""
        self.currentWidget().refresh()
