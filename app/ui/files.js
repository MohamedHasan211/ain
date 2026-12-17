'use strict';
/* The page loads this file as a plain script next to programs.js, and two
   scripts share one global scope: a top-level name declared in both throws and
   the whole file never runs. Everything lives inside this function, and only
   the one object leaves it. */
(function () {
/* Ain - the Files screen's rules, kept out of the window so they can be tested
   without Electron.

   The screen shows his own files, and it is not allowed to add anything of its
   own to what the engine said. Every line comes from an answer: the index file
   it was read from, when that index was written, which fields came from the
   index and which were read off the disk just now, and whether the disk still
   matches. A file that changed after the index, or is gone, says so on its own
   line instead of looking current.

   When the engine refuses - no index yet, no words typed, a folder with no
   program to open it - the screen shows the refusal. It never draws an empty
   list that could be read as "there is nothing here". */

  /* The commands the screen is allowed to run. Nothing else reaches the engine
     from here, so the window cannot become a general shell by accident. */
  const ALLOWED = [
    ['files', 'index', '--json'],
    ['files', 'status', '--json'],
    ['files', 'search', '--json'],
    ['files', 'recent', '--json'],
    ['files', 'reveal', '--json']
  ];

  const ROW_LIMIT = '100';

  function buildIndexArgs() {
    return ['files', 'index', '--json'];
  }

  function buildStatusArgs() {
    return ['files', 'status', '--json'];
  }

  function wordsOf(text) {
    return String(text || '').split(/\s+/).filter(function (w) { return w.length > 0; });
  }

  function buildSearchArgs(text) {
    const words = wordsOf(text);
    if (!words.length) return null;
    return ['files', 'search'].concat(words).concat(['--limit', ROW_LIMIT, '--json']);
  }

  function buildRecentArgs() {
    return ['files', 'recent', '--limit', ROW_LIMIT, '--json'];
  }

  function buildRevealArgs(path) {
    const p = String(path || '');
    if (!p) return null;
    return ['files', 'reveal', '--path', p, '--json'];
  }

  function allowed(argv) {
    if (!Array.isArray(argv) || argv.length < 2) return false;
    return ALLOWED.some(function (a) {
      return a[0] === argv[0] && a[1] === argv[1];
    });
  }

  /* One row, said the way the engine said it: the path, its size and date, and
     the line about whether the disk still matches the index. */
  function rowLines(row) {
    const r = row || {};
    return [
      r.path || '(no path)',
      '  ' + (r.size_text || 'size not recorded') + ', changed ' + (r.modified_text || 'date not recorded'),
      '  ' + (r.freshness_text || 'the engine did not say whether the disk still matches')
    ];
  }

  function describeAnswer(op, answer) {
    const a = answer || {};
    if (!a.ok) {
      const lines = [a.why || 'the engine gave no reason'];
      if (a.note) lines.push(a.note);
      if (a.looked_for) lines.push('looked for: ' + a.looked_for);
      return { tone: 'refused', lines: lines };
    }
    if (op === 'status' || op === 'index') {
      const lines = (a.read || []).slice();
      if (lines.length) {
        lines.push('');
        lines.push('What it never does:');
        (a.limits || []).forEach(function (l) { lines.push('  ' + l); });
      }
      return { tone: 'ok', lines: lines };
    }
    const idx = a.index || {};
    const rows = a.rows || [];
    const lines = [];
    const matched = typeof a.matched === 'number' ? a.matched : rows.length;
    if (a.truncated) {
      lines.push('Showing ' + a.shown + ' of ' + matched + ' matches; the rest are in the index, not on this screen.');
    } else if (matched === 0) {
      lines.push('Nothing in the index matches.');
    } else {
      lines.push(matched === 1 ? '1 file.' : matched + ' files.');
    }
    if (a.note) lines.push(a.note);
    rows.forEach(function (r) {
      rowLines(r).forEach(function (l) { lines.push(l); });
    });
    if (idx.path) {
      lines.push('Read from ' + idx.path + ', written ' + (idx.written_at_text || 'at a time it did not record') +
        ' (' + (idx.age_text || 'age unknown') + ').');
    }
    const stale = rows.some(function (r) { return r.freshness !== 'matches'; });
    return { tone: stale ? 'unknown' : 'ok', lines: lines };
  }

  const API = {
    ALLOWED: ALLOWED,
    allowed: allowed,
    wordsOf: wordsOf,
    buildIndexArgs: buildIndexArgs,
    buildStatusArgs: buildStatusArgs,
    buildSearchArgs: buildSearchArgs,
    buildRecentArgs: buildRecentArgs,
    buildRevealArgs: buildRevealArgs,
    rowLines: rowLines,
    describeAnswer: describeAnswer
  };

  /* One implementation, used by the window and tested by node. */
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = API;
  }
  if (typeof window !== 'undefined') {
    window.files = API;
  }

})();
