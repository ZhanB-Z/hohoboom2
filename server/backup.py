"""Копия базы рекордов: python backup.py <база> <папка для копий> [сколько дней хранить]

Копию делает сама SQLite (backup API): она целая, даже если в этот момент кто-то пишет в базу.
Старые копии удаляются.
"""
import datetime
import pathlib
import sqlite3
import sys
import time

src, dst = sys.argv[1], pathlib.Path(sys.argv[2])
keep_days = int(sys.argv[3]) if len(sys.argv) > 3 else 14
dst.mkdir(parents=True, exist_ok=True)
out = dst / f'scores-{datetime.date.today()}.db'

s, d = sqlite3.connect(src), sqlite3.connect(out)
try:
    s.backup(d)
finally:
    s.close()
    d.close()

cutoff = time.time() - keep_days * 86400
for f in dst.glob('scores-*.db'):
    if f.stat().st_mtime < cutoff:
        f.unlink()
print(f'backup: {out}')
