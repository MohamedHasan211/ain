#!/usr/bin/env node
'use strict';
/* Runs the exact commands the Machine screen would run, on this machine.

   The unit tests prove the screen builds the right arguments. This proves those
   arguments do the thing against the real engine on Windows: it reads the
   uninstall keys, the Store package list and the Start Menu, lists programs that
   are not running, names an executable for some of them, and says unknown, with
   a reason, where a record has nothing.

   It prints the lines the screen would print, so a green log reads like the
   screen. On a machine that is not Windows there is nothing to read, and this
   says so and fails: a green run here would prove nothing. */

const { execFileSync } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');
const mc = require(path.join(__dirname, '..', 'ui', 'machine.js'));

const ROOT = path.join(__dirname, '..', '..');
const PY = process.env.AIN_PYTHON || 'python';
const home = fs.mkdtempSync(path.join(os.tmpdir(), 'ain-inventory-home-'));

function run(argv) {
  const out = execFileSync(PY, [path.join(ROOT, 'ain.py')].concat(argv), {
    encoding: 'utf8',
    timeout: 600000,
    env: Object.assign({}, process.env, { AIN_LANG: 'en', AIN_HOME: home })
  });
  const lines = String(out).split('\n').filter(function (l) {
    const t = l.trim();
    return t.charAt(0) === '{' && t.charAt(t.length - 1) === '}';
  });
  if (!lines.length) throw new Error('no answer from the engine for: ' + argv.join(' '));
  return JSON.parse(lines[lines.length - 1]);
}

function say(label, answer, op) {
  const d = mc.describeAnswer(op, answer);
  console.log('--- ' + label + ' [' + d.tone + ']');
  d.lines.forEach(function (l) { console.log('    ' + l); });
  return d;
}

function main() {
  const status = run(mc.buildStatusArgs());
  const shown = say('what it reads', status, 'status');

  if (process.platform !== 'win32') {
    console.error('\nthis is not Windows, so there were no Windows records to read: nothing is proved here');
    process.exit(1);
  }
  let failed = 0;
  if (!status.ok || !status.count) { failed++; }

  /* Every program, with the records it came from. */
  const all = run(mc.buildListArgs(''));
  const allShown = say('every program', all, 'list');
  if (!all.ok || !all.matched) { failed++; }

  /* A search for a name that must be on any Windows machine. */
  const edge = run(mc.buildListArgs('Microsoft'));
  const edgeShown = say('programs named Microsoft', edge, 'list');
  if (!edge.ok || !edge.matched) { failed++; }

  /* Each row has to carry the record behind each of its fields, and a row with
     no executable has to say unknown rather than leave it blank. */
  const rows = all.rows || [];
  const missingFields = rows.filter(function (r) { return !r.fields || !Object.keys(r.fields).length; });
  const blankExe = rows.filter(function (r) { return r.exe === undefined; });
  if (missingFields.length) { console.error(missingFields.length + ' rows carry no record for their fields'); failed++; }
  if (blankExe.length) { console.error(blankExe.length + ' rows say nothing at all about the executable'); failed++; }
  const withExe = rows.filter(function (r) { return !!r.exe; });
  if (!withExe.length) { console.error('not one row names an executable'); failed++; }
  const unknown = rows.filter(function (r) {
    return Object.keys(r.fields || {}).some(function (k) { return String(r.fields[k]).indexOf('unknown') === 0; });
  });
  console.log('--- rows: ' + rows.length + ', with an executable: ' + withExe.length +
    ', with at least one unknown field: ' + unknown.length);

  /* The Store package list has to have been read: it is one of the three
     records, and a silent zero would look like "no Store apps" instead of
     "never asked". */
  const sources = (status && status.sources) || {};
  if (!sources.store) {
    console.error('the Store package list produced nothing, and the log does not say why');
    failed++;
  }

  try { fs.rmSync(home, { recursive: true, force: true }); } catch (e) {}

  if (failed) {
    console.error('\nthe Machine screen\'s own commands did not behave on this machine (' + failed + ' checks failed)');
    process.exit(1);
  }
  console.log('\nthe screen\'s own commands read the installed programs on a real Windows machine, ' +
    'named an executable for some, and said unknown where a record had nothing');
  process.exit(0);
}

main();
