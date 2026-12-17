#!/usr/bin/env node
'use strict';
/* Runs the exact commands the Files screen would run, on this machine.

   The unit tests prove the screen builds the right arguments. This proves those
   arguments do the thing against the real engine: refuse when there is no index,
   read a real folder, answer with a path and a date, and say plainly when a file
   has changed since the index was written and when one is gone.

   It works in its own data folder (AIN_HOME) over a folder it makes itself, so
   it never reads the machine's own files and never touches a real index. The
   lines it prints are the lines the screen would print. */

const { execFileSync } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');
const fl = require(path.join(__dirname, '..', 'ui', 'files.js'));

const ROOT = path.join(__dirname, '..', '..');
const PY = process.env.AIN_PYTHON || 'python';

const home = fs.mkdtempSync(path.join(os.tmpdir(), 'ain-files-home-'));
const tree = fs.mkdtempSync(path.join(os.tmpdir(), 'ain-files-tree-'));
/* The folders to read are set the way a real machine sets them: in the engine's
   own config, in this run's data folder. The screen itself never chooses a
   folder - it reads the ones the engine was given. */
fs.writeFileSync(path.join(home, 'config.json'), JSON.stringify({ roots: [tree], hash_max_mb: 8 }), 'utf8');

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
  const d = fl.describeAnswer(op, answer);
  console.log('--- ' + label + ' [' + d.tone + ']');
  d.lines.forEach(function (l) { console.log('    ' + l); });
  return d;
}

function write(name, text) {
  const p = path.join(tree, name);
  fs.mkdirSync(path.dirname(p), { recursive: true });
  fs.writeFileSync(p, text, 'utf8');
  return p;
}

function main() {
  let failed = 0;
  const marker = 'ain-files-' + Date.now();
  /* The word is in the file's name: this searches names and paths, not what is
     inside a file. */
  const keep = write('notes/' + marker + '-plan.txt', 'the plan\n');
  const doomed = write('notes/meeting-notes.txt', 'the minutes\n');

  /* 1. Before anything has been read, the screen must refuse - not draw an
     empty list that could be read as "there is nothing here". */
  const before = say('status with no index', run(fl.buildStatusArgs()), 'status');
  if (before.tone !== 'refused') { failed++; }

  /* 2. Read a real folder, through the same command the button runs. */
  const read = say('read the folders', run(fl.buildIndexArgs()), 'index');
  if (read.tone !== 'ok') { failed++; }

  /* 3. A search must come back with the path, its size and date, and the line
     that says whether the disk still matches the index. */
  const found = say('search ' + marker, run(fl.buildSearchArgs(marker)), 'search');
  const rows = found.lines.join('\n');
  if (found.tone !== 'ok' || rows.indexOf(marker) < 0 || !/matches the index/.test(rows)) { failed++; }

  /* 4. Change the file after the index was written: the screen must say so. */
  fs.appendFileSync(keep, 'and a change that came after the index\n');
  const later = new Date(Date.now() + 5000);
  fs.utimesSync(keep, later, later);
  const stale = say('search after the file changed', run(fl.buildSearchArgs(marker)), 'search');
  if (stale.tone !== 'unknown' || !/changed after the index/.test(stale.lines.join('\n'))) { failed++; }

  /* 5. Remove the other file: the index still has it, and the screen must say
     it is not on the disk rather than showing it as current. */
  fs.unlinkSync(doomed);
  const gone = say('newest changes after a delete', run(fl.buildRecentArgs()), 'recent');
  const goneText = gone.lines.join('\n');
  if (gone.tone !== 'unknown' || !/not on disk now/.test(goneText)) { failed++; }

  /* 6. A search with nothing typed is refused, and a search that finds nothing
     says what it looked in. */
  if (fl.buildSearchArgs('   ') !== null) { failed++; }
  const emptySearch = say('search with no words',
    { ok: false, code: 'NO_WORDS', why: 'type a word to look for first' }, 'search');
  if (emptySearch.tone !== 'refused') { failed++; }
  const nothing = say('search for a word nothing has', run(fl.buildSearchArgs('zzzznothing')), 'search');
  if (!/Nothing in the index matches/.test(nothing.lines.join('\n')) ||
      !/holds \d+ files/.test(nothing.lines.join('\n'))) { failed++; }

  try { fs.rmSync(home, { recursive: true, force: true }); } catch (e) {}
  try { fs.rmSync(tree, { recursive: true, force: true }); } catch (e) {}

  if (failed) {
    console.error('\nthe Files screen\'s own commands did not behave on this machine (' + failed + ' checks failed)');
    process.exit(1);
  }
  console.log('\nthe screen\'s own commands refused before there was an index, read a real folder, ' +
    'and showed a file that changed and one that was gone');
  process.exit(0);
}

main();
