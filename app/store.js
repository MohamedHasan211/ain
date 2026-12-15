'use strict';
/* عين — الإعدادات واللي اتسأل. ملفين JSON في فولدر بيانات البرنامج، وكل كتابة
   بتروح لملف مؤقت وبتتبدّل بـrename، فانقطاع في النص ما بيسيبش ملف نصّه مكتوب
   (نفس القاعدة اللي في ain: التنزيل .part والتبديل في الآخر). */

const fs = require('fs');
const path = require('path');

const MAX_EXCHANGES = 200;

function readJson(file, fallback) {
  try {
    const raw = fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, '');
    const j = JSON.parse(raw);
    return j && typeof j === 'object' ? j : fallback;
  } catch (e) { return fallback; }
}

function writeJsonAtomic(file, obj) {
  const tmp = file + '.tmp';
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(tmp, JSON.stringify(obj, null, 2), 'utf8');
  fs.renameSync(tmp, file);
}

function createStore(opts) {
  opts = opts || {};
  const dir = opts.dir;
  const settingsFile = path.join(dir, 'settings.json');
  const historyFile = path.join(dir, 'exchanges.json');

  function settings() {
    const s = readJson(settingsFile, {}) || {};
    if (s.lang !== 'ar') s.lang = 'en';           /* الإنجليزي هو الأصل */
    if (!s.model || typeof s.model !== 'object') s.model = null;
    if (typeof s.modelDir !== 'string') s.modelDir = '';
    if (typeof s.ctx !== 'number' || !(s.ctx > 0)) s.ctx = 0;
    return s;
  }

  function setSettings(patch) {
    const cur = settings();
    const next = Object.assign({}, cur, patch || {});
    if (next.lang !== 'ar') next.lang = 'en';
    if (next.model && typeof next.model !== 'object') next.model = null;
    if (typeof next.modelDir !== 'string') next.modelDir = '';
    writeJsonAtomic(settingsFile, next);
    return next;
  }

  function exchanges() {
    const h = readJson(historyFile, { items: [] });
    return Array.isArray(h.items) ? h.items : [];
  }

  function addExchange(rec) {
    const items = exchanges();
    const row = {
      id: String(rec.id || Date.now()),
      at: String(rec.at || new Date().toISOString()),
      question: String(rec.question || ''),
      answer: String(rec.answer || ''),
      basis: require('./basis').normalizeBasis(rec.basis),
      model: String(rec.model || ''),
      lang: rec.lang === 'ar' ? 'ar' : 'en'
    };
    items.push(row);
    while (items.length > MAX_EXCHANGES) items.shift();
    writeJsonAtomic(historyFile, { items: items });
    return row;
  }

  function clearExchanges() {
    writeJsonAtomic(historyFile, { items: [] });
    return { ok: true };
  }

  return { settings: settings, setSettings: setSettings, exchanges: exchanges,
    addExchange: addExchange, clearExchanges: clearExchanges,
    files: { settings: settingsFile, history: historyFile }, MAX_EXCHANGES: MAX_EXCHANGES };
}

module.exports = { createStore: createStore, readJson: readJson, writeJsonAtomic: writeJsonAtomic, MAX_EXCHANGES: MAX_EXCHANGES };
