"""Бизнес-логика FitCore: клиенты, абонементы, оплата, визиты, шкафчики, тренеры, бар, файлы, отчёты."""
import json
from datetime import timedelta

from . import db
from .db import log, who
from .util import AppError, now, today, ts, iso, pd, pdt, fd, ftime, digits, norm_phone, PAY_RU, money

STATUS_RU = {"active": "Активен", "frozen": "Заморожен", "waiting": "Ждёт 1-го визита", "pending": "Ещё не начался",
             "expired": "Не активный", "closed": "Переоформлен"}
_ORDER = {"active": 0, "frozen": 1, "waiting": 2, "pending": 3, "expired": 4, "closed": 5}


# ================= оплата (наличные / карта / смешанная) =================
def split_payment(total, cash, card):
    """Проверяет оплату. Возвращает ('cash'|'card'|'mixed', наличные, карта)."""
    cash, card = int(cash or 0), int(card or 0)
    if cash < 0 or card < 0:
        raise AppError("Суммы оплаты не могут быть отрицательными.")
    if cash + card != total:
        raise AppError(f"Сумма оплаты ({money(cash + card)}) не равна стоимости ({money(total)}).")
    if cash and card:
        return "mixed", cash, card
    return ("cash" if cash or not total else "card"), cash, card


def pay_text(pay, cash, card):
    return f"Смешанная (нал. {money(cash)} + карта {money(card)})" if pay == "mixed" else PAY_RU[pay]


# ================= клиенты =================
def get_client(cid):
    return db.q1("SELECT * FROM clients WHERE id=?", (cid,))


def search_clients(text="", gender="", status=""):
    """Поиск по имени, телефону или номеру карты (QR = id клиента) + фильтры."""
    t = text.strip().lower()
    sql, args = "SELECT * FROM clients WHERE 1=1", []
    if t:
        sql += " AND (LOWER(fio) LIKE ? OR (?<>'' AND DIGITS(phone) LIKE ?) OR STR_OF(id)=?)"
        args += [f"%{t}%", digits(t), f"%{digits(t)}%", t]
    if gender:
        sql += " AND gender=?"
        args.append(gender)
    out, rows = [], db.q(sql, args)
    if not rows:
        return []
    bulk = memberships_bulk([c["id"] for c in rows] if len(rows) <= 500 else None)
    for c in rows:
        c["membership"] = _best(bulk.get(c["id"], []))
        st = c["membership"]["status"] if c["membership"] else None
        if status == "active" and st != "active":
            continue
        if status == "none" and st == "active":
            continue
        out.append(c)
    out.sort(key=lambda c: c["fio"].lower())
    return out


def save_client(fio, phone, gender, cid=None, user=None):
    fio = " ".join(fio.split())
    if len(fio.split()) < 2:
        raise AppError("Введите фамилию и имя клиента.")
    phone = norm_phone(phone)
    dup = db.q1("SELECT fio FROM clients WHERE phone=? AND id<>?", (phone, cid or 0))
    if dup:
        raise AppError(f"Клиент с таким телефоном уже есть: {dup['fio']}.")
    if cid:
        db.run("UPDATE clients SET fio=?, phone=?, gender=? WHERE id=?", (fio, phone, gender, cid))
        log(user, "Изменение клиента", fio)
        return cid
    cid = db.run("INSERT INTO clients(fio,phone,gender,created) VALUES(?,?,?,?)", (fio, phone, gender, ts()))
    log(user, "Новый клиент", fio)
    return cid


def delete_client(cid, user=None):
    _need_sysadmin(user)
    # Удаление связанных данных и запись в журнале должны завершиться вместе.
    with db.bulk():
        c = get_client(cid)
        db.run("DELETE FROM sessions WHERE client_id=?", (cid,))
        db.run("DELETE FROM files WHERE owner_type='client' AND owner_id=?", (cid,))
        for m in db.q("SELECT id FROM memberships WHERE client_id=?", (cid,)):
            db.run("DELETE FROM files WHERE owner_type='contract' AND owner_id=?", (m["id"],))
        db.run("DELETE FROM clients WHERE id=?", (cid,))
        log(user, "Удаление клиента", c["fio"] if c else str(cid))


def notes_of(cid):
    return db.q("SELECT * FROM notes WHERE client_id=? ORDER BY id DESC", (cid,))


def add_note(cid, text, user):
    if not text.strip():
        raise AppError("Введите текст заметки.")
    db.run("INSERT INTO notes(client_id,[text],author,created) VALUES(?,?,?,?)", (cid, text.strip(), who(user), ts()))


def del_note(nid):
    db.run("DELETE FROM notes WHERE id=?", (nid,))


# ================= файлы: фото клиентов и тренеров, страницы договоров =================
def set_photo(owner, oid, data, name="photo.jpg"):
    db.run("DELETE FROM files WHERE owner_type=? AND owner_id=?", (owner, oid))
    db.run("INSERT INTO files(owner_type,owner_id,name,mime,data,created) VALUES(?,?,?,?,?,?)",
           (owner, oid, name, "image/jpeg", data, ts()))


def get_photo(owner, oid):
    r = db.q1("SELECT data FROM files WHERE owner_type=? AND owner_id=?", (owner, oid))
    return r["data"] if r else None


def delete_photo(owner, oid):
    db.run("DELETE FROM files WHERE owner_type=? AND owner_id=?", (owner, oid))


def contract_files(mid):
    return db.q("SELECT id, name, data FROM files WHERE owner_type='contract' AND owner_id=? ORDER BY id", (mid,))


def delete_file(fid, user=None):
    db.run("DELETE FROM files WHERE id=?", (fid,))
    log(user, "Удалена страница договора", f"файл №{fid}")


# ================= абонементы =================
def _need_sysadmin(user):
    if not user or user.get("role") != "sysadmin":
        raise AppError("Это действие доступно только сисадмину. Отправьте запрос.")


def plans():
    return db.q("SELECT * FROM plans ORDER BY price")


def get_plan(pid):
    return db.q1("SELECT * FROM plans WHERE id=?", (pid,))


def save_plan(name, days, visits, price, with_trainer, freeze_days, free_reissues, freeze_price, reissue_price,
              time_limit, pid=None, user=None, activate_days=30):
    _need_sysadmin(user)
    name = name.strip()
    if not name:
        raise AppError("Введите название вида абонемента.")
    if days < 1 or price < 0 or min(freeze_days, free_reissues, freeze_price, reissue_price, visits) < 0:
        raise AppError("Срок должен быть не меньше 1 дня, остальные числа — не отрицательные.")
    if activate_days < 1:
        raise AppError("Срок активации — не меньше 1 дня.")
    vals = (name, days, visits, price, int(with_trainer), freeze_days, free_reissues, freeze_price, reissue_price,
            time_limit.strip(), activate_days)
    if pid:
        db.run("""UPDATE plans SET name=?,days=?,visits=?,price=?,with_trainer=?,freeze_days=?,free_reissues=?,
                  freeze_price=?,reissue_price=?,time_limit=?,activate_days=? WHERE id=?""", vals + (pid,))
    else:
        pid = db.run("""INSERT INTO plans(name,days,visits,price,with_trainer,freeze_days,free_reissues,freeze_price,
                        reissue_price,time_limit,activate_days) VALUES(?,?,?,?,?,?,?,?,?,?,?)""", vals)
    log(user, "Сохранён вид абонемента", f"{name}: {money(price)}, заморозка {freeze_days} дн., переоформлений {free_reissues}")
    return pid


def delete_plan(pid, user=None):
    _need_sysadmin(user)
    if db.q1("SELECT 1 x FROM memberships WHERE plan_id=?", (pid,)):
        raise AppError("Этот вид уже продавался — удалить нельзя. Можно изменить его параметры.")
    db.run("DELETE FROM plans WHERE id=?", (pid,))
    log(user, "Удалён вид абонемента", f"id={pid}")


def status_of(m, t=None):
    t = t or today()
    if m["closed_reason"]:
        return "closed"
    if m["activation"] == "first_visit" and not m["activated"]:
        return "waiting"                       # куплен, но ни разу не приходил
    if m.get("freeze_now"):
        return "frozen"
    if pd(m["end"]) < t:
        return "expired"
    if m["plan_visits"] and m["used"] >= m["plan_visits"]:
        return "expired"
    if pd(m["start"]) > t:
        return "pending"
    return "active"


def _enrich(m, fz):
    t = iso(today())
    m["freezes"] = fz
    m["freeze_now"] = next((f for f in fz if f["date_from"] <= t <= f["date_to"]), None)
    m["freeze_future"] = [f for f in fz if f["date_from"] > t]
    m["status"] = status_of(m)
    if m["status"] == "waiting":
        m["used"], m["first_visit"] = 0, None
    s, e = pd(m["start"]), pd(m["end"])
    m["total_days"] = (e - s).days + 1
    ahead = sum(f["days"] for f in m["freeze_future"])
    if m["status"] == "frozen":
        m["left"] = max(0, (e - pd(m["freeze_now"]["date_to"])).days)
    elif m["status"] == "active":
        m["left"] = max(0, (e - today()).days + 1 - ahead)
    elif m["status"] == "waiting":
        m["left"] = m["plan_days"]
    elif m["status"] == "pending":
        m["left"] = max(0, m["total_days"] - ahead)
    else:
        m["left"] = 0
    m["freeze_allowed"] = m["plan_freeze"] + m["bonus_freeze"]
    m["freeze_free_used"] = sum(f["free_days"] for f in fz)
    m["freeze_free_left"] = max(0, m["freeze_allowed"] - m["freeze_free_used"])
    m["freeze_total"] = sum(f["days"] for f in fz)
    m["reissue_free_left"] = max(0, m["plan_reissues"] + m["bonus_reissues"] - m["reissues_used"])
    return m


_USED = "(SELECT COUNT(*) FROM visits v WHERE v.client_id=m.client_id AND DATE_OF(v.t_in) BETWEEN m.start AND m.[end])"


_FIRST = "(SELECT MIN(v.t_in) FROM visits v WHERE v.client_id=m.client_id AND DATE_OF(v.t_in) BETWEEN m.start AND m.[end])"


def _msql(full=True):
    used = _USED if full else f"CASE WHEN p.visits>0 THEN {_USED} ELSE 0 END"
    first = _FIRST if full else "NULL"
    return f"""SELECT m.*, p.activate_days, p.name plan_name, p.days plan_days, p.visits plan_visits, p.freeze_days plan_freeze,
 p.free_reissues plan_reissues, p.freeze_price, p.reissue_price, p.time_limit, p.with_trainer, p.price plan_price,
 t.fio trainer_name, {used} used, {first} first_visit
 FROM memberships m JOIN plans p ON p.id=m.plan_id LEFT JOIN trainers t ON t.id=m.trainer_id """


def _group(rows):
    out = {}
    for f in rows:
        out.setdefault(f["membership_id"], []).append(f)
    return out


def memberships_of(cid, hidden=True):
    sql = _msql() + "WHERE m.client_id=? " + ("" if hidden else "AND m.hidden=0 ") + "ORDER BY m.start DESC, m.id DESC"
    fz = _group(db.q("""SELECT f.* FROM freezes f JOIN memberships m ON m.id=f.membership_id WHERE m.client_id=?
                        ORDER BY f.date_from""", (cid,)))
    return [_enrich(m, fz.get(m["id"], [])) for m in db.q(sql, (cid,))]


def memberships_bulk(cids=None):
    """Абонементы многих клиентов за 2 запроса (без цикла запросов): {client_id: [абонементы]}."""
    where = ""
    if cids is not None and 0 < len(cids) <= 500:
        where = "WHERE m.hidden=0 AND m.client_id IN (%s) " % ",".join(str(int(c)) for c in cids)
    else:
        where = "WHERE m.hidden=0 "
    fz = _group(db.q("SELECT * FROM freezes ORDER BY date_from"))
    out = {}
    for m in db.q(_msql(full=False) + where + "ORDER BY m.start DESC, m.id DESC"):
        out.setdefault(m["client_id"], []).append(_enrich(m, fz.get(m["id"], [])))
    return out


def _best(ms):
    return min(ms, key=lambda m: _ORDER[m["status"]]) if ms else None


def get_mship(mid):
    r = db.q1(_msql() + "WHERE m.id=?", (mid,))
    if not r:
        raise AppError("Абонемент не найден.")
    return _enrich(r, db.q("SELECT * FROM freezes WHERE membership_id=? ORDER BY date_from", (mid,)))


def current_membership(cid):
    return _best(memberships_of(cid, hidden=False))


def _insert_membership(cid, plan, trainer_id, start, price, cash, card, user, bonus_freeze=0, bonus_reissues=0,
                       reissues_used=0, activation="fixed"):
    pay, cash, card = split_payment(price, cash, card)
    if activation == "first_visit":
        start = today()                                           # срок начнёт идти с первого посещения
        activated, by = None, iso(today() + timedelta(days=plan["activate_days"]))
    else:
        activated, by = iso(start), None                          # активация с выбранной даты
    end = start + timedelta(days=plan["days"] - 1)
    return db.run("""INSERT INTO memberships(client_id,plan_id,trainer_id,start,[end],price,pay,cash,card,created,created_by,
                     bonus_freeze,bonus_reissues,reissues_used,activation,activated,activate_by)
                     VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (cid, plan["id"], trainer_id, iso(start), iso(end), price, pay, cash, card, ts(), who(user),
                   int(bonus_freeze), int(bonus_reissues), int(reissues_used), activation, activated, by)), pay


def sell_membership(cid, plan_id, trainer_id, start, price=None, cash=None, card=None, user=None,
                    signed=False, photos=(), bonus_freeze=0, bonus_reissues=0, reissues_used=0, activation="fixed"):
    plan = get_plan(plan_id)
    if not plan:
        raise AppError("Выберите вид абонемента.")
    if plan["with_trainer"] and not trainer_id:
        raise AppError("Для абонемента с тренером выберите тренера.")
    if bonus_freeze < 0 or bonus_reissues < 0:
        raise AppError("Подарочные дни и переоформления не могут быть отрицательными.")
    trainer_id = trainer_id if plan["with_trainer"] else None
    price = plan["price"] if price is None else int(price)
    if price < 0:
        raise AppError("Стоимость не может быть отрицательной.")
    if cash is None and card is None:
        card = price
    mid, pay = _insert_membership(cid, plan, trainer_id, start, price, cash, card, user, bonus_freeze, bonus_reissues,
                                  reissues_used, activation)
    gift = (f", подарок: заморозка +{bonus_freeze} дн., переоформлений +{bonus_reissues}" if bonus_freeze or bonus_reissues else "")
    how = ", активация первым посещением" if activation == "first_visit" else ""
    log(user, "Продажа абонемента", f"{get_client(cid)['fio']}: {plan['name']}, {money(price)} ({PAY_RU[pay]}){gift}{how}")
    if trainer_id and (signed or photos):
        set_contract(mid, True, user)
        for name, data in photos:
            add_contract_photo(mid, name, data, user)
    return mid


# ---------- заморозка с даты по дату ----------
def freeze_quote(m, d_from, d_to):
    """Расчёт заморозки: сколько дней бесплатно, сколько платно и новая дата окончания."""
    if m["status"] == "waiting":
        raise AppError("Абонемент ещё не активирован: он начнёт идти с первого посещения. Заморозка пока не нужна.")
    if m["status"] in ("expired", "closed"):
        raise AppError("Заморозить можно только действующий абонемент.")
    if d_from < today():
        raise AppError("Дата начала заморозки не может быть в прошлом.")
    if d_to < d_from:
        raise AppError("Дата окончания заморозки не может быть раньше даты начала.")
    if d_from > pd(m["end"]):
        raise AppError("Заморозка должна начинаться до окончания абонемента.")
    days = (d_to - d_from).days + 1
    if days > 120:
        raise AppError("Одна заморозка — не больше 120 дней.")
    for f in m["freezes"]:
        if not (d_to < pd(f["date_from"]) or d_from > pd(f["date_to"])):
            raise AppError(f"Эти даты пересекаются с другой заморозкой ({fd(f['date_from'])}–{fd(f['date_to'])}).")
    free = min(days, m["freeze_free_left"])
    paid = days - free
    return dict(days=days, free_days=free, paid_days=paid, amount=paid * m["freeze_price"],
                price_per_day=m["freeze_price"], new_end=pd(m["end"]) + timedelta(days=days))


def freeze(mid, d_from, d_to, cash=None, card=None, user=None):
    m = get_mship(mid)
    q = freeze_quote(m, d_from, d_to)
    if cash is None and card is None:
        card = q["amount"]
    pay, cash, card = split_payment(q["amount"], cash, card)
    db.run("""INSERT INTO freezes(membership_id,date_from,date_to,days,free_days,paid_days,amount,pay,cash,card,created,created_by)
              VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
           (mid, iso(d_from), iso(d_to), q["days"], q["free_days"], q["paid_days"], q["amount"], pay, cash, card, ts(), who(user)))
    db.run("UPDATE memberships SET [end]=? WHERE id=?", (iso(q["new_end"]), mid))
    log(user, "Заморозка абонемента", f"№{mid}: {fd(d_from)}–{fd(d_to)}, {q['days']} дн."
        + (f", платных {q['paid_days']} дн. = {money(q['amount'])} ({PAY_RU[pay]})" if q["amount"] else ""))
    return q


def cancel_freeze(fid, user=None):
    """Отмена будущей заморозки или досрочная разморозка. Неиспользованные дни возвращаются в срок абонемента."""
    f = db.q1("SELECT * FROM freezes WHERE id=?", (fid,))
    if not f:
        raise AppError("Заморозка не найдена.")
    t = today()
    if pd(f["date_to"]) < t:
        raise AppError("Эта заморозка уже закончилась.")
    m = get_mship(f["membership_id"])
    if pd(f["date_from"]) >= t:
        kept, new_to = 0, None
    else:
        new_to = t - timedelta(days=1)
        kept = (new_to - pd(f["date_from"])).days + 1
    cut = f["days"] - kept
    free_cut = min(cut, f["free_days"])
    paid_cut = cut - free_cut
    if kept <= 0:
        db.run("DELETE FROM freezes WHERE id=?", (fid,))
    else:
        db.run("UPDATE freezes SET date_to=?, days=?, free_days=?, paid_days=? WHERE id=?",
               (iso(new_to), kept, f["free_days"] - free_cut, f["paid_days"] - paid_cut, fid))
    db.run("UPDATE memberships SET [end]=? WHERE id=?", (iso(pd(m["end"]) - timedelta(days=cut)), m["id"]))
    log(user, "Заморозка отменена" if kept <= 0 else "Разморозка", f"№{m['id']}, возвращено дней: {cut}"
        + (" (оплата за платные дни не возвращается автоматически)" if f["amount"] and paid_cut else ""))
    return cut


def unfreeze(mid, user=None):
    m = get_mship(mid)
    if not m["freeze_now"]:
        raise AppError("Абонемент сейчас не заморожен.")
    return cancel_freeze(m["freeze_now"]["id"], user)


def toggle_hidden(mid, user=None):
    m = get_mship(mid)
    db.run("UPDATE memberships SET hidden=? WHERE id=?", (0 if m["hidden"] else 1, mid))
    log(user, "Показ абонемента" if m["hidden"] else "Скрытие абонемента", f"№{mid}")


# ---------- переоформление ----------
def reissue_quote(mid, plan_id):
    """Доплата = цена нового − неиспользованная часть старого; после бесплатных переоформлений добавляется сбор."""
    m = get_mship(mid)
    new = get_plan(plan_id)
    credit = round(m["price"] * m["left"] / max(1, m["total_days"]))
    diff = max(0, new["price"] - credit)
    fee = 0 if m["reissue_free_left"] > 0 else m["reissue_price"]
    return dict(diff=diff, fee=fee, total=diff + fee, free_left=m["reissue_free_left"])


def reissue_price(mid, plan_id):
    return reissue_quote(mid, plan_id)["total"]


def reissue(mid, plan_id, trainer_id, new_client_id, price, cash, card, user=None):
    m = get_mship(mid)
    if m["status"] not in ("active", "frozen", "pending", "waiting"):
        raise AppError("Переоформить можно только действующий абонемент.")
    plan = get_plan(plan_id)
    if plan["with_trainer"] and not trainer_id:
        raise AppError("Для абонемента с тренером выберите тренера.")
    split_payment(int(price), cash, card)          # проверяем оплату до любых изменений
    if m["freeze_now"]:
        cancel_freeze(m["freeze_now"]["id"], user)
    db.run("UPDATE memberships SET closed_reason=?, [end]=? WHERE id=?",
           (f"Переоформлен {fd(today())}", iso(min(today(), pd(m["end"]))), mid))
    new_id = sell_membership(new_client_id, plan_id, trainer_id if plan["with_trainer"] else None, today(), int(price),
                             cash, card, user, bonus_reissues=m["bonus_reissues"], reissues_used=m["reissues_used"] + 1)
    log(user, "Переоформление абонемента", f"№{mid} → №{new_id}")
    return new_id


# ---------- редактирование и удаление (только сисадмин) ----------
EDIT_LABELS = {"plan_id": "Вид абонемента", "trainer_id": "Тренер", "start": "Начало", "end": "Окончание", "price": "Стоимость",
               "cash": "Наличными", "card": "Картой", "bonus_freeze": "Подарок: дней заморозки", "bonus_reissues": "Подарок: переоформлений"}


def _norm(k, v):
    if k in ("start", "end"):
        return iso(v) if hasattr(v, "year") and not isinstance(v, str) else str(v)[:10]
    return v


def _show(k, v):
    if v is None or v == "":
        return "—"
    if k == "plan_id":
        p = get_plan(v)
        return p["name"] if p else f"№{v}"
    if k == "trainer_id":
        t = get_trainer(v)
        return t["fio"] if t else f"№{v}"
    if k in ("start", "end"):
        return fd(v)
    if k in ("price", "cash", "card"):
        return money(v)
    return str(v)


def edit_diff(m, fields):
    """Список (поле, было, станет) — только реально изменённые значения."""
    out = []
    for k, v in fields.items():
        old = m["plan_id"] if k == "plan_id" else m[k]
        if _norm(k, old) != _norm(k, v):
            out.append((EDIT_LABELS[k], _show(k, _norm(k, old)), _show(k, _norm(k, v))))
    return out


def edit_membership(mid, fields, user):
    _need_sysadmin(user)
    m = get_mship(mid)
    new = {k: _norm(k, fields.get(k, m["plan_id"] if k == "plan_id" else m[k])) for k in EDIT_LABELS}
    plan = get_plan(new["plan_id"])
    if not plan:
        raise AppError("Выберите вид абонемента.")
    if plan["with_trainer"] and not new["trainer_id"]:
        raise AppError("Для абонемента с тренером выберите тренера.")
    if not plan["with_trainer"]:
        new["trainer_id"] = None
    if pd(new["end"]) < pd(new["start"]):
        raise AppError("Дата окончания не может быть раньше даты начала.")
    if new["price"] < 0 or new["bonus_freeze"] < 0 or new["bonus_reissues"] < 0:
        raise AppError("Числа не могут быть отрицательными.")
    if "price" in fields and "cash" not in fields and "card" not in fields:
        new["cash"], new["card"] = 0, new["price"]
    pay, cash, card = split_payment(new["price"], new["cash"], new["card"])
    diff = edit_diff(m, fields)
    db.run("""UPDATE memberships SET plan_id=?,trainer_id=?,start=?,[end]=?,price=?,pay=?,cash=?,card=?,bonus_freeze=?,
              bonus_reissues=? WHERE id=?""",
           (new["plan_id"], new["trainer_id"], new["start"], new["end"], new["price"], pay, cash, card,
            new["bonus_freeze"], new["bonus_reissues"], mid))
    log(user, "Абонемент изменён", f"№{mid}: " + "; ".join(f"{a}: {b} → {c}" for a, b, c in diff))
    return diff


def delete_membership(mid, user):
    _need_sysadmin(user)
    m = get_mship(mid)
    db.run("DELETE FROM files WHERE owner_type='contract' AND owner_id=?", (mid,))
    db.run("DELETE FROM freezes WHERE membership_id=?", (mid,))
    db.run("DELETE FROM memberships WHERE id=?", (mid,))
    log(user, "Абонемент удалён", f"№{mid}: {m['plan_name']}, {get_client(m['client_id'])['fio']}, {money(m['price'])}")


# ---------- запросы админов ----------
def create_request(kind, mid, fields, reason, user):
    """Админ просит изменить или удалить абонемент; решает сисадмин."""
    if user.get("role") == "sysadmin":
        raise AppError("Сисадмин меняет и удаляет абонементы напрямую.")
    if kind not in ("edit", "delete"):
        raise AppError("Неизвестный тип запроса.")
    if len((reason or "").strip()) < 5:
        raise AppError("Опишите причину запроса (хотя бы несколько слов).")
    m = get_mship(mid)
    fields = {k: _norm(k, v) for k, v in (fields or {}).items()}
    if kind == "edit":
        fields = {k: v for k, v in fields.items() if _norm(k, m["plan_id"] if k == "plan_id" else m[k]) != v}
        if not fields:
            raise AppError("Вы ничего не изменили.")
    if db.q1("SELECT 1 x FROM requests WHERE membership_id=? AND kind=? AND status='new'", (mid, kind)):
        raise AppError("По этому абонементу уже есть такой запрос — дождитесь ответа сисадмина.")
    payload = dict(fields=fields, before={k: _norm(k, m["plan_id"] if k == "plan_id" else m[k]) for k in fields},
                   title=f"{m['plan_name']}, {money(m['price'])}")
    rid = db.run("""INSERT INTO requests(kind,membership_id,client_id,requested_by,reason,payload,status,created)
                    VALUES(?,?,?,?,?,?,'new',?)""",
                 (kind, mid, m["client_id"], db.who_login(user), reason.strip(), json.dumps(payload, ensure_ascii=False), ts()))
    log(user, "Запрос на удаление" if kind == "delete" else "Запрос на изменение", f"абонемент №{mid}: {reason.strip()}")
    return rid


def list_requests(user, status=""):
    sql, args = "SELECT r.*, c.fio FROM requests r JOIN clients c ON c.id=r.client_id WHERE 1=1", []
    if user.get("role") != "sysadmin":
        sql += " AND r.requested_by=?"
        args.append(db.who_login(user))
    if status:
        sql += " AND r.status=?"
        args.append(status)
    rows = db.q(sql + " ORDER BY CASE WHEN r.status='new' THEN 0 ELSE 1 END, r.id DESC", args)
    for r in rows:
        r["payload"] = json.loads(r["payload"] or "{}")
    return rows


def request_lines(r):
    p = r["payload"]
    if r["kind"] == "delete":
        return [("Удалить абонемент", p.get("title", ""), "—")]
    return [(EDIT_LABELS[k], _show(k, p["before"].get(k)), _show(k, v)) for k, v in p["fields"].items()]


def pending_requests_count():
    return db.q1("SELECT COUNT(*) n FROM requests WHERE status='new'")["n"]


def _resolve(rid, user, status, comment):
    db.run("UPDATE requests SET status=?, resolved_by=?, resolved_at=?, comment=? WHERE id=?",
           (status, db.who_login(user), ts(), (comment or "").strip(), rid))


def approve_request(rid, user, comment=""):
    _need_sysadmin(user)
    r = db.q1("SELECT * FROM requests WHERE id=?", (rid,))
    if not r or r["status"] != "new":
        raise AppError("Запрос уже обработан.")
    if not db.q1("SELECT 1 x FROM memberships WHERE id=?", (r["membership_id"],)):
        raise AppError("Этот абонемент уже удалён — запрос можно только отклонить.")
    p = json.loads(r["payload"] or "{}")
    if r["kind"] == "delete":
        delete_membership(r["membership_id"], user)
    else:
        edit_membership(r["membership_id"], p["fields"], user)
    _resolve(rid, user, "approved", comment)
    log(user, "Запрос одобрен", f"№{rid} от {r['requested_by']}")


def reject_request(rid, user, comment=""):
    _need_sysadmin(user)
    r = db.q1("SELECT * FROM requests WHERE id=?", (rid,))
    if not r or r["status"] != "new":
        raise AppError("Запрос уже обработан.")
    _resolve(rid, user, "rejected", comment)
    log(user, "Запрос отклонён", f"№{rid} от {r['requested_by']}")


def set_contract(mid, signed, user=None):
    m = get_mship(mid)
    if not m["trainer_id"]:
        raise AppError("Договор оформляется только для абонемента с тренером.")
    db.run("UPDATE memberships SET contract_signed=?, contract_date=? WHERE id=?",
           (1 if signed else 0, iso(today()) if signed else None, mid))
    log(user, "Договор подписан" if signed else "Отметка договора снята", f"абонемент №{mid}")


def add_contract_photo(mid, name, data, user=None):
    m = get_mship(mid)
    if not m["trainer_id"]:
        raise AppError("Договор прикрепляется только к абонементу с тренером.")
    if not data:
        raise AppError("Файл пустой.")
    fid = db.run("INSERT INTO files(owner_type,owner_id,name,mime,data,created) VALUES(?,?,?,?,?,?)",
                 ("contract", mid, name, "image/jpeg", data, ts()))
    if not m["contract_signed"]:
        set_contract(mid, True, user)
    log(user, "Страница договора добавлена", f"абонемент №{mid}")
    return fid


# ================= вход / выход / шкафчики =================
def close_stale_visits():
    """Вчерашние незакрытые посещения закрываем в 23:59 (клиент забыл «отметить выход»)."""
    for v in db.q("SELECT id, t_in FROM visits WHERE t_out IS NULL AND DATE_OF(t_in)<?", (iso(today()),)):
        db.run("UPDATE visits SET t_out=? WHERE id=?", (v["t_in"][:10] + " 23:59:00", v["id"]))


def activate_overdue():
    """Если клиент не пришёл вовремя, абонемент активируется сам в последний день срока активации."""
    for m in db.q("""SELECT m.id, m.activate_by, p.days FROM memberships m JOIN plans p ON p.id=m.plan_id
                     WHERE m.activation='first_visit' AND m.activated IS NULL AND m.activate_by<?""", (iso(today()),)):
        db.run("UPDATE memberships SET activated=?, start=?, [end]=? WHERE id=?",
               (m["activate_by"], m["activate_by"], iso(pd(m["activate_by"]) + timedelta(days=m["days"] - 1)), m["id"]))


def daily_tasks():
    close_stale_visits()
    activate_overdue()


def _activate(m, user):
    """Первое посещение запускает срок абонемента."""
    end = today() + timedelta(days=m["plan_days"] - 1)
    db.run("UPDATE memberships SET activated=?, start=?, [end]=? WHERE id=?", (iso(today()), iso(today()), iso(end), m["id"]))
    log(user, "Абонемент активирован", f"№{m['id']}: {fd(today())} — {fd(end)}")


def lockers():
    """Все шкафчики сразу: кто занял и с какого времени."""
    return db.q("""SELECT l.id, l.num, l.zone, l.broken, v.id vid, v.t_in, c.id cid, c.fio
                   FROM lockers l LEFT JOIN visits v ON v.locker_id=l.id AND v.t_out IS NULL
                   LEFT JOIN clients c ON c.id=v.client_id ORDER BY l.num""")


def _locker_free(lid):
    lk = db.q1("SELECT * FROM lockers WHERE id=?", (lid,))
    if not lk:
        raise AppError("Шкафчик не найден.")
    if lk["broken"]:
        raise AppError(f"Шкафчик № {lk['num']} не работает.")
    if db.q1("SELECT 1 x FROM visits WHERE locker_id=? AND t_out IS NULL", (lid,)):
        raise AppError(f"Шкафчик № {lk['num']} уже занят.")
    return lk


def _auto_locker(zone):
    return db.q1("""SELECT l.* FROM lockers l WHERE l.zone=? AND l.broken=0 AND NOT EXISTS
        (SELECT 1 FROM visits v WHERE v.locker_id=l.id AND v.t_out IS NULL) ORDER BY l.num""", (zone,))


def check_in(cid, user=None, locker_id=None):
    """Отмечает вход, выдаёт шкафчик (выбранный или первый свободный в нужной раздевалке). Возвращает его номер."""
    c = get_client(cid)
    if not c:
        raise AppError("Клиент не найден.")
    if db.q1("SELECT 1 x FROM visits WHERE client_id=? AND t_out IS NULL", (cid,)):
        raise AppError("Клиент уже находится в зале.")
    m = current_membership(cid)
    if not m or m["status"] not in ("active", "waiting"):
        why = {"frozen": "абонемент заморожен", "pending": "абонемент ещё не начал действовать",
               "expired": "абонемент закончился", "closed": "абонемент переоформлен"}.get(m["status"] if m else None,
                                                                                         "у клиента нет абонемента")
        raise AppError(f"Вход невозможен: {why}.")
    lk = _locker_free(locker_id) if locker_id else _auto_locker(c["gender"])
    with db.bulk():                                           # вход, активация и журнал — одной записью в базу
        vid = db.run("INSERT INTO visits(client_id,t_in,admin,locker_id) VALUES(?,?,?,?)",
                     (cid, ts(), who(user), lk["id"] if lk else None))
        if m["status"] == "waiting":
            _activate(m, user)
        log(user, "Вход клиента", c["fio"] + (f", шкафчик № {lk['num']}" if lk else ", без шкафчика"))
    check_in.last_visit = vid                                 # номер посещения — для кнопки «Отменить»
    return lk["num"] if lk else None


def check_out(vid, user=None):
    v = db.q1("SELECT v.t_out, c.fio FROM visits v JOIN clients c ON c.id=v.client_id WHERE v.id=?", (vid,))
    if not v or v["t_out"]:
        raise AppError("Посещение уже завершено.")
    with db.bulk():
        db.run("UPDATE visits SET t_out=? WHERE id=?", (ts(), vid))
        log(user, "Выход клиента", v["fio"])


def reopen_visit(vid, user=None):
    """Отмена случайного «STOP»: клиент снова в зале (шкафчик возвращается, если он ещё свободен)."""
    v = db.q1("SELECT * FROM visits WHERE id=?", (vid,))
    if not v or not v["t_out"]:
        raise AppError("Это посещение нельзя вернуть.")
    if db.q1("SELECT id FROM visits WHERE client_id=? AND t_out IS NULL", (v["client_id"],)):
        raise AppError("У клиента уже есть открытое посещение.")
    lock = v["locker_id"]
    if lock and db.q1("SELECT 1 x FROM visits WHERE locker_id=? AND t_out IS NULL", (lock,)):
        lock = None
    with db.bulk():
        db.run("UPDATE visits SET t_out=NULL, locker_id=? WHERE id=?", (lock, vid))
        log(user, "Выход отменён", f"посещение №{vid}")


def undo_check_in(vid, user=None):
    """Отмена случайного входа: посещение удаляется; если оно активировало абонемент, активация откатывается."""
    v = db.q1("SELECT * FROM visits WHERE id=?", (vid,))
    if not v or v["t_out"]:
        raise AppError("Это посещение уже нельзя отменить.")
    with db.bulk():
        db.run("DELETE FROM visits WHERE id=?", (vid,))
        for m in db.q("""SELECT m.id, m.created, p.days FROM memberships m JOIN plans p ON p.id=m.plan_id
                         WHERE m.client_id=? AND m.activation='first_visit' AND m.activated=?""",
                      (v["client_id"], v["t_in"][:10])):
            if not db.q1("SELECT 1 x FROM visits WHERE client_id=? AND DATE_OF(t_in)>=?", (v["client_id"], v["t_in"][:10])):
                start = pd(m["created"])
                db.run("UPDATE memberships SET activated=NULL, start=?, [end]=? WHERE id=?",
                       (iso(start), iso(start + timedelta(days=m["days"] - 1)), m["id"]))
        log(user, "Вход отменён", f"посещение №{vid}")


def visits_of(m):
    """Посещения за период абонемента: дата, начало, конец, длительность, шкафчик."""
    if m["status"] == "waiting":
        return []
    return db.q("""SELECT v.t_in, v.t_out, l.num locker FROM visits v LEFT JOIN lockers l ON l.id=v.locker_id
                   WHERE v.client_id=? AND DATE_OF(v.t_in) BETWEEN ? AND ? ORDER BY v.t_in""",
                (m["client_id"], m["start"], m["end"]))


def payments_of(m):
    """История платежей по абонементу: продажа и платные заморозки."""
    rows = [dict(ts=m["created"], kind="Продажа", amount=m["price"], pay=pay_text(m["pay"], m["cash"], m["card"]),
                 who=m["created_by"])]
    rows += [dict(ts=f["created"], kind=f"Платная заморозка, {f['paid_days']} дн.", amount=f["amount"],
                  pay=pay_text(f["pay"], f["cash"], f["card"]), who=f["created_by"]) for f in m["freezes"] if f["amount"]]
    return sorted(rows, key=lambda r: r["ts"])


def assign_locker(vid, lid, user=None):
    lk = _locker_free(lid)
    db.run("UPDATE visits SET locker_id=? WHERE id=? AND t_out IS NULL", (lid, vid))
    log(user, "Выдан шкафчик", f"№ {lk['num']}")


def release_locker(vid, user=None):
    db.run("UPDATE visits SET locker_id=NULL WHERE id=?", (vid,))
    log(user, "Шкафчик освобождён", f"посещение №{vid}")


def set_locker_broken(lid, broken, user=None):
    lk = db.q1("SELECT * FROM lockers WHERE id=?", (lid,))
    if broken and db.q1("SELECT 1 x FROM visits WHERE locker_id=? AND t_out IS NULL", (lid,)):
        raise AppError("Шкафчик занят клиентом — сначала освободите его.")
    db.run("UPDATE lockers SET broken=? WHERE id=?", (1 if broken else 0, lid))
    log(user, "Шкафчик не работает" if broken else "Шкафчик исправен", f"№ {lk['num']}")


def in_hall():
    out = db.q("""SELECT v.id vid, v.t_in, l.num locker, c.* FROM visits v JOIN clients c ON c.id=v.client_id
                  LEFT JOIN lockers l ON l.id=v.locker_id WHERE v.t_out IS NULL ORDER BY v.t_in""")
    bulk = memberships_bulk([d["id"] for d in out]) if out else {}
    for d in out:
        d["membership"] = _best(bulk.get(d["id"], []))
    return out


def counters():
    a = db.q1("SELECT COUNT(*) n FROM visits WHERE t_out IS NULL")["n"]
    b = db.q1("SELECT COUNT(*) n FROM visits WHERE DATE_OF(t_in)=?", (iso(today()),))["n"]
    return a, b


def expiring(days=3):
    """Абонементы, которые закончатся в ближайшие дни, — подсказка для экрана «Зал»."""
    last = today() + timedelta(days=days)
    soon = {c: m for c, ms in memberships_bulk().items() for m in [_best(ms)]
            if m and m["status"] == "active" and today() <= pd(m["end"]) <= last}
    if not soon:
        return []
    names = {c["id"]: c for c in db.q("SELECT * FROM clients")}
    return sorted(((names[c], m) for c, m in soon.items()), key=lambda x: x[1]["end"])


# ================= тренеры =================
def trainers():
    return db.q("SELECT * FROM trainers WHERE active=1 ORDER BY fio")


def get_trainer(tid):
    return db.q1("SELECT * FROM trainers WHERE id=?", (tid,))


def works_at(t, day, hm=None):
    if t["work_days"][day.weekday()] != "1":
        return False
    return hm is None or t["work_from"] <= hm < t["work_to"]


def trainer_status(t, at=None):
    """('free'|'busy'|'off', текст) — свободен ли тренер прямо сейчас."""
    at = at or now()
    hm, d = at.strftime("%H:%M"), iso(at.date())
    if not works_at(t, at.date(), hm):
        return "off", "Не на смене"
    cur = db.q1("""SELECT s.t_to, c.fio FROM sessions s JOIN clients c ON c.id=s.client_id
                   WHERE s.trainer_id=? AND s.[day]=? AND s.t_from<=? AND ?<s.t_to""", (t["id"], d, hm, hm))
    if cur:
        return "busy", f"Занят до {cur['t_to']} — {cur['fio']}"
    nxt = db.q1("SELECT t_from FROM sessions WHERE trainer_id=? AND [day]=? AND t_from>? ORDER BY t_from",
                (t["id"], d, hm))
    return "free", f"Свободен до {nxt['t_from'] if nxt else t['work_to']}"


def save_trainer(fio, phone, gender, experience, tags, education, achievements, work_days, work_from, work_to,
                 tid=None, user=None):
    fio = " ".join(fio.split())
    if len(fio.split()) < 2:
        raise AppError("Введите фамилию и имя тренера.")
    if work_from >= work_to:
        raise AppError("Конец смены должен быть позже её начала.")
    if "1" not in work_days:
        raise AppError("Выберите хотя бы один рабочий день.")
    phone = norm_phone(phone) if phone.strip() else ""
    tags = ", ".join(x.strip() for x in tags.replace(";", ",").split(",") if x.strip())
    vals = (fio, phone, tags, work_days, work_from, work_to, gender, int(experience), education.strip(), achievements.strip())
    if tid:
        db.run("""UPDATE trainers SET fio=?,phone=?,specialty=?,work_days=?,work_from=?,work_to=?,gender=?,
                  experience=?,education=?,achievements=? WHERE id=?""", vals + (tid,))
    else:
        tid = db.run("""INSERT INTO trainers(fio,phone,specialty,work_days,work_from,work_to,gender,experience,education,achievements)
                        VALUES(?,?,?,?,?,?,?,?,?,?)""", vals)
    log(user, "Сохранён тренер", fio)
    return tid


def delete_trainer(tid, user=None):
    t = get_trainer(tid)
    db.run("UPDATE trainers SET active=0 WHERE id=?", (tid,))
    db.run("DELETE FROM sessions WHERE trainer_id=? AND [day]>=?", (tid, iso(today())))
    log(user, "Тренер убран из списка", t["fio"])


def trainer_clients(tid):
    return db.q("""SELECT DISTINCT c.id, c.fio FROM memberships m JOIN clients c ON c.id=m.client_id
        WHERE m.trainer_id=? AND m.closed_reason IS NULL AND m.[end]>=? ORDER BY c.fio""", (tid, iso(today())))


def sessions_on(tid, day):
    return db.q("""SELECT s.*, c.fio, c.phone FROM sessions s JOIN clients c ON c.id=s.client_id
        WHERE s.trainer_id=? AND s.[day]=? ORDER BY s.t_from""", (tid, iso(day)))


def add_session(tid, cid, day, t_from, t_to, user=None):
    t = get_trainer(tid)
    if t_from >= t_to:
        raise AppError("Конец занятия должен быть позже начала.")
    if day < today():
        raise AppError("Нельзя записать клиента на прошедшую дату.")
    if not works_at(t, day) or not (t["work_from"] <= t_from and t_to <= t["work_to"]):
        raise AppError(f"Тренер не работает в это время (смена {t['work_from']}–{t['work_to']}).")
    if cid not in [c["id"] for c in trainer_clients(tid)]:
        raise AppError("У клиента нет действующего абонемента с этим тренером.")
    q = "SELECT 1 x FROM sessions WHERE {}=? AND [day]=? AND t_from<? AND ?<t_to"
    if db.q1(q.format("trainer_id"), (tid, iso(day), t_to, t_from)):
        raise AppError("Это время у тренера уже занято.")
    if db.q1(q.format("client_id"), (cid, iso(day), t_to, t_from)):
        raise AppError("У клиента в это время уже есть другое занятие.")
    sid = db.run("INSERT INTO sessions(trainer_id,client_id,[day],t_from,t_to) VALUES(?,?,?,?,?)",
                 (tid, cid, iso(day), t_from, t_to))
    log(user, "Запись на тренировку", f"{t['fio']}, {fd(day)} {t_from}")
    return sid


def delete_session(sid, user=None):
    db.run("DELETE FROM sessions WHERE id=?", (sid,))
    log(user, "Отмена тренировки", f"№{sid}")


def free_slots_bulk(tid, days):
    """Свободные часы тренера сразу за несколько дней: {день: ['10:00', ...]} — 2 запроса вместо десятков."""
    t = get_trainer(tid)
    rows = db.q("SELECT [day] d, t_from, t_to FROM sessions WHERE trainer_id=? AND [day]>=? AND [day]<=?",
                (tid, iso(min(days)), iso(max(days))))
    busy = {}
    for r in rows:
        busy.setdefault(r["d"], []).append((r["t_from"], r["t_to"]))
    out = {}
    for day in days:
        res = []
        if works_at(t, day):
            h = int(t["work_from"][:2])
            while f"{h:02d}:00" < t["work_to"]:
                a, b = f"{h:02d}:00", f"{h + 1:02d}:00"
                past = day == today() and a <= now().strftime("%H:%M")
                taken = any(f < b and a < e for f, e in busy.get(iso(day), []))
                if not taken and not past and b <= t["work_to"]:
                    res.append(a)
                h += 1
        out[day] = res
    return out


def free_slots(tid, day):
    return free_slots_bulk(tid, [day])[day]


# ================= бар =================
def products():
    return db.q("SELECT * FROM products ORDER BY name")


def add_product(name, price, user=None):
    name = name.strip()
    if not name or price <= 0:
        raise AppError("Введите название и цену больше нуля.")
    if db.q1("SELECT 1 x FROM products WHERE LOWER(name)=?", (name.lower(),)):
        raise AppError("Такой товар уже есть.")
    db.run("INSERT INTO products(name,price) VALUES(?,?)", (name, int(price)))
    log(user, "Новый товар бара", f"{name}, {money(price)}")


def sell(pid, qty, cash, card, user=None):
    p = db.q1("SELECT * FROM products WHERE id=?", (pid,))
    if not p:
        raise AppError("Выберите товар.")
    if qty < 1:
        raise AppError("Количество должно быть не меньше 1.")
    total = p["price"] * qty
    pay, cash, card = split_payment(total, cash, card)
    db.run("INSERT INTO sales(ts,product,qty,amount,pay,cash,card,admin) VALUES(?,?,?,?,?,?,?,?)",
           (ts(), p["name"], qty, total, pay, cash, card, who(user)))
    log(user, "Продажа в баре", f"{p['name']} × {qty} = {money(total)} ({PAY_RU[pay]})")


def sales_on(day):
    return db.q("SELECT * FROM sales WHERE DATE_OF(ts)=? ORDER BY ts", (iso(day),))


# ================= штрафы, расходы, касса и смена =================
EXPENSE_CATS = ["Аренда", "Зарплата", "Закупки", "Хозяйственные", "Реклама", "Прочее"]


def add_fine(cid, reason, amount, cash, card, user=None):
    """Штраф клиенту (потеря ключа, порча инвентаря и т.п.); деньги идут в кассу."""
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise AppError("Опишите причину штрафа.")
    if amount <= 0:
        raise AppError("Сумма штрафа должна быть больше нуля.")
    pay, cash, card = split_payment(int(amount), cash, card)
    db.run("INSERT INTO fines(ts,client_id,reason,amount,pay,cash,card,admin) VALUES(?,?,?,?,?,?,?,?)",
           (ts(), cid, reason, int(amount), pay, cash, card, who(user)))
    log(user, "Штраф", f"{reason}: {money(amount)} ({PAY_RU[pay]})")


def add_expense(category, comment, amount, pay, user=None):
    """Расход клуба: категория, сумма и чем оплачен."""
    if amount <= 0:
        raise AppError("Сумма расхода должна быть больше нуля.")
    if pay not in ("cash", "card"):
        raise AppError("Выберите, чем оплачен расход: наличными или картой.")
    db.run("INSERT INTO expenses(ts,category,comment,amount,pay,admin) VALUES(?,?,?,?,?,?)",
           (ts(), category, (comment or "").strip(), int(amount), pay, who(user)))
    log(user, "Расход", f"{category}: {money(amount)} ({PAY_RU[pay]})")


def close_shift(day, counted, comment, user=None):
    """Закрытие смены: сверяем наличные в кассе с тем, что должно быть по отчёту."""
    rep = day_report(day)
    expected = rep["cash_net"]
    diff = int(counted) - expected
    db.run("INSERT INTO shifts([day],closed_at,closed_by,cash_expected,cash_counted,diff,comment) VALUES(?,?,?,?,?,?,?)",
           (iso(day), ts(), db.who_login(user), expected, int(counted), diff, (comment or "").strip()))
    log(user, "Смена закрыта", f"{fd(day)}: ожидалось {money(expected)}, в кассе {money(counted)}, разница {money(diff)}")
    return diff


# ================= отчёты =================
def day_report(day):
    d = iso(day)
    visits = db.q("""SELECT v.*, c.fio, c.phone, l.num locker FROM visits v JOIN clients c ON c.id=v.client_id
                     LEFT JOIN lockers l ON l.id=v.locker_id WHERE DATE_OF(v.t_in)=? ORDER BY v.t_in""", (d,))
    ms = db.q("""SELECT m.created, m.price, m.pay, m.cash, m.card, m.created_by, c.fio, p.name [plan], t.fio trainer
        FROM memberships m JOIN clients c ON c.id=m.client_id JOIN plans p ON p.id=m.plan_id
        LEFT JOIN trainers t ON t.id=m.trainer_id WHERE DATE_OF(m.created)=? ORDER BY m.created""", (d,))
    bar = sales_on(day)
    frz = db.q("""SELECT f.created, f.days, f.paid_days, f.amount, f.pay, f.cash, f.card, f.created_by, c.fio, p.name [plan]
        FROM freezes f JOIN memberships m ON m.id=f.membership_id JOIN clients c ON c.id=m.client_id
        JOIN plans p ON p.id=m.plan_id WHERE DATE_OF(f.created)=? AND f.amount>0 ORDER BY f.created""", (d,))
    fines = db.q("""SELECT f.*, c.fio FROM fines f LEFT JOIN clients c ON c.id=f.client_id
                    WHERE DATE_OF(f.ts)=? ORDER BY f.ts""", (d,))
    exps = db.q("SELECT * FROM expenses WHERE DATE_OF(ts)=? ORDER BY ts", (d,))
    shifts = db.q("SELECT * FROM shifts WHERE [day]=? ORDER BY id DESC", (d,))
    hours = [0] * 24
    for v in visits:
        hours[int(v["t_in"][11:13])] += 1
    by_plan, by_prod = {}, {}
    for m in ms:
        x = by_plan.setdefault(m["plan"], [0, 0])
        x[0] += 1
        x[1] += m["price"]
    for s in bar:
        x = by_prod.setdefault(s["product"], [0, 0])
        x[0] += s["qty"]
        x[1] += s["amount"]
    sum_m, sum_b, sum_f = sum(m["price"] for m in ms), sum(s["amount"] for s in bar), sum(f["amount"] for f in frz)
    sum_fn, sum_e = sum(f["amount"] for f in fines), sum(e["amount"] for e in exps)
    exp_cash = sum(e["amount"] for e in exps if e["pay"] == "cash")
    cash = (sum(m["cash"] for m in ms) + sum(s["cash"] for s in bar) + sum(f["cash"] for f in frz)
            + sum(f["cash"] for f in fines))
    income = sum_m + sum_b + sum_f + sum_fn
    return dict(day=day, visits=visits, mships=ms, bar=bar, freezes=frz, sum_f=sum_f, hours=hours, by_plan=by_plan, by_prod=by_prod,
                fines=fines, expenses=exps, shifts=shifts, sum_fn=sum_fn, sum_e=sum_e, exp_cash=exp_cash, cash_net=cash - exp_cash,
                unique=len({v["client_id"] for v in visits}), total_visits=len(visits),
                new_clients=db.q1("SELECT COUNT(*) n FROM clients WHERE DATE_OF(created)=?", (d,))["n"],
                sum_m=sum_m, sum_b=sum_b, turnover=income, cash=cash, card=income - cash)


def _dur(v):
    if not v["t_out"]:
        return "в зале"
    m = int((pdt(v["t_out"]) - pdt(v["t_in"])).total_seconds() // 60)
    return f"{m // 60} ч {m % 60:02d} мин"


def report_tables(rep):
    """Все таблицы отчёта: [(название, заголовки, строки)] — для экспорта и писем."""
    p = rep
    summary = [["Дата", fd(p["day"])], ["Визитов", p["total_visits"]], ["Уникальных клиентов", p["unique"]],
               ["Новых клиентов", p["new_clients"]], ["Абонементы, сумма", money(p["sum_m"])],
               ["Бар, сумма", money(p["sum_b"])], ["Платные заморозки", money(p["sum_f"])], ["Штрафы", money(p["sum_fn"])],
               ["Оборот", money(p["turnover"])], ["Наличные", money(p["cash"])], ["Безналичные", money(p["card"])],
               ["Расходы", money(p["sum_e"])], ["Наличные в кассе после расходов", money(p["cash_net"])]]
    return [
        ("Итоги дня", ["Показатель", "Значение"], summary),
        ("Продано абонементов по видам", ["Абонемент", "Кол-во", "Сумма"],
         [[k, v[0], money(v[1])] for k, v in p["by_plan"].items()]),
        ("Бар: продано по товарам", ["Товар", "Кол-во", "Сумма"],
         [[k, v[0], money(v[1])] for k, v in p["by_prod"].items()]),
        ("Продажи бара", ["Время", "Товар", "Кол-во", "Сумма", "Оплата", "Админ"],
         [[ftime(s["ts"]), s["product"], s["qty"], money(s["amount"]), pay_text(s["pay"], s["cash"], s["card"]),
           s["admin"]] for s in p["bar"]]),
        ("Продажи абонементов", ["Время", "Клиент", "Абонемент", "Тренер", "Сумма", "Оплата", "Админ"],
         [[ftime(m["created"]), m["fio"], m["plan"], m["trainer"] or "—", money(m["price"]),
           pay_text(m["pay"], m["cash"], m["card"]), m["created_by"]] for m in p["mships"]]),
        ("Платные заморозки", ["Время", "Клиент", "Абонемент", "Платных дней", "Сумма", "Оплата", "Админ"],
         [[ftime(f["created"]), f["fio"], f["plan"], f["paid_days"], money(f["amount"]), pay_text(f["pay"], f["cash"], f["card"]),
           f["created_by"]] for f in p["freezes"]]),
        ("Штрафы", ["Время", "Клиент", "Причина", "Сумма", "Оплата", "Админ"],
         [[ftime(f["ts"]), f["fio"] or "—", f["reason"], money(f["amount"]), pay_text(f["pay"], f["cash"], f["card"]),
           f["admin"]] for f in p["fines"]]),
        ("Расходы", ["Время", "Категория", "Комментарий", "Сумма", "Оплата", "Админ"],
         [[ftime(e["ts"]), e["category"], e["comment"] or "—", money(e["amount"]), PAY_RU[e["pay"]], e["admin"]]
          for e in p["expenses"]]),
        ("Касса и смена", ["Закрыта", "Кем", "Ожидалось наличных", "Посчитано", "Разница", "Комментарий"],
         [[ftime(x["closed_at"]), x["closed_by"], money(x["cash_expected"]), money(x["cash_counted"]), money(x["diff"]),
           x["comment"] or "—"] for x in p["shifts"]]),
        ("История посещений", ["Клиент", "Телефон", "Шкафчик", "Вход", "Выход", "Длительность", "Админ"],
         [[v["fio"], v["phone"], v["locker"] or "—", ftime(v["t_in"]), ftime(v["t_out"]), _dur(v), v["admin"]]
          for v in p["visits"]]),
        ("Посещения по времени", ["Час", "Посетителей"],
         [[f"{h:02d}:00", n] for h, n in enumerate(p["hours"]) if n]),
    ]


def report_text(rep):
    lines = [f"Отчёт FitCore за {fd(rep['day'])}", ""]
    for title, head, rows in report_tables(rep)[:3]:
        lines.append(title)
        lines += ["  " + " | ".join(str(x) for x in r) for r in rows] or ["  —"]
        lines.append("")
    return "\n".join(lines)


def history(text="", action=""):
    sql, args = "SELECT * FROM history WHERE 1=1", []
    if action:
        sql += " AND action=?"
        args.append(action)
    if text.strip():
        sql += " AND (LOWER(details) LIKE ? OR LOWER([user]) LIKE ? OR LOWER(action) LIKE ?)"
        args += [f"%{text.strip().lower()}%"] * 3
    return db.q(sql + " ORDER BY id DESC", args, limit=1000)
