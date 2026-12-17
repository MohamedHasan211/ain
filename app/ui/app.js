'use strict';
/* عين — الواجهة. مفيش فريمورك: حالة واحدة، ورسم بسيط لكل شاشة.
   الشاشة دي بتسأل وبتعرض وبتخزن اللي اتسأل في فولدر البرنامج. مفيش حاجة
   بتتمسح أو بتتبعت لحد من هنا: الأفعال (اللي بتغيّر ملفات أو تكلّم حد)
   ليها شاشتها وقواعدها بعد كده، ومش مدموجة في دي. */

const S = { lang: 'en', screen: 'ask', settings: null, status: null, models: null,
  history: [], busy: false, info: null };

function $(id) { return document.getElementById(id); }
function tr(key, vars) { return t(S.lang, key, vars); }
function mb(bytes) { return Math.round(Number(bytes || 0) / 1048576); }

/* الأرقام على الشاشة بالعربي-الهندي في الوضع العربي، زي باقي عين. الأرقام
   المخزّنة بتفضل ASCII (الحساب والقايمة والملفات)، والتحويل للعرض بس. */
function num(v) {
  const s = String(v === null || v === undefined ? '' : v);
  if (S.lang !== 'ar') return s;
  return s.replace(/[0-9]/g, function (d) { return '٠١٢٣٤٥٦٧٨٩'[Number(d)]; });
}
function sizeText(bytes) {
  /* الميجا للصغير والجيجا للكبير: «٥٠٧٤٦٧ ميجا» رقم صح بس محدش بيقراه. */
  const m = mb(bytes);
  if (m >= 1024) {
    const g = Math.round(m / 1024 * 10) / 10;
    return S.lang === 'ar' ? num(g) + ' جيجا' : g + ' GB';
  }
  return S.lang === 'ar' ? num(m) + ' ميجا' : m + ' MB';
}
function ramText(g) { return S.lang === 'ar' ? num(g) + ' جيجا' : g + ' GB'; }

/* <bdi>: بيعزل الرقم عن النص حواليه، فـ«2 GB» ما تطلعش «GB 2» في سطر عربي.
   الحاجة دي كانت ظاهرة في أول لقطة فعلية من البرنامج. */
function setBdi(el, text) {
  el.textContent = '';
  const b = document.createElement('bdi');
  b.textContent = String(text);
  el.appendChild(b);
}
function bdiParts(parent, parts) {
  parts.forEach(function (part, i) {
    if (i) parent.appendChild(document.createTextNode(' · '));
    const b = document.createElement('bdi');
    b.textContent = String(part);
    parent.appendChild(b);
  });
}

function toast(msg) {
  const el = $('toast');
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(function () { el.hidden = true; }, 3200);
}

function applyLang() {
  const html = document.documentElement;
  html.lang = S.lang;
  html.dir = S.lang === 'en' ? 'ltr' : 'rtl';
  $('brand-name').textContent = tr('brand.name');
  $('brand-sub').textContent = tr('brand.sub');
  $('nav-ask').textContent = tr('nav.ask');
  $('nav-observe').textContent = tr('nav.observe');
  $('nav-settings').textContent = tr('nav.settings');
  $('q').placeholder = tr('ask.placeholder');
  $('ask-hint').textContent = tr('ask.hint');
  $('btn-ask').textContent = S.busy ? tr('ask.working') : tr('ask.btn');
  $('empty-title').textContent = tr('empty.title');
  $('empty-sub').textContent = tr('empty.sub');
  $('rail-title').textContent = tr('rail.title');
  $('obs-h').textContent = tr('obs.title');
  $('btn-clear').textContent = tr('rail.clear');
  $('basis-head').textContent = tr('basis.head');
  $('set-model-h').textContent = tr('set.model');
  $('set-engine-h').textContent = tr('set.engine');
  $('set-update-h').textContent = tr('set.update');
  $('set-data-h').textContent = tr('set.data');
  $('k-model').textContent = tr('k.model');
  $('k-fit').textContent = tr('k.fit');
  $('k-ram').textContent = tr('k.ram');
  $('k-disk').textContent = tr('k.disk');
  $('k-dir').textContent = tr('k.dir');
  $('k-ver').textContent = tr('k.ver');
  $('k-upd').textContent = tr('k.upd');
  $('k-data').textContent = tr('k.data');
  $('btn-download').textContent = tr('btn.download');
  $('btn-pick-dir').textContent = tr('btn.pickDir');
  $('btn-stop').textContent = tr('btn.stop');
  $('btn-engine').textContent = tr('btn.engine');
  $('nav-worker').textContent = tr('nav.worker');
  $('nav-programs').textContent = tr('nav.programs');
  $('pg-h').textContent = tr('pg.h');
  $('pg-hint').textContent = tr('pg.hint');
  $('pg-winH').textContent = tr('pg.winH');
  $('pg-typeH').textContent = tr('pg.typeH');
  $('pg-resultH').textContent = tr('pg.resultH');
  $('btn-pg-open').textContent = tr('pg.openBtn');
  $('btn-pg-refresh').textContent = tr('pg.refresh');
  $('btn-pg-plan').textContent = tr('pg.planBtn');
  $('btn-pg-do').textContent = tr('pg.doBtn');
  $('btn-pg-close').textContent = tr('pg.closeBtn');
  $('pg-open').setAttribute('placeholder', tr('pg.openPh'));
  $('pg-type').setAttribute('placeholder', tr('pg.typePh'));
  $('nav-files').textContent = tr('nav.files');
  $('fl-h').textContent = tr('fl.h');
  $('fl-hint').textContent = tr('fl.hint');
  $('fl-rowsH').textContent = tr('fl.rowsH');
  $('fl-resultH').textContent = tr('fl.resultH');
  $('btn-fl-search').textContent = tr('fl.find');
  $('btn-fl-recent').textContent = tr('fl.recent');
  $('btn-fl-index').textContent = tr('fl.indexBtn');
  $('btn-fl-status').textContent = tr('fl.statusBtn');
  $('fl-words').setAttribute('placeholder', tr('fl.wordsPh'));
  $('nav-machine').textContent = tr('nav.machine');
  $('mc-h').textContent = tr('mc.h');
  $('mc-hint').textContent = tr('mc.hint');
  $('mc-rowsH').textContent = tr('mc.rowsH');
  $('mc-resultH').textContent = tr('mc.resultH');
  $('btn-mc-find').textContent = tr('mc.find');
  $('btn-mc-all').textContent = tr('mc.all');
  $('btn-mc-refresh').textContent = tr('mc.refresh');
  $('btn-mc-status').textContent = tr('mc.statusBtn');
  $('mc-words').setAttribute('placeholder', tr('mc.wordsPh'));
  $('wk-h').textContent = tr('wk.h');
  $('btn-wk-stop').textContent = tr('wk.stop');
  $('btn-wk-start').textContent = tr('wk.start');
  $('wk-log-h').textContent = tr('wk.log');
  const engOut = $('engine-out');
  if (engOut && !String(engOut.textContent || '').trim()) engOut.textContent = tr('engine.idle');
  $('btn-update').textContent = tr('btn.update');
  $('btn-get').textContent = tr('btn.get');
  $('btn-get-full').textContent = tr('btn.full');
  $('btn-apply').textContent = tr('btn.apply');
  $('btn-open-data').textContent = tr('btn.openData');
  $('modal-close').textContent = tr('modal.close');
  renderSamples();
  renderHistory();
  renderChip();
  if (S.status) renderSettings();
}

function renderSamples() {
  const box = $('samples');
  box.textContent = '';
  ['sample.1', 'sample.2', 'sample.3'].forEach(function (k) {
    const b = document.createElement('button');
    b.className = 'sample';
    b.type = 'button';
    b.textContent = tr(k);
    b.addEventListener('click', function () { $('q').value = tr(k); $('q').focus(); });
    box.appendChild(b);
  });
}

/* ---------- Programs: open one, name the control, then say what happened ----------
   The screen keeps no truth of its own. Every line under "What happened" comes
   from the engine's answer through programs.js, which is the same code the
   tests run, so the page cannot drift into saying something the engine did
   not say. */
const PG = { windows: [], chosen: null, plan: null };
const FL = { rows: [], last: null, busy: false };
const MC = { rows: [], last: null, busy: false };

function pgSay(op, answer) {
  const d = window.programs.describeAnswer(op, answer);
  const box = $('pg-result');
  box.className = 'log pg-' + d.tone;
  box.textContent = d.lines.join('\n');
  return d;
}

function renderPgWindows() {
  const box = $('pg-wins');
  box.textContent = '';
  if (!PG.windows.length) {
    const row = document.createElement('div');
    row.className = 'obs-row';
    row.textContent = tr('pg.none');
    box.appendChild(row);
    return;
  }
  PG.windows.forEach(function (w) {
    const row = document.createElement('div');
    row.className = 'obs-row' + (PG.chosen && PG.chosen.handle === w.handle ? ' is-on' : '');
    const what = document.createElement('div');
    what.className = 'obs-what';
    what.textContent = (w.title || '(no title)') + ' — ' + (w.process || '?') + ', pid ' + w.pid;
    const btn = document.createElement('button');
    btn.className = 'btn btn-ghost';
    btn.type = 'button';
    btn.textContent = (PG.chosen && PG.chosen.handle === w.handle) ? tr('pg.chosen') : tr('pg.pick');
    btn.addEventListener('click', function () {
      PG.chosen = w;
      PG.plan = null;
      $('pg-plan').textContent = '';
      renderPgWindows();
    });
    row.appendChild(what);
    row.appendChild(btn);
    box.appendChild(row);
  });
}

function renderPgPlan() {
  const box = $('pg-plan');
  box.textContent = '';
  if (!PG.plan) return;
  const d = window.programs.describeAnswer('plan', PG.plan);
  d.lines.forEach(function (line) {
    const row = document.createElement('div');
    row.className = 'obs-row';
    const what = document.createElement('div');
    what.className = 'obs-what';
    what.textContent = line;
    row.appendChild(what);
    box.appendChild(row);
  });
}

async function pgRefresh() {
  const a = await ain.programs.windows();
  PG.windows = (a && a.ok && a.windows) ? a.windows : [];
  renderPgWindows();
  if (!(a && a.ok)) pgSay('windows', a);
}

async function pgOpen() {
  const name = $('pg-open').value;
  if (!String(name || '').trim()) { pgSay('open', { ok: false, why: tr('pg.openPh') }); return; }
  const a = await ain.programs.open(name);
  pgSay('open', a);
  if (a && a.ok && a.window) {
    PG.chosen = a.window;
    await pgRefresh();
  }
}

async function pgPlan() {
  if (!PG.chosen) { pgSay('plan', { ok: false, why: tr('pg.nowin') }); return; }
  const a = await ain.programs.plan({ window: PG.chosen, text: $('pg-type').value });
  PG.plan = a;
  renderPgPlan();
  pgSay('plan', a);
}

async function pgDo() {
  if (!PG.chosen) { pgSay('do', { ok: false, why: tr('pg.nowin') }); return; }
  const a = await ain.programs.run({ window: PG.chosen, text: $('pg-type').value });
  pgSay('do', a);
}

async function pgClose() {
  if (!PG.chosen) { pgSay('close', { ok: false, why: tr('pg.nowin') }); return; }
  const a = await ain.programs.close(PG.chosen);
  pgSay('close', a);
  PG.chosen = null;
  PG.plan = null;
  $('pg-plan').textContent = '';
  await pgRefresh();
}

function flSay(op, answer) {
  const d = window.files.describeAnswer(op, answer);
  const box = $('fl-result');
  box.className = 'log fl-' + d.tone;
  box.textContent = d.lines.join('\n');
  return d;
}

/* One row per file, every word of it the engine's: the path, the size and date
   it gave, and its own line about whether the disk still matches. The button
   opens the folder that holds the file and changes nothing. */
function renderFlRows() {
  const box = $('fl-rows');
  box.textContent = '';
  if (!FL.rows.length) {
    const row = document.createElement('div');
    row.className = 'obs-row';
    row.textContent = tr('fl.none');
    box.appendChild(row);
    return;
  }
  FL.rows.forEach(function (r) {
    const row = document.createElement('div');
    row.className = 'obs-row' + (r.freshness === 'matches' ? '' : ' is-stale');
    const what = document.createElement('div');
    what.className = 'obs-what';
    const name = document.createElement('div');
    name.className = 'fl-path';
    name.textContent = r.path || '(no path)';
    const meta = document.createElement('div');
    meta.className = 'fl-meta';
    meta.textContent = (r.size_text || 'size not recorded') + ', changed ' + (r.modified_text || 'date not recorded');
    const fresh = document.createElement('div');
    fresh.className = 'fl-fresh';
    fresh.textContent = r.freshness_text || '';
    what.appendChild(name);
    what.appendChild(meta);
    what.appendChild(fresh);
    const btn = document.createElement('button');
    btn.className = 'btn btn-ghost';
    btn.type = 'button';
    btn.textContent = tr('fl.reveal');
    btn.addEventListener('click', function () { flReveal(r.path); });
    row.appendChild(what);
    row.appendChild(btn);
    box.appendChild(row);
  });
}

async function flStatus() {
  const a = await ain.files.status();
  FL.last = a;
  if (a && a.ok && a.index) FL.rows = [];
  renderFlRows();
  flSay('status', a);
}

async function flSearch() {
  const words = $('fl-words').value;
  if (!window.files.wordsOf(words).length) {
    flSay('search', { ok: false, why: tr('fl.nowords') });
    return;
  }
  const a = await ain.files.search(words);
  FL.last = a;
  FL.rows = (a && a.ok && a.rows) ? a.rows : [];
  renderFlRows();
  flSay('search', a);
}

async function flRecent() {
  const a = await ain.files.recent();
  FL.last = a;
  FL.rows = (a && a.ok && a.rows) ? a.rows : [];
  renderFlRows();
  flSay('recent', a);
}

async function flIndex() {
  if (FL.busy) return;
  FL.busy = true;
  const btn = $('btn-fl-index');
  const was = btn.textContent;
  btn.disabled = true;
  btn.textContent = tr('fl.working');
  $('fl-result').className = 'log fl-ok';
  $('fl-result').textContent = tr('fl.reading');
  try {
    const a = await ain.files.index();
    FL.last = a;
    FL.rows = [];
    renderFlRows();
    flSay('index', a);
  } finally {
    FL.busy = false;
    btn.disabled = false;
    btn.textContent = was;
  }
}

async function flReveal(path) {
  if (!path) return;
  const a = await ain.files.reveal(path);
  flSay('reveal', a && a.ok ? { ok: true, note: a.note, folder: a.folder } : a);
}

function mcSay(op, answer) {
  const d = window.machine.describeAnswer(op, answer);
  const box = $('mc-result');
  box.className = 'log mc-' + d.tone;
  box.textContent = d.lines.join('\n');
  return d;
}

/* One row per installed program, in the engine's own words: the name, the
   version, the executable and the records it was found in. A row with no
   executable is marked, because that is a fact about the row, not a fault. */
function renderMcRows() {
  const box = $('mc-rows');
  box.textContent = '';
  if (!MC.rows.length) {
    const row = document.createElement('div');
    row.className = 'obs-row';
    row.textContent = tr('mc.none');
    box.appendChild(row);
    return;
  }
  MC.rows.forEach(function (r) {
    const row = document.createElement('div');
    row.className = 'obs-row' + (r.exe ? '' : ' is-stale');
    const what = document.createElement('div');
    what.className = 'obs-what';
    const name = document.createElement('div');
    name.className = 'mc-name';
    name.textContent = (r.name || '(no name)') + (r.version ? '  ' + r.version : '');
    const exe = document.createElement('div');
    exe.className = 'fl-meta';
    exe.textContent = r.exe ? r.exe : 'executable: unknown';
    const from = document.createElement('div');
    from.className = 'fl-fresh';
    from.textContent = (r.found_in || []).join('; ');
    what.appendChild(name);
    what.appendChild(exe);
    what.appendChild(from);
    row.appendChild(what);
    if (r.exe) {
      const btn = document.createElement('button');
      btn.className = 'btn btn-ghost';
      btn.type = 'button';
      btn.textContent = tr('mc.reveal');
      btn.addEventListener('click', function () { mcReveal(r.exe); });
      row.appendChild(btn);
    }
    box.appendChild(row);
  });
}

async function mcStatus() {
  const a = await ain.machine.status();
  MC.last = a;
  MC.rows = [];
  renderMcRows();
  mcSay('status', a);
}

async function mcList() {
  const a = await ain.machine.list($('mc-words').value);
  MC.last = a;
  MC.rows = (a && a.ok && a.rows) ? a.rows : [];
  renderMcRows();
  mcSay('list', a);
}

async function mcAll() {
  const a = await ain.machine.list('');
  MC.last = a;
  MC.rows = (a && a.ok && a.rows) ? a.rows : [];
  renderMcRows();
  mcSay('list', a);
}

async function mcRefresh() {
  if (MC.busy) return;
  MC.busy = true;
  const btn = $('btn-mc-refresh');
  const was = btn.textContent;
  btn.disabled = true;
  btn.textContent = tr('mc.working');
  $('mc-result').className = 'log mc-ok';
  $('mc-result').textContent = tr('mc.reading');
  try {
    const a = await ain.machine.refresh();
    MC.last = a;
    MC.rows = (a && a.ok && a.rows) ? a.rows : [];
    renderMcRows();
    mcSay('list', a);
  } finally {
    MC.busy = false;
    btn.disabled = false;
    btn.textContent = was;
  }
}

async function mcReveal(path) {
  if (!path) return;
  const a = await ain.machine.reveal(path);
  mcSay('reveal', a);
}

function go(screen) {
  S.screen = screen;
  /* كل الشاشات بتتقفل من نفس المكان: قايمة مكتوبة بالإيد كانت بتنسى شاشة
     جديدة، فبتفضل مخفية والشاشة تطلع فاضية. */
  document.querySelectorAll('.screen').forEach(function (el) {
    el.hidden = el.id !== 'screen-' + screen;
  });
  if (screen === 'observe') renderObserve();
  if (screen === 'worker') renderWorker();
  if (screen === 'programs') pgRefresh();
  if (screen === 'files') flStatus();
  if (screen === 'machine') mcStatus();
  document.querySelectorAll('.steps .tbtn').forEach(function (b) {
    b.classList.toggle('is-on', b.getAttribute('data-screen') === screen);
  });
  if (screen === 'settings') refreshSettings();
}

/* مؤشر الخلفية: بيقول حاجة مفيدة دايماً — شغال، أو واقف وبسبب، أو مش عارف
   وليه. مفيش «تمام» ولا «وقعت» من غير سبب. */
function bgLine(st) {
  if (!st) return tr('bg.unknown', { v: tr('bg.noanswer') });
  if (st.workerAlive) {
    const run = st.runningNow;
    if (run) return tr('bg.running', { v: run.kind + ' (' + run.id + ')' });
    /* شغال ومفيش شغل مستني، بس آخر شغلانة وقعت: بنقولها بدل الأخضر الفاضي. */
    const bad = (st.rows || []).filter(function (r) { return r.state === 'interrupted' || r.state === 'failed'; })[0];
    if (bad) return tr('bg.lastBad', { v: bad.state, w: bad.why || tr('wk.whyNone') });
    return tr('bg.idle');
  }
  const age = st.heartbeatAgeMs;
  if (age === null) return tr('bg.unknown', { v: st.unknownWhy || tr('bg.noheartbeat') });
  const secs = Math.round(age / 1000);
  const interrupted = (st.rows || []).filter(function (r) { return r.state === 'interrupted'; })[0];
  const stop = st.lastStop;
  if (stop && stop.reason) {
    return tr('bg.stopped', { v: secs + 's', w: stop.reason + (stop.detail ? ' (' + stop.detail + ')' : '') });
  }
  return tr('bg.stopped', { v: secs + 's', w: interrupted ? interrupted.why : tr('bg.nostop') });
}

function renderBgChip(st) {
  const chip = $('bg-chip');
  if (!chip) return;
  chip.className = 'chip';
  const text = bgLine(st);
  chip.textContent = text;
  chip.title = text;
  if (st && st.workerAlive) chip.classList.add('ok');
  else if (st && st.heartbeatAgeMs === null) chip.classList.add('warn');
  else chip.classList.add('bad');
}

async function refreshWorker() {
  let st = null;
  try { st = await ain.worker.state(); } catch (e) { st = { ok: false, unknownWhy: String(e && e.message || e) }; }
  S.worker = st;
  renderBgChip(st);
  /* الشاشة اللي مفتوحة بتتحدّث مع المؤشر، وإلا الكارت بيفضل على كلام قديم
     والمؤشر بيقول حاجة تانية. */
  if (S.screen === 'worker') renderWorker();
  return st;
}

function renderWorker() {
  const rows = $('wk-rows');
  const log = $('wk-log');
  const line = $('wk-line');
  const st = S.worker;
  if (!st) { line.textContent = tr('bg.unknown', { v: tr('bg.noanswer') }); return; }
  line.textContent = bgLine(st);
  /* الأزرار بتمشي على الحالة: مفيش «وقّف» ومفيش شغل، ومفيش «شغّل» والعامل
     شغال. زرار شغال في الحالة الغلط بيطلع سطر يبان كأنه عطل. */
  const stopBtn = $('btn-wk-stop');
  const startBtn = $('btn-wk-start');
  if (stopBtn) stopBtn.disabled = !st.runningNow;
  if (startBtn) startBtn.disabled = !!st.workerAlive;
  rows.textContent = '';
  (st.rows || []).forEach(function (r) {
    const row = document.createElement('div');
    row.className = 'obs-row';
    /* مفيش شرطة فاضية في صف: السطر لازم يقول حاجة. الصف اللي لسه شغّال بيقول
       «لسه شغّالة»، واللي مستني بيقول «مستنية دورها»، والوقت الناقص بيقول
       إنه ناقص بدل ما يبان كأنه صفر. */
    const when = r.startedAt ? new Date(r.startedAt).toLocaleString(S.lang === 'en' ? 'en-GB' : 'ar-EG') : tr('wk.whenUnknown');
    const t = document.createElement('div');
    t.className = 'obs-what';
    const why = r.why || (r.state === 'running' ? tr('wk.whyRunning')
      : r.state === 'waiting' ? tr('wk.whyWaiting') : tr('wk.whyNone'));
    t.textContent = r.kind + ' · ' + r.state + ' — ' + why + (r.source ? '  [' + r.source + ']' : '');
    const w = document.createElement('div');
    w.className = 'obs-when';
    w.textContent = when;
    row.appendChild(w); row.appendChild(t);
    rows.appendChild(row);
  });
  log.textContent = (st.log || []).join('\n') || tr('wk.nolog');
}

function renderChip() {
  const chip = $('status-chip');
  const st = S.status;
  chip.className = 'chip';
  if (!st) { chip.textContent = '…'; return; }
  if (st.phase === 'ready') { chip.textContent = tr('chip.ready', { v: labelFor(S.lang, st.model) }); chip.classList.add('ok'); chip.title = st.model ? st.model.path : ''; return; }
  if (st.phase === 'ready-to-start') { chip.textContent = tr('chip.readyToStart'); chip.classList.add('ok'); return; }
  if (st.phase === 'needs-model') { chip.textContent = tr('chip.needsModel'); chip.classList.add('warn'); return; }
  if (st.phase === 'needs-runner') { chip.textContent = tr('chip.needsRunner'); chip.classList.add('warn'); return; }
  if (st.phase === 'nothing-fits') { chip.textContent = tr('chip.nothingFits'); chip.classList.add('bad'); return; }
  chip.textContent = st.phase;
}

function renderAnswer(ex) {
  if (!ex) return;
  $('ask-empty').hidden = true;
  $('answer').hidden = false;
  /* dir=auto: نص محفوظ بلغة تانية (سؤال عربي وانت في الوضع الإنجليزي) بيتعرض
     باتجاهه هو، مش باتجاه الشاشة. */
  $('answer-q').dir = 'auto';
  $('answer-a').dir = 'auto';
  /* السؤال اللي هو معادلة بس بيتعرض بنفس ترتيب اللي كتبه (شمال ليمين)،
     عشان المعادلة ما تبانش معكوسة في السطر اللي فوق الإجابة. */
  const onlyExpr = /^[\s0-9٠-٩۰-۹()+\-*/×÷^.,٫٬]+$/.test(String(ex.question || '')) && /[+\-*/×÷^]/.test(String(ex.question || ''));
  $('answer-q').classList.toggle('is-expr', onlyExpr);
  $('answer-q').textContent = ex.question;
  $('answer-a').textContent = ex.answer;

  renderBasis(ex);

  const foot = $('answer-foot');
  foot.textContent = '';
  const when = document.createElement('span');
  when.textContent = new Date(ex.at).toLocaleString(S.lang === 'en' ? 'en-GB' : 'ar-EG');
  const model = document.createElement('span');
  model.textContent = ex.model ? tr('answer.model', { v: ex.model }) : tr('answer.noModel');
  foot.appendChild(when);
  foot.appendChild(model);
}

/* الأساس: كل صف نوعه معروف بيتعرض بشكله، وأي نوع جديد (مقاطع من الذاكرة،
   حركة حصلت) بيظهر باسمه من غير ما نلمس الشاشة. */
function renderBasis(ex) {
  const box = $('basis');
  const rows = $('basis-rows');
  const list = (ex.basis && ex.basis.length) ? ex.basis : (ex.working ? [{ kind: 'computation', detail: ex.working.expression, data: ex.working }] : []);
  if (!list.length) { box.hidden = true; return; }
  box.hidden = false;
  rows.textContent = '';
  list.forEach(function (row) {
    const el = document.createElement('div');
    el.className = 'basis-row';
    const label = document.createElement('div');
    label.className = 'basis-label';
    const known = tr('basis.' + row.kind);
    label.textContent = known === 'basis.' + row.kind ? (row.detail || row.kind) : known;
    el.appendChild(label);
    if (row.kind === 'computation' && row.data && row.data.lines) {
      const ol = document.createElement('ol');
      ol.className = 'working-steps';
      row.data.lines.forEach(function (line, idx) {
        const li = document.createElement('li');
        /* الرقم في شيب لوحده بدل نقطة القايمة: النقطة كانت بتطلع على الشمال
           («. ١.») في السطر العربي، والرقم لازم يبقى على يمين الخطوة. */
        const n = document.createElement('span');
        n.className = 'step-n';
        n.textContent = num(idx + 1);
        li.appendChild(n);
        /* المعادلة نفسها بتتقري من الشمال لليمين زي الحساب العربي المكتوب
           (٢٤٠ + ٦٠ = ٣٠٠)، والرقم في القايمة بيفضل على اليمين. من غير
           العزل ده السطر بيتقلب ويبان «٦٠ + ٢٤٠». */
        /* inline-block + LTR: الصندوق الذرّي بيعزل ترتيب المعادلة كلها، فالطرح
           ما بيتقلبش («١٠٠ − ٢٥ = ٧٥» مش «٧٥ = ٢٥ − ١٠٠»). bdi لوحدها ما كفتش. */
        const b = document.createElement('span');
        b.className = 'step-expr';
        b.setAttribute('dir', 'ltr');
        b.textContent = num(line.text);
        li.appendChild(b);
        ol.appendChild(li);
      });
      el.appendChild(ol);
      const foot = document.createElement('div');
      foot.className = 'working-foot';
      foot.textContent = row.data.exact
        ? tr('work.exact', { v: num(row.data.value) })
        : tr('work.approx', { v: num(row.data.value), f: num(row.data.fraction || '') });
      el.appendChild(foot);
    } else if (row.kind === 'confidence' && row.data && typeof row.data.value === 'number') {
      /* الرقم بأرقام لاتينية زي أي رقم بيتقارن، والوحدة جنبه. */
      const d = document.createElement('div');
      d.className = 'basis-detail';
      const v = document.createElement('span');
      v.className = 'conf-val';
      v.setAttribute('dir', 'ltr');
      v.textContent = String(row.data.value);
      const u = document.createElement('span');
      u.className = 'conf-unit';
      u.textContent = '  ' + (row.data.unit || '');
      d.appendChild(v); d.appendChild(u);
      el.appendChild(d);
    } else {
      const d = document.createElement('div');
      d.className = 'basis-detail';
      d.dir = 'auto';
      d.textContent = row.detail || '';
      el.appendChild(d);
    }
    rows.appendChild(el);
  });
}

function renderHistory() {
  const list = $('rail-list');
  if (!list) return;
  list.textContent = '';
  if (!S.history.length) {
    const d = document.createElement('div');
    d.className = 'rail-empty';
    d.textContent = tr('rail.empty');
    list.appendChild(d);
    return;
  }
  S.history.slice().reverse().forEach(function (ex) {
    const b = document.createElement('button');
    b.className = 'rail-item';
    b.type = 'button';
    const q = document.createElement('div'); q.className = 'rq'; q.dir = 'auto'; q.textContent = ex.question;
    const a = document.createElement('div'); a.className = 'ra'; a.dir = 'auto'; a.textContent = String(ex.answer || '').slice(0, 90);
    const tm = document.createElement('div'); tm.className = 'rt'; tm.textContent = new Date(ex.at).toLocaleString(S.lang === 'en' ? 'en-GB' : 'ar-EG');
    b.appendChild(q); b.appendChild(a); b.appendChild(tm);
    b.addEventListener('click', function () { renderAnswer(ex); });
    list.appendChild(b);
  });
}

/* الخطة على الجهاز: أول حاجة بنسألها. لو الجملة فيها فعل عين تعرفه، الشاشة
   بتعرض الخطة وتستنى الزر — ومابتسألش موديل. الموديل بيفضل للكلام: السؤال
   اللي مالوش فعل (اشرحلي، إيه الفرق بين...) بيروح للموديل زي الأول. */
async function planFirst(q) {
  let p = null;
  try { p = await ain.plan.ask(q); } catch (e) { p = null; }
  if (!p) return false;
  if (!p.ok && p.unclear === 'action') return false;   // مفيش فعل: ده كلام، مش طلب
  renderPlan(q, p);
  return true;
}

/* سطر الترجيع اللي بيتعرض على الكارت، قبل التنفيذ وبعده.
   المحرّك بيرجّع السطر كامل جاهز وبيبدأ بعلامته ("الترجيع:" / "To take it back:"),
   فمش بنحط العلامة تاني من عندنا: قبل كده كانت بتطلع مرتين، والكارت كان بيقول
   "To take it back: To take it back: ...". لو مفيش سطر من المحرّك، بنبنيه من
   القاعدتين. */
function undoLine(plan, lang) {
  const hint = plan && plan.undo && (lang === 'en' ? plan.undo.hint_en : plan.undo.hint_ar);
  if (hint) return hint;
  return t(lang, 'plan.undo') + ' ' + t(lang, 'plan.undoAfter');
}

function renderPlan(question, plan) {
  const box = $('answer');
  box.hidden = false;
  $('answer-q').textContent = question;
  $('answer-q').dir = 'auto';
  const a = $('answer-a');
  a.textContent = '';
  a.dir = 'auto';

  const head = document.createElement('div');
  head.className = 'plan-head';
  head.textContent = (S.lang === 'en' ? plan.message_en : plan.message_ar) || '';
  a.appendChild(head);

  const data = plan.plan || {};
  if (plan.ok && data.moves) {
    const list = document.createElement('div');
    list.className = 'plan-list';
    (data.steps || []).forEach(function (step) {
      const row = document.createElement('div');
      row.className = 'plan-row';
      const n = document.createElement('span'); n.className = 'plan-name'; n.textContent = step.name;
      const to = document.createElement('span'); to.className = 'plan-to'; to.textContent = step.relative;
      row.appendChild(n); row.appendChild(to);
      list.appendChild(row);
    });
    if (data.steps_cut) {
      const more = document.createElement('div');
      more.className = 'plan-row';
      more.textContent = tr('plan.more', { n: num(data.steps_cut) });
      list.appendChild(more);
    }
    a.appendChild(list);
    if (data.new_dirs && data.new_dirs.length) {
      const dirs = document.createElement('div');
      dirs.className = 'plan-dirs';
      dirs.textContent = tr('plan.newDirs', { n: num(data.new_dirs.length) }) + ' ' +
        data.new_dirs.join(S.lang === 'en' ? ', ' : '، ');
      a.appendChild(dirs);
    }
  }
  if (plan.ok && !data.moves) {
    const note = document.createElement('div');
    note.className = 'plan-dirs';
    note.textContent = tr('plan.readOnly');
    a.appendChild(note);
  }

  /* الترجيع بيتعرض قبل التأكيد، مش بعده: لازم يشوف إزاي يرجع قبل ما يعمل. */
  const undo = document.createElement('div');
  undo.className = 'plan-undo';
  undo.textContent = undoLine(plan, S.lang);
  a.appendChild(undo);

  const actions = document.createElement('div');
  actions.className = 'plan-actions';
  if (plan.ok) {
    const go = document.createElement('button');
    go.type = 'button';
    go.className = 'btn btn-primary';
    go.textContent = tr('plan.confirm');
    go.addEventListener('click', function () { applyPlan(plan); });
    actions.appendChild(go);
  }
  const no = document.createElement('button');
  no.type = 'button';
  no.className = 'btn btn-ghost';
  no.textContent = tr('plan.cancel');
  no.addEventListener('click', function () { $('answer').hidden = true; });
  actions.appendChild(no);
  a.appendChild(actions);

  $('basis').hidden = true;
  $('answer-foot').textContent = '';
}

async function applyPlan(plan) {
  const a = $('answer-a');
  const actions = a.querySelector('.plan-actions');
  if (actions) actions.remove();
  const run = document.createElement('div');
  run.className = 'plan-head';
  run.textContent = tr('plan.running');
  a.appendChild(run);
  let r = null;
  try { r = await ain.plan.apply(plan.apply_argv); } catch (e) { r = { ok: false, error: String(e && e.message || e) }; }
  run.remove();
  if (r && r.queued) {
    const q = document.createElement('div');
    q.className = 'plan-head';
    q.textContent = tr('plan.queued', { v: r.id });
    a.appendChild(q);
    await refreshWorker();
    return;
  }
  const done = document.createElement('div');
  done.className = 'plan-head';
  done.textContent = r && r.ok ? tr('plan.done') : tr('plan.failed', { v: (r && (r.error || r.code)) || '?' });
  a.appendChild(done);
  if (r && r.out) {
    const out = document.createElement('pre');
    out.className = 'plan-out';
    out.dir = 'auto';
    out.textContent = r.out;
    a.appendChild(out);
  }
  /* الترجيع بعد التنفيذ: أمر المحرّك نفسه، وزرار بينفّذه. */
  if (r && r.ok && r.undo) {
    const box = document.createElement('div');
    box.className = 'plan-actions';
    const back = document.createElement('button');
    back.type = 'button';
    back.className = 'btn';
    back.textContent = tr('plan.undoNow');
    back.addEventListener('click', async function () {
      back.disabled = true;
      const u = await ain.plan.apply(['do', 'undo', r.undo, '--yes']);
      toast(u && u.ok ? tr('plan.undone') : tr('plan.failed', { v: (u && (u.error || u.code)) || '?' }));
      back.remove();
    });
    box.appendChild(back);
    a.appendChild(box);
  }
}

async function ask() {
  if (S.busy) return;
  const q = $('q').value.trim();
  if (!q) { $('q').focus(); return; }
  S.busy = true;
  $('btn-ask').disabled = true;
  $('btn-ask').textContent = tr('ask.working');
  const slow = setTimeout(function () { toast(tr('ask.loading')); }, 2500);
  try {
    if (await planFirst(q)) return;
    const r = await ain.ask(q);
    if (!r || !r.ok) { toast(tr('toast.askFail', { v: (r && r.error) || '?' })); return; }
    renderAnswer(r.exchange);
    S.history.push(r.exchange);
    renderHistory();
    await refreshModel();
  } catch (e) {
    toast(tr('toast.askFail', { v: String(e && e.message || e) }));
  } finally {
    clearTimeout(slow);
    S.busy = false;
    $('btn-ask').disabled = false;
    $('btn-ask').textContent = tr('ask.btn');
  }
}

async function refreshModel() {
  try { S.status = await ain.model.status(); } catch (e) { S.status = null; }
  renderChip();
  refreshWorker();
  if (S.screen === 'settings') renderSettings();
}

async function refreshSettings() {
  try {
    const m = await ain.model.models();
    S.models = m;
    S.status = m.status;
  } catch (e) { S.models = null; }
  renderChip();
  renderSettings();
  if (S.info) {
    setBdi($('v-ver'), versionText(S.info));
    setBdi($('v-data'), S.info.userDir);
    showVersionMix(S.info);
  }
}

function renderSettings() {
  const st = S.status || {};
  const env = st.env || {};
  const model = st.model;
  $('v-model').textContent = model ? (labelFor(S.lang, model) + ' · ' + sizeText(model.bytes)) : '—';
  setBdi($('v-ram'), env.ramGb ? ramText(env.ramGb) : '—');
  setBdi($('v-disk'), env.freeBytes ? sizeText(env.freeBytes) : '—');
  setBdi($('v-dir'), st.modelDir || '—');

  /* «بيدخل على الجهاز؟» سؤال بيتحسب، مش بيتفترض: الموديل المختار ممكن يكون
     محتاج رام أكتر من اللي على الجهاز، والسطر ده أول مكان المفروض يقول كده. */
  const fit = $('v-fit');
  const needRam = Number((model && model.minRamGb) || 0);
  if (!model) fit.textContent = tr('chip.nothingFits');
  else if (env.ramGb && needRam > Number(env.ramGb)) fit.textContent = tr('fit.no', { g: ramText(needRam) });
  else fit.textContent = tr('fit.yes', { g: ramText(env.ramGb || '?') });

  const note = $('model-note');
  if (!model && st.need) {
    note.className = 'note warn';
    note.textContent = tr('model.need', { g: num(st.need.minRamGb), mb: num(mb(st.need.bytes)), ram: num(env.ramGb || '?') });
  } else if (!model) {
    note.className = 'note warn';
    note.textContent = tr('model.none');
  } else if (!st.onDisk) {
    note.className = 'note';
    note.textContent = tr('model.none');
  } else {
    note.className = 'note';
    note.textContent = (st.model && st.model.path) || '';
  }

  /* التنزيل اللي اتقطع بيبان: زر «كمّل» بدل «نزّل»، وكم نزل من كام. */
  const partial = Number(st.partialBytes || 0);
  $('btn-download').textContent = partial > 0 ? tr('btn.resume') : tr('btn.download');
  if (partial > 0 && !st.onDisk) {
    const pn = $('model-note');
    pn.className = 'note warn';
    pn.textContent = tr('model.partial', { mb: sizeText(partial), total: sizeText((model && model.bytes) || 0) });
  }

  const list = $('model-list');
  list.textContent = '';
  const manifest = (S.models && S.models.manifest && S.models.manifest.models) || {};
  Object.keys(manifest).forEach(function (id) {
    const m = manifest[id];
    const row = document.createElement('div');
    row.className = 'mrow' + (model && model.id === id ? ' is-chosen' : '');
    const left = document.createElement('div');
    const n = document.createElement('div'); n.className = 'mn'; n.textContent = labelFor(S.lang, m);
    const s = document.createElement('div'); s.className = 'ms';
    const fitsHere = !env.ramGb || !m.minRamGb || Number(m.minRamGb) <= Number(env.ramGb);
    const isActive = !!(model && model.id === id);
    bdiParts(s, [sizeText(m.bytes), m.quant || '', m.license || '', tr('row.ram', { g: ramText(m.minRamGb || 0) })]);
    left.appendChild(n); left.appendChild(s);
    /* «مختار» و«مش بيتحمل» ما ينفعوش مع بعض. لو ده الموديل الشغال وهو مش داخل
       على رام الجهاز، السطر بيقول الحقيقة: ده أصغر اللي في القايمة، ولسه مش
       داخل. */
    if (!fitsHere) {
      const warn = document.createElement('div');
      warn.className = 'mwarn';
      warn.textContent = isActive ? tr('row.activeNoFit') : tr('row.noFit');
      left.appendChild(warn);
    }
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.disabled = !fitsHere || isActive;
    if (!fitsHere) btn.title = tr('row.noFitTitle');
    btn.textContent = isActive ? tr('btn.chosen') : tr('btn.choose');
    btn.addEventListener('click', async function () {
      const fileName = (m.url || '').split('/').pop();
      await ain.model.choose(fileName);
      await refreshSettings();
      toast(tr('toast.saved'));
    });
    row.appendChild(left); row.appendChild(btn);
    list.appendChild(row);
  });
}

async function download() {
  $('modal-title').textContent = tr('modal.download');
  $('modal-text').textContent = tr('model.dl.start');
  $('modal-bar').style.width = '0%';
  $('modal').hidden = false;
  toast(tr('model.dl.start'));
  try {
    const r = await ain.model.download();
    if (!r || !r.ok) {
      /* رسالة القطع بتيجي من الموديل نفسه وهي اللي بتقول «دوس تاني وهو بيكمّل»،
         فبتتعرض زي ما هي بدل ما نلفّها في جملة تانية. */
      $('modal-text').textContent = (r && r.code === 'net' && r.message)
        ? r.message
        : tr('model.dl.fail', { v: (r && (r.message || r.code)) || '?' });
      await refreshModel();
      return;
    }
    $('modal-bar').style.width = '100%';
    $('modal-text').textContent = tr('model.dl.done');
    await refreshModel();
  } catch (e) {
    $('modal-text').textContent = tr('model.dl.fail', { v: String(e && e.message || e) });
  }
}

/* قراية المحرّك: أول حاجة بتتكتب على الشاشة إنها بتقرا، عشان الخانة ما تقفش
   على نقط من غير كلمة. ولو الطلب نفسه اتضرب (مش رجع بكود)، الخانة بتقول كده
   في جملة — ما بيفضلش فيها «…» أبداً. */
async function readEngine() {
  const out = $('engine-out');
  out.textContent = tr('engine.reading');
  let r = null;
  try { r = await ain.engine(); }
  catch (e) { out.textContent = tr('engine.fail', { v: String((e && e.message) || e) }); return; }
  const text = String((r && r.out) || '') + ((r && r.err) ? '\n' + r.err : '');
  if (text.trim()) { out.textContent = text; return; }
  out.textContent = r && r.error ? tr('engine.fail', { v: why(r) }) : tr('engine.empty', { v: why(r) });
}

/* خانة التحديث: كل سطر فيها بيقول حالة اتأكدت، مش حالة متوقعة. مفيش
   «جاري» من غير نتيجة، ومفيش «اتحدّث» قبل ما التبديل يحصل ويتأكد. */
/* رسالة الخطأ بلغة الواجهة: العملية الرئيسية بترجّع الاتنين، والشاشة بتختار.
   قبل كده كانت بتحط النص العربي زي ما هو في واجهة إنجليزية. */
/* Every error code the updater can return has an English sentence of its own.
   The English window never shows the old Arabic words, not even from a check
   record written by an older version. */
const WHY_EN = {
  NETWORK: 'could not reach the update feed',
  NO_FEED: 'no update feed is published yet',
  HTTP: 'the update server refused',
  BAD_MANIFEST: 'the update feed is not readable',
  NO_URL: 'there is no update file to download',
  NO_ASSETS: 'this release has no per-file files, so there is no delta',
  NO_LOCAL_MANIFEST: 'the installed copy has no file list to compare against',
  NO_FILES: 'no file changed in this version',
  MISSING_FILE: 'the release does not publish a file the update needs',
  DISK: 'there is not enough free space for the update',
  STAGE_COPY: 'copying the installed files to the staging folder failed',
  STAGE_WRITE: 'writing the downloaded files into the staging folder failed',
  NO_PLAN: 'there is no update plan',
  SIZE: 'the downloaded size does not match the feed',
  HASH: 'the downloaded file does not match its sha256',
  RENAME: 'the download could not be finished on disk',
  UNZIP: 'the downloaded file could not be unpacked',
  NOT_INSTALLED: 'Ain is not running from an installed copy, so it cannot update itself',
  NO_FILE: 'no update file was downloaded',
  NO_APP_DIR: 'the update file has no app folder',
  STAGED_VERIFY: 'the unpacked copy did not check out',
  NO_PACKAGE: 'the update file has no package.json',
  BAD_PACKAGE: 'the update package.json is not readable',
  VERSION_MISMATCH: 'the update file is not the version the feed promised',
  NO_MANIFEST: 'the update file has no file list',
  MANIFEST_VERSION: 'the file list and the version inside the update disagree',
  MISSING_FILE: 'the update file is missing a file the list names',
  SIZE_MISMATCH: 'a file in the update has the wrong size',
  HASH_MISMATCH: 'a file in the update does not match its sha256',
  NO_LIVE_APP: 'there is no app folder to replace',
  NO_STAGE: 'there is no unpacked copy waiting',
  HELPER_DIR: 'the swap helper could not be written',
  COPY_FAILED: 'the swap helper could not be copied',
  SPAWN_FAILED: 'the swap helper did not start'
};

function why(r) {
  if (!r) return '?';
  if (S.lang === 'en') {
    if (r.error_en) return String(r.error_en);
    if (r.code && WHY_EN[r.code]) return WHY_EN[r.code];
    if (!r.error) return String(r.code || '?');
    return 'the updater gave code ' + (r.code || '?');
  }
  return String(r.error || r.code || '?');
}

function setUpdNote(text, warn) {
  const n = $('upd-note');
  if (!n) return;
  n.className = warn ? 'note warn' : 'note';
  n.textContent = text || '';
}

async function checkUpdate() {
  setUpdNote(tr('upd.checking'));
  const btn = $('btn-get');
  if (btn) btn.hidden = true;
  const r = await ain.update.check();
  setBdi($('v-upd'), new Date().toLocaleString(S.lang === 'en' ? 'en-GB' : 'ar-EG'));
  if (!r || !r.ok) {
    if (r && r.code === 'NO_FEED') { setUpdNote(tr('upd.noFeed'), true); return; }
    setUpdNote(tr('upd.fail', { v: why(r) }), true);
    return;
  }
  if (r.state === 'current') { setUpdNote(tr('upd.current', { v: r.current })); return; }
  const extra = r.update && r.update.notes ? ' ' + r.update.notes : '';
  setUpdNote(tr('upd.newer', { v: r.update.version, cur: r.current }) + extra);
  if (btn) btn.hidden = false;
}

/* التنزيل: الفرق الأول. لو مش قادر، بنقول السبب قبل أي بايت، وبنوري الملف
   الكامل كطريق تاني — مفيش تنزيل بيبدأ وبعدين يقول فشل. */
async function downloadUpdate(mode) {
  const btn = $('btn-get');
  const full = $('btn-get-full');
  const how = mode === 'full' ? 'full' : 'delta';
  if (btn) btn.disabled = true;
  if (full) full.disabled = true;
  setUpdNote(how === 'full' ? tr('upd.downloading', { pct: 0, mb: 0, total: '?' }) : tr('upd.preparing'));
  const off = ain.update.onProgress(function (p) {
    const total = Number((p && p.total) || 0);
    const got = Number((p && p.got) || 0);
    const pct = total ? Math.floor(got * 100 / total) : 0;
    setUpdNote(tr('upd.downloading', { pct: pct, mb: sizeText(got), total: total ? Math.round(total / 1048576) : '?' }));
  });
  let r;
  try { r = await ain.update.download(how); }
  catch (e) { r = { ok: false, error: String(e && e.message || e) }; }
  finally { off(); if (btn) btn.disabled = false; if (full) full.disabled = false; }
  if (!r || !r.ok) {
    setUpdNote(tr('upd.downloadFail', { v: why(r) }), true);
    /* الرفض جاي من الخطة: الملف الكامل هو البديل، ومش بنخبّيه. */
    if (r && r.canFull && full) { full.hidden = false; if (btn) btn.hidden = true; }
    return;
  }
  setUpdNote(tr('upd.verified') + ' ' + tr('upd.staged', { n: num(r.files || 0), h: num(r.hashed || 0) }));
  if (btn) btn.hidden = true;
  if (full) full.hidden = true;
  const ab = $('btn-apply');
  if (ab) ab.hidden = false;
}

/* التثبيت بيقفل البرنامج: المساعد بيستنى العملية تقفل، بيبدّل، وبيعيد الفتح.
   الشاشة بتقول ده قبل ما يحصل، مش بعده. */
async function applyUpdate() {
  setUpdNote(tr('upd.applying'));
  let r;
  try { r = await ain.update.apply(); }
  catch (e) { r = { ok: false, error: String(e && e.message || e) }; }
  if (!r || !r.ok) setUpdNote(tr('upd.applyFail', { v: (r && (r.error || r.code)) || '?' }), true);
}

/* آخر فحص اتسجل عند الفتح: بيتعرض زي ما هو، من غير ما يدّعي إنه فحص جديد. */
async function renderLastCheck() {
  let l = null;
  try { l = await ain.update.last(); } catch (e) { l = null; }
  if (!l || !l.at) return;
  const when = new Date(l.at).toLocaleString(S.lang === 'en' ? 'en-GB' : 'ar-EG');
  setBdi($('v-upd'), when);
  if (l.state === 'newer' && l.latest) {
    setUpdNote(tr('upd.newer', { v: l.latest, cur: (S.info && S.info.version) || '?' }));
    const g = $('btn-get');
    if (g) g.hidden = false;
    return;
  }
  if (l.state === 'current') { setUpdNote(tr('upd.current', { v: (S.info && S.info.version) || '?' })); return; }
  if (l.state === 'error') { setUpdNote(tr('upd.fail', { v: why(l) }), true); }
}

/* اللي حصل في التحديث الماضي، زي ما النسخة الشغالة شافته بنفسها. */
async function renderUpdateStatus() {
  let r = null;
  try { r = await ain.update.status(); } catch (e) { r = null; }
  /* البرنامج بيرجّع { detail: ... } من ipc، فبنفكها هنا بدل ما الشاشة تفضل فاضية. */
  if (r && r.detail) r = r.detail;
  if (!r || !r.result) { await renderLastCheck(); return; }
  if (r.result === 'rollback') {
    setUpdNote(tr('upd.rolledBack', { v: r.from || '?', why: r.detail || r.code || '' }), true);
    return;
  }
  if (r.result === 'fail') {
    if (r.code === 'VERSION_UNCHANGED') { setUpdNote(tr('upd.unchanged', { v: (S.info && S.info.version) || '?' }), true); return; }
    setUpdNote(tr('upd.applyFail', { v: (r.code || '') + (r.detail ? ': ' + r.detail : '') }), true);
    return;
  }
  if (r.result === 'ok') setUpdNote(tr('upd.confirmed', { v: r.to || (S.info && S.info.version) || '?' }));
}

/* المرصد: بيعرض اللي اتسجل، وما بيعملش حاجة. كل سطر: الوقت، النوع، الرقم
   بمدخلاته، والتفصيل. */
async function renderObserve() {
  const list = $('obs-list');
  if (!list) return;
  const hint = $('obs-hint');
  if (hint) hint.textContent = tr('obs.hint');
  let rows = [];
  try { rows = await ain.observe(60); } catch (e) { rows = []; }
  list.textContent = '';
  if (!rows || !rows.length) {
    const e = document.createElement('div');
    e.className = 'note';
    e.textContent = tr('obs.empty');
    list.appendChild(e);
    return;
  }
  rows.forEach(function (r) {
    const row = document.createElement('div');
    row.className = 'obs-row';
    const when = document.createElement('div');
    when.className = 'obs-time';
    when.textContent = new Date(r.at).toLocaleString(S.lang === 'en' ? 'en-GB' : 'ar-EG');
    const kind = document.createElement('div');
    kind.className = 'obs-kind';
    const klabel = tr('obs.kind.' + r.kind);
    kind.textContent = (klabel === 'obs.kind.' + r.kind) ? r.kind : klabel;
    const what = document.createElement('div');
    what.className = 'obs-what';
    if (r.measure && r.measure.name) {
      /* الرقم هنا بأرقام لاتينية زي اللي في JSON على نفس السطر، عشان يتقرأ
         ويتقارن. num() بتحوّل لأرقام عربية، وده صح في الكلام ومش صح في سطر
         بيتقارن باللي مكتوب في الملف. وكل جزء في span لوحده. */
      const v = (r.measure.value === null || r.measure.value === undefined) ? '—' : String(r.measure.value);
      const parts = [
        ['obs-mname', r.measure.name],
        ['obs-eq', ' = '],
        ['obs-val', v],
        ['obs-unit', r.measure.unit ? ' ' + r.measure.unit : ''],
        ['obs-inp', r.measure.inputs ? '   ' + JSON.stringify(r.measure.inputs) : '']
      ];
      parts.forEach(function (pair) {
        const sp = document.createElement('span');
        sp.className = pair[0];
        sp.textContent = pair[1];
        what.appendChild(sp);
      });
    } else {
      what.textContent = r.detail || '—';
    }
    row.appendChild(when); row.appendChild(kind); row.appendChild(what);
    list.appendChild(row);
  });
}

function bind() {
  const wkStop = $('btn-wk-stop');
  if (wkStop) wkStop.addEventListener('click', async function () {
    const r = await ain.worker.stop();
    toast(r && r.ok ? tr('bg.stopped', { v: '0s', w: 'you stopped it' }) : (r && (r.error_en || r.code) || '?'));
    refreshWorker();
  });
  const wkStart = $('btn-wk-start');
  if (wkStart) wkStart.addEventListener('click', async function () { await ain.worker.start(); refreshWorker(); });
  setInterval(refreshWorker, 5000);
  if (ain.onNav) ain.onNav(function (screen) { go(screen); });
  document.querySelectorAll('.steps .tbtn').forEach(function (b) {
    b.addEventListener('click', function () { go(b.getAttribute('data-screen')); });
  });
  $('btn-ask').addEventListener('click', ask);
  const getBtn = $('btn-get');
  if (getBtn) getBtn.addEventListener('click', function () { downloadUpdate('delta'); });
  const fullBtn = $('btn-get-full');
  if (fullBtn) fullBtn.addEventListener('click', function () { downloadUpdate('full'); });
  const applyBtn = $('btn-apply');
  if (applyBtn) applyBtn.addEventListener('click', applyUpdate);
  $('q').addEventListener('keydown', function (e) {
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); ask(); }
  });
  $('btn-clear').addEventListener('click', async function () {
    await ain.clearHistory();
    S.history = [];
    renderHistory();
    $('answer').hidden = true;
    $('ask-empty').hidden = false;
    toast(tr('toast.cleared'));
  });
  $('btn-pg-open').addEventListener('click', pgOpen);
  $('btn-pg-refresh').addEventListener('click', pgRefresh);
  $('btn-pg-plan').addEventListener('click', pgPlan);
  $('btn-pg-do').addEventListener('click', pgDo);
  $('btn-pg-close').addEventListener('click', pgClose);
  $('btn-fl-search').addEventListener('click', flSearch);
  $('btn-fl-recent').addEventListener('click', flRecent);
  $('btn-fl-index').addEventListener('click', flIndex);
  $('btn-fl-status').addEventListener('click', flStatus);
  $('btn-mc-find').addEventListener('click', mcList);
  $('btn-mc-all').addEventListener('click', mcAll);
  $('btn-mc-refresh').addEventListener('click', mcRefresh);
  $('btn-mc-status').addEventListener('click', mcStatus);
  $('mc-words').addEventListener('keydown', function (e) {
    if (e.key === 'Enter') { e.preventDefault(); mcList(); }
  });
  $('fl-words').addEventListener('keydown', function (e) {
    if (e.key === 'Enter') { e.preventDefault(); flSearch(); }
  });
  $('btn-download').addEventListener('click', download);
  $('btn-pick-dir').addEventListener('click', async function () { await ain.model.pickDir(); await refreshSettings(); });
  $('btn-stop').addEventListener('click', async function () { await ain.model.stop(); await refreshModel(); });
  $('btn-engine').addEventListener('click', readEngine);
  $('btn-update').addEventListener('click', checkUpdate);
  $('btn-open-data').addEventListener('click', function () { ain.openData(); });
  $('modal-close').addEventListener('click', function () { $('modal').hidden = true; });

  ain.model.onProgress(function (pr) {
    const pct = pr.pct !== undefined ? pr.pct : Math.round((pr.received || 0) / (pr.total || 1) * 100);
    $('modal-bar').style.width = pct + '%';
    $('modal-text').textContent = tr('model.dl.progress', {
      what: pr.what === 'runner' ? 'llama.cpp' : 'model',
      pct: pct, mb: mb(pr.received), total: mb(pr.total)
    });
  });
}

/* نسختين في نفس الوقت: الملفات اللي على الديسك اتغيّرت (تحديث نزل وهو شغال)
   والنافذة دي لسه شغالة من النسخة القديمة. اللي بيحصل بعدها: الأزرار اللي
   بتكلّم العملية الرئيسية ترفض، والنسخة اللي على الشاشة تبقى غلط. بنقولها
   بكلام واضح بدل ما نسيب زرار يفشل. */
function versionText(info) {
  const running = String((info && info.version) || '');
  const files = String((info && info.uiVersion) || '');
  if (running && files && running !== files) return tr('mix.version', { running: running, files: files });
  return running;
}

function showVersionMix(info) {
  const running = String((info && info.version) || '');
  const files = String((info && info.uiVersion) || '');
  const banner = $('mix-banner');
  const mixed = Boolean(running && files && running !== files);
  if (banner) {
    banner.hidden = !mixed;
    banner.textContent = mixed ? tr('mix.banner', { running: running, files: files }) : '';
  }
  ['btn-update', 'btn-get', 'btn-apply'].forEach(function (id) {
    const b = $(id);
    if (!b) return;
    b.disabled = mixed;
    b.title = mixed ? tr('mix.banner', { running: running, files: files }) : '';
  });
}

async function boot() {
  bind();
  S.info = await ain.info();
  renderUpdateStatus();
  S.settings = await ain.getSettings();
  S.lang = S.settings.lang === 'en' ? 'en' : 'ar';
  applyLang();
  await refreshModel();
  const h = await ain.history();
  S.history = (h && h.items) || [];
  renderHistory();
  /* اللي اتسأل قبل كده هو اللي بيفتح: البرنامج بيفتح على آخر سؤال زي ما سابو،
     مش على شاشة فاضية كل مرة. ده معنى إن السؤال بيتحفظ. */
  if (S.history.length) renderAnswer(S.history[S.history.length - 1]);
  if (S.info) {
    setBdi($('v-ver'), versionText(S.info));
    setBdi($('v-data'), S.info.userDir);
  }
  go('ask');
  $('q').focus();
}

document.addEventListener('DOMContentLoaded', boot);
