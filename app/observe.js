'use strict';
/* عين — المرصد. سطر واحد لكل حاجة عين شافتها أو قررتها، وكل سطر معاه رقمه
   ومصدره. الملف بيتكتب بس (append)، وما بيتمسحش منه حاجة غير لما يكبر أوي
   (وبعدها بيتقصّر من الأول، والقص بيتكتب في اللوج).

   الشكل: {at, kind, subject, measure:{name, value, unit, inputs}, detail}
   - measure مش اختياري في القرارات: القرار اللي ملوش رقم بيتسجل من غير
     measure وبان إنه كده، بدل ما نخترع رقم.
   - المرصد ما بيعملش حاجة: بيقرا وبيسجل بس. مفيش أي دالة هنا بتغيّر ملف
     برّه ملف المرصد نفسه. */

const fs = require('fs');
const path = require('path');

const DEFAULT_MAX_LINES = 5000;

function createObserver(opts) {
  opts = opts || {};
  const file = opts.file;
  const maxLines = Number(opts.maxLines || DEFAULT_MAX_LINES);
  const now = opts.now || function () { return new Date(); };
  if (!file) throw new Error('المرصد محتاج ملف');

  function ensureDir() {
    try { fs.mkdirSync(path.dirname(file), { recursive: true }); } catch (e) {}
  }

  function readLines() {
    try { return fs.readFileSync(file, 'utf8').split('\n').filter(function (l) { return l.trim(); }); }
    catch (e) { return []; }
  }

  /* بيتقصّر من الأول: الأقدم بيروح، والأحدث بيفضل. */
  function trim(lines) {
    if (lines.length <= maxLines) return lines;
    return lines.slice(lines.length - maxLines);
  }

  function record(kind, subject, measure, detail) {
    const row = { at: now().toISOString(), kind: String(kind || 'note'), subject: String(subject || ''),
      surface: String(opts.surface || 'app') };
    if (measure && typeof measure === 'object' && measure.name) {
      row.measure = {
        name: String(measure.name),
        value: measure.value === undefined ? null : measure.value,
        unit: String(measure.unit || ''),
        inputs: measure.inputs === undefined ? null : measure.inputs
      };
    } else {
      row.measure = null;
    }
    row.detail = detail === undefined || detail === null ? '' : String(detail);
    ensureDir();
    try {
      fs.appendFileSync(file, JSON.stringify(row) + '\n', 'utf8');
      const lines = readLines();
      if (lines.length > maxLines) {
        fs.writeFileSync(file, trim(lines).join('\n') + '\n', 'utf8');
      }
    } catch (e) {
      return null;
    }
    return row;
  }

  /* الأحدث الأول. أي سطر مش JSON مفهوم بيتخطى، ومش بيوقف القراءة. */
  function recent(limit) {
    const n = Number(limit || 50);
    const out = [];
    const lines = readLines();
    for (let i = lines.length - 1; i >= 0 && out.length < n; i--) {
      try {
        const row = JSON.parse(lines[i]);
        if (row && typeof row === 'object' && row.kind) out.push(row);
      } catch (e) {}
    }
    return out;
  }

  function count() { return readLines().length; }

  return { file: file, record: record, recent: recent, count: count, maxLines: maxLines };
}

/* المقاييس اللي بتتسجل، في مكان واحد، عشان الأسماء ما تتفرّقش. */
function modelFitMeasure(env, model, reason) {
  return {
    name: 'model.fit',
    value: model ? Number(model.minRamGb || 0) : null,
    unit: 'GB RAM needed',
    inputs: { ramGb: env && env.ramGb, freeGb: env && env.freeBytes ? Math.round(env.freeBytes / 1073741824) : null,
      modelBytes: model ? Number(model.bytes || 0) : null, chosen: model ? (model.id || '') : '', reason: reason || '' }
  };
}

function routeMeasure(question, expression, usedModel) {
  const q = String(question || '');
  const inExpr = expression ? String(expression).length : 0;
  const coverage = q.length ? Math.min(1, inExpr / q.length) : 0;
  return {
    name: 'ask.route',
    value: Number(coverage.toFixed(4)),
    unit: 'expression coverage',
    inputs: { chars: q.length, expressionChars: inExpr, usedModel: !!usedModel }
  };
}

module.exports = { createObserver: createObserver, modelFitMeasure: modelFitMeasure, routeMeasure: routeMeasure, DEFAULT_MAX_LINES: DEFAULT_MAX_LINES };
