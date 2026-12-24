"""«Отчёты» за день: посещения, продажи, бар, заморозки, штрафы, расходы, загрузка по часам, касса и смена.

ПРТ убран: его итоги теперь в плашках вверху страницы. Экспорт, письмо на почту и закрытие смены — здесь же.
"""
import os
import tempfile

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QInputDialog, QLineEdit, QSpinBox,
                               QTabWidget, QVBoxLayout, QWidget)

from .. import export, mailer, services as sv
from ..util import fd, money
from .common import (BLUE, GREEN, RED, BarChart, DateNav, KPI, PayBox, btn, confirm, fill, guarded, hbox, info, label,
                     make_table, page_layout)


class FineDialog(QDialog):
    """Штраф клиенту: причина, сумма и оплата (наличные / карта / смешанная)."""
    def __init__(self, parent, user):
        """Строит окно штрафа."""
        super().__init__(parent)
        self.user = user
        self.setWindowTitle("Штраф")
        self.setMinimumWidth(460)
        form = QFormLayout(self)
        self.client = QComboBox()
        self.client.setEditable(True)
        self.client.addItem("— без клиента —", None)
        for c in sv.search_clients():
            self.client.addItem(f"{c['fio']} (№{c['id']})", c["id"])
        self.reason = QComboBox()
        self.reason.setEditable(True)
        self.reason.addItems(["Потеря ключа от шкафчика", "Потеря полотенца", "Порча инвентаря", "Нарушение правил клуба"])
        self.amount = QSpinBox()
        self.amount.setRange(0, 1_000_000)
        self.amount.setSingleStep(500)
        self.amount.setSuffix(" тг.")
        self.pay = PayBox()
        self.amount.valueChanged.connect(lambda v: self.pay.set_total(v))
        for cap, w in (("Клиент", self.client), ("Причина", self.reason), ("Сумма", self.amount), ("Оплата", self.pay)):
            form.addRow(cap, w)
        form.addRow(hbox(None, btn("Отмена", slot=self.reject), btn("Принять штраф", "red", self.save)))

    @guarded
    def save(self, *_):
        """Проверяет и записывает штраф."""
        cash, card = self.pay.value()
        sv.add_fine(self.client.currentData(), self.reason.currentText(), self.amount.value(), cash, card, self.user)
        self.accept()


class ExpenseDialog(QDialog):
    """Расход клуба: категория, комментарий, сумма и чем оплачено."""
    def __init__(self, parent, user):
        """Строит окно расхода."""
        super().__init__(parent)
        self.user = user
        self.setWindowTitle("Расход")
        self.setMinimumWidth(420)
        form = QFormLayout(self)
        self.cat = QComboBox()
        self.cat.addItems(sv.EXPENSE_CATS)
        self.comment = QLineEdit()
        self.amount = QSpinBox()
        self.amount.setRange(0, 10_000_000)
        self.amount.setSingleStep(500)
        self.amount.setSuffix(" тг.")
        self.pay = QComboBox()
        self.pay.addItem("Наличные из кассы", "cash")
        self.pay.addItem("Карта / безналичные", "card")
        for cap, w in (("Категория", self.cat), ("Комментарий", self.comment), ("Сумма", self.amount), ("Оплата", self.pay)):
            form.addRow(cap, w)
        form.addRow(hbox(None, btn("Отмена", slot=self.reject), btn("Записать расход", "green", self.save)))

    @guarded
    def save(self, *_):
        """Проверяет и записывает расход."""
        sv.add_expense(self.cat.currentText(), self.comment.text(), self.amount.value(), self.pay.currentData(), self.user)
        self.accept()


class ReportPage(QWidget):
    """Страница отчётов за выбранный день."""
    def __init__(self, user):
        """Строит плашки итогов и вкладки отчётов."""
        super().__init__()
        self.user, self.rep = user, None
        lay = page_layout(self, "Отчёты")
        self.nav = DateNav()
        self.nav.changed.connect(self.refresh)
        lay.addWidget(hbox(self.nav, None, btn("📤 Экспорт…", "blue", self.export), btn("✉ На почту", "blue", self.send),
                           btn("Сверить и закрыть смену", "green", lambda: self.tabs.setCurrentIndex(7))))
        kp = QHBoxLayout()
        self.k = [KPI("Оборот", "0", BLUE), KPI("Абонементы", "0"), KPI("Бар", "0"), KPI("Заморозки", "0", "#d97706"),
                  KPI("Штрафы", "0", RED), KPI("Расходы", "0", RED), KPI("Наличные", "0", GREEN), KPI("Безналичные", "0")]
        for k in self.k:
            kp.addWidget(k)
        lay.addLayout(kp)
        self.tabs = QTabWidget()
        self.t_vis = make_table(["Клиент", "Телефон", "Вход", "Выход", "Длительность", "Шкафчик", "Админ"])
        self.t_ms = make_table(["Время", "Клиент", "Абонемент", "Тренер", "Сумма", "Оплата", "Админ"])
        self.t_bar = make_table(["Время", "Товар", "Кол-во", "Сумма", "Оплата", "Админ"])
        self.t_frz = make_table(["Время", "Клиент", "Абонемент", "Платных дней", "Сумма", "Оплата", "Админ"])
        self.t_fine = make_table(["Время", "Клиент", "Причина", "Сумма", "Оплата", "Админ"])
        self.t_exp = make_table(["Время", "Категория", "Комментарий", "Сумма", "Оплата", "Админ"])
        self.chart = BarChart()
        for w, name in ((self.t_vis, "История посещения клиентов"), (self.t_ms, "Продажи абонементов"), (self.t_bar, "Бар"),
                        (self.t_frz, "Платные заморозки"), (self._with_add(self.t_fine, "＋ Штраф", "red", self.add_fine), "Штрафы"),
                        (self._with_add(self.t_exp, "＋ Расход", "green", self.add_expense), "Расходы"),
                        (self.chart, "Посещения по времени"), (self._cash_tab(), "Касса и смена")):
            self.tabs.addTab(w, name)
        lay.addWidget(self.tabs, 1)

    @staticmethod
    def _with_add(table, text, kind, slot):
        """Вкладка с таблицей и кнопкой добавления."""
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(hbox(btn(text, kind, slot), None))
        v.addWidget(table)
        return w

    def _cash_tab(self):
        """Вкладка «Касса и смена»."""
        w = QWidget()
        v = QVBoxLayout(w)
        self.cash_info = label("", wrap=True)
        v.addWidget(self.cash_info)
        form = QFormLayout()
        self.counted = QSpinBox()
        self.counted.setRange(0, 100_000_000)
        self.counted.setSingleStep(500)
        self.counted.setSuffix(" тг.")
        self.shift_comment = QLineEdit()
        form.addRow("Посчитано наличных в кассе", self.counted)
        form.addRow("Комментарий", self.shift_comment)
        v.addLayout(form)
        v.addWidget(hbox(btn("🔒 Закрыть смену", "green", self.close_shift), None))
        self.t_shift = make_table(["Закрыта", "Кем", "Ожидалось", "Посчитано", "Разница", "Комментарий"])
        v.addWidget(label("Закрытые смены за этот день", "h2"))
        v.addWidget(self.t_shift)
        return w

    def refresh(self, *_):
        """Загружает отчёт за выбранную дату и заполняет все вкладки."""
        self.rep = sv.day_report(self.nav.date())
        r = self.rep
        for k, v in zip(self.k, (r["turnover"], r["sum_m"], r["sum_b"], r["sum_f"], r["sum_fn"], r["sum_e"], r["cash"], r["card"])):
            k.set(money(-v if k is self.k[5] else v))
        tabs = {t[0]: t[2] for t in sv.report_tables(r)}
        fill(self.t_vis, [[a,b,c,d,e,locker,user] for a,b,locker,c,d,e,user in tabs["История посещений"]])
        fill(self.t_ms, tabs["Продажи абонементов"])
        fill(self.t_bar, tabs["Продажи бара"])
        fill(self.t_frz, tabs["Платные заморозки"])
        fill(self.t_fine, tabs["Штрафы"])
        fill(self.t_exp, tabs["Расходы"])
        fill(self.t_shift, tabs["Касса и смена"])
        hrs = range(6, 23)
        top = max(r["hours"])
        self.chart.set_data([str(h) for h in hrs], [r["hours"][h] for h in hrs],
                            highlight=[i for i, h in enumerate(hrs) if r["hours"][h] == top > 0])
        self.cash_info.setText(f"Наличные за день: <b>{money(r['cash'])}</b> − расходы наличными: <b>{money(r['exp_cash'])}</b> = "
                               f"в кассе должно быть <b>{money(r['cash_net'])}</b>")
        self.counted.setValue(max(0, r["cash_net"]))

    def add_fine(self, *_):
        """Открывает окно нового штрафа."""
        if FineDialog(self, self.user).exec():
            self.refresh()

    def add_expense(self, *_):
        """Открывает окно нового расхода."""
        if ExpenseDialog(self, self.user).exec():
            self.refresh()

    @guarded
    def close_shift(self, *_):
        """Сверяет посчитанные наличные с ожидаемыми и закрывает смену."""
        expected = self.rep["cash_net"]
        diff = self.counted.value() - expected
        text = "Касса сходится." if diff == 0 else f"{'Излишек' if diff > 0 else 'Недостача'}: {money(abs(diff))}."
        if confirm(self, f"Закрыть смену за {fd(self.rep['day'])}?\n\nОжидалось: {money(expected)}\nПосчитано: "
                         f"{money(self.counted.value())}\n{text}"):
            sv.close_shift(self.rep["day"], self.counted.value(), self.shift_comment.text(), self.user)
            self.shift_comment.clear()
            self.refresh()

    @guarded
    def export(self, *_):
        """Сохраняет отчёт дня в CSV или HTML и предлагает открыть файл."""
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить отчёт", f"fitcore_{self.rep['day']:%Y-%m-%d}.csv",
                                              "Excel / CSV (*.csv);;HTML для печати (*.html)")
        if path:
            export.export_any(path, f"Отчёт FitCore за {fd(self.rep['day'])}", sv.report_tables(self.rep))
            if confirm(self, f"Отчёт сохранён:\n{path}\n\nОткрыть файл?"):
                QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    @guarded
    def send(self, *_):
        """Отправляет отчёт на почту."""
        to, ok = QInputDialog.getText(self, "Отправить отчёт", "Адрес получателя:", text=self.user["email"])
        if not ok:
            return
        mailer.check_email(to)
        tmp = os.path.join(tempfile.mkdtemp(), f"fitcore_{self.rep['day']:%Y-%m-%d}.html")
        export.export_html(tmp, f"Отчёт FitCore за {fd(self.rep['day'])}", sv.report_tables(self.rep))
        kind, where = mailer.send(to, f"FitCore: отчёт за {fd(self.rep['day'])}", sv.report_text(self.rep), [tmp])
        sv.log(self.user, "Отправка отчёта", f"{to}, {fd(self.rep['day'])}")
        info(self, "Отчёт отправлен на " + to + "." if kind == "smtp" else
             f"SMTP не настроен (демо-режим): письмо сохранено в файл\n{where}\n\nНастроить почту может сисадмин в разделе «Пользователи».")
