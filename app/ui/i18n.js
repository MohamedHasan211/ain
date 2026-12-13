'use strict';
/* عين — الكلام اللي على الشاشة في مكان واحد، عربي وإنجليزي. العربي هو الأصل:
   كل مفتاح لازم يكون له نص عربي، والإنجليزي ترجمة. الاختبار بيفشل لو مفتاح
   ناقص في أي لغة، عشان ما تطلعش شاشة نصها فاضي. */
const STRINGS = {
  ar: {
    'brand.name': 'عين',
    'brand.sub': 'الحس على اللابتوب',
    'nav.ask': 'اسأل',
    'nav.settings': 'الإعدادات',
    'ask.placeholder': 'اكتب سؤالك… مثال: ١٢ × ٧ كام؟ أو اشرح الفرق بين list و tuple',
    'ask.hint': 'الحساب بيتحسب هنا بالظبط، والموديل بيكتب الكلام.',
    'ask.btn': 'اسأل',
    'ask.working': 'بيسأل…',
    'ask.loading': 'بيحمّل الموديل أول مرة، خد دقيقة…',
    'empty.title': 'اكتب سؤالك',
    'empty.sub': 'حساب، برمجة، لغة — وكل اللي تسأله بيتحفظ في الجنب.',
    'rail.title': 'اللي سألته',
    'rail.clear': 'مسح',
    'rail.empty': 'لسه مفيش حاجة.',
    'basis.head': 'الأساس',
    'basis.computation': 'حساب اتعمل هنا',
    'basis.model': 'موديل كتب الكلام',
    'basis.memory': 'مقاطع من الذاكرة',
    'basis.action': 'حركة حصلت',
    'basis.engine': 'من المحرّك',
    'work.exact': 'الناتج بالظبط: {v}',
    'work.approx': 'الناتج {v} — مقرّب، والقيمة بالظبط {f}',
    'work.neg': 'سالب',
    'answer.model': 'الموديل: {v}',
    'answer.noModel': 'من غير موديل',
    'answer.mathOnly': 'الحساب بس',
    'set.lang': 'اللغة',
    'set.model': 'الموديل',
    'set.engine': 'المحرّك (ain.py)',
    'set.update': 'التحديث',
    'set.data': 'البيانات',
    'k.model': 'الموديل',
    'k.fit': 'بيدخل على الجهاز؟',
    'k.ram': 'رام الجهاز',
    'k.disk': 'مساحة فاضية',
    'k.dir': 'فولدر الموديلات',
    'k.ver': 'النسخة',
    'k.upd': 'آخر فحص',
    'k.data': 'فولدر البرنامج',
    'btn.download': 'نزّل الموديل',
    'btn.resume': 'كمّل التنزيل',
    'model.partial': 'نزل {mb} من {total}. دوس «كمّل التنزيل» وهو بيكمّل من مكانه، مش من الأول.',
    'btn.pickDir': 'غيّر الفولدر',
    'btn.stop': 'اقفل الموديل',
    'btn.engine': 'اقرا الحالة',
    'btn.update': 'شوف تحديث',
    'btn.openData': 'افتح الفولدر',
    'btn.choose': 'اختار',
    'btn.chosen': 'مختار',
    'chip.ready': 'الموديل شغال: {v}',
    'chip.readyToStart': 'الموديل موجود، هيشتغل من أول سؤال',
    'chip.needsModel': 'الموديل مش متسطّب',
    'chip.needsRunner': 'محتاج مشغّل llama.cpp',
    'chip.nothingFits': 'مفيش موديل بيدخل الجهاز ده',
    'fit.yes': 'أيوه، {g} رام تكفي',
    'row.ram': '{g} رام',
    'row.noFit': 'مش بيدخل على الجهاز ده',
    'row.activeNoFit': 'ده أصغر موديل في القايمة، ولسه مش داخل على الجهاز ده',
    'row.noFitTitle': 'رام الجهاز أقل من اللي الموديل ده محتاجه',
    'fit.no': 'لأ — محتاج {g} رام على الأقل',
    'model.none': 'مفيش موديل متسطّب. اختار واحد من اللي تحت، أو نزّل اللي بيدخل.',
    'model.need': 'أصغر موديل في القايمة محتاج {g} جيجا رام و{mb} ميجا مساحة. الجهاز ده فيه {ram} جيجا.',
    'model.dl.progress': 'بينزّل {what}: {pct}% ({mb} من {total} ميجا)',
    'model.dl.done': 'نزل واتأكد بالبصمة.',
    'model.dl.fail': 'التنزيل مافيش: {v}',
    'model.dl.start': 'بيبدأ التنزيل…',
    'toast.saved': 'اتحفظ.',
    'toast.cleared': 'اتمسح.',
    'toast.askFail': 'السؤال مافيش: {v}',
    'toast.updateNone': 'مفيش تحديث جديد (النسخة {v}).',
    'toast.updateFound': 'فيه تحديث: {v}',
    'toast.updateFail': 'الفحص مافيش: {v}',
    'toast.langSet': 'اللغة اتغيرت.',
    'modal.download': 'بينزّل الموديل',
    'modal.close': 'اقفل',
    'sample.1': '١٢ × ٧ كام؟',
    'sample.2': '(٢٤٠ + ٦٠) ÷ ٣',
    'sample.3': 'الفرق بين list و tuple في بايثون؟'
  },
  en: {
    'brand.name': 'Ain',
    'brand.sub': 'Your laptop, accounted for',
    'nav.ask': 'Ask',
    'nav.settings': 'Settings',
    'ask.placeholder': 'Type your question… e.g. 12 × 7, or explain list vs tuple',
    'ask.hint': 'Arithmetic is computed here exactly; the model only writes prose.',
    'ask.btn': 'Ask',
    'ask.working': 'Asking…',
    'ask.loading': 'Loading the model for the first time, give it a minute…',
    'empty.title': 'Type your question',
    'empty.sub': 'Maths, programming, language — everything you ask is kept on the side.',
    'rail.title': 'What you asked',
    'rail.clear': 'Clear',
    'rail.empty': 'Nothing yet.',
    'basis.head': 'Basis',
    'basis.computation': 'Computed here',
    'basis.model': 'Model wrote the prose',
    'basis.memory': 'Passages from memory',
    'basis.action': 'Action taken',
    'basis.engine': 'From the engine',
    'work.exact': 'Exact result: {v}',
    'work.approx': 'Result {v} — rounded, exact value {f}',
    'work.neg': 'negate',
    'answer.model': 'Model: {v}',
    'answer.noModel': 'no model',
    'answer.mathOnly': 'computation only',
    'set.lang': 'Language',
    'set.model': 'Model',
    'set.engine': 'Engine (ain.py)',
    'set.update': 'Update',
    'set.data': 'Data',
    'k.model': 'Model',
    'k.fit': 'Fits this machine?',
    'k.ram': 'Machine RAM',
    'k.disk': 'Free space',
    'k.dir': 'Model folder',
    'k.ver': 'Version',
    'k.upd': 'Last check',
    'k.data': 'App folder',
    'btn.download': 'Download model',
    'btn.resume': 'Resume download',
    'model.partial': '{mb} of {total} is already here. Press “Resume download” and it carries on from where it stopped, not from the start.',
    'btn.pickDir': 'Change folder',
    'btn.stop': 'Stop model',
    'btn.engine': 'Read status',
    'btn.update': 'Check for update',
    'btn.openData': 'Open folder',
    'btn.choose': 'Choose',
    'btn.chosen': 'Chosen',
    'chip.ready': 'Model running: {v}',
    'chip.readyToStart': 'Model present, starts on your first question',
    'chip.needsModel': 'No model installed',
    'chip.needsRunner': 'llama.cpp runner missing',
    'chip.nothingFits': 'No model fits this machine',
    'fit.yes': 'Yes, {g} RAM is enough',
    'row.ram': '{g} RAM',
    'row.noFit': 'Does not fit this machine',
    'row.activeNoFit': 'Smallest model in the list, still does not fit this machine',
    'row.noFitTitle': 'This machine has less RAM than the model needs',
    'fit.no': 'No — needs at least {g} RAM',
    'model.none': 'No model installed. Pick one below, or download the one that fits.',
    'model.need': 'The smallest model needs {g} GB RAM and {mb} MB of space. This machine has {ram} GB.',
    'model.dl.progress': 'Downloading {what}: {pct}% ({mb} of {total} MB)',
    'model.dl.done': 'Downloaded and verified by hash.',
    'model.dl.fail': 'Download failed: {v}',
    'model.dl.start': 'Starting the download…',
    'toast.saved': 'Saved.',
    'toast.cleared': 'Cleared.',
    'toast.askFail': 'Question failed: {v}',
    'toast.updateNone': 'No new version (you have {v}).',
    'toast.updateFound': 'Update available: {v}',
    'toast.updateFail': 'Check failed: {v}',
    'toast.langSet': 'Language changed.',
    'modal.download': 'Downloading the model',
    'modal.close': 'Close',
    'sample.1': 'What is 12 × 7?',
    'sample.2': '(240 + 60) ÷ 3',
    'sample.3': 'Difference between a list and a tuple in Python?'
  }
};

function t(lang, key, vars) {
  const table = STRINGS[lang === 'en' ? 'en' : 'ar'];
  let s = table[key];
  if (s === undefined) s = STRINGS.ar[key];
  if (s === undefined) return key;
  if (vars) {
    Object.keys(vars).forEach(function (k) { s = s.split('{' + k + '}').join(String(vars[k])); });
  }
  return s;
}

/* اسم الموديل بلغة الشاشة: القايمة فيها label عربي وlabel_en إنجليزي،
   والصفوف كانت بتفضل عربية في وضع الإنجليزي. */
function labelFor(lang, m) {
  if (!m) return '';
  return (lang === 'en' && m.label_en) ? m.label_en : (m.label || '');
}

function missingKeys() {
  const out = [];
  Object.keys(STRINGS.ar).forEach(function (k) { if (STRINGS.en[k] === undefined) out.push('en:' + k); });
  Object.keys(STRINGS.en).forEach(function (k) { if (STRINGS.ar[k] === undefined) out.push('ar:' + k); });
  return out;
}

if (typeof module !== 'undefined' && module.exports) module.exports = { STRINGS: STRINGS, t: t, missingKeys: missingKeys, labelFor: labelFor };
