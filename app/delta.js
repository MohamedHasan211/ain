'use strict';
/* عين — التحديث بالفرق: بينزّل الملفات اللي اتغيرت بس.

   المصدر الوحيد للفرق هو قايمتين الاتنين بيقروا من الإصدار نفسه:
   القايمة اللي على الديسك (app/ui-manifest.json) والقايمة اللي في الإصدار
   الجديد. مفيش قايمة مكتوبة بالإيد بتتشيّك عليها، فمفيش حاجة تتوه.

   القواعد اللي الملف ده بيشتغل بيها:
   - مفيش بايت بيتكتب في مكان التثبيت قبل ما كل الملفات تتحقق من بصمتها،
     والشجرة المحضّرة كلها تتتحقق من القايمة.
   - أي حاجة مش قادر يعملها بتترفض قبل ما ينزّل حاجة، بكود وسبب، مش في النص.
   - التبديل نفسه هو تبديل التحديث الكامل: نسخة احتياطية، تبديل، تحقق، ورجوع
     لو أي خطوة فشلت. الفرق بيغيّر منين البايتات بتيجي، مش إزاي بتتحط.
   - ملفات بياناته مش في الشجرة دي أصلاً: التبديل بيمس فولدر app بس. */

const fs = require('fs');
const path = require('path');
const os = require('os');
const http = require('http');
const https = require('https');
const updater = require('./updater.js');

const MANIFEST_NAME = updater.MANIFEST_NAME;
const SHA_RE = /^[0-9a-f]{64}$/;
const MAX_REDIRECTS = 5;

function refusal(code, ar, en, extra) {
  return Object.assign({ ok: false, code: code, error: ar, error_en: en }, extra || {});
}

function repoPath(repo) {
  if (repo && typeof repo === 'string') return repo;
  if (repo && repo.owner && repo.repo) return repo.owner + '/' + repo.repo;
  const r = updater.REPO || {};
  return String(r.owner || '') + '/' + String(r.repo || '');
}

/* عنوان الملف جوه الإصدار. اسم الأصل نفسه جاي من القايمة، فمفيش تخمين هنا. */
function assetUrl(repo, version, asset) {
  const v = String(version || '').replace(/^v/i, '');
  return 'https://github.com/' + repoPath(repo) + '/releases/download/v' + v + '/' + encodeURIComponent(String(asset || ''));
}

function readManifest(file) {
  let txt;
  try { txt = fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, ''); }
  catch (e) { return { ok: false, code: 'NO_MANIFEST', error: 'مفيش قايمة ملفات على الديسك: ' + file }; }
  let j;
  try { j = JSON.parse(txt); } catch (e) { return { ok: false, code: 'BAD_MANIFEST', error: 'قايمة الملفات على الديسك مش مقروءة.' }; }
  if (!j || !j.files || typeof j.files !== 'object' || Array.isArray(j.files)) {
    return { ok: false, code: 'BAD_MANIFEST', error: 'قايمة الملفات على الديسك مفيهاش ملفات.' };
  }
  return { ok: true, manifest: j, text: txt };
}

/* الخطة: إيه اللي محتاج ينزل، وإيه اللي هيتشال، وكام بايت.
   الرفض هنا قبل أي تنزيل: القايمة ناقصة أسماء أصول، أو مفيش قايمة محلية،
   أو مفيش مساحة، أو مفيش حاجة اتغيرت. */
function plan(opts) {
  opts = opts || {};
  const appDir = opts.appDir;
  const next = opts.manifest;
  if (!appDir || !fs.existsSync(appDir)) {
    return refusal('NO_APP_DIR', 'مفيش فولدر البرنامج.', 'There is no app folder to compare against.');
  }
  if (!next || !next.files || typeof next.files !== 'object' || Array.isArray(next.files)) {
    return refusal('BAD_MANIFEST', 'قايمة الإصدار الجديد مش مقروءة.', 'The new version has no readable file list.');
  }
  const version = String(next.version || opts.version || '');
  if (!/^\d+\.\d+\.\d+$/.test(version)) {
    return refusal('BAD_MANIFEST', 'قايمة الإصدار الجديد مفيهاش رقم إصدار سليم.', 'The new file list has no valid version number.');
  }
  const names = Object.keys(next.files).sort();
  if (!names.length) return refusal('BAD_MANIFEST', 'قايمة الإصدار الجديد فاضية.', 'The new file list is empty.');

  /* كل ملف لازم يبقى له اسم أصل منشور. من غيره الفرق مش منشور أصلاً،
     وبنرفض بدل ما ننزّل نص الفرق ونسيب الباقي. */
  const noAsset = names.filter(function (n) { const f = next.files[n] || {}; return !f.asset; });
  if (noAsset.length) {
    return refusal('NO_ASSETS',
      'الإصدار ده مش منشور معاه ملفات منفصلة، فمفيش فرق يتنزّل منه.',
      'This release was published without its per-file files, so there is no delta to download.',
      { file: noAsset[0], count: noAsset.length, canFull: true });
  }
  const badSha = names.filter(function (n) { return !SHA_RE.test(String((next.files[n] || {}).sha256 || '').toLowerCase()); });
  if (badSha.length) {
    return refusal('BAD_MANIFEST', 'قايمة الإصدار الجديد فيها ملف من غير بصمة.', 'A file in the new list has no sha256.',
      { file: badSha[0], count: badSha.length });
  }

  const live = readManifest(path.join(appDir, MANIFEST_NAME));
  if (!live.ok) {
    return refusal('NO_LOCAL_MANIFEST',
      'مفيش قايمة ملفات في التثبيت الحالي، فمش عارف أقول إيه اللي اتغير.',
      'The installed copy has no file list, so there is nothing to compare against.',
      { canFull: true });
  }
  const liveFiles = live.manifest.files || {};

  const files = [];
  let bytes = 0;
  names.forEach(function (n) {
    const want = next.files[n] || {};
    const have = liveFiles[n];
    const same = have && String(have.sha256 || '').toLowerCase() === String(want.sha256).toLowerCase()
      && Number(have.size) === Number(want.size);
    if (same) return;
    files.push({
      name: n,
      size: Number(want.size) || 0,
      sha256: String(want.sha256).toLowerCase(),
      asset: String(want.asset),
      url: assetUrl(opts.repo, version, want.asset)
    });
    bytes += Number(want.size) || 0;
  });

  const removed = Object.keys(liveFiles).filter(function (n) { return !(n in next.files); }).sort();

  if (!files.length && !removed.length) {
    return refusal('NO_FILES', 'مفيش ملف اتغير في الإصدار ده.', 'No file changed in this version.');
  }

  const free = typeof opts.freeBytes === 'number' ? opts.freeBytes : updater.freeBytes(appDir);
  if (typeof free === 'number' && free > 0) {
    const need = bytes * 2 + 64 * 1024 * 1024;
    if (need > free) {
      return refusal('DISK', 'مفيش مساحة كفاية للفرق (' + Math.round(need / 1048576) + ' ميجا محتاجة).',
        'There is not enough free space for the delta (' + Math.round(need / 1048576) + ' MB needed).',
        { need: need, free: free });
    }
  }

  return {
    ok: true, version: version, files: files, bytes: bytes,
    count: files.length, removed: removed, reused: names.length - files.length
  };
}

function fetchFile(url, dest, redirects) {
  redirects = typeof redirects === 'number' ? redirects : MAX_REDIRECTS;
  return new Promise(function (resolve, reject) {
    let u;
    try { u = new URL(url); } catch (e) { reject(new Error('عنوان الملف مش سليم')); return; }
    const mod = u.protocol === 'http:' ? http : https;
    const req = mod.get(u, { headers: { 'User-Agent': 'ain-updater', Accept: '*/*' } }, function (res) {
      if (res.statusCode >= 300 && res.statusCode < 400 && res.headers.location && redirects > 0) {
        res.resume();
        resolve(fetchFile(new URL(res.headers.location, u).toString(), dest, redirects - 1));
        return;
      }
      if (res.statusCode !== 200) { res.resume(); resolve({ status: res.statusCode, bytes: 0 }); return; }
      try { fs.rmSync(dest, { force: true }); } catch (e) {}
      const out = fs.createWriteStream(dest);
      let got = 0;
      res.on('data', function (c) { got += c.length; });
      res.on('aborted', function () { out.destroy(); reject(new Error('الاتصال اتقطع')); });
      res.on('error', function (e) { out.destroy(); reject(e); });
      out.on('error', reject);
      out.on('finish', function () { out.close(function () { resolve({ status: 200, bytes: got }); }); });
      res.pipe(out);
    });
    req.on('timeout', function () { req.destroy(new Error('انتهى وقت التنزيل')); });
    req.on('error', reject);
  });
}

/* التنزيل: كل ملف بيتحقق من حجمه وبصمته على الديسك قبل ما يتحسب نازل.
   أي ملف مش مطابق بيتمسح، والخطة كلها بتقف، ومفيش حاجة اتكتبت في التثبيت. */
async function download(pl, opts) {
  opts = opts || {};
  if (!pl || !pl.ok) return pl || refusal('NO_PLAN', 'مفيش خطة.', 'There is no plan.');
  const dir = opts.dir || fs.mkdtempSync(path.join(os.tmpdir(), 'ain-delta-'));
  try { fs.mkdirSync(dir, { recursive: true }); } catch (e) {}
  const fetchOne = opts.fetch || fetchFile;
  const got = [];
  let done = 0;
  for (let i = 0; i < pl.files.length; i++) {
    const f = pl.files[i];
    const dest = path.join(dir, String(i) + '-' + path.basename(f.name));
    let r;
    try { r = await fetchOne(f.url, dest); }
    catch (e) {
      return refusal('NETWORK', 'التنزيل وقف عند ' + f.name + ': ' + (e.message || 'خطأ'),
        'The download stopped at ' + f.name + ': ' + (e.message || 'network error'),
        { file: f.name, bytes: done, canFull: true });
    }
    if (r && r.status && r.status !== 200) {
      const code = r.status === 404 ? 'MISSING_FILE' : 'HTTP';
      return refusal(code, 'الإصدار مش ناشر الملف ده (' + f.name + '، رد ' + r.status + ').',
        'The release does not publish this file (' + f.name + ', answered ' + r.status + ').',
        { file: f.name, bytes: done, canFull: true });
    }
    let st = null;
    try { st = fs.statSync(dest); } catch (e) { st = null; }
    if (!st) {
      return refusal('MISSING_FILE', 'الملف ' + f.name + ' مانزلش.', 'The file ' + f.name + ' did not arrive.',
        { file: f.name, bytes: done, canFull: true });
    }
    if (f.size && st.size !== f.size) {
      try { fs.rmSync(dest, { force: true }); } catch (e) {}
      return refusal('SIZE', 'حجم ' + f.name + ' مش زي القايمة (' + st.size + ' ≠ ' + f.size + ').',
        'The size of ' + f.name + ' does not match the list (' + st.size + ' ≠ ' + f.size + ').',
        { file: f.name, bytes: done, canFull: true });
    }
    const digest = updater.sha256File(dest);
    if (digest !== f.sha256) {
      try { fs.rmSync(dest, { force: true }); } catch (e) {}
      return refusal('HASH', 'بصمة ' + f.name + ' مش زي القايمة، والملف اتمسح.',
        'The sha256 of ' + f.name + ' does not match the list, and the file was deleted.',
        { file: f.name, bytes: done, canFull: true });
    }
    got.push({ name: f.name, local: dest, size: st.size });
    done += st.size;
    if (opts.onProgress) {
      opts.onProgress({ got: done, total: pl.bytes, file: f.name, done: i + 1, files: pl.files.length });
    }
  }
  return { ok: true, dir: dir, files: got, bytes: done };
}

/* شجرة كاملة بلينكات: نفس البايتات، من غير ما ننسخ ٢٠٠ ميجا.
   لو اللينك مش ممكن (قرص تاني)، بننسخ. */
function linkTree(src, dst) {
  fs.mkdirSync(dst, { recursive: true });
  fs.readdirSync(src, { withFileTypes: true }).forEach(function (d) {
    const s = path.join(src, d.name);
    const t = path.join(dst, d.name);
    if (d.isDirectory()) { linkTree(s, t); return; }
    if (!d.isFile()) return;
    try { fs.linkSync(s, t); }
    catch (e) { try { fs.copyFileSync(s, t); } catch (x) {} }
  });
}

/* التحضير: شجرة التثبيت الحالية + الملفات اللي نزلت فوقها، وبعدها تحقق كامل.
   أي كتابة بتمسح المسار الأول، عشان اللينك ما يوصّلش الكتابة للتثبيت الشغال. */
function stage(pl, opts) {
  opts = opts || {};
  if (!pl || !pl.ok) return pl || refusal('NO_PLAN', 'مفيش خطة.', 'There is no plan.');
  const installDir = opts.installDir;
  if (!installDir) {
    return refusal('NOT_INSTALLED', 'البرنامج شغال من مكان مش مثبّت، فالتحديث الذاتي مش متاح.',
      'Ain is not running from an installed copy, so it cannot update itself.');
  }
  const liveApp = opts.liveApp || path.join(installDir, 'resources', 'app');
  if (!fs.existsSync(liveApp)) return refusal('NO_APP_DIR', 'مفيش فولدر app في التثبيت.', 'There is no app folder in the install.');
  if (!opts.manifestText) return refusal('NO_MANIFEST', 'مفيش قايمة جديدة مكتوبة.', 'There is no new file list to write.');
  const files = opts.files || [];

  const dest = path.join(installDir, '.ain-update', 'stage', String(pl.version || 'update'));
  try { fs.rmSync(dest, { recursive: true, force: true }); } catch (e) {}
  try { fs.mkdirSync(dest, { recursive: true }); }
  catch (e) { return refusal('STAGE_DIR', 'مش قادر أعمل فولدر التحضير: ' + e.message, 'The staging folder could not be created: ' + e.message); }

  try { linkTree(liveApp, dest); }
  catch (e) { return refusal('STAGE_COPY', 'نقل الشجرة الحالية فشل: ' + e.message, 'Copying the current tree failed: ' + e.message); }

  /* الملفات اللي كانت منشورة في القديم ومش في الجديد بتتشال من الشجرة المحضّرة. */
  (pl.removed || []).forEach(function (n) {
    try { fs.rmSync(path.join(dest, n.split('/').join(path.sep)), { force: true }); } catch (e) {}
  });

  for (let i = 0; i < files.length; i++) {
    const f = files[i];
    const target = path.join(dest, String(f.name).split('/').join(path.sep));
    try {
      fs.mkdirSync(path.dirname(target), { recursive: true });
      fs.rmSync(target, { force: true });
      fs.copyFileSync(f.local, target);
    } catch (e) {
      return refusal('STAGE_WRITE', 'كتابة ' + f.name + ' في الشجرة المحضّرة فشلت: ' + e.message,
        'Writing ' + f.name + ' into the staged tree failed: ' + e.message, { file: f.name });
    }
  }

  const manPath = path.join(dest, MANIFEST_NAME);
  try { fs.rmSync(manPath, { force: true }); fs.writeFileSync(manPath, opts.manifestText, 'utf8'); }
  catch (e) { return refusal('STAGE_WRITE', 'كتابة القايمة الجديدة فشلت: ' + e.message, 'Writing the new file list failed: ' + e.message); }

  const v = updater.verifyTree(dest, pl.version);
  if (!v.ok) {
    return refusal(v.code || 'STAGED_VERIFY',
      'النسخة المحضّرة مش سليمة: ' + (v.error || ''),
      'The staged copy did not check out: ' + (v.file || v.error || ''),
      { file: v.file || '', dir: dest });
  }
  return { ok: true, dir: dest, version: v.version, files: v.files, hashed: v.hashed, bytes: opts.bytes || 0 };
}

module.exports = {
  plan: plan, download: download, stage: stage,
  fetchFile: fetchFile, assetUrl: assetUrl, readManifest: readManifest, repoPath: repoPath,
  MANIFEST_NAME: MANIFEST_NAME
};
