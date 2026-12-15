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

  /* الخلفية: النافذة بتسأل هي متوصّلة بعملية شغالة ولا بادئة من الأول. */
  agent: {
    state: function () { return ipcRenderer.invoke('agent:state'); },
    restart: function () { return ipcRenderer.invoke('agent:restart'); },
    onState: function (cb) {
      const fn = function (evt, data) { cb(data); };
      ipcRenderer.on('agent:state', fn);
      return function () { ipcRenderer.removeListener('agent:state', fn); };
    }
  },

  engine: function () { return ipcRenderer.invoke('engine:status'); },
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
