'use strict';
/* عين — أساس الإجابة. كل رد بيتخزن مع اللي اتبنى عليه، مش نص لوحده:
   حساب اتعمل هنا (بالخطوات)، موديل كتب الكلام (باسمه)، ومكان محفوظ للمقاطع
   من الذاكرة والحركات اللي حصلت — من غير ما الشاشة تتغيّر لما دول يتضافوا.
   الشكل: [{kind, detail, data}] — kind مفتوح، والشاشة بترسم أي نوع تعرفه
   وبترسم اللي مش عارفه بالاسم اللي معاه. ده اللي بيمنع الشاشة إنها تبقى
   صندوق دردشة مقفول لازم يتفتح بعد كده. */

const KINDS = ['computation', 'model', 'memory', 'action', 'engine', 'confidence'];

function buildBasis(o) {
  o = o || {};
  const out = [];
  const w = o.working;
  if (w && w.steps && w.steps.length) {
    out.push({
      kind: 'computation',
      detail: w.expression,
      data: { expression: w.expression, value: w.value, exact: w.exact, fraction: w.fraction || null, lines: o.lines || [] }
    });
  }
  if (o.modelLabel) out.push({ kind: 'model', detail: String(o.modelLabel) });
  /* الثقة بتتضاف بس لما يكون فيه رقم حقيقي. غيابها مقصود، مش نسيان. */
  if (o.confidence && typeof o.confidence.value === 'number') {
    out.push({
      kind: 'confidence',
      detail: String(o.confidence.unit || ''),
      data: { value: o.confidence.value, unit: o.confidence.unit || '', inputs: o.confidence.inputs || null }
    });
  }
  if (o.memory && o.memory.length) out.push({ kind: 'memory', detail: String(o.memory.length) + ' passages', data: o.memory });
  if (o.actions && o.actions.length) out.push({ kind: 'action', detail: '', data: o.actions });
  return out;
}

/* بيتأكد إن اللي رجع من الملف سليم قبل ما الشاشة ترسمه: أي صف من غير نوع
   بيتشال، والصفوف اللي نوعها مش معروف بتفضل (بتتعرض باسمها) بدل ما تختفي. */
function normalizeBasis(rows) {
  if (!Array.isArray(rows)) return [];
  return rows.filter(function (r) {
    return r && typeof r === 'object' && typeof r.kind === 'string' && r.kind.length > 0;
  }).map(function (r) {
    return { kind: r.kind, detail: r.detail === undefined ? '' : String(r.detail), data: r.data === undefined ? null : r.data };
  });
}

module.exports = { buildBasis: buildBasis, normalizeBasis: normalizeBasis, KINDS: KINDS };
