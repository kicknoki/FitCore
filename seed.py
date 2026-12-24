"""Демо-данные: вымышленные клиенты, тренеры, шкафчики, абонементы, 8 недель посещений, продажи бара."""
import random
from datetime import datetime, time, timedelta

from . import auth, db
from .util import now, today, ts, iso

M_FIRST = ["Данияр", "Аслан", "Ерлан", "Тимур", "Нурлан", "Артём", "Максим", "Руслан", "Алихан", "Дамир", "Санжар", "Игорь"]
F_FIRST = ["Айгерим", "Алия", "Мадина", "Динара", "Анастасия", "Екатерина", "Жанель", "Аружан", "Камила", "Сабина", "Милана", "Дарья"]
LAST_M = ["Мукашев", "Ахметов", "Ким", "Петров", "Смагулов", "Иванов", "Нурпеисов", "Кузнецов", "Оспанов", "Жумабеков", "Соколов", "Беков", "Абдрахманов", "Волков"]
LAST_F = ["Мукашева", "Ахметова", "Ким", "Петрова", "Смагулова", "Иванова", "Нурпеисова", "Кузнецова", "Оспанова", "Жумабекова", "Соколова", "Бекова", "Абдрахманова", "Волкова"]
# название, дней, посещений, цена, с тренером, беспл. дней заморозки, время, беспл. переоформлений, платная заморозка за день, платное переоформление
PLANS = [("Разовое посещение", 1, 1, 2500, 0, 0, "Дневной до 17:00", 0, 0, 0),
         ("Месяц универсальный", 30, 0, 15000, 0, 5, "Универсальный до 23:00", 0, 500, 3000),
         ("3 месяца универсальный", 90, 0, 36000, 0, 10, "Универсальный до 23:00", 1, 500, 3000),
         ("Год универсальный", 365, 0, 90000, 0, 30, "Универсальный до 23:00", 2, 400, 3000),
         ("Персональный 8 тренировок", 30, 0, 48000, 1, 7, "По записи тренера", 1, 700, 5000),
         ("Персональный 12 тренировок", 45, 0, 66000, 1, 10, "По записи тренера", 1, 700, 5000)]
# ФИО, пол, стаж, специализации, образование и сертификаты, достижения, рабочие дни, смена с/до
TRAINERS = [
    ("Ермек Базарбаев", "М", 8, "силовые, набор массы, пауэрлифтинг", "КазАСТ, физическая культура; сертификат NASM-CPT",
     "КМС по пауэрлифтингу; подготовил более 30 клиентов к соревнованиям", "1111100", "08:00", "16:00"),
    ("Алина Ким", "Ж", 6, "похудение, функциональный тренинг, кардио", "Сертификат ACE; курс нутрициологии",
     "Помогла более 100 клиентам снизить вес; специалист по женскому фитнесу", "1011101", "10:00", "19:00"),
    ("Тимур Оспанов", "М", 10, "кроссфит, выносливость, бокс", "CrossFit Level 2 Trainer; курс спортивной подготовки",
     "Призёр республиканских соревнований по кроссфиту", "0111110", "12:00", "21:00"),
    ("Мария Волкова", "Ж", 9, "реабилитация спины, лфк, йога, растяжка, осанка",
     "КазАСТ; сертификат ЛФК и реабилитации; Instructor Hatha Yoga 200 ч",
     "Мастер спорта по художественной гимнастике; работала с клиентами после травм позвоночника и колена",
     "1110110", "09:00", "17:00"),
    ("Данияр Сатыбалды", "М", 5, "бокс, кардио, выносливость", "Тренер по боксу, II категория",
     "Чемпион города по боксу среди любителей", "1101101", "14:00", "22:00"),
    ("Дана Серикова", "Ж", 4, "пилатес, гибкость, растяжка, женский фитнес", "Сертификат Pilates Mat; курс «Фитнес после родов»",
     "Ведёт мягкие программы для начинающих и клиентов 40+", "1111010", "11:00", "20:00"),
]
PRODUCTS = [("Вода 1л", 380), ("Вода 0,5л", 230), ("Изотоник", 700), ("Протеиновый батончик", 650),
            ("Кофе", 500), ("Протеин (порция)", 900), ("Энергетик", 800)]
WD_HOURS = {6: 2, 7: 8, 8: 10, 9: 6, 10: 4, 11: 3, 12: 4, 13: 4, 14: 3, 15: 3, 16: 5, 17: 9, 18: 14, 19: 15, 20: 12, 21: 7, 22: 2}
WE_HOURS = {9: 4, 10: 8, 11: 10, 12: 10, 13: 8, 14: 6, 15: 5, 16: 5, 17: 4, 18: 3, 19: 2}


def _pay(rnd, total):
    """Случайная оплата: наличные / карта / смешанная -> (pay, cash, card)."""
    r = rnd.random()
    if r < 0.15 and total >= 1000:
        cash = round(total * rnd.uniform(0.2, 0.6) / 50) * 50
        return "mixed", cash, total - cash
    return ("cash", total, 0) if r < 0.45 else ("card", 0, total)


def seed_demo():
    if db.q1("SELECT COUNT(*) c FROM users")["c"]:
        return
    with db.bulk():
        _seed()


def _seed():
    rnd, n, t0 = random.Random(7), now(), today()
    auth.create_user("Сисадмин Проверяющий", "sysadmin@fitcore.kz", "Sysadmin2026", "sysadmin")
    auth.create_user("Админ", "admin@fitcore.kz", "Admin2026", "admin")
    for p in PLANS:
        db.run("""INSERT INTO plans(name,days,visits,price,with_trainer,freeze_days,time_limit,free_reissues,freeze_price,reissue_price)
                  VALUES(?,?,?,?,?,?,?,?,?,?)""", p)
    for t in TRAINERS:
        db.run("""INSERT INTO trainers(fio,gender,experience,specialty,education,achievements,work_days,work_from,work_to)
                  VALUES(?,?,?,?,?,?,?,?,?)""", t)
    for p in PRODUCTS:
        db.run("INSERT INTO products(name,price) VALUES(?,?)", p)
    for num in range(1, 49):
        db.run("INSERT INTO lockers(num,zone,broken) VALUES(?,?,?)", (num, "М" if num <= 24 else "Ж", 1 if num in (7, 19) else 0))
    lockers = {z: [r["id"] for r in db.q("SELECT id FROM lockers WHERE zone=? AND broken=0 ORDER BY num", (z,))] for z in "МЖ"}
    # клиенты
    names, cids, gender = set(), [], {}
    while len(cids) < 120:
        g = rnd.choice("МЖ")
        fio = f"{rnd.choice(LAST_M if g == 'М' else LAST_F)} {rnd.choice(M_FIRST if g == 'М' else F_FIRST)}"
        phone = f"+7 (700) 555-{rnd.randint(10, 99)}-{rnd.randint(10, 99)}"
        if fio in names or db.q1("SELECT 1 x FROM clients WHERE phone=?", (phone,)):
            continue
        names.add(fio)
        created = ts(datetime.combine(t0 - timedelta(days=rnd.randint(0 if len(cids) > 115 else 20, 200)),
                                      time(rnd.randint(8, 20), rnd.randint(0, 59))))
        cid = db.run("INSERT INTO clients(fio,phone,gender,created) VALUES(?,?,?,?)", (fio, phone, g, created))
        cids.append(cid)
        gender[cid] = g
    # абонементы
    tids = [r["id"] for r in db.q("SELECT id FROM trainers ORDER BY id")]
    pl = {r["id"]: r for r in db.q("SELECT * FROM plans")}
    pids, pers = list(pl), 0
    for i, cid in enumerate(cids):
        if i < 100:
            pid = rnd.choices(pids[1:], [0.3, 0.2, 0.1, 0.15, 0.25])[0]
            p = pl[pid]
            start = t0 - timedelta(days=rnd.randint(0, p["days"] - 3))
            _add_ms(rnd, cid, pid, p, start, tids[pers % len(tids)] if p["with_trainer"] else None, n)
            pers += p["with_trainer"]
        if i >= 90 or rnd.random() < 0.4:
            p = pl[pids[rnd.choice([0, 1, 2])]]
            _add_ms(rnd, cid, p["id"], p, t0 - timedelta(days=rnd.randint(120, 260)), None, n)
    for i, r in enumerate(db.q("SELECT id, [end] e FROM memberships WHERE plan_id IN (2,3) AND [end]>=? AND start<?",
                               (iso(t0), iso(t0)), limit=3)):
        days = 7 if i < 2 else 5                      # две заморозки идут сейчас, одна запланирована
        a = t0 - timedelta(days=2) if i < 2 else t0 + timedelta(days=6)
        db.run("""INSERT INTO freezes(membership_id,date_from,date_to,days,free_days,paid_days,amount,pay,cash,card,created,created_by)
                  VALUES(?,?,?,?,?,0,0,'cash',0,0,?,?)""",
               (r["id"], iso(a), iso(a + timedelta(days=days - 1)), days, days, ts(n), "Админ"))
        db.run("UPDATE memberships SET [end]=? WHERE id=?", (iso(datetime.fromisoformat(r["e"]).date() + timedelta(days=days)), r["id"]))
    # три абонемента куплены, но клиент ещё не приходил: активируются первым посещением
    for cid in cids[100:103]:
        p = pl[pids[1]]
        pay, cash, card = _pay(rnd, p["price"])
        db.run("""INSERT INTO memberships(client_id,plan_id,start,[end],price,pay,cash,card,created,created_by,activation,activate_by)
                  VALUES(?,?,?,?,?,?,?,?,?,?,'first_visit',?)""",
               (cid, p["id"], iso(t0), iso(t0 + timedelta(days=p["days"] - 1)), p["price"], pay, cash, card, ts(n), "Админ",
                iso(t0 + timedelta(days=30))))
    # расходы и штрафы за сегодня
    for cat, com, amt, pay in (("Закупки", "Вода для бара", 12000, "cash"), ("Хозяйственные", "Моющие средства", 5400, "card")):
        db.run("INSERT INTO expenses(ts,category,comment,amount,pay,admin) VALUES(?,?,?,?,?,?)", (ts(n), cat, com, amt, pay, "Админ"))
    db.run("INSERT INTO fines(ts,client_id,reason,amount,pay,cash,card,admin) VALUES(?,?,?,?,?,?,?,?)",
           (ts(n), cids[5], "Потеря ключа от шкафчика", 3000, "cash", 3000, 0, "Админ"))
    # посещения за 8 недель (у тех, кто сейчас в зале, — шкафчик)
    pool, busy = cids[:100], set()
    for back in range(56, -1, -1):
        day = t0 - timedelta(days=back)
        wk = day.weekday() >= 5
        k = 0.85 + 0.2 * (56 - back) / 56
        total = int(rnd.gauss(34 if wk else 55, 5) * k * (0.8 if day.weekday() == 6 else 1))
        hw = WE_HOURS if wk else WD_HOURS
        for _ in range(total):
            h = rnd.choices(list(hw), list(hw.values()))[0]
            t_in = datetime.combine(day, time(h, rnd.randint(0, 59), rnd.randint(0, 59)))
            if t_in > n:
                continue
            t_out = t_in + timedelta(minutes=rnd.randint(50, 110))
            cid, lk, out = rnd.choice(pool), None, ts(t_out)
            if t_out > n:
                out = None
                free = [x for x in lockers[gender[cid]] if x not in busy]
                if free:
                    lk = free[0]
                    busy.add(lk)
            db.run("INSERT INTO visits(client_id,t_in,t_out,admin,locker_id) VALUES(?,?,?,?,?)",
                   (cid, ts(t_in), out, "Админ", lk))
    # продажи бара
    for back in range(14, -1, -1):
        day = t0 - timedelta(days=back)
        for _ in range(rnd.randint(6, 14)):
            pn, pr = rnd.choice(PRODUCTS)
            t = datetime.combine(day, time(rnd.randint(7, 21), rnd.randint(0, 59), rnd.randint(0, 59)))
            if t > n:
                continue
            q = rnd.choice([1, 1, 1, 2])
            pay, cash, card = _pay(rnd, pr * q)
            db.run("INSERT INTO sales(ts,product,qty,amount,pay,cash,card,admin) VALUES(?,?,?,?,?,?,?,?)",
                   (ts(t), pn, q, pr * q, pay, cash, card, "Админ"))
    # тренировки на неделю вперёд
    for tid in tids:
        t = db.q1("SELECT * FROM trainers WHERE id=?", (tid,))
        cl = [r["id"] for r in db.q("SELECT DISTINCT client_id id FROM memberships WHERE trainer_id=?", (tid,))]
        for off in range(7):
            day = t0 + timedelta(days=off)
            if t["work_days"][day.weekday()] != "1" or not cl:
                continue
            hrs = list(range(int(t["work_from"][:2]), int(t["work_to"][:2])))
            for h in rnd.sample(hrs, min(len(hrs), rnd.randint(2, 4))):
                if off == 0 and f"{h:02d}:00" <= n.strftime("%H:%M") and rnd.random() < 0.6:
                    continue
                db.run("INSERT INTO sessions(trainer_id,client_id,[day],t_from,t_to) VALUES(?,?,?,?,?)",
                       (tid, rnd.choice(cl), iso(day), f"{h:02d}:00", f"{h + 1:02d}:00"))
    db.log("система", "Загружены демо-данные")


def _add_ms(rnd, cid, pid, p, start, trainer, n):
    created = min(datetime.combine(start, time(rnd.randint(8, 20), rnd.randint(0, 59))), n)
    pay, cash, card = _pay(rnd, p["price"])
    signed = 1 if trainer and rnd.random() < 0.7 else 0
    gift = rnd.random() < 0.15                         # иногда к абонементу дарят заморозку и переоформление
    db.run("""INSERT INTO memberships(client_id,plan_id,trainer_id,start,[end],price,pay,cash,card,created,created_by,
              contract_signed,contract_date,bonus_freeze,bonus_reissues) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
           (cid, pid, trainer, iso(start), iso(start + timedelta(days=p["days"] - 1)), p["price"], pay, cash, card,
            ts(created), "Админ", signed, iso(start) if signed else None, 5 if gift else 0, 1 if gift else 0))


def seed_minimal():
    """Пустая база: только учётные записи, виды абонементов, шкафчики и товары бара (без клиентов)."""
    if db.q1("SELECT COUNT(*) c FROM users")["c"]:
        return
    with db.bulk():
        auth.create_user("Сисадмин Проверяющий", "sysadmin@fitcore.kz", "Sysadmin2026", "sysadmin")
        auth.create_user("Админ", "admin@fitcore.kz", "Admin2026", "admin")
        for p in PLANS:
            db.run("""INSERT INTO plans(name,days,visits,price,with_trainer,freeze_days,time_limit,free_reissues,freeze_price,reissue_price)
                  VALUES(?,?,?,?,?,?,?,?,?,?)""", p)
        for p in PRODUCTS:
            db.run("INSERT INTO products(name,price) VALUES(?,?)", p)
        for num in range(1, 49):
            db.run("INSERT INTO lockers(num,zone,broken) VALUES(?,?,0)", (num, "М" if num <= 24 else "Ж"))
