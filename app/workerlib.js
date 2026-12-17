'use strict';
/* عين — عقد العامل في الخلفية: قايمة الشغل، والسجل، والحالة اللي الشاشة
   بتقراها. الملف ده مفيهوش أي شغل: كل الدوال هنا بتقرا وتكتب وبتقرر، وكلها
   قابلة للاختبار من غير ما نفتح عملية ولا نستنى حاجة.

   القاعدة اللي الملف ده بيحرسها: كل شغلانة ليها بداية، وليها نهاية واحدة
   مكتوبة. شغلانة بدأت ومكتوبش نهايتها معناها إن العملية وقفت وهي شغالة —
   والحالة بتبقى «اتقطعت» بسبب، مش «شغالة» للأبد. */

const fs = require('fs');
const path = require('path');

const STATES = ['waiting', 'running', 'done', 'failed', 'interrupted', 'unknown'];
const TERMINAL = { done: 1, failed: 1, interrupted: 1, refused: 1 };

function nowIso(ms) { return new Date(typeof ms === 'number' ? ms : Date.now()).toISOString(); }

function dirOf(root) { return path.join(root, 'worker'); }
function queueFile(root) { return path.join(dirOf(root), 'queue.json'); }
function eventsFile(root) { return path.join(dirOf(root), 'events.jsonl'); }
function heartbeatFile(root) { return path.join(dirOf(root), 'heartbeat.json'); }
function lockFile(root) { return path.join(dirOf(root), 'lock.json'); }

function ensureDir(root) {
  try { fs.mkdirSync(dirOf(root), { recursive: true }); } catch (e) {}
}

function readJson(file, fallback) {
  try { return JSON.parse(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, '')); }
  catch (e) { return fallback; }
}

/* القيمة اللي فيها مسافة أو علامة = بتتكتب بين علامتي تنصيص، عشان السطر
   يتقرا بالعين وبالسكربت بنفس الشكل. */
function q(value) {
  const s = String(value === undefined || value === null ? '' : value);
  if (!s) return '""';
  if (/[\s="]/.test(s)) return '"' + s.replace(/"/g, "'") + '"';
  return s;
}

function formatEvent(kind, fields) {
  const parts = [nowIso(fields && fields.at)];
  parts.push(String(kind));
  Object.keys(fields || {}).forEach(function (k) {
    if (k === 'at') return;
    parts.push(k + '=' + q(fields[k]));
  });
  return parts.join(' ');
}

function appendEvent(root, kind, fields) {
  ensureDir(root);
  const line = formatEvent(kind, fields) + '\n';
  try { fs.appendFileSync(eventsFile(root), line, 'utf8'); } catch (e) { return ''; }
  return line;
}

function loadQueue(root) {
  const file = queueFile(root);
  if (!fs.existsSync(file)) return { ok: true, queue: { version: 1, jobs: [] }, missing: true };
  const q = readJson(file, null);
  /* ملف موجود ومش مقروء مش زي ملف مش موجود: الأول «مش عارف»، والتاني «لسه
     مفيش شغل». لو خلطناهم، القايمة البايظة هتطلع شاشة فاضية. */
  if (!q || !Array.isArray(q.jobs)) return { ok: false, code: 'QUEUE_UNREADABLE', queue: { version: 1, jobs: [] }, missing: false };
  return { ok: true, queue: q, missing: false };
}

function saveQueue(root, queue) {
  ensureDir(root);
  const tmp = queueFile(root) + '.tmp';
  try {
    fs.writeFileSync(tmp, JSON.stringify(queue, null, 1), 'utf8');
    fs.renameSync(tmp, queueFile(root));
    return true;
  } catch (e) { return false; }
}

/* الشغلانة اللي اتكتب لها بداية ومكتوبش لها نهاية: بقت «اتقطعت» بسبب.
   ده بيتنفّذ أول حاجة عند تشغيل العامل، فمفيش شغلانة بتفضل «شغالة» للأبد. */
function reconcile(queue, opts) {
  const why = (opts && opts.why) || 'the worker stopped while this was running';
  const at = nowIso(opts && opts.at);
  const changed = [];
  (queue.jobs || []).forEach(function (job) {
    if (job.state !== 'running') return;
    job.state = 'interrupted';
    job.endedAt = job.endedAt || at;
    job.why = why;
    if (opts && opts.exitCode !== undefined && opts.exitCode !== null) job.exitCode = opts.exitCode;
    changed.push(job.id);
  });
  return { queue: queue, changed: changed };
}

function heartbeatAgeMs(root, nowMs) {
  const hb = readJson(heartbeatFile(root), null);
  if (!hb || !hb.at) return null;
  const at = Date.parse(hb.at);
  if (isNaN(at)) return null;
  return (typeof nowMs === 'number' ? nowMs : Date.now()) - at;
}

/* حالة الشغلانة زي ما الشاشة بتعرضها. الحالة من حقل واحد، ولو العملية
   ميتة وشغلانة بتقول «شغالة» بتتحول «اتقطعت» — مش الاتنين مع بعض. */
function stateOf(job, ctx) {
  ctx = ctx || {};
  const staleMs = typeof ctx.staleMs === 'number' ? ctx.staleMs : 15000;
  const age = ctx.heartbeatAgeMs;
  const alive = ctx.workerAlive === true && age !== null && age <= staleMs;
  const state = String(job.state || 'unknown');
  if (state === 'running' && !alive) {
    return {
      state: 'interrupted',
      why: job.why || ('the worker is not running (last heartbeat ' +
        (age === null ? 'never' : Math.round(age / 1000) + 's ago') + '), so this did not finish')
    };
  }
  return { state: state, why: job.why || job.result || '' };
}

/* ملخص للشاشة: كل صف بشغلانة واحدة وحالة واحدة. */
function summarize(root, opts) {
  opts = opts || {};
  const nowMs = typeof opts.now === 'number' ? opts.now : Date.now();
  const loaded = loadQueue(root);
  if (!loaded.ok) {
    return { ok: false, code: 'QUEUE_UNREADABLE', rows: [], workerAlive: false, heartbeatAgeMs: heartbeatAgeMs(root, nowMs),
      runningNow: null, unknownWhy: 'the queue file exists but is not readable (' + queueFile(root) + ')' };
  }
  const hb = readJson(heartbeatFile(root), null);
  const age = heartbeatAgeMs(root, nowMs);
  const staleMs = typeof opts.staleMs === 'number' ? opts.staleMs : 15000;
  const workerAlive = !!(hb && hb.pid && age !== null && age <= staleMs);
  const rows = (loaded.queue.jobs || []).slice().reverse().map(function (job) {
    const st = stateOf(job, { heartbeatAgeMs: age, workerAlive: workerAlive, staleMs: staleMs });
    return {
      id: job.id, kind: job.kind, source: job.source || '', state: st.state, why: st.why,
      enqueuedAt: job.enqueuedAt || '', startedAt: job.startedAt || '', endedAt: job.endedAt || '',
      attempt: job.attempt || 1
    };
  });
  const running = rows.filter(function (r) { return r.state === 'running'; });
  return {
    ok: true, rows: rows, workerAlive: workerAlive, heartbeatAgeMs: age, staleMs: staleMs, lastStop: lastStop(root),
    runningNow: running.length ? running[0] : null,
    workerPid: hb && hb.pid ? hb.pid : null,
    queueMissing: !!loaded.missing,
    unknownWhy: age === null ? 'the worker has never written a heartbeat' : ''
  };
}

/* آخر سطر وقوف اتكتب: الشاشة بتقوله بدل ما تخمّن. */
function lastStop(root) {
  const lines = tailEvents(root, 200);
  for (let i = lines.length - 1; i >= 0; i--) {
    const m = lines[i].match(/^\S+\s+stop\s+(.*)$/);
    if (!m) continue;
    const fields = {};
    (m[1].match(/([a-z_]+)=(\S+)/g) || []).forEach(function (pair) {
      const eq = pair.indexOf('=');
      fields[pair.slice(0, eq)] = pair.slice(eq + 1).replace(/^"|"$/g, '');
    });
    return { reason: fields.reason || '', detail: fields.signal || fields.error || fields.requested || fields.idle_ms || '', line: lines[i] };
  }
  return null;
}

function tailEvents(root, lines) {
  const n = typeof lines === 'number' ? lines : 30;
  let text = '';
  try { text = fs.readFileSync(eventsFile(root), 'utf8'); } catch (e) { return []; }
  const all = text.split('\n').filter(function (l) { return l.trim(); });
  return all.slice(-n);
}

/* جملة الأيقونة وقايمتها من نفس الحالة اللي الشاشة بتقراها: نفس الحقول،
   نفس المعنى. الدالتين دول بياخدوا الحالة كوسيط عشان يتختبروا من غير
   Electron، وmain.js بيحوّلهم لقايمة Electron بس. */
function traySentence(st) {
  const s = st || {};
  if (s.workerAlive) {
    if (s.runningNow) return 'Ain: working on ' + s.runningNow.kind;
    /* عامل شغال ومفيش شغل دلوقتي مش معناها إن آخر شغلانة عدّت: لو آخر
       شغلانة اتقطعت أو فشلت، السطر بيقولها. السطر الأخضر من غير كلام عن
       اللي وقع هو اللي بيخلي حد يفتكر إن كل حاجة تمام. */
    const bad = (s.rows || []).filter(function (r) { return r.state === 'interrupted' || r.state === 'failed'; })[0];
    if (bad) return 'Ain: running, last job ' + bad.state + (bad.why ? ' (' + bad.why + ')' : '');
    return 'Ain: running, nothing waiting';
  }
  const age = s.heartbeatAgeMs;
  if (age === null || age === undefined) return 'Ain: worker never started';
  const stop = s.lastStop;
  return 'Ain: worker stopped ' + Math.round(age / 1000) + 's ago' + (stop && stop.reason ? ' (' + stop.reason + ')' : '');
}

function trayMenuTemplate(st) {
  const s = st || {};
  return [
    { id: 'status', label: traySentence(s), enabled: false },
    { type: 'separator' },
    { id: 'open', label: 'Open Ain', enabled: true },
    { id: 'worker-screen', label: 'Worker screen', enabled: true },
    { type: 'separator' },
    { id: 'stop', label: 'Stop the current job', enabled: !!s.runningNow },
    { id: 'quit-worker', label: 'Quit the worker', enabled: !!s.workerAlive },
    { type: 'separator' },
    { id: 'quit', label: 'Quit Ain', enabled: true }
  ];
}

/* اللي بنقدر نعرفه عن الأيقونة من جوه البرنامج: موجودة، واتشالت ولا لأ،
   وحدودها على الشاشة. Electron ماعندهاش حاجة تقول «ظاهرة» ولا لأ، فالسطر
   بيقول اللي يعرفه وبيسيب الباقي مسمّى بدل ما يدّعي. الدالة بتاخد الأيقونة
   كوسيط عشان تتختبر من غير Electron. */
function trayFacts(t, tip) {
  if (!t) return 'tray: none';
  let destroyed = 'unknown';
  let bounds = 'bounds unknown';
  try { destroyed = t.isDestroyed() ? 'true' : 'false'; } catch (e) { destroyed = 'unknown (' + (e && e.message || e) + ')'; }
  try {
    const b = t.getBounds();
    if (b && (b.width || b.height)) bounds = 'bounds ' + b.x + ',' + b.y + ' ' + b.width + 'x' + b.height;
    else bounds = 'bounds 0x0 (the platform reported no rect)';
  } catch (e) { bounds = 'bounds unreadable: ' + (e && e.message || e); }
  const tail = tip ? ' tooltip="' + tip + '"' : '';
  return 'tray: exists destroyed=' + destroyed + ' ' + bounds + tail;
}

module.exports = {
  STATES: STATES, TERMINAL: TERMINAL,
  nowIso: nowIso, dirOf: dirOf, queueFile: queueFile, eventsFile: eventsFile,
  heartbeatFile: heartbeatFile, lockFile: lockFile, ensureDir: ensureDir,
  readJson: readJson, formatEvent: formatEvent, appendEvent: appendEvent,
  loadQueue: loadQueue, saveQueue: saveQueue, reconcile: reconcile,
  stateOf: stateOf, summarize: summarize, tailEvents: tailEvents, lastStop: lastStop, heartbeatAgeMs: heartbeatAgeMs,
  trayFacts: trayFacts, traySentence: traySentence, trayMenuTemplate: trayMenuTemplate
};
