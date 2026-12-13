'use strict';
/* عين — الموديل المحلي (llama.cpp) — كل حاجة على الجهاز، ومفيش نت في مسار السؤال.
   الفرق عن ain brain: هناك الموديل بيتشغّل لكل سؤال (llama-cli) وبعدين بيقفل،
   وده صح لأمر في الطرفية وغلط لنافذة بتتكتب فيها أسئلة ورا بعض. هنا المشغّل
   (llama-server) بيفضل شغال على 127.0.0.1 ببورت وتوكن عشوائيين، فالسؤال التاني
   مش بيعيد تحميل ٤ جيجا من الديسك.

   الاختيار: بنقرا رام الجهاز والمساحة الفاضية، وبناخد أكبر موديل في القايمة
   بيدخل فيهم فعلاً. لو مفيش، بنقول المطلوب بالظبط بدل ما نحمّل حاجة مش هتشتغل.
   كل ملف بيتحقق ببصمة sha256 من القايمة قبل ما يتحمّل، والتنزيل بيكتب .part
   وبيبدّل في الآخر، فتنزيل اتقطع ما بيسيبش ملف نصّه نازل. */

const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const http = require('http');
const https = require('https');
const os = require('os');
const { spawn, spawnSync } = require('child_process');

function readManifest(dir) {
  try { return JSON.parse(fs.readFileSync(path.join(dir, 'model.json'), 'utf8')); }
  catch (e) { return {}; }
}

function filled(m) {
  return !!(m && m.url && m.sha256 && Number(m.bytes) > 0);
}

/* هل الموديل ده بيدخل في الجهاز ده؟ (رام + مساحة + إنه متسجل بالبصمة) */
function fitsModel(m, env) {
  if (!filled(m)) return false;
  const ramGb = Number(env && env.ramGb);
  const minRam = Number(m.minRamGb || 0);
  if (isFinite(ramGb) && ramGb > 0 && minRam > ramGb) return false;
  const free = env && env.freeBytes;
  const margin = Number((env && env.diskMarginBytes) || 0);
  if (free !== null && free !== undefined && isFinite(Number(free))) {
    if (Number(m.bytes) + margin > Number(free)) return false;
  }
  return true;
}

/* أكبر موديل بيدخل. الترتيب بالحجم مش بالاسم: الأكبر اللي بيشتغل هو الأفضل
   في العربي والبرمجة، والصغير مش بديل أفضل منه غير لما الأكبر مايدخلش. */
function pickFit(meta, env) {
  const models = (meta && meta.models) || {};
  const lang = String((env && env.lang) || 'ar').toLowerCase();
  const all = Object.keys(models).map(function (k) { return models[k]; });
  /* لغة الواجهة شرط قبل الحجم: موديل إنجليزي بحت بيكسب موديل عربي لما الحجمين
     قريبين، والنافذة دي عربي أولاً. لو مفيش أي موديل بيدعم اللغة، بنرجع للكل
     ونقول في الشاشة إن الموديل مش متأكد إنه بيتكلم اللغة دي. */
  function speaks(m) { return !m.langs || m.langs.indexOf(lang) >= 0; }
  const sameLang = all.filter(speaks);
  const pool = sameLang.length ? sameLang : all;
  const ok = pool.filter(function (m) { return fitsModel(m, env); });
  ok.sort(function (a, b) { return Number(b.bytes) - Number(a.bytes); });
  const smallest = pool.filter(filled).sort(function (a, b) { return Number(a.bytes) - Number(b.bytes); })[0] || null;
  if (ok.length) {
    return { model: ok[0], candidates: ok, reason: 'largest-that-fits', smallest: smallest };
  }
  return { model: null, candidates: [], reason: 'nothing-fits', smallest: smallest,
    need: smallest ? { bytes: Number(smallest.bytes), minRamGb: Number(smallest.minRamGb || 0), label: smallest.label } : null };
}

function sha256File(file, onProgress) {
  return new Promise(function (resolve, reject) {
    const h = crypto.createHash('sha256');
    let done = 0;
    const st = fs.createReadStream(file);
    st.on('data', function (d) { h.update(d); done += d.length; if (onProgress) onProgress(done); });
    st.on('end', function () { resolve(h.digest('hex')); });
    st.on('error', reject);
  });
}

function freeBytes(dir) {
  try { const s = fs.statfsSync ? fs.statfsSync(dir) : null; return s ? Number(s.bavail) * Number(s.bsize) : null; }
  catch (e) { return null; }
}

function extractZip(zipPath, destDir) {
  const tries = [];
  if (process.platform === 'win32') {
    tries.push(['tar', ['-xf', zipPath, '-C', destDir]]);
    tries.push(['powershell', ['-NoProfile', '-NonInteractive', '-Command', 'Expand-Archive -LiteralPath \'' + zipPath + '\' -DestinationPath \'' + destDir + '\' -Force']]);
  } else {
    tries.push(['unzip', ['-o', '-q', zipPath, '-d', destDir]]);
    tries.push(['tar', ['-xf', zipPath, '-C', destDir]]);
  }
  for (let i = 0; i < tries.length; i++) {
    try {
      const r = spawnSync(tries[i][0], tries[i][1], { windowsHide: true, timeout: 120000 });
      if (r && r.status === 0) return true;
    } catch (e) {}
  }
  return false;
}

function fetchStream(url, onRes, hops, headers) {
  hops = hops || 0;
  if (hops > 5) return Promise.reject(new Error('تحويلات كتير'));
  return new Promise(function (resolve, reject) {
    const h = Object.assign({ 'User-Agent': 'Ain/1.0' }, headers || {});
    const req = https.get(url, { headers: h }, function (res) {
      if (res.statusCode >= 300 && res.statusCode < 400 && res.headers.location) {
        res.resume();
        return resolve(fetchStream(res.headers.location, onRes, hops + 1, headers));
      }
      if (res.statusCode !== 200) { res.resume(); return reject(new Error('HTTP ' + res.statusCode)); }
      onRes(res);
    });
    req.on('timeout', function () { req.destroy(new Error('انتهى وقت الاتصال')); });
    req.on('error', reject);
  });
}

/* اسم ملف المشغّل في مكان واحد: الكود بيبص عليه، والاختبار بيكتب الملف
   بنفس الاسم. لما كان الاسم مكتوب مرتين، الاختبار على ويندوز كان بيكتب
   llama-server والكود بيدوّر على llama-server.exe، فبقى «مفيش مشغّل» بدل
   «مفيش موديل» — وده اللي وقّع البيلد. */
function runnerName(platform) {
  return 'llama-server' + ((platform || process.platform) === 'win32' ? '.exe' : '');
}

function createLocalModel(opts) {
  opts = opts || {};
  const dir = opts.dir || __dirname;
  const dataDir = opts.dataDir || dir;
  const log = opts.log || function () {};
  const meta = opts.manifest || readManifest(dir);
  const limits = meta.limits || {};
  const env = {
    ramGb: opts.ramGb !== undefined ? opts.ramGb : Math.round(os.totalmem() / 1073741824),
    freeBytes: opts.freeBytes !== undefined ? opts.freeBytes : freeBytes(dataDir),
    diskMarginBytes: limits.diskMarginBytes || 0
  };

  function modelDir() {
    const d = String(opts.modelDir || '').trim();
    return d || path.join(dataDir, 'models');
  }
  function fileName(m) { return (m && (m.fileName || (m.url || '').split('/').pop())) || 'model.gguf'; }
  function modelPathFor(m) { return path.join(modelDir(), fileName(m)); }

  const binName = runnerName();
  function binPath() { return path.join(dir, binName); }
  function binInstalled() { return fs.existsSync(binPath()); }

  let chosen = null;
  function setChosen(rec) { chosen = rec && rec.fileName ? rec : null; return chosen; }
  function getChosen() { return chosen; }
  function chosenPath() { return chosen && chosen.fileName ? path.join(modelDir(), chosen.fileName) : ''; }

  function fit() { return pickFit(meta, env); }

  /* الموديل الفعلي: اللي هو اختاره، وإلا أكبر واحد بيدخل، وإلا ولا حاجة. */
  function activeModel() {
    if (chosen && chosen.fileName) {
      const known = (meta.models || {})[chosen.id] || {};
      const rec = { id: chosen.id || 'chosen', label: chosen.label || chosen.fileName,
        label_en: chosen.label_en || known.label_en || '', fileName: chosen.fileName,
        path: path.join(modelDir(), chosen.fileName), bytes: Number(chosen.bytes || 0), chosen: true,
        minRamGb: Number(known.minRamGb || 0) };
      return { model: rec, reason: 'chosen' };
    }
    const f = fit();
    if (!f.model) return { model: null, reason: f.reason, need: f.need };
    const m = f.model;
    return { model: { id: m.id, label: m.label, label_en: m.label_en || '', fileName: fileName(m), path: modelPathFor(m), bytes: Number(m.bytes), chosen: false, minRamGb: Number(m.minRamGb || 0) }, reason: f.reason };
  }

  function listGguf() {
    let names = [];
    try { names = fs.readdirSync(modelDir()).filter(function (f) { return /\.gguf$/i.test(f); }); } catch (e) { return []; }
    return names.map(function (f) {
      const full = path.join(modelDir(), f);
      let sz = 0;
      try { sz = fs.statSync(full).size; } catch (e) {}
      return { fileName: f, path: full, bytes: sz, chosen: !!(chosen && chosen.fileName === f) };
    }).sort(function (a, b) { return b.bytes - a.bytes; });
  }

  const st = { phase: 'off', port: 0, token: '', pid: 0, progress: 0, error: '', used: 0, lastAt: null, model: '' };

  function status() {
    const a = activeModel();
    const p = a.model ? a.model.path : '';
    const onDisk = p ? fs.existsSync(p) : false;
    let phase = st.phase;
    if (!a.model) phase = 'nothing-fits';
    else if (!binInstalled()) phase = 'needs-runner';
    else if (!onDisk) phase = 'needs-model';
    else if (st.phase === 'off') phase = 'ready-to-start';
    return {
      phase: phase,
      model: a.model ? { id: a.model.id, label: a.model.label, fileName: a.model.fileName, bytes: a.model.bytes, path: p, chosen: !!a.model.chosen, minRamGb: Number(a.model.minRamGb || 0) } : null,
      reason: a.reason,
      need: a.need || null,
      runner: { recorded: !!(meta.runtime && meta.runtime.binUrl), installed: binInstalled(), path: binPath() },
      onDisk: onDisk,
      partialBytes: (function () {
        try { const pf = (a.model ? a.model.path : '') + '.part'; return fs.existsSync(pf) ? fs.statSync(pf).size : 0; }
        catch (e) { return 0; }
      })(),
      ready: st.phase === 'ready',
      port: st.port,
      progress: st.progress,
      error: st.error,
      used: st.used,
      lastAt: st.lastAt,
      env: { ramGb: env.ramGb, freeBytes: env.freeBytes },
      modelDir: modelDir()
    };
  }

  function plan() {
    const a = activeModel();
    if (!a.model) {
      return { ok: false, code: 'nothing-fits', need: a.need, ramGb: env.ramGb, freeBytes: env.freeBytes,
        message: 'مفيش موديل في القايمة بيدخل في الجهاز ده.' };
    }
    const need = Number(a.model.bytes) + Number(limits.diskMarginBytes || 0);
    const missing = [];
    if (!binInstalled()) missing.push({ what: 'runner', bytes: Number((meta.runtime && meta.runtime.binBytes) || 0) });
    if (!fs.existsSync(a.model.path)) missing.push({ what: 'model', bytes: Number(a.model.bytes) });
    const total = missing.reduce(function (s, x) { return s + x.bytes; }, 0);
    const free = freeBytes(dataDir);
    return {
      ok: true, model: a.model, reason: a.reason, missing: missing, totalBytes: total,
      need, freeBytes: free, ramGb: env.ramGb, fits: free === null ? true : free > need
    };
  }

  function httpJson(method, p, body, timeoutMs) {
    return new Promise(function (resolve, reject) {
      const data = body ? Buffer.from(JSON.stringify(body)) : null;
      const req = http.request({
        host: '127.0.0.1', port: st.port, path: p, method: method,
        headers: Object.assign({ 'Authorization': 'Bearer ' + st.token },
          data ? { 'Content-Type': 'application/json', 'Content-Length': data.length } : {})
      }, function (res) {
        let b = '';
        res.on('data', function (d) { b += d; });
        res.on('end', function () { resolve({ status: res.statusCode, body: b }); });
      });
      req.setTimeout(timeoutMs || 30000, function () { req.destroy(new Error('timeout')); });
      req.on('error', reject);
      if (data) req.write(data);
      req.end();
    });
  }

  function stop() {
    if (st.pid) { try { process.kill(st.pid); } catch (e) {} }
    st.pid = 0; st.port = 0; st.token = '';
    if (st.phase === 'ready') st.phase = 'off';
  }

  async function spawnServer(modelPath) {
    stop();
    st.port = 20000 + Math.floor(Math.random() * 20000);
    st.token = crypto.randomBytes(24).toString('hex');
    const threads = Math.max(2, Math.min(8, Number(opts.cpuCount || os.cpus().length || 4) - 1));
    const ctx = String(limits.ctx || 4096);
    const args = ['-m', modelPath, '--host', '127.0.0.1', '--port', String(st.port), '--api-key', st.token,
      '-c', ctx, '-t', String(threads), '--no-webui'];
    try {
      const child = spawn(binPath(), args, { cwd: dir, stdio: ['ignore', 'pipe', 'pipe'], windowsHide: true });
      st.pid = child.pid;
      st.phase = 'starting';
      child.stdout.on('data', function (d) { log('llm: ' + String(d).trim().slice(0, 200)); });
      child.stderr.on('data', function (d) { log('llm: ' + String(d).trim().slice(0, 200)); });
      child.on('exit', function (code) { st.phase = 'off'; st.pid = 0; log('llm exit ' + code); });
    } catch (e) {
      st.phase = 'off'; st.error = String(e && e.message || e);
      return { ok: false, code: 'spawn', message: st.error };
    }
    for (let i = 0; i < 120; i++) {
      await new Promise(function (r) { setTimeout(r, 1000); });
      try {
        const h = await httpJson('GET', '/health', null, 4000);
        if (h.status === 200) { st.phase = 'ready'; st.error = ''; st.model = modelPath; return { ok: true, port: st.port }; }
      } catch (e) {}
    }
    stop();
    st.error = 'الموديل مقالش جاهز في دقيقتين';
    return { ok: false, code: 'health', message: st.error };
  }

  async function ensureStarted() {
    const a = activeModel();
    if (!a.model) return { ok: false, code: 'nothing-fits', message: 'مفيش موديل بيتحمّل على الجهاز ده.' };
    if (st.phase === 'ready' && st.model === a.model.path) return { ok: true, port: st.port };
    if (!binInstalled()) return { ok: false, code: 'needs-runner', message: 'مشغّل llama.cpp مش متسطّب.' };
    if (!fs.existsSync(a.model.path)) return { ok: false, code: 'needs-model', message: 'ملف الموديل مش موجود على الجهاز.' };
    return spawnServer(a.model.path);
  }

  /* سؤال واحد. بيرجع نص. مفيش نت: 127.0.0.1 بس. */
  async function complete(prompt, o) {
    o = o || {};
    if (opts.stub) return { text: String(opts.stub(prompt, o) || '') };
    const up = await ensureStarted();
    if (!up.ok) {
      /* الكود بيمشي مع الخطأ، عشان اللي فوق يترجمه للغة الشاشة بدل ما يرمي
         جملة عربية في وش إنجليزي. */
      const err = new Error(up.message || up.code);
      err.code = up.code;
      throw err;
    }
    const body = {
      model: 'local',
      temperature: o.temperature === undefined ? 0 : Number(o.temperature),
      top_p: 1,
      stream: false,
      max_tokens: Number(o.maxTokens || limits.maxTokens || 700),
      messages: [
        { role: 'system', content: o.system || 'انت مساعد. رد بالعربي المصري، وقول اللي مش عارفه.' },
        { role: 'user', content: prompt }
      ]
    };
    const r = await httpJson('POST', '/v1/chat/completions', body, Number(o.timeoutMs || limits.timeoutMs || 180000));
    if (r.status !== 200) throw new Error('HTTP ' + r.status);
    const d = JSON.parse(r.body);
    st.used++;
    st.lastAt = new Date().toISOString();
    const msg = ((d.choices || [])[0] || {}).message || {};
    return { text: String((msg && msg.content) || ((d.choices || [])[0] || {}).text || ''), usage: d.usage || null };
  }

  /* تنزيل المشغّل (٢٥ ميجا) — بيتحقق من البصمة قبل الفك. */
  function downloadRunner(onProgress) {
    const rt = meta.runtime || {};
    if (!rt.binUrl) return Promise.resolve({ ok: false, code: 'no-runner', message: 'المشغّل مش متسجل في القايمة.' });
    if (binInstalled()) return Promise.resolve({ ok: true, already: true });
    const zipPath = path.join(dir, 'runner.zip');
    return new Promise(function (resolve) {
      let file = null;
      try { file = fs.createWriteStream(zipPath); } catch (e) { return resolve({ ok: false, code: 'io', message: String(e.message) }); }
      const h = crypto.createHash('sha256');
      let got = 0;
      st.phase = 'downloading-runner';
      fetchStream(rt.binUrl, function (res) {
        res.on('data', function (d) { got += d.length; h.update(d); if (onProgress) onProgress({ what: 'runner', received: got, total: Number(rt.binBytes || 0) }); });
        res.pipe(file);
        file.on('finish', function () {
          file.close(function () {
            const digest = h.digest('hex');
            if (rt.binSha256 && digest !== rt.binSha256) {
              try { fs.unlinkSync(zipPath); } catch (e) {}
              st.phase = 'off';
              return resolve({ ok: false, code: 'sha256', message: 'بصمة المشغّل مش مطابقة، الملف اتمسح.' });
            }
            const okZip = extractZip(zipPath, dir);
            try { fs.unlinkSync(zipPath); } catch (e) {}
            if (!okZip || !binInstalled()) {
              st.phase = 'off'; st.error = 'فك ضغط المشغّل مكملش';
              return resolve({ ok: false, code: 'unzip', message: st.error });
            }
            st.phase = 'off';
            resolve({ ok: true, bytes: got });
          });
        });
      }).catch(function (e) {
        st.phase = 'off'; st.error = String(e && e.message || e);
        try { file.close(); fs.unlinkSync(zipPath); } catch (x) {}
        resolve({ ok: false, code: 'net', message: st.error });
      });
    });
  }

  /* تنزيل الموديل — .part وبصمة، والملف القديم ما بيتلمسش غير لما الجديد يتأكد. */
  function downloadModel(onProgress) {
    const a = activeModel();
    if (!a.model) return Promise.resolve({ ok: false, code: 'nothing-fits', message: 'مفيش موديل بيتحمّل على الجهاز ده.' });
    const m = a.model.id && meta.models ? meta.models[a.model.id] : null;
    if (!m) return Promise.resolve({ ok: false, code: 'no-record', message: 'الموديل مش متسجل بالبصمة في القايمة.' });
    const target = modelPathFor(m);
    if (fs.existsSync(target)) return Promise.resolve({ ok: true, already: true });

    const part = target + '.part';
    let have = 0;
    try { have = fs.existsSync(part) ? fs.statSync(part).size : 0; } catch (e) { have = 0; }
    /* ملف أكبر من المتوقع معناه إنه تالف — بنبدأ من الأول بدل ما نكمّل عليه. */
    if (m.bytes && have > Number(m.bytes)) { try { fs.unlinkSync(part); } catch (e) {} have = 0; }
    const totalMb = Math.round(Number(m.bytes || 0) / 1048576);
    const keptMessage = function (kept) {
      return 'التنزيل وقف عند ' + Math.round(kept / 1048576) + ' من ' + totalMb + ' ميجا. اللي نزل محفوظ، ودوس «نزّل الموديل» تاني وهو بيكمّل من مكانه.';
    };

    /* الاستكمال: لو فيه .part من محاولة سابقة، بنطلب الباقي بـRange من عند
       آخر بايت اتكتب بالظبط. ده اللي بيمنع ٤ جيجا ترجع من الصفر. */
    const headers = have > 0 ? { Range: 'bytes=' + have + '-' } : {};
    const fetchFn = opts.fetch || fetchStream;

    return new Promise(function (resolve) {
      try { fs.mkdirSync(path.dirname(target), { recursive: true }); } catch (e) {}
      st.phase = 'downloading-model';
      fetchFn(m.url, function (res) {
        let append = false;
        if (res.statusCode === 206) {
          /* ٢٠٦: السيرفر بيبعت من عند البايت اللي طلبناه. بنكمّل عليه بس لو
             كان فيه ملف، وإلا بنكتب من الأول. */
          append = have > 0;
          if (!append) have = 0;
        } else if (res.statusCode === 200) {
          /* ٢٠٠ معناها السيرفر رفض الاستكمال وبيبعت الملف كله: بنكتب من الأول
             مش فوق القديم، وإلا الملف يبقى نصّه مكرر. */
          append = false;
          have = 0;
        } else {
          res.resume();
          st.phase = 'off';
          return resolve({ ok: false, code: 'http', message: 'السيرفر رجّع ' + res.statusCode + '، والتنزيل ما بدأش.' });
        }
        let got = have;
        const file = fs.createWriteStream(part, { flags: append ? 'a' : 'w' });
        let aborted = false;
        res.on('data', function (d) {
          got += d.length;
          st.progress = m.bytes ? Math.min(99, Math.round(got / m.bytes * 100)) : 0;
          if (onProgress) onProgress({ what: 'model', received: got, total: Number(m.bytes), pct: st.progress });
        });
        /* الاتصال اللي بيتقطع في النص مش ملف تالف: بنسيب اللي نزل وبنقول له
           يكمّل. التمييز ده هو الفرق بين «دوس تاني وكمّل» و«نزّل من الأول». */
        res.on('aborted', function () { aborted = true; });
        res.on('error', function () { aborted = true; try { file.end(); } catch (e) {} });
        res.pipe(file);
        file.on('error', function (e) {
          st.phase = 'off';
          resolve({ ok: false, code: 'io', message: 'مش قادر أكتب الملف على الديسك: ' + String(e.message) });
        });
        file.on('finish', function () {
          file.close(function () {
            if (aborted) {
              st.phase = 'off';
              let kept = 0;
              try { kept = fs.existsSync(part) ? fs.statSync(part).size : 0; } catch (e) { kept = 0; }
              return resolve({ ok: false, code: 'net', keptBytes: kept, totalBytes: Number(m.bytes || 0), message: keptMessage(kept) });
            }
            /* البصمة بتتحسب على الملف كله بعد اكتماله، مش على الأجزاء: الملف
               المستكمل لازم يتأكد زي اللي نزل من الأول بالظبط. */
            sha256File(part).then(function (digest) {
              if (digest !== m.sha256) {
                try { fs.unlinkSync(part); } catch (e) {}
                st.phase = 'off'; st.progress = 0;
                return resolve({ ok: false, code: 'sha256', message: 'الملف اللي نزل مش مطابق للبصمة، فاتمسح. جرّب تنزّله تاني من الأول.' });
              }
              try { fs.renameSync(part, target); }
              catch (e) { st.phase = 'off'; return resolve({ ok: false, code: 'io', message: 'مش قادر أنقل الملف لمكانه: ' + String(e.message) }); }
              st.phase = 'off'; st.progress = 100;
              resolve({ ok: true, bytes: got, sha256: digest, path: target });
            }).catch(function (e) {
              st.phase = 'off';
              resolve({ ok: false, code: 'io', message: 'مش قادر أقرا الملف اللي نزل: ' + String(e.message) });
            });
          });
        });
      }, 0, headers).catch(function (e) {
        st.phase = 'off';
        let kept = 0;
        try { kept = fs.existsSync(part) ? fs.statSync(part).size : 0; } catch (x) { kept = 0; }
        resolve({
          ok: false, code: 'net', keptBytes: kept, totalBytes: Number(m.bytes || 0),
          message: kept > 0 ? keptMessage(kept)
            : 'التنزيل ما بدأش (' + String(e && e.message || e) + '). اتأكد من الاتصال ودوس «نزّل الموديل» تاني.'
        });
      });
    });
  }

  return {
    status: status, plan: plan, fit: fit, activeModel: activeModel, listGguf: listGguf,
    runnerName: runnerName, setChosen: setChosen, getChosen: getChosen, chosenPath: chosenPath, modelDir: modelDir,
    start: ensureStarted, stop: stop, complete: complete,
    downloadRunner: downloadRunner, downloadModel: downloadModel,
    binInstalled: binInstalled, binPath: binPath, env: env, limits: limits, meta: meta
  };
}

module.exports = {
  createLocalModel: createLocalModel,
  pickFit: pickFit,
  fitsModel: fitsModel,
  filled: filled,
  readManifest: readManifest,
  sha256File: sha256File,
  freeBytes: freeBytes,
  runnerName: runnerName
};
