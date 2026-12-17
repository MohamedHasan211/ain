'use strict';
/* Ain - the Programs screen's rules, kept out of the window so they can be
   tested without Electron.

   The screen never invents a number or a state. Everything it shows comes from
   the engine's own answer: which window, which control, what it expected to
   change, and what the control actually reads afterwards. When the answer is a
   refusal, the screen says the refusal - it does not draw an empty list and
   leave him to guess whether nothing is open or nothing was asked. */

/* The commands the screen is allowed to run. Nothing else reaches the engine
   from here, so the window cannot become a general shell by accident. */
const ALLOWED = [
  ['drive', 'windows', '--json'],
  ['drive', 'open', '--json'],
  ['drive', 'plan', '--json'],
  ['drive', 'do', '--json'],
  ['drive', 'close', '--json']
];

function buildOpenArgs(program) {
  const name = String(program || '').trim();
  if (!name) return null;
  return ['drive', 'open', name, '--timeout', '25', '--json'];
}

function buildPlanArgs(win, text) {
  if (!win || !win.handle) return null;
  const args = ['drive', 'plan', '--handle', String(win.handle), '--pid', String(win.pid)];
  const t = String(text || '');
  if (t) { args.push('--text', t); }
  args.push('--json');
  return args;
}

function buildDoArgs(win, text) {
  const args = buildPlanArgs(win, text);
  if (!args) return null;
  /* plan ends with --json; do needs the expectation too, so rebuild cleanly. */
  const out = ['drive', 'do', '--handle', String(win.handle), '--pid', String(win.pid)];
  if (String(text || '')) { out.push('--text', String(text)); out.push('--expect', String(text)); }
  out.push('--json');
  return out;
}

function buildCloseArgs(win) {
  if (!win || !win.handle) return null;
  return ['drive', 'close', '--handle', String(win.handle), '--json'];
}

function allowed(argv) {
  if (!Array.isArray(argv) || argv.length < 2) return false;
  return ALLOWED.some(function (a) {
    return a[0] === argv[0] && a[1] === argv[1];
  });
}

/* What the screen says about one answer. `lines` are shown as they are; `tone`
   is 'ok', 'refused' or 'unknown', and the screen colours by it. */
function describeAnswer(op, answer) {
  const a = answer || {};
  if (a.code === 'NOT_WINDOWS') {
    return { tone: 'unknown', lines: [a.why || 'this machine cannot be driven'] };
  }
  if (a.ok) {
    if (op === 'open') {
      const w = a.window || {};
      return {
        tone: 'ok',
        lines: [
          'Opened ' + (w.process || 'the program') + ': "' + (w.title || '') + '"',
          'window ' + w.handle + ', pid ' + w.pid + ', matched as ' + (a.matched || 'unknown')
        ]
      };
    }
    if (op === 'plan') {
      const c = a.control || {};
      const lines = ['Window: "' + ((a.window || {}).title || '') + '" (pid ' + (a.window || {}).pid + ')'];
      lines.push(c.name
        ? 'Control: ' + c.name + ' (' + (c.type || 'unknown type') + ')'
        : 'Control: none resolved');
      if (a.control_reason) lines.push('Chosen because: ' + a.control_reason);
      lines.push(a.expect
        ? 'Expecting: "' + a.expect + '" to appear'
        : 'No expected change was stated, so the result can only be described');
      (a.warnings || []).forEach(function (w) { lines.push('Note: ' + w); });
      return { tone: 'ok', lines: lines };
    }
    if (op === 'do') {
      const lines = [];
      const acted = a.acted || {};
      lines.push(acted.typed ? 'Typed: "' + acted.typed + '"' : 'Done.');
      if (a.verified === true) lines.push('Read back from the control: verified');
      else if (a.verified === false) lines.push('Read back: not what was expected');
      else lines.push('Read back: nothing to compare, so this is not verified');
      if (a.after !== undefined && a.after !== null) lines.push('The control now reads: "' + a.after + '"');
      return { tone: a.verified === true ? 'ok' : 'unknown', lines: lines };
    }
    if (op === 'windows') {
      const list = a.windows || [];
      if (!list.length) return { tone: 'unknown', lines: ['No visible windows were reported'] };
      return {
        tone: 'ok',
        lines: list.map(function (w) {
          return (w.title || '(no title)') + ' — ' + (w.process || '?') + ', pid ' + w.pid;
        })
      };
    }
    return { tone: 'ok', lines: [a.note || 'Done.'] };
  }
  const lines = [a.why || 'the engine gave no reason'];
  if (a.note) lines.push(a.note);
  if (a.started_process) lines.push('started: ' + a.started_process + ' (pid ' + a.started_pid + ')');
  if (a.looked_for) lines.push('looked for: ' + a.looked_for);
  (a.candidates || []).forEach(function (c) {
    lines.push('candidate: ' + (c.title || c.name || '?') + ' — pid ' + (c.pid || '?') +
      (c.handle ? ', handle ' + c.handle : ''));
  });
  return { tone: 'refused', lines: lines };
}

const API = {
    ALLOWED: ALLOWED,
    allowed: allowed,
    buildOpenArgs: buildOpenArgs,
    buildPlanArgs: buildPlanArgs,
    buildDoArgs: buildDoArgs,
    buildCloseArgs: buildCloseArgs,
    describeAnswer: describeAnswer
};

/* One implementation, used by the window and tested by node: the page gets it
   from here rather than keeping a second copy of the same rules. */
if (typeof module !== 'undefined' && module.exports) {
  module.exports = API;
}
if (typeof window !== 'undefined') {
  window.programs = API;
}
