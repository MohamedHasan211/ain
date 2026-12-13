#!/usr/bin/env node
'use strict';
/* build/make-manifest.js — بيكتب app/ui-manifest.json: كل ملف في النسخة اللي
   هتتشحن، بحجمه وبصمته. التحديث الذاتي بيرفض يبدّل أي نسخة مش مطابقة للقايمة،
   فالملف ده هو اللي بيمنع نسخة نصف-منقولة توصل لجهاز محمد.
   الاستخدام: node build/make-manifest.js [--dir app] [--out app/ui-manifest.json] */
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

function arg(name, dflt) {
  const i = process.argv.indexOf('--' + name);
  return i >= 0 && process.argv[i + 1] ? process.argv[i + 1] : dflt;
}

const root = path.resolve(__dirname, '..');
const appDir = path.resolve(arg('dir', path.join(root, 'app')));
const outFile = path.resolve(arg('out', path.join(appDir, 'ui-manifest.json')));
const SKIP_DIRS = { node_modules: 1, '.git': 1 };
const SKIP_FILES = { 'ui-manifest.json': 1 };

function walk(dir, base, files) {
  fs.readdirSync(dir, { withFileTypes: true }).forEach(function (d) {
    const full = path.join(dir, d.name);
    const rel = base ? base + '/' + d.name : d.name;
    if (d.isDirectory()) {
      if (SKIP_DIRS[d.name]) return;
      walk(full, rel, files);
      return;
    }
    if (SKIP_FILES[d.name]) return;
    if (!d.isFile()) return;
    const buf = fs.readFileSync(full);
    files[rel] = { size: buf.length, sha256: crypto.createHash('sha256').update(buf).digest('hex') };
  });
  return files;
}

const pkg = JSON.parse(fs.readFileSync(path.join(appDir, 'package.json'), 'utf8'));
const files = walk(appDir, '', {});
const manifest = { version: String(pkg.version), at: new Date().toISOString(), files: files };
fs.writeFileSync(outFile, JSON.stringify(manifest, null, 1), 'utf8');
const names = Object.keys(files);
console.log('manifest: ' + names.length + ' files, version ' + manifest.version + ' -> ' + outFile);
names.sort().forEach(function (n) { console.log('  ' + n + '  ' + files[n].size + 'B'); });
