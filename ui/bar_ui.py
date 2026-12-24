"""Бар: продажа товаров и отчёт «что, когда и за сколько»."""
from PySide6.QtWidgets import QDialog, QFormLayout, QHBoxLayout, QLineEdit, QSpinBox, QVBoxLayout, QWidget

from .. import services as sv
from ..util import ftime, money
from .common import BLUE, GREEN, KPI, DateNav, PayBox, btn, card, fill, guarded, hbox, label, make_table, page_layout, selected_id


class BarPage(QWidget):
    def __init__(self, user):
        super().__init__()
        self.user = user
        lay = page_layout(self, "Бар")
        body = QHBoxLayout()
        lay.addLayout(body, 1)
        # продажа
        lc = card()
        ll = QVBoxLayout(lc)
        ll.setContentsMargins(14, 12, 14, 12)
        ll.addWidget(label("Продажа", "h2"))
        self.prod = make_table(["Товар", "Цена"])
        ll.addWidget(self.prod, 1)
        self.qty = QSpinBox()
        self.qty.setRange(1, 50)
        self.pay = PayBox()
        self.sum = label("", "h2")
        self.qty.valueChanged.connect(self.update_total)
        self.prod.itemSelectionChanged.connect(self.update_total)
        ll.addWidget(hbox(label("Количество:"), self.qty, None))
        ll.addWidget(self.sum)
        ll.addWidget(self.pay)
        ll.addWidget(btn("Продать", "green", self.sell))
        ll.addWidget(hbox(btn("Добавить товар…", None, self.add_product), None))
        body.addWidget(lc, 4)
        # отчёт
        rc = card()
        rl = QVBoxLayout(rc)
        rl.setContentsMargins(14, 12, 14, 12)
        rl.addWidget(label("Отчёт по продажам", "h2"))
        self.nav = DateNav()
        self.nav.changed.connect(self.load_sales)
        rl.addWidget(self.nav)
        kp = QHBoxLayout()
        self.k_all, self.k_cash, self.k_card = KPI("Всего", "0", BLUE), KPI("Наличные", "0", GREEN), KPI("Карта", "0")
        for k in (self.k_all, self.k_cash, self.k_card):
            kp.addWidget(k)
        rl.addLayout(kp)
        self.sales = make_table(["Время", "Товар", "Кол-во", "Сумма", "Оплата", "Админ"])
        rl.addWidget(self.sales, 3)
        rl.addWidget(label("Сгруппировано по товарам", "h2"))
        self.grp = make_table(["Товар", "Количество", "Сумма"])
        rl.addWidget(self.grp, 2)
        body.addWidget(rc, 7)

    def refresh(self):
        ps = sv.products()
        fill(self.prod, [[p["name"], (money(p["price"]), p["price"])] for p in ps], [p["id"] for p in ps])
        self.load_sales()

    def load_sales(self, *_):
        ss = sv.sales_on(self.nav.date())
        fill(self.sales, [[ftime(s["ts"]), s["product"], s["qty"], (money(s["amount"]), s["amount"]),
                           sv.pay_text(s["pay"], s["cash"], s["card"]), s["admin"]] for s in ss])
        g = {}
        for s in ss:
            x = g.setdefault(s["product"], [0, 0])
            x[0] += s["qty"]
            x[1] += s["amount"]
        fill(self.grp, [[k, v[0], (money(v[1]), v[1])] for k, v in g.items()])
        total = sum(s["amount"] for s in ss)
        cash = sum(s["cash"] for s in ss)
        self.k_all.set(money(total))
        self.k_cash.set(money(cash))
        self.k_card.set(money(total - cash))

    def update_total(self, *_):
        rows = self.prod.selectionModel().selectedRows()
        price = 0
        if rows:
            pid = self.prod.item(rows[0].row(), 0).data(256 + 1)
            price = next(p["price"] for p in sv.products() if p["id"] == pid)
        self.sum.setText(f"К оплате: {money(price * self.qty.value())}" if price else "")
        self.pay.set_total(price * self.qty.value())

    @guarded
    def sell(self, *_):
        pid = selected_id(self.prod)
        cash, card = self.pay.value()
        sv.sell(pid, self.qty.value(), cash, card, self.user)
        self.qty.setValue(1)
        self.load_sales()

    @guarded
    def add_product(self, *_):
        d = QDialog(self)
        d.setWindowTitle("Новый товар")
        f = QFormLayout(d)
        name, price = QLineEdit(), QSpinBox()
        price.setRange(0, 100000)
        price.setSingleStep(50)
        price.setSuffix(" тг.")
        f.addRow("Название", name)
        f.addRow("Цена", price)
        f.addRow(hbox(None, btn("Отмена", slot=d.reject), btn("Добавить", "green", d.accept)))
        if d.exec():
            sv.add_product(name.text(), price.value(), self.user)
            self.refresh()
