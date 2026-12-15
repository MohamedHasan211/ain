'use strict';
/* عين — التحديث الذاتي. نفس مسار راكزا، ومغيّر فيه حاجتين بس: المستودع واسم
   الملف، لأن المسار ده هو اللي بيمنع نسخة نصف-منقولة على جهاز محمد:
   ١) بيقرا آخر إصدار من جيت هب. ٢) بينزّل الـzip. ٣) بيتأكد إن الشجرة كلها
   مطابقة لقايمة ui-manifest.json (حجم كل ملف وبصمته). ٤) مساعد PowerShell
   بيستنى البرنامج يقفل، بينقل app لـapp_prev، بيحط الجديد، وبيتحقق تاني بعد
   التبديل. أي فشل بيرجّع app_prev ويكتب السبب في ملف حالة بيقراه البرنامج. */

const fs = require('fs');
const path = require('path');
const os = require('os');
const https = require('https');
const http = require('http');
const { spawn } = require('child_process');
const crypto = require('crypto');

const MANIFEST_NAME = 'ui-manifest.json';
const HASH_LIMIT = 8 * 1024 * 1024;
const REPO = { owner: 'MohamedHasan211', repo: 'ain' };
const ASSET_RE = /^Ain-App-(\d+\.\d+\.\d+)\.zip$/;
const STATUS_NAME = 'ain-update-status.json';
const PROCESS_NAME = 'Ain';

function cmpVer(a, b) {
  const pa = String(a || '0').replace(/^v/i, '').split('.').map(function (x) { return parseInt(x, 10) || 0; });
  const pb = String(b || '0').replace(/^v/i, '').split('.').map(function (x) { return parseInt(x, 10) || 0; });
  for (let i = 0; i < 3; i++) {
    const x = pa[i] || 0, y = pb[i] || 0;
    if (x !== y) return x > y ? 1 : -1;
  }
  return 0;
}

function request(url, opts, redirects) {
  opts = opts || {};
  redirects = redirects === undefined ? 5 : redirects;
  return new Promise(function (resolve, reject) {
    const u = new URL(url);
    const mod = u.protocol === 'http:' ? http : https;
    const headers = Object.assign({ 'User-Agent': 'Ain-Updater', 'Accept': 'application/vnd.github+json' }, opts.headers || {});
    if (opts.token) headers['Authorization'] = 'Bearer ' + opts.token;
    const req = mod.request({ protocol: u.protocol, hostname: u.hostname, port: u.port || undefined,
      path: u.pathname + u.search, method: opts.method || 'GET', headers: headers, timeout: 30000 },
      function (res) {
        if (res.statusCode >= 300 && res.statusCode < 400 && res.headers.location && redirects > 0) {
          res.resume();
          return resolve(request(new URL(res.headers.location, url).toString(), opts, redirects - 1));
        }
        if (opts.toFile) {
          if (res.statusCode !== 200) { res.resume(); return reject(Object.assign(new Error('HTTP ' + res.statusCode), { status: res.statusCode })); }
          const tmp = opts.toFile + '.part';
          const out = fs.createWriteStream(tmp);
          let bytes = 0;
          res.on('data', function (c) { bytes += c.length; if (opts.onProgress) opts.onProgress(bytes, Number(res.headers['content-length'] || 0)); });
          res.pipe(out);
          out.on('finish', function () {
            out.close(function () {
              try { fs.renameSync(tmp, opts.toFile); } catch (e) { return reject(e); }
              resolve({ status: 200, bytes: bytes, file: opts.toFile });
            });
          });
          out.on('error', reject);
          return;
        }
        let body = '';
        res.setEncoding('utf8');
        res.on('data', function (c) { body += c; });
        res.on('end', function () { resolve({ status: res.statusCode, body: body }); });
      });
    req.on('timeout', function () { req.destroy(new Error('انتهى وقت الاتصال بجيت هب')); });
    req.on('error', reject);
    req.end();
  });
}

const MANIFEST_ASSET = 'Ain-update.json';
const DEFAULT_MANIFEST_URL = 'https://github.com/MohamedHasan211/ain/releases/latest/download/' + MANIFEST_ASSET;

function manifestUrl(opts) { return String((opts && opts.manifestUrl) || DEFAULT_MANIFEST_URL); }

/* خلاصة التحديث: الإصدار، رابط الملف، بصمته، حجمه، وسطر عن اللي اتغير. البصمة
   والحجم شرط مش اختياري: من غيرهم مفيش تنزيل، لأن تنزيل من غير بصمة بيخلي
   التحقق كلام. */
function readManifestText(txt) {
  let j;
  try { j = JSON.parse(stripBom(txt)); } catch (e) { return { ok: false, code: 'BAD_MANIFEST', error: 'خلاصة التحديث مش JSON مقروء.', error_en: 'The update feed is not readable JSON.' }; }
  const version = String(j.version || j.tag || '').replace(/^v/i, '');
  if (!/^\d+\.\d+\.\d+$/.test(version)) return { ok: false, code: 'BAD_MANIFEST', error: 'خلاصة التحديث مفيهاش رقم إصدار سليم.', error_en: 'The update feed has no valid version number.' };
  const url = String(j.url || j.zip || '');
  if (!/^https?:\/\//.test(url)) return { ok: false, code: 'BAD_MANIFEST', error: 'خلاصة التحديث مفيهاش رابط للملف.', error_en: 'The update feed has no file link.' };
  const sha256 = String(j.sha256 || '').toLowerCase();
  if (!/^[0-9a-f]{64}$/.test(sha256)) return { ok: false, code: 'BAD_MANIFEST', error: 'خلاصة التحديث مفيهاش بصمة sha256، ومش هننزّل من غيرها.', error_en: 'The update feed has no sha256, and nothing is downloaded without one.' };
  const size = Number(j.size || j.bytes || 0);
  if (!(size > 0)) return { ok: false, code: 'BAD_MANIFEST', error: 'خلاصة التحديث مفيهاش حجم الملف.', error_en: 'The update feed has no file size.' };
  return { ok: true, manifest: { version: version, url: url, sha256: sha256, size: size, notes: String(j.notes || ''), at: String(j.at || j.publishedAt || ''), manifest: String(j.manifest || '') } };
}

/* الفحص: بيقرا الخلاصة ويقارن. الرد بيقول حالة واحدة بس: current أو newer،
   أو خطأ بالسبب. مفيش «ولا حاجة» صامتة. */
async function check(opts) {
  opts = opts || {};
  const current = opts.current || '0.0.0';
  const checkedAt = new Date().toISOString();
  let got = null;
  if (opts.manifest) got = readManifestText(JSON.stringify(opts.manifest));
  if (!got) {
    let res = null;
    try { res = await request(manifestUrl(opts), {}); }
    catch (e) { got = { ok: false, code: 'NETWORK', error: 'مش قادر أوصل لخلاصة التحديث: ' + (e.message || 'خطأ شبكة'),
        error_en: 'Could not reach the update feed: ' + (e.message || 'network error') }; }
    if (!got) {
      if (res.status === 200) got = readManifestText(res.body);
      else if (res.status === 404) got = { ok: false, code: 'NO_FEED', error: 'مفيش خلاصة تحديث منشورة لسه، فالفحص مالوش حاجة يقارن بيها.',
        error_en: 'No update feed is published yet, so there is nothing to compare against.' };
      else got = { ok: false, code: 'HTTP', error: 'سيرفر التحديث رجّع ' + res.status,
        error_en: 'The update server answered ' + res.status };
    }
  }
  if (!got.ok) return { ok: false, code: got.code, error: got.error, error_en: got.error_en || '', current: current, checkedAt: checkedAt };
  const m = got.manifest;
  const state = cmpVer(m.version, current) > 0 ? 'newer' : 'current';
  return { ok: true, current: current, checkedAt: checkedAt, state: state,
    latest: m.version, update: state === 'newer' ? m : null };
}

/* تنزيل بيكمّل: لو فيه .part، بنبعت Range ونكمّل عليه. سيرفر بيرد ٢٠٠ على
   طلب استكمال معناه إنه مش بيدعم الاستكمال، فبنكتب من الأول بدل ما نلزق
   بايتات فوق بايتات. */
function fetchRange(url, part, from, onProgress, redirects) {
  redirects = redirects === undefined ? 5 : redirects;
  return new Promise(function (resolve, reject) {
    const u = new URL(url);
    const mod = u.protocol === 'http:' ? http : https;
    const headers = { 'User-Agent': 'Ain-Updater' };
    if (from > 0) headers['Range'] = 'bytes=' + from + '-';
    const req = mod.request({ protocol: u.protocol, hostname: u.hostname, port: u.port || undefined,
      path: u.pathname + u.search, method: 'GET', headers: headers, timeout: 60000 },
      function (res) {
        if (res.statusCode >= 300 && res.statusCode < 400 && res.headers.location && redirects > 0) {
          res.resume();
          return resolve(fetchRange(new URL(res.headers.location, url).toString(), part, from, onProgress, redirects - 1));
        }
        if (res.statusCode !== 200 && res.statusCode !== 206) {
          res.resume();
          return reject(Object.assign(new Error('HTTP ' + res.statusCode), { status: res.statusCode }));
        }
        const append = res.statusCode === 206 && from > 0;
        const out = fs.createWriteStream(part, { flags: append ? 'a' : 'w' });
        let got = append ? from : 0;
        let settled = false;
        /* الاتصال اللي بيتقطع ما يسيبش الوعد معلّق: من غير السطرين دول،
           الطلب بيقعد مستني للأبد والواجهة بتفضل بتقول «بنزّل». */
        function fail(e) {
          if (settled) return;
          settled = true;
          try { out.destroy(); } catch (x) {}
          reject(e instanceof Error ? e : new Error(String(e)));
        }
        res.on('data', function (c) {
          got += c.length;
          if (onProgress) onProgress(got, Number(res.headers['content-length'] || 0) + (append ? from : 0));
        });
        res.on('aborted', function () { fail(new Error('الاتصال اتقطع')); });
        res.on('error', fail);
        out.on('error', fail);
        out.on('finish', function () {
          if (settled) return;
          settled = true;
          out.close(function () { resolve({ status: res.statusCode, bytes: got, resumed: append }); });
        });
        res.pipe(out);
      });
    req.on('timeout', function () { req.destroy(new Error('انتهى وقت التنزيل')); });
    req.on('error', reject);
    req.end();
  });
}

async function download(info, opts) {
  opts = opts || {};
  if (!info || !info.url) return { ok: false, code: 'NO_URL', error: 'مفيش ملف للتحديث.' };
  const dir = opts.dir || fs.mkdtempSync(path.join(os.tmpdir(), 'ain-dl-'));
  try { fs.mkdirSync(dir, { recursive: true }); } catch (e) {}
  const file = path.join(dir, 'Ain-App-' + (info.version || 'update') + '.zip');
  const part = file + '.part';
  let have = 0;
  try { have = fs.statSync(part).size; } catch (e) { have = 0; }
  if (info.size && have > Number(info.size)) { try { fs.unlinkSync(part); } catch (e) {} have = 0; }
  let r;
  try { r = await fetchRange(info.url, part, have, opts.onProgress); }
  catch (e) { return { ok: false, code: 'NETWORK', error: 'التنزيل وقف: ' + (e.message || 'خطأ'), error_en: 'The download stopped: ' + (e.message || 'network error'), bytes: have }; }
  if (info.size && r.bytes !== Number(info.size)) {
    return { ok: false, code: 'SIZE', error: 'نزل ' + r.bytes + ' بايت والخلاصة بتقول ' + info.size + '.', bytes: r.bytes };
  }
  if (info.sha256) {
    const digest = sha256File(part);
    if (digest !== String(info.sha256).toLowerCase()) {
      try { fs.unlinkSync(part); } catch (e) {}
      return { ok: false, code: 'HASH', error: 'بصمة الملف مش مطابقة للخلاصة، والملف اتمسح.' };
    }
  }
  try { fs.renameSync(part, file); } catch (e) { return { ok: false, code: 'RENAME', error: String(e.message) }; }
  return { ok: true, file: file, bytes: r.bytes, resumed: r.resumed, dir: dir };
}

function runCmd(cmd, args) {
  return new Promise(function (resolve) {
    const p = spawn(cmd, args, { windowsHide: true });
    let err = '';
    p.stderr.on('data', function (d) { err += d.toString(); });
    p.on('error', function (e) { resolve({ code: -1, error: e.message }); });
    p.on('close', function (code) { resolve({ code: code, error: err }); });
  });
}

async function extractTo(zipFile, dir) {
  let r;
  if (process.platform === 'win32') {
    r = await runCmd('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command',
      "Expand-Archive -LiteralPath '" + zipFile.replace(/'/g, "''") + "' -DestinationPath '" + dir.replace(/'/g, "''") + "' -Force"]);
  } else {
    r = await runCmd('unzip', ['-q', '-o', zipFile, '-d', dir]);
  }
  if (r.code !== 0) return { ok: false, code: 'UNZIP', error: 'فك الضغط فشل: ' + (r.error || ('كود ' + r.code)), dir: dir };
  return { ok: true, dir: dir };
}

async function extract(zipFile) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'ain-upd-'));
  const r = await extractTo(zipFile, dir);
  return r.ok ? { ok: true, dir: dir } : r;
}

/* التحضير: بنفك في مجلد جوه مكان التثبيت، مش فوق التطبيق الشغال، وبنتحقق من
   الشجرة كلها قبل أي كلام عن تبديل. */
async function stage(info, opts) {
  opts = opts || {};
  const installDir = opts.installDir;
  if (!installDir) return { ok: false, code: 'NOT_INSTALLED', error: 'البرنامج شغال من مكان مش مثبّت، فالتحديث الذاتي مش متاح.' };
  if (!opts.zipFile) return { ok: false, code: 'NO_FILE', error: 'مفيش ملف نزل.' };
  const dest = path.join(installDir, '.ain-update', 'stage', String((info && info.version) || 'update'));
  try { fs.rmSync(dest, { recursive: true, force: true }); } catch (e) {}
  try { fs.mkdirSync(dest, { recursive: true }); } catch (e) { return { ok: false, code: 'STAGE_DIR', error: String(e.message) }; }
  const ex = await extractTo(opts.zipFile, dest);
  if (!ex.ok) return ex;
  const appDir = findAppDir(dest);
  if (!appDir) return { ok: false, code: 'NO_APP_DIR', error: 'الملف اللي نزل مفيهوش فولدر app.' };
  const v = verifyTree(appDir, (info && info.version) || undefined);
  if (!v.ok) return { ok: false, code: v.code || 'STAGED_VERIFY', file: v.file || '', error: 'النسخة اللي اتفكت مش سليمة: ' + (v.error || ''), dir: appDir };
  return { ok: true, dir: appDir, version: v.version, files: v.files, hashed: v.hashed };
}

function findAppDir(dir) {
  const a = path.join(dir, 'app');
  if (fs.existsSync(path.join(a, 'package.json'))) return a;
  if (fs.existsSync(path.join(dir, 'package.json'))) return dir;
  return null;
}

function sha256File(file) { return crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex'); }
function stripBom(txt) { return String(txt || '').replace(/^\uFEFF/, ''); }

function treeBytes(dir) {
  let total = 0;
  fs.readdirSync(dir, { withFileTypes: true }).forEach(function (d) {
    const f = path.join(dir, d.name);
    if (d.isDirectory()) total += treeBytes(f);
    else if (d.isFile()) { try { total += fs.statSync(f).size; } catch (e) {} }
  });
  return total;
}

function freeBytes(dir) {
  try { const st = fs.statfsSync(dir); return Number(st.bavail) * Number(st.bsize); } catch (e) { return null; }
}

/* التحقق: package.json + القايمة + كل ملف فيها. الحجم لكل ملف، والبصمة لكل ملف
   لحد ٨ ميجا (الملفات الكبيرة بتتقارن بالحجم بالظبط، لأن بصمتها في كل تحديث
   بتاخد وقت من غير فايدة). */
function verifyTree(appDir, expectVersion, opts) {
  opts = opts || {};
  const hashLimit = typeof opts.hashLimit === 'number' ? opts.hashLimit : HASH_LIMIT;
  if (!appDir) return { ok: false, code: 'NO_APP_DIR', error: 'الملف اللي نزل مفيهوش فولدر app.' };
  const pkgFile = path.join(appDir, 'package.json');
  if (!fs.existsSync(pkgFile)) return { ok: false, code: 'NO_PACKAGE', error: 'الملف مفيهوش package.json.' };
  let pkg;
  try { pkg = JSON.parse(stripBom(fs.readFileSync(pkgFile, 'utf8'))); } catch (e) { return { ok: false, code: 'BAD_PACKAGE', error: 'package.json مش مقروء.' }; }
  if (expectVersion && String(pkg.version) !== String(expectVersion)) {
    return { ok: false, code: 'VERSION_MISMATCH', error: 'الإصدار جوه الملف (' + pkg.version + ') مش اللي متوقع (' + expectVersion + ').' };
  }
  const manFile = path.join(appDir, MANIFEST_NAME);
  if (!fs.existsSync(manFile)) return { ok: false, code: 'NO_MANIFEST', error: 'الملف مفيهوش ' + MANIFEST_NAME + '، ومش هنبدّل نسخة من غير قايمة ملفات.' };
  let man;
  try { man = JSON.parse(stripBom(fs.readFileSync(manFile, 'utf8'))); } catch (e) { return { ok: false, code: 'BAD_MANIFEST', error: MANIFEST_NAME + ' مش مقروء.' }; }
  if (!man || !man.files || typeof man.files !== 'object' || Array.isArray(man.files)) {
    return { ok: false, code: 'BAD_MANIFEST', error: MANIFEST_NAME + ' مفيهوش قايمة ملفات.' };
  }
  if (String(man.version) !== String(pkg.version)) {
    return { ok: false, code: 'MANIFEST_VERSION', error: 'قايمة الملفات لإصدار ' + man.version + ' والمجلد ' + pkg.version + '.' };
  }
  const names = Object.keys(man.files).sort();
  if (!names.length) return { ok: false, code: 'BAD_MANIFEST', error: MANIFEST_NAME + ' فاضي.' };
  let hashed = 0;
  for (let i = 0; i < names.length; i++) {
    const rel = names[i];
    const want = man.files[rel] || {};
    const f = path.join(appDir, rel.split('/').join(path.sep));
    if (!fs.existsSync(f)) return { ok: false, code: 'MISSING_FILE', file: rel, error: 'ناقص من النسخة: ' + rel };
    const st = fs.statSync(f);
    if (Number(want.size) !== st.size) return { ok: false, code: 'SIZE_MISMATCH', file: rel, error: 'حجم ' + rel + ' مش زي القايمة (' + st.size + ' ≠ ' + want.size + ').' };
    if (st.size <= hashLimit && want.sha256) {
      if (sha256File(f) !== String(want.sha256)) return { ok: false, code: 'HASH_MISMATCH', file: rel, error: 'بصمة ' + rel + ' مش زي القايمة.' };
      hashed++;
    }
  }
  return { ok: true, version: pkg.version, files: names.length, hashed: hashed };
}

function statusFile(resourcesDir) { return path.join(path.dirname(resourcesDir), STATUS_NAME); }

/* نتيجة آخر فحص بتتسجل جنب ملف الحالة، عشان الخانة تفتح وهي عارفة آخر حاجة
   اتقالت، بدل ما تفتح فاضية وتستنى. */
const LAST_NAME = 'ain-update-last.json';

function lastFile(resourcesDir) { return path.join(path.dirname(resourcesDir), LAST_NAME); }

function readLast(resourcesDir) {
  try {
    const f = lastFile(resourcesDir);
    if (!fs.existsSync(f)) return null;
    const j = JSON.parse(stripBom(fs.readFileSync(f, 'utf8')));
    if (!j || typeof j !== 'object') return null;
    return { at: String(j.at || ''), state: String(j.state || ''), latest: String(j.latest || ''),
      error: String(j.error || ''), code: String(j.code || '') };
  } catch (e) { return null; }
}

function writeLast(resourcesDir, rec) {
  const o = { at: new Date().toISOString(), state: String((rec && rec.state) || ''),
    latest: String((rec && rec.latest) || ''), error: String((rec && rec.error) || ''),
    error_en: String((rec && rec.error_en) || ''), code: String((rec && rec.code) || '') };
  try { fs.writeFileSync(lastFile(resourcesDir), JSON.stringify(o), 'utf8'); } catch (e) { return null; }
  return o;
}

/* الفحص في الخلفية مرة كل ٢٤ ساعة، مش كل فتحة. النتيجة بتتسجل، ومفيش تنزيل
   ولا تثبيت من نفسه: الفحص بيقول، والقرار لمحمد. */
function shouldCheckOnLaunch(last, nowMs, hours) {
  const gap = (typeof hours === 'number' ? hours : 24) * 3600 * 1000;
  if (!last || !last.at) return true;
  const then = Date.parse(last.at);
  if (!isFinite(then)) return true;
  return (nowMs - then) >= gap;
}

/* تنضيف مجلدات التحضير القديمة. بيسيب المحضّر الحالي (اللي ممكن يتثبت)،
   وما بيلمسش app_prev-* أبداً: دي نسخة الرجوع. */
function cleanupStaging(installDir, opts) {
  opts = opts || {};
  const removed = [];
  const kept = [];
  const root = path.join(installDir, '.ain-update', 'stage');
  let keep = String(opts.keepVersion || '');
  let names = [];
  try { names = fs.readdirSync(root); } catch (e) { return { removed: removed, kept: kept, ok: true }; }
  /* لو مفيش إصدار محدّد، بنسيب أحدث محضّر (اللي ممكن يكون مستني التثبيت)
     وبنشيل الأقدم. */
  if (!keep && names.length > 1) {
    const byTime = names.map(function (n) {
      let t = 0;
      try { t = fs.statSync(path.join(root, n)).mtimeMs; } catch (e) {}
      return { n: n, t: t };
    }).sort(function (a, b) { return b.t - a.t; });
    keep = byTime[0].n;
  }
  names.forEach(function (name) {
    const full = path.join(root, name);
    if (keep && name === keep) { kept.push(name); return; }
    try { fs.rmSync(full, { recursive: true, force: true }); removed.push(name); } catch (e) { kept.push(name); }
  });
  /* مساعدات التبديل اللي خلصت بتتشال كمان؛ ملف اللوج بيفضل. */
  const helpers = path.join(installDir, '.ain-update');
  let files = [];
  try { files = fs.readdirSync(helpers); } catch (e) { files = []; }
  files.forEach(function (name) {
    if (!/^swapper-\d+\.js$/.test(name)) return;
    try { fs.rmSync(path.join(helpers, name), { force: true }); } catch (e) {}
  });
  return { removed: removed, kept: kept, ok: true };
}

function readStatusDetail(resourcesDir) {
  try {
    const f = statusFile(resourcesDir);
    if (!fs.existsSync(f)) return null;
    const j = JSON.parse(stripBom(fs.readFileSync(f, 'utf8')));
    const result = String(j.result || '').trim();
    if (result !== 'ok' && result !== 'fail' && result !== 'rollback') return null;
    return { result: result, code: String(j.code || ''), detail: String(j.detail || ''), at: String(j.at || ''), from: String(j.from || ''), to: String(j.to || '') };
  } catch (e) { return null; }
}
function readStatus(resourcesDir) { const d = readStatusDetail(resourcesDir); return d ? d.result : null; }

function writeStatusDetail(resourcesDir, obj) {
  const o = { result: String((obj && obj.result) || 'fail'), code: String((obj && obj.code) || ''),
    detail: String((obj && obj.detail) || ''), at: new Date().toISOString(),
    from: String((obj && obj.from) || ''), to: String((obj && obj.to) || '') };
  try { fs.writeFileSync(statusFile(resourcesDir), JSON.stringify(o), 'utf8'); } catch (e) { return null; }
  return o;
}

/* بعد ما النسخة الجديدة تفتح، هي اللي بتقول إنها فعلاً النسخة الجديدة.
   المساعد كتب «تم»، لكن «تم» مش دليل: لو الرقم الشغال لسه القديم، ده تحديث
   فاشل، وبيتكتب كده بدل ما يتسجل نجاح. */
function confirmVersion(resourcesDir, running) {
  const d = readStatusDetail(resourcesDir);
  if (!d || !d.to) return null;
  if (d.result === 'ok' && String(d.to) !== String(running)) {
    writeStatusDetail(resourcesDir, { result: 'fail', code: 'VERSION_UNCHANGED',
      detail: 'expected ' + d.to + ', running ' + running, from: d.from, to: d.to });
    return readStatusDetail(resourcesDir);
  }
  return d;
}

/* التبديل: مساعد node بيتشغّل كعملية لوحدها (نفس ملف إلكترون بوضع
   ELECTRON_RUN_AS_NODE)، بيستنى البرنامج يقفل، وبعدين ينقل. اتعمل كده بدل
   PowerShell عشان يبقى نفس الكود شغال على ويندوز ولينكس، ويتجرب هنا فعلاً
   بدل ما يبقى سكربت ما حد شغّله. */
function swapperScriptPath() { return path.join(__dirname, 'swapper.js'); }

function apply(opts) {
  opts = opts || {};
  const resourcesDir = opts.resourcesDir;
  const exePath = opts.exePath || '';
  const stagedApp = opts.stagedAppDir;
  const fromVersion = opts.fromVersion || '';
  const toVersion = opts.toVersion || '';
  if (!resourcesDir || path.basename(resourcesDir) !== 'resources') {
    return { ok: false, code: 'NOT_INSTALLED', error: 'البرنامج شغال من مكان مش مثبّت (مفيش فولدر resources)، فالتحديث الذاتي مش متاح.' };
  }
  const liveApp = path.join(resourcesDir, 'app');
  if (!fs.existsSync(path.join(liveApp, 'package.json'))) return { ok: false, code: 'NO_LIVE_APP', error: 'مفيش فولدر app جوه resources.' };
  if (!stagedApp || !fs.existsSync(stagedApp)) return { ok: false, code: 'NO_STAGE', error: 'مفيش نسخة محضّرة.' };
  const v = verifyTree(stagedApp, toVersion || undefined);
  if (!v.ok) return v;
  const parent = path.dirname(resourcesDir);
  const helperDir = path.join(parent, '.ain-update');
  try { fs.mkdirSync(helperDir, { recursive: true }); } catch (e) { return { ok: false, code: 'HELPER_DIR', error: String(e.message) }; }
  const sw = path.join(helperDir, 'swapper-' + Date.now() + '.js');
  try { fs.copyFileSync(swapperScriptPath(), sw); } catch (e) { return { ok: false, code: 'COPY_FAILED', error: String(e.message) }; }
  const logFile = path.join(helperDir, 'update.log');
  const statusPath = path.join(parent, STATUS_NAME);
  const args = [sw, '--resources', resourcesDir, '--exe', exePath, '--staged', stagedApp,
    '--from', fromVersion, '--to', toVersion, '--log', logFile, '--status', statusPath,
    '--pid', String(process.pid), '--wait', '120'];
  if (opts.noRestart) args.push('--no-restart');
  if (opts.breakAfterMove) args.push('--break-after-move');   /* للاختبار فقط */
  try {
    const child = spawn(process.execPath, args, { detached: true, stdio: 'ignore',
      env: Object.assign({}, process.env, { ELECTRON_RUN_AS_NODE: '1' }) });
    child.unref();
  } catch (e) { return { ok: false, code: 'SPAWN_FAILED', error: 'تشغيل مساعد التبديل فشل: ' + e.message }; }
  return { ok: true, helperDir: helperDir, log: logFile, status: statusPath, files: v.files, hashed: v.hashed };
}

module.exports = {
  cmpVer: cmpVer, check: check, download: download, extract: extract, findAppDir: findAppDir,
  verifyTree: verifyTree, readStatus: readStatus, readStatusDetail: readStatusDetail,
  statusFile: statusFile, readLast: readLast, writeLast: writeLast,
  shouldCheckOnLaunch: shouldCheckOnLaunch, cleanupStaging: cleanupStaging, LAST_NAME: LAST_NAME,
  writeStatusDetail: writeStatusDetail, confirmVersion: confirmVersion, apply: apply, swapperScriptPath: swapperScriptPath, treeBytes: treeBytes, freeBytes: freeBytes,
  sha256File: sha256File, readManifestText: readManifestText, stage: stage, extractTo: extractTo,
  manifestUrl: manifestUrl, MANIFEST_ASSET: MANIFEST_ASSET, DEFAULT_MANIFEST_URL: DEFAULT_MANIFEST_URL,
  MANIFEST_NAME: MANIFEST_NAME, HASH_LIMIT: HASH_LIMIT, REPO: REPO, ASSET_RE: ASSET_RE, STATUS_NAME: STATUS_NAME
};
