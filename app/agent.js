'use strict';
/* عين — العملية اللي بتفضل شغالة بعد ما النافذة تتقفل.

   محمد طلب إن عين تكمّل شغلها والنافذة مقفولة. الطريقة: عملية واحدة صغيرة
   بتملك المحرّك، والنافذة تبقى عميل عليها. النافذة تقفل، العملية تفضل.

   القواعد اللي الكود ده بيحميها:
   - السيرفر بيسمع على 127.0.0.1 بس. مش 0.0.0.0: محدش على الشبكة يوصل له.
   - كل طلب لازم معاه توكن، والتوكن في ملف مقفول على المستخدم (0600). مقارنة
     التوكن بوقت ثابت، عشان الفرق في الزمن ما يقولش حاجة عنه.
   - الهوست لازم يكون 127.0.0.1 أو localhost بالبورت بتاعنا. من غير كده صفحة
     في البراوزر تقدر تكلّم السيرفر عن طريق DNS rebinding.
   - عملية واحدة بس في المرة: التانية بتلاقي العملية الحية وبتقول ALREADY_RUNNING
     بدل ما تفتح بورت تاني وتتنافس عليها.
   - مفيش حاجة بتتمسح هنا. الخطة المرفوضة بتتحفظ على الديسك، فلو العملية ماتت
     أو النافذة اتقفلت، الخطة لسه موجودة لما تفتح تاني. */

const http = require('http');
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const HOST = '127.0.0.1';
const MAX_BODY = 256 * 1024;
const AGENT_FILE = 'agent.json';
/* البيوت اللي فيها عميل شغال في العملية دي. من غيرها، العملية مش بتعرف تفرّق
   بين ملف عميل حي بتاعها هي وملف قديم شايل نفس رقم العملية. */
const LIVE_HOMES = new Set();
const QUEUE_FILE = 'queued-plan.json';

function newToken() {
  return crypto.randomBytes(32).toString('hex');
}

/* مقارنة بوقت ثابت: طول مختلف = رفض، والبايتات بتتقارن كلها في نفس الزمن. */
function sameToken(a, b) {
  const ab = Buffer.from(String(a == null ? '' : a), 'utf8');
  const bb = Buffer.from(String(b == null ? '' : b), 'utf8');
  if (ab.length !== bb.length || ab.length === 0) return false;
  try { return crypto.timingSafeEqual(ab, bb); } catch (e) { return false; }
}

function hostOk(hostHeader, port) {
  const h = String(hostHeader || '').toLowerCase();
  return h === HOST + ':' + port || h === 'localhost:' + port;
}

function writeFilePrivate(file, obj) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const tmp = file + '.tmp';
  fs.writeFileSync(tmp, JSON.stringify(obj, null, 2), { encoding: 'utf8', mode: 0o600 });
  try { fs.chmodSync(tmp, 0o600); } catch (e) {}
  fs.renameSync(tmp, file);
  return file;
}

function readAgentFile(home) {
  try {
    const raw = fs.readFileSync(path.join(home, AGENT_FILE), 'utf8').replace(/^\uFEFF/, '');
    const j = JSON.parse(raw);
    if (!j || typeof j !== 'object') return null;
    if (!j.port || !j.token || !j.pid) return null;
    return { pid: Number(j.pid), port: Number(j.port), token: String(j.token),
      startedAt: String(j.startedAt || ''), version: String(j.version || '') };
  } catch (e) { return null; }
}

function pidAlive(pid) {
  const n = Number(pid);
  if (!n || n < 1) return false;
  try { process.kill(n, 0); return true; } catch (e) { return e && e.code === 'EPERM'; }
}

/* الخطة اللي اترفضت عشان ملف اتغير. بتتحفظ على الديسك، مش في الذاكرة:
   العملية ممكن تقع، والخطة لازم تفضل. */
function saveQueuedPlan(home, plan) {
  if (!plan || typeof plan !== 'object') return null;
  const rec = {
    at: new Date().toISOString(),
    question: String(plan.question || ''),
    plan: plan,
    why: String(plan.why || '')
  };
  writeFilePrivate(path.join(home, QUEUE_FILE), rec);
  return rec;
}

function readQueuedPlan(home) {
  try {
    const raw = fs.readFileSync(path.join(home, QUEUE_FILE), 'utf8').replace(/^\uFEFF/, '');
    const j = JSON.parse(raw);
    return j && typeof j === 'object' && j.plan ? j : null;
  } catch (e) { return null; }
}

function clearQueuedPlan(home) {
  try { fs.unlinkSync(path.join(home, QUEUE_FILE)); return true; } catch (e) { return false; }
}

function createAgent(opts) {
  opts = opts || {};
  const home = opts.home;
  if (!home) throw new Error('agent needs a home directory');
  const log = typeof opts.log === 'function' ? opts.log : function () {};
  const version = String(opts.version || '');

  let server = null;
  let info = null;          /* { pid, port, token, startedAt, version } */
  let attached = 0;
  let stopped = false;

  function state() {
    const queued = readQueuedPlan(home);
    return {
      ok: true,
      pid: process.pid,
      startedAt: info ? info.startedAt : '',
      version: version,
      attached: attached,
      queued: queued ? { at: queued.at, question: queued.question, why: queued.why } : null
    };
  }

  function send(res, code, obj) {
    const body = JSON.stringify(obj);
    res.writeHead(code, { 'content-type': 'application/json; charset=utf-8',
      'content-length': Buffer.byteLength(body), 'cache-control': 'no-store' });
    res.end(body);
  }

  function readBody(req, cb) {
    let size = 0;
    const chunks = [];
    req.on('data', function (c) {
      size += c.length;
      if (size > MAX_BODY) { req.destroy(); return; }
      chunks.push(c);
    });
    req.on('end', function () {
      if (!chunks.length) return cb(null, {});
      try { cb(null, JSON.parse(Buffer.concat(chunks).toString('utf8'))); }
      catch (e) { cb(new Error('bad json')); }
    });
    req.on('error', function () { cb(new Error('read failed')); });
  }

  function handle(req, res) {
    const port = info ? info.port : 0;
    if (!hostOk(req.headers.host, port)) {
      log('agent: refused host ' + String(req.headers.host));
      return send(res, 403, { ok: false, error: 'bad host' });
    }
    const got = req.headers['x-ain-token'];
    if (!sameToken(got, info && info.token)) {
      log('agent: refused request without the token');
      return send(res, 401, { ok: false, error: 'token' });
    }
    const url = String(req.url || '');
    const route = url.split('?')[0];

    if (req.method === 'GET' && route === '/state') return send(res, 200, state());
    if (req.method === 'POST' && route === '/attach') { attached++; return send(res, 200, state()); }
    if (req.method === 'POST' && route === '/detach') {
      attached = Math.max(0, attached - 1);
      return send(res, 200, state());
    }
    if (req.method === 'GET' && route === '/queue') {
      const q = readQueuedPlan(home);
      return send(res, 200, { ok: true, queued: q });
    }
    if (req.method === 'POST' && route === '/queue') {
      return readBody(req, function (err, body) {
        if (err) return send(res, 400, { ok: false, error: err.message });
        const rec = saveQueuedPlan(home, body);
        if (!rec) return send(res, 400, { ok: false, error: 'no plan' });
        return send(res, 200, { ok: true, queued: rec });
      });
    }
    if (req.method === 'POST' && route === '/queue/clear') {
      clearQueuedPlan(home);
      return send(res, 200, { ok: true, queued: null });
    }
    return send(res, 404, { ok: false, error: 'no route' });
  }

  /* بترجع { ok: true, port, token } أو { ok: false, code } - مش بترمي. */
  function start(cb) {
    const existing = readAgentFile(home);
    /* ملف بيقول عملية حية = مفيش عملية تانية. الاستثناء الوحيد: ملف شايل رقم
       العملية بتاعتنا إحنا ومفيش عميل مسجّل هنا (رقم اتكرر بعد كراش، أو ملف
       قديم)، وده بناخده. LIVE_HOMES هي اللي بتفرّق بين الاتنين. */
    if (existing && pidAlive(existing.pid)) {
      const oursAndRunning = existing.pid === process.pid && LIVE_HOMES.has(home);
      if (oursAndRunning || existing.pid !== process.pid) {
        return cb({ ok: false, code: 'ALREADY_RUNNING', pid: existing.pid, port: existing.port });
      }
    }
    const token = newToken();
    server = http.createServer(function (req, res) {
      try { handle(req, res); }
      catch (e) { log('agent: handler failed: ' + (e && e.message || e)); try { send(res, 500, { ok: false }); } catch (e2) {} }
    });
    server.on('error', function (e) {
      log('agent: listen failed: ' + (e && e.message || e));
      cb({ ok: false, code: 'LISTEN_FAILED', message: e && e.message || String(e) });
    });
    server.listen(0, HOST, function () {
      const port = server.address().port;
      info = { pid: process.pid, port: port, token: token,
        startedAt: new Date().toISOString(), version: version };
      try { writeFilePrivate(path.join(home, AGENT_FILE), info); }
      catch (e) {
        log('agent: could not write the agent file: ' + (e && e.message || e));
        try { server.close(); } catch (e2) {}
        return cb({ ok: false, code: 'NO_AGENT_FILE', message: e && e.message || String(e) });
      }
      LIVE_HOMES.add(home);
      log('agent: listening on ' + HOST + ':' + port);
      cb({ ok: true, port: port, token: token, pid: process.pid });
    });
  }

  function stop(cb) {
    if (stopped) return cb && cb({ ok: true, already: true });
    stopped = true;
    LIVE_HOMES.delete(home);
    const f = path.join(home, AGENT_FILE);
    try {
      const cur = readAgentFile(home);
      /* بنشيل الملف بس لو هو بتاعنا: عملية تانية ممكن تكون أخدت المكان. */
      if (!cur || cur.pid === process.pid) fs.unlinkSync(f);
    } catch (e) {}
    if (!server) return cb && cb({ ok: true });
    server.close(function () { cb && cb({ ok: true }); });
  }

  return {
    start: start, stop: stop, state: state,
    info: function () { return info; },
    port: function () { return info ? info.port : 0; },
    token: function () { return info ? info.token : ''; }
  };
}

/* النافذة بتسأل: في عملية شغالة؟ بترجع بيانات الاتصال، أو null.
   الـping مش مجرد وجود الملف: ملف قديم من عملية ماتت بيبقى موجود. */
function liveAgent(home, cb) {
  const info = readAgentFile(home);
  if (!info || !pidAlive(info.pid)) return cb(null);
  const req = http.request({ host: HOST, port: info.port, path: '/state', method: 'GET',
    headers: { host: HOST + ':' + info.port, 'x-ain-token': info.token }, timeout: 1500 },
  function (res) {
    const chunks = [];
    res.on('data', function (c) { chunks.push(c); });
    res.on('end', function () {
      if (res.statusCode !== 200) return cb(null);
      try {
        const j = JSON.parse(Buffer.concat(chunks).toString('utf8'));
        return cb(Object.assign({}, info, { state: j }));
      } catch (e) { return cb(null); }
    });
  });
  req.on('error', function () { cb(null); });
  req.on('timeout', function () { try { req.destroy(); } catch (e) {} cb(null); });
  req.end();
}

module.exports = {
  createAgent: createAgent, liveAgent: liveAgent,
  readAgentFile: readAgentFile, pidAlive: pidAlive,
  saveQueuedPlan: saveQueuedPlan, readQueuedPlan: readQueuedPlan, clearQueuedPlan: clearQueuedPlan,
  sameToken: sameToken, hostOk: hostOk, newToken: newToken,
  AGENT_FILE: AGENT_FILE, QUEUE_FILE: QUEUE_FILE, MAX_BODY: MAX_BODY, HOST: HOST
};
