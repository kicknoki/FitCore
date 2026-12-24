"""Общие элементы интерфейса: стили, таблицы, диалоги сообщений, график."""
import functools
import sqlite3
from datetime import timedelta

from PySide6.QtCore import QBuffer, QByteArray, QDate, QIODevice, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QDateEdit, QFrame, QHBoxLayout, QHeaderView, QLabel,
                               QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget, QSizePolicy)

from ..util import AppError, money, today
from .theme import P, s as px

RED, GREEN, BLUE, GRAY = "#e11d48", "#16a34a", "#0d9488", "#6b8280"


def guarded(fn):
    """Декоратор слота: ошибки AppError показываются в окне сообщения, а не роняют программу."""
    @functools.wraps(fn)
    def wrapper(self, *args, **kw):
        try:
            return fn(self, *args, **kw)
        except AppError as e:
            error(self, str(e))
        except (sqlite3.Error, OSError) as e:
            error(self, f"Не удалось выполнить операцию. Проверьте файл и доступ к нему.\n{e}")
    return wrapper


def info(parent, text):
    QMessageBox.information(parent, "FitCore", text)


def error(parent, text):
    QMessageBox.warning(parent, "FitCore — ошибка", text)


def confirm(parent, text):
    box = QMessageBox(QMessageBox.Question, "FitCore", text, parent=parent)
    yes = box.addButton("Да", QMessageBox.YesRole)
    box.addButton("Нет", QMessageBox.NoRole)
    box.exec()
    return box.clickedButton() is yes


def btn(text, kind=None, slot=None, tip=None):
    b = QPushButton(text)
    if kind:
        b.setProperty("kind", kind)
    if slot:
        b.clicked.connect(slot)
    if tip:
        b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    return b


def label(text, name=None, wrap=False):
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


def pill(text, color):
    l = QLabel(text)
    l.setStyleSheet(f"background:{color};color:white;border-radius:11px;padding:3px 12px;font-weight:600;")
    return l


def card():
    f = QFrame()
    f.setObjectName("card")
    return f


def hbox(*items, spacing=8, margins=(0, 0, 0, 0)):
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    for i in items:
        if i is None:
            lay.addStretch()
        else:
            lay.addWidget(i)
    return w


def page_layout(page, title, subtitle=""):
    page.setObjectName("page")
    lay = QVBoxLayout(page)
    lay.setContentsMargins(22, 18, 22, 18)
    lay.setSpacing(12)
    lay.addWidget(label(title, "h1"))
    if subtitle:
        lay.addWidget(label(subtitle, "muted"))
    return lay


def _cell(v):
    """Ячейка: значение, либо (текст, ключ_сортировки), либо (текст, ключ, цвет)."""
    text, key, color = (tuple(v) + (None, None))[:3] if isinstance(v, tuple) else (v, None, None)
    if key is None:
        key = text if isinstance(text, (int, float)) else str(text or "").lower()
    return ("" if text is None else str(text)), key, color


def _sortkey(k):
    return (1, k) if isinstance(k, str) else (0, k)


def make_table(headers):
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.setAlternatingRowColors(True)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
    t.horizontalHeader().setStretchLastSection(True)
    t.horizontalHeader().setSectionsClickable(True)
    t.horizontalHeader().setSortIndicatorShown(True)
    t.verticalHeader().setDefaultSectionSize(px(30))
    t._data, t._ids, t._sort = [], None, None
    t.horizontalHeader().sectionClicked.connect(lambda col, tb=t: _on_header(tb, col))
    return t


def _on_header(t, col):
    asc = not (t._sort and t._sort[0] == col and t._sort[1])
    sort_table(t, col, asc)


def sort_table(t, col, asc=True):
    """Сортировка по клику на заголовок (числа и даты — по значению, а не по тексту)."""
    t._sort = (col, asc)
    _render(t)


def fill(t, rows, ids=None):
    t._data = [[_cell(v) for v in row] for row in rows]
    t._ids = list(ids) if ids is not None else None
    _render(t)


def _render(t):
    order = list(range(len(t._data)))
    hdr = t.horizontalHeader()
    if t._sort:
        col, asc = t._sort
        order.sort(key=lambda i: _sortkey(t._data[i][col][1]), reverse=not asc)
        hdr.setSortIndicator(col, Qt.AscendingOrder if asc else Qt.DescendingOrder)
    # Qt откладывает удаление виджетов. Скрываем старые кнопки до перестройки строк.
    if getattr(t, "_after", None):
        for row in range(t.rowCount()):
            old = t.cellWidget(row, t.columnCount() - 1)
            if old:
                old.hide()
        t.setRowCount(0)
    t.setRowCount(len(order))
    for r, i in enumerate(order):
        for c, (text, key, color) in enumerate(t._data[i]):
            it = QTableWidgetItem(text)
            if color:
                it.setForeground(QColor(color))
            if c == 0 and t._ids is not None:
                it.setData(Qt.UserRole + 1, t._ids[i])
            t.setItem(r, c, it)
    if getattr(t, "_after", None):          # страница может докрасить строки или добавить кнопки (например STOP)
        t._after(t)


def selected_id(t):
    rows = t.selectionModel().selectedRows()
    if not rows:
        raise AppError("Выберите строку в таблице.")
    return t.item(rows[0].row(), 0).data(Qt.UserRole + 1)


class DateNav(QWidget):
    """Навигация по дням: «−1 день | дата | +1 день»."""
    changed = Signal()

    def __init__(self, start=None):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.edit = QDateEdit()
        self.edit.setCalendarPopup(True)
        self.edit.setDisplayFormat("dd.MM.yyyy")
        self.set_date(start or today())
        lay.addWidget(btn("−1 день", slot=lambda: self.shift(-1)))
        lay.addWidget(self.edit)
        lay.addWidget(btn("+1 день", slot=lambda: self.shift(1)))
        self.edit.dateChanged.connect(lambda *_: self.changed.emit())

    def set_date(self, d):
        self.edit.setDate(QDate(d.year, d.month, d.day))

    def date(self):
        return self.edit.date().toPython()

    def shift(self, n):
        self.set_date(self.date() + timedelta(days=n))


class KPI(QFrame):
    def __init__(self, title, value="0", color=None):
        super().__init__()
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(2)
        lay.addWidget(label(title, "muted"))
        self.val = QLabel(str(value))
        self.val.setStyleSheet(f"font-size:22px;font-weight:600;color:{color or P['tx']};")
        lay.addWidget(self.val)

    def set(self, v):
        self.val.setText(str(v))


class BarChart(QWidget):
    """Простая столбчатая диаграмма (QPainter) с необязательными «усами» разброса."""
    def __init__(self, height=230):
        super().__init__()
        self.labels, self.values, self.lows, self.highs, self.hl = [], [], None, None, set()
        self.setMinimumHeight(height)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_data(self, labels, values, lows=None, highs=None, highlight=()):
        self.labels, self.values, self.lows, self.highs, self.hl = labels, values, lows, highs, set(highlight)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h, L, R, T, B = self.width(), self.height(), 38, 10, 14, 26
        n = len(self.values)
        if not n:
            p.setPen(QColor(GRAY))
            p.drawText(self.rect(), Qt.AlignCenter, "Нет данных")
            return
        top = max([*self.values, *(self.highs or [0]), 1])
        step = 1 if top <= 5 else 2 if top <= 12 else 5 if top <= 40 else 10 if top <= 90 else 50
        vmax = ((int(top) // step) + 1) * step
        ph = h - T - B
        p.setPen(QPen(QColor(P["bd"])))
        for g in range(0, vmax + 1, step):
            y = T + ph - g / vmax * ph
            p.drawLine(L, int(y), w - R, int(y))
            p.setPen(QColor(P["mu"]))
            p.drawText(0, int(y) - 8, L - 6, 16, Qt.AlignRight | Qt.AlignVCenter, str(g))
            p.setPen(QPen(QColor(P["bd"])))
        slot = (w - L - R) / n
        bw = min(slot * 0.62, 46)
        for i, v in enumerate(self.values):
            x = L + slot * i + (slot - bw) / 2
            bh = v / vmax * ph
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(P["hl"] if i in self.hl else P["pr"]))
            p.drawRoundedRect(int(x), int(T + ph - bh), int(bw), int(bh), 3, 3)
            cx = x + bw / 2
            if self.lows is not None:
                p.setPen(QPen(QColor(P["tx"]), 1.4))
                y1, y2 = T + ph - self.lows[i] / vmax * ph, T + ph - self.highs[i] / vmax * ph
                p.drawLine(int(cx), int(y1), int(cx), int(y2))
                p.drawLine(int(cx - 4), int(y1), int(cx + 4), int(y1))
                p.drawLine(int(cx - 4), int(y2), int(cx + 4), int(y2))
            p.setPen(QColor(P["tx"]))
            if bw >= 22 and v:
                p.drawText(int(x - 6), int(T + ph - bh - 20), int(bw + 12), 16, Qt.AlignCenter, f"{v:.0f}")
            if n <= 20 or i % 2 == 0:
                p.setPen(QColor(P["mu"]))
                p.drawText(int(x - 8), h - B + 4, int(bw + 16), 18, Qt.AlignCenter, self.labels[i])


# ======================= выбор оплаты: Наличные / Карта / Смешанная =======================
class PayBox(QWidget):
    """Переключатель способа оплаты. В режиме «Смешанная» появляются два поля, сумма проверяется."""
    changed = Signal()

    def __init__(self, total=0):
        super().__init__()
        from PySide6.QtWidgets import QButtonGroup, QSpinBox
        self.total, self._lock = int(total), False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.group = QButtonGroup(self)
        seg = QHBoxLayout()
        seg.setSpacing(0)
        for i, (key, text) in enumerate((("cash", "💵 Наличные"), ("card", "💳 Карта"), ("mixed", "Смешанная"))):
            b = QPushButton(text)
            b.setCheckable(True)
            b.setProperty("kind", "seg")
            b.setChecked(key == "card")
            self.group.addButton(b, i)
            self.keys = getattr(self, "keys", []) + [key]
            seg.addWidget(b)
        lay.addLayout(seg)
        self.mixed = QWidget()
        ml = QVBoxLayout(self.mixed)
        ml.setContentsMargins(0, 0, 0, 0)
        self.cash, self.card = QSpinBox(), QSpinBox()
        for sp in (self.cash, self.card):
            sp.setRange(0, 10_000_000)
            sp.setSingleStep(500)
            sp.setSuffix(" тг.")
        self.cash.valueChanged.connect(lambda v: self._sync("cash"))
        self.card.valueChanged.connect(lambda v: self._sync("card"))
        for cap, sp in (("💵 Наличными", self.cash), ("💳 Картой", self.card)):
            r = QHBoxLayout()
            r.addWidget(QLabel(cap))
            r.addStretch()
            r.addWidget(sp)
            ml.addLayout(r)
        ml.addWidget(btn("Пополам", None, self._half))
        lay.addWidget(self.mixed)
        self.hint = QLabel()
        self.hint.setObjectName("muted")
        lay.addWidget(self.hint)
        self.group.idClicked.connect(lambda *_: self._refresh())
        self._refresh()

    def mode(self):
        return self.keys[self.group.checkedId()]

    def set_total(self, total):
        self.total = int(total)
        if self.mode() == "mixed":
            self._lock = True
            self.cash.setValue(min(self.cash.value(), self.total))
            self.card.setValue(self.total - self.cash.value())
            self._lock = False
        self._refresh()

    def set_values(self, cash, card):
        mode = "mixed" if cash and card else "cash" if cash else "card"
        self.group.button(self.keys.index(mode)).setChecked(True)
        self.total = int(cash) + int(card)
        self._lock = True
        self.cash.setValue(int(cash))
        self.card.setValue(int(card))
        self._lock = False
        self._refresh()

    def _half(self, *_):
        self._lock = True
        self.cash.setValue(self.total // 2)
        self.card.setValue(self.total - self.total // 2)
        self._lock = False
        self._refresh()

    def _sync(self, who):
        if self._lock:
            return
        self._lock = True
        if who == "cash":
            self.card.setValue(max(0, self.total - self.cash.value()))
        else:
            self.cash.setValue(max(0, self.total - self.card.value()))
        self._lock = False
        self._refresh()

    def _refresh(self):
        mixed = self.mode() == "mixed"
        self.mixed.setVisible(mixed)
        if mixed and self.cash.value() + self.card.value() == 0 and self.total:
            self._half()
            return
        if mixed:
            diff = self.total - self.cash.value() - self.card.value()
            ok = diff == 0
            self.hint.setText(f"Итого {money(self.total)} — сумма сходится ✓" if ok else
                              (f"Не хватает {money(diff)}" if diff > 0 else f"Лишние {money(-diff)}"))
            self.hint.setStyleSheet(f"color:{GREEN if ok else RED};")
        else:
            self.hint.setText(f"К оплате: {money(self.total)} " + ("наличными" if self.mode() == "cash" else "картой"))
            self.hint.setStyleSheet("")
        self.changed.emit()

    def value(self):
        """(наличные, карта); при неверной сумме — AppError."""
        m = self.mode()
        if m == "cash":
            return self.total, 0
        if m == "card":
            return 0, self.total
        if self.cash.value() + self.card.value() != self.total:
            raise AppError(f"Сумма оплаты не равна {money(self.total)}: поправьте наличные и карту.")
        return self.cash.value(), self.card.value()


# ======================= фото: загрузка, камера, аватар, просмотр =======================
def to_jpeg(img, max_side=900, quality=85):
    if max(img.width(), img.height()) > max_side:
        img = img.scaled(max_side, max_side, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "JPEG", quality)
    return bytes(ba)


def load_image_file(path):
    img = QImage(path)
    if img.isNull():
        raise AppError("Не удалось открыть изображение. Выберите файл JPG или PNG.")
    return to_jpeg(img)


def pick_images(parent, multiple=False):
    """Диалог выбора фото. Возвращает [(имя, jpeg-байты)]."""
    from PySide6.QtWidgets import QFileDialog
    flt = "Изображения (*.jpg *.jpeg *.png *.bmp)"
    if multiple:
        paths, _ = QFileDialog.getOpenFileNames(parent, "Выберите фото", "", flt)
    else:
        p, _ = QFileDialog.getOpenFileName(parent, "Выберите фото", "", flt)
        paths = [p] if p else []
    import os
    return [(os.path.basename(p), load_image_file(p)) for p in paths]


class CameraDialog(QWidget):
    """Снимок с веб-камеры. Если камеры нет — понятная ошибка."""
    @staticmethod
    def shoot(parent):
        try:
            from PySide6.QtMultimedia import QCamera, QImageCapture, QMediaCaptureSession, QMediaDevices
            from PySide6.QtMultimediaWidgets import QVideoWidget
        except ImportError:
            raise AppError("Модуль камеры недоступен. Выберите фото из файла.")
        devs = QMediaDevices.videoInputs()
        if not devs:
            raise AppError("Камера не найдена. Подключите веб-камеру или выберите фото из файла.")
        from PySide6.QtWidgets import QDialog
        d = QDialog(parent)
        d.setWindowTitle("Снимок с камеры")
        d.resize(640, 520)
        lay = QVBoxLayout(d)
        view = QVideoWidget()
        lay.addWidget(view, 1)
        cam, session, cap = QCamera(devs[0]), QMediaCaptureSession(), QImageCapture()
        session.setCamera(cam)
        session.setImageCapture(cap)
        session.setVideoOutput(view)
        out = {}
        cap.imageCaptured.connect(lambda _id, img: (out.update(data=to_jpeg(img)), d.accept()))
        cap.errorOccurred.connect(lambda *a: error(d, "Не удалось сделать снимок."))
        lay.addWidget(hbox(None, btn("Отмена", slot=d.reject), btn("📷 Снять", "primary", lambda *_: cap.capture())))
        cam.start()
        d.exec()
        cam.stop()
        return out.get("data")


_AV = ["#0d9488", "#7c3aed", "#db2777", "#ea580c", "#2563eb", "#65a30d"]


def avatar_pixmap(data, text, size):
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    q = QPainter(pm)
    q.setRenderHint(QPainter.Antialiasing)
    path = QPainterPath()
    path.addEllipse(0, 0, size, size)
    q.setClipPath(path)
    src = QPixmap()
    if data and src.loadFromData(data):
        src = src.scaled(size, size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        q.drawPixmap((size - src.width()) // 2, (size - src.height()) // 2, src)
    else:
        q.fillRect(0, 0, size, size, QColor(_AV[sum(map(ord, text or "?")) % len(_AV)]))
        q.setPen(QColor("white"))
        f = q.font()
        f.setBold(True)
        f.setPixelSize(max(10, size // 3))
        q.setFont(f)
        ini = "".join(w[0] for w in (text or "?").split()[:2]).upper()
        q.drawText(0, 0, size, size, Qt.AlignCenter, ini)
    q.end()
    return pm


class Avatar(QLabel):
    def __init__(self, size=64):
        super().__init__()
        self._size = size
        self.setFixedSize(size, size)

    def set(self, data, text):
        self.setPixmap(avatar_pixmap(data, text, self._size))
        return self


class Thumb(QLabel):
    """Миниатюра страницы договора; клик — открыть."""
    clicked = Signal()

    def __init__(self, data, caption="", w=110, h=140):
        super().__init__()
        self.setFixedSize(w, h)
        self.setAlignment(Qt.AlignCenter)
        pm = QPixmap()
        if pm.loadFromData(data):
            self.setPixmap(pm.scaled(w - 4, h - 4, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.setToolTip(caption)
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet(f"background:{P['alt']};border:1px solid {P['bd']};border-radius:6px;")

    def mousePressEvent(self, e):
        self.clicked.emit()


def show_images(parent, pages, start=0):
    """Просмотр страниц на весь экран. pages — список байтов jpeg."""
    from PySide6.QtWidgets import QDialog, QScrollArea
    d = QDialog(parent)
    d.setWindowTitle("Просмотр договора")
    d.resize(900, 760)
    lay = QVBoxLayout(d)
    view = QLabel()
    view.setAlignment(Qt.AlignCenter)
    sc = QScrollArea()
    sc.setWidgetResizable(True)
    sc.setWidget(view)
    lay.addWidget(sc, 1)
    state = {"i": start}
    title = QLabel()
    title.setAlignment(Qt.AlignCenter)

    def show():
        pm = QPixmap()
        pm.loadFromData(pages[state["i"]])
        view.setPixmap(pm.scaledToWidth(min(pm.width(), 840), Qt.SmoothTransformation))
        title.setText(f"Страница {state['i'] + 1} из {len(pages)}")

    def step(n):
        state["i"] = (state["i"] + n) % len(pages)
        show()
    lay.addWidget(title)
    lay.addWidget(hbox(btn("◀ Назад", slot=lambda *_: step(-1)), None, btn("Закрыть", slot=d.accept), None,
                       btn("Вперёд ▶", slot=lambda *_: step(1))))
    show()
    d.exec()


class Toast(QFrame):
    """Всплывающая плашка в углу страницы: не блокирует работу. Кнопка «Отменить» живёт несколько секунд."""
    def __init__(self, parent):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 10, 12, 10)
        self.text = QLabel()
        self.undo_btn = QPushButton("Отменить")
        self.undo_btn.setStyleSheet("QPushButton{background:#f59e0b;color:#3b2a00;border:none;border-radius:8px;"
                                    "padding:6px 14px;font-weight:700;}")
        self.undo_btn.clicked.connect(self._undo)
        lay.addWidget(self.text, 1)
        lay.addWidget(self.undo_btn)
        self._undo_fn = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.hide)
        self.hide()

    def show_message(self, text, undo=None, color="#0f3d3a", seconds=5):
        """Показывает плашку с текстом и (по желанию) кнопкой «Отменить»."""
        self.setStyleSheet(f"QFrame{{background:{color};border-radius:12px;}} QLabel{{color:white;font-size:14px;"
                           "background:transparent;}")
        self.text.setText(text)
        self._undo_fn = undo
        self.undo_btn.setVisible(undo is not None)
        self.adjustSize()
        p = self.parentWidget()
        self.move(max(10, p.width() - self.width() - 24), max(10, p.height() - self.height() - 24))
        self.raise_()
        self.show()
        self.timer.start(seconds * 1000)

    def _undo(self):
        """Нажата «Отменить»: вызывает сохранённое действие."""
        fn, self._undo_fn = self._undo_fn, None
        self.hide()
        if fn:
            fn()
