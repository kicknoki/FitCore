"""Отправка писем. Если SMTP не настроен — письмо сохраняется в папку outbox (.eml)."""
import os
import ssl
import re
import smtplib
from email.message import EmailMessage

from . import db
from .util import AppError, now

EMAIL_RE = re.compile(r"^[\w.+-]+@[\w-]+(\.[\w-]+)+$")
KEYS = ("smtp_host", "smtp_port", "smtp_user", "smtp_pass", "smtp_from")


def check_email(email):
    if not EMAIL_RE.match((email or "").strip()):
        raise AppError("Введите корректный адрес электронной почты, например name@mail.kz.")


def get_cfg():
    return {k: db.get_setting(k) for k in KEYS}


def save_cfg(cfg):
    for k in KEYS:
        db.set_setting(k, str(cfg.get(k, "")).strip())


def send(to, subject, body, attachments=()):
    """Возвращает ('smtp', адрес) или ('outbox', путь к файлу)."""
    to = (to or "").strip()
    check_email(to)
    cfg = get_cfg()
    msg = EmailMessage()
    msg["To"], msg["Subject"] = to, subject
    msg["From"] = cfg["smtp_from"] or cfg["smtp_user"] or "fitcore@localhost"
    msg.set_content(body)
    for path in attachments:
        with open(path, "rb") as f:
            msg.add_attachment(f.read(), maintype="application", subtype="octet-stream",
                               filename=os.path.basename(path))
    if not cfg["smtp_host"]:
        outbox = os.path.join(db.APP_DIR, "outbox")
        os.makedirs(outbox, exist_ok=True)
        path = os.path.join(outbox, now().strftime("%Y%m%d_%H%M%S_") + os.urandom(5).hex() + ".eml")
        with open(path, "wb") as f:
            f.write(bytes(msg))
        return "outbox", path
    try:
        port = int(cfg["smtp_port"] or 587)
        if port == 465:
            srv = smtplib.SMTP_SSL(cfg["smtp_host"], port, timeout=15, context=ssl.create_default_context())
        else:
            srv = smtplib.SMTP(cfg["smtp_host"], port, timeout=15)
            srv.starttls(context=ssl.create_default_context())
        with srv:
            if cfg["smtp_user"]:
                srv.login(cfg["smtp_user"], cfg["smtp_pass"])
            srv.send_message(msg)
    except (smtplib.SMTPException, OSError, ValueError) as e:
        raise AppError(f"Не удалось отправить письмо: {e}")
    return "smtp", to
