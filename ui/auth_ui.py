"""Окно входа: вход, регистрация, восстановление пароля по коду из письма."""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QCheckBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QStackedWidget, QVBoxLayout, QWidget)

from .. import auth, db
from ..util import AppError
from . import theme
from .common import btn, info, label
from .settings_ui import ConnectionDialog


def _field(lay, caption, password=False, placeholder=""):
    lay.addWidget(label(caption, "muted"))
    e = QLineEdit()
    e.setPlaceholderText(placeholder)
    if password:
        e.setEchoMode(QLineEdit.Password)
    lay.addWidget(e)
    return e


class AuthWindow(QWidget):
    logged_in = Signal(dict)

    def __init__(self):
        super().__init__()
        self.setWindowTitle("FitCore — вход")
        self.setObjectName("page")
        self.resize(940, 620)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        left = QFrame()
        left.setStyleSheet(f"background:{theme.P['side']};")
        ll = QVBoxLayout(left)
        ll.setContentsMargins(40, 60, 40, 40)
        t = QLabel("FitCore")
        t.setStyleSheet(f"font-size:44px;font-weight:700;color:{theme.P['act']};")
        s = QLabel("Управление фитнес-клубом\nи прогноз загрузки\nс помощью ИИ")
        s.setStyleSheet("font-size:17px;color:#dfe4ff;")
        demo = QLabel("Демо-доступ\nсисадмин: sysadmin@fitcore.kz / Sysadmin2026\nАдмин: admin@fitcore.kz / Admin2026")
        demo.setStyleSheet("font-size:11px;color:#aab3e6;")
        ll.addWidget(t)
        ll.addWidget(s)
        ll.addStretch()
        ll.addWidget(demo)
        dbb = btn("Подключение к базе данных…", None, self.db_settings)
        if db.BACKEND == "mssql":
            ll.addWidget(dbb)
        else:
            ll.addWidget(QLabel("<font color=white>Локальная база · SQLite</font>"))
        root.addWidget(left, 4)
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 5)
        self.stack.addWidget(self._login_page())
        self.stack.addWidget(self._register_page())
        self.stack.addWidget(self._forgot_page())

    def db_settings(self, *_):
        if ConnectionDialog(self).exec():
            info(self, "Подключение сохранено. Перезапустите программу, чтобы оно вступило в силу.")

    def _page(self, title):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(60, 50, 60, 40)
        lay.setSpacing(6)
        lay.addWidget(label(title, "h1"))
        return w, lay

    def _err(self, lay):
        e = label("", "err", wrap=True)
        lay.addWidget(e)
        return e

    def show_error(self, lab, text):
        lab.setText(text)

    # ---- вход ----
    def _login_page(self):
        w, lay = self._page("Вход в систему")
        self.l_email = _field(lay, "Почта", placeholder="name@mail.kz")
        self.l_pass = _field(lay, "Пароль", True)
        show = QCheckBox("Показать пароль")
        show.toggled.connect(lambda on: self.l_pass.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
        lay.addWidget(show)
        self.l_err = self._err(lay)
        lay.addWidget(btn("Войти", "blue", self.do_login))
        lay.addWidget(btn("Регистрация", "link", lambda: self.go(1)))
        lay.addWidget(btn("Забыли пароль?", "link", lambda: self.go(2)))
        lay.addStretch()
        self.l_email.returnPressed.connect(self.l_pass.setFocus)
        self.l_pass.returnPressed.connect(self.do_login)
        return w

    def go(self, i):
        for e in (self.l_err, self.r_err, self.f_err):
            e.setText("")
        self.stack.setCurrentIndex(i)

    def do_login(self):
        try:
            user = auth.login(self.l_email.text(), self.l_pass.text())
        except AppError as e:
            self.l_err.setText(str(e))
            return
        self.l_pass.clear()
        self.logged_in.emit(user)

    # ---- регистрация ----
    def _register_page(self):
        w, lay = self._page("Регистрация")
        self.r_name = _field(lay, "Имя (необязательно — в системе будете «Админ»)")
        self.r_email = _field(lay, "Почта", placeholder="name@mail.kz")
        self.r_pass = _field(lay, "Пароль (от 8 символов, буквы и цифры)", True)
        self.r_pass2 = _field(lay, "Подтверждение пароля", True)
        self.r_err = self._err(lay)
        lay.addWidget(btn("Создать аккаунт", "green", self.do_register))
        lay.addWidget(btn("← Назад ко входу", "link", lambda: self.go(0)))
        lay.addStretch()
        return w

    def do_register(self):
        try:
            u = auth.register(self.r_name.text(), self.r_email.text(), self.r_pass.text(), self.r_pass2.text())
        except AppError as e:
            self.r_err.setText(str(e))
            return
        info(self, "Аккаунт создан. Теперь можно войти.")
        self.l_email.setText(u["email"])
        for e in (self.r_name, self.r_email, self.r_pass, self.r_pass2):
            e.clear()
        self.go(0)

    # ---- восстановление ----
    def _forgot_page(self):
        w, lay = self._page("Восстановление пароля")
        self.f_email = _field(lay, "Почта аккаунта", placeholder="name@mail.kz")
        lay.addWidget(btn("Отправить код на почту", None, self.do_code))
        self.f_box = QWidget()
        bl = QVBoxLayout(self.f_box)
        bl.setContentsMargins(0, 8, 0, 0)
        self.f_code = _field(bl, "Код из письма")
        self.f_pass = _field(bl, "Новый пароль", True)
        self.f_pass2 = _field(bl, "Подтверждение пароля", True)
        bl.addWidget(btn("Сменить пароль", "green", self.do_reset))
        self.f_box.hide()
        lay.addWidget(self.f_box)
        self.f_err = self._err(lay)
        lay.addWidget(btn("← Назад ко входу", "link", lambda: self.go(0)))
        lay.addStretch()
        return w

    def do_code(self):
        try:
            kind, where, code = auth.request_code(self.f_email.text())
        except AppError as e:
            self.f_err.setText(str(e))
            return
        self.f_err.setText("")
        self.f_box.show()
        if kind == "smtp":
            info(self, "Код отправлен на вашу почту. Он действует 10 минут.")
        else:
            info(self, "SMTP-сервер не настроен (демо-режим): письмо сохранено в файл\n"
                       f"{where}\n\nКод подтверждения: {code}")

    def do_reset(self):
        try:
            auth.reset_password(self.f_email.text(), self.f_code.text(), self.f_pass.text(), self.f_pass2.text())
        except AppError as e:
            self.f_err.setText(str(e))
            return
        info(self, "Пароль изменён. Войдите с новым паролем.")
        self.l_email.setText(self.f_email.text())
        for e in (self.f_code, self.f_pass, self.f_pass2):
            e.clear()
        self.f_box.hide()
        self.go(0)
