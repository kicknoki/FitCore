"""Тренеры: регалии и фото, кто свободен сейчас, расписание и запись клиентов."""
from PySide6.QtCore import QTime
from PySide6.QtWidgets import (QHeaderView, QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QSpinBox,
                               QTextEdit, QTimeEdit, QVBoxLayout, QWidget)

from .. import services as sv
from ..util import AppError, WD_SHORT, fd
from . import theme
from .common import (GRAY, GREEN, RED, Avatar, CameraDialog, KPI, DateNav, btn, card, confirm, fill, guarded, hbox, label,
                     make_table, page_layout, pick_images, selected_id)

ST = {"free": ("Свободен", GREEN), "busy": ("Занят", RED), "off": ("Не на смене", GRAY)}


class TrainerDialog(QDialog):
    def __init__(self, parent, user, t=None):
        super().__init__(parent)
        self.user, self.t = user, t
        self.photo, self.photo_changed = (sv.get_photo("trainer", t["id"]) if t else None), False
        self.setWindowTitle("Тренер: регалии и фото")
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        ph = QVBoxLayout()
        self.avatar = Avatar(104)
        ph.addWidget(self.avatar)
        ph.addWidget(btn("Загрузить фото", None, self.pick))
        ph.addWidget(btn("📷 С камеры", None, self.camera))
        ph.addWidget(btn("Убрать фото", None, self.clear_photo))
        ph.addStretch()
        top.addLayout(ph)
        form = QFormLayout()
        self.fio, self.phone, self.tags = QLineEdit(), QLineEdit(), QLineEdit()
        self.tags.setPlaceholderText("через запятую: реабилитация спины, лфк, йога")
        self.gender = QComboBox()
        self.gender.addItems(["Ж", "М"])
        self.exp = QSpinBox()
        self.exp.setRange(0, 60)
        self.exp.setSuffix(" лет стажа")
        self.edu, self.ach = QTextEdit(), QTextEdit()
        for e in (self.edu, self.ach):
            e.setFixedHeight(64)
        self.edu.setPlaceholderText("образование, сертификаты, курсы")
        self.ach.setPlaceholderText("достижения, чем занималась, с какими клиентами работает")
        self.days = [QCheckBox(d) for d in WD_SHORT]
        self.f, self.to = QTimeEdit(QTime(9, 0)), QTimeEdit(QTime(18, 0))
        for e in (self.f, self.to):
            e.setDisplayFormat("HH:mm")
        if t:
            self.fio.setText(t["fio"])
            self.phone.setText(t["phone"] or "")
            self.tags.setText(t["specialty"] or "")
            self.gender.setCurrentText(t["gender"])
            self.exp.setValue(t["experience"])
            self.edu.setPlainText(t["education"] or "")
            self.ach.setPlainText(t["achievements"] or "")
            for cb, v in zip(self.days, t["work_days"]):
                cb.setChecked(v == "1")
            self.f.setTime(QTime.fromString(t["work_from"], "HH:mm"))
            self.to.setTime(QTime.fromString(t["work_to"], "HH:mm"))
        else:
            for cb in self.days[:5]:
                cb.setChecked(True)
        for cap, w in (("ФИО", self.fio), ("Телефон", self.phone), ("Пол", self.gender), ("Стаж", self.exp),
                       ("Специализации", self.tags), ("Образование и сертификаты", self.edu),
                       ("Достижения и опыт", self.ach), ("Рабочие дни", hbox(*self.days, spacing=4)),
                       ("Смена с", self.f), ("Смена до", self.to)):
            form.addRow(cap, w)
        top.addLayout(form, 1)
        lay.addLayout(top)
        lay.addWidget(label("Эти данные читает ИИ при подборе абонемента, поэтому пишите конкретно: чем занимались и кого тренируют.", "muted", wrap=True))
        lay.addWidget(hbox(None, btn("Отмена", slot=self.reject), btn("Сохранить", "green", self.save)))
        self.show_photo()

    def show_photo(self):
        self.avatar.set(self.photo, self.fio.text() or "Тренер")

    @guarded
    def pick(self, *_):
        got = pick_images(self)
        if got:
            self.photo, self.photo_changed = got[0][1], True
            self.show_photo()

    @guarded
    def camera(self, *_):
        data = CameraDialog.shoot(self)
        if data:
            self.photo, self.photo_changed = data, True
            self.show_photo()

    def clear_photo(self, *_):
        self.photo, self.photo_changed = None, True
        self.show_photo()

    @guarded
    def save(self, *_):
        tid = sv.save_trainer(self.fio.text(), self.phone.text(), self.gender.currentText(), self.exp.value(),
                              self.tags.text(), self.edu.toPlainText(), self.ach.toPlainText(),
                              "".join("1" if c.isChecked() else "0" for c in self.days),
                              self.f.time().toString("HH:mm"), self.to.time().toString("HH:mm"),
                              self.t["id"] if self.t else None, self.user)
        if self.photo_changed:
            sv.set_photo("trainer", tid, self.photo) if self.photo else sv.delete_photo("trainer", tid)
        self.accept()


class SessionDialog(QDialog):
    def __init__(self, parent, user, trainer, day):
        super().__init__(parent)
        self.user, self.trainer, self.day = user, trainer, day
        self.setWindowTitle(f"Запись к тренеру — {fd(day)}")
        self.setMinimumWidth(420)
        form = QFormLayout(self)
        form.addRow(label(trainer["fio"], "h2"))
        self.client = QComboBox()
        for c in sv.trainer_clients(trainer["id"]):
            self.client.addItem(c["fio"], c["id"])
        slots = sv.free_slots(trainer["id"], day)
        self.t = QTimeEdit(QTime.fromString(slots[0], "HH:mm") if slots else QTime(10, 0))
        self.t.setDisplayFormat("HH:mm")
        self.dur = QSpinBox()
        self.dur.setRange(30, 180)
        self.dur.setSingleStep(30)
        self.dur.setValue(60)
        self.dur.setSuffix(" мин")
        form.addRow("Клиент (с абонементом у этого тренера)", self.client)
        form.addRow("Начало", self.t)
        form.addRow("Длительность", self.dur)
        form.addRow(label("Свободные часы: " + (", ".join(slots) or "нет"), "muted", wrap=True))
        form.addRow(hbox(None, btn("Отмена", slot=self.reject), btn("Записать", "green", self.save)))

    @guarded
    def save(self, *_):
        if self.client.currentData() is None:
            raise AppError("У этого тренера нет клиентов с действующим абонементом.")
        a = self.t.time()
        b = a.addSecs(self.dur.value() * 60)
        if b < a:
            raise AppError("Занятие не должно заканчиваться после полуночи.")
        sv.add_session(self.trainer["id"], self.client.currentData(), self.day, a.toString("HH:mm"),
                       b.toString("HH:mm"), self.user)
        self.accept()


class TrainersPage(QWidget):
    def __init__(self, user):
        super().__init__()
        self.user = user
        lay = page_layout(self, "Тренеры и расписание")
        kp = QHBoxLayout()
        self.k_free, self.k_busy, self.k_off = KPI("Свободны сейчас", 0, GREEN), KPI("Заняты", 0, RED), KPI("Не на смене", 0, GRAY)
        for k in (self.k_free, self.k_busy, self.k_off):
            kp.addWidget(k)
        kp.addStretch(2)
        lay.addLayout(kp)
        body = QHBoxLayout()
        lay.addLayout(body, 1)
        lc = card()
        ll = QVBoxLayout(lc)
        ll.setContentsMargins(14, 12, 14, 12)
        ll.addWidget(label("Тренеры", "h2"))
        self.table = make_table(["Тренер", "Пол", "Стаж", "Специализации", "Сейчас"])
        hdr = self.table.horizontalHeader()
        hdr.setStretchLastSection(False)
        hdr.setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.itemSelectionChanged.connect(self.load_day)
        ll.addWidget(self.table, 1)
        ll.addWidget(hbox(btn("Добавить", "green", self.add), btn("Изменить", None, self.edit),
                          btn("Убрать", "red", self.remove), None))
        body.addWidget(lc, 6)
        right = QVBoxLayout()
        body.addLayout(right, 5)
        pc = card()
        pl = QHBoxLayout(pc)
        pl.setContentsMargins(14, 12, 14, 12)
        self.avatar = Avatar(84)
        pl.addWidget(self.avatar, 0)
        self.profile = QLabel()
        self.profile.setWordWrap(True)
        pl.addWidget(self.profile, 1)
        right.addWidget(pc)
        rc = card()
        rl = QVBoxLayout(rc)
        rl.setContentsMargins(14, 12, 14, 12)
        self.title = label("Расписание", "h2")
        rl.addWidget(self.title)
        self.nav = DateNav()
        self.nav.changed.connect(self.load_day)
        rl.addWidget(hbox(self.nav, None))
        self.sess = make_table(["Время", "Клиент", "Телефон"])
        rl.addWidget(self.sess, 1)
        self.free = label("", "muted", wrap=True)
        rl.addWidget(self.free)
        rl.addWidget(hbox(btn("Записать клиента", "green", self.book), btn("Отменить занятие", "red", self.cancel), None))
        right.addWidget(rc, 1)

    def refresh(self):
        keep = self._current()
        rows, ids, cnt = [], [], {"free": 0, "busy": 0, "off": 0}
        for t in sv.trainers():
            s, text = sv.trainer_status(t)
            cnt[s] += 1
            rows.append([t["fio"], t["gender"], t["experience"], t["specialty"] or "—", (text, s, ST[s][1])])
            ids.append(t["id"])
        fill(self.table, rows, ids)
        self.k_free.set(cnt["free"])
        self.k_busy.set(cnt["busy"])
        self.k_off.set(cnt["off"])
        if ids:
            self.table.blockSignals(True)
            self.table.selectRow(ids.index(keep) if keep in ids else 0)
            self.table.blockSignals(False)
        self.load_day()

    def _current(self):
        rows = self.table.selectionModel().selectedRows()
        return self.table.item(rows[0].row(), 0).data(256 + 1) if rows else None

    def load_day(self, *_):
        tid = self._current()
        if tid is None:
            self.sess.setRowCount(0)
            self.free.setText("")
            self.profile.setText("")
            return
        t, day = sv.get_trainer(tid), self.nav.date()
        self.avatar.set(sv.get_photo("trainer", tid), t["fio"])
        days = ",".join(d for d, v in zip(WD_SHORT, t["work_days"]) if v == "1")
        self.profile.setText(
            f"<b>{t['fio']}</b> · стаж {t['experience']} лет<br>"
            f"<span style='color:{theme.P['mu']}'>Специализации:</span> {t['specialty'] or '—'}<br>"
            f"<span style='color:{theme.P['mu']}'>Образование:</span> {t['education'] or '—'}<br>"
            f"<span style='color:{theme.P['mu']}'>Достижения:</span> {t['achievements'] or '—'}<br>"
            f"<span style='color:{theme.P['mu']}'>График:</span> {days} {t['work_from']}–{t['work_to']}")
        self.title.setText(f"Расписание: {t['fio']}")
        ss = sv.sessions_on(tid, day)
        fill(self.sess, [[f"{s['t_from']}–{s['t_to']}", s["fio"], s["phone"]] for s in ss], [s["id"] for s in ss])
        if not sv.works_at(t, day):
            self.free.setText("В этот день тренер не работает.")
        else:
            slots = sv.free_slots(tid, day)
            self.free.setText(f"Смена {t['work_from']}–{t['work_to']}. Свободные часы: " + (", ".join(slots) or "нет"))

    def add(self, *_):
        if TrainerDialog(self, self.user).exec():
            self.refresh()

    @guarded
    def edit(self, *_):
        if TrainerDialog(self, self.user, sv.get_trainer(selected_id(self.table))).exec():
            self.refresh()

    @guarded
    def remove(self, *_):
        tid = selected_id(self.table)
        if confirm(self, "Убрать тренера из списка? Будущие занятия будут отменены."):
            sv.delete_trainer(tid, self.user)
            self.refresh()

    @guarded
    def book(self, *_):
        if SessionDialog(self, self.user, sv.get_trainer(selected_id(self.table)), self.nav.date()).exec():
            self.refresh()

    @guarded
    def cancel(self, *_):
        sid = selected_id(self.sess)
        if confirm(self, "Отменить выбранное занятие?"):
            sv.delete_session(sid, self.user)
            self.refresh()
