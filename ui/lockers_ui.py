"""Шкафчики: все сразу, кто занял и с какого времени."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QButtonGroup, QGridLayout, QHBoxLayout, QInputDialog, QLineEdit, QMenu, QPushButton, QVBoxLayout,
                               QWidget)

from .. import services as sv
from ..util import AppError, ftime
from . import theme
from .common import GRAY, GREEN, KPI, card, guarded, label, page_layout
from .clients_ui import open_card


class LockersPage(QWidget):
    def __init__(self, user):
        super().__init__()
        self.user, self.mode = user, "all"
        lay = page_layout(self, "Шкафчики")
        top = QHBoxLayout()
        self.k_free, self.k_busy, self.k_off = KPI("Свободно", 0, GREEN), KPI("Занято", 0, "#d97706"), KPI("Не работает", 0, GRAY)
        for k in (self.k_free, self.k_busy, self.k_off):
            top.addWidget(k)
        top.addStretch()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Найти клиента или номер шкафчика")
        self.search.setMinimumWidth(260)
        self.search.textChanged.connect(self.refresh)
        top.addWidget(self.search)
        seg = QHBoxLayout()
        seg.setSpacing(0)
        self.group = QButtonGroup(self)
        for i, (key, text) in enumerate((("all", "Все"), ("busy", "Занятые"), ("free", "Свободные"))):
            b = QPushButton(text)
            b.setCheckable(True)
            b.setChecked(i == 0)
            b.setProperty("kind", "seg")
            b.clicked.connect(lambda _=False, k=key: self.set_mode(k))
            self.group.addButton(b)
            seg.addWidget(b)
        top.addLayout(seg)
        lay.addLayout(top)
        row = QHBoxLayout()
        lay.addLayout(row, 1)
        self.zones = {}
        for z, title in (("М", "Мужская раздевалка"), ("Ж", "Женская раздевалка")):
            c = card()
            v = QVBoxLayout(c)
            v.setContentsMargins(12, 10, 12, 10)
            head = label(title, "h2")
            v.addWidget(head)
            grid = QGridLayout()
            grid.setSpacing(6)
            v.addLayout(grid)
            v.addStretch()
            self.zones[z] = (head, grid, title)
            row.addWidget(c)
        lay.addWidget(label("Клик по занятому шкафчику: открыть клиента или освободить. Клик по свободному: выдать клиенту из зала.", "muted"))

    def set_mode(self, m):
        self.mode = m
        self.refresh()

    def refresh(self, *_):
        data = sv.lockers()
        free = sum(1 for l in data if not l["broken"] and not l["vid"])
        busy = sum(1 for l in data if l["vid"])
        self.k_free.set(free)
        self.k_busy.set(busy)
        self.k_off.set(sum(1 for l in data if l["broken"]))
        q = self.search.text().strip().lower()
        for z, (head, grid, title) in self.zones.items():
            while grid.count():
                w = grid.takeAt(0).widget()
                if w:
                    w.deleteLater()
            mine = [l for l in data if l["zone"] == z]
            head.setText(f"{title} · № {mine[0]['num']}–{mine[-1]['num']}" if mine else title)
            i = 0
            for l in mine:
                st = "off" if l["broken"] else "busy" if l["vid"] else "free"
                if (self.mode == "busy" and st != "busy") or (self.mode == "free" and st != "free"):
                    continue
                if q and q not in str(l["num"]) and q not in (l["fio"] or "").lower():
                    continue
                grid.addWidget(self._tile(l, st), i // 4, i % 4)
                i += 1

    def _tile(self, l, st):
        P = theme.P
        b = QPushButton()
        b.setFixedHeight(theme.s(68))
        b.setMinimumWidth(theme.s(104))
        b.setToolTip(l["fio"] or f"Шкафчик № {l['num']}")
        from PySide6.QtWidgets import QSizePolicy
        b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        b.setCursor(Qt.PointingHandCursor)
        lines = {"free": "свободен", "off": "не работает", "busy": f"{l['fio']}\nс {ftime(l['t_in'])}"}[st]
        b.setText(f"№ {l['num']}\n{lines}")
        bg, bd, tx = P[f"{st}_bg"], P[f"{st}_bd"], P[f"{st}_tx"]
        dash = "dashed" if st == "off" else "solid"
        b.setStyleSheet(f"QPushButton{{background:{bg};border:1px {dash} {bd};border-radius:8px;color:{tx};text-align:left;"
                        f"padding:4px 8px;font-size:{theme.STATE['font'] - 1}px;}}QPushButton:hover{{border:2px solid {tx};}}")
        b.clicked.connect(lambda _=False, l=l, st=st: self.on_tile(l, st, b))
        return b

    @guarded
    def on_tile(self, l, st, widget):
        m = QMenu(self)
        if st == "busy":
            m.addAction(f"Открыть карточку: {l['fio']}", lambda: self._open(l["cid"]))
            m.addAction("Освободить шкафчик", lambda: self._act(sv.release_locker, l["vid"]))
        elif st == "free":
            m.addAction("Выдать клиенту из зала…", lambda: self._give(l))
            m.addAction("Отметить «не работает»", lambda: self._act(sv.set_locker_broken, l["id"], True))
        else:
            m.addAction("Отметить исправным", lambda: self._act(sv.set_locker_broken, l["id"], False))
        m.exec(widget.mapToGlobal(widget.rect().bottomLeft()))

    def _open(self, cid):
        open_card(self, self.user, cid)
        self.refresh()

    @guarded
    def _act(self, fn, *args):
        fn(*args, user=self.user)
        self.refresh()

    @guarded
    def _give(self, l):
        waiting = [c for c in sv.in_hall() if not c["locker"]]
        if not waiting:
            raise AppError("В зале нет клиентов без шкафчика.")
        items = [f"{c['fio']} (с {ftime(c['t_in'])})" for c in waiting]
        s, ok = QInputDialog.getItem(self, f"Шкафчик № {l['num']}", "Кому выдать:", items, 0, False)
        if ok:
            sv.assign_locker(waiting[items.index(s)]["vid"], l["id"], self.user)
            self.refresh()
