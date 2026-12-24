"""Общие утилиты: ошибки, работа с датами, форматирование."""
from datetime import datetime

WEEKDAYS = ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье"]
WD_SHORT = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
PAY_RU = {"cash": "Наличные", "card": "Карта", "mixed": "Смешанная"}


class AppError(Exception):
    """Ошибка, понятная пользователю: показывается в окне сообщения."""


def now():
    return datetime.now().replace(microsecond=0)


def today():
    return now().date()


def ts(dt=None):
    return (dt or now()).strftime("%Y-%m-%d %H:%M:%S")


def iso(d):
    return d.strftime("%Y-%m-%d")


def pd(s):
    """'2026-11-18...' -> date"""
    return datetime.strptime(s[:10], "%Y-%m-%d").date()


def pdt(s):
    return datetime.strptime(s[:19], "%Y-%m-%d %H:%M:%S")


def fd(x):
    if not x:
        return "—"
    if isinstance(x, str):
        x = pd(x)
    return x.strftime("%d.%m.%Y")


def ftime(s):
    return s[11:16] if s else "—"


def money(n):
    return f"{int(n or 0):,}".replace(",", " ") + " тг."


def digits(s):
    return "".join(c for c in str(s or "") if c.isdigit())


def norm_phone(s):
    d = digits(s)
    if len(d) == 11 and d[0] in "78":
        d = "7" + d[1:]
    elif len(d) == 10:
        d = "7" + d
    else:
        raise AppError("Телефон должен содержать 10–11 цифр, например +7 (700) 123-45-67.")
    return f"+7 ({d[1:4]}) {d[4:7]}-{d[7:9]}-{d[9:11]}"
