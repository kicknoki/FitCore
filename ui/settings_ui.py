"""Настройки: внешний вид (у каждого пользователя свои), Gemini и подключение к MS SQL Server (сисадмин)."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QRadioButton,
                               QSlider, QSpinBox, QTabWidget, QVBoxLayout, QWidget)

from .. import db, match, services as sv
from ..util import AppError, ts, fd, ftime, money
from . import theme
from .common import btn, confirm, fill, guarded, hbox, info, label, make_table, page_layout, selected_id
from .match_ui import Job


class ConnectionDialog(QDialog):
    """Подключение к Microsoft SQL Server. Открывается при первом запуске и из «Настроек»."""
    def __init__(self, parent=None, problem=""):
        super().__init__(parent)
        self.setWindowTitle("Подключение к SQL Server")
        self.setMinimumWidth(520)
        cfg = db.get_cfg()
        lay = QVBoxLayout(self)
        if problem:
            e = label(problem, "err", wrap=True)
            lay.addWidget(e)
        form = QFormLayout()
        self.server, self.database = QLineEdit(cfg["server"]), QLineEdit(cfg["database"])
        self.server.setPlaceholderText(r"например .\SQLEXPRESS или 192.168.1.10,1433")
        self.driver = QComboBox()
        self.driver.setEditable(True)
        self.driver.addItems(db.list_drivers() or [cfg["driver"]])
        self.driver.setCurrentText(cfg["driver"])
        self.win = QRadioButton("Вход через Windows (рекомендуется для SQL Server Express)")
        self.sql = QRadioButton("Логин и пароль SQL Server")
        (self.win if cfg["trusted"] else self.sql).setChecked(True)
        self.user, self.pw = QLineEdit(cfg["user"]), QLineEdit(cfg["password"])
        self.pw.setEchoMode(QLineEdit.Password)
        self.cert = QCheckBox("Доверять сертификату сервера (для локального сервера)")
        self.cert.setChecked(cfg.get("trust_cert", True))
        for cap, w in (("Сервер", self.server), ("База данных", self.database), ("Драйвер ODBC", self.driver),
                       ("", self.win), ("", self.sql), ("Логин", self.user), ("Пароль", self.pw), ("", self.cert)):
            form.addRow(cap, w)
        lay.addLayout(form)
        self.status = label("Если базы FitCore на сервере ещё нет, она будет создана автоматически.", "muted", wrap=True)
        lay.addWidget(self.status)
        lay.addWidget(hbox(btn("Проверить подключение", None, self.check), None, btn("Отмена", slot=self.reject),
                           btn("Сохранить и подключиться", "green", self.save)))
        for w in (self.user, self.pw):
            w.setEnabled(self.sql.isChecked())
        self.sql.toggled.connect(lambda on: [w.setEnabled(on) for w in (self.user, self.pw)])

    def cfg(self):
        return dict(server=self.server.text().strip(), database=self.database.text().strip() or "FitCore",
                    user=self.user.text(), password=self.pw.text(), trusted=self.win.isChecked(),
                    driver=self.driver.currentText().strip(), trust_cert=self.cert.isChecked())

    @guarded
    def check(self, *_):
        v = db.test_connection(self.cfg())
        self.status.setText(f"✓ Подключение успешно. {v}")

    @guarded
    def save(self, *_):
        cfg = self.cfg()
        if not cfg["server"]:
            raise AppError("Укажите сервер, например .\\SQLEXPRESS")
        db.test_connection(cfg)
        local = db.load_local()
        local["db"] = cfg
        db.save_local(local)
        self.accept()


class SettingsPage(QWidget):
    restyle = Signal()

    def __init__(self, user):
        super().__init__()
        self.user = user
        lay = page_layout(self, "Настройки")
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs, 1)
        self.tabs.addTab(self._appearance(), "Внешний вид")
        if user["role"] == "sysadmin":
            self.tabs.addTab(self._plans(), "Виды абонементов")
            self.tabs.addTab(self._ai(), "ИИ (Gemini)")
            self.tabs.addTab(self._db(), "База данных")

    def refresh(self):
        if self.user["role"] == "sysadmin":
            self.ai_refresh()
            self.plans_refresh()

    # ---- внешний вид ----
    def _appearance(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(18, 16, 18, 16)
        pr = theme.load_prefs(self.user)
        lay.addWidget(label("Тема", "h2"))
        self.radios = {}
        for key, text in (("day", "☀ День"), ("night", "🌙 Ночь"), ("auto", "⏰ Авто: ночь с 20:00 до 07:00")):
            r = QRadioButton(text)
            r.setChecked(pr["mode"] == key)
            self.radios[key] = r
            lay.addWidget(r)
        self.sliders = {}
        for key, cap, lo, hi, unit in (("brightness", "Яркость", 50, 120, "%"), ("scale", "Масштаб интерфейса", 80, 150, "%"),
                                       ("font", "Размер текста", 11, 20, " пт")):
            head = label(f"{cap}: {pr[key]}{unit}", "muted")
            s = QSlider(Qt.Horizontal)
            s.setRange(lo, hi)
            s.setValue(pr[key])
            s.valueChanged.connect(lambda v, h=head, c=cap, u=unit: h.setText(f"{c}: {v}{u}"))
            lay.addWidget(head)
            lay.addWidget(s)
            self.sliders[key] = s
        lay.addWidget(hbox(btn("Сбросить", None, self.reset), None, btn("Применить", "primary", self.apply)))
        lay.addWidget(label("Настройки сохраняются отдельно для каждого пользователя. Яркость меняет яркость самого "
                            "интерфейса, а не экрана.", "muted", wrap=True))
        lay.addStretch()
        return w

    def prefs(self):
        mode = next(k for k, r in self.radios.items() if r.isChecked())
        return dict(mode=mode, **{k: s.value() for k, s in self.sliders.items()})

    def apply(self, *_):
        theme.save_prefs(self.user, self.prefs())
        self.restyle.emit()

    def reset(self, *_):
        self.radios["day"].setChecked(True)
        for k, v in (("brightness", 100), ("scale", 100), ("font", 13)):
            self.sliders[k].setValue(v)

    # ---- виды абонементов ----
    def _plans(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.addWidget(label("Виды абонементов, бесплатные заморозки и переоформления", "h2"))
        self.plans_table = make_table(["Вид", "Цена", "Дней", "С тренером", "Беспл. заморозка, дн", "Беспл. переоформлений",
                                       "Платная заморозка", "Платное переоформление"])
        lay.addWidget(self.plans_table, 1)
        lay.addWidget(hbox(btn("Добавить", "green", self.plan_add), btn("Изменить", None, self.plan_edit),
                           btn("Удалить", "danger", self.plan_delete), None))
        lay.addWidget(label("Бесплатные дни заморозки и переоформления входят в цену абонемента. Сверх них заморозка и "
                            "переоформление платные: деньги принимаются в кассу при оформлении.", "muted", wrap=True))
        return w

    def plans_refresh(self):
        ps = sv.plans()
        fill(self.plans_table, [[p["name"], (money(p["price"]), p["price"]), p["days"], "да" if p["with_trainer"] else "нет",
                                 p["freeze_days"], p["free_reissues"], f"{money(p['freeze_price'])}/дн.",
                                 money(p["reissue_price"])] for p in ps], [p["id"] for p in ps])

    @guarded
    def plan_add(self, *_):
        if PlanDialog(self, self.user).exec():
            self.plans_refresh()

    @guarded
    def plan_edit(self, *_):
        if PlanDialog(self, self.user, sv.get_plan(selected_id(self.plans_table))).exec():
            self.plans_refresh()

    @guarded
    def plan_delete(self, *_):
        pid = selected_id(self.plans_table)
        if confirm(self, "Удалить этот вид абонемента?"):
            sv.delete_plan(pid, self.user)
            self.plans_refresh()

    # ---- Gemini ----
    def _ai(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(18, 16, 18, 16)
        cfg = match.ai_settings()
        self.ai_pill_row = QHBoxLayout()
        self.ai_pill = QLabel()
        self.ai_detail = label("", "muted")
        self.ai_pill_row.addWidget(self.ai_pill)
        self.ai_pill_row.addWidget(self.ai_detail, 1)
        lay.addLayout(self.ai_pill_row)
        self.ai_on = QCheckBox("Использовать Gemini при подборе абонемента и в прогнозе загрузки")
        self.ai_on.setChecked(cfg["enabled"])
        self.ai_key = QLineEdit(cfg["key"])
        self.ai_key.setEchoMode(QLineEdit.Password)
        self.ai_key.setPlaceholderText("Ключ API из Google AI Studio")
        show = QCheckBox("Показать ключ")
        show.toggled.connect(lambda on: self.ai_key.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
        self.ai_model = QLineEdit(cfg["model"])
        form = QFormLayout()
        form.addRow("", self.ai_on)
        form.addRow("Ключ API", self.ai_key)
        form.addRow("", show)
        form.addRow("Модель", self.ai_model)
        lay.addLayout(form)
        self.ai_status = label("", "muted", wrap=True)
        lay.addWidget(self.ai_status)
        lay.addWidget(hbox(btn("Проверить и сохранить", "primary", self.ai_test), btn("Сохранить без проверки", None, self.ai_save), None))
        lay.addWidget(label("Как получить ключ: откройте aistudio.google.com, войдите в Google-аккаунт и нажмите «Get API key». "
                            "Если при проверке ошибка 404, впишите точное название модели из AI Studio. "
                            "В Gemini уходят только цель, бюджет, пожелания, регалии тренеров и агрегаты загрузки: "
                            "ФИО и телефоны клиентов не отправляются. Без ключа или интернета работает встроенный расчёт. "
                            "Не показывайте ключ на скриншотах.", "muted", wrap=True))
        lay.addStretch()
        self.ai_refresh()
        return w

    def ai_refresh(self):
        """Плашка показывает то, что реально сохранено и действует, а не состояние галочки на экране."""
        cfg = match.ai_settings()
        on = cfg["enabled"] and bool(cfg["key"])
        self.ai_pill.setText("● Gemini ВКЛЮЧЁН" if on else "● Gemini ВЫКЛЮЧЕН")
        self.ai_pill.setStyleSheet(f"background:{'#16a34a' if on else '#6b8280'};color:white;border-radius:11px;"
                                   "padding:3px 12px;font-weight:600;")
        checked = db.get_setting("ai_checked")
        self.ai_detail.setText(f"модель {cfg['model']} · ключ " + ("сохранён" if cfg["key"] else "не указан")
                               + (f" · проверен {checked}" if checked else ""))

    def ai_save(self, *_):
        match.save_ai_settings(self.ai_on.isChecked(), self.ai_key.text(), self.ai_model.text())
        db.log(self.user, "Изменены настройки ИИ", "Gemini " + ("включён" if self.ai_on.isChecked() else "выключен"))
        self.ai_refresh()
        self.ai_status.setText("✓ Сохранено и действует сразу." if self.ai_on.isChecked() else "Сохранено. Gemini выключен.")

    def ai_test(self, *_):
        key, model = self.ai_key.text().strip(), self.ai_model.text().strip() or match.DEFAULT_MODEL
        self.ai_status.setText("Проверяю подключение…")
        self.job = Job(lambda: match.test_gemini(key, model), self)
        self.job.done.connect(self._ai_tested)
        self.job.start()

    def _ai_tested(self, ok, err):
        self.job = None
        if not ok:
            self.ai_status.setText(f"✗ {err}  Настройки не сохранены. Можно «Сохранить без проверки».")
            return
        stamp = ts()
        db.set_setting("ai_checked", f"{fd(stamp)} {ftime(stamp)}")
        self.ai_on.setChecked(True)
        self.ai_save()
        self.ai_status.setText("✓ Gemini отвечает. Ключ и модель сохранены, Gemini включён.")

    # ---- база данных ----
    def _db(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(18, 16, 18, 16)
        cfg = db.get_cfg()
        kind = "Microsoft SQL Server" if db.BACKEND == "mssql" else "SQLite"
        lay.addWidget(label(f"СУБД: {kind}", "h2"))
        if db.BACKEND == "sqlite":
            lay.addWidget(label(f"Файл базы: {db.APP_DIR}/fitcore.db", wrap=True))
            lay.addWidget(hbox(btn("Замерить скорость", "blue", self.speed_test), None))
            self.speed_out = label("", "muted", wrap=True)
            lay.addWidget(self.speed_out)
            lay.addStretch()
            return w
        lay.addWidget(label(f"Сервер: {cfg['server']}\nБаза данных: {cfg['database']}\nВход: "
                            + ("через Windows" if cfg["trusted"] else f"логин {cfg['user']}")))
        lay.addWidget(hbox(btn("Изменить подключение…", None, self.change_db),
                           btn("⏱ Замерить скорость", "blue", self.speed_test), None))
        self.speed_out = label("", "muted", wrap=True)
        lay.addWidget(self.speed_out)
        lay.addWidget(label("После смены подключения перезапустите программу. Таблицы создаются автоматически; "
                            "SQL-скрипт схемы лежит в файле schema_mssql.sql.", "muted", wrap=True))
        lay.addStretch()
        return w

    @guarded
    def speed_test(self, *_):
        """Диагностика лагов: сколько занимает один запрос к серверу и открытие основных экранов."""
        import time
        ms = db.ping(20)

        def took(fn):
            """Время выполнения в миллисекундах."""
            t = time.perf_counter()
            fn()
            return (time.perf_counter() - t) * 1000
        verdict = ("отлично" if ms < 5 else "нормально" if ms < 20 else
                   "<span style='color:#dc2626'>медленно: проверьте сеть до сервера, антивирус и нагрузку на SQL Server</span>")
        lines = [f"Один простой запрос к серверу: <b>{ms:.1f} мс</b> — {verdict}",
                 f"Экран «Зал» (обновление): <b>{took(lambda: (sv.in_hall(), sv.counters(), sv.expiring(3), sv.lockers())):.0f} мс</b>",
                 f"Список клиентов: <b>{took(lambda: sv.search_clients()):.0f} мс</b>",
                 f"Отчёт за сегодня: <b>{took(lambda: sv.day_report(sv.today())):.0f} мс</b>"]
        self.speed_out.setText("<br>".join(lines) + "<br><span style='color:#6b8280'>Любой экран дольше 300 мс — повод прислать эти цифры разработчику.</span>")

    def change_db(self, *_):
        if ConnectionDialog(self).exec():
            info(self, "Подключение сохранено. Перезапустите программу, чтобы оно вступило в силу.")


class PlanDialog(QDialog):
    def __init__(self, parent, user, plan=None):
        super().__init__(parent)
        self.user, self.plan = user, plan
        self.setWindowTitle("Вид абонемента")
        self.setMinimumWidth(460)
        form = QFormLayout(self)
        p = plan or dict(name="", days=30, visits=0, price=15000, with_trainer=0, freeze_days=5, free_reissues=0,
                         freeze_price=500, reissue_price=3000, time_limit="Универсальный до 23:00", activate_days=30)
        self.name = QLineEdit(p["name"])
        self.f = {}
        for key, cap, mx, suf in (("days", "Срок, дней", 3650, " дн."), ("visits", "Посещений (0 = без ограничений)", 1000, ""),
                                  ("price", "Цена", 10_000_000, " тг."), ("freeze_days", "Бесплатная заморозка", 365, " дн."),
                                  ("free_reissues", "Бесплатных переоформлений", 20, " шт."),
                                  ("freeze_price", "Платная заморозка за день", 100000, " тг."),
                                  ("reissue_price", "Платное переоформление", 1_000_000, " тг."),
                                  ("activate_days", "Активация не позже, чем через", 365, " дн.")):
            sp = QSpinBox()
            sp.setRange(0, mx)
            sp.setSuffix(suf)
            sp.setValue(p[key])
            self.f[key] = sp
        self.trainer = QCheckBox("Абонемент с тренером")
        self.trainer.setChecked(bool(p["with_trainer"]))
        self.time = QLineEdit(p["time_limit"] or "")
        form.addRow("Название", self.name)
        for key, cap in (("days", "Срок, дней"), ("visits", "Посещений (0 = без ограничений)"), ("price", "Цена")):
            form.addRow(cap, self.f[key])
        form.addRow("", self.trainer)
        form.addRow("Время посещения", self.time)
        for key, cap in (("freeze_days", "Бесплатная заморозка"), ("free_reissues", "Бесплатных переоформлений"),
                         ("freeze_price", "Платная заморозка за день"), ("reissue_price", "Платное переоформление"),
                         ("activate_days", "Активация не позже, чем через")):
            form.addRow(cap, self.f[key])
        form.addRow(hbox(None, btn("Отмена", slot=self.reject), btn("Сохранить", "green", self.save)))

    @guarded
    def save(self, *_):
        v = {k: sp.value() for k, sp in self.f.items()}
        sv.save_plan(self.name.text(), v["days"], v["visits"], v["price"], self.trainer.isChecked(), v["freeze_days"],
                     v["free_reissues"], v["freeze_price"], v["reissue_price"], self.time.text(),
                     self.plan["id"] if self.plan else None, self.user, activate_days=v["activate_days"])
        self.accept()
