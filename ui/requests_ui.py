"""Запросы админов на изменение/удаление абонементов. Сисадмин одобряет или отклоняет, админ видит свои ответы."""
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from .. import services as sv
from ..util import fd, ftime
from . import theme
from .common import GREEN, RED, btn, card, confirm, fill, guarded, hbox, label, make_table, page_layout

ST_RU = {"new": ("Новый", "#d97706"), "approved": ("Одобрен", GREEN), "rejected": ("Отклонён", RED)}
KIND_RU = {"edit": "Изменение", "delete": "Удаление"}


class RequestsPage(QWidget):
    def __init__(self, user):
        super().__init__()
        self.user, self.data = user, {}
        sysadmin = user["role"] == "sysadmin"
        lay = page_layout(self, "Запросы от админов" if sysadmin else "Мои запросы",
                          "Одобрите или отклоните заявки на изменение и удаление абонементов." if sysadmin else
                          "Здесь видно, что решил сисадмин по вашим заявкам.")
        self.filter = QComboBox()
        self.filter.addItem("Только новые" if sysadmin else "Все", "new" if sysadmin else "")
        self.filter.addItem("Все", "") if sysadmin else None
        self.filter.currentIndexChanged.connect(self.refresh)
        lay.addWidget(hbox(self.filter, None))
        body = QHBoxLayout()
        lay.addLayout(body, 1)
        lc = card()
        ll = QVBoxLayout(lc)
        ll.setContentsMargins(12, 10, 12, 10)
        self.table = make_table(["Дата", "Админ", "Клиент", "Запрос", "Статус"])
        self.table.itemSelectionChanged.connect(self.show_detail)
        ll.addWidget(self.table)
        body.addWidget(lc, 6)
        rc = card()
        rl = QVBoxLayout(rc)
        rl.setContentsMargins(16, 12, 16, 12)
        self.title = label("Выберите запрос в списке", "h2", wrap=True)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setOpenExternalLinks(False)
        rl.addWidget(self.title)
        rl.addWidget(self.text)
        self.comment = QLineEdit()
        self.comment.setPlaceholderText("Комментарий сисадмина (необязательно)")
        self.btn_no = btn("Отклонить", "danger", self.reject)
        self.btn_ok = btn("Одобрить и применить", "primary", self.approve)
        self.actions = hbox(self.btn_no, None, self.btn_ok)
        rl.addWidget(self.comment)
        rl.addWidget(self.actions)
        rl.addStretch()
        body.addWidget(rc, 5)
        for w in (self.comment, self.actions):
            w.setVisible(False)

    def refresh(self):
        rows = sv.list_requests(self.user, self.filter.currentData() or "")
        self.data = {r["id"]: r for r in rows}
        fill(self.table, [[(fd(r["created"]) + " " + ftime(r["created"]), r["created"]), r["requested_by"], r["fio"],
                           KIND_RU[r["kind"]], (ST_RU[r["status"]][0], r["status"], ST_RU[r["status"]][1])] for r in rows],
             [r["id"] for r in rows])
        self.show_detail()

    def show_detail(self, *_):
        sel = self.table.selectionModel().selectedRows() if self.table.rowCount() else []
        if not sel:
            self.title.setText("Выберите запрос в списке")
            self.text.setText("")
            for w in (self.comment, self.actions):
                w.setVisible(False)
            return
        r = self.data[self.table.item(sel[0].row(), 0).data(256 + 1)]
        self.cur = r
        mu = theme.P["mu"]
        lines = "".join(f"<br>• <b>{a}</b>: {b} → <b>{c}</b>" for a, b, c in sv.request_lines(r))
        res = ""
        if r["status"] != "new":
            res = (f"<br><br><span style='color:{mu}'>Решение:</span> {ST_RU[r['status']][0]}, {r['resolved_by']}, "
                   f"{fd(r['resolved_at'])}" + (f"<br>Комментарий: {r['comment']}" if r["comment"] else ""))
        self.title.setText(f"{KIND_RU[r['kind']]} абонемента · {r['fio']}")
        self.text.setText(f"<span style='color:{mu}'>Запросил:</span> {r['requested_by']}<br>"
                          f"<span style='color:{mu}'>Причина:</span> {r['reason']}<br><br><b>Было → Станет</b>{lines}{res}")
        can = self.user["role"] == "sysadmin" and r["status"] == "new"
        self.comment.setVisible(can)
        self.actions.setVisible(can)

    @guarded
    def approve(self, *_):
        r = self.cur
        if confirm(self, "Применить запрос к абонементу?" if r["kind"] == "edit" else "Удалить абонемент по запросу?"):
            sv.approve_request(r["id"], self.user, self.comment.text())
            self.comment.clear()
            self.refresh()

    @guarded
    def reject(self, *_):
        sv.reject_request(self.cur["id"], self.user, self.comment.text())
        self.comment.clear()
        self.refresh()
