"""Отчёт по статистике игры (таблица events).

    python report.py scores-backup.db                  # все версии
    python report.py scores-backup.db --version 0.48.0 # только эта версия игры

Базу брать копией с сервера (docs/server.md, шаг 8), не с работающего сервера.
"""
import argparse
import sqlite3
from statistics import median

SHORT_QUIT = 15   # брошенный забег короче стольких секунд не считается: обычно это случайный клик после смерти, сразу начавший новый забег
SHORT_RUNS = f"SELECT run FROM events WHERE type = 'end' AND json_extract(data, '$.result') = 'quit' AND t < {SHORT_QUIT}"

# снаряды монстров: kind → кто стреляет
SHOTS = {'shot_arrow': 'elf (arrow)', 'shot_snow': 'thrower/giant (snowball)', 'shot_shard': 'queen (shard)', 'shot_nut': 'nutcracker (nut)'}


def table(title, head, rows):
    print(f'\n== {title} ==')
    if not rows:
        print('(нет данных)')
        return
    rows = [[str(c) for c in r] for r in rows]
    w = [max(len(x) for x in col) for col in zip(head, *rows)]
    for r in [head, ['-' * n for n in w], *rows]:
        print('  '.join(c.ljust(n) for c, n in zip(r, w)))


def pct(a, b):
    return f'{100 * a / b:.0f}%' if b else '-'


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('db')
    ap.add_argument('--version')
    a = ap.parse_args()
    # json_each тоже даёт столбцы type и data: поэтому везде events.type, events.data
    con = sqlite3.connect(f'file:{a.db}?mode=ro', uri=True)
    ver = 'AND events.version = ?' if a.version else ''
    ver += f' AND (events.run IS NULL OR events.run NOT IN ({SHORT_RUNS}))'
    p = (a.version,) if a.version else ()

    def q(sql, *args):
        return con.execute(sql.replace('{ver}', ver), (*args, *p)).fetchall()

    print(f'Версия: {a.version or "все"}')
    short = con.execute(f"SELECT COUNT(*) FROM events WHERE run IN ({SHORT_RUNS})" + (' AND version = ?' if a.version else '') + " AND type = 'end'", p).fetchone()[0]
    print(f'Не считаются брошенные забеги короче {SHORT_QUIT} с: {short}')

    # 1. воронка: открыли игру → начали забег → закончили забег
    n = {t: q(f"SELECT COUNT(DISTINCT player) FROM events WHERE type = ? {{ver}}", t)[0][0] for t in ('visit', 'start', 'end')}
    days = q("SELECT COUNT(*) FROM (SELECT player FROM events WHERE type = 'start' {ver} GROUP BY player HAVING COUNT(DISTINCT substr(created, 1, 10)) >= 2)")[0][0]
    table('Игроки (браузеры)', ['открыли игру', 'начали забег', 'закончили забег', 'играли в 2+ разных дня'],
          [[n['visit'], f"{n['start']} ({pct(n['start'], n['visit'])})", n['end'], f"{days} ({pct(days, n['start'])})"]])

    # 2. забеги по режимам
    ends = q("SELECT mode, json_extract(data, '$.result'), wave, t FROM events WHERE type = 'end' {ver}")
    rows = []
    for m in ('easy', 'standard', 'hardcore', 'ultra'):
        e = [x for x in ends if x[0] == m]
        if not e:
            continue
        res = [x[1] for x in e]
        rows.append([m, len(e), res.count('win'), res.count('death'), res.count('quit'),
                     median(x[2] for x in e), f'{median(x[3] for x in e) / 60:.1f}'])
    table('Забеги', ['режим', 'всего', 'победы', 'гибель', 'бросили', 'медиана волны', 'медиана минут'], rows)

    # 3. на какой волне погибают
    rows = q("SELECT mode, wave, COUNT(*) FROM events WHERE type = 'end' AND json_extract(data, '$.result') = 'death' {ver} GROUP BY mode, wave ORDER BY mode, wave")
    by_mode = {}
    for m, w, c in rows:
        by_mode.setdefault(m, []).append(f'{w}:{c}')
    table('Гибель по волнам (волна:сколько)', ['режим', 'волны'], [[m, ' '.join(v)] for m, v in by_mode.items()])

    # 4. кто ранит и кто добивает
    hits = dict(q("SELECT json_extract(data, '$.by'), COUNT(*) FROM events WHERE type = 'hit' {ver} GROUP BY 1"))
    kills = dict(q("SELECT json_extract(data, '$.by'), COUNT(*) FROM events WHERE type = 'end' AND json_extract(data, '$.result') = 'death' {ver} GROUP BY 1"))
    th, tk = sum(hits.values()), sum(kills.values())
    rows = sorted(([SHOTS.get(k, k), h, pct(h, th), kills.get(k, 0), pct(kills.get(k, 0), tk)] for k, h in hits.items()), key=lambda r: -r[1])
    table('Кто ранит Санту', ['кто', 'ранений', 'доля', 'последний удар', 'доля'], rows)

    # 5. улучшения: как часто берут, когда предлагают (только обычный выбор из 4 шаров)
    offered = dict(q("SELECT o.value, COUNT(*) FROM events, json_each(events.data, '$.offer') AS o WHERE events.type = 'pick' AND json_extract(events.data, '$.free') = 0 {ver} GROUP BY 1"))
    picked = dict(q("SELECT json_extract(data, '$.k'), COUNT(*) FROM events WHERE type = 'pick' AND json_extract(data, '$.free') = 0 {ver} GROUP BY 1"))
    free = dict(q("SELECT json_extract(data, '$.k'), COUNT(*) FROM events WHERE type = 'pick' AND json_extract(data, '$.free') = 1 {ver} GROUP BY 1"))
    rows = sorted(([k, o, picked.get(k, 0), pct(picked.get(k, 0), o), free.get(k, 0)] for k, o in offered.items()),
                  key=lambda r: -(r[2] / r[1]))
    table('Улучшения (из 4 шаров; случайный выбор дал бы 25%)', ['улучшение', 'предложено', 'взяли', 'доля', 'взяли за босса'], rows)

    # 6. оружие: сколько времени в руках
    wsec = dict(q("SELECT w.key, SUM(w.value) FROM events, json_each(events.data, '$.weapons') AS w WHERE events.type = 'end' {ver} GROUP BY 1"))
    tw = sum(wsec.values())
    table('Оружие в руках', ['оружие', 'минут', 'доля'], [[k, f'{s / 60:.1f}', pct(s, tw)] for k, s in sorted(wsec.items(), key=lambda x: -x[1])])


if __name__ == '__main__':
    main()
