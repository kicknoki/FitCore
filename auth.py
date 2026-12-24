"""Регистрация, вход, роли, профиль, смена и восстановление пароля."""
import hashlib
import hmac
import re
import secrets
import time

from . import db, mailer
from .util import AppError, ts

ROLES = {"sysadmin": "Сисадмин (проверяющий)", "admin": "Админ"}
_fails = {}   # email -> [число ошибок, время блокировки]
_codes = {}   # email -> {code, exp, tries}


def hash_pw(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 150_000).hex()
    return salt, h


def check_password(pw):
    if len(pw) < 8 or not re.search(r"[A-Za-zА-Яа-я]", pw) or not re.search(r"\d", pw):
        raise AppError("Пароль должен быть не короче 8 символов и содержать буквы и цифры.")


def create_user(name, email, pw, role="admin"):
    salt, h = hash_pw(pw)
    return db.run("INSERT INTO users(name,email,salt,pw_hash,role,active,created) VALUES(?,?,?,?,?,1,?)",
                  (name, email.lower(), salt, h, role, ts()))


def register(name, email, pw, pw2):
    name, email = name.strip() or "Админ", email.strip().lower()
    if not (email and pw and pw2):
        raise AppError("Заполните почту и пароль.")
    mailer.check_email(email)
    if db.q1("SELECT 1 x FROM users WHERE email=?", (email,)):
        raise AppError("Эта почта уже зарегистрирована.")
    check_password(pw)
    if pw != pw2:
        raise AppError("Пароли не совпадают.")
    uid = create_user(name, email, pw, "admin")
    u = db.q1("SELECT * FROM users WHERE id=?", (uid,))
    db.log(u, "Регистрация", email)
    return u


def login(email, pw):
    email = email.strip().lower()
    if not email or not pw:
        raise AppError("Введите почту и пароль.")
    cnt, until = _fails.get(email, [0, 0])
    if until > time.time():
        raise AppError(f"Слишком много попыток. Повторите через {int(until - time.time())} сек.")
    u = db.q1("SELECT * FROM users WHERE email=?", (email,))
    if not u:
        raise AppError("Пользователь с такой почтой не найден.")
    if not u["active"]:
        raise AppError("Учётная запись заблокирована. Обратитесь к сисадмину.")
    _, h = hash_pw(pw, u["salt"])
    if not hmac.compare_digest(h, u["pw_hash"]):
        cnt += 1
        _fails[email] = [cnt, time.time() + 60 if cnt >= 5 else 0]
        raise AppError("Неверный пароль." + (" Вход временно заблокирован." if cnt >= 5 else ""))
    _fails.pop(email, None)
    db.log(u, "Вход в систему", ROLES.get(u["role"], u["role"]))
    return u


def get_user(uid):
    u = db.q1("SELECT * FROM users WHERE id=?", (uid,))
    return dict(u) if u else None


def update_profile(uid, name, email):
    name, email = name.strip(), email.strip().lower()
    cur = get_user(uid)
    if cur["role"] == "admin":
        name = cur["name"]                 # у администратора имени нет: везде «Админ»
    elif len(name) < 2:
        raise AppError("Введите имя (минимум 2 символа).")
    mailer.check_email(email)
    if db.q1("SELECT 1 x FROM users WHERE email=? AND id<>?", (email, uid)):
        raise AppError("Эта почта уже занята другим пользователем.")
    db.run("UPDATE users SET name=?, email=? WHERE id=?", (name, email, uid))
    u = get_user(uid)
    db.log(u, "Изменение профиля", email)
    return u


def change_password(uid, old, new, new2):
    u = db.q1("SELECT * FROM users WHERE id=?", (uid,))
    _, h = hash_pw(old, u["salt"])
    if not hmac.compare_digest(h, u["pw_hash"]):
        raise AppError("Старый пароль введён неверно.")
    _set_password(uid, new, new2)
    db.log(u, "Смена пароля")


def _set_password(uid, new, new2):
    check_password(new)
    if new != new2:
        raise AppError("Пароли не совпадают.")
    salt, h = hash_pw(new)
    db.run("UPDATE users SET salt=?, pw_hash=? WHERE id=?", (salt, h, uid))


def request_code(email):
    """Создаёт код восстановления и отправляет его на почту. Возвращает (способ, инфо, код)."""
    email = email.strip().lower()
    mailer.check_email(email)
    if not db.q1("SELECT 1 x FROM users WHERE email=?", (email,)):
        raise AppError("Пользователь с такой почтой не найден.")
    code = f"{secrets.randbelow(10**6):06d}"
    kind, info = mailer.send(email, "FitCore: код восстановления пароля",
                             f"Ваш код подтверждения: {code}\nКод действует 10 минут.")
    _codes[email] = {"code": code, "exp": time.time() + 600, "tries": 0}
    return kind, info, code


def reset_password(email, code, new, new2):
    email = email.strip().lower()
    c = _codes.get(email)
    if not c or c["exp"] < time.time():
        raise AppError("Код не запрашивался или срок его действия истёк.")
    c["tries"] += 1
    if c["tries"] > 5:
        _codes.pop(email, None)
        raise AppError("Слишком много неверных попыток. Запросите код заново.")
    if not code.strip().isascii() or not hmac.compare_digest(c["code"], code.strip()):
        raise AppError("Неверный код подтверждения.")
    u = db.q1("SELECT * FROM users WHERE email=?", (email,))
    _set_password(u["id"], new, new2)
    _codes.pop(email, None)
    db.log(u, "Восстановление пароля")


# ---- управление пользователями (сисадмин) ----
def list_users():
    return [dict(r) for r in db.q("SELECT * FROM users ORDER BY role, name")]


def set_role(actor, uid, role):
    if actor.get("role") != "sysadmin":
        raise AppError("Управление пользователями доступно только сисадмину.")
    if role not in ROLES:
        raise AppError("Неизвестная роль.")
    db.run("UPDATE users SET role=? WHERE id=?", (role, uid))
    db.log(actor, "Смена роли", f"id={uid} → {ROLES[role]}")


def set_active(actor, uid, active):
    if actor.get("role") != "sysadmin":
        raise AppError("Управление пользователями доступно только сисадмину.")
    if uid == actor["id"]:
        raise AppError("Нельзя заблокировать самого себя.")
    db.run("UPDATE users SET active=? WHERE id=?", (1 if active else 0, uid))
    db.log(actor, "Разблокировка" if active else "Блокировка", f"id={uid}")


def delete_user(actor, uid):
    if actor.get("role") != "sysadmin":
        raise AppError("Управление пользователями доступно только сисадмину.")
    if uid == actor["id"]:
        raise AppError("Нельзя удалить самого себя.")
    db.run("DELETE FROM users WHERE id=?", (uid,))
    db.log(actor, "Удаление пользователя", f"id={uid}")
