"""Главное окно: боковое меню, поиск «Имя, телефон или QR», страницы."""
from PySide6.QtCore import QThread, QTimer, Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QPushButton, QScrollArea,
                               QStackedWidget, QVBoxLayout, QWidget)

from .. import auth, db, services as sv
from ..util import AppError
from . import theme
from .admin_ui import HistoryPage, ProfilePage, UsersPage
from .analytics_ui import AiPage
from .bar_ui import BarPage
from .clients_ui import ClientDialog, ClientsPage, HallPage, open_card
from .common import btn, error, guarded
from .lockers_ui import LockersPage
from .match_ui import MatchPage
from .reports_ui import ReportPage
from .requests_ui import RequestsPage
from .settings_ui import SettingsPage
from .trainers_ui import TrainersPage


class MainWindow(QMainWindow):
    logout = Signal()
    restyle = Signal(int)          # применить новое оформление; число — номер текущей страницы

    def __init__(self, user, start=0):
        super().__init__()
        self.user = user
        self.setWindowTitle("FitCore — управление фитнес-клубом")
        self.resize(min(1500, int(1360 * theme.STATE["scale"] / 100)), 840)
        root = QWidget()
        self.setCentralWidget(root)
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(theme.s(236))
        sl = QVBoxLayout(side)
        sl.setContentsMargins(12, 14, 12, 12)
        t = QLabel("FitCore")
        t.setStyleSheet(f"font-size:22px;font-weight:700;color:{theme.P['act']};padding:4px 6px;")
        sl.addWidget(t)
        cnt = QFrame()
        cnt.setObjectName("counter")
        cl = QVBoxLayout(cnt)
        cl.setContentsMargins(10, 6, 10, 6)
        self.c_now, self.c_today = QLabel(), QLabel()
        cl.addWidget(self.c_now)
        cl.addWidget(self.c_today)
        sl.addWidget(cnt)
        nav = QScrollArea()
        nav.setWidgetResizable(True)
        nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        navw = QWidget()
        navw.setObjectName("navw")
        navw.setStyleSheet("#navw{background:transparent;}")
        nl = QVBoxLayout(navw)
        nl.setContentsMargins(0, 8, 0, 0)
        nl.setSpacing(3)
        nav.setWidget(navw)
        sl.addWidget(nav, 1)
        self.stack = QStackedWidget()
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        # (группа меню, значок, название, класс страницы)
        pages = [("РАБОТА", "🏠", "Зал", HallPage), ("РАБОТА", "👥", "Клиенты", ClientsPage),
                 ("РАБОТА", "🔑", "Шкафчики", LockersPage), ("РАБОТА", "🥤", "Бар", BarPage),
                 ("КЛУБ", "👤", "Тренеры", TrainersPage), ("КЛУБ", "📊", "Отчёты", ReportPage),
                 ("УМНЫЕ ФУНКЦИИ", "✨", "Подбор абонемента", MatchPage), ("УМНЫЕ ФУНКЦИИ", "📈", "ИИ-прогноз", AiPage),
                 ("АДМИНИСТРИРОВАНИЕ", "📩", "Запросы", RequestsPage)]
        if user["role"] == "sysadmin":                       # журнал и пользователи — только у сисадмина
            pages += [("АДМИНИСТРИРОВАНИЕ", "📜", "Журнал действий", HistoryPage),
                      ("АДМИНИСТРИРОВАНИЕ", "👮", "Пользователи", UsersPage)]
        pages += [("АДМИНИСТРИРОВАНИЕ", "⚙", "Настройки", SettingsPage), ("АДМИНИСТРИРОВАНИЕ", "🙂", "Профиль", ProfilePage)]
        self.req_btn, self.pages, last_group = None, [], None
        for i, (grp, icon, name, cls) in enumerate(pages):
            page = cls(user)
            self.pages.append(page)
            # Большая форма не должна задавать минимальную ширину всему окну.
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.NoFrame)
            scroll.setWidget(page)
            self.stack.addWidget(scroll)
            if grp != last_group:                            # заголовок группы меню
                head = QLabel(grp)
                head.setStyleSheet(f"color:{theme.P['side_t']};font-size:11px;font-weight:700;padding:10px 6px 2px;")
                nl.addWidget(head)
                last_group = grp
            b = QPushButton(f"{icon}  {name}")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            self.group.addButton(b, i)
            nl.addWidget(b)
            if name == "Запросы":
                self.req_btn = b
            if name == "Клиенты":
                nb = QPushButton("＋  Создать клиента")
                nb.clicked.connect(self.create_client)
                nb.setCursor(Qt.PointingHandCursor)
                nl.addWidget(nb)
            if isinstance(page, SettingsPage):
                page.restyle.connect(lambda: self.restyle.emit(self.stack.currentIndex()))
            if isinstance(page, ProfilePage):
                page.logout.connect(self.logout.emit)
                page.updated.connect(self.on_profile)
        nl.addStretch()
        self.group.idClicked.connect(self.stack.setCurrentIndex)
        self.stack.currentChanged.connect(self.on_page)
        h.addWidget(side)
        right = QVBoxLayout()
        right.setSpacing(0)
        top = QFrame()
        top.setObjectName("topbar")
        tl = QHBoxLayout(top)
        tl.setContentsMargins(16, 10, 16, 10)
        self.search = QLineEdit()
        self.search.setObjectName("search")
        self.search.setPlaceholderText("Имя, телефон или QR")
        self.search.returnPressed.connect(self.do_search)
        tl.addWidget(self.search)
        tl.addStretch()
        self.who = QLabel()
        tl.addWidget(self.who)
        tl.addWidget(btn("Выход", None, lambda *_: self.logout.emit()))
        right.addWidget(top)
        right.addWidget(self.stack, 1)
        h.addLayout(right, 1)
        self.on_profile(user)
        start = min(start, len(self.pages) - 1)
        self.group.button(start).setChecked(True)
        if self.stack.currentIndex() == start:
            self.on_page(start)
        else:
            self.stack.setCurrentIndex(start)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_counters)
        self.timer.start(30_000)

    def busy(self):
        # Нельзя уничтожать окно вместе с работающим потоком сетевого запроса.
        return any(thread.isRunning() for thread in self.findChildren(QThread))

    def closeEvent(self, event):
        if self.busy():
            event.ignore()
            error(self, "Дождитесь завершения запроса к ИИ.")
        else:
            super().closeEvent(event)

    def on_profile(self, user):
        self.user = user
        self.who.setText(db.who(user) + ("" if user["role"] == "admin" else f" · {auth.ROLES[user['role']]}"))

    def update_counters(self):
        if self.req_btn is not None:
            n = sv.pending_requests_count() if self.user["role"] == "sysadmin" else 0
            self.req_btn.setText(f"📩  Запросы ({n})" if n else "📩  Запросы")
        a, b = sv.counters()
        self.c_now.setText(f"Сейчас в зале: {a}")
        self.c_today.setText(f"Сегодня: {b}")

    def on_page(self, i):
        if i != 0:
            self.update_counters()
        try:
            self.pages[i].refresh()
        except AppError as e:
            error(self, str(e))

    @guarded
    def do_search(self, *_):
        text = self.search.text().strip()
        if not text:
            return
        res = sv.search_clients(text)
        if not res:
            raise AppError("Клиент не найден. Проверьте имя, телефон или номер карты.")
        if len(res) == 1 or (text.isdigit() and any(str(c["id"]) == text for c in res)):
            cid = res[0]["id"] if len(res) == 1 else int(text)
            self.search.clear()
            open_card(self, self.user, cid)
            self.on_page(self.stack.currentIndex())
        else:
            self.group.button(1).click()
            self.pages[1].text.setText(text)
            self.search.clear()

    def create_client(self, *_):
        d = ClientDialog(self, self.user)
        if d.exec():
            open_card(self, self.user, d.cid)
            self.on_page(self.stack.currentIndex())
