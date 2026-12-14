'use strict';
/* عين — ثقة الإجابة، لما تكون فيه حقيقة تتقاس.

   القاعدة: الثقة مش سؤال للموديل. مفيش «إنت واثق قد إيه؟» — ده وصف مش رقم.
   الرقم بيتجمع من حاجات محسوبة أصلاً:
   - حساب: ١ لو الناتج طلع من math.js، وصفر لو لأ.
   - دليل: أعلى تشابه للمقاطع اللي اتجابت (لو فيه بحث في الذاكرة).
   - تغطية: نسبة كلمات السؤال اللي لقيناها في المقاطع.

   ولو مفيش ولا واحد منهم — إجابة كلام من موديل من غير حساب ومن غير مقاطع —
   مفيش رقم خالص. الدالة بترجع null، والشاشة ما بتعرضش خانة، بدل ما تعرض
   ٠٫٥ اللي معناها «مش عارف» بشكل يبان زي معلومة. */

function confidence(o) {
  o = o || {};
  const computed = !!(o.working && o.working.steps && o.working.steps.length);
  const passages = Array.isArray(o.memory) ? o.memory : [];
  const topCosine = passages.length
    ? Math.max.apply(null, passages.map(function (p) { return Number((p && p.cosine) || 0); }))
    : null;
  const coverage = (o.coverage === undefined || o.coverage === null) ? null : Number(o.coverage);

  if (computed && !passages.length) {
    return {
      value: 1,
      unit: 'exact computation',
      inputs: { computed: true, exact: !!(o.working && o.working.exact), expression: (o.working && o.working.expression) || '' }
    };
  }
  if (passages.length && topCosine !== null) {
    const parts = [topCosine];
    if (coverage !== null) parts.push(coverage);
    const value = parts.reduce(function (a, b) { return a + b; }, 0) / parts.length;
    return {
      value: Number(value.toFixed(4)),
      unit: 'similarity + coverage',
      inputs: { passages: passages.length, topCosine: Number(topCosine.toFixed(4)),
        coverage: coverage === null ? null : Number(coverage.toFixed(4)), computed: computed }
    };
  }
  /* الحالة اللي بنرفض فيها: كلام من موديل، من غير حساب ومن غير دليل. */
  return null;
}

module.exports = { confidence: confidence };
