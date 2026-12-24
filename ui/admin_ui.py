"""Журнал действий, пользователи (для сисадмина), профиль и настройка почты."""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLineEdit, QWidget

from .. import auth, export, mailer, services as sv
from ..util import AppError, fd
from .common import GREEN, RED, btn, card, confirm, fill, guarded, hbox, info, label, make_table, page_layout, selected_id


class HistoryPage(QWidget):
    """Журнал действий: доступен только сисадмину (проверяющему)."""
    def __init__(self, user):
        super().__init__()
        self.user = user
        lay = page_layout(self, "Журнал действий", "Все операции системы. Видит только сисадмин.")
        self.text = QLineEdit()
        self.text.setPlaceholderText("Действие, описание или сотрудник")
        self.text.textChanged.connect(self.refresh)
        self.action = QComboBox()
        self.action.currentIndexChanged.connect(self.refresh)
        lay.addWidget(hbox(self.text, self.action, btn("Экспорт…", None, self.export)))
        self.table = make_table(["Время", "Сотрудник", "Действие", "Подробности"])
        lay.addWidget(self.table, 1)
        self._actions_loaded = False

    def refresh(self, *_):
        if not _ or not self._actions_loaded:
            selected = self.action.currentData()
            self.action.blockSignals(True)
            self.action.clear()
            self.action.addItem("Все действия", "")
            for a in sorted({r["action"] for r in sv.history()}):
                self.action.addItem(a, a)
            self.action.setCurrentIndex(max(0, self.action.findData(selected)))
            self.action.blockSignals(False)
            self._actions_loaded = True
        rows = sv.history(self.text.text(), self.action.currentData() or "")
        fill(self.table, [[(r["ts"][8:10] + "." + r["ts"][5:7] + " " + r["ts"][11:19], r["ts"]), r["user"], r["action"],
                           r["details"] or ""] for r in rows])

    @guarded
    def export(self, *_):
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить журнал", "fitcore_history.csv", "Excel / CSV (*.csv);;HTML (*.html)")
        if path:
            rows = sv.history(self.text.text(), self.action.currentData() or "")
            export.export_any(path, "Журнал действий FitCore",
                              [("Журнал", ["Время", "Сотрудник", "Действие", "Подробности"],
                                [[r["ts"], r["user"], r["action"], r["details"]] for r in rows])])
            info(self, f"Сохранено: {path}")


class SmtpDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Настройки почты (SMTP)")
        self.setMinimumWidth(420)
        cfg = mailer.get_cfg()
        form = QFormLayout(self)
        self.f = {k: QLineEdit(cfg[k]) for k in mailer.KEYS}
        self.f["smtp_pass"].setEchoMode(QLineEdit.Password)
        self.f["smtp_host"].setPlaceholderText("smtp.gmail.com")
        self.f["smtp_port"].setPlaceholderText("587")
        for cap, k in (("Сервер", "smtp_host"), ("Порт", "smtp_port"), ("Логин", "smtp_user"),
                       ("Пароль (пароль приложения)", "smtp_pass"), ("От кого", "smtp_from")):
            form.addRow(cap, self.f[k])
        form.addRow(label("Пустой сервер = демо-режим: письма сохраняются в папку outbox.", "muted", wrap=True))
        form.addRow(hbox(None, btn("Отмена", slot=self.reject), btn("Сохранить", "green", self.save)))

    def save(self, *_):
        mailer.save_cfg({k: v.text() for k, v in self.f.items()})
        self.accept()


class UsersPage(QWidget):
    def __init__(self, user):
        super().__init__()
        self.user = user
        lay = page_layout(self, "Пользователи", "Доступно только сисадмину: роли, блокировка и настройка почты.")
        lay.addWidget(hbox(btn("Сменить роль", None, self.role), btn("Заблокировать / разблокировать", None, self.block),
                           btn("Удалить", "red", self.delete), None, btn("Настройки почты…", "blue", lambda *_: SmtpDialog(self).exec())))
        self.table = make_table(["Имя", "Почта", "Роль", "Статус", "Создан"])
        lay.addWidget(self.table, 1)

    def refresh(self):
        us = auth.list_users()
        fill(self.table, [[u["name"], u["email"], auth.ROLES[u["role"]],
                           ("Активен", 1, GREEN) if u["active"] else ("Заблокирован", 0, RED), fd(u["created"])] for u in us],
             [u["id"] for u in us])

    @guarded
    def role(self, *_):
        uid = selected_id(self.table)
        u = auth.get_user(uid)
        new = "admin" if u["role"] == "sysadmin" else "sysadmin"
        if uid == self.user["id"]:
            raise AppError("Нельзя менять роль самому себе.")
        if confirm(self, f"Сделать «{u['name']}»: {auth.ROLES[new]}?"):
            auth.set_role(self.user, uid, new)
            self.refresh()

    @guarded
    def block(self, *_):
        uid = selected_id(self.table)
        auth.set_active(self.user, uid, not auth.get_user(uid)["active"])
        self.refresh()

    @guarded
    def delete(self, *_):
        uid = selected_id(self.table)
        if confirm(self, "Удалить пользователя?"):
            auth.delete_user(self.user, uid)
            self.refresh()


class ProfilePage(QWidget):
    logout = Signal()
    updated = Signal(dict)

    def __init__(self, user):
        super().__init__()
        self.user = user
        lay = page_layout(self, "Личный профиль")
        row = QHBoxLayout()
        lay.addLayout(row)
        c1, c2 = card(), card()
        f1, f2 = QFormLayout(c1), QFormLayout(c2)
        for f in (f1, f2):
            f.setContentsMargins(18, 16, 18, 16)
        self.name, self.email = QLineEdit("Админ" if user["role"] == "admin" else user["name"]), QLineEdit(user["email"])
        self.name.setEnabled(user["role"] != "admin")           # у администратора имени нет: везде «Админ»
        f1.addRow(label("Данные", "h2"))
        f1.addRow("Имя", self.name)
        f1.addRow("Почта", self.email)
        f1.addRow("Роль", label(auth.ROLES[user["role"]]))
        f1.addRow(btn("Редактировать профиль / Сохранить", "blue", self.save))
        self.old, self.new, self.new2 = QLineEdit(), QLineEdit(), QLineEdit()
        for e in (self.old, self.new, self.new2):
            e.setEchoMode(QLineEdit.Password)
        f2.addRow(label("Смена пароля", "h2"))
        f2.addRow("Старый пароль", self.old)
        f2.addRow("Новый пароль", self.new)
        f2.addRow("Повторите", self.new2)
        f2.addRow(btn("Сменить пароль", "green", self.change))
        row.addWidget(c1)
        row.addWidget(c2)
        lay.addWidget(hbox(btn("Выйти из аккаунта", "red", lambda *_: self.logout.emit()), None))
        lay.addStretch()

    @guarded
    def save(self, *_):
        self.user = auth.update_profile(self.user["id"], self.name.text(), self.email.text())
        self.updated.emit(self.user)
        info(self, "Профиль сохранён.")

    @guarded
    def change(self, *_):
        auth.change_password(self.user["id"], self.old.text(), self.new.text(), self.new2.text())
        for e in (self.old, self.new, self.new2):
            e.clear()
        info(self, "Пароль изменён.")

    def refresh(self):
        pass
