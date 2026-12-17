#!/usr/bin/env node
'use strict';
/* Runs the exact commands the Programs screen would run, on this machine.

   The unit tests prove the screen builds the right arguments; this proves those
   arguments do the thing on a real Windows machine: open notepad, plan the
   write, do it, and read the marker back. It prints the same lines the screen
   would print, so the log of a green run reads like the screen.

   Nothing here reaches into the engine in a way the screen could not. */

const { execFileSync } = require('child_process');
const path = require('path');
const pg = require(path.join(__dirname, '..', 'ui', 'programs.js'));

const ROOT = path.join(__dirname, '..', '..');
const PY = process.env.AIN_PYTHON || 'python';

function run(argv) {
  const out = execFileSync(PY, [path.join(ROOT, 'ain.py')].concat(argv), {
    encoding: 'utf8',
    timeout: 180000,
    env: Object.assign({}, process.env, { AIN_LANG: 'en' })
  });
  const lines = String(out).split('\n').filter(function (l) {
    const t = l.trim();
    return t.charAt(0) === '{' && t.charAt(t.length - 1) === '}';
  });
  if (!lines.length) throw new Error('no answer from the engine for: ' + argv.join(' '));
  return JSON.parse(lines[lines.length - 1]);
}

function say(label, answer, op) {
  const d = pg.describeAnswer(op, answer);
  console.log('--- ' + label + ' [' + d.tone + ']');
  d.lines.forEach(function (l) { console.log('    ' + l); });
  return d;
}

function main() {
  const marker = 'ain-screen-' + Date.now();
  let failed = 0;

  const open = run(pg.buildOpenArgs('notepad.exe'));
  const openShown = say('open', open, 'open');
  if (!open.ok || openShown.tone !== 'ok') { failed++; }
  if (!open.ok) {
    console.error('the screen could not open a program on this machine; nothing further can be proved');
    process.exit(1);
  }

  const win = open.window;
  const plan = run(pg.buildPlanArgs(win, marker));
  const planShown = say('plan', plan, 'plan');
  if (!plan.ok || !plan.control) { failed++; }

  const did = run(pg.buildDoArgs(win, marker));
  const didShown = say('do', did, 'do');
  if (!did.ok || did.verified !== true) { failed++; }

  run(pg.buildCloseArgs(win));
  console.log('--- close [done]');

  if (failed) {
    console.error('\nthe screen\'s own commands did not do the job on this machine');
    process.exit(1);
  }
  console.log('\nthe screen\'s own commands opened a program, named the control, wrote into it and read it back');
  process.exit(0);
}

main();
