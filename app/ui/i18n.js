'use strict';
/* Ain - every word the app shows, in one place, in English.

   The app is English only: there is one table, there is no second language to
   fall back to, and a key that is missing shows its own name rather than
   quietly borrowing a translation. The test below fails if any string carries
   a non-Latin script, so a stray translation cannot creep back in. */
const STRINGS = {
    'brand.name': 'Ain',
    'brand.sub': 'Your laptop, accounted for',
    'nav.ask': 'Ask',
    'nav.settings': 'Settings',
    'nav.observe': 'Observatory',
    'obs.hint': 'Every line here is something Ain saw or decided, with the number behind it. The observatory only records; it does nothing.',
    'obs.title': 'Observatory',
    'obs.empty': 'Nothing recorded yet.',
    'obs.col': 'Time',
    'obs.measure': 'Measure',
    'obs.inputs': 'Inputs',
    'obs.kind.update.check': 'Update check',
    'obs.kind.ask.route': 'Question route',
    'obs.kind.model.fit': 'Model choice',
    'obs.kind.machine.state': 'Machine state',
    'obs.kind.download.size': 'Download size',
    'plan.more': 'and {n} more',
    'plan.newDirs': 'folders to be created:',
    'plan.readOnly': 'This reads only - it changes nothing.',
    'plan.undo': 'To take it back:',
    'plan.undoAfter': 'the undo command is printed when it finishes.',
    'plan.confirm': 'Run the plan',
    'plan.cancel': 'Cancel',
    'plan.running': 'Running...',
    'plan.done': 'Done.',
    'plan.failed': 'Not done: {v}',
    'plan.undoNow': 'Take it back',
    'plan.undone': 'Taken back.',
    'ask.placeholder': 'Type your question… e.g. 12 × 7, or explain list vs tuple',
    'ask.hint': 'Arithmetic is computed here exactly; the model only writes prose.',
    'ask.btn': 'Ask',
    'ask.working': 'Asking…',
    'ask.loading': 'Loading the model for the first time, give it a minute…',
    'empty.title': 'Type your question',
    'empty.sub': 'Maths, programming, language — everything you ask is kept on the side.',
    'rail.title': 'What you asked',
    'rail.clear': 'Clear',
    'rail.empty': 'Nothing yet.',
    'basis.head': 'Basis',
    'basis.computation': 'Computed here',
    'basis.model': 'Model wrote the prose',
    'basis.memory': 'Passages from memory',
    'basis.action': 'Action taken',
    'basis.engine': 'From the engine',
    'basis.confidence': 'Confidence',
    'work.exact': 'Exact result: {v}',
    'work.approx': 'Result {v} — rounded, exact value {f}',
    'work.neg': 'negate',
    'answer.model': 'Model: {v}',
    'answer.noModel': 'no model',
    'answer.mathOnly': 'computation only',
    'set.lang': 'Language',
    'set.model': 'Model',
    'set.engine': 'Engine (ain.py)',
    'set.update': 'Update',
    'set.data': 'Data',
    'k.model': 'Model',
    'k.fit': 'Fits this machine?',
    'k.ram': 'Machine RAM',
    'k.disk': 'Free space',
    'k.dir': 'Model folder',
    'k.ver': 'Version',
    'k.upd': 'Last check',
    'k.data': 'App folder',
    'btn.download': 'Download model',
    'btn.resume': 'Resume download',
    'model.partial': '{mb} of {total} is already here. Press “Resume download” and it carries on from where it stopped, not from the start.',
    'btn.pickDir': 'Change folder',
    'btn.stop': 'Stop model',
    'btn.engine': 'Read status',
    'nav.worker': 'Worker',
    'wk.h': 'Background worker',
    'wk.stop': 'Stop the job',
    'wk.start': 'Start the worker',
    'wk.log': 'Last lines',
    'wk.nolog': 'No log lines yet.',
    'wk.whyRunning': 'still working',
    'wk.whyWaiting': 'waiting for its turn',
    'wk.whyNone': 'no reason recorded',
    'wk.whenUnknown': 'time not recorded',
    'bg.running': 'Background: running {v}',
    'bg.idle': 'Background: running, nothing waiting',
    'bg.lastBad': 'Background: running, last job {v} — {w}',
    'bg.stopped': 'Background: stopped {v} ago — {w}',
    'bg.unknown': 'Background: unknown — {v}',
    'bg.noanswer': 'the worker has not answered',
    'bg.noheartbeat': 'no heartbeat yet',
    'bg.noreason': 'no reason recorded',
    'bg.nostop': 'the worker left no stop line',
    'plan.queued': 'Queued to the background worker ({v}). The Worker screen shows it running.',
    'engine.idle': 'Press Read status to ask the engine for its state.',
    'engine.reading': 'Reading the engine…',
    'engine.empty': 'The engine answered with nothing ({v}).',
    'engine.fail': 'Could not read the engine: {v}',
    'btn.update': 'Check for update',
    'btn.openData': 'Open folder',
    'btn.choose': 'Choose',
    'btn.chosen': 'Chosen',
    'chip.ready': 'Model running: {v}',
    'chip.readyToStart': 'Model present, starts on your first question',
    'chip.needsModel': 'No model installed',
    'chip.needsRunner': 'llama.cpp runner missing',
    'chip.nothingFits': 'No model fits this machine',
    'fit.yes': 'Yes, {g} RAM is enough',
    'row.ram': '{g} RAM',
    'row.noFit': 'Does not fit this machine',
    'row.activeNoFit': 'Smallest model in the list, still does not fit this machine',
    'row.noFitTitle': 'This machine has less RAM than the model needs',
    'fit.no': 'No — needs at least {g} RAM',
    'model.none': 'No model installed. Pick one below, or download the one that fits.',
    'model.need': 'The smallest model needs {g} GB RAM and {mb} MB of space. This machine has {ram} GB.',
    'model.dl.progress': 'Downloading {what}: {pct}% ({mb} of {total} MB)',
    'model.dl.done': 'Downloaded and verified by hash.',
    'model.dl.fail': 'Download failed: {v}',
    'model.dl.start': 'Starting the download…',
    'toast.saved': 'Saved.',
    'toast.cleared': 'Cleared.',
    'toast.askFail': 'Question failed: {v}',
    'toast.updateNone': 'No new version (you have {v}).',
    'toast.updateFound': 'Update available: {v}',
    'toast.updateFail': 'Check failed: {v}',
    'upd.checking': 'Checking…',
    'upd.current': 'You are on the latest version ({v}).',
    'upd.newer': 'A newer version exists: {v} (you have {cur}).',
    'upd.noFeed': 'No update feed is published yet, so there is nothing to compare against.',
    'upd.fail': 'The check failed: {v}',
    'upd.downloading': 'Downloading {pct}% ({mb} of {total} MB)',
    'upd.resumed': 'It resumed from {mb} MB instead of starting over.',
    'upd.verified': 'Downloaded and the sha256 matched.',
    'upd.staged': 'Unpacked into the staging folder and verified ({n} files, {h} hashed). The swap is not enabled in this build yet, and the app you are using is untouched.',
    'upd.downloadFail': 'The download failed: {v}',
    'upd.applying': 'Closing the app, swapping the version, and opening again by itself…',
    'upd.applyFail': 'The swap failed: {v}',
    'upd.confirmed': 'Updated to {v}, and the running version confirms it.',
    'upd.unchanged': 'The swap ran but the running version is still {v}, so the update failed.',
    'upd.rolledBack': 'The update failed and the previous version {v} was restored ({why}).',
    'btn.get': 'Download the update',
    'btn.full': 'Download the full file',
    'upd.delta': '{n} files, {mb} MB',
    'upd.preparing': 'Working out what changed…',
    'btn.apply': 'Install the update',
    'mix.banner': 'The files on disk are version {files}, and this window is running version {running}. Quit Ain and open it again so the new version runs.',
    'mix.version': '{running} (files on disk: {files})',
    'toast.langSet': 'Language changed.',
    'modal.download': 'Downloading the model',
    'modal.close': 'Close',
    'sample.1': 'What is 12 × 7?',
    'sample.2': '(240 + 60) ÷ 3',
    'sample.3': 'Difference between a list and a tuple in Python?'
};

function t(lang, key, vars) {
  let s = STRINGS[key];
  if (s === undefined) return key;
  if (vars) {
    Object.keys(vars).forEach(function (k) { s = s.split('{' + k + '}').join(String(vars[k])); });
  }
  return s;
}

/* Any key the interface asks for that has no string. The test runs this. */
function missingKeys(keys) {
  const wanted = keys || Object.keys(STRINGS);
  return wanted.filter(function (k) { return !STRINGS[k]; });
}

/* Model labels arrive in both languages from the engine; the app shows the
   English one and falls back to whatever single label it got. */
function labelFor(lang, m) {
  if (!m) return '';
  return m.label_en || m.label || '';
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = { STRINGS: STRINGS, t: t, missingKeys: missingKeys, labelFor: labelFor };
}
