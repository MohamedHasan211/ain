#!/usr/bin/env node
'use strict';
/* build/delta-realtest.js — الفرق بالبايتات الحقيقية: الشجرة القديمة هي
   الإصدار اللي اتنشر فعلاً (0.1.6 من ملف الإصدار)، والشجرة الجديدة هي
   الكود اللي في الريبو دلوقتي، والكود اللي بينفّذ هو delta.js/swapper.js
   اللي جم مع 0.1.6 نفسه — مش نسخة جديدة.

   ليه ده مهم: اختبار الفرق اللي جنبه (delta-selftest.js) بيجرّب الشكل. ده
   بيجرّب البايتات: ١٣٥ ملف حقيقي، قايمة حقيقية، وكود الإصدار القديم زي ما
   اتنشر بالظبط. اللي بيتغيّر هو مصدر البايتات بس: سيرفر محلي بدل GitHub،
   عشان مفيش إصدار جديد ينشر ومحمدش يبقى هو أول واحد يجرّب.

   الاستخدام:
     node build/delta-realtest.js --old-app <dir> --overlay <candidate app dir> [--new-version 0.1.7]
     node build/delta-realtest.js --old-app <dir> --new-app <dir> --assets <dir>

   --overlay  هو الأسهل: الشجرة الجديدة بتتبني هنا من الشجرة القديمة + ملفات
              الكود الحالي فوقها، بنفس نهايات السطور اللي الإصدار المنشور
              بيستخدمها (CRLF)، وبعدها القايمة والأصول بتتولد هنا. كده
              الاختبار المحلي واللي على الرانر بيمشوا بنفس الطريق بالظبط.

   --old-app  فولدر app اللي طلع من Ain-App-0.1.6.zip (resources/app)
   --new-app  الشجرة الجديدة الكاملة (بعد ما الكود الحالي بيتحط فوق القديمة)
   --assets   فولدر فيه ملفات الإصدار الجديد بأسماء أصولها + ui-manifest.json
              (بيتولد بـ node build/make-manifest.js --dir <new-app> --assets-dir <dir>)

   مفيش شبكة بره 127.0.0.1، ومفيش كتابة بره فولدر مؤقت، ومفيش لمس لأي تثبيت
   حقيقي ولا لملف من ملفات المستخدم غير علامة الاختبار اللي بيتشال في الآخر. */

const fs = require('fs');
const os = require('os');
const path = require('path');
const http = require('http');
const { spawn, spawnSync } = require('child_process');

const ROOT = path.join(__dirname, '..');
const results = [];
function ok(name, extra) { results.push({ ok: true, name: name }); console.log('ok    ' + name + (extra ? '  (' + extra + ')' : '')); }
function skip(name, why) { results.push({ ok: true, name: name, skipped: true }); console.log('skip  ' + name + ': ' + why); }
function bad(name, why) { results.push({ ok: false, name: name, why: why }); console.log('FAIL  ' + name + ': ' + why); }
function want(name, cond, why) { if (cond) ok(name); else bad(name, why || 'not true'); return !!cond; }
function eq(name, got, expected) { return want(name, got === expected, 'got ' + JSON.stringify(got) + ', expected ' + JSON.stringify(expected)); }

function arg(name) {
  const i = process.argv.indexOf('--' + name);
  return i >= 0 && process.argv[i + 1] ? process.argv[i + 1] : '';
}
function readJson(f) { return JSON.parse(fs.readFileSync(f, 'utf8').replace(/^\uFEFF/, '')); }
function copyTree(src, dst) {
  fs.mkdirSync(dst, { recursive: true });
  fs.readdirSync(src, { withFileTypes: true }).forEach(function (d) {
    const s = path.join(src, d.name), t = path.join(dst, d.name);
    if (d.isDirectory()) copyTree(s, t);
    else if (d.isFile()) fs.copyFileSync(s, t);
  });
}
function treeBytes(dir) {
  let total = 0;
  fs.readdirSync(dir, { withFileTypes: true }).forEach(function (d) {
    const f = path.join(dir, d.name);
    if (d.isDirectory()) total += treeBytes(f);
    else if (d.isFile()) { try { total += fs.statSync(f).size; } catch (e) {} }
  });
  return total;
}
function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
function deadPid() {
  return new Promise(function (resolve) {
    const c = spawn(process.execPath, ['-e', ''], { stdio: 'ignore' });
    c.on('exit', function () { resolve(c.pid); });
  });
}
function serve(dir) {
  const server = http.createServer(function (req, res) {
    const name = decodeURIComponent(String(req.url || '').split('?')[0].replace(/^\/+/, ''));
    const f = path.join(dir, name);
    if (!name || name.indexOf('..') >= 0 || !fs.existsSync(f)) { res.statusCode = 404; res.end('no'); return; }
    const buf = fs.readFileSync(f);
    res.statusCode = 200;
    res.setHeader('content-length', String(buf.length));
    res.end(buf);
  });
  return new Promise(function (resolve) { server.listen(0, '127.0.0.1', function () { resolve({ server: server, port: server.address().port }); }); });
}
function runSwapper(swapperPath, args) {
  return new Promise(function (resolve) {
    const p = spawn(process.execPath, [swapperPath].concat(args), { stdio: 'ignore' });
    p.on('error', function (e) { resolve({ code: -1, error: e.message }); });
    p.on('exit', function (code) { resolve({ code: code }); });
  });
}
async function swap(swapperPath, o) {
  const pid = await deadPid();
  const status = path.join(o.install, 'ain-update-status.json');
  const log = path.join(o.install, 'swap.log');
  try { fs.rmSync(status, { force: true }); } catch (e) {}
  const args = ['--resources', path.join(o.install, 'resources'), '--exe', o.exe,
    '--staged', o.staged, '--from', o.from, '--to', o.to,
    '--log', log, '--status', status, '--pid', String(pid), '--wait', '30', '--no-restart'];
  if (o.breakAfterMove) args.push('--break-after-move');
  await runSwapper(swapperPath, args);
  let st = null;
  try { st = readJson(status); } catch (e) { st = null; }
  return st;
}

async function main() {
  const oldApp = arg('old-app');
  let newApp = arg('new-app');
  let assets = arg('assets');
  const overlay = arg('overlay');
  const newVersion = arg('new-version') || '0.1.7';
  if (!oldApp || (!overlay && (!newApp || !assets))) {
    console.log('usage: node build/delta-realtest.js --old-app DIR --overlay DIR [--new-version X]');
    console.log('   or: node build/delta-realtest.js --old-app DIR --new-app DIR --assets DIR');
    process.exit(2);
  }
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'ain-delta-real-'));

  if (overlay) {
    newApp = path.join(root, 'new-app');
    assets = path.join(root, 'assets');
    copyTree(oldApp, newApp);
    /* القاعدة: الشجرة الجديدة هي ملفات المنتج المنشور نفسه بمحتواها الجديد.
       ملف مش موجود في المنتج المنشور ما بيتضافش، عشان الاختبار ما يبقاش هو
       اللي بيدخّل ميزة جديدة في الإصدار. اللي بيتخطى بيتطبع بالاسم. */
    const allowNew = process.argv.indexOf('--allow-new-files') >= 0;
    const oldNames = JSON.parse(fs.readFileSync(path.join(oldApp, 'ui-manifest.json'), 'utf8')).files || {};
    const skipped = [];
    let overlaid = 0;
    (function walkOver(src, base) {
      fs.readdirSync(src, { withFileTypes: true }).forEach(function (d) {
        if (d.isDirectory()) {
          if (d.name === 'node_modules' || d.name === '.git') return;
          walkOver(path.join(src, d.name), base ? base + '/' + d.name : d.name);
          return;
        }
        if (!d.isFile() || d.name === 'ui-manifest.json') return;
        const rel = base ? base + '/' + d.name : d.name;
        if (!allowNew && !oldNames[rel]) { skipped.push(rel); return; }
        const target = path.join(newApp, rel.split('/').join(path.sep));
        fs.mkdirSync(path.dirname(target), { recursive: true });
        let b = fs.readFileSync(path.join(src, d.name));
        if (b.indexOf(0) < 0 && b.indexOf('\r\n') < 0) b = Buffer.from(b.toString('utf8').replace(/\n/g, '\r\n'), 'utf8');
        fs.writeFileSync(target, b);
        overlaid++;
      });
    })(overlay, '');
    const pkgFile = path.join(newApp, 'package.json');
    const pkg = JSON.parse(fs.readFileSync(pkgFile, 'utf8'));
    pkg.version = newVersion;
    fs.writeFileSync(pkgFile, JSON.stringify(pkg, null, 2));
    /* القايمة والأصول بيتولّدوا بالأداة نفسها اللي البيلد بيستخدمها، مش
       بنسخة من منطقها هنا. لو الأداة في الشجرة المنشورة مفيهاش الفلاج ده،
       الاختبار بيقف ويقول كده بدل ما يخترع أسماء أصول من عنده. */
    const gen = spawnSync(process.execPath, [path.join(__dirname, 'make-manifest.js'),
      '--dir', newApp, '--assets-dir', assets], { encoding: 'utf8' });
    if (gen.status !== 0) {
      throw new Error('make-manifest failed: ' + String((gen.stderr || gen.stdout || '').slice(-400)));
    }
    fs.copyFileSync(path.join(newApp, 'ui-manifest.json'), path.join(assets, 'ui-manifest.json'));
    console.log('built the new tree from the old one: ' + overlaid + ' files overlaid as ' + newVersion);
    /* السطر ده بيتطبع دايماً، حتى لو مفيش حاجة اتخطت: اللوج لازم يوري إن
       السؤال اتسأل، مش يسكت عشان الجواب فاضي. */
    console.log('skipped (not part of the published product, so not added): ' + (skipped.length ? skipped.sort().join(', ') : 'none'));
  }
  const install = path.join(root, 'install');
  const liveApp = path.join(install, 'resources', 'app');
  const marker = path.join(os.homedir(), '.ain', 'delta-realtest-marker.txt');
  const markerText = 'his data, must survive a real delta update\n';
  let lastPlan = null, lastStaged = null, lastSwap = '';

  const oldMan = readJson(path.join(oldApp, 'ui-manifest.json'));
  const newMan = readJson(path.join(assets, 'ui-manifest.json'));
  const newManText = fs.readFileSync(path.join(assets, 'ui-manifest.json'), 'utf8');
  console.log('old tree: ' + oldApp + ' (version ' + oldMan.version + ', ' + Object.keys(oldMan.files).length + ' listed files, ' + treeBytes(oldApp) + ' bytes on disk)');
  console.log('new tree: ' + newApp + ' (version ' + newMan.version + ', ' + Object.keys(newMan.files).length + ' listed files, ' + treeBytes(newApp) + ' bytes on disk)');
  console.log('platform: ' + process.platform + ', node ' + process.version);

  /* التثبيت الوهمي: نسخة من الشجرة القديمة الحقيقية، عشان التبديل يلمس
     النسخة دي بس. */
  copyTree(oldApp, liveApp);
  const shippedDelta = path.join(liveApp, 'delta.js');
  const shippedSwapper = path.join(liveApp, 'swapper.js');
  want('the old tree carries the delta code that shipped', fs.existsSync(shippedDelta));
  want('and the swap helper that shipped', fs.existsSync(shippedSwapper));
  const swapperCopy = path.join(root, 'shipped-swapper.js');
  const candidateSwapper = path.join(ROOT, 'app', 'swapper.js');
  fs.copyFileSync(shippedSwapper, swapperCopy);

  /* كود الإصدار القديم نفسه: delta.js اللي جم مع 0.1.6 */
  const shipped = require(shippedDelta);

  fs.mkdirSync(path.dirname(marker), { recursive: true });
  fs.writeFileSync(marker, markerText, 'utf8');

  const srv = await serve(assets);
  const base = 'http://127.0.0.1:' + srv.port + '/';
  /* مصدر البايتات بس: نفس عنوان الإصدار اللي الكود القديم بيبنيه، بس من
     السيرفر المحلي. باقي الكود ما اتلمسش. */
  const localFetch = function (url, dest) {
    const name = String(url).split('/').pop();
    return new Promise(function (resolve, reject) {
      http.get(base + name, function (res) {
        if (res.statusCode !== 200) { res.resume(); resolve({ status: res.statusCode, bytes: 0 }); return; }
        try { fs.rmSync(dest, { force: true }); } catch (e) {}
        const out = fs.createWriteStream(dest);
        let got = 0;
        res.on('data', function (c) { got += c.length; });
        res.on('error', reject);
        out.on('error', reject);
        out.on('finish', function () { out.close(function () { resolve({ status: 200, bytes: got }); }); });
        res.pipe(out);
      }).on('error', reject);
    });
  };

  try {
    const pl = shipped.plan({ appDir: liveApp, manifest: newMan, version: newMan.version, repo: 'MohamedHasan211/ain' });
    if (!want('the shipped delta plan is possible', pl.ok === true, JSON.stringify(pl))) throw new Error('plan refused');

    const changed = pl.files.map(function (f) { return f.name; }).sort();
    const reused = Object.keys(newMan.files).filter(function (n) { return changed.indexOf(n) < 0; }).length;
    console.log('');
    console.log('--- what the real path decided ---');
    console.log('version: ' + oldMan.version + ' -> ' + newMan.version);
    console.log('listed files in the new version: ' + Object.keys(newMan.files).length);
    console.log('reused (same sha256, not downloaded): ' + reused);
    console.log('removed (listed by the old version, not by the new one): ' + (pl.removed.length ? pl.removed.join(', ') : 'none'));
    pl.files.forEach(function (f) { console.log('download: ' + f.name + '  ' + f.size + ' bytes  ' + f.sha256.slice(0, 12) + '...'); });
    console.log('download total: ' + pl.bytes + ' bytes in ' + pl.files.length + ' files');
    console.log('');

    eq('the plan does not carry the whole tree', pl.files.length < Object.keys(newMan.files).length, true);

    lastPlan = { files: pl.files, bytes: pl.bytes, reused: reused, removed: pl.removed };
    const dl = await shipped.download(pl, { dir: path.join(root, 'dl'), fetch: localFetch });
    if (!want('the shipped downloader fetched and verified every file', dl.ok === true, JSON.stringify(dl))) throw new Error('download failed');
    eq('every planned file arrived', dl.files.length, pl.files.length);
    eq('the bytes downloaded match the plan', dl.bytes, pl.bytes);

    const st = shipped.stage(pl, { installDir: install, files: dl.files, manifestText: newManText, bytes: dl.bytes });
    if (!want('the shipped stager built the tree', st.ok === true, JSON.stringify(st))) throw new Error('stage failed: ' + JSON.stringify(st));
    console.log('staged: ' + st.files + ' files verified (' + st.hashed + ' hashed)');
    lastStaged = st;
    eq('the staged tree reports the new version', st.version, newMan.version);
    eq('the running install was not written to', readJson(path.join(liveApp, 'ui-manifest.json')).version, oldMan.version);

    const exe = path.join(install, 'Ain.exe');
    fs.writeFileSync(exe, 'not a real exe: this test never restarts\n');
    const s1 = await swap(swapperCopy, { install: install, exe: exe, staged: st.dir, from: oldMan.version, to: newMan.version });
    eq('the shipped swap helper swapped it in', s1 && s1.result, 'ok');
    lastSwap = s1 && s1.result;
    eq('the live app is now the new version', readJson(path.join(liveApp, 'ui-manifest.json')).version, newMan.version);
    eq('the old version is kept beside it', readJson(path.join(install, 'app_prev-' + oldMan.version, 'ui-manifest.json')).version, oldMan.version);
    eq('his data file is untouched', fs.readFileSync(marker, 'utf8'), markerText);

    /* محضّر ملوّث: المساعد لازم يرفض قبل ما يبدّل. */
    const st2 = shipped.stage(pl, { installDir: install, files: dl.files, manifestText: newManText, bytes: dl.bytes });
    want('a second stage for the refusal case', st2.ok === true, JSON.stringify(st2));
    const victimRel = pl.files[0].name;
    fs.appendFileSync(path.join(st2.dir, victimRel.split('/').join(path.sep)), 'tampered before the swap\n');
    const s2 = await swap(swapperCopy, { install: install, exe: exe, staged: st2.dir, from: newMan.version, to: newMan.version });
    eq('a tampered staged tree is refused before the swap', s2 && s2.result, 'fail');
    eq('and the live app still runs the good version', readJson(path.join(liveApp, 'ui-manifest.json')).version, newMan.version);

    /* الرجوع: المساعد اللي جم مع 0.1.6 هوكه للاختبار كان بيضيف ملف مش في
       القايمة، والفحص مابيسألش عن ملفات مش في القايمة، فالهوك مش قادر يخلي
       الفحص يفشل أصلاً. لو الشجرة اللي بنجرّب عليها فيها الهوك القديم، الحالة
       دي بتتخطى ومعاها السبب — مش بتتحسب نجاح ولا فشل. */
    const swapperSource = fs.readFileSync(candidateSwapper, 'utf8');
    if (swapperSource.indexOf("'x.txt'") >= 0) {
      skip('a tree tampered after the move is rolled back',
        "this tree's swapper hook adds a file that is not in the file list, so verification cannot fail and the rollback cannot be exercised here");
    } else {
      const st3 = shipped.stage(pl, { installDir: install, files: [], manifestText: newManText, bytes: 0 });
      want('a clean stage for the rollback case', st3.ok === true, JSON.stringify(st3));
      const s3 = await swap(candidateSwapper, { install: install, exe: exe, staged: st3.dir, from: newMan.version, to: newMan.version, breakAfterMove: true });
      eq('a tree tampered after the move is rolled back', s3 && s3.result, 'rollback');
      eq('and the app is back on the good version', readJson(path.join(liveApp, 'ui-manifest.json')).version, newMan.version);
      eq('his data file survived the rollback', fs.readFileSync(marker, 'utf8'), markerText);
    }

    /* الطريق التاني: إصدار مش ناشر ملفاته → الملف الكامل */
    const noAssets = JSON.parse(JSON.stringify(newMan));
    Object.keys(noAssets.files).forEach(function (n) { delete noAssets.files[n].asset; });
    const plNo = shipped.plan({ appDir: liveApp, manifest: noAssets, version: newMan.version, repo: 'MohamedHasan211/ain' });
    eq('a release without per-file files is refused', plNo.code, 'NO_ASSETS');
    eq('and it points at the full file', plNo.canFull, true);
  } catch (e) {
    bad('the real delta path ran to the end', String(e && e.message || e));
  } finally {
    srv.server.close();
    try { fs.rmSync(marker, { force: true }); } catch (e) {}
  }

  const failed = results.filter(function (r) { return !r.ok; });
  const skipped = results.filter(function (r) { return r.skipped; });
  console.log('');
  console.log('RESULT: downloaded ' + (lastPlan ? lastPlan.files.length : 0) + ' files / ' + (lastPlan ? lastPlan.bytes : 0) + ' bytes; reused ' +
    (lastPlan ? lastPlan.reused : 0) + '; removed ' + (lastPlan ? lastPlan.removed.length : 0) +
    '; staged ' + (lastStaged ? lastStaged.files : 0) + ' (' + (lastStaged ? lastStaged.hashed : 0) + ' hashed); swap ' + (lastSwap || 'not reached'));
  console.log((results.length - failed.length - skipped.length) + ' passed, ' + skipped.length + ' skipped, ' + failed.length + ' failed');
  if (failed.length) {
    console.log('failed checks: ' + failed.map(function (r) { return r.name; }).join(' | '));
    process.exit(1);
  }
}

main().catch(function (e) { console.log('ERROR ' + String(e && e.stack || e)); process.exit(1); });
