#!/usr/bin/env node
'use strict';
/* عين — اختبارات النافذة. كل اختبار هنا بيحمي حاجة اتدفعت تمنها:
   الحساب بالظبط، اختيار الموديل اللي بيدخل، الإعدادات واللي اتسأل، وقايمة
   ملفات التحديث. اللي بيفشل لما الفيكس يترجع هو الاختبار الوحيد اللي بيسوى. */

const assert = require('assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const crypto = require('crypto');

const ROOT = path.join(__dirname, '..');
const math = require(path.join(ROOT, 'math.js'));
const lm = require(path.join(ROOT, 'localmodel.js'));
const storeMod = require(path.join(ROOT, 'store.js'));
const updater = require(path.join(ROOT, 'updater.js'));
const i18n = require(path.join(ROOT, 'ui', 'i18n.js'));
const basisMod = require(path.join(ROOT, 'basis.js'));
const engineMod = require(path.join(ROOT, 'engine.js'));

const CASES = [];
function test(name, fn) { CASES.push({ name: name, fn: fn }); }
function tmp(prefix) { return fs.mkdtempSync(path.join(os.tmpdir(), prefix || 'ain-app-')); }

/* ---------- الحساب ---------- */
test('الحساب بالظبط: 0.1 + 0.2 = 0.3 مش 0.30000000000000004', function () {
  const r = math.evaluate('0.1+0.2');
  assert.strictEqual(r.ok, true);
  assert.strictEqual(r.value, '0.3');
  assert.strictEqual(r.exact, true);
});

test('الأرقام العربية بتتحسب: ١٢ × ٧ = ٨٤', function () {
  const r = math.evaluate('١٢ × ٧');
  assert.strictEqual(r.value, '84');
  assert.strictEqual(r.steps.length, 1);
});

test('الأولوية والأقواس: 2+3*4 و (2+3)*4', function () {
  assert.strictEqual(math.evaluate('2+3*4').value, '14');
  assert.strictEqual(math.evaluate('(2+3)*4').value, '20');
  assert.strictEqual(math.evaluate('2+3*4').steps.length, 2);
});

test('الأس: 2^10 = 1024 والأس السالب بيترفض', function () {
  assert.strictEqual(math.evaluate('2^10').value, '1024');
  assert.strictEqual(math.evaluate('2^-1').ok, false);
});

test('القسمة اللي مش بتنتهي بتتعرض كسر ومقرّبة، مش رقم مزيّف', function () {
  const r = math.evaluate('1/3');
  assert.strictEqual(r.ok, true);
  assert.strictEqual(r.exact, false);
  assert.strictEqual(r.fraction, '1/3');
  assert.strictEqual(r.value, '0.333333');
});

test('القسمة على صفر بتفشل برسالة، ومفيش ناتج', function () {
  const r = math.evaluate('5/0');
  assert.strictEqual(r.ok, false);
  assert.ok(/صفر/.test(r.error), 'الرسالة لازم تقول القسمة على صفر: ' + r.error);
  assert.strictEqual(r.value, undefined);
});

test('الأرقام الكبيرة بتفضل دقيقة بعد حد الـfloat', function () {
  const r = math.evaluate('9007199254740993+1');
  assert.strictEqual(r.value, '9007199254740994');
});

test('كل عملية في السؤال بتظهر في الخطوات', function () {
  const r = math.evaluate('1+2*3+4');
  assert.strictEqual(r.operations, 3);
  assert.strictEqual(r.steps.length, 3);
  assert.strictEqual(r.steps[2].result, '11');
});

test('السؤال اللي فيه معادلة بيتلقط، واللي مفيهوش بيتساب', function () {
  const a = math.findExpression('لو عندي ١٢ × ٧ كام؟');
  assert.ok(a && a.value === '84', 'المعادلة ما اتلقطتش');
  assert.strictEqual(math.findExpression('اشرح الفرق بين list و tuple'), null);
  assert.strictEqual(math.findExpression('سنة ٢٠٢٦'), null);
});

test('السؤال اللي بيبدأ بقوس بيتحسب كامل، مش من غير القوس', function () {
  const r = math.findExpression('(٢٤٠ + ٦٠) ÷ ٣ + 2^3');
  assert.ok(r, 'المعادلة اللي في قوس ما اتلقطتش خالص');
  assert.strictEqual(r.value, '108');
  assert.strictEqual(r.steps.length, 4);   /* + / ^ + */
  const r2 = math.findExpression('احسب (2+3)*4');
  assert.ok(r2 && r2.value === '20', 'القوس في وسط الجملة ضاع');
});

test('اللي مش مفهوم بيترفض، مش بيتقدّر', function () {
  assert.strictEqual(math.evaluate('12 +').ok, false);
  assert.strictEqual(math.evaluate('(1+2').ok, false);
  assert.strictEqual(math.evaluate('12 $ 3').ok, false);
});

/* ---------- اختيار الموديل ---------- */
const MANIFEST = lm.readManifest(path.join(ROOT, 'vendor', 'llm'));
const ENV = function (ramGb, freeBytes) { return { ramGb: ramGb, freeBytes: freeBytes, diskMarginBytes: 536870912, lang: 'ar' }; };

test('أكبر موديل بيدخل في الرام هو اللي بيتختار', function () {
  assert.strictEqual(lm.pickFit(MANIFEST, ENV(4, 1e12)).model.id, 'qwen-1.5b');
  assert.strictEqual(lm.pickFit(MANIFEST, ENV(8, 1e12)).model.id, 'qwen-3b');
  assert.strictEqual(lm.pickFit(MANIFEST, ENV(16, 1e12)).model.id, 'allam-7b');
});

test('المساحة الفاضية بتمنع التحميل اللي مش هيكمّل', function () {
  const f = lm.pickFit(MANIFEST, ENV(32, 2000000000));
  assert.ok(f.model && f.model.bytes <= 2000000000, 'اختار موديل أكبر من المساحة');
});

test('لغة الواجهة بتغلب الحجم: عربي ما بياخدش موديل إنجليزي بحت', function () {
  const ar = lm.pickFit(MANIFEST, ENV(4, 1e12));
  assert.strictEqual(ar.model.id, 'qwen-1.5b');
  const en = lm.pickFit(MANIFEST, { ramGb: 4, freeBytes: 1e12, lang: 'en' });
  assert.strictEqual(en.model.id, 'qwen-coder-1.5b');
});

test('جهاز صغير أوي: بيقول المطلوب بالظبط بدل ما يحمّل حاجة مش هتشتغل', function () {
  const f = lm.pickFit(MANIFEST, ENV(1, 1e12));
  assert.strictEqual(f.model, null);
  assert.strictEqual(f.reason, 'nothing-fits');
  assert.ok(f.need && f.need.minRamGb > 1, 'لازم يقول أقل رام مطلوب');
});

test('موديل من غير بصمة ما بيتختارش أبداً', function () {
  const meta = { models: { bad: { id: 'bad', label: 'x', bytes: 999, url: 'https://example.test/x.gguf', sha256: '', minRamGb: 1 } } };
  assert.strictEqual(lm.pickFit(meta, ENV(64, 1e12)).model, null);
  assert.strictEqual(lm.filled(meta.models.bad), false);
});

test('الحالة بتقول الموديل محتاج كام رام — عشان الشاشة ما تقولش «بيدخل» وهي مش عارفة', function () {
  const mk = function (ramGb) {
    return lm.createLocalModel({ dir: path.join(ROOT, 'vendor', 'llm'), dataDir: tmp(), ramGb: ramGb, freeBytes: 1e12, manifest: MANIFEST });
  };
  const big = mk(16).status();
  assert.ok(big.model, 'على ١٦ جيجا لازم يلاقي موديل');
  assert.strictEqual(big.model.minRamGb, 16);
  const chosen = mk(2);
  chosen.setChosen({ fileName: 'x.gguf', id: 'qwen-1.5b', label: 'Q', bytes: 1117320736 });
  const st = chosen.status();
  assert.strictEqual(st.model.minRamGb, 4, 'الموديل المختار لازم يجيب حده من القايمة');
  assert.ok(st.model.minRamGb > st.env.ramGb, 'الحالة لازم تبيّن إنه مش داخل');
});

test('كل موديل في القايمة له بصمة وحجم وترخيص ورابط', function () {
  const models = MANIFEST.models || {};
  const ids = Object.keys(models);
  assert.ok(ids.length >= 4, 'القايمة فيها موديلات أقل من المتوقع');
  ids.forEach(function (id) {
    const m = models[id];
    assert.ok(/^[0-9a-f]{64}$/.test(m.sha256), id + ': البصمة مش sha256');
    assert.ok(m.bytes > 0, id + ': الحجم صفر');
    assert.ok(/^https:\/\//.test(m.url), id + ': الرابط مش https');
    assert.ok(m.license, id + ': مفيش ترخيص');
    assert.ok(m.minRamGb > 0, id + ': مفيش حد رام');
  });
});

/* ---------- الإعدادات واللي اتسأل ---------- */
test('Settings: the app is English only, and a stored setting comes back as written', function () {
  const dir = tmp();
  const st = storeMod.createStore({ dir: dir });
  /* He asked for English only, so the language is not a choice any more: a
     request for another language is stored as English, and nothing reads it. */
  assert.strictEqual(st.settings().lang, 'en');
  st.setSettings({ lang: 'ar', modelDir: 'D:\\models' });
  const again = storeMod.createStore({ dir: dir }).settings();
  assert.strictEqual(again.lang, 'en', 'the app accepted a second language');
  assert.strictEqual(again.modelDir, 'D:\\models');
  st.setSettings({ lang: 'en' });
  assert.strictEqual(storeMod.createStore({ dir: dir }).settings().lang, 'en');
  assert.ok(!fs.existsSync(path.join(dir, 'settings.json.tmp')), 'a temporary file was left behind');
});

test('اللي اتسأل بيتحفظ بترتيبه، والقديم بيتشال عند الحد', function () {
  const dir = tmp();
  const st = storeMod.createStore({ dir: dir });
  for (let i = 0; i < storeMod.MAX_EXCHANGES + 5; i++) {
    st.addExchange({ question: 'q' + i, answer: 'a' + i, lang: 'ar' });
  }
  const items = st.exchanges();
  assert.strictEqual(items.length, storeMod.MAX_EXCHANGES);
  assert.strictEqual(items[items.length - 1].question, 'q' + (storeMod.MAX_EXCHANGES + 4));
  assert.strictEqual(items[0].question, 'q5');
});

test('الأساس بيتخزن مع الرد: الحساب والموديل', function () {
  const dir = tmp();
  const st = storeMod.createStore({ dir: dir });
  const w = math.findExpression('١٢ × ٧');
  const basis = basisMod.buildBasis({ working: w, lines: [{ text: '12 × 7 = 84', exact: true }], modelLabel: 'ALLaM ٧ مليار' });
  st.addExchange({ question: '١٢ × ٧', answer: 'الناتج 84.', basis: basis });
  const back = storeMod.createStore({ dir: dir }).exchanges()[0];
  assert.strictEqual(back.basis.length, 2);
  assert.strictEqual(back.basis[0].kind, 'computation');
  assert.strictEqual(back.basis[0].data.value, '84');
  assert.strictEqual(back.basis[0].data.lines[0].text, '12 × 7 = 84');
  assert.strictEqual(back.basis[1].kind, 'model');
  assert.strictEqual(back.basis[1].detail, 'ALLaM ٧ مليار');
});

test('الشاشة ما بتقفلش الباب على الأنواع الجاية: صف «مقاطع من الذاكرة» بيفضل زي ما هو', function () {
  const dir = tmp();
  const st = storeMod.createStore({ dir: dir });
  st.addExchange({ question: 'q', answer: 'a', basis: [
    { kind: 'memory', detail: '3 passages', data: [{ n: 1, src: 'x.md' }] },
    { kind: 'something-new', detail: 'صف من مرحلة لسه ما اتبنتش' }
  ] });
  const back = storeMod.createStore({ dir: dir }).exchanges()[0];
  assert.strictEqual(back.basis.length, 2);
  assert.strictEqual(back.basis[0].kind, 'memory');
  assert.strictEqual(back.basis[1].kind, 'something-new');
  assert.strictEqual(back.basis[1].detail, 'صف من مرحلة لسه ما اتبنتش');
});

test('الأساس الواقف بيتشال، والصفوف الغلط ما بتكسرش الشاشة', function () {
  assert.deepStrictEqual(basisMod.normalizeBasis(null), []);
  assert.deepStrictEqual(basisMod.normalizeBasis([null, 5, {}, { kind: '' }]), []);
  const ok = basisMod.normalizeBasis([{ kind: 'model', detail: 'm' }]);
  assert.deepStrictEqual(ok, [{ kind: 'model', detail: 'm', data: null }]);
});

test('الحساب من غير موديل بيعمل صف واحد بس، ومن غير حساب ما بيعملش صف', function () {
  const w = math.findExpression('2+2');
  assert.strictEqual(basisMod.buildBasis({ working: w, lines: [{ text: '2 + 2 = 4', exact: true }] }).length, 1);
  assert.strictEqual(basisMod.buildBasis({}).length, 0);
  assert.strictEqual(basisMod.buildBasis({ modelLabel: 'm' })[0].kind, 'model');
});

/* ---------- التحديث ---------- */
test('التحديث بيقبل ملف عين بس، مش ملف راكزا', function () {
  assert.strictEqual(updater.REPO.repo, 'ain');
  assert.strictEqual(updater.ASSET_RE.test('Ain-App-0.1.0.zip'), true);
  assert.strictEqual(updater.ASSET_RE.test('Rakza-App-1.2.0.zip'), false);
  assert.strictEqual(updater.STATUS_NAME, 'ain-update-status.json');
});

test('مقارنة الإصدارات بالأرقام مش بالحروف', function () {
  assert.strictEqual(updater.cmpVer('1.2.0', '1.10.0'), -1);
  assert.strictEqual(updater.cmpVer('2.0.0', '1.9.9'), 1);
  assert.strictEqual(updater.cmpVer('1.0.0', '1.0.0'), 0);
});

test('قايمة الملفات: شجرة سليمة بتعدي، وأي بايت مختلف بيفشل', function () {
  const dir = tmp('ain-upd-');
  const appDir = path.join(dir, 'app');
  fs.mkdirSync(appDir, { recursive: true });
  fs.writeFileSync(path.join(appDir, 'package.json'), JSON.stringify({ version: '0.1.0' }));
  const body = 'hello';
  fs.writeFileSync(path.join(appDir, 'ui.js'), body);
  const sha = crypto.createHash('sha256').update(body).digest('hex');
  const man = { version: '0.1.0', files: { 'package.json': { size: fs.statSync(path.join(appDir, 'package.json')).size, sha256: crypto.createHash('sha256').update(fs.readFileSync(path.join(appDir, 'package.json'))).digest('hex') }, 'ui.js': { size: body.length, sha256: sha } } };
  fs.writeFileSync(path.join(appDir, 'ui-manifest.json'), JSON.stringify(man));

  assert.strictEqual(updater.verifyTree(appDir, '0.1.0').ok, true);

  fs.writeFileSync(path.join(appDir, 'ui.js'), 'hellO');
  const bad = updater.verifyTree(appDir, '0.1.0');
  assert.strictEqual(bad.ok, false);
  assert.strictEqual(bad.code, 'HASH_MISMATCH');
  assert.strictEqual(bad.file, 'ui.js');

  fs.writeFileSync(path.join(appDir, 'ui.js'), body);
  assert.strictEqual(updater.verifyTree(appDir, '9.9.9').code, 'VERSION_MISMATCH');
  fs.unlinkSync(path.join(appDir, 'ui-manifest.json'));
  assert.strictEqual(updater.verifyTree(appDir, '0.1.0').code, 'NO_MANIFEST');
});

test('مساعد التبديل بيحتفظ بالنسخة القديمة وبيسمّي ملف الحالة بتاع عين', function () {
  const src = fs.readFileSync(updater.swapperScriptPath(), 'utf8');
  assert.ok(src.indexOf('app_prev-') >= 0, 'مفيش رجوع للنسخة القديمة');
  assert.ok(src.indexOf('ROLLBACK_FAILED') >= 0, 'مفيش حالة للرجوع اللي فشل');
  assert.ok(src.indexOf('Rakza') < 0, 'الاسم القديم فضل جوه المساعد');
  assert.ok(updater.STATUS_NAME.indexOf('ain-') === 0);
  const notInstalled = updater.apply({ resourcesDir: '/tmp', stagedAppDir: '/tmp' });
  assert.strictEqual(notInstalled.code, 'NOT_INSTALLED');
});

/* ---------- الكلام على الشاشة ---------- */
test('كل نص على الشاشة موجود بالعربي والإنجليزي', function () {
  assert.deepStrictEqual(i18n.missingKeys(), []);
});

/* ---------- كارت الخطة: سطر الترجيع ---------- */
/* الكارت كان بيقول "To take it back: To take it back: ..." لأن المحرّك بيرجّع
   السطر كامل بعلامته، والواجهة كانت بتحط العلامة تاني. الاختبار بيحمّل
   app.js في سياق وهمي ويسأل الدالة اللي بتبني السطر، بالسطر الحقيقي اللي
   المحرّك بيرجّعه. */
function loadUi() {
  const vm = require('vm');
  const src = fs.readFileSync(path.join(ROOT, 'ui', 'app.js'), 'utf8');
  const ctx = {
    document: { addEventListener: function () {}, getElementById: function () { return null; },
      createElement: function () { return { appendChild: function () {}, classList: { toggle: function () {} } }; } },
    t: i18n.t,
    window: {},
    console: console
  };
  vm.createContext(ctx);
  vm.runInContext(src, ctx);
  return ctx;
}

test('سطر الترجيع على الكارت بيقول العلامة مرة واحدة', function () {
  const ui = loadUi();
  const hintEn = 'To take it back: ain do undo "<log file>" --yes - the log path is printed when it finishes.';
  const hintAr = 'الترجيع: ain do undo "<ملف اللوج>" --yes — ورقم اللوج بيطلع آخر التنفيذ.';
  const en = ui.undoLine({ undo: { hint_en: hintEn, hint_ar: hintAr } }, 'en');
  assert.strictEqual(en, hintEn, 'الواجهة غيّرت السطر اللي المحرّك رجّعه');
  assert.strictEqual((en.match(/To take it back:/g) || []).length, 1,
    'العلامة مكررة في السطر الإنجليزي: ' + en);
  const ar = ui.undoLine({ undo: { hint_en: hintEn, hint_ar: hintAr } }, 'ar');
  assert.strictEqual((ar.match(/الترجيع:/g) || []).length, 1,
    'العلامة مكررة في السطر العربي: ' + ar);
  const bare = ui.undoLine({ undo: null }, 'en');
  assert.ok(/^To take it back: /.test(bare), 'السطر البديل مش بيبدأ بالعلامة: ' + bare);
  assert.strictEqual((bare.match(/To take it back:/g) || []).length, 1,
    'السطر البديل فيه العلامة مرتين: ' + bare);
});

test('English only: no other script in anything the app shows, and no key left empty', function () {
  /* He asked for English only. The table is the app's whole vocabulary, so
     this is where it is checked: every value is non-empty and carries no
     Arabic (or any other non-Latin script), and every key the interface asks
     for exists. Comments in the source are not shown to anyone and are not
     part of this. */
  const KEYS = Object.keys(i18n.STRINGS);
  assert.ok(KEYS.length > 100, 'the string table looks truncated: ' + KEYS.length + ' keys');
  KEYS.forEach(function (k) {
    const v = i18n.STRINGS[k];
    assert.ok(String(v).trim().length > 0, 'empty string for ' + k);
    assert.ok(!/[\u0600-\u06FF\u0590-\u05FF\u0400-\u04FF]/.test(String(v)),
      k + ' is not English: ' + v);
  });
  /* every key the code asks for exists: tr('x') in the screen and the page */
  const src = fs.readFileSync(path.join(ROOT, 'ui', 'app.js'), 'utf8') +
    fs.readFileSync(path.join(ROOT, 'ui', 'index.html'), 'utf8');
  const asked = new Set();
  const re = /tr\('([a-zA-Z0-9_.]+)'/g;
  let m;
  while ((m = re.exec(src)) !== null) {
    /* a key built at runtime ends with a dot: tr('obs.kind.' + kind). Those
       are checked by the table itself, not by this scan. */
    if (m[1].charAt(m[1].length - 1) === '.') continue;
    asked.add(m[1]);
  }
  const missing = i18n.missingKeys(Array.from(asked));
  assert.deepStrictEqual(missing, [], 'the interface asks for strings that do not exist: ' + missing.join(', '));
  assert.ok(asked.size > 50, 'the key scan found too few keys to be meaningful: ' + asked.size);
});

/* ---------- الحارس: النسخة ما تجيبش اسم راكزا معاها ---------- */
test('شجرة النافذة مفيهاش اسم مستودع راكزا ولا ملفاته', function () {
  const bad = [];
  function walk(dir) {
    fs.readdirSync(dir, { withFileTypes: true }).forEach(function (d) {
      const f = path.join(dir, d.name);
      if (d.isDirectory()) { if (d.name !== 'node_modules') walk(f); return; }
      if (!/\.(js|json|html|css|ps1|yml|md)$/.test(d.name)) return;
      /* الملف ده نفسه فيه النص اللي بندوّر عليه (الاختبار بيسمّي المستودع
         القديم عشان يتأكد إنه مش مقبول)، فهو المستثنى الوحيد. */
      if (path.resolve(f) === path.resolve(__filename)) return;
      const txt = fs.readFileSync(f, 'utf8');
      if (/rakza-tashkhees|Rakza-App-/i.test(txt)) bad.push(path.relative(ROOT, f));
    });
  }
  walk(ROOT);
  assert.deepStrictEqual(bad, [], 'الملفات دي لسه بتشاور على مستودع راكزا: ' + bad.join(', '));
});

test('ملفات الواجهة موجودة ومش فاضية، والقايمة بتشاور على main.js', function () {
  const pkg = JSON.parse(fs.readFileSync(path.join(ROOT, 'package.json'), 'utf8'));
  assert.strictEqual(pkg.main, 'main.js');
  ['main.js', 'preload.js', 'ui/index.html', 'ui/app.js', 'ui/ui.css', 'ui/theme.css', 'ui/i18n.js'].forEach(function (f) {
    const p = path.join(ROOT, f);
    assert.ok(fs.existsSync(p), f + ' ناقص');
    assert.ok(fs.statSync(p).size > 0, f + ' فاضي');
  });
});

test('الواجهة بتشتغل من غير صلاحيات نود، والجسر هو الوحيد', function () {
  const main = fs.readFileSync(path.join(ROOT, 'main.js'), 'utf8');
  assert.ok(/nodeIntegration:\s*false/.test(main), 'nodeIntegration مفتوح');
  assert.ok(/contextIsolation:\s*true/.test(main), 'contextIsolation مقفول');
  const pre = fs.readFileSync(path.join(ROOT, 'preload.js'), 'utf8');
  assert.ok(/contextBridge\.exposeInMainWorld\('ain'/.test(pre), 'الجسر مش مسمّى ain');
  const html = fs.readFileSync(path.join(ROOT, 'ui', 'index.html'), 'utf8');
  assert.ok(/Content-Security-Policy/.test(html), 'مفيش CSP في الصفحة');
});

test('النافذة ما بتبعتش ولا بتمسح حاجة: مفيش أفعال في الجسر', function () {
  const pre = fs.readFileSync(path.join(ROOT, 'preload.js'), 'utf8');
  assert.ok(pre.indexOf('delete') < 0, 'الجسر فيه فعل مسح');
  assert.ok(pre.indexOf('send(') < 0 || pre.indexOf('ipcRenderer.send(') < 0, 'الجسر بيبعت أحداث للعملية الرئيسية');
  const main = fs.readFileSync(path.join(ROOT, 'main.js'), 'utf8');
  assert.ok(main.indexOf("runAin(['status']") >= 0, 'المحرّك بيتنادى بأمر قراءة بس');
  assert.ok(!/runAin\(\['do'/.test(main), 'الشاشة دي بتنده أمر فعل من عيلة do');
});

/* ---------- المحرّك: مضمّن ولا في شجرة التطوير ---------- */
test('المحرّك بيتلاقى مضمّن في النسخة، وبعده في شجرة التطوير، ولو مش موجود بيقول', function () {
  const dir = tmp();
  const appDir = path.join(dir, 'app');
  fs.mkdirSync(appDir, { recursive: true });

  /* ١) مفيش حاجة */
  assert.strictEqual(engineMod.resolveEngine(appDir).where, 'missing');
  assert.strictEqual(engineMod.resolveEngine(appDir).script, null);

  /* ٢) شجرة التطوير: ain.py جنب app/ */
  fs.writeFileSync(path.join(dir, 'ain.py'), '# engine\n');
  const dev = engineMod.resolveEngine(appDir);
  assert.strictEqual(dev.where, 'dev-tree');
  assert.strictEqual(path.basename(dev.script), 'ain.py');
  assert.strictEqual(path.resolve(dev.dir), path.resolve(dir));

  /* ٣) النسخة المتسطّبة: ain.py جوه app/engine، وبيغلب شجرة التطوير */
  fs.mkdirSync(path.join(appDir, 'engine'), { recursive: true });
  fs.writeFileSync(path.join(appDir, 'engine', 'ain.py'), '# bundled\n');
  const bundled = engineMod.resolveEngine(appDir);
  assert.strictEqual(bundled.where, 'bundled');
  assert.strictEqual(path.resolve(bundled.dir), path.resolve(path.join(appDir, 'engine')));
});

/* ---------- التحديث: خلاصة، استكمال، بصمة، تحضير ---------- */
const http = require('http');

function crc32(buf) {
  let c, crc = 0xFFFFFFFF;
  for (let i = 0; i < buf.length; i++) {
    c = (crc ^ buf[i]) & 0xFF;
    for (let k = 0; k < 8; k++) c = c & 1 ? (c >>> 1) ^ 0xEDB88320 : c >>> 1;
    crc = (crc >>> 8) ^ c;
  }
  return (crc ^ 0xFFFFFFFF) >>> 0;
}

/* zip من غير ضغط: الملفات اللي في الاختبار صغيرة، والاختبار لازم يشتغل على
   ويندوز ولينكس من غير أدوات برّه node. */
function makeZip(files) {
  const locals = [], centrals = [];
  let offset = 0;
  Object.keys(files).forEach(function (name) {
    const data = Buffer.from(files[name], 'utf8');
    const nameBuf = Buffer.from(name, 'utf8');
    const crc = crc32(data);
    const lh = Buffer.alloc(30);
    lh.writeUInt32LE(0x04034b50, 0); lh.writeUInt16LE(20, 4);
    lh.writeUInt32LE(crc, 14); lh.writeUInt32LE(data.length, 18); lh.writeUInt32LE(data.length, 22);
    lh.writeUInt16LE(nameBuf.length, 26);
    locals.push(lh, nameBuf, data);
    const ch = Buffer.alloc(46);
    ch.writeUInt32LE(0x02014b50, 0); ch.writeUInt16LE(20, 4); ch.writeUInt16LE(20, 6);
    ch.writeUInt32LE(crc, 16); ch.writeUInt32LE(data.length, 20); ch.writeUInt32LE(data.length, 24);
    ch.writeUInt16LE(nameBuf.length, 28); ch.writeUInt32LE(offset, 42);
    centrals.push(ch, nameBuf);
    offset += lh.length + nameBuf.length + data.length;
  });
  const cd = Buffer.concat(centrals);
  const eocd = Buffer.alloc(22);
  eocd.writeUInt32LE(0x06054b50, 0);
  eocd.writeUInt16LE(Object.keys(files).length, 8);
  eocd.writeUInt16LE(Object.keys(files).length, 10);
  eocd.writeUInt32LE(cd.length, 12);
  eocd.writeUInt32LE(offset, 16);
  return Buffer.concat([Buffer.concat(locals), cd, eocd]);
}

function appZip(version, tamper) {
  const pkg = JSON.stringify({ name: 'ain', version: version });
  const txt = 'hello ' + version + '\n';
  const files = { 'app/package.json': pkg, 'app/x.txt': txt };
  const man = { version: version, files: {
    'package.json': { size: Buffer.byteLength(pkg), sha256: crypto.createHash('sha256').update(pkg).digest('hex') },
    'x.txt': { size: Buffer.byteLength(txt), sha256: crypto.createHash('sha256').update(txt).digest('hex') }
  } };
  files['app/ui-manifest.json'] = JSON.stringify(man);
  if (tamper) files['app/x.txt'] = 'tampered\n';
  return makeZip(files);
}

test('التحديث: الخلاصة لازم تكون كاملة، والفحص بيقول حالته', function () {
  assert.strictEqual(updater.readManifestText('{"version":"1.0.0"}').code, 'BAD_MANIFEST');
  assert.strictEqual(updater.readManifestText(JSON.stringify({ version: '1.0.0', url: 'https://x/y.zip', sha256: 'a'.repeat(64) })).code, 'BAD_MANIFEST');
  assert.strictEqual(updater.readManifestText(JSON.stringify({ version: '1.0.0', url: 'https://x/y.zip', sha256: 'zz', size: 10 })).code, 'BAD_MANIFEST');
  const man = { version: '0.2.0', url: 'https://x/y.zip', sha256: 'a'.repeat(64), size: 10 };
  return updater.check({ current: '0.1.0', manifest: man }).then(function (r) {
    assert.strictEqual(r.state, 'newer');
    assert.strictEqual(r.update.version, '0.2.0');
    return updater.check({ current: '0.2.0', manifest: man });
  }).then(function (r) {
    assert.strictEqual(r.state, 'current');
    assert.strictEqual(r.update, null);
  });
});

test('التحديث: القطع بيسيب اللي نزل، والمرة التانية بتكمّل مش بتبدأ من الأول', function () {
  const zip = appZip('0.1.1', false);
  const sha = crypto.createHash('sha256').update(zip).digest('hex');
  let mode = 'cut';
  const srv = http.createServer(function (req, res) {
    const range = req.headers.range;
    let start = 0;
    if (range) { const m = /bytes=(\d+)-/.exec(range); if (m) start = Number(m[1]); }
    if (start > 0) {
      res.writeHead(206, { 'content-length': zip.length - start });
      return res.end(zip.slice(start));
    }
    res.writeHead(200, { 'content-length': zip.length });
    if (mode === 'cut') { res.write(zip.slice(0, Math.floor(zip.length / 2))); setTimeout(function () { res.destroy(); }, 20); return; }
    res.end(zip);
  });
  const dir = tmp();
  return new Promise(function (resolve) { srv.listen(0, '127.0.0.1', resolve); }).then(function () {
    const info = { version: '0.1.1', url: 'http://127.0.0.1:' + srv.address().port + '/z.zip', sha256: sha, size: zip.length };
    return updater.download(info, { dir: dir }).then(function (bad) {
      assert.strictEqual(bad.ok, false, 'التنزيل المقطوع ما لازمش ينجح');
      const part = path.join(dir, 'Ain-App-0.1.1.zip.part');
      assert.ok(fs.statSync(part).size > 0, 'الناقص اتمسح');
      mode = 'full';
      return updater.download(info, { dir: dir });
    }).then(function (good) {
      assert.strictEqual(good.ok, true);
      assert.strictEqual(good.resumed, true, 'المرة التانية بدأت من الأول بدل ما تكمّل');
      assert.strictEqual(good.bytes, zip.length);
      assert.strictEqual(updater.sha256File(good.file), sha);
      srv.close();
      return good;
    });
  }).then(function (good) {
    /* التحضير: بيتفك جوه مكان التثبيت، والتطبيق الشغال ما بيتلمسش */
    const install = tmp();
    fs.mkdirSync(path.join(install, 'resources', 'app'), { recursive: true });
    fs.writeFileSync(path.join(install, 'resources', 'app', 'package.json'), JSON.stringify({ version: '0.1.0' }));
    return updater.stage({ version: '0.1.1' }, { installDir: install, zipFile: good.file }).then(function (st) {
      assert.strictEqual(st.ok, true, 'التحضير فشل: ' + (st.error || ''));
      assert.strictEqual(st.version, '0.1.1');
      assert.strictEqual(st.files, 2);
      assert.strictEqual(st.hashed, 2);
      const live = JSON.parse(fs.readFileSync(path.join(install, 'resources', 'app', 'package.json'), 'utf8'));
      assert.strictEqual(live.version, '0.1.0', 'التطبيق الشغال اتغيّر والتحضير المفروض ما يلمسوش');
    });
  }).catch(function (e) { try { srv.close(); } catch (x) {} throw e; });
});

test('الفحص عند الفتح: مرة كل ٢٤ ساعة، والنتيجة بتتسجل مش بتتعاد', function () {
  const now = Date.parse('2026-12-14T10:00:00Z');
  assert.strictEqual(updater.shouldCheckOnLaunch(null, now), true, 'أول مرة لازم يفحص');
  assert.strictEqual(updater.shouldCheckOnLaunch({ at: new Date(now - 3600 * 1000).toISOString() }, now), false,
    'فحص قبل ساعة وبيعيد تاني');
  assert.strictEqual(updater.shouldCheckOnLaunch({ at: new Date(now - 25 * 3600 * 1000).toISOString() }, now), true,
    'فات ٢٥ ساعة وما فحصش');
  assert.strictEqual(updater.shouldCheckOnLaunch({ at: 'not a date' }, now), true, 'تاريخ بايظ لازم يفحص');
  const dir = tmp();
  const res = path.join(dir, 'resources');
  fs.mkdirSync(res, { recursive: true });
  assert.strictEqual(updater.readLast(res), null);
  updater.writeLast(res, { state: 'newer', latest: '0.1.2' });
  const got = updater.readLast(res);
  assert.strictEqual(got.state, 'newer');
  assert.strictEqual(got.latest, '0.1.2');
  assert.ok(got.at, 'مفيش وقت للفحص');
});

test('الثقة: رقم من حاجة محسوبة، ومفيش رقم لما مفيش حاجة تتقاس', function () {
  const conf = require(path.join(ROOT, 'confidence.js'));
  const math_ = conf.confidence({ working: { steps: [1], expression: '12 * 7', exact: true } });
  assert.strictEqual(math_.value, 1);
  assert.strictEqual(math_.unit, 'exact computation');
  assert.strictEqual(math_.inputs.computed, true);
  assert.strictEqual(conf.confidence({ working: null }), null,
    'كلام من موديل من غير حساب ولا دليل أخد رقم');
  assert.strictEqual(conf.confidence({ working: { steps: [] } }), null);
  const ev = conf.confidence({ working: null, memory: [{ cosine: 0.82 }, { cosine: 0.62 }], coverage: 0.5 });
  assert.strictEqual(ev.value, 0.66);
  assert.strictEqual(ev.inputs.topCosine, 0.82);
  assert.strictEqual(ev.inputs.passages, 2);
});

test('الأساس: الثقة بتظهر لما فيه رقم، وما بتظهرش لما مفيش', function () {
  const withConf = basisMod.buildBasis({ working: null, modelLabel: 'm', confidence: { value: 1, unit: 'exact computation', inputs: { computed: true } } });
  const row = withConf.filter(function (r) { return r.kind === 'confidence'; })[0];
  assert.ok(row, 'الثقة مش في الأساس');
  assert.strictEqual(row.data.value, 1);
  const without = basisMod.buildBasis({ working: null, modelLabel: 'm', confidence: null });
  assert.strictEqual(without.filter(function (r) { return r.kind === 'confidence'; }).length, 0,
    'خانة الثقة ظهرت من غير رقم');
  assert.deepStrictEqual(basisMod.normalizeBasis(without).length, without.length);
});

test('المرصد: بيسجل وبيرجع الأحدث الأول، والرقم بمدخلاته', function () {
  const observe = require(path.join(ROOT, 'observe.js'));
  const file = path.join(tmp(), 'observations.jsonl');
  const obs = observe.createObserver({ file: file, maxLines: 100 });
  obs.record('ask.route', 'q1', observe.routeMeasure('12 * 7', '12 * 7', false), 'model=none');
  obs.record('update.check', 'feed', { name: 'update.newer', value: 1, unit: 'flag', inputs: { current: '0.1.0' } }, 'newer');
  const rows = obs.recent(10);
  assert.strictEqual(rows.length, 2);
  assert.strictEqual(rows[0].kind, 'update.check', 'الأحدث مش الأول');
  assert.strictEqual(rows[1].kind, 'ask.route');
  assert.strictEqual(rows[1].measure.name, 'ask.route');
  assert.strictEqual(rows[1].measure.value, 1, 'سؤال معادلة بس لازم تغطيته تبقى ١');
  assert.strictEqual(rows[1].measure.inputs.usedModel, false);
  assert.ok(rows[0].at, 'مفيش وقت للسطر');
  fs.appendFileSync(file, '{not json\n');
  assert.strictEqual(obs.recent(10).length, 2);
});

test('المرصد: الملف بيكبر لآخر حد وبعدها الأقدم هو اللي بيروح', function () {
  const observe = require(path.join(ROOT, 'observe.js'));
  const file = path.join(tmp(), 'observations.jsonl');
  const obs = observe.createObserver({ file: file, maxLines: 3 });
  for (let i = 0; i < 6; i++) obs.record('machine.state', 'run' + i, { name: 'machine.ram', value: i, unit: 'GB' }, '');
  assert.strictEqual(obs.count(), 3, 'الملف ما اتقصرش');
  const rows = obs.recent(10);
  assert.deepStrictEqual(rows.map(function (r) { return r.measure.value; }), [5, 4, 3], 'القديم فضل والأحدث راح');
});

test('المرصد: مقياس اختيار الموديل بيحمل الأرقام اللي اتقرر بيها', function () {
  const observe = require(path.join(ROOT, 'observe.js'));
  const m = observe.modelFitMeasure({ ramGb: 32, freeBytes: 20 * 1073741824 }, { id: 'qwen-7b-q3', bytes: 3808391072, minRamGb: 16 }, 'largest-that-fits');
  assert.strictEqual(m.name, 'model.fit');
  assert.strictEqual(m.value, 16);
  assert.strictEqual(m.inputs.ramGb, 32);
  assert.strictEqual(m.inputs.freeGb, 20);
  assert.strictEqual(m.inputs.chosen, 'qwen-7b-q3');
  assert.strictEqual(m.inputs.reason, 'largest-that-fits');
});

test('تنضيف التحضير: بيشيل القديم، بيسيب المستني، وما بيلمسش نسخة الرجوع', function () {
  const install = tmp();
  const stageRoot = path.join(install, '.ain-update', 'stage');
  const oldStage = path.join(stageRoot, '0.1.0', 'app');
  const newStage = path.join(stageRoot, '0.1.1', 'app');
  fs.mkdirSync(oldStage, { recursive: true });
  fs.mkdirSync(newStage, { recursive: true });
  const oldTime = new Date(Date.now() - 7200 * 1000);
  fs.utimesSync(path.join(stageRoot, '0.1.0'), oldTime, oldTime);
  fs.mkdirSync(path.join(install, 'app_prev-0.1.0'), { recursive: true });
  fs.writeFileSync(path.join(install, 'app_prev-0.1.0', 'package.json'), '{"version":"0.1.0"}');
  fs.writeFileSync(path.join(install, '.ain-update', 'swapper-123456.js'), 'x');
  fs.writeFileSync(path.join(install, '.ain-update', 'update.log'), 'log');

  const r = updater.cleanupStaging(install);
  assert.deepStrictEqual(r.removed, ['0.1.0'], 'المحضّر القديم ما اتشالش');
  assert.ok(fs.existsSync(path.join(stageRoot, '0.1.1')), 'المحضّر المستني اتمسح');
  assert.ok(!fs.existsSync(path.join(stageRoot, '0.1.0')), 'المحضّر القديم لسه موجود');
  assert.ok(fs.existsSync(path.join(install, 'app_prev-0.1.0', 'package.json')), 'نسخة الرجوع اتمسحت');
  assert.ok(!fs.existsSync(path.join(install, '.ain-update', 'swapper-123456.js')), 'مساعد قديم فضل');
  assert.ok(fs.existsSync(path.join(install, '.ain-update', 'update.log')), 'اللوج اتمسح');
});

test('بعد التبديل: النسخة الشغالة هي اللي بتأكد، والرقم اللي ما اتغيّرش فشل', function () {
  const dir = tmp();
  const res = path.join(dir, 'resources');
  fs.mkdirSync(res, { recursive: true });
  updater.writeStatusDetail(res, { result: 'ok', from: '0.1.0', to: '0.1.1' });
  assert.strictEqual(updater.readStatusDetail(res).result, 'ok');
  const bad = updater.confirmVersion(res, '0.1.0');
  assert.strictEqual(bad.result, 'fail', 'نسخة ما اتغيّرتش اتسجلت نجاح');
  assert.strictEqual(bad.code, 'VERSION_UNCHANGED');
  updater.writeStatusDetail(res, { result: 'ok', from: '0.1.0', to: '0.1.1' });
  assert.strictEqual(updater.confirmVersion(res, '0.1.1').result, 'ok');
  updater.writeStatusDetail(res, { result: 'rollback', code: 'VERIFY_FAILED', detail: 'x.txt', from: '0.1.0', to: '0.1.1' });
  const rb = updater.confirmVersion(res, '0.1.0');
  assert.strictEqual(rb.result, 'rollback');
  assert.strictEqual(rb.detail, 'x.txt');
});

test('التحديث: بصمة غلط بتمسح الملف، وشجرة متلاعب فيها ما بتتحضرش', function () {
  const zip = appZip('0.1.1', false);
  const sha = crypto.createHash('sha256').update(zip).digest('hex');
  const srv = http.createServer(function (req, res) {
    res.writeHead(200, { 'content-length': zip.length });
    res.end(zip);
  });
  const dir = tmp();
  return new Promise(function (resolve) { srv.listen(0, '127.0.0.1', resolve); }).then(function () {
    const url = 'http://127.0.0.1:' + srv.address().port + '/z.zip';
    return updater.download({ version: '0.1.1', url: url, sha256: 'b'.repeat(64), size: zip.length }, { dir: dir }).then(function (r) {
      assert.strictEqual(r.ok, false);
      assert.strictEqual(r.code, 'HASH');
      assert.deepStrictEqual(fs.readdirSync(dir), [], 'الملف اللي بصمته غلط لسه على الديسك');
      return updater.download({ version: '0.1.1', url: url, sha256: sha, size: zip.length }, { dir: dir });
    }).then(function (r) {
      assert.strictEqual(r.ok, true);
      const bad = path.join(dir, 'bad.zip');
      fs.writeFileSync(bad, appZip('0.1.1', true));
      const install = tmp();
      return updater.stage({ version: '0.1.1' }, { installDir: install, zipFile: bad }).then(function (st) {
        assert.strictEqual(st.ok, false, 'الشجرة المتلاعب فيها اتحضرت');
        assert.strictEqual(st.file, 'x.txt');
        srv.close();
      });
    });
  }).catch(function (e) { try { srv.close(); } catch (x) {} throw e; });
});

test('رسالة عطل الموديل بتتقال بلغة الشاشة، مش عربي في نص شاشة إنجليزي', function () {
  const modelmsg = require(path.join(ROOT, 'modelmsg.js'));
  const AR = /[\u0600-\u06FF]/;
  modelmsg.CODES.forEach(function (code) {
    const en = modelmsg.say(code, 'en');
    const ar = modelmsg.say(code, 'ar');
    assert.ok(en && !AR.test(en), 'كود ' + code + ' مفيش له سطر إنجليزي');
    assert.ok(ar && AR.test(ar), 'كود ' + code + ' مفيش له سطر عربي');
    assert.notStrictEqual(en, ar);
  });
  assert.strictEqual(modelmsg.say('unknown-code', 'en', 'raw text'), 'raw text');
});

test('الموديل لما يرفض، الخطأ بيمشي ومعه كوده', function () {
  const dir = tmp();
  const man = { models: { tiny: { label: 'X', label_en: 'X', bytes: 10, minRamGb: 1, url: 'https://x/y.gguf', sha256: 'a'.repeat(64) } }, limits: {} };
  const inst = lm.createLocalModel({ dir: dir, dataDir: dir, manifest: man, ramGb: 8 });
  return inst.complete('hi', {}).then(function () {
    throw new Error('المفروض يفشل: مفيش مشغّل');
  }, function (e) {
    assert.strictEqual(e.code, 'needs-runner', 'الكود مش موجود على الخطأ');
    fs.writeFileSync(path.join(dir, lm.runnerName()), '');   /* نفس الاسم اللي الكود بيدوّر عليه */
    return inst.complete('hi', {}).then(function () {
      throw new Error('المفروض يفشل: مفيش ملف موديل');
    }, function (e2) {
      assert.strictEqual(e2.code, 'needs-model');
    });
  });
});

test('اسم الموديل بيتقال بلغة الشاشة في الصف والخانه', function () {
  const man = JSON.parse(fs.readFileSync(path.join(ROOT, 'vendor', 'llm', 'model.json'), 'utf8'));
  Object.keys(man.models).forEach(function (id) {
    const m = man.models[id];
    assert.ok(m.label_en && /^[\x20-\x7E]+$/.test(m.label_en), 'موديل ' + id + ' مفيش له اسم إنجليزي');
  });
  assert.strictEqual(i18n.labelFor('en', { label: 'x', label_en: 'English' }), 'English');
  assert.strictEqual(i18n.labelFor('ar', { label: 'x', label_en: 'English' }), 'English',
    'a request for another language still gets the English label');
  assert.strictEqual(i18n.labelFor('en', { label: 'only one' }), 'only one',
    'with no English label the single label it has is shown, not an empty line');
  assert.strictEqual(i18n.labelFor('en', null), '');
});

test('بايثون: المضمّن في النسخة بيتفضّل على اللي على الجهاز', function () {
  const dir = tmp();
  const appDir = path.join(dir, 'app');
  fs.mkdirSync(appDir, { recursive: true });

  const none = engineMod.resolveInterpreter(appDir, 'win32');
  assert.strictEqual(none.where, 'system');
  assert.strictEqual(none.exe, null);

  fs.mkdirSync(path.join(appDir, 'python'), { recursive: true });
  fs.writeFileSync(path.join(appDir, 'python', 'python.exe'), 'x');
  const win = engineMod.resolveInterpreter(appDir, 'win32');
  assert.strictEqual(win.where, 'bundled', 'بايثون المضمّن ما اتلقاش على ويندوز');
  assert.strictEqual(path.basename(win.exe), 'python.exe');

  const posix = engineMod.resolveInterpreter(appDir, 'linux');
  assert.strictEqual(posix.where, 'system', 'على لينكس ما لازمش ياخد python.exe بتاع ويندوز');

  fs.writeFileSync(path.join(appDir, 'python', 'python3'), 'x');
  assert.strictEqual(engineMod.resolveInterpreter(appDir, 'linux').where, 'bundled');
});

test('قايمة بايثون المضمّن ليها بصمة منشورة، والوركفلو بيتحقق منها قبل الفك', function () {
  const man = JSON.parse(fs.readFileSync(path.join(ROOT, 'vendor', 'python', 'python.json'), 'utf8'));
  assert.ok(/^[0-9a-f]{64}$/.test(man.sha256), 'بصمة بايثون مش sha256');
  assert.ok(man.bytes > 1000000, 'حجم بايثون مش معقول');
  assert.ok(/^https:\/\/www\.python\.org\//.test(man.url), 'الرابط مش من python.org');
  assert.ok(/spdx\.json$/.test(man.source), 'مفيش مصدر منشور للبصمة');
  const wf = fs.readFileSync(path.join(ROOT, '..', '.github', 'workflows', 'build-windows.yml'), 'utf8');
  assert.ok(/Bundle the Python runtime/.test(wf), 'الوركفلو مفيش فيه خطوة حزم بايثون');
  assert.ok(/Get-FileHash \$zip -Algorithm SHA256/.test(wf), 'الوركفلو مش بيتحقق من بصمة بايثون');
  const i = wf.indexOf('Bundle the Python runtime');
  const j = wf.indexOf('Put the app where Electron looks for it');
  assert.ok(i < j, 'حزم بايثون لازم يبقى قبل نسخ app إلى resources');
});

test('النسخة اللي بتتشحن فيها المحرّك — الوركفلو بينسخه قبل ما يتحزم', function () {
  const wf = fs.readFileSync(path.join(ROOT, '..', '.github', 'workflows', 'build-windows.yml'), 'utf8');
  const bundleAt = wf.indexOf('Bundle the engine next to the app');
  const copyAt = wf.indexOf('Put the app where Electron looks for it');
  assert.ok(bundleAt > 0, 'الوركفلو مفيش فيه خطوة بتحزم المحرّك');
  assert.ok(copyAt > bundleAt, 'خطوة حزم المحرّك لازم تبقى قبل نسخ app إلى resources');
  assert.ok(/Copy-Item -Path 'ain\*\.py'/.test(wf), 'خطوة الحزم مش بتنسخ ملفات ain*.py');
  const main = fs.readFileSync(path.join(ROOT, 'main.js'), 'utf8');
  assert.ok(/require\('\.\/engine'\)/.test(main), 'main.js مش بيستخدم محدد مسار المحرّك');
  assert.ok(main.indexOf("path.join(ROOT, 'ain.py')") < 0, 'main.js لسه بينادي مسار المحرّك القديم');
});

/* ---------- التنزيل: القطع مش تلف ----------
   السيرفر المحلي هنا بيرد على Range، وبينزّل نص الملف الأول في وضع cut.
   المحتوى معروف بايت ببايت (مش عشوائي) عشان الفرق يبان في مكانه بالظبط لو
   حصل: مقارنة الملف كله بايت ببايت، مش بصمة بس. */
function knownBytes(n) {
  const b = Buffer.alloc(n);
  for (let i = 0; i < n; i++) b[i] = i % 251;
  return b;
}

/* سيرفر واحد لكل اختبار، وبوضع بيتغيّر بين المحاولات.
   السبب: على ويندوز، فتح بورت اتقفل لسه بيطلع EADDRINUSE (TIME_WAIT)، فإعادة
   استخدام نفس البورت بين محاولتين كانت بتفشل الاختبار على الرانر وهي شغالة
   على لينكس. السيرفر الواحد بيشيل الاحتمال ده من أصله. */
function serveRange(payload, opts) {
  opts = opts || {};
  const http = require('http');
  const seen = [];
  const state = { mode: opts.cut ? 'cut' : 'ok', cut: opts.cut || 0, corrupt: !!opts.corrupt, status: 206 };
  const server = http.createServer(function (req, res) {
    const range = req.headers.range || '';
    seen.push(range);
    const m = /^bytes=(\d+)-$/.exec(range);
    const start = m ? Number(m[1]) : 0;
    const body = Buffer.from(payload);
    if (state.corrupt) body[5] = body[5] ^ 0xff;
    const slice = body.slice(start);
    if (state.status === 200) {
      /* سيرفر بيرفض الاستكمال: بيبعت الملف كله بـ٢٠٠ مهما طلبنا. */
      res.writeHead(200, { 'Content-Length': String(body.length) });
      res.end(body);
      return;
    }
    res.writeHead(206, {
      'Content-Range': 'bytes ' + start + '-' + (body.length - 1) + '/' + body.length,
      'Content-Length': String(slice.length)
    });
    if (state.mode === 'cut' && start === 0) {
      res.write(slice.slice(0, state.cut));
      setTimeout(function () { try { res.socket.destroy(); } catch (e) {} }, 30);
      return;
    }
    res.end(slice);
  });
  return { server: server, seen: seen, state: state };
}

/* الجسر اللي بيتحاكي fetchStream: بيمرّر الهيدرز زي ما هي، وده كان العيب في
   أول محاولة — الهيلبر كان بيبلع Range فالطلب التاني ما كانش بيطلب الباقي. */
function httpFetch() {
  return function (url, onRes, hops, headers) {
    const http = require('http');
    return new Promise(function (resolve, reject) {
      const req = http.get(url, { headers: headers || {} }, function (res) {
        onRes(res);
        res.on('end', resolve);
        res.on('close', resolve);
      });
      req.on('error', reject);
    });
  };
}

function modelHarness(payload, port, dir) {
  const sha = crypto.createHash('sha256').update(payload).digest('hex');
  const meta = { models: { t: { id: 't', label: 't', bytes: payload.length, sha256: sha, minRamGb: 1,
    url: 'http://127.0.0.1:' + port + '/m.gguf', license: 'x' } }, limits: {} };
  const inst = lm.createLocalModel({ dir: path.join(ROOT, 'vendor', 'llm'), dataDir: dir, ramGb: 8,
    freeBytes: 1e12, manifest: meta, fetch: httpFetch() });
  inst.setChosen({ fileName: 'm.gguf', id: 't', label: 't', bytes: payload.length });
  return { inst: inst, sha: sha, meta: meta };
}

test('الاتصال اللي بيقطع بيسيب اللي نزل، والمحاولة التانية بتكمّل من نفس البايت', async function () {
  const payload = knownBytes(1000);
  const CUT = 400;
  const dir = tmp();
  const srv = serveRange(payload, { cut: CUT });
  await new Promise(function (r) { srv.server.listen(0, '127.0.0.1', r); });
  const port = srv.server.address().port;
  const h = modelHarness(payload, port, dir);

  const first = await h.inst.downloadModel();
  assert.strictEqual(first.ok, false);
  assert.strictEqual(first.code, 'net', 'القطع لازم يتعامل كشبكة مش كملف تالف');
  const part = path.join(dir, 'models', 'm.gguf.part');
  assert.ok(fs.existsSync(part), 'الملف اللي نزل نصه اتمسح');
  const kept = fs.statSync(part).size;
  /* مش بنطلب عدد بايتات بالظبط: اللي وصل هو اللي المفروض يتحفظ، وممكن يقل
     عن اللي السيرفر كتبه حسب المخزن المؤقت. الشرط: مش أكتر من الكل. ولو
     رانر بطيء وصل صفر بايت قبل القطع، المحاولة التانية بتبقى تنزيل كامل —
     الاختبار بيغطي الحالتين بدل ما يفشل على توقيت. */
  assert.ok(kept <= CUT, 'المحفوظ أكتر من اللي اتبعت: ' + kept);
  assert.ok(/بيكمّل من مكانه/.test(first.message), 'الرسالة لازم تقول إنه بيكمّل: ' + first.message);

  /* نفس السيرفر بقى بيكمّل — من غير ما نقفل ونفتح بورت تاني. */
  srv.state.mode = 'ok';
  const second = await h.inst.downloadModel();
  srv.server.close();

  assert.strictEqual(second.ok, true, 'الاستكمال فشل: ' + JSON.stringify(second));
  const wantRange = kept > 0 ? 'bytes=' + kept + '-' : '';
  assert.strictEqual(srv.seen[1], wantRange, 'الطلب التاني ما طلبش الباقي من عند ' + kept + ' (طلب: ' + srv.seen[1] + ')');
  const got = fs.readFileSync(path.join(dir, 'models', 'm.gguf'));
  assert.strictEqual(got.length, payload.length, 'طول الملف بعد الاستكمال');
  for (let i = 0; i < payload.length; i++) {
    if (got[i] !== payload[i]) assert.fail('أول بايت مختلف عند ' + i + ': ' + got[i] + ' بدل ' + payload[i]);
  }
  assert.ok(!fs.existsSync(part), 'الملف المؤقت فضل بعد النجاح');
});

test('ملف بصمته غلط بيتشال، ورسالته مختلفة عن رسالة القطع', async function () {
  const payload = knownBytes(500);
  const dir = tmp();
  const srv = serveRange(payload, { corrupt: true });
  await new Promise(function (r) { srv.server.listen(0, '127.0.0.1', r); });
  const port = srv.server.address().port;
  const h = modelHarness(payload, port, dir);
  const r = await h.inst.downloadModel();
  srv.server.close();
  assert.strictEqual(r.ok, false);
  assert.strictEqual(r.code, 'sha256', 'التلف لازم يتعامل كتلف مش كشبكة: ' + JSON.stringify(r));
  assert.ok(!fs.existsSync(path.join(dir, 'models', 'm.gguf.part')), 'ملف تالف فضل على الديسك');
  assert.ok(!fs.existsSync(path.join(dir, 'models', 'm.gguf')), 'ملف تالف اتحط مكان الموديل');
  assert.ok(/اتمسح/.test(r.message), 'رسالة التلف لازم تقول إن الملف اتمسح: ' + r.message);
});

test('السيرفر اللي بيرفض الاستكمال (٢٠٠) بيعيد الكتابة من الأول، مش فوق القديم', async function () {
  const payload = knownBytes(300);
  const dir = tmp();
  const srv = serveRange(payload, { cut: 100 });
  await new Promise(function (r) { srv.server.listen(0, '127.0.0.1', r); });
  const port = srv.server.address().port;
  const h = modelHarness(payload, port, dir);
  await h.inst.downloadModel();
  const part = path.join(dir, 'models', 'm.gguf.part');
  assert.ok(fs.existsSync(part), 'مفيش ملف مؤقت بعد القطع');

  srv.state.mode = 'ok';
  srv.state.status = 200;          /* السيرفر بقى يرد ٢٠٠ بالمحتوى كله */
  const again = await h.inst.downloadModel();
  srv.server.close();
  assert.strictEqual(again.ok, true, JSON.stringify(again));
  const got = fs.readFileSync(path.join(dir, 'models', 'm.gguf'));
  assert.strictEqual(got.length, payload.length, 'الملف بقى أطول — الكتابة كانت فوق القديم');
  for (let i = 0; i < payload.length; i++) if (got[i] !== payload[i]) assert.fail('بايت مختلف عند ' + i);
});

/* ---------- المشغّل ---------- */
/* ---------- التحديث بالفرق ---------- */
const deltaMod = require(path.join(ROOT, 'delta.js'));
const mkMod = require(path.join(ROOT, '..', 'build', 'make-manifest.js'));

/* نسخة على الديسك: الملفات + package.json + القايمة اللي بيسألها التحديث. */
function makeTree(dir, version, files) {
  fs.mkdirSync(dir, { recursive: true });
  Object.keys(files).forEach(function (n) {
    const f = path.join(dir, n.split('/').join(path.sep));
    fs.mkdirSync(path.dirname(f), { recursive: true });
    fs.writeFileSync(f, files[n], 'utf8');
  });
  fs.writeFileSync(path.join(dir, 'package.json'), JSON.stringify({ version: version }), 'utf8');
  const man = { version: version, at: new Date().toISOString(), files: mkMod.walk(dir, '', {}) };
  return man;
}

test('الفرق بينزّل الملفات اللي اتغيرت بس', function () {
  const root = tmp('ain-delta-');
  const live = path.join(root, 'live');
  const man = makeTree(live, '0.1.4', { 'a.txt': 'one', 'b.txt': 'two' });
  fs.writeFileSync(path.join(live, 'ui-manifest.json'), JSON.stringify(man), 'utf8');
  const next = makeTree(path.join(root, 'next'), '0.1.5', { 'a.txt': 'one', 'b.txt': 'TWO', 'c.txt': 'three' });
  const p = deltaMod.plan({ appDir: live, manifest: next, version: '0.1.5', repo: 'o/r', freeBytes: 1e9 });
  assert.strictEqual(p.ok, true, JSON.stringify(p));
  assert.deepStrictEqual(p.files.map(function (f) { return f.name; }), ['b.txt', 'c.txt', 'package.json']);
  assert.strictEqual(p.reused, 1);
  assert.ok(p.files[0].url.indexOf('/releases/download/v0.1.5/') > 0);
});

test('الفرق بيرفض قبل أي تنزيل لو الإصدار مش ناشر ملفاته', function () {
  const root = tmp('ain-delta-');
  const live = path.join(root, 'live');
  const man = makeTree(live, '0.1.4', { 'a.txt': 'one' });
  fs.writeFileSync(path.join(live, 'ui-manifest.json'), JSON.stringify(man), 'utf8');
  const next = makeTree(path.join(root, 'next'), '0.1.5', { 'a.txt': 'TWO' });
  Object.keys(next.files).forEach(function (n) { delete next.files[n].asset; });
  const p = deltaMod.plan({ appDir: live, manifest: next, version: '0.1.5', repo: 'o/r', freeBytes: 1e9 });
  assert.strictEqual(p.ok, false);
  assert.strictEqual(p.code, 'NO_ASSETS');
  assert.strictEqual(p.canFull, true);
});

test('الفرق بيرفض لو التثبيت مفيهوش قايمة، ومابيخمّنش', function () {
  const root = tmp('ain-delta-');
  const live = path.join(root, 'live');
  makeTree(live, '0.1.4', { 'a.txt': 'one' });
  const next = makeTree(path.join(root, 'next'), '0.1.5', { 'a.txt': 'TWO' });
  const p = deltaMod.plan({ appDir: live, manifest: next, version: '0.1.5', repo: 'o/r', freeBytes: 1e9 });
  assert.strictEqual(p.ok, false);
  assert.strictEqual(p.code, 'NO_LOCAL_MANIFEST');
});

test('ملف بصمته مش زي القايمة بيتقفل قبل ما يتحسب نازل', async function () {
  const root = tmp('ain-delta-');
  const live = path.join(root, 'live');
  const man = makeTree(live, '0.1.4', { 'a.txt': 'one' });
  fs.writeFileSync(path.join(live, 'ui-manifest.json'), JSON.stringify(man), 'utf8');
  const next = makeTree(path.join(root, 'next'), '0.1.5', { 'a.txt': 'TWO' });
  const p = deltaMod.plan({ appDir: live, manifest: next, version: '0.1.5', repo: 'o/r', freeBytes: 1e9 });
  assert.strictEqual(p.ok, true, JSON.stringify(p));
  const wrong = function (url, dest) { fs.writeFileSync(dest, 'XXX', 'utf8'); return Promise.resolve({ status: 200, bytes: 3 }); };
  const r = await deltaMod.download(p, { dir: path.join(root, 'dl'), fetch: wrong });
  assert.strictEqual(r.ok, false);
  assert.strictEqual(r.code, 'HASH');
  assert.strictEqual(r.canFull, true);
});

test('التحضير بيبني الشجرة كاملة ومابيكتبش في التثبيت الشغال', function () {
  const root = tmp('ain-delta-');
  const install = path.join(root, 'install');
  const live = path.join(install, 'resources', 'app');
  const man = makeTree(live, '0.1.4', { 'a.txt': 'one', 'b.txt': 'two', 'node_modules/x.js': 'keep me' });
  fs.writeFileSync(path.join(live, 'ui-manifest.json'), JSON.stringify(man), 'utf8');
  /* ملف جوه node_modules مش في القايمة: لازم يفضل في الشجرة المحضّرة. */
  delete man.files['node_modules/x.js'];
  fs.writeFileSync(path.join(live, 'ui-manifest.json'), JSON.stringify(man), 'utf8');

  const next = makeTree(path.join(root, 'next'), '0.1.5', { 'a.txt': 'one', 'b.txt': 'TWO' });
  const p = deltaMod.plan({ appDir: live, manifest: next, version: '0.1.5', repo: 'o/r', freeBytes: 1e9 });
  assert.strictEqual(p.ok, true, JSON.stringify(p));
  const dl = path.join(root, 'dl');
  fs.mkdirSync(dl, { recursive: true });
  const content = { 'package.json': JSON.stringify({ version: '0.1.5' }), 'b.txt': 'TWO' };
  const files = p.files.map(function (f) {
    const local = path.join(dl, f.asset);
    fs.writeFileSync(local, content[f.name], 'utf8');
    return { name: f.name, local: local };
  });
  const st = deltaMod.stage(p, { installDir: install, files: files, manifestText: JSON.stringify(next) });
  assert.strictEqual(st.ok, true, JSON.stringify(st));
  assert.strictEqual(fs.readFileSync(path.join(live, 'b.txt'), 'utf8'), 'two');
  assert.strictEqual(fs.readFileSync(path.join(st.dir, 'b.txt'), 'utf8'), 'TWO');
  assert.strictEqual(fs.readFileSync(path.join(st.dir, 'node_modules', 'x.js'), 'utf8'), 'keep me');
  assert.strictEqual(JSON.parse(fs.readFileSync(path.join(st.dir, 'package.json'), 'utf8')).version, '0.1.5');
});

test('الملف اللي اتشال من الإصدار بيتشال من الشجرة المحضّرة', function () {
  const root = tmp('ain-delta-');
  const install = path.join(root, 'install');
  const live = path.join(install, 'resources', 'app');
  const man = makeTree(live, '0.1.4', { 'a.txt': 'one', 'old.txt': 'bye' });
  fs.writeFileSync(path.join(live, 'ui-manifest.json'), JSON.stringify(man), 'utf8');
  const next = makeTree(path.join(root, 'next'), '0.1.5', { 'a.txt': 'one' });
  const p = deltaMod.plan({ appDir: live, manifest: next, version: '0.1.5', repo: 'o/r', freeBytes: 1e9 });
  assert.strictEqual(p.ok, true, JSON.stringify(p));
  assert.deepStrictEqual(p.removed, ['old.txt']);
  const dl = path.join(root, 'dl');
  fs.mkdirSync(dl, { recursive: true });
  const files = p.files.map(function (f) {
    const local = path.join(dl, f.asset);
    fs.writeFileSync(local, JSON.stringify({ version: '0.1.5' }), 'utf8');
    return { name: f.name, local: local };
  });
  const st = deltaMod.stage(p, { installDir: install, files: files, manifestText: JSON.stringify(next) });
  assert.strictEqual(st.ok, true, JSON.stringify(st));
  assert.strictEqual(fs.existsSync(path.join(st.dir, 'old.txt')), false);
});

/* ---------- العامل في الخلفية ---------- */
const W = require(path.join(ROOT, 'workerlib.js'));
const { spawnSync } = require('child_process');

function wdir() { const d = tmp('ain-worker-'); return d; }

test('العامل: الشغلانة اللي بدأت ومكتوبش لها نهاية بتبقى «اتقطعت» بسبب', function () {
  const q = { version: 1, jobs: [
    { id: 'a', kind: 'engine', state: 'running', startedAt: '2026-12-16T10:00:00Z' },
    { id: 'b', kind: 'update-check', state: 'done', result: 'current' }
  ] };
  const r = W.reconcile(q, { why: 'the worker stopped while this was running' });
  assert.deepStrictEqual(r.changed, ['a']);
  assert.strictEqual(q.jobs[0].state, 'interrupted');
  assert.strictEqual(q.jobs[0].why, 'the worker stopped while this was running');
  assert.ok(q.jobs[0].endedAt, 'interrupted job has no end time');
  assert.strictEqual(q.jobs[1].state, 'done', 'a finished job was touched');
});

test('العامل: الحالة من حقل واحد، ومفيش شغلانة «شغالة» وعاملة ميت', function () {
  const job = { id: 'a', kind: 'engine', state: 'running' };
  const dead = W.stateOf(job, { workerAlive: false, heartbeatAgeMs: 40000 });
  assert.strictEqual(dead.state, 'interrupted');
  assert.ok(/not running/.test(dead.why) && /40s/.test(dead.why), 'the reason does not say why: ' + dead.why);
  const live = W.stateOf(job, { workerAlive: true, heartbeatAgeMs: 1000 });
  assert.strictEqual(live.state, 'running');
  const done = W.stateOf({ id: 'b', kind: 'engine', state: 'done', result: 'exit 0' }, { workerAlive: false, heartbeatAgeMs: null });
  assert.strictEqual(done.state, 'done', 'a finished job changed state because the worker is gone');
  assert.deepStrictEqual(Object.keys(done).sort(), ['state', 'why'], 'the state carries more than one verdict');
});

test('العامل: مفيش نبضة = مش عارف، والسبب مكتوب', function () {
  const d = wdir();
  W.saveQueue(d, { version: 1, jobs: [{ id: 'a', kind: 'engine', state: 'done', result: 'exit 0' }] });
  const s = W.summarize(d, { now: Date.now() });
  assert.strictEqual(s.workerAlive, false);
  assert.strictEqual(s.heartbeatAgeMs, null);
  assert.ok(/never written a heartbeat/.test(s.unknownWhy), 'unknown does not say what is missing: ' + s.unknownWhy);
});

test('العامل: قايمة مش مقروءة بتقول كده بدل ما تخمّن', function () {
  const d = wdir();
  W.ensureDir(d);
  fs.writeFileSync(W.queueFile(d), '{ not json', 'utf8');
  const s = W.summarize(d, { now: Date.now() });
  assert.strictEqual(s.ok, false);
  assert.ok(/not readable/.test(s.unknownWhy), 'the reason is missing: ' + s.unknownWhy);
});

test('العامل: السطر بيتكتب ويتقرا بنفس الشكل، والقيمة اللي فيها مسافة بين علامات', function () {
  const line = W.formatEvent('job.fail', { id: 'x1', code: 'NETWORK', why: 'connect refused to the feed' });
  assert.ok(/job\.fail/.test(line), line);
  assert.ok(/why="connect refused to the feed"/.test(line), 'a value with spaces was not quoted: ' + line);
  assert.ok(/^\d{4}-\d{2}-\d{2}T/.test(line), 'no timestamp: ' + line);
});

test('العامل: آخر سطر وقوف بيتقرا بسبب وبالتفصيل', function () {
  const d = wdir();
  W.appendEvent(d, 'start', { pid: 1 });
  W.appendEvent(d, 'stop', { reason: 'signal', signal: 'SIGTERM' });
  const s = W.lastStop(d);
  assert.strictEqual(s.reason, 'signal');
  assert.strictEqual(s.detail, 'SIGTERM');
});

test('العامل نفسه: شغلانة مش من المسموح بتتكتب لها نهاية، والعامل بيقف بسبب', function () {
  const d = wdir();
  W.saveQueue(d, { version: 1, jobs: [{ id: 'x', kind: 'not-a-job', args: [], state: 'waiting' }] });
  const r = spawnSync(process.execPath, [path.join(ROOT, 'worker.js'), '--dir', d, '--app', ROOT,
    '--version', '0.0.0', '--resources', d, '--idle-exit-ms', '1500', '--source', 'test'], { encoding: 'utf8', timeout: 30000 });
  const lines = W.tailEvents(d, 50);
  assert.ok(lines.some(function (l) { return /job\.start id=x/.test(l); }), 'no start line: ' + lines.join(' | '));
  assert.ok(lines.some(function (l) { return /job\.fail id=x .*code=NOT_ALLOWED/.test(l); }), 'no refusal line: ' + lines.join(' | '));
  assert.ok(lines.some(function (l) { return /stop .*reason=idle/.test(l); }), 'the worker stopped without a stop line: ' + lines.join(' | '));
  assert.strictEqual(r.status, 0, 'the worker exited non-zero: ' + r.stderr);
});

test('العامل نفسه: شغلانة سايبها «شغالة» بتتحول «اتقطعت» قبل أي شغل تاني', function () {
  const d = wdir();
  W.saveQueue(d, { version: 1, jobs: [{ id: 'old', kind: 'engine', args: [], state: 'running', startedAt: '2026-12-16T10:00:00Z' }] });
  spawnSync(process.execPath, [path.join(ROOT, 'worker.js'), '--dir', d, '--app', ROOT,
    '--version', '0.0.0', '--resources', d, '--idle-exit-ms', '1500', '--source', 'test'], { encoding: 'utf8', timeout: 30000 });
  const lines = W.tailEvents(d, 50);
  assert.ok(lines.some(function (l) { return /job\.interrupted id=old/.test(l); }), 'no interrupted line: ' + lines.join(' | '));
  const q = W.loadQueue(d).queue;
  assert.strictEqual(q.jobs[0].state, 'interrupted');
  assert.ok(q.jobs[0].why, 'no reason on the interrupted job');
});

test('الأيقونة: السطر بيقول حدودها الحقيقية، والسطر مش بيدّعي إنها ظاهرة', function () {
  const line = W.trayFacts({ isDestroyed: function () { return false; }, getBounds: function () { return { x: 1650, y: 1040, width: 16, height: 16 }; } }, 'Background: running, nothing waiting');
  assert.ok(/^tray: exists destroyed=false bounds 1650,1040 16x16/.test(line), 'the line does not carry the real bounds: ' + line);
  assert.ok(/tooltip="Background: running, nothing waiting"/.test(line), 'the line does not carry what the icon says: ' + line);
  assert.ok(!/visible/.test(line), 'the line claims a visibility it cannot know: ' + line);
});

test('الأيقونة: حدود صفر بتبان كصفر مش كنجاح، والقراية اللي بترمي بتقول إنها مقدرتش', function () {
  const zero = W.trayFacts({ isDestroyed: function () { return false; }, getBounds: function () { return { x: 0, y: 0, width: 0, height: 0 }; } }, '');
  assert.ok(/bounds 0x0/.test(zero), 'a zero rect was not named as zero: ' + zero);
  const bad = W.trayFacts({ isDestroyed: function () { throw new Error('no window'); }, getBounds: function () { throw new Error('not supported'); } }, '');
  assert.ok(/destroyed=unknown \(no window\)/.test(bad), 'a throwing isDestroyed was not reported as unknown: ' + bad);
  assert.ok(/bounds unreadable: not supported/.test(bad), 'a throwing getBounds was not reported as unreadable: ' + bad);
  assert.strictEqual(W.trayFacts(null, ''), 'tray: none');
});

test('القايمة: فيها فتح وحالة وخروج، والحالة هي نفس جملة الشاشة، و«وقّف» مابيشتغلش من غير شغل', function () {
  const running = { workerAlive: true, runningNow: { id: 'u1', kind: 'update-check' }, heartbeatAgeMs: 900, lastStop: null, rows: [] };
  const t = W.trayMenuTemplate(running);
  const ids = t.map(function (i) { return i.id; }).filter(Boolean);
  assert.ok(ids.indexOf('open') >= 0, 'no open item: ' + ids.join(','));
  assert.ok(ids.indexOf('status') >= 0, 'no status item: ' + ids.join(','));
  assert.ok(ids.indexOf('quit') >= 0, 'no quit item: ' + ids.join(','));
  const status = t.filter(function (i) { return i.id === 'status'; })[0];
  assert.strictEqual(status.label, W.traySentence(running), 'the status item does not carry the sentence');
  assert.ok(/working on update-check/.test(status.label), 'the status item does not say what it is working on: ' + status.label);
  assert.strictEqual(status.enabled, false, 'the status item can be clicked');
  assert.strictEqual(t.filter(function (i) { return i.id === 'stop'; })[0].enabled, true, 'stop is off while a job runs');

  const idle = { workerAlive: true, runningNow: null, heartbeatAgeMs: 900, lastStop: null, rows: [] };
  const t2 = W.trayMenuTemplate(idle);
  assert.strictEqual(t2.filter(function (i) { return i.id === 'stop'; })[0].enabled, false, 'stop is on with nothing running');
  assert.strictEqual(t2.filter(function (i) { return i.id === 'quit-worker'; })[0].enabled, true, 'the worker cannot be quit while it runs');
  assert.strictEqual(W.traySentence(idle), 'Ain: running, nothing waiting');

  const dead = { workerAlive: false, runningNow: null, heartbeatAgeMs: 12000, lastStop: { reason: 'idle' }, rows: [] };
  assert.strictEqual(W.traySentence(dead), 'Ain: worker stopped 12s ago (idle)');
  assert.strictEqual(W.trayMenuTemplate(dead).filter(function (i) { return i.id === 'quit-worker'; })[0].enabled, false, 'a dead worker can still be quit');
  assert.strictEqual(W.traySentence({ workerAlive: false, heartbeatAgeMs: null }), 'Ain: worker never started');
});

test('main.js: كل دالة بينادي عليها الشريط موجودة في الملف', function () {
  /* الحاجات اللي بتبني الأيقونة وقايمتها بتنادي دوال تانية. لما اتغيّرت
     القايمة مرة، أربع دوال اتشالت معاها والسويت ماحسّتش، لأن السويت مابتحمّلش
     Electron. الاختبار ده بيقرا الملف كنص ويتأكد إن الأسماء موجودة. */
  const src = fs.readFileSync(path.join(ROOT, 'main.js'), 'utf8');
  const needed = ['showMainWindow', 'stopCurrentJob', 'quitWorker', 'trayFacts', 'traySentence',
    'buildTrayMenu', 'makeTray', 'workerState', 'startWorker', 'createWindow'];
  const missing = needed.filter(function (n) { return !new RegExp('function ' + n + '\\s*\\(').test(src); });
  assert.deepStrictEqual(missing, [], 'these functions are called by the tray but not defined: ' + missing.join(', '));
});

test('مفيش أخضر فاضي: آخر شغلانة اتقطعت بتتقال حتى والعامل شغال', function () {
  const alive = { workerAlive: true, runningNow: null, heartbeatAgeMs: 800, lastStop: null,
    rows: [{ state: 'interrupted', why: 'the app was closed while it ran' }, { state: 'done', why: 'exit 0' }] };
  const line = W.traySentence(alive);
  assert.ok(/last job interrupted/.test(line), 'the tray does not mention the interrupted job: ' + line);
  assert.ok(/the app was closed while it ran/.test(line), 'the tray does not give the reason: ' + line);
  const clean = { workerAlive: true, runningNow: null, heartbeatAgeMs: 800, lastStop: null, rows: [{ state: 'done', why: 'exit 0' }] };
  assert.strictEqual(W.traySentence(clean), 'Ain: running, nothing waiting');
  const failed = { workerAlive: true, runningNow: null, heartbeatAgeMs: 800, rows: [{ state: 'failed', why: 'exit 2' }] };
  assert.ok(/last job failed \(exit 2\)/.test(W.traySentence(failed)), 'a failed job is not named: ' + W.traySentence(failed));
});

test('القفل: رقم عملية اتعاد استخدامه مابيمنعش العامل، والقفل بيتاخد بسبب مكتوب', function () {
  /* على ويندوز الرقم بيتاخد من برنامج تاني بعد إعادة تشغيل، فالقفل القديم
     بيبان «عايش». العامل لازم يفرّق بالق heartbeat: صاحبه عايش بس قلبه واقف
     من ساعات يعني مش هو. */
  const d = wdir();
  W.ensureDir(d);
  const old = '2026-12-16T10:00:00Z';
  fs.writeFileSync(W.lockFile(d), JSON.stringify({ pid: process.pid, at: old }), 'utf8');
  fs.writeFileSync(W.heartbeatFile(d), JSON.stringify({ pid: process.pid, at: old, jobId: '' }), 'utf8');
  W.saveQueue(d, { version: 1, jobs: [] });
  spawnSync(process.execPath, [path.join(ROOT, 'worker.js'), '--dir', d, '--app', ROOT,
    '--version', '0.0.0', '--resources', d, '--idle-exit-ms', '1200', '--source', 'test'],
    { encoding: 'utf8', timeout: 30000 });
  const lines = W.tailEvents(d, 60);
  assert.ok(lines.some(function (l) { return /lock\.stale/.test(l); }), 'no lock.stale line: ' + lines.join(' | '));
  assert.ok(lines.some(function (l) { return /its heartbeat is \d+s old/.test(l); }), 'the takeover line does not say why: ' + lines.join(' | '));
  assert.ok(!lines.some(function (l) { return /already running/.test(l); }), 'the worker gave up because of a reused pid');
  assert.ok(lines.some(function (l) { return /start pid=/.test(l); }), 'the worker never started: ' + lines.join(' | '));
});

test('English only: the page itself carries no other script before any script runs', function () {
  /* The screenshot that started this showed Arabic headings in Settings while
     the rest of the screen was English: the page's own text was Arabic and
     only the labels the script rewrote became English. So the page is checked
     directly, with its comments stripped, because comments are never shown. */
  const html = fs.readFileSync(path.join(ROOT, 'ui', 'index.html'), 'utf8');
  const visible = html.replace(/<!--[\s\S]*?-->/g, '');
  const bad = visible.match(/[\u0600-\u06FF\u0590-\u05FF\u0400-\u04FF]/g) || [];
  assert.strictEqual(bad.length, 0, 'the page still shows ' + bad.length + ' characters of another script');
  assert.ok(/<title>Ain<\/title>/.test(visible), 'the window title is not the app name');
  const i18nSrc = fs.readFileSync(path.join(ROOT, 'ui', 'i18n.js'), 'utf8');
  assert.ok(!/[\u0600-\u06FF]/.test(i18nSrc.split('const STRINGS = {')[1].split('\n};')[0]),
    'the string table still carries another script');
});

/* ---------- the Programs screen ---------- */
test('Programs: the screen can only ask the engine for the commands it is allowed', function () {
  const pg = require(path.join(ROOT, 'ui', 'programs.js'));
  assert.strictEqual(pg.buildOpenArgs('  '), null, 'an empty program name built a command');
  assert.deepStrictEqual(pg.buildOpenArgs(' notepad.exe '), ['drive', 'open', 'notepad.exe', '--timeout', '25', '--json']);
  assert.strictEqual(pg.buildPlanArgs(null, 'x'), null, 'a plan was built with no window');
  assert.deepStrictEqual(pg.buildPlanArgs({ handle: 12, pid: 34 }, 'hello'),
    ['drive', 'plan', '--handle', '12', '--pid', '34', '--text', 'hello', '--json']);
  const doArgs = pg.buildDoArgs({ handle: 12, pid: 34 }, 'hello');
  assert.ok(doArgs.indexOf('--expect') >= 0, 'the action does not carry what it expects: ' + doArgs.join(' '));
  assert.strictEqual(doArgs.filter(function (a) { return a === 'hello'; }).length, 2,
    'the text is not used for both writing and expecting: ' + doArgs.join(' '));
  assert.strictEqual(pg.buildCloseArgs({ pid: 1 }), null, 'a close was built with no handle');
  assert.strictEqual(pg.allowed(['do', 'organize']), false, 'the screen may run a command it never declared');
  assert.strictEqual(pg.allowed(['drive', 'open', 'notepad.exe']), true);
});

test('Programs: every line the screen shows comes from the engine answer, refusals included', function () {
  const pg = require(path.join(ROOT, 'ui', 'programs.js'));

  const off = pg.describeAnswer('windows', { ok: false, code: 'NOT_WINDOWS', why: 'needs Windows accessibility, this is linux' });
  assert.strictEqual(off.tone, 'unknown', 'a machine that cannot be driven is not "unknown"');
  assert.ok(/linux/.test(off.lines.join(' ')), 'the reason is not shown: ' + off.lines.join(' | '));

  const opened = pg.describeAnswer('open', { ok: true, matched: 'the window of the process this run started',
    window: { title: 'Untitled - Notepad', pid: 92, handle: 7, process: 'notepad' } });
  const openText = opened.lines.join(' | ');
  assert.ok(/notepad/.test(openText) && /92/.test(openText) && /7/.test(openText),
    'the open line does not carry the process, pid and handle: ' + openText);

  const plan = pg.describeAnswer('plan', { ok: true, window: { title: 'Notepad', pid: 92 },
    control: { name: 'Text editor', type: 'Document' }, control_reason: 'the only text control in the window',
    expect: 'hi', warnings: ['the control was resolved, not named: the only text control in the window'] });
  const planText = plan.lines.join(' | ');
  assert.ok(/Text editor/.test(planText) && /only text control/.test(planText) && /Expecting/.test(planText),
    'the plan line does not say the control, why, and what it expects: ' + planText);

  const yes = pg.describeAnswer('do', { ok: true, verified: true, after: 'hi', acted: { typed: 'hi' } });
  assert.strictEqual(yes.tone, 'ok');
  assert.ok(/verified/.test(yes.lines.join(' ')), 'a verified action is not called verified: ' + yes.lines.join(' | '));
  const no = pg.describeAnswer('do', { ok: true, verified: false, after: 'bye' });
  assert.notStrictEqual(no.tone, 'ok', 'an unverified action is shown as fine');
  const cannot = pg.describeAnswer('do', { ok: false, code: 'NOT_VERIFIED',
    why: 'the text was typed, but this control exposes no value to read, so the result cannot be verified' });
  assert.ok(/cannot be verified/.test(cannot.lines.join(' ')), 'the unreadable case does not say so: ' + cannot.lines.join(' | '));

  const refused = pg.describeAnswer('open', { ok: false, code: 'NO_WINDOW',
    why: 'the process started, but it owns no window within 25s',
    note: 'the process started no window of its own; the window that appeared belongs to WindowsTerminal (pid 5), which hosts it',
    started_process: 'cmd', started_pid: 9, looked_for: 'a window owned by pid 9',
    candidates: [{ title: 'Console', pid: 5, handle: 11 }] });
  const refusedText = refused.lines.join(' | ');
  assert.strictEqual(refused.tone, 'refused');
  assert.ok(/WindowsTerminal/.test(refusedText) && /looked for/.test(refusedText) && /Console/.test(refusedText),
    'the refusal does not carry what was tried and what was seen: ' + refusedText);
});

/* ---------- the Files screen ---------- */
test('Files: the screen can only ask the engine for the commands it is allowed', function () {
  const fl = require(path.join(ROOT, 'ui', 'files.js'));
  assert.strictEqual(fl.buildSearchArgs('   '), null, 'an empty search built a command');
  assert.deepStrictEqual(fl.buildSearchArgs('  quarterly  plan '),
    ['files', 'search', 'quarterly', 'plan', '--limit', '100', '--json']);
  assert.strictEqual(fl.buildRevealArgs(''), null, 'a reveal was built with no path');
  assert.deepStrictEqual(fl.buildRevealArgs('/tmp/a b.txt'),
    ['files', 'reveal', '--path', '/tmp/a b.txt', '--json']);
  assert.deepStrictEqual(fl.buildIndexArgs(), ['files', 'index', '--json']);
  assert.strictEqual(fl.allowed(['index']), false, 'the screen may run a command it never declared');
  assert.strictEqual(fl.allowed(['files', 'delete', '--json']), false, 'a delete was allowed through the screen');
  assert.strictEqual(fl.allowed(['files', 'search', 'plan', '--json']), true);
});

test('Files: a file that changed after the index says so, and a refusal is shown as a refusal', function () {
  const fl = require(path.join(ROOT, 'ui', 'files.js'));

  const none = fl.describeAnswer('status', { ok: false, code: 'NO_INDEX',
    why: 'there is no index on this machine yet, so there is nothing to answer from',
    note: 'Nothing has been read. Run `ain index` once and this screen has something to read.',
    looked_for: '/home/h/.ain/index.json' });
  assert.strictEqual(none.tone, 'refused', 'no index is not shown as a refusal');
  const noneText = none.lines.join(' | ');
  assert.ok(/no index/.test(noneText) && /index\.json/.test(noneText),
    'the refusal does not say what is missing and where it looked: ' + noneText);

  const fresh = fl.describeAnswer('search', {
    ok: true, matched: 1, shown: 1, truncated: false,
    index: { path: '/h/.ain/index.json', written_at_text: '2026-12-17 13:22:56 +0200', age_text: '3 minutes ago' },
    rows: [{ path: '/h/notes/plan.txt', size_text: '6 bytes', modified_text: '2026-12-17 13:22:55 +0200',
      freshness: 'matches', freshness_text: 'the disk matches the index: 6 bytes, changed 2026-12-17 13:22:55 +0200' }]
  });
  assert.strictEqual(fresh.tone, 'ok', 'a row that matches the index is not shown as fine');
  const freshText = fresh.lines.join(' | ');
  assert.ok(/plan\.txt/.test(freshText) && /matches the index/.test(freshText) && /3 minutes ago/.test(freshText),
    'a row does not carry its path, its freshness and the age of the index: ' + freshText);

  const stale = fl.describeAnswer('recent', {
    ok: true, matched: 2, shown: 2, truncated: false,
    index: { path: '/h/.ain/index.json', written_at_text: '2026-12-17 13:22:56 +0200', age_text: '2 hours ago' },
    rows: [
      { path: '/h/a.txt', freshness: 'changed',
        freshness_text: 'changed after the index was written. The index says 6 bytes, changed 13:22; the disk says 26 bytes, changed 13:23.' },
      { path: '/h/b.jpg', freshness: 'gone', freshness_text: 'not on disk now. The index still has it from 2026-12-17 13:22:56.' }
    ]
  });
  assert.strictEqual(stale.tone, 'unknown', 'a stale answer is shown as if it were current');
  const staleText = stale.lines.join(' | ');
  assert.ok(/changed after the index/.test(staleText) && /not on disk now/.test(staleText),
    'the stale rows do not say what happened to them: ' + staleText);

  const many = fl.describeAnswer('search', { ok: true, matched: 120, shown: 100, truncated: true,
    index: { path: '/h/.ain/index.json', written_at_text: 'now', age_text: 'just now' }, rows: [] });
  assert.ok(/Showing 100 of 120/.test(many.lines.join(' ')),
    'a shortened list does not say how much of it is shown: ' + many.lines.join(' | '));

  const empty = fl.describeAnswer('search', { ok: true, matched: 0, shown: 0, truncated: false,
    note: 'the index holds 3 files, and none of them has all of: zzzz',
    index: { path: '/h/.ain/index.json', written_at_text: 'now', age_text: 'just now' }, rows: [] });
  assert.ok(/Nothing in the index matches/.test(empty.lines.join(' ')) && /holds 3 files/.test(empty.lines.join(' ')),
    'an empty answer does not say what was searched: ' + empty.lines.join(' | '));
});

test('the page: no two scripts declare the same name, or the second one never runs', function () {
  /* The page loads its scripts as plain scripts, so they share one global
     scope. Two files each declaring `const ALLOWED` threw a SyntaxError, and
     the whole second file never ran: the Files screen was dead on arrival with
     nothing in the node suite to show it. This reads the page, takes every
     name each script declares at its top level, and fails on a repeat. */
  const html = fs.readFileSync(path.join(ROOT, 'ui', 'index.html'), 'utf8');
  const scripts = (html.match(/<script src="[^"]+"><\/script>/g) || []).map(function (m) {
    return m.match(/"([^"]+)"/)[1];
  });
  assert.ok(scripts.length >= 3, 'the page did not list its scripts: ' + scripts.join(', '));
  const seen = {};
  const dupes = [];
  scripts.forEach(function (name) {
    const src = fs.readFileSync(path.join(ROOT, 'ui', name), 'utf8');
    const decls = src.match(/^(?:const|let|var|async function|function)\s+([A-Za-z0-9_$]+)/gm) || [];
    decls.forEach(function (decl) {
      const id = decl.replace(/^(?:const|let|var|async function|function)\s+/, '');
      if (seen[id] && seen[id] !== name) dupes.push(id + ' (' + seen[id] + ' and ' + name + ')');
      else seen[id] = name;
    });
  });
  assert.deepStrictEqual(dupes, [], 'two scripts on the page declare the same name: ' + dupes.join(', '));
});

/* ---------- the Machine screen ---------- */
test('Machine: the screen can only ask the engine for the commands it is allowed', function () {
  const mc = require(path.join(ROOT, 'ui', 'machine.js'));
  assert.deepStrictEqual(mc.buildListArgs('  micro  soft '),
    ['inventory', 'list', 'micro', 'soft', '--limit', '300', '--json']);
  assert.deepStrictEqual(mc.buildStatusArgs(), ['inventory', 'status', '--json']);
  assert.deepStrictEqual(mc.buildRefreshArgs(),
    ['inventory', 'list', '--refresh', '--limit', '300', '--json']);
  assert.strictEqual(mc.buildRevealArgs(''), null, 'a reveal was built with no path');
  assert.strictEqual(mc.allowed(['inventory', 'install', '--json']), false,
    'the screen may install something, which it never should');
  assert.strictEqual(mc.allowed(['inventory', 'list', '--json']), true);
});

test('Machine: an unknown field is shown as unknown, and nothing is invented', function () {
  const mc = require(path.join(ROOT, 'ui', 'machine.js'));

  const off = mc.describeAnswer('status', { ok: false, code: 'COULD_NOT_READ',
    why: "the registry is Windows' own record, and this machine is linux",
    limits: ["This reads Windows' own records."] });
  assert.strictEqual(off.tone, 'refused', 'a machine with no records is not shown as a refusal');
  assert.ok(/linux/.test(off.lines.join(' ')), 'the reason is not shown: ' + off.lines.join(' | '));

  const rows = mc.describeAnswer('list', { ok: true, matched: 2, shown: 2, truncated: false, rows: [
    { name: 'Notepad', version: '11.0', publisher: 'Microsoft', exe: 'C:\\Windows\\notepad.exe',
      found_in: ['the uninstall keys (the machine, 64-bit)'],
      fields: { name: 'the uninstall key HKLM\\...', exe: 'the icon path the uninstall key records' } },
    { name: 'Something', version: '', publisher: '', exe: '',
      found_in: ['the Start Menu shortcut C:\\x\\y.lnk'],
      fields: { publisher: 'unknown: a shortcut records no publisher',
                exe: 'unknown: no record names an executable' } }
  ] });
  const text = rows.lines.join(' | ');
  assert.strictEqual(rows.tone, 'unknown', 'a row with no executable is shown as if it were complete');
  assert.ok(/executable: unknown/.test(text), 'a row with no executable does not say so: ' + text);
  assert.ok(/unknown: a shortcut records no publisher/.test(text), 'an unknown field is not shown with its reason: ' + text);
  assert.ok(/found in the Start Menu shortcut/.test(text), 'the row does not say where it was found: ' + text);

  const many = mc.describeAnswer('list', { ok: true, matched: 400, shown: 300, truncated: true, rows: [] });
  assert.ok(/Showing 300 of 400/.test(many.lines.join(' ')),
    'a shortened list does not say how much of it is shown: ' + many.lines.join(' | '));

  const status = mc.describeAnswer('status', { ok: true, count: 3, with_exe: 2, unknown_exe: 1,
    sources: { registry: 2, store: 1, 'start-menu': 0 },
    read: ['The uninstall keys: 9 keys read.'], limits: ['It never installs anything.'] });
  const statusText = status.lines.join(' | ');
  assert.ok(/3 programs installed/.test(statusText) && /2 of them have an executable/.test(statusText) &&
    /2 in the uninstall keys/.test(statusText),
    'the status does not carry the counts it was given: ' + statusText);
});

test('Files: the page uses the same module the tests run, and it is loaded first', function () {
  const html = fs.readFileSync(path.join(ROOT, 'ui', 'index.html'), 'utf8');
  const atFiles = html.indexOf('<script src="files.js">');
  const atApp = html.indexOf('<script src="app.js">');
  assert.ok(atFiles > 0, 'the page does not load files.js');
  assert.ok(atFiles < atApp, 'files.js is loaded after app.js, so the screen would have no rules');
  const app = fs.readFileSync(path.join(ROOT, 'ui', 'app.js'), 'utf8');
  assert.ok(app.indexOf('window.files.describeAnswer') > 0, 'the screen does not use the shared rules');
});

test('Programs: the page uses the same module the tests run, and it is loaded first', function () {
  const html = fs.readFileSync(path.join(ROOT, 'ui', 'index.html'), 'utf8');
  const atPrograms = html.indexOf('<script src="programs.js">');
  const atApp = html.indexOf('<script src="app.js">');
  assert.ok(atPrograms > 0, 'the page does not load programs.js');
  assert.ok(atPrograms < atApp, 'programs.js is loaded after app.js, so the screen would have no rules');
  const app = fs.readFileSync(path.join(ROOT, 'ui', 'app.js'), 'utf8');
  assert.ok(app.indexOf('window.programs.describeAnswer') > 0,
    'the screen does not use the shared rules');
});

test('Programs: every element the screen reaches for exists in the page', function () {
  /* The screen died twice on this: once because the language card had been
     removed while applyLang still set its label, and once because a block of
     functions landed inside init() where go() could not see them. Both were
     invisible to a suite that never runs the page, and both would have shown
     him an empty screen. This test reads the page and the script the way the
     browser does: every $('id') must exist, and the functions go() calls must
     be defined at the top level. */
  const html = fs.readFileSync(path.join(ROOT, 'ui', 'index.html'), 'utf8');
  const app = fs.readFileSync(path.join(ROOT, 'ui', 'app.js'), 'utf8');
  const ids = new Set((html.match(/id="[^"]+"/g) || []).map(function (m) { return m.slice(4, -1); }));
  const refs = new Set((app.match(/\$\('[^']+'\)/g) || []).map(function (m) { return m.slice(3, -2); }));
  const missing = Array.from(refs).filter(function (id) { return !ids.has(id); });
  assert.deepStrictEqual(missing, [], 'the screen reaches for elements that are not in the page: ' + missing.join(', '));

  /* go() runs before anything else and calls into the screens; those functions
     have to be top-level, not nested inside init(). */
  const topLevel = (app.match(/^(async )?function [a-zA-Z0-9_]+/gm) || []).map(function (m) {
    return m.replace(/^(async )?function /, '');
  });
  ['go', 'pgRefresh', 'pgOpen', 'pgPlan', 'pgDo', 'pgClose', 'flStatus', 'flSearch', 'flRecent', 'flIndex', 'flReveal',
    'mcStatus', 'mcList', 'mcAll', 'mcRefresh', 'mcReveal',
    'renderWorker', 'renderObserve'].forEach(function (fn) {
    assert.ok(topLevel.indexOf(fn) >= 0, fn + ' is not defined at the top level of app.js');
  });
});

async function run() {
  let pass = 0, fail = 0;
  for (let i = 0; i < CASES.length; i++) {
    const c = CASES[i];
    try { await c.fn(); console.log('ok    ' + c.name); pass++; }
    catch (e) { console.log('FAIL  ' + c.name + '\n      ' + (e && e.message || e)); fail++; }
  }
  console.log('\n' + pass + ' passed, ' + fail + ' failed');
  return fail ? 1 : 0;
}

if (require.main === module) run().then(function (code) { process.exit(code); });
module.exports = { run: run, CASES: CASES };
