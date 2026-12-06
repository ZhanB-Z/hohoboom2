"""Тесты API рекордов: python -m pytest -q (из папки server)."""
import importlib
import uuid

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('HOHOBOOM_DB', str(tmp_path / 'test.db'))
    monkeypatch.delenv('HOHOBOOM_STATIC', raising=False)
    import app
    importlib.reload(app)   # новая пустая база и пустой счётчик частоты на каждый тест
    return TestClient(app.app)


def run(**kw):
    r = {'player': str(uuid.uuid4()), 'name': 'Zhan', 'mode': 'ultra', 'score': 5000, 'wave': 5, 'win': False, 'duration': 120, 'version': '0.47.0'}
    r.update(kw)
    return r


def test_health(client):
    assert client.get('/api/health').json() == {'ok': True}


def test_first_result_is_first_place(client):
    r = client.post('/api/scores', json=run()).json()
    assert r == {'personal_best': True, 'place': 1, 'top': True}


def test_table_keeps_best_run_and_latest_name(client):
    me = str(uuid.uuid4())
    client.post('/api/scores', json=run(player=me, name='Old', score=9000))
    client.post('/api/scores', json=run(player=me, name='New', score=3000))
    client.post('/api/scores', json=run(name='Friend', score=5000))
    rows = client.get('/api/scores', params={'mode': 'ultra'}).json()['rows']
    assert [(x['name'], x['score']) for x in rows] == [('New', 9000), ('Friend', 5000)]
    assert 'player' not in rows[0]


def test_worse_run_is_not_personal_best_and_place_uses_best(client):
    me = str(uuid.uuid4())
    client.post('/api/scores', json=run(name='Other', score=7000))
    client.post('/api/scores', json=run(player=me, score=9000))
    r = client.post('/api/scores', json=run(player=me, score=1000)).json()
    assert r == {'personal_best': False, 'place': 1, 'top': True}


def test_modes_are_separate(client):
    client.post('/api/scores', json=run(mode='easy'))
    assert client.get('/api/scores', params={'mode': 'ultra'}).json()['rows'] == []
    assert len(client.get('/api/scores', params={'mode': 'easy'}).json()['rows']) == 1


@pytest.mark.parametrize('bad', [
    {'name': 'Жан'},                  # кириллица
    {'name': 'Z'},                    # слишком коротко
    {'name': 'x' * 17},               # слишком длинно
    {'name': '<script>'},             # лишние символы
    {'mode': 'polar'},                # нет такого режима
    {'wave': 36},                     # в Вечной мерзлоте 35 волн
    {'win': True, 'wave': 20},        # победа только на последней волне
    {'score': 10 ** 9},               # столько не набрать
    {'score': 0},
    {'wave': 20, 'duration': 10},     # 20 волн за 10 секунд
    {'player': 'me'},
    {'version': 'latest'},
])
def test_rejects_implausible(client, bad):
    assert client.post('/api/scores', json=run(**bad)).status_code == 422


def test_win_on_last_wave_is_ok(client):
    assert client.post('/api/scores', json=run(win=True, wave=35, score=500000, duration=1800)).status_code == 200


def test_rate_limit(client):
    codes = [client.post('/api/scores', json=run()).status_code for _ in range(11)]
    assert codes[:10] == [200] * 10 and codes[10] == 429


def test_rename_changes_table_at_once(client):
    me = str(uuid.uuid4())
    client.post('/api/scores', json=run(player=me, name='Old'))
    assert client.post('/api/name', json={'player': me, 'name': 'New'}).json() == {'renamed': 1}
    assert client.get('/api/scores', params={'mode': 'ultra'}).json()['rows'][0]['name'] == 'New'
    assert client.post('/api/name', json={'player': me, 'name': 'Плохое'}).status_code == 422


def test_unknown_mode_in_table(client):
    assert client.get('/api/scores', params={'mode': 'nope'}).status_code == 422


# --- статистика игры ---
def events(**kw):
    b = {'player': str(uuid.uuid4()), 'run': '0123456789abcdef', 'mode': 'ultra', 'version': '0.48.0',
         'events': [{'type': 'start'}, {'type': 'pick', 'wave': 1, 't': 30.5, 'data': {'k': 'dmg', 'offer': ['dmg', 'rate']}},
                    {'type': 'end', 'wave': 2, 't': 61, 'data': {'result': 'death', 'by': 'elf'}}]}
    b.update(kw)
    return b


def test_events_saved(client):
    assert client.post('/api/events', json=events()).json() == {'saved': 3}
    import app
    with app.db() as con:
        rows = con.execute("SELECT type, wave, json_extract(data, '$.k') AS k FROM events ORDER BY id").fetchall()
    assert [(r['type'], r['wave'], r['k']) for r in rows] == [('start', 0, None), ('pick', 1, 'dmg'), ('end', 2, None)]


def test_visit_without_run(client):
    assert client.post('/api/events', json=events(run=None, mode=None, events=[{'type': 'visit'}])).status_code == 200


@pytest.mark.parametrize('bad', [
    {'events': [{'type': 'hack'}]},
    {'events': []},
    {'events': [{'type': 'hit'}] * 501},
    {'events': [{'type': 'hit', 'data': {'x': 'a' * 1001}}]},
    {'mode': 'nightmare'},
    {'run': 'not-a-run'},
    {'player': 'me'},
])
def test_bad_events_rejected(client, bad):
    assert client.post('/api/events', json=events(**bad)).status_code == 422


def test_events_rate_limit_is_separate(client):
    for _ in range(30):
        assert client.post('/api/events', json=events()).status_code == 200
    assert client.post('/api/events', json=events()).status_code == 429
    assert client.post('/api/scores', json=run()).status_code == 200   # рекорды не пострадали


# --- сезон ---
def test_season_hides_older_runs(client):
    import app
    old = str(uuid.uuid4())
    client.post('/api/scores', json=run(player=old, name='Old', score=9000))
    with app.db() as con:
        con.execute("UPDATE runs SET created = '2000-01-01T10:00:00Z'")
    app.SEASON_START = '2001-01-01'
    assert client.get('/api/scores', params={'mode': 'ultra'}).json()['rows'] == []
    r = client.post('/api/scores', json=run(player=old, name='Old', score=100)).json()
    assert r == {'personal_best': True, 'place': 1, 'top': True}   # прошлый сезон не считается
    assert [x['score'] for x in client.get('/api/scores', params={'mode': 'ultra'}).json()['rows']] == [100]
    app.SEASON_START = None
    assert [x['score'] for x in client.get('/api/scores', params={'mode': 'ultra'}).json()['rows']] == [9000]
