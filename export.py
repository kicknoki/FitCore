"""Экспорт отчётов в CSV (открывается в Excel) и HTML (для печати)."""
import csv
import html


def export_csv(path, tables):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        for title, head, rows in tables:
            w.writerow([title])
            w.writerow(head)
            w.writerows(rows)
            w.writerow([])


def export_html(path, title, tables):
    parts = [f"<!doctype html><meta charset='utf-8'><title>{html.escape(title)}</title>"
             "<style>body{font-family:Segoe UI,Arial;margin:30px;color:#1b2250}h1{color:#26336b}"
             "table{border-collapse:collapse;margin:8px 0 24px}td,th{border:1px solid #cfd5ec;padding:5px 10px}"
             "th{background:#e8ebf7}</style>", f"<h1>{html.escape(title)}</h1>"]
    for t, head, rows in tables:
        parts.append(f"<h3>{html.escape(t)}</h3><table><tr>" + "".join(f"<th>{html.escape(str(h))}</th>" for h in head) + "</tr>")
        for r in rows:
            parts.append("<tr>" + "".join(f"<td>{html.escape(str(c))}</td>" for c in r) + "</tr>")
        parts.append("</table>")
        if not rows:
            parts.append("<p>Нет данных</p>")
    with open(path, "w", encoding="utf-8") as f:
        f.write("".join(parts))


def export_any(path, title, tables):
    if path.lower().endswith(".csv"):
        export_csv(path, tables)
    else:
        export_html(path, title, tables)
