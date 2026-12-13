/* modelmsg.js — رسالة عطل الموديل بلغة الشاشة.
   localmodel بيرمي الخطأ ومعه كود، وmain بيترجم الكود هنا. الكود هو العقد:
   كل كود في القايمة له سطر عربي وسطر إنجليزي، وأي كود مش معروف بيرجع نص
   الموديل زي ما هو بدل ما يختفي. السبب إن الشاشة كانت بتطلع جملة عربية في
   نص شاشة إنجليزي، وده نفس الكذب بس أصغر. */
const SAY = {
  'needs-model': {
    ar: 'ملف الموديل مش موجود على الجهاز. افتح الإعدادات ونزّله.',
    en: 'The model file is not on this machine. Open Settings and download it.'
  },
  'needs-runner': {
    ar: 'مشغّل llama.cpp مش موجود في النسخة دي.',
    en: 'The llama.cpp runner is missing from this build.'
  },
  'nothing-fits': {
    ar: 'مفيش موديل في القايمة بيدخل على الجهاز ده.',
    en: 'No model in the list fits this machine.'
  },
  health: {
    ar: 'الموديل مقالش جاهز في دقيقتين.',
    en: 'The model did not report ready within two minutes.'
  },
  spawn: {
    ar: 'مش قادر أشغّل مشغّل الموديل.',
    en: 'Could not start the model runner.'
  },
  http: {
    ar: 'الموديل رفض الطلب.',
    en: 'The model refused the request.'
  }
};

function say(code, lang, fallback) {
  const row = SAY[code];
  const pick = row && (lang === 'en' ? row.en : row.ar);
  return String(pick || fallback || code || '');
}

module.exports = { say: say, SAY: SAY, CODES: Object.keys(SAY) };
