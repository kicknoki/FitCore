"""FitCore: Microsoft SQL Server — основная база приложения.

SQLite оставлена только как совместимый адаптер для старых автотестов и разового переноса.
Результаты запросов — словари со строковыми датами 'YYYY-MM-DD'.
"""
import contextlib
import json
import os
import re
import sqlite3
from datetime import date, datetime
from decimal import Decimal

from . import schema
from .util import AppError, ts

APP_DIR = os.environ.get("FITCORE_HOME", os.path.join(os.path.expanduser("~"), ".fitcore"))
BACKEND = os.environ.get("FITCORE_BACKEND", "mssql").lower()
DEFAULT_CFG = dict(server=r".\SQLEXPRESS", database="FitCore", user="", password="", trusted=True,
                   driver="ODBC Driver 18 for SQL Server", trust_cert=True)
_conn = None
_bulk = 0


# ---------- локальные настройки (подключение к серверу и вид окна входа) ----------
def local_path():
    return os.path.join(APP_DIR, "local.json")


def load_local():
    try:
        with open(local_path(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_local(data):
    os.makedirs(APP_DIR, exist_ok=True)
    with open(local_path(), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def get_cfg():
    return {**DEFAULT_CFG, **load_local().get("db", {})}


def conn_string(cfg, database=None):
    p = [f"DRIVER={{{cfg['driver']}}}", f"SERVER={cfg['server']}", f"DATABASE={database or cfg['database']}"]
    p.append("Trusted_Connection=yes" if cfg["trusted"] else f"UID={cfg['user']};PWD={cfg['password']}")
    if cfg.get("trust_cert", True):
        p.append("TrustServerCertificate=yes")
    return ";".join(p)


# ---------- диалекты ----------
_DIGITS = "REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(REPLACE({0},' ',''),'-',''),'(',''),')',''),'+',''),'.','')"


def translate(sql, backend=None):
    if (backend or BACKEND) == "sqlite":
        sql = re.sub(r"DATE_OF\(([^()]*)\)", r"date(\1)", sql)
        sql = re.sub(r"HOUR_OF\(([^()]*)\)", r"CAST(strftime('%H',\1) AS INTEGER)", sql)
        return re.sub(r"STR_OF\(([^()]*)\)", r"CAST(\1 AS TEXT)", sql)
    sql = re.sub(r"DATE_OF\(([^()]*)\)", r"CAST(\1 AS DATE)", sql)
    sql = re.sub(r"HOUR_OF\(([^()]*)\)", r"DATEPART(hour,\1)", sql)
    sql = re.sub(r"STR_OF\(([^()]*)\)", r"CAST(\1 AS NVARCHAR(20))", sql)
    return re.sub(r"DIGITS\(([^()]*)\)", lambda m: _DIGITS.format(m.group(1)), sql)


def _py(v):
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(v, date):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, Decimal):
        return int(v) if v == v.to_integral() else float(v)
    if isinstance(v, (bytearray, memoryview)):
        return bytes(v)
    return v


def _rows(cur, limit=None):
    if cur.description is None:
        return []
    cols = [c[0] for c in cur.description]
    raw = cur.fetchmany(limit) if limit else cur.fetchall()
    return [{c: _py(v) for c, v in zip(cols, r)} for r in raw]


# ---------- подключение ----------
def _odbc():
    try:
        import pyodbc
    except ImportError:
        raise AppError("Не установлен модуль pyodbc. Выполните: pip install pyodbc")
    return pyodbc


def ensure_database(cfg):
    """Создаёт базу на сервере, если её ещё нет (нужны права CREATE DATABASE)."""
    pyodbc = _odbc()
    name = re.sub(r"[^\w]", "", cfg["database"])
    try:
        c = pyodbc.connect(conn_string(cfg, "master"), autocommit=True, timeout=8)
        c.execute(f"IF DB_ID(N'{name}') IS NULL CREATE DATABASE [{name}]")
        c.close()
    except pyodbc.Error as e:
        raise AppError(f"Не удалось подключиться к серверу или создать базу: {e}")


def init(home=None, backend=None, cfg=None, create=True):
    """Открывает БД и создаёт таблицы при необходимости."""
    global _conn, APP_DIR, BACKEND
    if home:
        APP_DIR = home
    if backend:
        BACKEND = backend.lower()
    if BACKEND not in ("sqlite", "mssql"):
        raise AppError("Поддерживаемый рабочий режим — mssql (Microsoft SQL Server).")
    os.makedirs(APP_DIR, exist_ok=True)
    close()
    if BACKEND == "sqlite":
        _conn = sqlite3.connect(os.path.join(APP_DIR, "fitcore.db"))
        _conn.execute("PRAGMA foreign_keys=ON")
        _conn.create_function("digits", 1, lambda s: "".join(c for c in str(s or "") if c.isdigit()))
        _conn.create_function("lower", 1, lambda s: (s or "").lower())
        _conn.create_function("DIGITS", 1, lambda s: "".join(c for c in str(s or "") if c.isdigit()))
        script(schema.SQLITE)
        # Быстрый поиск визитов клиента и проверка занятости шкафчика.
        _conn.executescript("""
            CREATE INDEX IF NOT EXISTS ix_client_time ON visits(client_id, t_in);
            CREATE INDEX IF NOT EXISTS ix_open_locker ON visits(locker_id) WHERE t_out IS NULL;
            CREATE INDEX IF NOT EXISTS ix_user_files ON files(owner_type, owner_id);
        """)
        return
    cfg = cfg or get_cfg()
    pyodbc = _odbc()
    if create:
        ensure_database(cfg)
    try:
        _conn = pyodbc.connect(conn_string(cfg), timeout=8)
    except pyodbc.Error as e:
        raise AppError(f"Не удалось подключиться к SQL Server: {e}")
    try:
        script(schema.MSSQL)
        migrate()
    except pyodbc.Error as e:
        _conn.rollback()
        close()
        raise AppError(f"Ошибка инициализации SQL Server: {e}") from e


def has_column(table, column):
    if BACKEND == "sqlite":
        return any(r[1] == column for r in _conn.execute(f"PRAGMA table_info({table})").fetchall())
    return _conn.cursor().execute("SELECT COL_LENGTH(?, ?)", (f"dbo.{table}", column)).fetchone()[0] is not None


def migrate():
    """Добавляет новые колонки в уже созданную базу и переносит старые «заморозки» в таблицу freezes."""
    for table, col, ms, lite in schema.MIGRATIONS:
        if not has_column(table, col):
            _conn.cursor().execute(f"ALTER TABLE {'dbo.' if BACKEND != 'sqlite' else ''}{table} ADD "
                                   + (f"{col} {lite}" if BACKEND == "sqlite" else f"{col} {ms}"))
    _conn.commit()
    # старые абонементы уже идут: датой активации считаем их начало
    run("UPDATE memberships SET activated=start WHERE activated IS NULL AND activation='fixed'", ret_id=False)
    if has_column("memberships", "frozen_from"):          # старый формат: заморозка «с даты до сегодня»
        for m in q("SELECT id, frozen_from FROM memberships WHERE frozen_from IS NOT NULL"):
            days = max(1, (date.today() - date.fromisoformat(m["frozen_from"])).days)
            run("""INSERT INTO freezes(membership_id,date_from,date_to,days,free_days,paid_days,amount,pay,cash,card,created,created_by)
                   VALUES(?,?,?,?,?,0,0,'cash',0,0,?,?)""",
                (m["id"], m["frozen_from"], iso_today(), days, days, ts(), "миграция"), ret_id=False)
            run("UPDATE memberships SET frozen_from=NULL WHERE id=?", (m["id"],), ret_id=False)


def ping(n=15):
    """Среднее время одного простого запроса к серверу, мс (для диагностики скорости)."""
    import time
    t = time.perf_counter()
    for _ in range(n):
        q("SELECT 1 x")
    return (time.perf_counter() - t) / n * 1000


def iso_today():
    return date.today().strftime("%Y-%m-%d")


def list_drivers():
    try:
        return [d for d in _odbc().drivers() if "SQL Server" in d]
    except AppError:
        return []


def test_connection(cfg):
    """Проверка входа на сервер (без создания базы). Возвращает строку версии сервера."""
    pyodbc = _odbc()
    try:
        c = pyodbc.connect(conn_string(cfg, "master"), timeout=6)
        version = c.execute("SELECT @@VERSION").fetchone()[0].splitlines()[0]
        c.close()
        return version
    except pyodbc.Error as e:
        raise AppError(f"Не удалось подключиться: {e}")


def close():
    global _conn
    if _conn is not None:
        try:
            _conn.close()
        except Exception:
            pass
        _conn = None


def script(text):
    """Выполняет скрипт, разделённый строками GO."""
    for part in re.split(r"^\s*GO\s*$", text, flags=re.M | re.I):
        if part.strip():
            cur = _conn.cursor()
            cur.execute(part)
    _conn.commit()


# ---------- запросы ----------
def q(sql, args=(), limit=None):
    try:
        cur = _conn.cursor()
        cur.execute(translate(sql), tuple(args))
        return _rows(cur, limit)
    except Exception as e:
        if BACKEND == "mssql" and isinstance(e, _odbc().Error):
            raise AppError(f"Ошибка запроса SQL Server: {e}") from e
        raise


def q1(sql, args=()):
    r = q(sql, args, limit=1)
    return r[0] if r else None


def run(sql, args=(), ret_id=True):
    """Выполняет INSERT/UPDATE/DELETE. Для INSERT возвращает id новой строки."""
    sql = translate(sql)
    is_insert = ret_id and sql.lstrip().upper().startswith("INSERT")
    cur = _conn.cursor()
    new_id = None
    try:
        if is_insert and BACKEND != "sqlite":
            sql = re.sub(r"\)\s*VALUES", ") OUTPUT INSERTED.id VALUES", sql, count=1, flags=re.I)
            cur.execute(sql, tuple(args))
            new_id = int(cur.fetchone()[0])
        else:
            cur.execute(sql, tuple(args))
            if is_insert:
                new_id = cur.lastrowid
        if not _bulk:
            _conn.commit()
        return new_id
    except Exception as e:
        if BACKEND == "mssql" and isinstance(e, _odbc().Error):
            if not _bulk:
                _conn.rollback()
            raise AppError(f"Ошибка записи в SQL Server: {e}") from e
        raise


@contextlib.contextmanager
def bulk():
    """Группа записей одной транзакцией (быстрая загрузка демо-данных)."""
    global _bulk
    _bulk += 1
    try:
        yield
    except Exception:
        _bulk -= 1
        if not _bulk:
            _conn.rollback()                  # при ошибке ничего не записываем наполовину
        raise
    else:
        _bulk -= 1
        if not _bulk:
            _conn.commit()


# ---------- журнал и настройки ----------
def who(user):
    """Имя для отчётов: администратор всегда просто «Админ»."""
    if user is None:
        return "система"
    if isinstance(user, str):
        return user
    return "Админ" if user.get("role") == "admin" else user["name"]


def who_login(user):
    """«Админ · admin@fitcore.kz» — для журнала и запросов (логин различает нескольких админов)."""
    name = who(user)
    if isinstance(user, dict) and user.get("email"):
        name += f" · {user['email']}"
    return name


def log(user, action, details=""):
    """Запись в журнал (его видит только сисадмин)."""
    name = who_login(user)
    run("INSERT INTO history(ts,[user],action,details) VALUES(?,?,?,?)", (ts(), name, action, details))


def get_setting(key, default=""):
    r = q1("SELECT value FROM settings WHERE [key]=?", (key,))
    return r["value"] if r and r["value"] is not None else default


def set_setting(key, value):
    if q1("SELECT 1 x FROM settings WHERE [key]=?", (key,)):
        run("UPDATE settings SET value=? WHERE [key]=?", (value, key), ret_id=False)
    else:
        run("INSERT INTO settings([key],value) VALUES(?,?)", (key, value), ret_id=False)
