"use strict";
/* ---------- РЕКОРДЫ: имя игрока, отправка забега на сервер, таблица рекордов ---------- */
// Таблица работает только на сайте: если игра открыта из файла (file://), сервера нет, рекорды только в браузере.
const ONLINE = location.protocol === 'https:' || location.protocol === 'http:';
const API = '/api/scores';
const NAME_OK = /^[A-Za-z0-9 _.-]{2,16}$/;   // как на сервере: латиница, цифры, пробел и _ . -, от 2 до 16 символов
const REC_TOP = 20;
function lsGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
function lsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }

// Номер игрока: создаётся один раз и хранится в браузере. По нему сервер отличает разных игроков с одинаковым именем.
const PLAYER = (() => {
  let id = lsGet('hohoboom_player');
  if (!/^[0-9a-f-]{36}$/.test(id || '')) {
    const b = crypto.getRandomValues(new Uint8Array(16)); b[6] = b[6] & 15 | 64; b[8] = b[8] & 63 | 128;   // UUID версии 4
    const h = [...b].map(x => x.toString(16).padStart(2, '0')).join('');
    id = `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
    lsSet('hohoboom_player', id);
  }
  return id;
})();
let playerName = lsGet('hohoboom_name') || '';
let runSent = false;      // забег уже отправлен (или отправлять нечего): второй раз не шлём
let pendingRun = null;    // забег закончен, а имени ещё нет: отправится, как только имя введут
let lastResult = null;    // что ответил сервер на последний забег: { run, sending } | { run, place, top, personal_best } | { run, error }

// Забег закончен: смерть, победа, рестарт по R или закрытие вкладки. Рекорд в браузере сохраняется всегда, на сервер забег уходит один раз.
function endRun(win = false) {
  saveBest();
  statsEnd(win ? 'win' : state === 'over' ? 'death' : 'quit');   // статистика уходит всегда, даже без имени и с нулём очков
  if (runSent || DEBUG || !ONLINE || !score) return;
  runSent = true;
  const run = { player: PLAYER, mode, score, wave, win, duration: Math.round(runT), version: VERSION };
  if (!playerName) { pendingRun = run; return; }
  sendRun(run);
}
function sendRun(run) {
  lastResult = { run, sending: true };
  // keepalive: запрос дойдёт, даже если вкладку закрывают прямо сейчас
  fetch(API, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...run, name: playerName }), keepalive: true })
    .then(r => r.ok ? r.json() : Promise.reject(r.status))
    .then(d => { if (lastResult && lastResult.run === run) lastResult = { run, ...d }; })
    .catch(() => { if (lastResult && lastResult.run === run) lastResult = { run, error: true }; })
    .finally(() => { delete recData[run.mode]; });   // таблица этого режима изменилась: при открытии загрузить заново
}
addEventListener('pagehide', () => { if (['play', 'pause', 'upgrade', 'skills'].includes(state)) endRun(); });

// строка про таблицу на экране конца игры
function resultLine() {
  if (DEBUG || !ONLINE) return '';
  if (pendingRun) return 'N — ввести имя и попасть в таблицу рекордов';
  if (!lastResult) return '';
  if (lastResult.sending) return 'Отправляю результат…';
  if (lastResult.error) return 'Таблица рекордов сейчас недоступна';
  if (lastResult.top && lastResult.personal_best) return `🏆 ${lastResult.place} место в таблице рекордов!`;
  return '';
}

/* --- окно ввода имени: обычное поле HTML поверх игры --- */
const nameBox = document.getElementById('namebox'), nameInp = document.getElementById('nameinp'), nameHint = document.getElementById('namehint');
let nameAfter = null;   // что сделать после окна: например, начать игру
const nameOpen = () => !nameBox.hidden;
function askName(after = null) {
  nameAfter = after; nameInp.value = playerName; nameBox.hidden = false;
  mouseDown = false; for (const k in keys) keys[k] = false;
  checkName(); nameInp.focus(); nameInp.select();
}
function checkName() {
  const v = nameInp.value.trim();
  nameHint.classList.toggle('bad', v.length > 0 && !NAME_OK.test(v));
}
function closeName(save) {
  if (save) {
    const v = nameInp.value.trim().replace(/\s+/g, ' ');
    if (!NAME_OK.test(v)) { nameHint.classList.add('bad'); nameInp.focus(); return; }
    if (playerName && v !== playerName && ONLINE && !DEBUG) {   // смена имени: в таблице сразу новое
      fetch('/api/name', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ player: PLAYER, name: v }) })
        .then(() => { for (const k in recData) delete recData[k]; loadRecords(recMode, true); }).catch(() => {});
    }
    playerName = v; lsSet('hohoboom_name', v);
  }
  lsSet('hohoboom_name_asked', '1');   // при выборе режима больше не спрашиваем; сменить имя — N в таблице рекордов
  nameBox.hidden = true; nameInp.blur();
  if (playerName && pendingRun) { const r = pendingRun; pendingRun = null; sendRun(r); }
  const f = nameAfter; nameAfter = null; if (f) f();
}
nameInp.addEventListener('input', checkName);
nameInp.addEventListener('keydown', e => { if (e.key === 'Escape') { e.preventDefault(); closeName(false); } });
nameBox.querySelector('form').addEventListener('submit', e => { e.preventDefault(); closeName(true); });
document.getElementById('nameskip').addEventListener('click', () => closeName(false));
// первый выбор режима: спросить имя один раз
const needName = () => ONLINE && !DEBUG && !playerName && !lsGet('hohoboom_name_asked');

/* --- экран таблицы рекордов --- */
let recFrom = 'menu', recMode = 'ultra';
const recData = {};   // режим → строки таблицы | 'loading' | 'error'
const worldHidden = () => state === 'menu' || (state === 'records' && recFrom === 'menu');   // за меню (и за таблицей, открытой из меню) нет остатков прошлого боя
let recAuto = false;   // таблицу открыли из меню и режим ещё не выбирали: если в текущем пусто, показать режим, где есть записи
function openRecords() {
  recFrom = state; recMode = mode; recAuto = recFrom === 'menu'; state = 'records';
  for (const k of MODE_KEYS) loadRecords(k, true);   // все режимы сразу: если в текущем пусто, сразу видно, где есть записи
}
function recAutoPick() {   // все режимы загрузились, а в текущем пусто: переключиться на режим, где больше всего игроков
  if (!recAuto || MODE_KEYS.some(k => !Array.isArray(recData[k]))) return;
  recAuto = false;
  if (recData[recMode].length) return;
  const k = MODE_KEYS.reduce((a, b) => recData[b].length > recData[a].length ? b : a);
  if (recData[k].length) recMode = k;
}
function closeRecords() { state = recFrom; }
function loadRecords(m, force = false) {
  if (!ONLINE || (!force && recData[m] && recData[m] !== 'error')) return;
  recData[m] = 'loading';
  fetch(`${API}?mode=${m}`).then(r => r.ok ? r.json() : Promise.reject(r.status))
    .then(d => { recData[m] = d.rows; }).catch(() => { recData[m] = 'error'; });
}
function pickRecMode(k) { recMode = k; recAuto = false; loadRecords(k); }
function recPanel() { const w = Math.min(760, W - 40); return { x: W / 2 - w / 2, y: Math.max(20, H / 2 - 390), w }; }
function recTabs() {
  const p = recPanel(), n = MODE_KEYS.length, gap = 10, w = (p.w - gap * (n - 1)) / n;
  return MODE_KEYS.map((k, i) => ({ k, x: p.x + i * (w + gap), y: p.y + 70, w, h: 40 }));
}
function recClick() {
  const t = recTabs().find(r => mx > r.x && mx < r.x + r.w && my > r.y && my < r.y + r.h);
  if (t) pickRecMode(t.k);
}
function drawRecords() {
  recAutoPick();
  overlay(.82);
  const p = recPanel(), cx = W / 2;
  bigText('ТАБЛИЦА РЕКОРДОВ', p.y + 34, Math.min(44, W / 18), '#ffd23f', '#ffd23f');
  for (const [i, r] of recTabs().entries()) {
    const on = r.k === recMode;
    ctx.fillStyle = on ? 'rgba(255,210,63,.2)' : 'rgba(10,20,50,.6)'; ctx.strokeStyle = on ? '#ffd23f' : 'rgba(150,180,230,.5)'; ctx.lineWidth = on ? 2.5 : 1;
    ctx.beginPath(); ctx.roundRect(r.x, r.y, r.w, r.h, 8); ctx.fill(); ctx.stroke();
    const label = `${i + 1}  ${MODES[r.k].n}`;
    let fs = 16; ctx.font = `bold ${fs}px ${FONT}`;
    while (fs > 9 && ctx.measureText(label).width > r.w - 12) ctx.font = `bold ${--fs}px ${FONT}`;   // длинное название — шрифт мельче, чтобы влезло во вкладку
    ctx.textAlign = 'center'; ctx.fillStyle = on ? '#ffd23f' : MODES[r.k].col;
    ctx.fillText(label, r.x + r.w / 2, r.y + 26);
  }
  const top = p.y + 140, rowH = 26, col = [p.x + 16, p.x + 70, p.x + p.w * .72, p.x + p.w - 16];   // место, имя, очки, волна
  const d = recData[recMode];
  ctx.font = `20px ${FONT}`; ctx.textAlign = 'center'; ctx.fillStyle = '#cfe3ff';
  if (!ONLINE) ctx.fillText('Таблица рекордов работает только на сайте игры', cx, top + 60);
  else if (d === 'loading' || d === undefined) ctx.fillText('Загрузка…', cx, top + 60);
  else if (d === 'error') ctx.fillText('Сервер рекордов недоступен. Попробуй позже', cx, top + 60);
  else if (!d.length) {   // пустой режим — приглашение, а не «ничего нет»
    ctx.font = `bold ${Math.min(34, W / 24)}px ${FONT}`; ctx.fillStyle = '#ffd23f'; ctx.fillText('🥇 Первое место свободно!', cx, top + 80);
    ctx.font = `20px ${FONT}`; ctx.fillStyle = '#cfe3ff'; ctx.fillText(`Сыграй в режиме «${MODES[recMode].n}» — и займи место на вершине таблицы`, cx, top + 124);
    ctx.globalAlpha = .6 + .4 * Math.sin(time * 4); ctx.font = `bold 20px ${FONT}`; ctx.fillStyle = '#ffd23f';
    ctx.fillText('Enter — играть', cx, top + 170); ctx.globalAlpha = 1;
  }
  else {
    ctx.font = `14px ${FONT}`; ctx.fillStyle = '#8fa8d6';
    ctx.textAlign = 'left'; ctx.fillText('#', col[0], top); ctx.fillText('Игрок', col[1], top);
    ctx.textAlign = 'right'; ctx.fillText('Очки', col[2], top); ctx.fillText('Волна', col[3], top);
    d.slice(0, REC_TOP).forEach((r, i) => {
      const y = top + 28 + i * rowH, me = playerName && r.name === playerName;
      if (me) { ctx.fillStyle = 'rgba(255,210,63,.14)'; ctx.fillRect(p.x, y - 18, p.w, rowH - 2); }
      ctx.font = `${i < 3 ? 'bold ' : ''}17px ${FONT}`; ctx.fillStyle = me ? '#ffd23f' : i < 3 ? ['#ffd700', '#e0e6f0', '#e0a060'][i] : '#e8f0ff';
      ctx.textAlign = 'left'; ctx.fillText(String(i + 1), col[0], y); ctx.fillText(r.name, col[1], y);
      ctx.textAlign = 'right'; ctx.fillText(r.score.toLocaleString('ru-RU'), col[2], y);
      ctx.fillText(r.win ? `${r.wave} ✓` : String(r.wave), col[3], y);
    });
  }
  ctx.font = `16px ${FONT}`; ctx.textAlign = 'center'; ctx.fillStyle = '#8fa8d6';
  const who = playerName ? `Ты: ${playerName}  •  N — сменить имя` : 'N — ввести имя';
  ctx.fillText(`1–4 или клик — режим  •  Enter — играть  •  ${who}  •  Esc — назад`, cx, Math.min(H - 20, top + 28 + REC_TOP * rowH + 14));
}
// кнопка в меню
function recBtnRect() { return { x: W - 210, y: 20, w: 190, h: 40 }; }
function recBtnHover() { const r = recBtnRect(); return mx > r.x && mx < r.x + r.w && my > r.y && my < r.y + r.h; }
function drawRecordsButton() {
  const r = recBtnRect(), on = recBtnHover();
  ctx.fillStyle = on ? 'rgba(255,210,63,.2)' : 'rgba(10,20,50,.6)'; ctx.strokeStyle = on ? '#ffd23f' : 'rgba(150,180,230,.5)'; ctx.lineWidth = on ? 2.5 : 1.5;
  ctx.beginPath(); ctx.roundRect(r.x, r.y, r.w, r.h, 10); ctx.fill(); ctx.stroke();
  ctx.font = `bold 17px ${FONT}`; ctx.textAlign = 'center'; ctx.fillStyle = on ? '#ffd23f' : '#fff';
  ctx.fillText('🏆 Рекорды (L)', r.x + r.w / 2, r.y + 26);
  if (playerName) { ctx.font = `14px ${FONT}`; ctx.fillStyle = '#8fa8d6'; ctx.fillText(`Ты: ${playerName}`, r.x + r.w / 2, r.y + r.h + 20); }
}
