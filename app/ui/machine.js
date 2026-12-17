'use strict';
/* Ain - the Machine screen's rules, kept out of the window so they can be tested
   without Electron.

   This screen answers "what is on this laptop": every program that is installed,
   whether or not it is running. It shows what the engine read it from, field by
   field, and it says unknown where a record has nothing, instead of filling the
   gap from somewhere else.

   The page loads its scripts as plain scripts, so everything here lives inside
   one function and only the one object leaves it. */
(function () {

  /* The commands the screen is allowed to run. Nothing else reaches the engine
     from here, so the window cannot become a general shell by accident. */
  const ALLOWED = [
    ['inventory', 'status', '--json'],
    ['inventory', 'list', '--json'],
    ['inventory', 'reveal', '--json']
  ];

  const ROW_LIMIT = '300';

  function buildStatusArgs() {
    return ['inventory', 'status', '--json'];
  }

  function wordsOf(text) {
    return String(text || '').split(/\s+/).filter(function (w) { return w.length > 0; });
  }

  function buildListArgs(text) {
    const words = wordsOf(text);
    const args = ['inventory', 'list'];
    words.forEach(function (w) { args.push(w); });
    args.push('--limit', ROW_LIMIT, '--json');
    return args;
  }

  function buildRefreshArgs() {
    return ['inventory', 'list', '--refresh', '--limit', ROW_LIMIT, '--json'];
  }

  function buildRevealArgs(path) {
    const p = String(path || '');
    if (!p) return null;
    return ['inventory', 'reveal', '--path', p, '--json'];
  }

  function allowed(argv) {
    if (!Array.isArray(argv) || argv.length < 2) return false;
    return ALLOWED.some(function (a) {
      return a[0] === argv[0] && a[1] === argv[1];
    });
  }

  /* What one program row says, in the engine's own words. */
  function rowLines(row) {
    const r = row || {};
    const lines = [];
    lines.push(r.name || '(no name)');
    if (r.version) lines.push('  version ' + r.version);
    if (r.publisher) lines.push('  publisher ' + r.publisher);
    lines.push('  ' + (r.exe ? 'executable: ' + r.exe : 'executable: unknown'));
    if (r.install_location) lines.push('  installed in ' + r.install_location);
    (r.found_in || []).forEach(function (where) { lines.push('  found in ' + where); });
    const fields = r.fields || {};
    Object.keys(fields).forEach(function (k) {
      if (String(fields[k]).indexOf('unknown') === 0) lines.push('  ' + k + ': ' + fields[k]);
    });
    return lines;
  }

  function describeAnswer(op, answer) {
    const a = answer || {};
    if (!a.ok) {
      const lines = [a.why || 'the engine gave no reason'];
      if (a.note) lines.push(a.note);
      if (a.looked_for) lines.push('looked for: ' + a.looked_for);
      (a.limits || []).forEach(function (l) { lines.push(l); });
      return { tone: 'refused', lines: lines };
    }
    if (op === 'status') {
      const lines = [];
      lines.push(a.count === 1 ? '1 program installed.' : (a.count || 0) + ' programs installed.');
      if (a.count) {
        lines.push(a.with_exe + ' of them have an executable it can name; ' +
          a.unknown_exe + ' do not, and each of those says why.');
        const s = a.sources || {};
        lines.push('Where they were found: ' + (s.registry || 0) + ' in the uninstall keys, ' +
          (s.store || 0) + ' in the Store package list, ' + (s['start-menu'] || 0) + ' only from a Start Menu shortcut.');
      }
      (a.read || []).forEach(function (l) { lines.push(l); });
      if (a.count) {
        lines.push('');
        lines.push('What it never does:');
        (a.limits || []).forEach(function (l) { lines.push('  ' + l); });
      } else {
        (a.limits || []).forEach(function (l) { lines.push(l); });
      }
      return { tone: a.count ? 'ok' : 'unknown', lines: lines };
    }
    if (op === 'reveal') {
      return { tone: 'ok', lines: [a.note || 'opened the folder', a.folder ? 'folder: ' + a.folder : ''].filter(Boolean) };
    }
    const rows = a.rows || [];
    const lines = [];
    const matched = typeof a.matched === 'number' ? a.matched : rows.length;
    if (a.truncated) {
      lines.push('Showing ' + a.shown + ' of ' + matched + ' programs; the rest are on the machine, not on this screen.');
    } else if (matched === 0) {
      lines.push('Nothing installed matches.');
    } else {
      lines.push(matched === 1 ? '1 program.' : matched + ' programs.');
    }
    if (a.note) lines.push(a.note);
    rows.forEach(function (r) {
      rowLines(r).forEach(function (l) { lines.push(l); });
    });
    if (a.from_cache) {
      lines.push('Read from the copy it took earlier, because that copy is under an hour old. ' +
        'Press "Read the machine again" to read it now.');
    }
    const anyUnknown = rows.some(function (r) { return !r.exe; });
    return { tone: anyUnknown ? 'unknown' : 'ok', lines: lines };
  }

  const API = {
    ALLOWED: ALLOWED,
    allowed: allowed,
    wordsOf: wordsOf,
    buildStatusArgs: buildStatusArgs,
    buildListArgs: buildListArgs,
    buildRefreshArgs: buildRefreshArgs,
    buildRevealArgs: buildRevealArgs,
    rowLines: rowLines,
    describeAnswer: describeAnswer
  };

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = API;
  }
  if (typeof window !== 'undefined') {
    window.machine = API;
  }

})();
