"""Ho-Ho-Boom!: API рекордов на FastAPI + SQLite.

POST /api/scores  — игра присылает законченный забег
GET  /api/scores  — лучшие игроки режима (у каждого игрока его лучший забег)
POST /api/name    — игрок сменил имя
POST /api/events  — статистика игры: события одного забега (или открытие игры)
GET  /api/health  — проверка, что API живо

Локальный запуск (заодно отдаёт игру):
    HOHOBOOM_STATIC=.. uvicorn app:app --reload
"""
import json
import os
import re
import sqlite3
import time
from collections import defaultdict, deque
from contextlib import contextmanager

from fastapi import FastAPI, HTTPException, Query, Request
from pydantic import BaseModel, Field

DB_PATH = os.environ.get('HOHOBOOM_DB', 'scores.db')
STATIC = os.environ.get('HOHOBOOM_STATIC')   # папка с index.html: только для локального запуска, на сервере игру отдаёт Caddy

MODES = {'easy': 15, 'standard': 20, 'hardcore': 25, 'ultra': 35}   # режим → число волн, как в js/data.js
TOP = 20                       # сколько мест показывает таблица
# Начало сезона: таблица показывает только забеги с этого дня (UTC), например '2026-12-15'. None — все забеги.
# Старые забеги из базы не удаляются: если вернуть None, они снова в таблице.
SEASON_START = None
NAME_RE = re.compile(r'^[A-Za-z0-9 _.-]{2,16}$')   # латиница, цифры, пробел и _ . -
PLAYER_RE = re.compile(r'^[0-9a-f-]{36}$')         # случайный номер, который браузер создаёт один раз (crypto.randomUUID)
VERSION_RE = re.compile(r'^\d{1,3}\.\d{1,3}\.\d{1,3}$')
RATE_N, RATE_WINDOW = 10, 60   # не больше 10 результатов в минуту с одного адреса
EVENTS_RATE_N = 30             # пакетов статистики в минуту с одного адреса
EVENT_TYPES = {'visit', 'start', 'wave', 'pick', 'hit', 'end'}   # какие события присылает игра (js/stats.js)
EVENTS_MAX = 500               # событий в одном пакете
EVENT_DATA_MAX = 1000          # длина данных одного события в JSON, символов
SEC_PER_WAVE = 4               # быстрее этого волну не пройти


def max_score(wave: int) -> int:
    """Потолок очков к этой волне, с большим запасом: каждый монстр самый дорогой, множитель самый большой
    (комбо ×8 и подарок ×2), четыре босса на каждой волне, монстров вдвое больше, чем бывает."""
    total = 0
    for k in range(1, wave + 1):
        monsters = (8 + 5 * k) * 1.8 * 60      # число монстров (с ростом в Вечной мерзлоте) × самый дорогой монстр
        bosses = 4 * 1200                      # четыре Щелкунчика
        shots = 200 * 5                        # сбитые снежки и орехи
        total += (monsters + bosses + shots) * 16 * 2
    return int(total)


SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id       INTEGER PRIMARY KEY,
    player   TEXT    NOT NULL,
    name     TEXT    NOT NULL,
    mode     TEXT    NOT NULL,
    score    INTEGER NOT NULL,
    wave     INTEGER NOT NULL,
    win      INTEGER NOT NULL,
    duration INTEGER NOT NULL,
    version  TEXT    NOT NULL,
    created  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX IF NOT EXISTS runs_mode_player ON runs (mode, player, score);

-- статистика игры: одна строка на событие; data — подробности в JSON (что предлагали, кто ранил и т. п.)
CREATE TABLE IF NOT EXISTS events (
    id       INTEGER PRIMARY KEY,
    player   TEXT    NOT NULL,
    run      TEXT,               -- номер забега; у открытия игры (visit) его нет
    mode     TEXT,
    version  TEXT    NOT NULL,
    type     TEXT    NOT NULL,
    wave     INTEGER NOT NULL,
    t        REAL    NOT NULL,   -- секунда забега
    data     TEXT    NOT NULL,
    created  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX IF NOT EXISTS events_type ON events (type, version);
"""


@contextmanager
def db():
    """Соединение на один запрос: в конце изменения сохраняются (или откатываются при ошибке), соединение закрывается."""
    con = sqlite3.connect(DB_PATH, timeout=5)
    con.row_factory = sqlite3.Row
    try:
        with con:
            yield con
    finally:
        con.close()


def season() -> str:
    """Нижняя граница даты забега для таблицы: даты в базе вида 2026-12-15T10:00:00Z, '' меньше любой из них."""
    return SEASON_START or ''


def init_db() -> None:
    with db() as con:
        con.execute('PRAGMA journal_mode = WAL')   # чтение не ждёт записи; настройка сохраняется в самом файле базы
        con.executescript(SCHEMA)


# лучший забег каждого игрока в режиме; имя — последнее, под которым он играл (имя можно сменить)
BEST_SQL = """
WITH best AS (
    SELECT player, score, wave, win, created, id,
           ROW_NUMBER() OVER (PARTITION BY player ORDER BY score DESC, id) AS rn
    FROM runs WHERE mode = ? AND created >= ?
)
SELECT (SELECT name FROM runs r WHERE r.player = best.player ORDER BY r.id DESC LIMIT 1) AS name,
       score, wave, win, created
FROM best WHERE rn = 1
ORDER BY score DESC, id
LIMIT ?
"""


class Run(BaseModel):
    player: str = Field(pattern=PLAYER_RE.pattern)
    name: str = Field(pattern=NAME_RE.pattern)
    mode: str
    score: int = Field(ge=1)
    wave: int = Field(ge=1)
    win: bool = False
    duration: int = Field(ge=0, le=6 * 3600)   # секунды игры
    version: str = Field(pattern=VERSION_RE.pattern)


app = FastAPI(title='Ho-Ho-Boom! records', docs_url=None, redoc_url=None, openapi_url=None)
init_db()
recent: dict[str, deque] = defaultdict(deque)   # адрес → время его последних запросов (результаты, имя)
recent_events: dict[str, deque] = defaultdict(deque)   # то же для статистики, отдельно: она не отнимает лимит у рекордов


def too_often(ip: str, log: dict = recent, limit: int = RATE_N) -> bool:
    now, q = time.monotonic(), log[ip]
    while q and now - q[0] > RATE_WINDOW:
        q.popleft()
    if len(q) >= limit:
        return True
    q.append(now)
    return False


def check(run: Run) -> None:
    """Проверка правдоподобия: от честной игры такие числа не приходят."""
    waves = MODES.get(run.mode)
    if waves is None:
        raise HTTPException(422, 'unknown mode')
    if run.wave > waves:
        raise HTTPException(422, 'wave is beyond the last one')
    if run.win and run.wave != waves:
        raise HTTPException(422, 'a win is only on the last wave')
    if run.score > max_score(run.wave):
        raise HTTPException(422, 'score is too high for this wave')
    if run.duration < SEC_PER_WAVE * (run.wave - 1):
        raise HTTPException(422, 'too fast for this wave')


@app.get('/api/health')
def health():
    return {'ok': True}


@app.post('/api/scores')
def add_score(run: Run, request: Request):
    check(run)
    ip = request.client.host if request.client else '?'   # настоящий адрес игрока: uvicorn берёт его из заголовка, который ставит Caddy
    if too_often(ip):
        raise HTTPException(429, 'too many results, wait a minute')
    name = ' '.join(run.name.split())   # без двойных пробелов и пробелов по краям
    with db() as con:
        before = con.execute('SELECT MAX(score) FROM runs WHERE mode = ? AND player = ? AND created >= ?', (run.mode, run.player, season())).fetchone()[0]
        con.execute('INSERT INTO runs (player, name, mode, score, wave, win, duration, version) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                    (run.player, name, run.mode, run.score, run.wave, int(run.win), run.duration, run.version))
        mine = max(run.score, before or 0)   # лучший результат игрока в режиме с учётом этого забега
        # место = 1 + сколько других игроков набрали больше
        higher = con.execute('SELECT COUNT(*) FROM (SELECT MAX(score) AS s FROM runs WHERE mode = ? AND player != ? AND created >= ? GROUP BY player) WHERE s > ?',
                             (run.mode, run.player, season(), mine)).fetchone()[0]
    place = higher + 1
    return {'personal_best': before is None or run.score > before, 'place': place, 'top': place <= TOP}


class Rename(BaseModel):
    player: str = Field(pattern=PLAYER_RE.pattern)
    name: str = Field(pattern=NAME_RE.pattern)


@app.post('/api/name')
def rename(body: Rename, request: Request):
    """Игрок сменил имя: в таблице сразу новое, не дожидаясь следующего забега."""
    if too_often(request.client.host if request.client else '?'):
        raise HTTPException(429, 'too many requests, wait a minute')
    with db() as con:
        n = con.execute('UPDATE runs SET name = ? WHERE player = ?', (' '.join(body.name.split()), body.player)).rowcount
    return {'renamed': n}


class Event(BaseModel):
    type: str
    wave: int = Field(0, ge=0, le=100)
    t: float = Field(0, ge=0, le=6 * 3600)
    data: dict = Field(default_factory=dict)


class Events(BaseModel):
    player: str = Field(pattern=PLAYER_RE.pattern)
    run: str | None = Field(None, pattern=r'^[0-9a-f]{16}$')
    mode: str | None = None
    version: str = Field(pattern=VERSION_RE.pattern)
    events: list[Event] = Field(min_length=1, max_length=EVENTS_MAX)


@app.post('/api/events')
def add_events(body: Events, request: Request):
    """Статистика игры: что предлагали и выбирали, кто ранил, на какой волне кончился забег. Адрес игрока не сохраняется."""
    if body.mode is not None and body.mode not in MODES:
        raise HTTPException(422, 'unknown mode')
    rows = []
    for e in body.events:
        if e.type not in EVENT_TYPES:
            raise HTTPException(422, 'unknown event type')
        data = json.dumps(e.data, ensure_ascii=False, separators=(',', ':'))
        if len(data) > EVENT_DATA_MAX:
            raise HTTPException(422, 'event data is too long')
        rows.append((body.player, body.run, body.mode, body.version, e.type, e.wave, round(e.t, 1), data))
    if too_often(request.client.host if request.client else '?', recent_events, EVENTS_RATE_N):
        raise HTTPException(429, 'too many requests, wait a minute')
    with db() as con:
        con.executemany('INSERT INTO events (player, run, mode, version, type, wave, t, data) VALUES (?, ?, ?, ?, ?, ?, ?, ?)', rows)
    return {'saved': len(rows)}


@app.get('/api/scores')
def top_scores(mode: str = Query(...), limit: int = Query(TOP, ge=1, le=100)):
    if mode not in MODES:
        raise HTTPException(422, 'unknown mode')
    with db() as con:
        rows = con.execute(BEST_SQL, (mode, season(), limit)).fetchall()
    # номер игрока наружу не отдаём: с ним любой мог бы присылать результаты под чужим именем
    return {'mode': mode, 'rows': [{'name': r['name'], 'score': r['score'], 'wave': r['wave'], 'win': bool(r['win']), 'date': r['created'][:10]} for r in rows]}


if STATIC:   # локальный запуск: игра с того же адреса, как на сервере
    from fastapi.staticfiles import StaticFiles
    app.mount('/', StaticFiles(directory=STATIC, html=True), name='game')
