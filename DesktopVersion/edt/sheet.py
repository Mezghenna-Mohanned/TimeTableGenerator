"""One timetable: what it contains and how it is drawn. The screen and the PDF share this code."""
from collections import defaultdict
from dataclasses import dataclass, field

from PyQt5.QtCore import QMarginsF, QRectF, QSize, Qt, pyqtSignal
from PyQt5.QtGui import QBrush, QColor, QFont, QFontMetricsF, QPageLayout, QPageSize, QPainter, QPdfWriter, QPen
from PyQt5.QtWidgets import QToolTip, QWidget

INK, SOFT, LINE, PAPER = "#1E2420", "#5E6962", "#D5DAD4", "#FFFFFF"
KINDS = {  # background, text
    "Cours": ("#D9E5F4", "#1B4272"),
    "TD": ("#F8E6BF", "#6B4300"),
    "TP": ("#D3EBDB", "#17543A"),
    "En ligne": ("#E7E7EA", "#494B57"),
}
NOBODY = "À désigner"
HEAD, FREE, DAY_COL, PAD = 30, 28, 84, 7


@dataclass
class Cell:
    day: int
    slot: int
    lane: int
    span: int
    kind: str
    title: str
    lines: list  # details, most important first
    tip: str


@dataclass
class Sheet:
    title: str
    lanes: list  # group names, or one empty name
    days: list
    times: list
    cells: list = field(default_factory=list)
    blocked: set = field(default_factory=set)  # slots where a teacher is unavailable
    show_free: bool = True  # name the free days (students only)

    def free(self, day):
        return self.show_free and bool(self.cells) and not any(c.day == day for c in self.cells)


def build(work, view, key):
    """view: 'section' (formation, section), 'group' (formation, section, group), 'teacher' id or 'room' name."""
    f, plan = work.faculty, work.plan
    lanes = f.groups[key] if view == "section" else [""]
    if view in ("section", "group"):
        title = f"{f.formations[key[0]]['name']}, section {key[1]}" + (f", {key[2]}" if view == "group" else "")
    else:
        title = f.teachers[key].name if view == "teacher" else f"Salle {key}"
    sheet = Sheet(title, lanes, [d.capitalize() for d in f.days], f.times, show_free=view in ("section", "group"))
    if view == "teacher":
        sheet.blocked = set(f.teachers[key].unavailable)
    if not plan:
        return sheet
    for s in f.sessions:
        if s.id not in plan.placed:  # added since the last timetable
            continue
        day, slot, room = plan.placed[s.id]
        if view in ("section", "group"):
            if (s.formation, s.section) != key[:2] or (view == "group" and s.group not in (None, key[2])):
                continue
        elif (s.teacher if view == "teacher" else room) != key:
            continue
        who = f.teachers[s.teacher].name if s.teacher else NOBODY
        where = "En ligne" if s.online else room
        public = f"{s.formation} {s.section}" + (f" {s.group}" if s.group else "")
        lines = {"section": [who, where], "group": [who, where], "teacher": [public, where], "room": [public, who]}[view]
        lane = lanes.index(s.group) if view == "section" and s.group else 0
        span = len(lanes) if view == "section" and not s.group else 1
        tip = f"{s.name}\n{s.type}, {public}\n{who}\n{where}\n{sheet.days[day]} {f.times[slot]}"
        sheet.cells.append(Cell(day, slot, lane, span, s.type, s.name, lines, tip))
    return sheet


# ---- drawing ------------------------------------------------------------
def font(size, bold=False):
    f = QFont("Segoe UI")
    f.setPixelSize(size)
    f.setWeight(QFont.DemiBold if bold else QFont.Normal)
    return f


def lane_height(sheet):
    return 40 if len(sheet.lanes) > 1 else 74


def natural_height(sheet):
    lane = lane_height(sheet) * len(sheet.lanes)
    return HEAD + sum(FREE if sheet.free(d) else lane for d in range(len(sheet.days))) + 2


class Layout:
    """Where every day, slot and lane falls in a given width and height."""

    def __init__(self, sheet, width, height):
        self.sheet = sheet
        many = len(sheet.lanes) > 1
        self.left = DAY_COL + (34 if many else 0)
        self.col = (width - self.left - 1) / len(sheet.times)
        free = sum(sheet.free(d) for d in range(len(sheet.days)))
        tall = (height - HEAD - 2 - free * FREE) / max(1, len(sheet.days) - free)
        self.day_top, y = [], HEAD
        for d in range(len(sheet.days)):
            self.day_top.append(y)
            y += FREE if sheet.free(d) else tall
        self.day_top.append(y)
        self.lane = tall / len(sheet.lanes)

    def slot_rect(self, day, slot, lane=0, span=1):
        height = self.day_top[day + 1] - self.day_top[day] if self.sheet.free(day) else self.lane * span
        return QRectF(self.left + slot * self.col, self.day_top[day] + lane * self.lane, self.col, height)

    def cells(self):
        """[(cell, rectangle, clash)]. Sessions in the same place share it and are marked."""
        same = defaultdict(list)
        for c in self.sheet.cells:
            same[c.day, c.slot, c.lane].append(c)
        out = []
        for group in same.values():
            for i, c in enumerate(group):
                r = self.slot_rect(c.day, c.slot, c.lane, c.span)
                r.setHeight(r.height() / len(group))
                r.translate(0, i * r.height())
                out.append((c, r.adjusted(1.5, 1.5, -1.5, -1.5), len(group) > 1))
        return out


def draw(p, sheet, width, height):
    lay = Layout(sheet, width, height)
    p.setRenderHint(QPainter.Antialiasing)
    p.fillRect(QRectF(0, 0, width, height), QColor(PAPER))
    p.setFont(font(12, True))
    p.setPen(QColor(SOFT))
    for i, t in enumerate(sheet.times):
        p.drawText(QRectF(lay.left + i * lay.col, 0, lay.col, HEAD), Qt.AlignCenter, t.replace("-", " à "))
    for d, name in enumerate(sheet.days):
        top, bottom = lay.day_top[d], lay.day_top[d + 1]
        p.setPen(QPen(QColor(LINE), 1))
        p.drawLine(0, int(top), int(width), int(top))
        free = sheet.free(d)
        p.setPen(QColor(SOFT if free else INK))
        p.setFont(font(13, not free))
        p.drawText(QRectF(4, top, DAY_COL - 6, bottom - top), Qt.AlignVCenter | Qt.AlignLeft, name)
        if free:
            p.setFont(font(12))
            p.drawText(QRectF(lay.left + PAD, top, width - lay.left, bottom - top), Qt.AlignVCenter, "Journée libre")
            continue
        if len(sheet.lanes) > 1:
            p.setFont(font(12))
            p.setPen(QColor(SOFT))
            for i, g in enumerate(sheet.lanes):
                p.drawText(QRectF(DAY_COL, top + i * lay.lane, 30, lay.lane), Qt.AlignVCenter | Qt.AlignLeft, g)
        p.setPen(QPen(QColor("#ECEFEB"), 1))
        for i in range(len(sheet.times)):
            x = int(lay.left + i * lay.col)
            p.drawLine(x, int(top) + 1, x, int(bottom))
    p.setPen(QPen(QColor(LINE), 1))
    p.drawLine(0, int(lay.day_top[-1]), int(width), int(lay.day_top[-1]))
    for day, slot in sheet.blocked:
        r = lay.slot_rect(day, slot).adjusted(1.5, 1.5, -1.5, -1.5)
        p.fillRect(r, QColor("#F1EDEA"))
        p.fillRect(r, QBrush(QColor("#CBBFB6"), Qt.BDiagPattern))
        if not any((c.day, c.slot) == (day, slot) for c in sheet.cells):
            p.setFont(font(12))
            box = QRectF(r.center().x() - 48, r.center().y() - 10, 96, 20)
            p.fillRect(box, QColor("#F1EDEA"))
            p.setPen(QColor(SOFT))
            p.drawText(box, Qt.AlignCenter, "Indisponible")
    for c, r, clash in lay.cells():
        _cell(p, c, r, clash or (c.day, c.slot) in sheet.blocked)


def _cell(p, c, r, clash):
    back, ink = KINDS[c.kind]
    p.setPen(QPen(QColor("#B3261E"), 2) if clash else Qt.NoPen)
    p.setBrush(QColor(back))
    p.drawRoundedRect(r, 3, 3)
    inside = r.adjusted(PAD, 3, -PAD, -3)
    p.setPen(QColor(ink))
    bold, plain = font(12, True), font(11)
    mb, mp = QFontMetricsF(bold), QFontMetricsF(plain)
    label = c.kind + "  "
    if inside.height() < 52:  # two lines
        y = inside.center().y()
        p.setFont(bold)
        p.drawText(QRectF(inside.left(), y - 16, inside.width(), 16), Qt.AlignVCenter,
                   mb.elidedText(label + c.title, Qt.ElideRight, inside.width()))
        p.setFont(plain)
        _split(p, mp, c.lines, QRectF(inside.left(), y, inside.width(), 16))
        return
    p.setFont(bold)
    text = label + c.title

    def tall(t):
        return mb.boundingRect(QRectF(0, 0, inside.width(), 400), Qt.TextWordWrap, t).height()
    words = text.split(" ")
    while tall(text) > 36 and len(words) > 3:  # longer than two lines: drop the last words
        words.pop()
        text = " ".join(words) + "…"
    lines = 1 if tall(text) < 20 else 2
    apart = sum(map(mp.horizontalAdvance, c.lines)) + 8 > inside.width()  # details need a line each
    total = lines * 16 + 2 + 16 * (1 + apart)
    top = inside.top() + max(0, (inside.height() - total) / 2)
    p.drawText(QRectF(inside.left(), top, inside.width(), lines * 16 + 2), Qt.TextWordWrap, text)
    p.setFont(plain)
    y = top + lines * 16 + 2
    if apart:
        for i, text in enumerate(c.lines):
            p.drawText(QRectF(inside.left(), y + 16 * i, inside.width(), 16), Qt.AlignVCenter,
                       mp.elidedText(text, Qt.ElideRight, inside.width()))
    else:
        _split(p, mp, c.lines, QRectF(inside.left(), y, inside.width(), 16))


def _split(p, metrics, lines, r):
    """First detail on the left, second (room or teacher) on the right; the right one is never cut."""
    left, right = lines
    w = min(metrics.horizontalAdvance(right) + 2, r.width() * 0.6)
    p.drawText(r, Qt.AlignVCenter | Qt.AlignRight, metrics.elidedText(right, Qt.ElideRight, w))
    p.drawText(r, Qt.AlignVCenter | Qt.AlignLeft, metrics.elidedText(left, Qt.ElideRight, r.width() - w - 6))


class SheetView(QWidget):
    """The timetable on screen."""
    slot_clicked = pyqtSignal(int, int)

    def __init__(self):
        super().__init__()
        self.sheet, self.clickable, self._hover = None, False, None
        self.setMouseTracking(True)

    def show_sheet(self, sheet, clickable=False):
        self.sheet, self.clickable, self._hover = sheet, clickable, None
        self.setMinimumSize(560, natural_height(sheet))
        self.setAccessibleName(sheet.title)
        self.setAccessibleDescription("; ".join(c.tip.replace("\n", ", ") for c in sheet.cells))
        self.update()

    def minimumSizeHint(self):
        return QSize(560, natural_height(self.sheet) if self.sheet else 300)

    def paintEvent(self, _):
        if not self.sheet:
            return
        p = QPainter(self)
        draw(p, self.sheet, self.width(), self.height())
        if self._hover:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor("#1B4272"), 1.5))
            p.drawRoundedRect(self._layout().slot_rect(*self._hover).adjusted(2, 2, -2, -2), 3, 3)

    def _layout(self):
        return Layout(self.sheet, self.width(), self.height())

    def slot_at(self, pos):
        lay = self._layout()
        slot = int((pos.x() - lay.left) // lay.col)
        day = next((d for d in range(len(self.sheet.days)) if lay.day_top[d] <= pos.y() < lay.day_top[d + 1]), None)
        return (day, slot) if day is not None and 0 <= slot < len(self.sheet.times) else None

    def mouseMoveEvent(self, e):
        if not self.sheet:
            return
        tip = next((c.tip for c, r, _ in self._layout().cells() if r.contains(e.localPos())), "")
        QToolTip.showText(e.globalPos(), tip, self)
        spot = self.slot_at(e.pos()) if self.clickable else None
        if spot != self._hover:
            self._hover = spot
            self.setCursor(Qt.PointingHandCursor if spot else Qt.ArrowCursor)
            self.update()

    def leaveEvent(self, _):
        self._hover = None
        self.update()

    def mouseReleaseEvent(self, e):
        if self.sheet and self.clickable and e.button() == Qt.LeftButton:
            spot = self.slot_at(e.pos())
            if spot:
                self.slot_clicked.emit(*spot)


def export_pdf(path, sheets, made, progress=lambda n: None):
    """One landscape A4 page per timetable. Raises OSError if the file cannot be written."""
    with open(path, "ab"):  # QPdfWriter stays silent when the file is open in a PDF reader
        pass
    out = QPdfWriter(str(path))
    out.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Landscape, QMarginsF(10, 9, 10, 9),
                                  QPageLayout.Millimeter))
    out.setResolution(300)
    out.setTitle(sheets[0].title if len(sheets) == 1 else "Emplois du temps")
    p = QPainter(out)
    wide = 1080
    scale = out.width() / wide
    high = out.height() / scale
    for i, sheet in enumerate(sheets):
        if i:
            out.newPage()
        p.save()
        p.scale(scale, scale)
        p.setPen(QColor(INK))
        p.setFont(font(20, True))
        p.drawText(QRectF(0, 0, wide, 30), Qt.AlignVCenter, sheet.title)
        p.setFont(font(12))
        p.setPen(QColor(SOFT))
        p.drawText(QRectF(0, 0, wide, 30), Qt.AlignVCenter | Qt.AlignRight, f"USTHB, Faculté d'Informatique. Établi le {made}")
        p.translate(0, 40)
        room = high - 40
        need = natural_height(sheet)
        if need > room:  # many groups: shrink the page rather than cut it
            k = room / need
            p.scale(k, k)
            draw(p, sheet, wide / k, need)
        else:
            draw(p, sheet, wide, min(room, need * 1.25))
        p.restore()
        progress(i + 1)
    p.end()
