'use strict';
/* الجسر الوحيد بين الواجهة والبرنامج. مفيش nodeIntegration في الشاشة: كل اللي
   الواجهة تقدر تعمله مكتوب هنا بالاسم. */
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('ain', {
  version: function () { return ipcRenderer.invoke('app:version'); },
  info: function () { return ipcRenderer.invoke('app:info'); },
  openData: function () { return ipcRenderer.invoke('app:open-data'); },

  getSettings: function () { return ipcRenderer.invoke('settings:get'); },
  setSettings: function (patch) { return ipcRenderer.invoke('settings:set', patch); },

  ask: function (question) { return ipcRenderer.invoke('ask:send', { question: question }); },
  onAskProgress: function (cb) {
    const fn = function (evt, data) { cb(data); };
    ipcRenderer.on('ask:progress', fn);
    return function () { ipcRenderer.removeListener('ask:progress', fn); };
  },
  history: function () { return ipcRenderer.invoke('history:list'); },
  clearHistory: function () { return ipcRenderer.invoke('history:clear'); },

  model: {
    status: function () { return ipcRenderer.invoke('model:status'); },
    plan: function () { return ipcRenderer.invoke('model:plan'); },
    models: function () { return ipcRenderer.invoke('model:models'); },
    choose: function (fileName) { return ipcRenderer.invoke('model:choose', fileName); },
    pickDir: function () { return ipcRenderer.invoke('model:pick-dir'); },
    download: function () { return ipcRenderer.invoke('model:download'); },
    stop: function () { return ipcRenderer.invoke('model:stop'); },
    onProgress: function (cb) {
      const fn = function (evt, data) { cb(data); };
      ipcRenderer.on('model:progress', fn);
      return function () { ipcRenderer.removeListener('model:progress', fn); };
    }
  },

  observe: function (limit) { return ipcRenderer.invoke('observe:recent', limit); },

  programs: {
    windows: function () { return ipcRenderer.invoke('programs:windows'); },
    open: function (program) { return ipcRenderer.invoke('programs:open', program); },
    plan: function (req) { return ipcRenderer.invoke('programs:plan', req); },
    run: function (req) { return ipcRenderer.invoke('programs:do', req); },
    close: function (win) { return ipcRenderer.invoke('programs:close', win); }
  },

  files: {
    index: function () { return ipcRenderer.invoke('files:index'); },
    status: function () { return ipcRenderer.invoke('files:status'); },
    search: function (words) { return ipcRenderer.invoke('files:search', words); },
    recent: function () { return ipcRenderer.invoke('files:recent'); },
    reveal: function (path) { return ipcRenderer.invoke('files:reveal', path); }
  },

  machine: {
    status: function () { return ipcRenderer.invoke('machine:status'); },
    list: function (words) { return ipcRenderer.invoke('machine:list', words); },
    refresh: function () { return ipcRenderer.invoke('machine:refresh'); },
    reveal: function (path) { return ipcRenderer.invoke('machine:reveal', path); }
  },

  engine: function () { return ipcRenderer.invoke('engine:status'); },
  onNav: function (fn) { ipcRenderer.on('nav:go', function (evt, screen) { fn(screen); }); },
  worker: {
    state: function () { return ipcRenderer.invoke('worker:state'); },
    start: function () { return ipcRenderer.invoke('worker:start'); },
    stop: function (id) { return ipcRenderer.invoke('worker:stop', id); },
    quit: function () { return ipcRenderer.invoke('worker:quit'); }
  },
  plan: {
    ask: function (question) { return ipcRenderer.invoke('plan:ask', question); },
    apply: function (argv) { return ipcRenderer.invoke('plan:apply', argv); }
  },
  update: {
    check: function () { return ipcRenderer.invoke('update:check'); },
    plan: function () { return ipcRenderer.invoke('update:plan'); },
    download: function (mode) { return ipcRenderer.invoke('update:download', mode); },
    apply: function () { return ipcRenderer.invoke('update:apply'); },
    status: function () { return ipcRenderer.invoke('update:status'); },
    last: function () { return ipcRenderer.invoke('update:last'); },
    onProgress: function (cb) {
      const fn = function (evt, data) { cb(data); };
      ipcRenderer.on('update:progress', fn);
      return function () { ipcRenderer.removeListener('update:progress', fn); };
    }
  }
});
