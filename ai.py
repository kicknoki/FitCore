"""ИИ-модуль: прогноз загрузки клуба по часам.

Модель — ансамбль kNN и сезонного среднего: для нужного дня недели берутся такие же дни
за последние недели, свежие недели получают больший вес (затухание), поверх
накладывается поправка на тренд (последние 14 дней к предыдущим 14). Отклонение по неделям показывает изменчивость.
Ошибка проверяется на прошлых днях с помощью MAPE.
"""
from datetime import timedelta

from . import db
from .util import AppError, pd, today, WEEKDAYS

HOURS = range(6, 23)


def daily_counts():
    """{дата: [посетителей в каждом из 24 часов]} — только завершённые дни."""
    out = {}
    for r in db.q("""SELECT DATE_OF(t_in) d, HOUR_OF(t_in) h, COUNT(*) n
                     FROM visits GROUP BY DATE_OF(t_in), HOUR_OF(t_in)"""):
        d = pd(r["d"])
        if d >= today():
            continue
        out.setdefault(d, [0] * 24)[r["h"]] = r["n"]
    return out


def _trend(counts, day):
    tot = lambda a, b: sum(sum(v) for d, v in counts.items() if day - timedelta(days=b) <= d < day - timedelta(days=a))
    # Не принимаем ещё не наступившие дни за нулевую посещаемость.
    day = max(d for d in counts if d < day) + timedelta(days=1)
    last, prev = tot(0, 14), tot(14, 28)
    return min(1.15, max(0.85, last / prev)) if prev else 1.0


def neighbors(counts, day, same):
    """kNN-регрессия. Признак дня — поток за предыдущую полную неделю.
    Для обучения запоминаем пары (прошлый поток, фактические входы по часам).
    При прогнозе на несколько дней используем последнюю доступную неделю.
    """
    def week_before(end):
        dates = [end - timedelta(days=i) for i in range(1, 8)]
        if all(d in counts for d in dates):
            return sum(sum(counts[d]) for d in dates)

    last = max(d for d in counts if d < day)
    target = week_before(last + timedelta(days=1))
    if target is None:
        return []
    samples = []
    for d in same:
        value = week_before(d)
        if value is not None:
            samples.append((abs(value - target), d))
    # При равных расстояниях сохраняется порядок от новых дат к старым.
    samples.sort(key=lambda pair: pair[0])
    return [d for _, d in samples[:3]] if len(samples) >= 3 else []


def forecast(counts, day, weeks=8, decay=0.8):
    same = sorted((d for d in counts if d < day and d.weekday() == day.weekday()
                   and sum(counts[d]) > 0 and (day - d).days <= weeks * 7), reverse=True)
    if not same:
        raise AppError("Недостаточно данных для прогноза: в базе нет истории посещений.")
    w = [decay ** i for i in range(len(same))]
    sw, trend = sum(w), _trend(counts, day)
    near = neighbors(counts, day, same)
    hours = {}
    for h in HOURS:
        vals = [counts[d][h] for d in same]
        mean = sum(a * b for a, b in zip(w, vals)) / sw
        sd = (sum(a * (b - mean) ** 2 for a, b in zip(w, vals)) / sw) ** 0.5
        m = mean * trend
        if near:
            # Три похожих дня дают половину оценки, вторая половина — сезонная.
            local = sum(counts[d][h] for d in near) / len(near)
            m = (local + m) / 2
        hours[h] = (m, max(0.0, m - sd), m + sd)
    total = sum(v[0] for v in hours.values())
    raw_avg = sum(sum(counts[d]) for d in same) / len(same)
    peak = sorted(hours, key=lambda h: -hours[h][0])[:3]
    low = [h for h in HOURS if 9 <= h <= 17 and hours[h][0] < 0.45 * hours[peak[0]][0]]
    diff = (total / raw_avg - 1) * 100 if raw_avg else 0
    explain = [
        f"Для прогноза взято {len(same)} прошлых дней недели «{WEEKDAYS[day.weekday()].lower()}»; "
        f"свежие недели весят больше (коэффициент затухания {decay}).",
        f"В такие дни обычно приходит около {raw_avg:.0f} человек; тренд последних двух недель "
        + ("растущий" if trend > 1.02 else "падающий" if trend < 0.98 else "ровный") + f" (×{trend:.2f}).",
        f"Самые загруженные часы: {', '.join(f'{h}:00' for h in sorted(peak))} — так было на прошлых неделях.",
    ]
    explain.insert(0, "kNN · 50% оценки дают три дня с похожим потоком за предыдущую неделю: "
                   + ", ".join(d.strftime("%d.%m") for d in near) if near else
                   "Мало полных недель для kNN. Используется сезонная оценка.")
    advice = [f"Пик в {peak[0]}:00 (самые загруженные часы: {', '.join(f'{h}:00' for h in sorted(peak))}): "
              "поставьте двух администраторов и закрепите свободных тренеров."]
    if low:
        advice.append(f"Спад в {low[0]}:00–{low[-1] + 1}:00: подходящее время для акций и групповых занятий.")
    if abs(diff) >= 8:
        advice.append(f"Ожидается на {abs(diff):.0f}% {'больше' if diff > 0 else 'меньше'} посетителей, чем в среднем.")
    return dict(neighbors=near, day=day, hours=hours, total=total, peak=peak, trend=trend, n_weeks=len(same),
                explain=explain, advice=advice)


def backtest(counts, days=14):
    """Средняя ошибка (MAPE, %) прогноза суммарной загрузки на последние дни."""
    errs = []
    for d in sorted(counts, reverse=True)[:days]:
        actual = sum(counts[d][h] for h in HOURS)
        if not actual:
            continue
        try:
            errs.append(abs(forecast(counts, d)["total"] - actual) / actual)
        except AppError:
            pass
    return sum(errs) / len(errs) * 100 if errs else None


LIMITS = [
    "Подсчитываются входы с 06:00 до 23:00. Один человек может войти несколько раз.",
    "Модель учитывает только день недели, время и недавний тренд — не знает о праздниках, погоде и акциях.",
    "Это оценка, а не гарантия: линии-«усы» на графике показывают типичный разброс.",
    "Чем меньше недель истории, тем менее надёжен прогноз (меньше 4 недель — только ориентир).",
    "Рекомендации — подсказки для администратора; решение всегда остаётся за человеком.",
]
