"""Экраны «Зал», «Клиенты», карточка клиента (фото, абонементы, договоры) и диалоги."""
from PySide6.QtCore import QDate, Qt
from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QApplication, QAbstractItemView, QHeaderView, QTableWidget, QTableWidgetItem, QCheckBox, QComboBox, QDateEdit, QDialog, QFormLayout, QFrame, QHBoxLayout, QInputDialog,
                               QLabel, QLineEdit, QListWidget, QScrollArea, QSpinBox, QTextEdit, QVBoxLayout, QWidget)

from .. import name_search, services as sv
from ..util import AppError, fd, ftime, money, pd, today
from . import theme
from .common import (BLUE, GRAY, GREEN, RED, Avatar, CameraDialog, KPI, PayBox, Thumb, Toast, btn, pill, card, confirm, fill, guarded,
                     hbox, info, label, make_table, page_layout, pick_images, selected_id, show_images)

ST_COLOR = {"active": GREEN, "frozen": "#2f9be0", "waiting": "#d97706", "pending": "#d97706", "expired": RED, "closed": GRAY}
ST_TEXT = {"active": "● АКТИВЕН", "frozen": "❄ ЗАМОРОЖЕН", "waiting": "⏳ ЖДЁТ ПЕРВОГО ПОСЕЩЕНИЯ", "pending": "Ещё не начался",
           "expired": "НЕ АКТИВНЫЙ", "closed": "ПЕРЕОФОРМЛЕН"}


def pick_client(parent, text):
    """Находит клиента по строке поиска; если найдено несколько — предлагает выбрать."""
    t = text.strip()
    if t.isdigit() and len(t) <= 7:                    # сканер QR / номер карты: id клиента, без списка и вопросов
        c = sv.get_client(int(t))
        if c:
            return c["id"]
    res = sv.search_clients(text)
    if not res:
        raise AppError("Клиент не найден. Проверьте имя, телефон или номер карты.")
    if len(res) == 1:
        return res[0]["id"]
    items = [f"{c['fio']} — {c['phone']} (№{c['id']})" for c in res[:30]]
    s, ok = QInputDialog.getItem(parent, "Выбор клиента", "Найдено несколько клиентов:", items, 0, False)
    return res[items.index(s)]["id"] if ok else None


def _membership_cell(c):
    m = c.get("membership")
    return (sv.STATUS_RU[m["status"]], m["status"], ST_COLOR[m["status"]]) if m else ("Нет", "z", GRAY)


def _date_edit(d=None):
    e = QDateEdit()
    e.setCalendarPopup(True)
    e.setDisplayFormat("dd.MM.yyyy")
    d = d or today()
    e.setDate(QDate(d.year, d.month, d.day))
    return e


class ClientDialog(QDialog):
    def __init__(self, parent, user, client=None):
        super().__init__(parent)
        self.user, self.client, self.cid = user, client, None
        self.setWindowTitle("Редактирование клиента" if client else "Новый клиент")
        self.setMinimumWidth(400)
        form = QFormLayout(self)
        self.fio, self.phone = QLineEdit(), QLineEdit()
        self.fio.setPlaceholderText("Фамилия Имя")
        self.phone.setPlaceholderText("+7 700 123-45-67")
        self.gender = QComboBox()
        self.gender.addItems(["М", "Ж"])
        if client:
            self.fio.setText(client["fio"])
            self.phone.setText(client["phone"])
            self.gender.setCurrentText(client["gender"])
        for cap, w in (("ФИО", self.fio), ("Телефон", self.phone), ("Пол", self.gender)):
            form.addRow(cap, w)
        form.addRow(hbox(None, btn("Отмена", slot=self.reject), btn("Сохранить", "green", self.save)))

    @guarded
    def save(self, *_):
        self.cid = sv.save_client(self.fio.text(), self.phone.text(), self.gender.currentText(),
                                  self.client["id"] if self.client else None, self.user)
        self.accept()


class SellDialog(QDialog):
    def __init__(self, parent, user, cid, plan_id=None, trainer_id=None):
        super().__init__(parent)
        self.user, self.cid, self.photos = user, cid, []
        self.setWindowTitle("Продажа абонемента")
        self.setMinimumWidth(500)
        form = QFormLayout(self)
        self.plans = sv.plans()
        self.plan = QComboBox()
        for p in self.plans:
            self.plan.addItem(f"{p['name']} — {money(p['price'])}", p["id"])
        self.trainer = QComboBox()
        for t in sv.trainers():
            self.trainer.addItem(t["fio"], t["id"])
        self.start = _date_edit()
        self.act_mode = QComboBox()
        self.act_mode.addItem("При первом посещении", "first_visit")
        self.act_mode.addItem("С выбранной даты", "fixed")
        self.act_note = label("", "muted", wrap=True)
        self.price = QSpinBox()
        self.price.setRange(0, 1_000_000)
        self.price.setSingleStep(500)
        self.price.setSuffix(" тг.")
        self.pay = PayBox()
        self.gift_f, self.gift_r = QSpinBox(), QSpinBox()
        self.gift_f.setRange(0, 365)
        self.gift_f.setSuffix(" дн.")
        self.gift_r.setRange(0, 20)
        self.gift_r.setSuffix(" шт.")
        self.gift_note = label("", "muted", wrap=True)
        self.signed = QCheckBox("Договор подписан")
        self.c_btn = btn("＋ Добавить фото договора…", None, self.add_photos)
        self.c_note = label("", "muted", wrap=True)
        for cap, w in (("Вид абонемента", self.plan), ("Тренер", self.trainer), ("Активация", self.act_mode),
                       ("", self.act_note), ("Начало", self.start),
                       ("Стоимость", self.price), ("Оплата", self.pay), ("🎁 Подарок: ＋ заморозки", self.gift_f),
                       ("🎁 Подарок: ＋ переоформлений", self.gift_r), ("", self.gift_note), ("Договор", self.signed),
                       ("", self.c_btn), ("", self.c_note)):
            form.addRow(cap, w)
        form.addRow(hbox(None, btn("Отмена", slot=self.reject), btn("Продать", "green", self.save)))
        self.plan.currentIndexChanged.connect(self.on_plan)
        self.price.valueChanged.connect(lambda v: self.pay.set_total(v))
        self.gift_f.valueChanged.connect(self.on_gift)
        self.gift_r.valueChanged.connect(self.on_gift)
        self.act_mode.currentIndexChanged.connect(self.on_plan)
        if plan_id:
            self.plan.setCurrentIndex(max(0, self.plan.findData(plan_id)))
        if trainer_id:
            self.trainer.setCurrentIndex(max(0, self.trainer.findData(trainer_id)))
        self.on_plan()

    def on_gift(self, *_):
        p = self.plans[self.plan.currentIndex()]
        self.gift_note.setText(f"Итого у клиента: заморозка {p['freeze_days'] + self.gift_f.value()} дн. "
                               f"({p['freeze_days']} по виду + {self.gift_f.value()} подарок), бесплатных переоформлений "
                               f"{p['free_reissues'] + self.gift_r.value()}. Платная заморозка: {money(p['freeze_price'])}/день.")

    def on_plan(self, *_):
        p = self.plans[self.plan.currentIndex()]
        self.price.setValue(p["price"])
        first = self.act_mode.currentData() == "first_visit"
        self.start.setEnabled(not first)
        self.act_note.setText(f"Срок ({p['days']} дн.) начнётся с первого входа клиента; если не придёт, "
                              f"абонемент активируется сам через {p['activate_days']} дн. после покупки." if first
                              else "Срок начнётся с выбранной даты, даже если клиент ещё не приходил.")
        wt = bool(p["with_trainer"])
        self.trainer.setEnabled(wt)
        self.signed.setEnabled(wt)
        self.c_btn.setEnabled(wt)
        self.c_note.setText("" if wt else "Договор нужен только для абонемента с тренером.")
        if not wt:
            self.signed.setChecked(False)
            self.photos = []
            self.c_btn.setText("＋ Добавить фото договора…")
        self.on_gift()

    @guarded
    def add_photos(self, *_):
        new = pick_images(self, multiple=True)
        if new:
            self.photos += new
            self.signed.setChecked(True)
            self.c_btn.setText(f"＋ Добавить ещё (выбрано страниц: {len(self.photos)})")

    @guarded
    def save(self, *_):
        p = self.plans[self.plan.currentIndex()]
        cash, card = self.pay.value()
        sv.sell_membership(self.cid, p["id"], self.trainer.currentData() if p["with_trainer"] else None,
                           self.start.date().toPython(), self.price.value(), cash, card, self.user,
                           self.signed.isChecked(), self.photos, self.gift_f.value(), self.gift_r.value(),
                           activation=self.act_mode.currentData())
        self.accept()


class ReissueDialog(QDialog):
    def __init__(self, parent, user, m):
        super().__init__(parent)
        self.user, self.m = user, m
        self.setWindowTitle("Переоформление абонемента")
        self.setMinimumWidth(500)
        form = QFormLayout(self)
        form.addRow(label(f"Текущий: {m['plan_name']}, осталось {m['left']} дн.", "muted"))
        self.plans = sv.plans()
        self.plan = QComboBox()
        for p in self.plans:
            self.plan.addItem(f"{p['name']} — {money(p['price'])}", p["id"])
        self.plan.setCurrentIndex(next(i for i, p in enumerate(self.plans) if p["id"] == m["plan_id"]))
        self.trainer = QComboBox()
        for t in sv.trainers():
            self.trainer.addItem(t["fio"], t["id"])
        self.owner = QComboBox()
        for c in sv.search_clients():
            self.owner.addItem(f"{c['fio']} (№{c['id']})", c["id"])
        self.owner.setCurrentIndex(self.owner.findData(m["client_id"]))
        self.quote = label("", "muted", wrap=True)
        self.price = QSpinBox()
        self.price.setRange(0, 1_000_000)
        self.price.setSingleStep(500)
        self.price.setSuffix(" тг.")
        self.pay = PayBox()
        for cap, w in (("Новый вид", self.plan), ("Тренер", self.trainer), ("На кого", self.owner), ("", self.quote),
                       ("К оплате", self.price), ("Оплата", self.pay)):
            form.addRow(cap, w)
        form.addRow(hbox(None, btn("Отмена", slot=self.reject), btn("Переоформить", "green", self.save)))
        self.plan.currentIndexChanged.connect(self.on_plan)
        self.price.valueChanged.connect(lambda v: self.pay.set_total(v))
        self.on_plan()

    def on_plan(self, *_):
        p = self.plans[self.plan.currentIndex()]
        q = sv.reissue_quote(self.m["id"], p["id"])
        free = (f"Бесплатных переоформлений осталось: {q['free_left']}." if q["free_left"]
                else f"Бесплатные переоформления закончились: сбор {money(q['fee'])}.")
        self.quote.setText(f"Доплата за разницу: {money(q['diff'])}. {free}")
        self.price.setValue(q["total"])
        self.pay.set_total(q["total"])
        self.trainer.setEnabled(bool(p["with_trainer"]))

    @guarded
    def save(self, *_):
        p = self.plans[self.plan.currentIndex()]
        cash, card = self.pay.value()
        sv.reissue(self.m["id"], p["id"], self.trainer.currentData() if p["with_trainer"] else None,
                   self.owner.currentData(), self.price.value(), cash, card, self.user)
        self.accept()


class FreezeDialog(QDialog):
    """Заморозка «с такого-то по такое-то число»: бесплатные дни, платные дни и оплата в кассу."""
    def __init__(self, parent, user, m):
        super().__init__(parent)
        self.user, self.m = user, m
        self.setWindowTitle("Заморозка абонемента")
        self.setMinimumWidth(500)
        lay = QVBoxLayout(self)
        lay.addWidget(label(f"{m['plan_name']} · {fd(m['start'])} — {fd(m['end'])}", "muted"))
        form = QFormLayout()
        self.d_from, self.d_to = _date_edit(today()), _date_edit(today())
        form.addRow("Заморозить с", self.d_from)
        form.addRow("по (включительно)", self.d_to)
        lay.addLayout(form)
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setTextFormat(Qt.RichText)
        lay.addWidget(self.info)
        self.pay_title = label("Оплата платной части (в кассу)", "h2")
        self.pay = PayBox()
        lay.addWidget(self.pay_title)
        lay.addWidget(self.pay)
        self.ok = btn("Заморозить", "green", self.save)
        lay.addWidget(hbox(None, btn("Отмена", slot=self.reject), self.ok))
        self.d_from.dateChanged.connect(self.recalc)
        self.d_to.dateChanged.connect(self.recalc)
        self.recalc()

    def recalc(self, *_):
        a, b = self.d_from.date().toPython(), self.d_to.date().toPython()
        if b < a:
            self.d_to.blockSignals(True)
            self.d_to.setDate(self.d_from.date())
            self.d_to.blockSignals(False)
            b = a
        m = self.m
        try:
            q = sv.freeze_quote(m, a, b)
        except AppError as e:
            self.q = None
            self.info.setText(f"<span style='color:{RED}'>{e}</span>")
            self.pay_title.hide()
            self.pay.hide()
            self.ok.setEnabled(False)
            return
        self.q = q
        lines = [f"Дней заморозки: <b>{q['days']}</b>",
                 f"Бесплатно: <b>{q['free_days']}</b> дн. (осталось {m['freeze_free_left']} из {m['freeze_allowed']}: "
                 f"{m['plan_freeze']} по виду + {m['bonus_freeze']} подарок)"]
        if q["paid_days"]:
            lines.append(f"<span style='color:#b45309'>Платно: <b>{q['paid_days']} дн. × {money(q['price_per_day'])} = "
                         f"{money(q['amount'])}</b></span>")
        lines.append(f"Новая дата окончания: <b>{fd(q['new_end'])}</b> (+{q['days']} дн.)")
        self.info.setText("<br>".join(lines))
        has = q["amount"] > 0
        self.pay_title.setVisible(has)
        self.pay.setVisible(has)
        self.pay.set_total(q["amount"])
        self.ok.setEnabled(True)
        self.ok.setText("Заморозить и принять оплату" if has else "Заморозить")

    @guarded
    def save(self, *_):
        cash, card = self.pay.value()
        sv.freeze(self.m["id"], self.d_from.date().toPython(), self.d_to.date().toPython(), cash, card, self.user)
        self.accept()


class EditMembershipDialog(QDialog):
    """Изменение абонемента. Сисадмин применяет сразу, админ отправляет запрос с причиной."""
    def __init__(self, parent, user, m):
        super().__init__(parent)
        self.user, self.m = user, m
        self.request = user["role"] != "sysadmin"
        self.setWindowTitle("Запрос на изменение абонемента" if self.request else "Редактирование абонемента")
        self.setMinimumWidth(520)
        form = QFormLayout(self)
        self.plans = sv.plans()
        self.plan = QComboBox()
        for p in self.plans:
            self.plan.addItem(p["name"], p["id"])
        self.plan.setCurrentIndex(self.plan.findData(m["plan_id"]))
        self.trainer = QComboBox()
        self.trainer.addItem("— без тренера —", None)
        for t in sv.trainers():
            self.trainer.addItem(t["fio"], t["id"])
        self.trainer.setCurrentIndex(max(0, self.trainer.findData(m["trainer_id"])))
        self.start, self.end = _date_edit(pd(m["start"])), _date_edit(pd(m["end"]))
        self.price = QSpinBox()
        self.price.setRange(0, 1_000_000)
        self.price.setSingleStep(500)
        self.price.setSuffix(" тг.")
        self.price.setValue(m["price"])
        self.pay = PayBox()
        self.pay.set_values(m["cash"], m["card"])
        self.price.valueChanged.connect(lambda v: self.pay.set_total(v))
        self.gift_f, self.gift_r = QSpinBox(), QSpinBox()
        self.gift_f.setRange(0, 365)
        self.gift_f.setValue(m["bonus_freeze"])
        self.gift_f.setSuffix(" дн.")
        self.gift_r.setRange(0, 20)
        self.gift_r.setValue(m["bonus_reissues"])
        self.reason = QTextEdit()
        self.reason.setFixedHeight(60)
        self.reason.setPlaceholderText("Почему нужно изменение (обязательно)")
        for cap, w in (("Вид", self.plan), ("Тренер", self.trainer), ("Начало", self.start), ("Окончание", self.end),
                       ("Стоимость", self.price), ("Оплата", self.pay), ("🎁 Подарок: заморозка", self.gift_f),
                       ("🎁 Подарок: переоформления", self.gift_r)):
            form.addRow(cap, w)
        if self.request:
            form.addRow("Причина", self.reason)
            form.addRow(label("Заявка уйдёт сисадмину. Абонемент изменится только после его одобрения.", "muted", wrap=True))
        form.addRow(hbox(None, btn("Отмена", slot=self.reject),
                         btn("Отправить запрос" if self.request else "Сохранить", "green", self.save)))

    def fields(self):
        cash, card = self.pay.value()
        return dict(plan_id=self.plan.currentData(), trainer_id=self.trainer.currentData(),
                    start=self.start.date().toPython(), end=self.end.date().toPython(), price=self.price.value(),
                    cash=cash, card=card, bonus_freeze=self.gift_f.value(), bonus_reissues=self.gift_r.value())

    @guarded
    def save(self, *_):
        f = self.fields()
        if self.request:
            sv.create_request("edit", self.m["id"], f, self.reason.toPlainText(), self.user)
            info(self, "Запрос отправлен сисадмину.")
        else:
            diff = sv.edit_membership(self.m["id"], f, self.user)
            info(self, "Сохранено." if diff else "Изменений нет.")
        self.accept()


class ClientCard(QDialog):
    """Карточка клиента: фото, данные, заметки и история абонементов с кнопками действий."""
    def __init__(self, parent, user, cid):
        super().__init__(parent)
        self.user, self.cid = user, cid
        self.open_visits, self.open_pays = set(), set()      # какие списки посещений и платежей раскрыты
        self.setWindowTitle("Карточка клиента")
        self.resize(int(1320 * theme.STATE["scale"] / 100), 780)
        root = QHBoxLayout(self)
        root.setSpacing(14)
        left = card()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(18, 14, 18, 14)
        ll.addWidget(label("Карточка клиента", "h1"))
        top = QHBoxLayout()
        self.photo = Avatar(104)
        top.addWidget(self.photo)
        info_l = QVBoxLayout()
        self.name = QLabel()
        self.name.setStyleSheet(f"font-size:20px;font-weight:700;color:{RED};")
        self.meta = QLabel()
        info_l.addWidget(self.name)
        info_l.addWidget(self.meta)
        info_l.addWidget(hbox(btn("Фото…", None, self.set_photo), btn("📷", None, self.camera, "Снять с веб-камеры"),
                              btn("✕", None, self.del_photo, "Удалить фото"), spacing=4))
        top.addLayout(info_l, 1)
        ll.addLayout(top)
        ll.addWidget(hbox(btn("Отметить вход", "yellow", self.enter), btn("Продать абонемент", "green", self.sell),
                          btn("Редактировать", "blue", self.edit), spacing=6))
        ll.addWidget(label("Заметки", "h2"))
        self.notes = QListWidget()
        ll.addWidget(self.notes, 1)
        self.note_in = QLineEdit()
        self.note_in.setPlaceholderText("Добавить заметку")
        self.note_in.returnPressed.connect(self.add_note)
        ll.addWidget(hbox(self.note_in, btn("Добавить", "blue", self.add_note), btn("Удалить", slot=self.del_note)))
        root.addWidget(left, 4)
        right = card()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(18, 14, 18, 14)
        head = QHBoxLayout()
        head.addWidget(label("История абонементов", "h1"))
        head.addStretch()
        self.show_hidden = QCheckBox("Показать скрытые")
        self.show_hidden.toggled.connect(self.reload)
        head.addWidget(self.show_hidden)
        rl.addLayout(head)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.holder = QWidget()
        self.holder.setObjectName("holder")
        self.holder.setStyleSheet("#holder{background:transparent;}")
        self.hl = QVBoxLayout(self.holder)
        self.hl.setSpacing(10)
        self.area.setWidget(self.holder)
        rl.addWidget(self.area)
        root.addWidget(right, 7)
        self.reload()

    def reload(self, *_):
        c = sv.get_client(self.cid)
        self.name.setText(c["fio"])
        self.photo.set(sv.get_photo("client", self.cid), c["fio"])
        locker = next((l for l in sv.lockers() if l["cid"] == self.cid), None)
        self.meta.setText(f"Телефон: {c['phone']}     Пол: {c['gender']}\nКарточка №{c['id']} создана: {fd(c['created'])}"
                          + (f"\nСейчас в зале, шкафчик № {locker['num']}" if locker else ""))
        self.notes.clear()
        for n in sv.notes_of(self.cid):
            self.notes.addItem(f"{n['text']}   — {n['author']}, {fd(n['created'])}")
            self.notes.item(self.notes.count() - 1).setData(Qt.UserRole, n["id"])
        while self.hl.count():
            w = self.hl.takeAt(0).widget()
            if w:
                w.setParent(None)           # убираем сразу, иначе старый блок на миг остаётся под новым
                w.deleteLater()
        ms = sv.memberships_of(self.cid, hidden=self.show_hidden.isChecked())
        for m in ms:
            self.hl.addWidget(self._block(m))
        if not ms:
            self.hl.addWidget(label("Абонементов пока нет. Нажмите «Продать абонемент».", "muted"))
        self.hl.addStretch()

    def _block(self, m):
        """Блок одного абонемента: статус, срок, посещения, платежи и кнопки действий."""
        f = QFrame()
        col = ST_COLOR[m["status"]]
        f.setObjectName("mb")
        f.setStyleSheet(f"QFrame#mb{{background:{theme.P['card']};border:2px solid {col};border-radius:10px;}}")
        lay = QVBoxLayout(f)
        lay.setContentsMargins(14, 10, 14, 10)
        head = QHBoxLayout()
        head.addWidget(QLabel(f"<b style='font-size:15px'>{m['plan_name']}</b>"
                              + (f"  ·  Тренер: {m['trainer_name']}" if m["trainer_name"] else "")
                              + ("  <i>(скрыт)</i>" if m["hidden"] else "")))
        head.addStretch()
        head.addWidget(pill(ST_TEXT[m["status"]], col))
        lay.addLayout(head)
        if m["status"] == "waiting":
            lay.addWidget(QLabel(f"Куплен {fd(m['created'])} · <b>активируется при первом входе</b>, не позже "
                                 f"<b>{fd(m['activate_by'])}</b> · после активации действует {m['plan_days']} дн."))
        else:
            word = m["status"] in ("active", "frozen", "pending")
            tail = f" Осталось: <b>{m['left']} дн.</b>" if word else ""
            lay.addWidget(QLabel(f"<span style='color:{GRAY}'>Время действия:</span>  <b style='color:#2563eb'>"
                                 f"{fd(m['start'])} — {fd(m['end'])}</b>  (Всего: {m['total_days']} дн.{tail})"))
            lay.addWidget(self._visit_box(m))
        rows = [("Время посещения", m["time_limit"] or "—"),
                ("Заморозка", f"бесплатно использовано {m['freeze_free_used']} из {m['freeze_allowed']} дн. "
                              f"({m['plan_freeze']} по виду" + (f" + {m['bonus_freeze']} подарок" if m["bonus_freeze"] else "")
                              + f"); платная: {money(m['freeze_price'])}/день"),
                ("Переоформления", f"бесплатных осталось: {m['reissue_free_left']}"
                                   + (f" (включая подарок: {m['bonus_reissues']})" if m["bonus_reissues"] else "")),
                ("Оформлен", f"{fd(m['created'])} {ftime(m['created'])}, {m['created_by'] or '—'}")]
        if m["closed_reason"]:
            rows.append(("Примечание", m["closed_reason"]))
        for k, v in rows:
            lay.addWidget(QLabel(f"<span style='color:{GRAY}'>{k}:</span>  {v}"))
        mid = m["id"]
        for fz in m["freezes"]:
            state = "идёт сейчас" if fz["date_from"] <= sv.iso(today()) <= fz["date_to"] else (
                "запланирована" if fz["date_from"] > sv.iso(today()) else "закончилась")
            row = QHBoxLayout()
            paid = f", платных {fz['paid_days']} дн. ({money(fz['amount'])})" if fz["amount"] else ""
            row.addWidget(QLabel(f"<span style='color:{GRAY}'>Заморозка:</span>  {fd(fz['date_from'])} — {fd(fz['date_to'])} "
                                 f"({fz['days']} дн.{paid}) · {state}"))
            row.addStretch()
            if state != "закончилась":
                row.addWidget(btn("Отменить" if state == "запланирована" else "Разморозить", None,
                                  lambda *_, fid=fz["id"]: self.cancel_freeze(fid)))
            lay.addLayout(row)
        pr = QHBoxLayout()                                   # стоимость и история платежей (раскрывается по ссылке)
        pr.addWidget(QLabel(f"<b>Стоимость абонемента: {money(m['price'])}</b> — {sv.pay_text(m['pay'], m['cash'], m['card'])}"))
        pr.addStretch()
        opened = mid in self.open_pays
        pr.addWidget(btn(("▲ Скрыть" if opened else "▼ Показать") + " историю платежей", "link",
                         lambda *_: self.toggle(self.open_pays, mid)))
        lay.addLayout(pr)
        if opened:
            lay.addWidget(QLabel("<br>".join(f"{fd(p['ts'])} · {p['kind']} · {money(p['amount'])} · {p['pay']} · {p['who']}"
                                             for p in sv.payments_of(m))))
        can = m["status"] in ("active", "pending", "frozen", "waiting")
        bl = QHBoxLayout()
        b = btn("Заморозить…", "yellow", lambda *_: self.freeze(m))
        b.setEnabled(m["status"] in ("active", "pending", "frozen"))
        bl.addWidget(b)
        b = btn("Переоформить", "blue", lambda *_: self.reissue(m))
        b.setEnabled(can)
        bl.addWidget(b)
        bl.addWidget(btn("Показать" if m["hidden"] else "Скрыть", None, lambda *_: self.act(sv.toggle_hidden, mid)))
        bl.addStretch()
        lay.addLayout(bl)
        rl = QHBoxLayout()                                   # вторая строка: правка и удаление (сисадмин) или запросы (админ)
        if self.user["role"] == "sysadmin":
            rl.addWidget(btn("✎ Редактировать", "blue", lambda *_: self.edit_ms(m)))
            rl.addWidget(btn("🗑 Удалить", "red", lambda *_: self.delete_ms(m)))
        else:
            rl.addWidget(btn("Запросить изменение", None, lambda *_: self.edit_ms(m)))
            rl.addWidget(btn("Запросить удаление", None, lambda *_: self.delete_ms(m)))
        rl.addStretch()
        lay.addLayout(rl)
        if m["trainer_id"]:
            lay.addWidget(self._contract(m))
        return f

    def _visit_box(self, m):
        """Жёлтый блок как в CRM: дата первого посещения (активации), число визитов и таблица посещений."""
        y = QFrame()
        y.setObjectName("yel")
        y.setStyleSheet("QFrame#yel{background:#fff4b8;border:2px solid #dc2626;border-radius:8px;} "
                        "QFrame#yel QLabel{background:transparent;border:none;color:#1f2d2b;}")
        yl = QVBoxLayout(y)
        yl.setContentsMargins(14, 8, 14, 8)
        first = m["first_visit"][:10] if m.get("first_visit") else m["activated"]
        r1 = QHBoxLayout()
        r1.addWidget(QLabel("<b style='color:#b91c1c'>Дата первого посещения (дата активации):</b>"))
        r1.addStretch()
        r1.addWidget(QLabel(f"<b style='color:#b91c1c;font-size:15px'>{fd(first)}</b>"))
        yl.addLayout(r1)
        r2 = QHBoxLayout()
        r2.addWidget(QLabel("Количество посещений:"))
        r2.addStretch()
        r2.addWidget(QLabel(f"<b>{m['used']} шт.</b>" + (f" из {m['plan_visits']}" if m["plan_visits"] else "")))
        yl.addLayout(r2)
        opened = m["id"] in self.open_visits
        yl.addWidget(btn(("▲ Скрыть" if opened else "▼ Показать") + " посещения", "link",
                         lambda *_: self.toggle(self.open_visits, m["id"])))
        if opened:
            vs = sv.visits_of(m)
            t = QTableWidget(len(vs), 5)
            t.setHorizontalHeaderLabels(["ДАТА", "НАЧАЛО", "КОНЕЦ", "ДЛИТЕЛЬНОСТЬ", "ШКАФЧИК"])
            t.verticalHeader().hide()
            t.setEditTriggers(QAbstractItemView.NoEditTriggers)
            t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
            t.setStyleSheet("QTableWidget{background:#fffbe0;border:none;}")
            for i, v in enumerate(vs):
                dur = "в зале"
                if v["t_out"]:
                    mins = int((sv.pdt(v["t_out"]) - sv.pdt(v["t_in"])).total_seconds() // 60)
                    dur = f"{mins // 60:02d}:{mins % 60:02d}"
                for j, (txt, color) in enumerate(((fd(v["t_in"]), "#1f2d2b"), (v["t_in"][11:19], "#15803d"),
                                                  (v["t_out"][11:19] if v["t_out"] else "—", "#b91c1c"), (dur, "#1d4ed8"),
                                                  (f"№ {v['locker']}" if v["locker"] else "—", "#6b7280"))):
                    it = QTableWidgetItem(txt)
                    it.setForeground(QColor(color))
                    t.setItem(i, j, it)
            t.setFixedHeight(min(300, 34 + 28 * max(1, len(vs))))
            yl.addWidget(t)
        return y

    def toggle(self, opened, mid):
        """Раскрывает или сворачивает список посещений или платежей."""
        opened.symmetric_difference_update({mid})
        self.reload()

    def _contract(self, m):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 6, 0, 0)
        lay.addWidget(label("Договор", "h2"))
        chk = QCheckBox("Договор подписан" + (f"  ({fd(m['contract_date'])})" if m["contract_signed"] and m["contract_date"] else ""))
        chk.setChecked(bool(m["contract_signed"]))
        chk.clicked.connect(lambda on, mid=m["id"]: self.set_signed(mid, on))
        lay.addWidget(chk)
        files = sv.contract_files(m["id"])
        pages = [f["data"] for f in files]
        row = QHBoxLayout()
        for i, f in enumerate(files):
            col = QVBoxLayout()
            th = Thumb(f["data"], f["name"])
            th.clicked.connect(lambda i=i, pages=pages: show_images(self, pages, i))
            col.addWidget(th)
            col.addWidget(btn("Удалить", None, lambda *_, fid=f["id"]: self.del_file(fid)))
            row.addLayout(col)
        row.addStretch()
        lay.addLayout(row)
        lay.addWidget(hbox(btn("＋ Добавить фото", "yellow", lambda *_: self.add_pages(m["id"])),
                           btn("📷 С камеры", None, lambda *_: self.add_camera(m["id"])), None))
        if not files:
            lay.addWidget(label("Фото договора пока нет: можно отметить «подписан» и добавить снимки позже.", "muted", wrap=True))
        return w

    # ---- действия ----
    @guarded
    def act(self, fn, mid):
        fn(mid, self.user)
        self.reload()

    def freeze(self, m):
        if FreezeDialog(self, self.user, sv.get_mship(m["id"])).exec():
            self.reload()

    @guarded
    def cancel_freeze(self, fid):
        if confirm(self, "Отменить заморозку? Неиспользованные дни вернутся в срок абонемента. "
                         "Оплата за платные дни автоматически не возвращается."):
            sv.cancel_freeze(fid, self.user)
            self.reload()

    def edit_ms(self, m):
        if EditMembershipDialog(self, self.user, sv.get_mship(m["id"])).exec():
            self.reload()

    @guarded
    def delete_ms(self, m):
        if self.user["role"] == "sysadmin":
            if confirm(self, f"Удалить абонемент «{m['plan_name']}» навсегда вместе с заморозками и файлами договора?"):
                sv.delete_membership(m["id"], self.user)
                self.reload()
            return
        reason, ok = QInputDialog.getMultiLineText(self, "Запрос на удаление", "Почему нужно удалить абонемент:")
        if ok:
            sv.create_request("delete", m["id"], {}, reason, self.user)
            info(self, "Запрос отправлен сисадмину.")

    @guarded
    def set_signed(self, mid, on):
        sv.set_contract(mid, on, self.user)
        self.reload()

    @guarded
    def add_pages(self, mid):
        for name, data in pick_images(self, multiple=True):
            sv.add_contract_photo(mid, name, data, self.user)
        self.reload()

    @guarded
    def add_camera(self, mid):
        data = CameraDialog.shoot(self)
        if data:
            sv.add_contract_photo(mid, "camera.jpg", data, self.user)
            self.reload()

    @guarded
    def del_file(self, fid):
        if confirm(self, "Удалить эту страницу договора?"):
            sv.delete_file(fid, self.user)
            self.reload()

    @guarded
    def set_photo(self, *_):
        got = pick_images(self)
        if got:
            sv.set_photo("client", self.cid, got[0][1])
            self.reload()

    @guarded
    def camera(self, *_):
        data = CameraDialog.shoot(self)
        if data:
            sv.set_photo("client", self.cid, data)
            self.reload()

    @guarded
    def del_photo(self, *_):
        sv.delete_photo("client", self.cid)
        self.reload()

    def reissue(self, m):
        if ReissueDialog(self, self.user, sv.get_mship(m["id"])).exec():
            self.reload()

    def sell(self, *_):
        if SellDialog(self, self.user, self.cid).exec():
            self.reload()

    def edit(self, *_):
        if ClientDialog(self, self.user, sv.get_client(self.cid)).exec():
            self.reload()

    @guarded
    def enter(self, *_):
        num = sv.check_in(self.cid, self.user)
        info(self, f"Вход отмечен. Шкафчик № {num}." if num else "Вход отмечен. Свободных шкафчиков нет — клиент без шкафчика.")
        self.reload()

    @guarded
    def add_note(self, *_):
        sv.add_note(self.cid, self.note_in.text(), self.user)
        self.note_in.clear()
        self.reload()

    @guarded
    def del_note(self, *_):
        it = self.notes.currentItem()
        if not it:
            raise AppError("Выберите заметку в списке.")
        sv.del_note(it.data(Qt.UserRole))
        self.reload()


def open_card(parent, user, cid):
    ClientCard(parent, user, cid).exec()


class HallPage(QWidget):
    """Зал: быстрый вход (QR / имя / телефон + Enter) и красная кнопка STOP для выхода — рассчитано на большой поток."""
    def __init__(self, user):
        super().__init__()
        self.user, self.names, self.fresh = user, {}, set()
        lay = page_layout(self, "Зал")
        kp = QHBoxLayout()
        self.k_now, self.k_today = KPI("Сейчас в зале", 0, GREEN), KPI("Сегодня посетили", 0, BLUE)
        self.k_free = KPI("Свободных шкафчиков", 0, "#d97706")
        for k in (self.k_now, self.k_today, self.k_free):
            kp.addWidget(k)
        kp.addStretch(2)
        lay.addLayout(kp)
        row = QHBoxLayout()
        self.entry = QLineEdit()
        self.entry.setPlaceholderText("📷  Сканируйте QR или введите имя / телефон и нажмите Enter — вход отмечается сразу")
        self.entry.setMinimumHeight(theme.s(46))
        self.entry.setStyleSheet(f"font-size:15px;border:2px solid {GREEN};border-radius:10px;padding:6px 12px;")
        self.entry.returnPressed.connect(self.check_in)
        enter = btn("ВХОД  ⏎", "green", self.check_in)
        enter.setMinimumHeight(theme.s(46))
        row.addWidget(self.entry, 1)
        row.addWidget(enter)
        lay.addLayout(row)
        self.table = make_table(["ФИО", "М/Ж", "Телефон", "Вход", "Шкафчик", "Абонемент с / до", "Абонемент", "Выход"])
        self.table.verticalHeader().setDefaultSectionSize(theme.s(40))
        self.table._after = self.decorate
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.horizontalHeader().setSectionResizeMode(6, QHeaderView.Stretch)    # «Абонемент» растягивается, STOP справа
        self.table.doubleClicked.connect(self.open)
        lay.addWidget(self.table, 3)
        lay.addWidget(label("Абонементы заканчиваются в ближайшие 3 дня", "h2"))
        self.soon = make_table(["ФИО", "Телефон", "Действует до", "Осталось дней"])
        lay.addWidget(self.soon, 1)
        lay.addWidget(QLabel("<b>Действия</b>　 <b style='color:#16a34a'>Вход / продажа</b>　 "
                             "<b style='color:#e11d48'>STOP / удаление</b>　 "
                             "<b style='color:#d97706'>Заморозка</b>　 "
                             "<b style='color:#2563eb'>Открыть / изменить</b>"))
        self.toast = Toast(self)

    def decorate(self, t):
        """Красим клетки М/Ж, подсвечиваем только что вошедших и ставим красную кнопку STOP в каждую строку."""
        for r in range(t.rowCount()):
            vid = t.item(r, 0).data(Qt.UserRole + 1)
            g = t.item(r, 1)
            g.setBackground(QColor("#cfe2ff" if g.text() == "М" else "#ffd6e7"))
            g.setForeground(QColor("#1f2d2b"))
            g.setTextAlignment(Qt.AlignCenter)
            if vid in self.fresh:
                for c in (0, 2, 3, 4, 5, 6):
                    t.item(r, c).setBackground(QColor("#bbf7d0"))
                    t.item(r, c).setForeground(QColor("#14532d"))
            stop = btn("STOP", "red", lambda *_, v=vid: self.quick_out(v), "Клиент вышел")
            stop.setMinimumHeight(theme.s(28))
            t.setCellWidget(r, 7, stop)

    def refresh(self):
        """Обновляет таблицу зала, счётчики и список заканчивающихся абонементов."""
        sv.daily_tasks()
        hall = sv.in_hall()
        self.fresh = {c["vid"] for c in hall if (sv.now() - sv.pdt(c["t_in"])).total_seconds() < 180}
        self.names = {c["vid"]: c["fio"] for c in hall}
        self._cids = {c["vid"]: c["id"] for c in hall}
        rows = []
        for c in hall:
            m = c["membership"]
            rows.append([c["fio"], c["gender"], c["phone"], ftime(c["t_in"]),
                         (f"№ {c['locker']}" if c["locker"] else "—", c["locker"] or 0),
                         f"{fd(m['start'])} — {fd(m['end'])}" if m else "—", m["plan_name"] if m else "нет абонемента", ""])
        fill(self.table, rows, [c["vid"] for c in hall])
        a, b = sv.counters()
        self.k_now.set(a)
        self.k_today.set(b)
        self.k_free.set(sum(1 for l in sv.lockers() if not l["broken"] and not l["vid"]))
        win = self.window()
        if hasattr(win, "update_counters"):            # счётчики в боковом меню обновляются сразу
            win.update_counters()
        soon = sv.expiring(3)
        fill(self.soon, [[c["fio"], c["phone"], (fd(m["end"]), m["end"]), m["left"]] for c, m in soon], [c["id"] for c, m in soon])

    def check_in(self, *_):
        """Отмечает вход по тому, что введено в строке (или отсканировано)."""
        text = self.entry.text().strip()
        if not text:
            return
        try:
            cid = pick_client(self, text)
            if cid is None:
                return
            num = sv.check_in(cid, self.user)
        except AppError as e:
            self.toast.show_message("✗  " + str(e), color="#b91c1c", seconds=6)
            QApplication.beep()
            self.entry.selectAll()
            return
        vid = sv.check_in.last_visit
        self.entry.clear()
        self.entry.setFocus()
        self.toast.show_message(f"✓  Вход: {sv.get_client(cid)['fio']} · " + (f"шкафчик № {num}" if num else "без шкафчика"),
                                undo=lambda: self.undo(sv.undo_check_in, vid, "Вход отменён"))
        self.refresh()

    def quick_out(self, vid):
        """Кнопка STOP: строка исчезает сразу, выход записывается в базу, действие можно отменить."""
        name = self.names.get(vid, "Клиент")
        for r in range(self.table.rowCount()):
            if self.table.item(r, 0).data(Qt.UserRole + 1) == vid:
                self.table.removeRow(r)
                break
        self.table.viewport().repaint()
        try:
            sv.check_out(vid, self.user)
        except AppError as e:
            self.toast.show_message("✗  " + str(e), color="#b91c1c", seconds=6)
            self.refresh()
            return
        self.k_now.set(self.table.rowCount())
        self.toast.show_message(f"✓  Выход: {name}", undo=lambda: self.undo(sv.reopen_visit, vid, "Выход отменён"))
        QTimer.singleShot(0, self.refresh)

    def undo(self, fn, vid, text):
        """Отмена последнего входа или выхода."""
        try:
            fn(vid, self.user)
            self.toast.show_message("↩  " + text, seconds=3)
        except AppError as e:
            self.toast.show_message("✗  " + str(e), color="#b91c1c", seconds=5)
        self.refresh()

    @guarded
    def open(self, *_):
        """Открывает карточку клиента."""
        open_card(self, self.user, self._cids[selected_id(self.table)])
        self.refresh()


class ClientsPage(QWidget):
    def __init__(self, user):
        super().__init__()
        self.user = user
        lay = page_layout(self, "Клиенты")
        self.text = QLineEdit()
        self.text.setPlaceholderText("Поиск: имя, телефон, номер карты")
        self.gender = QComboBox()
        self.gender.addItem("Любой пол", "")
        self.gender.addItem("Мужчины", "М")
        self.gender.addItem("Женщины", "Ж")
        self.status = QComboBox()
        self.status.addItem("Все абонементы", "")
        self.status.addItem("Есть активный", "active")
        self.status.addItem("Нет активного", "none")
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self.refresh)
        self.text.textChanged.connect(lambda *_: self._timer.start())      # поиск после паузы в наборе, а не на каждую букву
        self.gender.currentIndexChanged.connect(self.refresh)
        self.status.currentIndexChanged.connect(self.refresh)
        bar = [self.text, self.gender, self.status, btn("Создать клиента", "green", self.create),
               btn("Открыть карточку", None, self.open)]
        if user["role"] == "sysadmin":
            bar.append(btn("Удалить", "red", self.delete))
        lay.addWidget(hbox(*bar))
        self.count = label("", "muted")
        lay.addWidget(self.count)
        self.table = make_table(["№", "ФИО", "М/Ж", "Телефон", "Создан", "Абонемент", "Действует до"])
        self.table.doubleClicked.connect(self.open)
        lay.addWidget(self.table, 1)

    def refresh(self, *_):
        cs = sv.search_clients(self.text.text(), self.gender.currentData(), self.status.currentData())
        # Только подсказка в списке. Отметка входа всегда требует точной карты или выбора.
        query = self.text.text().strip()
        if not cs and len(query) >= 4 and query.replace(" ", "").isalpha():
            pool = sv.search_clients("", self.gender.currentData(), self.status.currentData())
            cs = name_search.suggest(query, pool)
        approx = bool(cs and "similarity" in cs[0])
        rows = [[c["id"], (f"{c['fio']}  ·  {c['similarity']}%" if approx else c["fio"]), c["gender"], c["phone"], (fd(c["created"]), c["created"]), _membership_cell(c),
                 (fd(c["membership"]["end"]), c["membership"]["end"]) if c["membership"] else "—"] for c in cs]
        fill(self.table, rows, [c["id"] for c in cs])
        if approx:
            self.count.setText("Похожие имена · TF–IDF по парам букв. Процент означает сходство текста. Сверьте телефон и № карты.")
            return
        self.count.setText(f"Найдено: {len(cs)}. Клик по заголовку столбца — сортировка.")

    def create(self, *_):
        d = ClientDialog(self, self.user)
        if d.exec():
            self.refresh()
            open_card(self, self.user, d.cid)
            self.refresh()

    @guarded
    def open(self, *_):
        open_card(self, self.user, selected_id(self.table))
        self.refresh()

    @guarded
    def delete(self, *_):
        cid = selected_id(self.table)
        if confirm(self, "Удалить клиента вместе с абонементами, посещениями и заметками?"):
            sv.delete_client(cid, self.user)
            self.refresh()
