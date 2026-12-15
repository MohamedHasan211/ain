'use strict';
/* عين — مشغّل العميل الخلفي. ده اللي بيتشغّل كعملية لوحدها بعد ما النافذة
   تتقفل. مفيش أي منطق هنا: بيعمل العميل وبيخليه عايش، وبيطفي نفسه لو الأب
   قال. الحساب والحكم كله في ain.py والمحرّك. */

const path = require('path');
const agentMod = require(path.join(__dirname, 'agent.js'));

function arg(name, fallback) {
  const i = process.argv.indexOf('--' + name);
  if (i >= 0 && process.argv[i + 1]) return process.argv[i + 1];
  return fallback;
}

const home = arg('home', '');
const version = arg('version', '');

if (!home) { process.stderr.write('agentd: --home is required\n'); process.exit(2); }

const agent = agentMod.createAgent({
  home: home,
  version: version,
  log: function (m) {
    try { process.stdout.write(new Date().toISOString() + ' ' + m + '\n'); } catch (e) {}
  }
});

agent.start(function (r) {
  if (!r.ok) { process.stderr.write('agentd: ' + JSON.stringify(r) + '\n'); process.exit(3); }
  process.stdout.write('agentd: ready on 127.0.0.1:' + r.port + '\n');
});

function bye() {
  agent.stop(function () { process.exit(0); });
}
process.on('SIGTERM', bye);
process.on('SIGINT', bye);
