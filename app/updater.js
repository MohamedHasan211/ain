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

async function check(opts) {
  opts = opts || {};
  const current = opts.current || '0.0.0';
  const apiBase = opts.apiBase || 'https://api.github.com';
  const url = apiBase + '/repos/' + REPO.owner + '/' + REPO.repo + '/releases?per_page=20';
  let res;
  try { res = await request(url, { token: opts.token }); }
  catch (e) { return { ok: false, code: 'NETWORK', error: 'مش قادر أوصل لجيت هب: ' + (e.message || 'خطأ شبكة') }; }
  if (res.status === 404) return { ok: false, code: 'NOT_FOUND', status: 404, error: 'جيت هب مش لاقي المستودع أو الإصدارات (404).' };
  if (res.status !== 200) return { ok: false, code: 'HTTP', status: res.status, error: 'جيت هب رجّع ' + res.status };
  let list;
  try { list = JSON.parse(res.body); } catch (e) { return { ok: false, code: 'PARSE', error: 'رد جيت هب مش مفهوم' }; }
  if (!Array.isArray(list)) return { ok: false, code: 'PARSE', error: 'رد جيت هب مش قائمة إصدارات' };
  let best = null;
  list.forEach(function (rel) {
    if (!rel || rel.draft) return;
    const v = String(rel.tag_name || '').replace(/^v/i, '');
    if (!/^\d+\.\d+\.\d+$/.test(v)) return;
    if (cmpVer(v, current) <= 0) return;
    const asset = (rel.assets || []).filter(function (a) { return ASSET_RE.test(String(a.name || '')); })[0];
    if (!asset) return;
    if (!best || cmpVer(v, best.version) > 0) {
      best = { version: v, tag: rel.tag_name, name: rel.name || '', size: asset.size || 0, url: asset.browser_download_url, publishedAt: rel.published_at || '' };
    }
  });
  return { ok: true, current: current, update: best };
}

async function download(info, opts) {
  opts = opts || {};
  if (!info || !info.url) return { ok: false, error: 'مفيش ملف للتحديث' };
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'ain-dl-'));
  const file = path.join(dir, 'Ain-App-' + info.version + '.zip');
  let r;
  try { r = await request(info.url, { token: opts.token, toFile: file, onProgress: opts.onProgress }); }
  catch (e) { return { ok: false, error: 'التنزيل فشل: ' + (e.message || 'خطأ'), file: null }; }
  if (r.bytes < 100000) return { ok: false, error: 'الملف اللي نزل صغير أوي (' + r.bytes + ' بايت)، مش تطبيق كامل.' };
  const fd = fs.openSync(file, 'r');
  const head = Buffer.alloc(2);
  fs.readSync(fd, head, 0, 2, 0);
  fs.closeSync(fd);
  if (head[0] !== 0x50 || head[1] !== 0x4b) return { ok: false, error: 'الملف اللي نزل مش ملف zip.' };
  return { ok: true, file: file, bytes: r.bytes, dir: dir };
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

async function extract(zipFile) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'ain-upd-'));
  let r;
  if (process.platform === 'win32') {
    r = await runCmd('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command',
      "Expand-Archive -LiteralPath '" + zipFile.replace(/'/g, "''") + "' -DestinationPath '" + dir.replace(/'/g, "''") + "' -Force"]);
  } else {
    r = await runCmd('unzip', ['-q', '-o', zipFile, '-d', dir]);
  }
  if (r.code !== 0) return { ok: false, error: 'فك الضغط فشل: ' + (r.error || ('كود ' + r.code)), dir: dir };
  return { ok: true, dir: dir };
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

/* المساعد: PowerShell. بيستنى البرنامج يقفل، بيتأكد من المساحة والملفات،
   بينقل app لـapp_prev، بيحط الجديد، وبيتحقق تاني بعد التبديل. كل خطوة في لوج،
   وأي فشل بيترجع بـapp_prev وبيتكتب في ملف الحالة بكود واسم الملف. */
function helperScript() {
  const ps = [
    'param([string]$Res, [string]$Exe, [string]$Staged, [string]$From, [string]$To, [string]$Log)',
    "$ErrorActionPreference = 'Stop'",
    '$parent = Split-Path -Parent $Res',
    "$statusFile = Join-Path $parent '" + STATUS_NAME + "'",
    "$stamp = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')",
    'function Log($m) { try { Add-Content -LiteralPath $Log -Value ($stamp + "  " + $m) -Encoding UTF8 } catch {} }',
    'function WriteStatus($result, $code, $detail) {',
    '  $o = [ordered]@{ result = $result; code = $code; detail = $detail; at = $stamp; from = $From; to = $To }',
    '  try { ($o | ConvertTo-Json -Compress) | Set-Content -LiteralPath $statusFile -Encoding UTF8 } catch { Log ("status write failed: " + $_.Exception.Message) }',
    '}',
    'function StartApp() { try { Start-Process -FilePath $Exe -ErrorAction Stop; Log "app started" } catch { Log ("start failed: " + $_.Exception.Message) } }',
    'function TreeBytes($p) { try { return [int64]((Get-ChildItem -LiteralPath $p -Recurse -File -ErrorAction Stop | Measure-Object -Property Length -Sum).Sum) } catch { return [int64]0 } }',
    'function Verify($dir) {',
    "  $manPath = Join-Path $dir '" + MANIFEST_NAME + "'",
    "  if (-not (Test-Path -LiteralPath $manPath)) { return '" + MANIFEST_NAME + "' }",
    '  try { $man = (Get-Content -LiteralPath $manPath -Raw -Encoding UTF8 | ConvertFrom-Json) } catch { return $manPath }',
    '  if (-not $man.files) { return $manPath }',
    '  foreach ($prop in $man.files.PSObject.Properties) {',
    '    $rel = $prop.Name; $want = $prop.Value',
    '    $f = Join-Path $dir $rel',
    '    if (-not (Test-Path -LiteralPath $f)) { return $rel }',
    '    $len = [int64](Get-Item -LiteralPath $f).Length',
    '    if ($len -ne [int64]$want.size) { return $rel }',
    '    if ($len -le 8388608 -and $want.sha256) {',
    '      $h = (Get-FileHash -LiteralPath $f -Algorithm SHA256).Hash.ToLower()',
    '      if ($h -ne ([string]$want.sha256).ToLower()) { return $rel }',
    '    }',
    '  }',
    "  return ''",
    '}',
    "Log 'start'",
    'try {',
    '  $deadline = (Get-Date).AddSeconds(120)',
    "  while ((Get-Process -Name '" + PROCESS_NAME + "' -ErrorAction SilentlyContinue) -and ((Get-Date) -lt $deadline)) { Start-Sleep -Milliseconds 700 }",
    "  if (Get-Process -Name '" + PROCESS_NAME + "' -ErrorAction SilentlyContinue) { Log 'app still running'; WriteStatus 'fail' 'APP_STILL_RUNNING' ''; StartApp; exit 1 }",
    "  Log 'app exited'",
    '  $need = (TreeBytes $Staged) + 67108864',
    "  $drive = (Split-Path -Qualifier $parent).TrimEnd(':')",
    '  $free = (Get-PSDrive -Name $drive).Free',
    '  Log ("free=" + $free + " need=" + $need)',
    "  if ($free -lt $need) { Log 'disk space'; WriteStatus 'fail' 'DISK_SPACE' ''; StartApp; exit 1 }",
    '  $bad = Verify $Staged',
    "  if ($bad) { Log ('staged verify failed: ' + $bad); WriteStatus 'fail' 'STAGED_VERIFY' $bad; StartApp; exit 1 }",
    "  Log 'staged verified'",
    '  Push-Location -LiteralPath $parent',
    "  if (Test-Path -LiteralPath 'app_prev') { try { Remove-Item -LiteralPath 'app_prev' -Recurse -Force -ErrorAction Stop } catch { Log ('remove app_prev: ' + $_.Exception.Message) } }",
    "  try { Move-Item -LiteralPath 'app' -Destination 'app_prev' -ErrorAction Stop }",
    "  catch { Log ('move app to app_prev: ' + $_.Exception.Message); WriteStatus 'fail' 'MOVE_APP_FAILED' 'app'; StartApp; exit 1 }",
    "  Log 'old app moved to app_prev'",
    "  try { Move-Item -LiteralPath $Staged -Destination 'app' -ErrorAction Stop }",
    '  catch {',
    "    Log ('move staged to app: ' + $_.Exception.Message)",
    "    if (Test-Path -LiteralPath 'app') { try { Remove-Item -LiteralPath 'app' -Recurse -Force -ErrorAction Stop } catch {} }",
    "    try { Move-Item -LiteralPath 'app_prev' -Destination 'app' -ErrorAction Stop; WriteStatus 'rollback' 'MOVE_STAGED_FAILED' 'app' }",
    "    catch { Log ('rollback failed: ' + $_.Exception.Message); WriteStatus 'fail' 'ROLLBACK_FAILED' 'app' }",
    '    Pop-Location; StartApp; exit 1',
    '  }',
    "  Log 'new app in place'",
    "  $bad2 = Verify (Join-Path $parent 'app')",
    '  if ($bad2) {',
    "    Log ('post-swap verify failed: ' + $bad2)",
    "    try { Remove-Item -LiteralPath 'app' -Recurse -Force -ErrorAction Stop } catch {}",
    "    try { Move-Item -LiteralPath 'app_prev' -Destination 'app' -ErrorAction Stop; WriteStatus 'rollback' 'VERIFY_FAILED' $bad2 }",
    "    catch { Log ('rollback failed: ' + $_.Exception.Message); WriteStatus 'fail' 'ROLLBACK_FAILED' $bad2 }",
    '    Pop-Location; StartApp; exit 1',
    '  }',
    "  Log 'post-swap verified'",
    '  Pop-Location',
    "  WriteStatus 'ok' '' ''",
    '  StartApp',
    '  exit 0',
    '} catch {',
    "  Log ('unexpected: ' + $_.Exception.Message)",
    "  WriteStatus 'fail' 'HELPER_ERROR' $_.Exception.Message",
    '  StartApp',
    '  exit 1',
    '}',
    ''
  ];
  return ps.join('\n');
}

function apply(opts) {
  const resourcesDir = opts.resourcesDir;
  const exePath = opts.exePath;
  const newAppDir = opts.newAppDir;
  const fromVersion = opts.fromVersion || '';
  const toVersion = opts.toVersion || '';
  if (!resourcesDir || path.basename(resourcesDir) !== 'resources') {
    return { ok: false, code: 'NOT_INSTALLED', error: 'البرنامج شغال من مكان مش مثبّت (مفيش فولدر resources)، فالتحديث الذاتي مش متاح.' };
  }
  const liveApp = path.join(resourcesDir, 'app');
  if (!fs.existsSync(path.join(liveApp, 'package.json'))) return { ok: false, code: 'NO_LIVE_APP', error: 'مفيش فولدر app جوه resources.' };
  const v = verifyTree(newAppDir, toVersion || undefined);
  if (!v.ok) return v;
  const helperDir = fs.mkdtempSync(path.join(os.tmpdir(), 'ain-swap-'));
  const stagedApp = path.join(helperDir, 'app');
  try { fs.cpSync(newAppDir, stagedApp, { recursive: true }); }
  catch (e) { return { ok: false, code: 'COPY_FAILED', error: 'نقل الملفات الجديدة فشل: ' + e.message }; }
  const again = verifyTree(stagedApp, toVersion || undefined);
  if (!again.ok) return { ok: false, code: 'STAGED_VERIFY', file: again.file || '', error: 'النسخة اللي اتنسخت مش سليمة: ' + again.error };
  const need = treeBytes(stagedApp) + 64 * 1024 * 1024;
  const free = freeBytes(os.tmpdir());
  if (free !== null && free < need) {
    return { ok: false, code: 'DISK_SPACE', error: 'مساحة القرص مش كفاية: محتاج ' + Math.ceil(need / 1048576) + ' ميجا فاضي والمتاح ' + Math.floor(free / 1048576) + ' ميجا.' };
  }
  const ps1 = path.join(helperDir, 'update.ps1');
  fs.writeFileSync(ps1, '\uFEFF' + helperScript(), 'utf8');
  const logFile = path.join(helperDir, 'update.log');
  try {
    const child = spawn('powershell.exe', ['-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', ps1,
      '-Res', resourcesDir, '-Exe', exePath, '-Staged', stagedApp, '-From', fromVersion, '-To', toVersion, '-Log', logFile],
      { detached: true, stdio: 'ignore', windowsHide: true, cwd: helperDir });
    child.unref();
  } catch (e) { return { ok: false, code: 'SPAWN_FAILED', error: 'تشغيل المساعد فشل: ' + e.message }; }
  return { ok: true, helperDir: helperDir, log: logFile, files: again.files, hashed: again.hashed, bytes: treeBytes(stagedApp) };
}

module.exports = {
  cmpVer: cmpVer, check: check, download: download, extract: extract, findAppDir: findAppDir,
  verifyTree: verifyTree, apply: apply, readStatus: readStatus, readStatusDetail: readStatusDetail,
  statusFile: statusFile, helperScript: helperScript, treeBytes: treeBytes, freeBytes: freeBytes,
  sha256File: sha256File, MANIFEST_NAME: MANIFEST_NAME, HASH_LIMIT: HASH_LIMIT, REPO: REPO, ASSET_RE: ASSET_RE, STATUS_NAME: STATUS_NAME
};
