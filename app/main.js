'use strict';
/* عين — العملية الرئيسية. كل حاجة محلية: مفيش سيرفر، مفيش تليمتري، مفيش نت غير
   لما محمد يدوس «نزّل» أو «شوف تحديث».

   النافذة دي غلاف. الحساب والحكم مش هنا: ain.py هو المحرّك، والنافذة بتناديه
   كعملية منفصلة زي ما ain win بيعمل، فمفيش نسخة تانية من أي منطق. الحاجة
   الوحيدة اللي النافذة بتحسبها بنفسها هي الحساب (app/math.js) لأن الرقم اللي
   بيتعرض على الشاشة لازم يتعرض مع خطواته. */

const { app, BrowserWindow, ipcMain, dialog, shell, Menu, Tray, nativeImage, Notification } = require('electron');
const path = require('path');
const fs = require('fs');
const os = require('os');
const { spawn } = require('child_process');
const storeMod = require('./store');
const localmodel = require('./localmodel');
const updater = require('./updater');
const delta = require('./delta');
const math = require('./math');
const basisMod = require('./basis');
const engineMod = require('./engine');
const modelmsg = require('./modelmsg');
const observeMod = require('./observe');
const confidenceMod = require('./confidence');
const agentMod = require('./agent');

app.setName('Ain');
app.disableHardwareAcceleration();
app.commandLine.appendSwitch('disable-gpu');
app.commandLine.appendSwitch('disable-gpu-compositing');
app.commandLine.appendSwitch('disable-http-cache');

const USER_DIR = app.getPath('userData');
const LOG_FILE = path.join(USER_DIR, 'startup.log');
const UI_DIR = path.join(__dirname, 'ui');
const UI_FILES = ['index.html', 'app.js', 'ui.css', 'theme.css', 'i18n.js'];
const ROOT = path.join(__dirname, '..');
const PY = process.env.AIN_PYTHON || (process.platform === 'win32' ? 'python' : 'python3');

let win = null;
let uiProblems = [];
/* الخلفية: النافذة تقفل، العملية تفضل. الحالة دي بتتحفظ هنا عشان الشاشة
   تقدر تقول إنها متوصّلة بعملية شغالة، مش بادئة من الأول. */
let tray = null;
let quitting = false;
let agentChild = null;
/* origin: 'spawned' يعني النافذة دي هي اللي شغّلت العميل (بداية جديدة)،
   و'existing' يعني كان فيه عميل شغال قبلها وهي اتوصّلت بيه. الشكلين لازم
   يبانوا مختلفين على الشاشة، مش نفس الكلام. */
let agentInfo = { attached: false, origin: '', state: null, queued: null, error: '' };
/* أيقونة التراي: 32×32، مش ملف على الديسك عشان ما يضيعش في النسخة. */
const TRAY_PNG = 'iVBORw0KGgoAAAANSUhEUgAAACAAAAAgCAYAAABzenr0AAABB0lEQVR4nNVXQRKCMAxMHe76Ov2FvkV+Ia+TF+DBgYlAk902oOYGpLvbZtsGkS9HYgccr+fB+t63HYUJJ3vEpULcJJaYFXLYkhzByAqIIEewVgVEknuYi/qg5M/7Y/HudLu44+ae+HhAyNeIWSFaROOiEcTzXGRFJg9Ys2fIkXGay9yGe0QSKZ+9XmI0T0ffdgn2gAc4vmPLZZagtPYMDu0Bz9mI86sERMf/CfB8EWpCtp4lOI3Iez8yN+DaUcvOfLwPpkthi6NYxD6ERFQJ2GayJjQXZMJSLyDj6Iakth8wGxJURE4I04iYAlARTOQ8lvVApCktLNOEESI8jN//NWOF7HmehMQL0pqHMwXajQwAAAAASUVORK5CYII=';

function log(m) {
  try {
    fs.mkdirSync(USER_DIR, { recursive: true });
    fs.appendFileSync(LOG_FILE, new Date().toISOString() + '  ' + m + '\n', 'utf8');
  } catch (e) {}
}

const store = storeMod.createStore({ dir: USER_DIR });
/* المرصد: سطر لكل حاجة عين شافتها أو قررتها، بالرقم اللي وراها. */
const OBS_FILE = path.join(USER_DIR, 'observations.jsonl');
/* المحرّك بيقرا مكان ده عشان ملف المرصد يبقى ملف واحد للطرفية وللنافذة.
   بنكتبه بدل ما المحرّك يخمّن قواعد تسمية إلكترون، لأن التخمين الغلط معناه
   ملفين وستريم مقطوع. */
function recordAppHome() {
  try {
    const home = process.env.AIN_HOME || path.join(os.homedir(), '.ain');
    fs.mkdirSync(home, { recursive: true });
    fs.writeFileSync(path.join(home, 'app-home.txt'), USER_DIR, 'utf8');
  } catch (e) { log('app home not recorded: ' + e.message); }
}
const observer = observeMod.createObserver({ file: OBS_FILE, maxLines: 5000 });

function settings() { return store.settings(); }

/* ---------- الموديل ---------- */
let llmCache = { key: '', inst: null };
function llm() {
  const s = settings();
  const key = String(s.modelDir || '');
  if (llmCache.inst && llmCache.key === key) return llmCache.inst;
  const inst = localmodel.createLocalModel({
    dir: path.join(__dirname, 'vendor', 'llm'),
    dataDir: USER_DIR,
    modelDir: key,
    ramGb: Math.round(os.totalmem() / 1073741824),
    cpuCount: (os.cpus() || []).length || 4,
    log: function (m) { log('llm: ' + m); },
    stub: process.env.AIN_LLM_STUB ? function () { return process.env.AIN_LLM_STUB; } : null
  });
  try { inst.setChosen(s.model && s.model.fileName ? s.model : null); } catch (e) {}
  llmCache = { key: key, inst: inst };
  return inst;
}

function send(channel, payload) {
  if (win && !win.isDestroyed()) { try { win.webContents.send(channel, payload); } catch (e) {} }
}

/* ---------- المحرّك: ain.py كعملية منفصلة ---------- */
/* المحرّك بيتحدد مرة واحدة: مضمّن جوه النسخة، أو جنب app/ في التطوير، أو
   مش موجود خالص — والتالت بيقال بالاسم بدل ما ننادي مسار مستحيل. */
function updaterDir() { return app.isPackaged ? process.resourcesPath : path.join(ROOT, 'resources'); }

/* فحص التحديث عند الفتح: مرة كل ٢٤ ساعة، في الخلفية، ونتيجته بتتسجل.
   مفيش تنزيل ولا تثبيت من نفسه — الفحص بيقول، والقرار لمحمد. */
async function launchUpdateCheck() {
  try {
    const dir = updaterDir();
    if (app.isPackaged) updater.cleanupStaging(path.dirname(process.resourcesPath));
    const last = updater.readLast(dir);
    if (!updater.shouldCheckOnLaunch(last, Date.now(), 24)) return;
    const r = await updater.check({ current: app.getVersion() });
    updater.writeLast(dir, r.ok ? { state: r.state, latest: r.latest } : { state: 'error', code: r.code, error: r.error });
    try {
      observer.record('update.check', 'feed', {
        name: 'update.newer', value: r.ok ? (r.state === 'newer' ? 1 : 0) : null, unit: '1 = a newer version exists',
        inputs: { current: app.getVersion(), latest: (r.ok && r.latest) || '', code: (r.ok ? '' : (r.code || '')) }
      }, r.ok ? r.state : (r.error || ''));
    } catch (e) {}
    log('launch update check: ' + (r.ok ? r.state : (r.code || 'error')));
  } catch (e) { log('launch update check failed: ' + e.message); }
}

function engine() { return engineMod.resolveEngine(__dirname); }

function runAin(args, timeoutMs) {
  const eng = engine();
  const lang = settings().lang === 'en' ? 'en' : 'ar';
  const interp = engineMod.resolveInterpreter(__dirname);
  if (!eng.script) {
    return Promise.resolve({
      ok: false, code: 'no-engine',
      error: lang === 'en'
        ? 'The engine is not bundled with this build, so this panel cannot read it. Ask is not affected.'
        : 'المحرّك مش مضمّن في النسخة دي، فالخانة دي مش هتقدر تقرا حالته. شاشة اسأل مش متأثرة.'
    });
  }
  return new Promise(function (resolve) {
    /* المحرّك بيسجّل في نفس ملف المرصد اللي الشاشة بتقراه، مش في ملف تاني. */
    const env = Object.assign({}, process.env, { AIN_LANG: lang, AIN_OBS_FILE: OBS_FILE, AIN_SURFACE: 'app' });
    let out = '', err = '', done = false;
    let p;
    try {
      /* بايثون المضمّن أولًا؛ لو مش موجود (نسخة تطوير) بنستخدم اللي على الجهاز. */
      p = spawn(interp.exe || PY, [eng.script].concat(args), { cwd: eng.dir, env: env, windowsHide: true });
    } catch (e) {
      return resolve({ ok: false, code: 'spawn', error: String(e && e.message || e) });
    }
    const timer = setTimeout(function () {
      if (!done) { done = true; try { p.kill(); } catch (e) {} resolve({ ok: false, code: 'timeout', error: 'الأمر خد وقت أطول من اللازم', out: out, err: err }); }
    }, timeoutMs || 20000);
    p.stdout.on('data', function (d) { out += d.toString('utf8'); });
    p.stderr.on('data', function (d) { err += d.toString('utf8'); });
    p.on('error', function (e) {
      if (done) return;
      done = true; clearTimeout(timer);
      const why = String(e && e.message || e);
      const none = interp.where === 'system';
      resolve({ ok: false, code: 'spawn',
        error: none
          ? (lang === 'en'
              ? 'This build has no bundled Python and none was found on the machine (' + why + ').'
              : 'النسخة دي مفيهاش بايثون مضمّن، ومفيش بايثون على الجهاز (' + why + ').')
          : (lang === 'en' ? 'Could not start the bundled Python: ' : 'مش قادر أشغّل بايثون المضمّن: ') + why });
    });
    p.on('close', function (code) {
      if (done) return;
      done = true; clearTimeout(timer);
      resolve({ ok: code === 0, code: code, out: out, err: err });
    });
  });
}

/* ---------- السؤال ---------- */
function systemPrompt(lang, working) {
  const base = lang === 'en'
    ? 'You are Ain, a local assistant. Answer in English, plainly, in at most six short sentences. If you are not sure, say so. Never invent facts, numbers or citations.'
    : 'انت «عين»، مساعد محلي على جهاز صاحبه. رد بالمصري، بجمل قصيرة، ست جمل بالكتير. لو مش متأكد قول إنك مش متأكد. ممنوع تألّف معلومة أو رقم أو مصدر.';
  if (!working) return base;
  return base + (lang === 'en'
    ? ' The app already computed this expression exactly: ' + working.expression + ' = ' + working.value + '. Use that number exactly as given. Do not recompute it and do not change it.'
    : ' التطبيق حسب المعادلة دي بالظبط: ' + working.expression + ' = ' + working.value + '. استخدم الرقم ده زي ما هو. ممنوع تعيد حسابه أو تغيّره.');
}

function workingLines(working, lang) {
  if (!working) return [];
  const opWord = { '+': '+', '-': '−', '*': '×', '/': '÷', '^': '^', neg: lang === 'en' ? 'negate' : 'سالب' };
  return working.steps.map(function (s) {
    if (s.op === 'neg') return { text: (lang === 'en' ? '−(' : '−(') + s.a + ') = ' + s.result, exact: s.exact };
    return { text: s.a + ' ' + (opWord[s.op] || s.op) + ' ' + s.b + ' = ' + s.result, exact: s.exact };
  });
}

async function handleAsk(req) {
  const q = String((req && req.question) || '').trim();
  const lang = settings().lang === 'en' ? 'en' : 'ar';
  if (!q) return { ok: false, error: lang === 'en' ? 'Type a question first.' : 'اكتب سؤال الأول.' };

  const working = math.findExpression(q);
  const lines = workingLines(working, lang);
  const st0 = llm().status();

  let answer = '';
  let modelUsed = '';
  let modelError = '';

  /* السؤال اللي هو معادلة بس بيتجاوب من الحساب، من غير موديل — وده اللي
     بيخلّي الشاشة مفيدة في أول يوم قبل ما ينزّل ٤ جيجا. */
  if (working && working.operations > 0 && q.replace(working.expression, '').replace(/[؟?،,.\s]/g, '').length < 3) {
    answer = lang === 'en' ? 'The result is ' + working.value + '.' : 'الناتج ' + working.value + '.';
  }

  if (!answer) {
    if (!st0.model) {
      answer = lang === 'en'
        ? 'No model is installed yet, so I can only compute. Open Settings to see which model fits this machine and its size.'
        : 'مفيش موديل متسطّب لسه، فأنا بحسب بس. افتح الإعدادات تشوف الموديل اللي بيدخل على الجهاز ده وحجمه.';
    } else {
      send('ask:progress', { stage: st0.ready ? 'thinking' : 'loading-model', model: st0.model.label_en || st0.model.label });
      try {
        const r = await llm().complete(q, { system: systemPrompt(lang, working), maxTokens: 700 });
        answer = String(r.text || '').trim();
        modelUsed = lang === 'en' ? (st0.model.label_en || st0.model.label) : st0.model.label;
      } catch (e) {
        modelError = modelmsg.say(e && e.code, lang, String(e && e.message || e));
        log('ask failed: ' + modelError);
        answer = lang === 'en'
          ? 'The model did not answer: ' + modelError + '. The computation above, if any, still stands.'
          : 'الموديل مردّش: ' + modelError + '. الحساب اللي فوق، لو موجود، لسه صح.';
      }
    }
  }

  /* الرد بيتخزن مع أساسه: الحساب اللي اتعمل هنا، والموديل اللي كتب الكلام.
     المكانين التانيين (مقاطع من الذاكرة، وحركات حصلت) بيتضافوا هنا بعد كده
     بنفس الشكل، من غير ما الشاشة تتغيّر. */
  /* الثقة: رقم من حاجات محسوبة، أو مفيش رقم خالص. بتتحسب قبل ما تتسجل. */
  let conf = null;
  try { conf = confidenceMod.confidence({ working: working, memory: null, coverage: null }); } catch (e) { conf = null; }

  try {
    observer.record('ask.route', q.slice(0, 80),
      observeMod.routeMeasure(q, working && working.expression, !!modelUsed),
      'model=' + (modelUsed || 'none') + (modelError ? ' error=' + modelError : ''));
    if (st0.model) {
      observer.record('model.fit', st0.model.id || st0.model.fileName || 'model',
        observeMod.modelFitMeasure({ ramGb: Math.round(os.totalmem() / 1073741824), freeBytes: localmodel.freeBytes(USER_DIR) }, st0.model, st0.reason || ''),
        st0.model.label || '');
    }
    /* الثقة بتتسجل لما تكون فيه حقيقة تتقاس، وبتتسجل إنها مش موجودة لما لأ. */
    if (conf) {
      observer.record('answer.confidence', q.slice(0, 60),
        { name: 'answer.confidence', value: conf.value, unit: conf.unit, inputs: conf.inputs }, '');
    } else {
      observer.record('answer.confidence', q.slice(0, 60), null, 'no honest measure: no computation, no evidence');
    }
  } catch (e) { log('observe failed: ' + e.message); }

  const basis = basisMod.buildBasis({ working: working, lines: lines, modelLabel: modelUsed, confidence: conf });
  const rec = store.addExchange({ question: q, answer: answer, model: modelUsed, lang: lang, basis: basis });
  send('ask:progress', { stage: 'done' });
  return { ok: true, exchange: rec, model: st0.model, modelError: modelError };
}

/* ---------- واجهة المستخدم ---------- */
function checkUiFiles() {
  const problems = [];
  UI_FILES.forEach(function (f) {
    const p = path.join(UI_DIR, f);
    try { if (!fs.statSync(p).size) problems.push(f + ' (فاضي)'); }
    catch (e) { problems.push(f + ' (ناقص)'); }
  });
  return problems;
}

function showFailurePage(title, detail) {
  const html = '<!doctype html><meta charset="utf-8"><body style="font:14px system-ui;padding:28px;direction:rtl">' +
    '<h2>' + String(title) + '</h2><p>' + String(detail) + '</p>' +
    '<p>الملفات المطلوبة في: ' + UI_DIR + '</p></body>';
  if (win && !win.isDestroyed()) win.loadURL('data:text/html;charset=utf-8,' + encodeURIComponent(html));
}

/* ---------- الخلفية ---------- */
/* محمد طلب إن عين تكمّل والنافذة مقفولة. العملية اللي بتكمّل هي agent.js،
   والنافذة عميل عليها. مفيش watchdogs: لو العملية وقعت، عين ما بتحاولش تصلّح
   نفسها لوحدها - التراي بيعرض «رجّع العميل»، وهو اللي بيقرر. ده مكتوب في
   الإعدادات كمان، مش سايبينه للتخمين. */

function label(ar, en) { return settings().lang === 'en' ? en : ar; }

function refreshAgentInfo(cb) {
  agentMod.liveAgent(USER_DIR, function (found) {
    if (!found) {
      agentInfo = { attached: false, origin: agentInfo.origin, state: null,
        queued: agentMod.readQueuedPlan(USER_DIR), error: agentInfo.error };
      if (cb) cb(agentInfo);
      return;
    }
    agentInfo = { attached: true, origin: agentInfo.origin || 'existing', state: found.state || null,
      queued: (found.state && found.state.queued) || agentMod.readQueuedPlan(USER_DIR), error: '' };
    if (cb) cb(agentInfo);
  });
}

function spawnAgent() {
  if (agentChild && agentChild.pid && agentMod.pidAlive(agentChild.pid)) return agentChild;
  const script = path.join(__dirname, 'agentd.js');
  if (!fs.existsSync(script)) { agentInfo.error = 'agentd.js is missing'; log('agent: ' + agentInfo.error); return null; }
  try {
    agentChild = spawn(process.execPath, [script, '--home', USER_DIR, '--version', app.getVersion()], {
      detached: true,
      stdio: 'ignore',
      env: Object.assign({}, process.env, { ELECTRON_RUN_AS_NODE: '1' })
    });
    agentChild.unref();
    log('agent: spawned pid=' + agentChild.pid);
    return agentChild;
  } catch (e) {
    agentInfo.error = (e && e.message) || String(e);
    log('agent: spawn failed: ' + agentInfo.error);
    return null;
  }
}

/* بتبدأ الخلفية: لو فيه عميل شغال بنتوصّل بيه، ولو مفيش بنشغّل واحد. */
function startBackground(cb) {
  refreshAgentInfo(function (info) {
    if (info.attached) { agentInfo.origin = 'existing'; log('agent: attached to a running one'); return cb && cb(info); }
    agentInfo.origin = 'spawned';
    spawnAgent();
    let tries = 0;
    const t = setInterval(function () {
      tries++;
      refreshAgentInfo(function (now) {
        if (now.attached || tries >= 20) {
          clearInterval(t);
          if (!now.attached) log('agent: did not come up');
          if (cb) cb(now);
        }
      });
    }, 250);
    if (t.unref) t.unref();
  });
}

function stopAgent(cb) {
  if (!agentChild || !agentChild.pid) return cb && cb();
  try { process.kill(agentChild.pid, 'SIGTERM'); } catch (e) { log('agent: stop failed: ' + (e && e.message || e)); }
  agentChild = null;
  if (cb) cb();
}

function restartAgent() {
  stopAgent(function () {
    setTimeout(function () {
      startBackground(function (info) {
        if (win && !win.isDestroyed()) win.webContents.send('agent:state', info);
      });
    }, 400);
  });
}

function ensureTray() {
  if (tray) return tray;
  try {
    const img = nativeImage.createFromDataURL('data:image/png;base64,' + TRAY_PNG);
    tray = new Tray(img);
    tray.setToolTip(label('عين — شغالة في الخلفية', 'Ain - running in the background'));
    const menu = Menu.buildFromTemplate([
      { label: label('افتح عين', 'Open Ain'), click: function () { showWindow(); } },
      { label: label('رجّع العميل', 'Restart the agent'), click: function () { restartAgent(); } },
      { type: 'separator' },
      { label: label('اقفل عين', 'Quit Ain'), click: function () { quitting = true; stopAgent(function () { app.quit(); }); } }
    ]);
    tray.setContextMenu(menu);
    tray.on('click', function () { showWindow(); });
  } catch (e) {
    log('tray: could not be created: ' + (e && e.message || e));
    tray = null;
  }
  return tray;
}

function showWindow() {
  if (!win || win.isDestroyed()) { createWindow(); return; }
  if (win.isMinimized()) win.restore();
  win.show();
  win.focus();
}

/* أول مرة النافذة تروح للتراي بنقولها مرة واحدة، وبعدها مفيش كلام. */
function sayFirstHide() {
  if (!store.sayOnce('tray.firstHide')) return false;
  const title = label('عين لسه شغالة', 'Ain is still running');
  const body = label('النافذة اتقفلت بس الشغل مكمّل. الأيقونة جنب الساعة بترجّعها.',
    'The window closed but the work goes on. The icon by the clock brings it back.');
  try {
    if (tray && typeof tray.displayBalloon === 'function') tray.displayBalloon({ title: title, content: body });
    else if (Notification.isSupported()) new Notification({ title: title, body: body }).show();
  } catch (e) { log('first-hide notice failed: ' + (e && e.message || e)); }
  try { observer.record('app.state', 'first-hide', { name: 'tray.firstHide', value: 1 }, ''); } catch (e) {}
  return true;
}

function createWindow() {
  win = new BrowserWindow({
    width: 1180,
    height: 820,
    minWidth: 900,
    minHeight: 620,
    backgroundColor: '#f6f7fb',
    title: 'عين — ain',
    show: true,
    autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      spellcheck: false
    }
  });
  Menu.setApplicationMenu(null);
  uiProblems = checkUiFiles();
  if (uiProblems.length) {
    log('ui problems: ' + uiProblems.join(', '));
    return showFailurePage('عين مش قادر يفتح الواجهة', uiProblems.join(' · '));
  }
  win.loadFile(path.join(UI_DIR, 'index.html')).catch(function (e) {
    showFailurePage('عين مش قادر يفتح الواجهة', (e && e.message) || String(e));
  });
  win.webContents.on('did-fail-load', function (evt, code, desc, url, isMain) {
    if (isMain) showFailurePage('عين مش قادر يفتح الواجهة', desc + ' (' + code + ')');
  });
  win.webContents.on('preload-error', function (evt, p, err) { log('preload-error ' + p + ' ' + (err && err.message || err)); });
  win.webContents.on('console-message', function (evt, level, message, line, source) { log('renderer[' + level + '] ' + source + ':' + line + ' ' + message); });
  /* الإقفال = التراي، مش خروج. الشغل مكمّل في العملية الخلفية، والنافذة
     بترجع من الأيقونة. الخروج الحقيقي من التراي بس (أو quitting). */
  win.on('close', function (e) {
    if (quitting) return;
    e.preventDefault();
    sayFirstHide();
    win.hide();
  });
  win.on('closed', function () { win = null; });
}

/* ---------- IPC ---------- */
ipcMain.handle('app:version', function () { return app.getVersion(); });
ipcMain.handle('app:open-data', function () { shell.openPath(USER_DIR); return USER_DIR; });
/* الشاشة بتسأل: متوصّلة بعملية شغالة ولا بادئة من الأول؟ الحالتين لازم
   يبانوا مختلفين، مش نفس الشكل. */
ipcMain.handle('agent:state', function () {
  return new Promise(function (resolve) {
    refreshAgentInfo(function (info) { resolve(info); });
  });
});
ipcMain.handle('agent:restart', function () {
  return new Promise(function (resolve) {
    stopAgent(function () {
      setTimeout(function () {
        startBackground(function (info) { resolve(info); });
      }, 400);
    });
  });
});
/* نسخة الملفات اللي على الديسك. لو اختلفت عن نسخة العملية الشغالة، يعني
   التحديث بدّل الملفات والنافذة دي لسه من النسخة القديمة - وده اللي بيخلي
   زرار التحديث يرفض والرقم على الشاشة يبقى غلط. */
function uiVersion() {
  try {
    const f = path.join(__dirname, 'ui-manifest.json');
    const j = JSON.parse(fs.readFileSync(f, 'utf8').replace(/^\uFEFF/, ''));
    return String(j.version || '');
  } catch (e) { return ''; }
}

ipcMain.handle('app:info', function () {
  const eng = engine();
  const interp = engineMod.resolveInterpreter(__dirname);
  return { version: app.getVersion(), uiVersion: uiVersion(), userDir: USER_DIR, root: ROOT, python: interp.exe || PY,
    engine: { where: eng.where, script: eng.script },
    interpreter: { where: interp.where, exe: interp.exe },
    uiProblems: uiProblems, ramGb: Math.round(os.totalmem() / 1073741824),
    freeBytes: localmodel.freeBytes(USER_DIR), platform: process.platform };
});

ipcMain.handle('settings:get', function () { return settings(); });
ipcMain.handle('settings:set', function (evt, patch) {
  const next = store.setSettings(patch || {});
  llmCache = { key: '', inst: null };
  return next;
});

ipcMain.handle('model:status', function () { return llm().status(); });
ipcMain.handle('model:plan', function () { return llm().plan(); });
ipcMain.handle('model:models', function () {
  const inst = llm();
  return { status: inst.status(), models: inst.listGguf(), manifest: inst.meta, dir: inst.modelDir() };
});
ipcMain.handle('model:choose', function (evt, fileName) {
  const inst = llm();
  const name = String(fileName || '');
  if (!name) { store.setSettings({ model: null }); llmCache = { key: '', inst: null }; return { ok: true, chosen: null }; }
  const rec = { fileName: name };
  const known = inst.meta.models || {};
  Object.keys(known).forEach(function (k) {
    const m = known[k];
    if (m && (m.fileName || String(m.url || '').split('/').pop()) === name) {
      rec.id = m.id; rec.label = m.label; rec.bytes = m.bytes; rec.sha256 = m.sha256;
    }
  });
  store.setSettings({ model: rec });
  llmCache = { key: '', inst: null };
  return { ok: true, chosen: rec };
});
ipcMain.handle('model:pick-dir', async function () {
  const r = await dialog.showOpenDialog(win, { properties: ['openDirectory'], title: 'فولدر الموديلات' });
  if (r.canceled || !r.filePaths.length) return { ok: false, canceled: true };
  store.setSettings({ modelDir: r.filePaths[0] });
  llmCache = { key: '', inst: null };
  return { ok: true, dir: r.filePaths[0] };
});
ipcMain.handle('model:download', async function () {
  const inst = llm();
  const progress = function (pr) { send('model:progress', pr); };
  if (!inst.binInstalled()) {
    const r = await inst.downloadRunner(progress);
    if (!r.ok) return r;
  }
  return inst.downloadModel(progress);
});
ipcMain.handle('model:stop', function () { llm().stop(); return { ok: true }; });

ipcMain.handle('ask:send', function (evt, req) { return handleAsk(req); });
ipcMain.handle('observe:recent', function (evt, limit) { return observer.recent(limit || 50); });

ipcMain.handle('history:list', function () { return { items: store.exchanges() }; });
ipcMain.handle('history:clear', function () { return store.clearExchanges(); });

ipcMain.handle('engine:status', function () { return runAin(['status'], 20000); });

/* ---------- خطة على الجهاز من جملة ----------
   الشاشة بتسأل المحرّك «الجملة دي تعمل إيه؟» قبل أي حاجة. الخطة بترجع كبيانات،
   والتنفيذ بيحصل بس لما هو يدوس، وبنفس الأمر اللي الخطة قالته. */

/* آخر سطر JSON في مخرج المحرّك. المحرّك بيطبع سطر ختامي بعد كل أمر (كود
   الخروج وعدد السطور)، فـJSON.parse على المخرج كله بيفشل. */
function lastJsonLine(out) {
  const lines = String(out || '').split(/\r?\n/);
  for (let i = lines.length - 1; i >= 0; i--) {
    const line = lines[i].trim();
    if (line.charAt(0) === '{' && line.charAt(line.length - 1) === '}') {
      try { return JSON.parse(line); } catch (e) {}
    }
  }
  return null;
}

/* الأوامر اللي الشاشة مسموح لها تشغّلها. القايمة دي هي الحد: من غيرها، واجهة
   الويب بتبقى شل على الجهاز. */
const PLAN_ALLOWED = [
  ['do', 'organize'], ['do', 'report'], ['do', 'undo'], ['big'], ['find'], ['dup']
];

function planCommandOk(argv) {
  if (!Array.isArray(argv) || !argv.length) return false;
  if (argv.some(function (a) { return typeof a !== 'string' || a.length > 400; })) return false;
  const head2 = argv.slice(0, 2);
  const ok = PLAN_ALLOWED.some(function (cmd) {
    if (cmd.length === 1) return argv[0] === cmd[0];
    return head2[0] === cmd[0] && head2[1] === cmd[1];
  });
  if (!ok) return false;
  /* --yes على التنفيذ بس، والأمر اللي بيلمس ملفات لازم يكون هو اللي الخطة
     طلبته: مفيش --yes على أمر قراءة، ومفيش تنفيذ من غير --yes. */
  return true;
}

ipcMain.handle('plan:ask', async function (evt, question) {
  const q = String(question || '').trim();
  if (!q) return { ok: false, code: 'EMPTY', error: 'اكتب اللي عايزه الأول.' };
  const r = await runAin(['ask-plan', q, '--json'], 60000);
  const plan = lastJsonLine(r.out);
  if (!plan) {
    return { ok: false, code: 'NO_PLAN', error: (r.error || 'مقدرتش أقرا الخطة من المحرّك.'), raw: String(r.out || '').slice(-800) };
  }
  return plan;
});

ipcMain.handle('plan:apply', async function (evt, argv) {
  if (!planCommandOk(argv)) {
    return { ok: false, code: 'NOT_ALLOWED', error: 'الأمر ده مش من الأوامر اللي الشاشة بتنفّذها.' };
  }
  /* التنفيذ بياخد وقت على فولدر كبير: دقيقتين مش رقم سحري، ده سقف العملية
     نفسها، وبعده بنقول إنها لسه شغالة بدل ما نعلّق. */
  const r = await runAin(argv, 600000);
  const text = String(r.out || '');
  /* أمر الترجيع: المحرّك بيطبعه بنفسه بعد كل تنفيذ، وبناخده زي ما هو. */
  let undo = '';
  const m = text.match(/ain do undo "([^"]+)" --yes/);
  if (m) undo = m[1];
  return { ok: r.ok !== false && r.code === 0, code: r.code || 0, out: text.slice(-4000), undo: undo };
});

ipcMain.handle('update:check', async function () {
  return updater.check({ current: app.getVersion(), token: process.env.AIN_UPDATE_TOKEN || '' });
});
/* التثبيت: بنقول للمساعد يبدأ، وبعدين بنقفل. المساعد بيستنى العملية تقفل،
   بيبدّل، وبيعيد الفتح. لو أي حاجة فشلت، بيرجّع النسخة القديمة. */
ipcMain.handle('update:apply', async function () {
  const cur = app.getVersion();
  const c = await updater.check({ current: cur });
  if (!c.ok) return c;
  if (!c.update) return { ok: false, code: 'NO_UPDATE', error: 'انت على آخر إصدار (' + cur + ').', error_en: 'You are on the latest version (' + cur + ').' };
  if (!app.isPackaged) return { ok: false, code: 'NOT_INSTALLED', error: 'البرنامج شغال من مكان مش مثبّت، فالتحديث الذاتي مش متاح.', error_en: 'The app is running from a folder that is not an install, so self-update is not available.' };
  const resourcesDir = process.resourcesPath;
  const stagedApp = path.join(path.dirname(resourcesDir), '.ain-update', 'stage', c.update.version, 'app');
  const r = updater.apply({ resourcesDir: resourcesDir, exePath: process.execPath, stagedAppDir: stagedApp,
    fromVersion: cur, toVersion: c.update.version });
  if (!r.ok) return r;
  setTimeout(function () { try { app.quit(); } catch (e) {} }, 500);
  return { ok: true, version: c.update.version };
});

/* التنزيل والتحضير: الملف بيتنزّل ويتحقق من بصمته، وبيتفك جوه .ain-update في
   مكان التثبيت، والشجرة كلها بتتحقق قبل أي كلام عن تبديل. التطبيق اللي شغال
   مابيتلمسش هنا خالص: التبديل في update:apply، وهو اللي بيقفل ويرجع يفتح. */
/* الفرق: بنجيب قايمة الإصدار الجديد (ملف صغير منشور مع الإصدار)، وبنقارنها
   بقايمة التثبيت. الخطة بتتحسب قبل أي بايت، ولو مش قادرة تقول السبب وترفض
   قبل التنزيل، والـzip بيفضل موجود كطريق تاني. */
async function deltaReady() {
  const cur = app.getVersion();
  const c = await updater.check({ current: cur });
  if (!c.ok) return { ok: false, code: c.code, error: c.error, error_en: c.error_en, canFull: false };
  if (!c.update) {
    return { ok: false, code: 'NO_UPDATE', error: 'انت على آخر إصدار (' + cur + ').',
      error_en: 'You are on the latest version (' + cur + ').' };
  }
  if (!app.isPackaged) {
    return { ok: false, code: 'NOT_INSTALLED',
      error: 'البرنامج شغال من مكان مش مثبّت، فالتحديث الذاتي مش متاح.',
      error_en: 'The app is running from a folder that is not an install, so self-update is not available.' };
  }
  const asset = c.update.manifest || 'ui-manifest.json';
  const url = delta.assetUrl(updater.REPO, c.update.version, asset);
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'ain-man-'));
  const f = path.join(dir, 'ui-manifest.json');
  let r;
  try { r = await delta.fetchFile(url, f); }
  catch (e) {
    return { ok: false, code: 'NETWORK', error: 'مش قادر أجيب قايمة الإصدار: ' + (e.message || ''),
      error_en: 'Could not fetch the new file list: ' + (e.message || ''), canFull: true };
  }
  if (r && r.status && r.status !== 200) {
    return { ok: false, code: r.status === 404 ? 'NO_ASSETS' : 'HTTP',
      error: 'الإصدار مش ناشر قايمته (رد ' + r.status + ').',
      error_en: 'This release does not publish its file list (answered ' + r.status + ').', canFull: true };
  }
  let text = '';
  let man = null;
  try { text = fs.readFileSync(f, 'utf8'); man = JSON.parse(text.replace(/^\uFEFF/, '')); }
  catch (e) {
    return { ok: false, code: 'BAD_MANIFEST', error: 'قايمة الإصدار مش مقروءة.',
      error_en: 'The new file list is not readable.', canFull: true };
  }
  const pl = delta.plan({
    appDir: path.join(process.resourcesPath, 'app'), manifest: man,
    version: c.update.version, repo: updater.REPO
  });
  if (!pl.ok) return Object.assign({}, pl, { canFull: true, update: { version: c.update.version, size: c.update.size } });
  return { ok: true, plan: pl, text: text, update: { version: c.update.version, size: c.update.size } };
}

ipcMain.handle('update:plan', async function () {
  const r = await deltaReady();
  if (!r.ok) return r;
  return { ok: true, version: r.plan.version, count: r.plan.count, bytes: r.plan.bytes,
    reused: r.plan.reused, removed: r.plan.removed.length, fullSize: r.update.size };
});

ipcMain.handle('update:download', async function (evt, mode) {
  const want = String(mode || 'delta');
  if (want === 'full') {
    const cur = app.getVersion();
    const c = await updater.check({ current: cur });
    if (!c.ok) return c;
    if (!c.update) return { ok: false, code: 'NO_UPDATE', error: 'انت على آخر إصدار (' + cur + ').', error_en: 'You are on the latest version (' + cur + ').' };
    if (!app.isPackaged) {
      return { ok: false, code: 'NOT_INSTALLED',
        error: 'البرنامج شغال من مكان مش مثبّت، فالتحديث الذاتي مش متاح.',
        error_en: 'The app is running from a folder that is not an install, so self-update is not available.' };
    }
    const installDir = path.dirname(process.resourcesPath);
    const dl = await updater.download(c.update, {
      dir: path.join(installDir, '.ain-update', 'download'),
      onProgress: function (p) { send('update:progress', p); }
    });
    if (!dl.ok) return dl;
    const st = await updater.stage(c.update, { installDir: installDir, zipFile: dl.file });
    if (!st.ok) return st;
    return { ok: true, version: c.update.version, dir: st.dir, files: st.files, hashed: st.hashed, mode: 'full' };
  }

  const ready = await deltaReady();
  if (!ready.ok) return ready;
  const installDir = path.dirname(process.resourcesPath);
  const dl = await delta.download(ready.plan, {
    dir: path.join(installDir, '.ain-update', 'download-delta'),
    onProgress: function (p) { send('update:progress', p); }
  });
  if (!dl.ok) return dl;
  const st = delta.stage(ready.plan, {
    installDir: installDir, files: dl.files, manifestText: ready.text, bytes: dl.bytes
  });
  if (!st.ok) return st;
  return { ok: true, version: st.version, dir: st.dir, files: st.files, hashed: st.hashed, mode: 'delta', bytes: dl.bytes };
});

ipcMain.handle('update:last', function () { return updater.readLast(updaterDir()); });

ipcMain.handle('update:status', function () {
  const dir = app.isPackaged ? process.resourcesPath : path.join(ROOT, 'resources');
  return { detail: updater.readStatusDetail(dir) };
});

app.whenReady().then(function () {
  recordAppHome();
  /* النسخة اللي بتفتح بتأكد بنفسها إنها بقت النسخة الجديدة. */
  try { if (app.isPackaged) updater.confirmVersion(process.resourcesPath, app.getVersion()); } catch (e) { log('confirm failed: ' + e.message); }
  try {
    observer.record('machine.state', 'launch', {
      name: 'machine.ram', value: Math.round(os.totalmem() / 1073741824), unit: 'GB',
      inputs: { version: app.getVersion(), platform: process.platform,
        freeDiskGb: (function () { const f = localmodel.freeBytes(USER_DIR); return f ? Math.round(f / 1073741824) : null; })() }
    }, '');
  } catch (e) { log('observe failed: ' + e.message); }
  launchUpdateCheck();
  log('ready version=' + app.getVersion() + ' userDir=' + USER_DIR);
  createWindow();
  ensureTray();
  startBackground(function (info) {
    log('agent: ' + (info.attached ? 'attached' : 'not running') + (info.error ? ' (' + info.error + ')' : ''));
    if (win && !win.isDestroyed()) win.webContents.send('agent:state', info);
  });
  app.on('activate', function () { if (BrowserWindow.getAllWindows().length === 0) createWindow(); });
});

app.on('window-all-closed', function () {
  try { llm().stop(); } catch (e) {}
  /* النافذة بتتقفل والشغل مكمّل. بنخرج بس لو مفيش تراي (يعني مفيش طريقة
     ترجّع النافذة) أو لو هو طلب الخروج. */
  if (quitting || !tray) { if (process.platform !== 'darwin') app.quit(); }
});
app.on('will-quit', function () {
  try { llm().stop(); } catch (e) {}
  stopAgent();
  if (tray) { try { tray.destroy(); } catch (e) {} tray = null; }
});
