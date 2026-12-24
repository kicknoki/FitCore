"""Оформление: мятная тема, день / ночь / авто, яркость, масштаб и размер текста."""
import os

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QPainter, QPalette, QPen, QPixmap, QPolygon

from .. import db
from ..util import now

PALETTES = {
    "day": dict(side="#115e59", side_t="#d5f2ed", act="#99f6e4", act_t="#134e4a", bg="#f1f7f6", card="#ffffff",
                bd="#d6e6e3", bdk="#9bbab5", tx="#1f2d2b", mu="#6b8280", pr="#0d9488", btn="#0d9488", hd="#e3f1ef", alt="#f6fbfa",
                dg="#e11d48", ok="#16a34a", sel="#c9efe9", hl="#f59e0b",
                free_bg="#e6f7ee", free_bd="#a7dbbd", free_tx="#1d7a3a", busy_bg="#fde9b8", busy_bd="#f0c25a",
                busy_tx="#7a4b00", off_bg="#e6e9ee", off_bd="#9aa5b1", off_tx="#6b8280"),
    "night": dict(side="#0a1a19", side_t="#a9cdc9", act="#2dd4bf", act_t="#06201e", bg="#0f1b1a", card="#16292a",
                  bd="#27423f", bdk="#4b7771", tx="#e6f2f0", mu="#8fb0ad", pr="#2dd4bf", btn="#0f766e", hd="#1d3536", alt="#132425",
                  dg="#e11d48", ok="#15803d", sel="#1f4745", hl="#fbbf24",
                  free_bg="#16382f", free_bd="#2c6b55", free_tx="#7ee2b0", busy_bg="#4a3a12", busy_bd="#8a6d1c",
                  busy_tx="#fcd34d", off_bg="#2a3436", off_bd="#4b5a5c", off_tx="#8fa0a2"),
}
KEEP = {"tx", "mu", "act_t"}          # цвета текста яркость не меняет
P = dict(PALETTES["day"])             # текущая палитра (обновляется на месте)
STATE = dict(mode="day", resolved="day", font=13, scale=100, brightness=100)


def resolve(mode):
    """'auto' = ночь с 20:00 до 07:00."""
    if mode == "auto":
        h = now().hour
        return "night" if h >= 20 or h < 7 else "day"
    return mode if mode in PALETTES else "day"


def _adjust(hexc, b):
    c = QColor(hexc)
    if b <= 1:
        r, g, bl = (int(v * b) for v in (c.red(), c.green(), c.blue()))
    else:
        r, g, bl = (int(v + (255 - v) * (b - 1)) for v in (c.red(), c.green(), c.blue()))
    return QColor(r, g, bl).name()


def configure(mode="day", font=13, scale=100, brightness=100):
    res = resolve(mode)
    b = max(0.5, min(1.2, brightness / 100))
    P.clear()
    P.update({k: (v if k in KEEP or b == 1 else _adjust(v, b)) for k, v in PALETTES[res].items()})
    STATE.update(mode=mode, resolved=res, font=int(font), scale=int(scale), brightness=int(brightness))


def s(n):
    """Размер в пикселях с учётом масштаба интерфейса."""
    return max(1, round(n * STATE["scale"] / 100))


def prefs_key(user):
    return f"ui_{user['id']}"


def load_prefs(user):
    import json
    try:
        return {**dict(mode="day", font=13, scale=100, brightness=100), **json.loads(db.get_setting(prefs_key(user), "{}"))}
    except ValueError:
        return dict(mode="day", font=13, scale=100, brightness=100)


def save_prefs(user, prefs):
    import json
    db.set_setting(prefs_key(user), json.dumps(prefs))
    local = db.load_local()
    local["ui"] = prefs
    db.save_local(local)


def palette():
    """Явная палитра приложения: Windows в тёмном режиме не должен подмешивать чёрные цвета."""
    pal = QPalette()
    for role, key in ((QPalette.Window, "bg"), (QPalette.WindowText, "tx"), (QPalette.Base, "card"),
                      (QPalette.AlternateBase, "alt"), (QPalette.Text, "tx"), (QPalette.Button, "hd"),
                      (QPalette.ButtonText, "tx"), (QPalette.ToolTipBase, "card"), (QPalette.ToolTipText, "tx"),
                      (QPalette.PlaceholderText, "mu"), (QPalette.Highlight, "btn")):
        pal.setColor(role, QColor(P[key]))
    pal.setColor(QPalette.HighlightedText, QColor("white"))
    pal.setColor(QPalette.Disabled, QPalette.Text, QColor(P["mu"]))
    pal.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(P["mu"]))
    return pal


def _check_icon(folder):
    pm = QPixmap(14, 14)
    pm.fill(Qt.transparent)
    q = QPainter(pm)
    q.setRenderHint(QPainter.Antialiasing)
    q.setPen(QPen(QColor("white"), 2.4))
    q.drawLine(2, 7, 6, 11)
    q.drawLine(6, 11, 12, 3)
    q.end()
    path = os.path.join(folder, "check.png")
    pm.save(path)
    return path.replace("\\", "/")


def _arrows():
    out = []
    folder = os.path.join(db.APP_DIR, "icons")
    os.makedirs(folder, exist_ok=True)
    for d in ("up", "down"):
        pm = QPixmap(9, 9)
        pm.fill(Qt.transparent)
        q = QPainter(pm)
        q.setRenderHint(QPainter.Antialiasing)
        q.setBrush(QColor(P["tx"]))
        q.setPen(Qt.NoPen)
        q.drawPolygon(QPolygon([QPoint(1, 7), QPoint(8, 7), QPoint(4, 2)] if d == "up" else [QPoint(1, 2), QPoint(8, 2), QPoint(4, 7)]))
        q.end()
        path = os.path.join(folder, f"{d}_{STATE['resolved']}_{STATE['brightness']}.png")
        pm.save(path)
        out.append(path.replace("\\", "/"))
    out.append(_check_icon(folder))
    return out


_T = """
* { font-family: "Segoe UI", "Noto Sans", "DejaVu Sans", Arial; font-size: @fs@px; color: @tx@; }
QMainWindow, QDialog, QWidget#page { background: @bg@; }
QToolTip { background: @card@; color: @tx@; border: 1px solid @bd@; padding: 4px; }
#sidebar { background: @side@; }
#sidebar QLabel { color: @side_t@; }
#sidebar QPushButton { color: @side_t@; text-align: left; padding: @pv9@px @ph@px; border: none; border-radius: @r@px; background: transparent; }
#sidebar QPushButton:hover { background: rgba(255,255,255,0.10); }
#sidebar QPushButton:checked { background: @act@; color: @act_t@; font-weight: 600; }
#counter { background: rgba(255,255,255,0.12); border-radius: @r@px; }
#counter QLabel { color: @side_t@; font-size: @fsm@px; }
#topbar { background: @side@; }
#topbar QLabel { color: white; }
#topbar QPushButton { background: transparent; color: @side_t@; border: 1px solid rgba(255,255,255,0.35); }
#topbar QPushButton:hover { background: rgba(255,255,255,0.12); }
QLineEdit#search { background: @card@; border: 2px solid @pr@; border-radius: @r2@px; padding: @pv@px 10px; min-width: 340px; }
QLabel#h1 { font-size: @fs7@px; font-weight: 600; }
QLabel#h2 { font-size: @fs2@px; font-weight: 600; }
QLabel#muted { color: @mu@; }
QLabel#err { color: @dg@; }
QFrame#card { background: @card@; border: 1px solid @bd@; border-radius: @r2@px; }
QPushButton { background: @hd@; border: 1px solid @bd@; border-radius: @r@px; padding: @pv@px @ph@px; }
QPushButton:hover { background: @sel@; }
QPushButton:disabled { color: @mu@; background: @alt@; }
QPushButton[kind="blue"] { background: #2563eb; color: white; border: none; font-weight: 600; }
QPushButton[kind="primary"] { background: @btn@; color: white; border: none; font-weight: 600; }
QPushButton[kind="green"] { background: @ok@; color: white; border: none; font-weight: 600; }
QPushButton[kind="red"], QPushButton[kind="danger"] { background: @dg@; color: white; border: none; font-weight: 600; }
QPushButton[kind="yellow"] { background: @hl@; color: #3b2a00; border: none; font-weight: 600; }
QPushButton[kind="link"] { background: transparent; border: none; color: @pr@; text-decoration: underline; padding: 2px; }
QPushButton[kind="primary"]:hover, QPushButton[kind="blue"]:hover, QPushButton[kind="green"]:hover, QPushButton[kind="red"]:hover { opacity: 0.9; }
QPushButton[kind="seg"] { border-radius: 0; padding: @pv@px @ph@px; }
QPushButton[kind="seg"]:checked { background: @btn@; color: white; border: 1px solid @btn@; font-weight: 600; }
QTableWidget { background: @card@; alternate-background-color: @alt@; border: 1px solid @bd@; gridline-color: @bd@;
  selection-background-color: @sel@; selection-color: @tx@; }
QHeaderView::section { background: @hd@; padding: @pv@px; border: none; border-right: 1px solid @bd@; font-weight: 600; }
QLineEdit, QComboBox, QSpinBox, QDateEdit, QTimeEdit, QTextEdit, QPlainTextEdit {
  background: @card@; color: @tx@; border: 1px solid @bd@; border-radius: @r@px; padding: @ipv@px 8px; min-height: @mh@px; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDateEdit:focus, QTextEdit:focus { border: 1px solid @pr@; }
QSpinBox, QTimeEdit { padding-right: @bw2@px; }
QSpinBox::up-button, QTimeEdit::up-button { subcontrol-origin: border; subcontrol-position: top right; width: @bw@px;
  border-left: 1px solid @bd@; border-top-right-radius: @r@px; background: @hd@; }
QSpinBox::down-button, QTimeEdit::down-button { subcontrol-origin: border; subcontrol-position: bottom right; width: @bw@px;
  border-left: 1px solid @bd@; border-bottom-right-radius: @r@px; background: @hd@; }
QSpinBox::up-button:hover, QSpinBox::down-button:hover, QTimeEdit::up-button:hover, QTimeEdit::down-button:hover { background: @sel@; }
QSpinBox::up-arrow, QTimeEdit::up-arrow { image: url(@up@); width: 9px; height: 9px; }
QSpinBox::down-arrow, QTimeEdit::down-arrow { image: url(@down@); width: 9px; height: 9px; }
QDateEdit::drop-down, QComboBox::drop-down { subcontrol-origin: border; subcontrol-position: right; width: @bw@px;
  border-left: 1px solid @bd@; background: @hd@; border-top-right-radius: @r@px; border-bottom-right-radius: @r@px; }
QDateEdit::down-arrow, QComboBox::down-arrow { image: url(@down@); width: 9px; height: 9px; }
QAbstractItemView { background: @card@; color: @tx@; selection-background-color: @sel@; selection-color: @tx@; border: 1px solid @bd@; }
QCalendarWidget QWidget { background: @card@; color: @tx@; }
QCalendarWidget QAbstractItemView { selection-background-color: @pr@; selection-color: white; }
QCalendarWidget QToolButton { background: @hd@; color: @tx@; border: none; padding: 4px 8px; }
QTabWidget::pane { border: 1px solid @bd@; background: @card@; top: -1px; }
QTabBar::tab { padding: @pv@px 16px; background: @hd@; margin-right: 2px; border-top-left-radius: @r@px; border-top-right-radius: @r@px; }
QTabBar::tab:selected { background: @card@; font-weight: 600; }
QListWidget { background: @card@; border: 1px solid @bd@; border-radius: @r@px; }
QScrollArea { border: none; background: transparent; }
QScrollBar:vertical { background: @bg@; width: 12px; margin: 0; }
QScrollBar::handle:vertical { background: @bd@; border-radius: 5px; min-height: 30px; }
QScrollBar:horizontal { background: @bg@; height: 12px; }
QScrollBar::handle:horizontal { background: @bd@; border-radius: 5px; min-width: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QSlider::groove:horizontal { height: 6px; background: @hd@; border-radius: 3px; }
QSlider::handle:horizontal { background: @pr@; width: 18px; margin: -6px 0; border-radius: 9px; }
QProgressBar { border: none; background: @hd@; border-radius: 5px; max-height: 10px; text-align: center; color: transparent; }
QProgressBar::chunk { background: @pr@; border-radius: 5px; }
QCheckBox, QRadioButton { spacing: 8px; }
QCheckBox::indicator, QRadioButton::indicator { width: 18px; height: 18px; border: 2px solid @bdk@; border-radius: 4px; background: @card@; }
QRadioButton::indicator { border-radius: 11px; }
QCheckBox::indicator:checked { background: @btn@; border-color: @btn@; image: url(@chk@); }
QRadioButton::indicator:checked { background: @btn@; border-color: @btn@; }
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled { background: @alt@; border-color: @bd@; }
QMessageBox { background: @bg@; }
"""


def qss():
    fs = STATE["font"]
    vals = dict(P, fs=fs, fsm=max(9, fs - 1), fs2=fs + 2, fs7=fs + 7, pv=s(7), pv9=s(9), ph=s(14), r=s(8), r2=s(12),
                ipv=s(5), mh=s(24), bw=s(24), bw2=s(30))
    up, down, chk = _arrows()
    vals.update(up=up, down=down, chk=chk)
    out = _T
    for k in sorted(vals, key=len, reverse=True):
        out = out.replace(f"@{k}@", str(vals[k]))
    return out
