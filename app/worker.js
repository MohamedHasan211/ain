'use strict';
/* عين — العامل اللي بيفضل شغال بعد ما النافذة تقفل.

   عملية لوحدها، مش خيط جوه النافذة. بتاخد الشغل من قايمة على القرص، وبتكتب
   لكل شغلانة بداية ونهاية، وبتكتب سطر وقوف قبل أي خروج. لو العملية اتقتلت
   قبل ما تكتب، التشغيل اللي بعدها بيلاقي شغلانة بدأت من غير نهاية ويحوّلها
   «اتقطعت» بسبب — مفيش شغلانة بتفضل «شغالة» للأبد.

   اللي بيعمله: نفس الشغل اللي التطبيق بيعمله والنافذة مفتوحة، مكمّل:
   فحص التحديث، وتنفيذ خطة بدأها هو بنفسه. مابيبدأش حاجة من نفسه. */

const fs = require('fs');
const path = require('path');
const { spawn } = require('child_process');
const W = require('./workerlib.js');

function arg(name, dflt) {
  const i = process.argv.indexOf('--' + name);
  return i >= 0 && process.argv[i + 1] !== undefined ? process.argv[i + 1] : dflt;
}

const root = arg('dir', '');
const appDir = arg('app', __dirname);
const resources = arg('resources', '');
const version = arg('version', '0.0.0');
const idleExitMs = Number(arg('idle-exit-ms', String(10 * 60 * 1000)));
const STALE_MS = Number(arg('stale-ms', '15000'));
const stopFile = path.join(W.dirOf(root), 'stop-request.json');
const lockPath = W.lockFile(root);

let stopping = false;
let currentJob = null;
let currentChild = null;
let lastJobAt = Date.now();

function alive(pid) {
  if (!pid) return false;
  try { process.kill(pid, 0); return true; } catch (e) { return e.code === 'EPERM'; }
}

function readStop() { return W.readJson(stopFile, null); }
function clearStop() { try { fs.rmSync(stopFile, { force: true }); } catch (e) {} }

function writeHeartbeat() {
  const at = W.nowIso();
  try {
    fs.writeFileSync(W.heartbeatFile(root), JSON.stringify({ pid: process.pid, at: at, jobId: currentJob ? currentJob.id : '' }), 'utf8');
  } catch (e) {}
}

function saveQueue(q) { W.saveQueue(root, q); }

function pickJob(q) {
  for (let i = 0; i < q.jobs.length; i++) {
    if (q.jobs[i].state === 'waiting') return q.jobs[i];
  }
  return null;
}

/* تنفيذ الشغلانة. كل فرع بيرجّع {ok, code, why, result, from}، والسطر
   الأخير بيتكتب في المكان اللي بينادي. */
function runUpdateCheck(job) {
  return new Promise(function (resolve) {
    let updater;
    try { updater = require(path.join(appDir, 'updater.js')); }
    catch (e) { resolve({ ok: false, code: 'NO_UPDATER', why: 'the updater module could not be loaded: ' + e.message, from: 'require' }); return; }
    Promise.resolve(updater.check({ current: version })).then(function (r) {
      if (!r || r.ok === false) {
        resolve({ ok: false, code: (r && r.code) || 'CHECK_FAILED', why: (r && (r.error_en || r.error)) || 'the check failed', from: 'updater.check' });
        return;
      }
      if (r.update) {
        try { updater.writeLast(resources, { state: 'newer', latest: r.update.version }); } catch (e) {}
        resolve({ ok: true, result: 'newer ' + r.update.version, why: '', from: 'updater.check' });
        return;
      }
      try { updater.writeLast(resources, { state: 'current', latest: r.latest || version }); } catch (e) {}
      resolve({ ok: true, result: 'current ' + (r.latest || version), why: '', from: 'updater.check' });
    }).catch(function (e) {
      resolve({ ok: false, code: 'CHECK_THREW', why: String(e && e.message || e), from: 'updater.check' });
    });
  });
}

/* الشغل بتاع المحرّك: نفس المسار اللي النافذة بتستخدمه (بايثون المضمّن +
   السكربت جوه التطبيق)، وبنقدر نوقفه من بره. */
function runEngine(job) {
  return new Promise(function (resolve) {
    const engMod = require(path.join(appDir, 'engine.js'));
    const eng = engMod.resolveEngine(appDir);
    const interp = engMod.resolveInterpreter(appDir);
    if (!eng.script) { resolve({ ok: false, code: 'NO_ENGINE', why: 'the engine is not bundled with this build', from: 'resolveEngine' }); return; }
    const exe = interp.exe;
    if (!exe) { resolve({ ok: false, code: 'NO_PYTHON', why: 'no bundled Python and none on the machine', from: 'resolveInterpreter' }); return; }
    let out = '', err = '';
    let child;
    try {
      child = spawn(exe, [eng.script].concat(job.args || []), { cwd: eng.dir, env: Object.assign({}, process.env, { AIN_SURFACE: 'worker' }), windowsHide: true });
    } catch (e) {
      resolve({ ok: false, code: 'SPAWN', why: String(e && e.message || e), from: 'spawn' });
      return;
    }
    currentChild = child;
    child.stdout.on('data', function (d) { out += d.toString('utf8'); });
    child.stderr.on('data', function (d) { err += d.toString('utf8'); });
    child.on('error', function (e) {
      currentChild = null;
      resolve({ ok: false, code: 'SPAWN', why: String(e && e.message || e), from: 'spawn' });
    });
    child.on('close', function (code) {
      currentChild = null;
      const undo = (out.match(/ain do undo "([^"]+)" --yes/) || [])[1] || '';
      if (code === 0) { resolve({ ok: true, result: 'exit 0', why: '', from: 'engine', undo: undo, out: out.slice(-2000) }); return; }
      const last = (err.trim().split('\n').pop() || out.trim().split('\n').pop() || '').slice(0, 200);
      resolve({ ok: false, code: 'EXIT_' + code, why: last || 'the engine exited with code ' + code, from: 'engine', undo: undo });
    });
  });
}

function execute(job) {
  if (job.kind === 'update-check') return runUpdateCheck(job);
  if (job.kind === 'engine') return runEngine(job);
  return Promise.resolve({ ok: false, code: 'NOT_ALLOWED', why: 'the worker does not run this kind of job: ' + job.kind, from: 'whitelist' });
}

function finishJob(job, res) {
  const endedAt = W.nowIso();
  job.endedAt = endedAt;
  job.state = res.ok ? 'done' : 'failed';
  job.result = res.result || '';
  job.code = res.code || '';
  job.why = res.why || '';
  job.from = res.from || '';
  job.undo = res.undo || '';
  const ms = job.startedAt ? (Date.parse(endedAt) - Date.parse(job.startedAt)) : 0;
  if (res.ok) {
    W.appendEvent(root, 'job.done', { id: job.id, kind: job.kind, ms: ms, result: res.result || 'ok' });
  } else {
    W.appendEvent(root, 'job.fail', { id: job.id, kind: job.kind, ms: ms, code: res.code || 'FAILED', why: res.why || 'no reason given', from: res.from || 'unknown' });
  }
}

async function tick() {
  const loaded = W.loadQueue(root);
  const q = loaded.queue;
  const job = pickJob(q);
  if (!job) return false;
  job.state = 'running';
  job.startedAt = W.nowIso();
  job.attempt = (job.attempt || 0) + 1;
  currentJob = job;
  lastJobAt = Date.now();
  saveQueue(q);
  writeHeartbeat();
  W.appendEvent(root, 'job.start', { id: job.id, kind: job.kind, source: job.source || 'unknown', attempt: job.attempt });
  const res = await execute(job);
  if (res && res.code === 'STOPPED') {
    job.state = 'failed';
    job.endedAt = W.nowIso();
    job.code = 'STOPPED';
    job.why = 'you stopped it';
    W.appendEvent(root, 'job.fail', { id: job.id, kind: job.kind, code: 'STOPPED', why: 'you stopped it' });
  } else {
    finishJob(job, res || { ok: false, code: 'NO_RESULT', why: 'the job returned nothing' });
  }
  currentJob = null;
  saveQueue(q);
  writeHeartbeat();
  return true;
}

function stop(reason, extra) {
  if (stopping) return;
  stopping = true;
  W.appendEvent(root, 'stop', Object.assign({ pid: process.pid, reason: reason }, extra || {}));
  try { fs.rmSync(lockPath, { force: true }); } catch (e) {}
  process.exit(reason === 'crash' ? 1 : 0);
}

function boot() {
  if (!root) { console.error('worker: no --dir'); process.exit(2); }
  W.ensureDir(root);
  /* القفل لوحده مش دليل: على ويندوز رقم العملية بياخده برنامج تاني بعد
     إعادة تشغيل، فـ«العملية دي عايشة» تبقى صح والقفل بتاع عامل مات من
     ساعات. القفل بيتحسب صح بس لو صاحبه عايش وقلبه لسه بينبض. غير كده
     بيتاخد، والسطر بيقول مين كان صاحبه وليه اتاخد. */
  const prev = W.readJson(lockPath, null);
  if (prev && prev.pid && prev.pid !== process.pid && alive(prev.pid)) {
    const age = W.heartbeatAgeMs(root);
    const hb = W.readJson(W.heartbeatFile(root), null);
    const fresh = !!(hb && hb.pid === prev.pid && age !== null && age <= STALE_MS);
    if (fresh) {
      W.appendEvent(root, 'start', { pid: process.pid, note: 'already running', other: prev.pid });
      process.exit(0);
    }
    W.appendEvent(root, 'lock.stale', {
      pid: prev.pid,
      why: 'the lock names pid ' + prev.pid + ', which is alive, but ' +
        (age === null ? 'there is no heartbeat' : 'its heartbeat is ' + Math.round(age / 1000) + 's old') +
        (hb && hb.pid ? ' (last heartbeat pid ' + hb.pid + ')' : '') + ', so it is not this worker'
    });
  }
  try { fs.writeFileSync(lockPath, JSON.stringify({ pid: process.pid, at: W.nowIso() }), 'utf8'); } catch (e) {}

  const loaded = W.loadQueue(root);
  const fixed = W.reconcile(loaded.queue, { why: 'the worker stopped while this was running' });
  fixed.changed.forEach(function (id) {
    W.appendEvent(root, 'job.interrupted', { id: id, why: 'the worker stopped while this was running' });
  });
  saveQueue(fixed.queue);
  W.appendEvent(root, 'start', { pid: process.pid, version: version, jobs: (fixed.queue.jobs || []).length, source: arg('source', 'app-launch') });
  writeHeartbeat();
  clearStop();

  const hb = setInterval(writeHeartbeat, 3000);

  process.on('uncaughtException', function (e) {
    stop('crash', { error: String(e && e.message || e), stack: String(e && e.stack || '').split('\n').slice(0, 4).join(' | ') });
  });
  process.on('unhandledRejection', function (e) {
    stop('crash', { error: String(e && e.message || e), stack: 'unhandledRejection' });
  });
  process.on('SIGTERM', function () { stop('signal', { signal: 'SIGTERM' }); });
  process.on('SIGINT', function () { stop('signal', { signal: 'SIGINT' }); });

  (async function loop() {
    while (!stopping) {
      const req = readStop();
      if (req && req.quit) { clearInterval(hb); stop('quit', { requested: 'window or tray' }); return; }
      if (req && req.jobId && currentChild && currentJob && req.jobId === currentJob.id) {
        try { currentChild.kill(); } catch (e) {}
        clearStop();
      }
      const did = await tick();
      if (!did) {
        if (Date.now() - lastJobAt > idleExitMs) { clearInterval(hb); stop('idle', { idle_ms: idleExitMs }); return; }
        await new Promise(function (r) { setTimeout(r, 1000); });
      }
    }
  })();
}

boot();
