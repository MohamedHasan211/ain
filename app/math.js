'use strict';
/* عين — الحساب الدقيق، والأساس اللي بيتبني عليه مكتوب ومتجرّب.
   كل رقم هنا كسر بالظبط (بسط ومقام BigInt)، مش عوم. السبب: 0.1+0.2 بـfloat
   بيطلع 0.30000000000000004، والنافذة اللي بتعرض رقم غلط بثقة أسوأ من نافذة
   مش بتعرض حاجة. كل عملية بتتسجّل في steps، فاللي شايف الشاشة يقدر يمشي
   عليها بنفسه. مفيش دوال (جيب وجتا) في النسخة دي، ومفيش تخمين: اللي مش
   مفهوم بيترفض برسالة، مش بيتقدّر. */

const AR_DIGITS = '٠١٢٣٤٥٦٧٨٩';
const FA_DIGITS = '۰۱۲۳۴۵۶۷۸۹';
const MAX_EXPONENT = 10000n;

function toAsciiDigits(src) {
  let out = '';
  const s = String(src == null ? '' : src);
  for (let i = 0; i < s.length; i++) {
    const ch = s[i];
    const ar = AR_DIGITS.indexOf(ch);
    const fa = FA_DIGITS.indexOf(ch);
    if (ar >= 0) out += String(ar);
    else if (fa >= 0) out += String(fa);
    else if (ch === '٫') out += '.';        /* الفاصلة العشرية العربية */
    else if (ch === '٬' || ch === ' ') out += '';  /* فاصل الآلاف */
    else if (ch === '×' || ch === 'x' || ch === 'X') out += '*';
    else if (ch === '÷' || ch === '∕') out += '/';
    else if (ch === '−' || ch === '–') out += '-';
    else if (ch === '^') out += '^';
    else out += ch;
  }
  return out;
}

function gcd(a, b) {
  let x = a < 0n ? -a : a;
  let y = b < 0n ? -b : b;
  while (y) { const t = x % y; x = y; y = t; }
  return x;
}

function rat(n, d) {
  n = BigInt(n);
  d = d === undefined ? 1n : BigInt(d);
  if (d === 0n) throw new Error('القسمة على صفر');
  if (d < 0n) { n = -n; d = -d; }
  const g = gcd(n, d) || 1n;
  return { n: n / g, d: d / g };
}

function fromDecimalText(txt) {
  const m = /^(\d*)(?:\.(\d*))?$/.exec(txt);
  if (!m || (!m[1] && !m[2])) throw new Error('رقم مش مفهوم: ' + txt);
  const whole = m[1] || '0';
  const frac = m[2] || '';
  const den = 10n ** BigInt(frac.length);
  return rat(BigInt(whole + frac), den);
}

/* ---------- التقطيع ---------- */
function tokenize(src) {
  const s = toAsciiDigits(src);
  const toks = [];
  let i = 0;
  while (i < s.length) {
    const ch = s[i];
    if (ch === ' ' || ch === '\t' || ch === '\n' || ch === '\r') { i++; continue; }
    if (ch >= '0' && ch <= '9') {
      let j = i;
      while (j < s.length && s[j] >= '0' && s[j] <= '9') j++;
      if (s[j] === '.') {
        j++;
        while (j < s.length && s[j] >= '0' && s[j] <= '9') j++;
      }
      toks.push({ t: 'num', v: s.slice(i, j) });
      i = j;
      continue;
    }
    if ('+-*/^()'.indexOf(ch) >= 0) { toks.push({ t: ch }); i++; continue; }
    throw new Error('علامة مش مفهومة: ' + s[i]);
  }
  return toks;
}

/* ---------- التحليل: + - ثم * / ثم ^ ثم الأقواس ---------- */
function parse(toks) {
  let p = 0;
  function peek() { return toks[p]; }
  function eat(t) {
    if (p < toks.length && toks[p].t === t) { p++; return true; }
    return false;
  }
  function expr() {
    let left = term();
    for (;;) {
      if (eat('+')) left = { k: 'op', op: '+', a: left, b: term() };
      else if (eat('-')) left = { k: 'op', op: '-', a: left, b: term() };
      else return left;
    }
  }
  function term() {
    let left = power();
    for (;;) {
      if (eat('*')) left = { k: 'op', op: '*', a: left, b: power() };
      else if (eat('/')) left = { k: 'op', op: '/', a: left, b: power() };
      else return left;
    }
  }
  function power() {
    const base = unary();
    if (eat('^')) return { k: 'op', op: '^', a: base, b: power() };
    return base;
  }
  function unary() {
    if (eat('-')) return { k: 'neg', a: unary() };
    if (eat('+')) return unary();
    return atom();
  }
  function atom() {
    const tk = peek();
    if (!tk) throw new Error('المعادلة ناقصة');
    if (tk.t === 'num') { p++; return { k: 'num', v: fromDecimalText(tk.v), text: tk.v }; }
    if (tk.t === '(') {
      p++;
      const e = expr();
      if (!eat(')')) throw new Error('قوس مفتوح من غير قفل');
      return e;
    }
    throw new Error('مش متوقع: ' + (tk.v || tk.t));
  }
  const out = expr();
  if (p !== toks.length) throw new Error('زيادة في آخر المعادلة: ' + (toks[p].v || toks[p].t));
  return out;
}

/* ---------- الحساب مع تسجيل الخطوات ---------- */
function exactDecimal(r) {
  /* كسر مقامه 2 و5 بس ليه كسر عشري منتهي بالظبط. غيره ما بيتقربش هنا. */
  let d = r.d;
  let twos = 0n, fives = 0n;
  while (d % 2n === 0n) { d /= 2n; twos++; }
  while (d % 5n === 0n) { d /= 5n; fives++; }
  if (d !== 1n) return null;
  const scale = twos > fives ? twos : fives;
  const num = r.n * (10n ** scale) / r.d;
  const neg = num < 0n;
  let digits = (neg ? -num : num).toString();
  let out;
  if (scale === 0n) out = digits;
  else {
    while (digits.length <= Number(scale)) digits = '0' + digits;
    const cut = digits.length - Number(scale);
    out = digits.slice(0, cut) + '.' + digits.slice(cut);
    out = out.replace(/0+$/, '').replace(/\.$/, '');
  }
  return (neg ? '-' : '') + out;
}

function roundDecimal(r, places) {
  const p = places === undefined ? 6 : places;
  const scale = 10n ** BigInt(p);
  const scaled = (r.n * scale * 2n + r.d) / (r.d * 2n);  /* تقريب لنص أبعد من الصفر */
  const neg = scaled < 0n;
  let digits = (neg ? -scaled : scaled).toString();
  while (digits.length <= p) digits = '0' + digits;
  const cut = digits.length - p;
  let out = digits.slice(0, cut) + (p ? '.' + digits.slice(cut) : '');
  if (p) out = out.replace(/0+$/, '').replace(/\.$/, '');
  return (neg && out !== '0' ? '-' : '') + out;
}

function show(r) {
  const ex = exactDecimal(r);
  if (ex !== null) return { text: ex, exact: true };
  return { text: roundDecimal(r, 6), exact: false, fraction: r.n.toString() + '/' + r.d.toString() };
}

function evalNode(node, steps) {
  if (node.k === 'num') return node.v;
  if (node.k === 'neg') {
    const v = evalNode(node.a, steps);
    const out = rat(-v.n, v.d);
    steps.push({ op: 'neg', a: show(v).text, b: '', result: show(out).text, exact: show(out).exact });
    return out;
  }
  const a = evalNode(node.a, steps);
  const b = evalNode(node.b, steps);
  let out;
  if (node.op === '+') out = rat(a.n * b.d + b.n * a.d, a.d * b.d);
  else if (node.op === '-') out = rat(a.n * b.d - b.n * a.d, a.d * b.d);
  else if (node.op === '*') out = rat(a.n * b.n, a.d * b.d);
  else if (node.op === '/') out = rat(a.n * b.d, a.d * b.n);
  else if (node.op === '^') {
    if (b.d !== 1n) throw new Error('الأس لازم يكون عدد صحيح');
    if (b.n < 0n) throw new Error('الأس السالب مش مدعوم في النسخة دي');
    if (b.n > MAX_EXPONENT) throw new Error('الأس كبير أوي: ' + b.n.toString());
    const e = b.n;
    out = rat(a.n ** e, a.d ** e);
  } else throw new Error('عملية مش مدعومة: ' + node.op);
  const sa = show(a), sb = show(b), so = show(out);
  steps.push({ op: node.op, a: sa.text, b: sb.text, result: so.text, exact: so.exact });
  return out;
}

function evaluate(src) {
  const text = String(src == null ? '' : src).trim();
  if (!text) return { ok: false, error: 'مفيش معادلة' };
  let ast, steps = [];
  try {
    ast = parse(tokenize(text));
  } catch (e) {
    return { ok: false, error: String(e && e.message || e) };
  }
  let value;
  try {
    value = evalNode(ast, steps);
  } catch (e) {
    return { ok: false, error: String(e && e.message || e) };
  }
  const s = show(value);
  return {
    ok: true,
    expression: text,
    value: s.text,
    exact: s.exact,
    fraction: s.fraction || null,
    steps: steps,
    operations: steps.length
  };
}

/* أطول جزء في السؤال اللي بيتحسب فعلاً. بنجرّب من الأطول للأقصر، وأول واحد
   بينجح هو اللي بيتعرض — عشان جملة فيها كذا رقم ما تتحسبش غلط بالتقريب. */
function findExpression(question) {
  const s = String(question == null ? '' : question);
  const runs = [];
  const re = /[0-9٠-٩۰-۹][0-9٠-٩۰-۹().,٫٬\s+\-*/×÷xX^−–]*[0-9٠-٩۰-۹)]/g;
  let m;
  while ((m = re.exec(s)) !== null) {
    /* الأقواس اللي حوالين المعادلة جزء منها: «(٢٤٠ + ٦٠) ÷ ٣» كان بيتلقط
       من ٢٤٠ لـ٣ بس، والقوس المقفول الزيادة بتخلّي التحليل يفشل، فالسؤال
       ما بيتحسبش خالص. بنضم الأقواس اللي في النص فعلاً، مش بنخترعها. */
    let start = m.index;
    let end = m.index + m[0].length;
    while (start > 0 && s[start - 1] === '(') start--;
    while (end < s.length && s[end] === ')') end++;
    runs.push(s.slice(start, end));
  }
  runs.sort(function (a, b) { return b.length - a.length; });
  for (let i = 0; i < runs.length; i++) {
    const cand = runs[i].trim();
    if (!/[+\-*/×÷xX^−–]/.test(cand)) continue;
    if (!/[0-9٠-٩۰-۹]/.test(cand)) continue;
    const r = evaluate(cand);
    if (r.ok) return r;
  }
  return null;
}

module.exports = { evaluate: evaluate, findExpression: findExpression, toAsciiDigits: toAsciiDigits, rat: rat, show: show, exactDecimal: exactDecimal, roundDecimal: roundDecimal };
