"""Подбор абонемента клиенту: цель, бюджет, пожелания своими словами, регалии тренеров, Gemini."""
from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QLabel, QProgressBar, QScrollArea, QSpinBox,
                               QTextEdit, QVBoxLayout, QWidget)

from .. import match, services as sv
from ..util import AppError, money
from . import theme
from .clients_ui import SellDialog
from .common import GREEN, Avatar, btn, card, error, guarded, label, page_layout, pill


class Job(QThread):
    """Выполняет сетевой запрос в отдельном потоке, чтобы окно не зависало."""
    done = Signal(object, str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)          # поток принадлежит окну и корректно удаляется вместе с ним
        self.fn = fn
        self.finished.connect(self.deleteLater)

    def run(self):
        try:
            self.done.emit(self.fn(), "")
        except AppError as e:
            self.done.emit(None, str(e))
        except Exception as e:                      # noqa: BLE001 — любая сбойная сеть не должна ронять программу
            self.done.emit(None, f"Неожиданная ошибка: {e}")


class MatchPage(QWidget):
    def __init__(self, user):
        super().__init__()
        self.user, self.job, self.last = user, None, None
        lay = page_layout(self, "Подбор абонемента клиенту")
        body = QHBoxLayout()
        lay.addLayout(body, 1)
        form_card = card()
        fl = QVBoxLayout(form_card)
        fl.setContentsMargins(16, 14, 16, 14)
        fl.addWidget(label("Клиент и цель", "h2"))
        f = QFormLayout()
        self.client = QComboBox()
        self.client.setEditable(True)
        self.client.setInsertPolicy(QComboBox.NoInsert)
        self.client.completer().setFilterMode(Qt.MatchContains)
        self.client.completer().setCaseSensitivity(Qt.CaseInsensitive)
        self.goal = QComboBox()
        self.goal.addItems(list(match.GOALS))
        self.budget = QSpinBox()
        self.budget.setRange(0, 1_000_000)
        self.budget.setSingleStep(1000)
        self.budget.setValue(50000)
        self.budget.setSuffix(" тг.")
        self.freq = QComboBox()
        for t, v in (("1–2 раза в неделю", 2), ("3 раза в неделю", 3), ("4–5 раз в неделю", 5)):
            self.freq.addItem(t, v)
        self.freq.setCurrentIndex(1)
        self.window = QComboBox()
        self.window.addItems(list(match.WINDOWS))
        for cap, w in (("Клиент", self.client), ("Цель", self.goal), ("Бюджет", self.budget), ("Частота", self.freq),
                       ("Время", self.window)):
            f.addRow(cap, w)
        fl.addLayout(f)
        fl.addWidget(label("Пожелания клиента (своими словами)", "muted"))
        self.wishes = QTextEdit()
        self.wishes.setPlaceholderText("Например: хочу тренера-женщину, спокойный темп, болит поясница, сидячая работа")
        self.wishes.setFixedHeight(96)
        fl.addWidget(self.wishes)
        fl.addWidget(label("Не пишите ФИО и телефон: текст пожеланий может уйти в Gemini.", "muted", wrap=True))
        self.use_ai = QCheckBox("Использовать ИИ (Gemini)")
        fl.addWidget(self.use_ai)
        self.ai_state = label("", "muted", wrap=True)
        fl.addWidget(self.ai_state)
        self.go_btn = btn("✨ Подобрать", "primary", self.go)
        fl.addWidget(self.go_btn)
        fl.addStretch()
        body.addWidget(form_card, 4)
        right = QVBoxLayout()
        body.addLayout(right, 6)
        self.banner = label("", "muted", wrap=True)
        right.addWidget(self.banner)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.holder = QWidget()
        self.holder.setObjectName("holder")
        self.holder.setStyleSheet("#holder{background:transparent;}")
        self.rl = QVBoxLayout(self.holder)
        self.rl.setSpacing(10)
        self.area.setWidget(self.holder)
        right.addWidget(self.area, 1)
        self.rl.addWidget(label("Заполните форму и нажмите «Подобрать». Система учтёт цель, бюджет, график тренеров, "
                                "их регалии и пожелания клиента.", "muted", wrap=True))
        self.rl.addStretch()

    def refresh(self):
        cur = self.client.currentData()
        self.client.clear()
        self.client.addItem("— без привязки к клиенту —", None)
        for c in sv.search_clients():
            self.client.addItem(f"{c['fio']} (№{c['id']})", c["id"])
        self.client.setCurrentIndex(max(0, self.client.findData(cur)))
        cfg = match.ai_settings()
        ready = cfg["enabled"] and bool(cfg["key"])
        self.use_ai.setEnabled(ready)
        self.use_ai.setChecked(ready)
        self.ai_state.setText(f"● Gemini включён · модель {cfg['model']}" if ready else
                              "● Gemini выключен — работает встроенный расчёт без интернета. Включает сисадмин: Настройки → ИИ.")
        self.ai_state.setStyleSheet(f"color:{GREEN if ready else '#6b8280'};font-weight:600;")

    def request(self):
        return dict(goal=self.goal.currentText(), budget=self.budget.value(), freq=self.freq.currentData(),
                    window=self.window.currentText(), wishes=self.wishes.toPlainText())

    @guarded
    def go(self, *_):
        ctx = match.prepare(self.request(), self.use_ai.isChecked())
        if not ctx["use_ai"]:
            return self.show_result(match.finish(ctx))
        self.go_btn.setEnabled(False)
        self.go_btn.setText("ИИ думает…")
        self.job = Job(lambda: match.run_ai(ctx), self)
        self.job.done.connect(lambda text, err: self.after_ai(ctx, text, err))
        self.job.start()

    def after_ai(self, ctx, text, err):
        self.job = None
        self.go_btn.setEnabled(True)
        self.go_btn.setText("✨ Подобрать")
        self.show_result(match.finish(ctx, text, err or None))

    def show_result(self, res):
        self.last = res
        if res["results"]:
            top = res["results"][0]
            sv.log(self.user, "Подбор", f"{self.goal.currentText()} · бюджет {self.budget.value()} → "
                   f"{top['plan']['name']} ({top['score']}/100)")
        while self.rl.count():
            w = self.rl.takeAt(0).widget()
            if w:
                w.deleteLater()
        src = "Подбор выполнил Gemini" if res["source"] == "gemini" else "Подбор выполнен встроенным расчётом (метод SAW + TOPSIS)"
        self.banner.setText(src + (f". {res['summary']}" if res["summary"] else "") + (f"\n⚠ {res['note']}" if res["note"] else ""))
        for i, r in enumerate(res["results"], 1):
            self.rl.addWidget(self._card(i, r))
        self.rl.addWidget(label("Подсказка для администратора: решение остаётся за клиентом.", "muted"))
        self.rl.addStretch()

    def _card(self, i, r):
        c = card()
        h = QHBoxLayout(c)
        h.setContentsMargins(14, 12, 14, 12)
        t, p = r["trainer"], r["plan"]
        h.addWidget(Avatar(58).set(sv.get_photo("trainer", t["id"]) if t else None, t["fio"] if t else "— —"), 0, Qt.AlignTop)
        v = QVBoxLayout()
        top = QHBoxLayout()
        top.addWidget(label(f"#{i}  {p['name']}", "h2"))
        if i == 1:
            top.addWidget(pill("ЛУЧШИЙ ВАРИАНТ", GREEN))
        top.addStretch()
        top.addWidget(label(money(p["price"]), "h2"))
        v.addLayout(top)
        v.addWidget(label(f"Тренер: {t['fio']} · стаж {t['experience']} лет" if t else "Без тренера", "muted"))
        pb = QProgressBar()
        pb.setValue(r["score"])
        v.addWidget(pb)
        v.addWidget(label(f"Совпадение {r['score']}%", "muted"))
        v.addWidget(label("Как посчитано (оценки по критериям): " + " · ".join(f"{k} {round(x * 100)}%" for k, x in r["crit"].items()),
                          "muted", wrap=True))
        for x in r["reasons"]:
            v.addWidget(self._line(f"✓ {x}", GREEN))
        for x in r["warnings"]:
            v.addWidget(self._line(f"⚠ {x}", "#d97706"))
        row = QHBoxLayout()
        sell_btn = btn("Оформить этот вариант", "green", lambda *_, r=r: self.sell(r))
        sell_btn.setMinimumHeight(theme.s(34))
        row.addWidget(sell_btn)
        row.addStretch()
        v.addLayout(row)
        h.addLayout(v, 1)
        return c

    @staticmethod
    def _line(text, color):
        l = QLabel(text)
        l.setWordWrap(True)
        l.setStyleSheet(f"color:{color};")
        return l

    def sell(self, r):
        cid = self.client.currentData()
        if cid is None:
            return error(self, "Сначала выберите клиента в поле «Клиент».")
        if SellDialog(self, self.user, cid, r["plan"]["id"], r["trainer"]["id"] if r["trainer"] else None).exec():
            from .common import info
            info(self, "Абонемент оформлен.")
