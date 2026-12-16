'use strict';
/* عين — المساعد اللي بيبدّل النسخة بعد ما البرنامج يقفل.
   بيشتغل كعملية لوحدها (نفس ملف إلكترون بس بوضع node)، عشان يقدر ينقل مجلد
   app والبرنامج مش شغال. كل خطوة بتتكتب في اللوج، وأي فشل بيرجّع النسخة
   القديمة ويكتب السبب في ملف الحالة اللي البرنامج بيقراه في المرة الجاية.

   الترتيب: استنى البرنامج يقفل → مساحة → تحقق من المحضّر → app لـapp_prev →
   المحضّر لـapp → تحقق تاني → لو أي حاجة فشلت: رجّع app_prev. */

const fs = require('fs');
const path = require('path');
const { spawn } = require('child_process');

function arg(name, dflt) {
  const i = process.argv.indexOf('--' + name);
  return i >= 0 && process.argv[i + 1] !== undefined ? process.argv[i + 1] : dflt;
}

const resourcesDir = arg('resources', '');
const exePath = arg('exe', '');
const staged = arg('staged', '');
const fromVer = arg('from', '');
const toVer = arg('to', '');
const logFile = arg('log', '');
const statusFile = arg('status', '');
const pid = Number(arg('pid', '0'));
const waitSeconds = Number(arg('wait', '120'));
const noRestart = process.argv.indexOf('--no-restart') >= 0;
/* للاختبار فقط: بيلخبط الملف بعد النقل عشان نتأكد إن الرجوع بيحصل فعلاً.
   مفيش حاجة في البرنامج بتبعت الفلاج ده. */
const breakAfterMove = process.argv.indexOf('--break-after-move') >= 0;

const parent = path.dirname(resourcesDir);
const liveApp = path.join(resourcesDir, 'app');
const prevApp = path.join(parent, 'app_prev-' + (fromVer || 'old'));

function log(m) {
  const line = new Date().toISOString() + '  ' + m + '\n';
  try { fs.appendFileSync(logFile, line, 'utf8'); } catch (e) {}
}

function writeStatus(result, code, detail) {
  const o = { result: result, code: code || '', detail: detail || '', at: new Date().toISOString(), from: fromVer, to: toVer };
  try { fs.writeFileSync(statusFile, JSON.stringify(o), 'utf8'); } catch (e) { log('status write failed: ' + e.message); }
}

function startApp() {
  if (noRestart || !exePath) return;
  try {
    const c = spawn(exePath, [], { detached: true, stdio: 'ignore' });
    c.unref();
    log('app started');
  } catch (e) { log('start failed: ' + e.message); }
}

function alive(p) {
  if (!p) return false;
  try { process.kill(p, 0); return true; } catch (e) { return e.code === 'EPERM'; }
}

function treeBytes(dir) {
  let total = 0;
  try {
    fs.readdirSync(dir, { withFileTypes: true }).forEach(function (d) {
      const f = path.join(dir, d.name);
      if (d.isDirectory()) total += treeBytes(f);
      else if (d.isFile()) { try { total += fs.statSync(f).size; } catch (e) {} }
    });
  } catch (e) {}
  return total;
}

function rmrf(dir) { try { fs.rmSync(dir, { recursive: true, force: true }); } catch (e) {} }

function verify(dir, version) {
  /* بنستخدم نفس فحص التحديث، مش نسخة تانية منه. */
  let u = null;
  try { u = require(path.join(resourcesDir, 'app', 'updater.js')); } catch (e) {}
  if (!u || !u.verifyTree) { try { u = require(path.join(staged, 'updater.js')); } catch (e) { u = null; } }
  if (u && u.verifyTree) return u.verifyTree(dir, version || undefined);
  return { ok: false, code: 'NO_VERIFIER', error: 'مفيش فحص متاح' };
}

function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }

(async function () {
  log('start from=' + fromVer + ' to=' + toVer);
  try {
    const deadline = Date.now() + waitSeconds * 1000;
    while (alive(pid) && Date.now() < deadline) await sleep(500);
    if (alive(pid)) { log('app still running'); writeStatus('fail', 'APP_STILL_RUNNING', ''); startApp(); return; }
    log('app exited');

    if (!fs.existsSync(liveApp)) { log('no live app'); writeStatus('fail', 'NO_LIVE_APP', 'app'); startApp(); return; }
    const need = treeBytes(staged) + 64 * 1024 * 1024;
    let free = null;
    try { const st = fs.statfsSync(parent); free = Number(st.bavail) * Number(st.bsize); } catch (e) {}
    log('free=' + free + ' need=' + need);
    if (free !== null && free < need) { writeStatus('fail', 'DISK_SPACE', ''); startApp(); return; }

    const v = verify(staged, toVer);
    if (!v.ok) { log('staged verify failed: ' + (v.file || v.code)); writeStatus('fail', 'STAGED_VERIFY', v.file || v.code || ''); startApp(); return; }
    log('staged verified: ' + v.files + ' files, ' + v.hashed + ' hashed');

    rmrf(prevApp);
    try { fs.renameSync(liveApp, prevApp); }
    catch (e) { log('move app -> prev failed: ' + e.message); writeStatus('fail', 'MOVE_APP_FAILED', 'app'); startApp(); return; }
    log('old app moved to ' + path.basename(prevApp));

    try { fs.renameSync(staged, liveApp); }
    catch (e) {
      log('move staged -> app failed: ' + e.message);
      rmrf(liveApp);
      try { fs.renameSync(prevApp, liveApp); writeStatus('rollback', 'MOVE_STAGED_FAILED', 'app'); }
      catch (e2) { log('rollback failed: ' + e2.message); writeStatus('fail', 'ROLLBACK_FAILED', 'app'); }
      startApp();
      return;
    }
    log('new app in place');
    if (breakAfterMove) {
      /* الهوك بيلخبط ملف مذكور في القايمة نفسها. قبل كده كان بيضيف ملف جديد،
         والقايمة مابتسألش عن ملفات مش فيها، فالفحص كان بيعدّي والرجوع ما كانش
         بيتجرب خالص. */
      try {
        const man = JSON.parse(fs.readFileSync(path.join(liveApp, 'ui-manifest.json'), 'utf8'));
        const first = Object.keys(man.files || {}).sort()[0];
        if (first) fs.appendFileSync(path.join(liveApp, first.split('/').join(path.sep)), 'tampered after the move\n');
        log('TEST HOOK: tampered ' + (first || 'nothing'));
      } catch (e) { log('TEST HOOK failed: ' + e.message); }
    }

    const v2 = verify(liveApp, toVer);
    if (!v2.ok) {
      log('post-swap verify failed: ' + (v2.file || v2.code));
      rmrf(liveApp);
      try { fs.renameSync(prevApp, liveApp); writeStatus('rollback', 'VERIFY_FAILED', v2.file || v2.code || ''); }
      catch (e) { log('rollback failed: ' + e.message); writeStatus('fail', 'ROLLBACK_FAILED', v2.file || ''); }
      startApp();
      return;
    }
    log('post-swap verified');
    writeStatus('ok', '', '');
    startApp();
  } catch (e) {
    log('unexpected: ' + e.message);
    writeStatus('fail', 'HELPER_ERROR', e.message);
    startApp();
  }
})();
