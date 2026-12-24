"""ИИ-прогноз загрузки: статистическая модель + комментарий и поправка от Gemini."""
from datetime import timedelta

from PySide6.QtCore import Qt
from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QScrollArea, QTextEdit, QVBoxLayout, QWidget

from .. import db, ai, export, forecast_ai, match
from ..util import AppError, WD_SHORT, fd, today
from . import theme
from .common import BLUE, GREEN, KPI, BarChart, DateNav, btn, card, confirm, guarded, hbox, label, page_layout
from .match_ui import Job


class AiPage(QWidget):
    def __init__(self, user):
        super().__init__()
        self.user = user
        self.f = self.mape = self.job = None
        lay = page_layout(self, "ИИ-прогноз загрузки", "Модель по истории посещений предсказывает, сколько входов ожидается в выбранный день.")
        self.nav = DateNav(today() + timedelta(days=1))
        self.nav.changed.connect(self.refresh)
        lay.addWidget(hbox(self.nav, None, btn("📤 Экспорт прогноза…", "blue", self.export)))
        kp = QHBoxLayout()
        self.k_total, self.k_gem = KPI("Входы · прогноз", "—", BLUE), KPI("С учётом условий · Gemini", "—", GREEN)
        self.k_peak, self.k_acc = KPI("Пик загрузки", "—", GREEN), KPI("Средняя ошибка модели", "—")
        for k in (self.k_total, self.k_gem, self.k_peak, self.k_acc):
            kp.addWidget(k)
        lay.addLayout(kp)
        row = QHBoxLayout()
        lay.addLayout(row, 1)
        c1 = card()
        l1 = QVBoxLayout(c1)
        l1.setContentsMargins(14, 12, 14, 12)
        l1.addWidget(label("Прогноз по часам (линия — типичный разброс)", "h2"))
        self.chart = BarChart(210)
        l1.addWidget(self.chart)
        l1.addWidget(label("Прогноз на 7 дней, всего входов в день", "h2"))
        self.week = BarChart(150)
        l1.addWidget(self.week)
        row.addWidget(c1, 6)
        c2 = card()
        l2 = QVBoxLayout(c2)
        l2.setContentsMargins(16, 12, 16, 12)
        l2.addWidget(label("Особые условия дня (для Gemini)", "h2"))
        self.cond = QTextEdit()
        self.cond.setFixedHeight(64)
        self.cond.setPlaceholderText("Например: акция −20% на абонементы, жара +30°C, праздник, ремонт зала")
        l2.addWidget(self.cond)
        self.ask_btn = btn("✨ Спросить Gemini", "primary", self.ask)
        self.state = QLabel()
        l2.addWidget(hbox(self.ask_btn, self.state, None))
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setWidget(self.text)
        l2.addWidget(sc, 1)
        row.addWidget(c2, 5)

    def _state(self):
        cfg = match.ai_settings()
        on = cfg["enabled"] and bool(cfg["key"])
        self.state.setText("● Gemini включён" if on else "● Gemini выключен")
        self.state.setStyleSheet(f"color:{GREEN if on else '#6b8280'};font-weight:600;")

    @guarded
    def refresh(self, *_):
        self._state()
        self.k_gem.set("—")
        self.gem_html = ""
        counts = ai.daily_counts()
        day = self.nav.date()
        try:
            f = ai.forecast(counts, day)
        except AppError as e:
            self.f = None
            for k in (self.k_total, self.k_peak, self.k_acc):
                k.set("—")
            self.week.set_data([], [])
            self.chart.set_data([], [])
            self.text.setText(str(e))
            return
        self.f = f
        hrs = list(ai.HOURS)
        self.chart.set_data([str(h) for h in hrs], [f["hours"][h][0] for h in hrs],
                            [f["hours"][h][1] for h in hrs], [f["hours"][h][2] for h in hrs], [hrs.index(h) for h in f["peak"][:1]])
        days = [today() + timedelta(days=i) for i in range(7)]
        try:
            tot = [ai.forecast(counts, d)["total"] for d in days]
        except AppError:
            # Один отсутствующий день не должен скрывать успешный прогноз.
            days, tot = [day], [f["total"]]
        self.week.set_data([WD_SHORT[d.weekday()] for d in days], tot, highlight=[days.index(day)] if day in days else ())
        self.mape = ai.backtest(counts)
        self.k_total.set(f"{f['total']:.0f}")
        self.k_peak.set(f"{f['peak'][0]}:00")
        self.k_acc.set(f"{self.mape:.1f}%" if self.mape is not None else "—")
        db.log(self.user, "Прогноз", f"{fd(day)} · {f['total']:.0f} входов · пик {f['peak'][0]}:00")
        self.render()

    def render(self, gem_html=""):
        f, mape = self.f, self.mape
        li = lambda items: "".join(f"<li>{x}</li>" for x in items)
        self.text.setText(
            gem_html
            + f"<h3>Рекомендации модели</h3><ul>{li(f['advice'])}</ul>"
            f"<h3>Почему такой прогноз</h3><ul>{li(f['explain'])}</ul>"
            f"<h3>Ограничения модели</h3><ul>{li(ai.LIMITS)}</ul>"
            + (f"<p><i>Проверка на прошлых 14 днях: прогноз суммарной загрузки ошибался в среднем на {mape:.0f}%.</i></p>"
               if mape is not None else ""))

    @guarded
    def export(self, *_):
        """Сохраняет прогноз по часам (ожидаемое число людей и разброс) в CSV / HTML."""
        if not self.f:
            raise AppError("Сначала выберите день с историей посещений.")
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить прогноз", f"forecast_{self.f['day']:%Y-%m-%d}.csv",
                                              "Excel / CSV (*.csv);;HTML для печати (*.html)")
        if path:
            rows = [[f"{h}:00", round(v[0], 1), round(v[1], 1), round(v[2], 1)] for h, v in sorted(self.f["hours"].items())]
            export.export_any(path, f"Прогноз загрузки на {fd(self.f['day'])}",
                              [("Прогноз по часам", ["Час", "Ожидается", "Минимум", "Максимум"], rows),
                               ("Рекомендации", ["Совет"], [[a] for a in self.f["advice"]])])
            if confirm(self, f"Прогноз сохранён:\n{path}\n\nОткрыть файл?"):
                QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    @guarded
    def ask(self, *_):
        if not self.f:
            raise AppError("Сначала выберите день с историей посещений.")
        ctx = forecast_ai.prepare(self.f, self.mape, self.cond.toPlainText())
        if not ctx["use_ai"]:
            return self.show_result(ctx, forecast_ai.finish(ctx))
        self.nav.setEnabled(False)
        self.ask_btn.setEnabled(False)
        self.ask_btn.setText("Gemini думает…")
        self.job = Job(lambda: forecast_ai.run_ai(ctx), self)
        self.job.done.connect(lambda text, err: self.show_result(ctx, forecast_ai.finish(ctx, text, err or None)))
        self.job.start()

    def show_result(self, ctx, res):
        self.job = None
        self.nav.setEnabled(True)
        self.ask_btn.setEnabled(True)
        self.ask_btn.setText("✨ Спросить Gemini")
        if not self.f or self.f["day"] != ctx["forecast"]["day"]:
            return
        if res["source"] != "gemini":
            self.k_gem.set("—")
            return self.render(f"<p style='color:#d97706'>⚠ {res['note']}</p>")
        total = self.f["total"] * res["factor"]
        self.k_gem.set(f"{total:.0f}")
        li = lambda items: "".join(f"<li>{x}</li>" for x in items)
        pct = (res["factor"] - 1) * 100
        html = (f"<h3>Комментарий Gemini</h3><p><b>Ожидается около {total:.0f} человек ({pct:+.0f}% к модели).</b> "
                f"{res['summary']}</p>" + (f"<ul>{li(['✓ ' + a for a in res['advice']])}</ul>" if res["advice"] else "")
                + (f"<ul>{li(['⚠ ' + r for r in res['risks']])}</ul>" if res["risks"] else "")
                + f"<p style='color:{theme.P['mu']}'>Поправка Gemini ограничена ±30%; числа по часам считает модель. "
                  "В Gemini уходят только агрегаты загрузки.</p>")
        self.render(html)
