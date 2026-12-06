"use strict";
/* ---------- СТАТИСТИКА ИГРЫ: что выбирают, где и от кого проигрывают ---------- */
// Только игровые события, без личных данных: номер браузера (тот же, что для рекордов), режим, волна, улучшения, кто ранил.
// События забега копятся здесь и уходят одним запросом в конце забега. В тестовом режиме (?debug) и из файла не отправляются.
// Отчёт по ним: server/report.py.
//   visit — игру открыли;  start — начало забега;  wave — волна пройдена (сердца, очки);
//   pick — выбрано улучшение (и какие были на выбор);  hit — Санту ранили (кто);  end — конец забега (итог, оружие)
const STATS_ON = ONLINE && !DEBUG;
const STATS_MAX = 450;   // событий за забег; сервер принимает до 500
let statRun = null;      // текущий забег: { id, mode, ev: [события], wsec: {оружие: секунды в руках}, by: кто ранил последним }

function statsSend(run, ev) {
  if (!STATS_ON || !ev.length) return;
  const body = JSON.stringify({ player: PLAYER, run: run ? run.id : null, mode: run ? run.mode : null, version: VERSION, events: ev });
  fetch('/api/events', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body, keepalive: true }).catch(() => {});   // не дошло — не страшно
}
function stat(type, data = {}) {
  if (statRun && statRun.ev.length < STATS_MAX) statRun.ev.push({ type, wave, t: Math.round(runT * 10) / 10, data });
}
function statsStart() {
  const id = [...crypto.getRandomValues(new Uint8Array(8))].map(x => x.toString(16).padStart(2, '0')).join('');
  statRun = { id, mode, ev: [], wsec: {}, by: null };
  stat('start');
}
function statsTick(dt) {   // каждый кадр боя: сколько секунд какое оружие в руках
  if (statRun) statRun.wsec[P.weapon] = (statRun.wsec[P.weapon] || 0) + dt;
}
function statsHit(by) {
  if (!statRun) return;
  statRun.by = by;
  stat('hit', { by, hp: P.hp });
}
// конец забега: death — погиб, win — прошёл режим, quit — рестарт по R или закрыл вкладку
function statsEnd(result) {
  if (!statRun) return;
  const weapons = {};
  for (const k in statRun.wsec) weapons[k] = Math.round(statRun.wsec[k]);
  statRun.ev.length = Math.min(statRun.ev.length, STATS_MAX - 1);   // для итога место есть всегда
  stat('end', { result, score, kills, combo: maxCombo, by: result === 'death' ? statRun.by : null, weapons });
  const run = statRun; statRun = null;
  statsSend(run, run.ev);
}
statsSend(null, [{ type: 'visit', wave: 0, t: 0, data: {} }]);
