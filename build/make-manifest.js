#!/usr/bin/env node
'use strict';
/* build/make-manifest.js — بيكتب app/ui-manifest.json: كل ملف في النسخة اللي
   هتتشحن، بحجمه وبصمته، ومعاه اسم الأصل اللي الملف بيتنشر بيه لوحده.
   التحديث الذاتي بيرفض يبدّل أي نسخة مش مطابقة للقايمة، والقايمة هي نفسها
   اللي بيطلع منها الفرق: الملف اللي بصمته اتغيرت هو اللي بيتنزّل.
   الاستخدام: node build/make-manifest.js [--dir app] [--out app/ui-manifest.json]
                                         [--assets-dir DIR] */
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

function arg(name, dflt) {
  const i = process.argv.indexOf('--' + name);
  return i >= 0 && process.argv[i + 1] ? process.argv[i + 1] : dflt;
}

const SKIP_DIRS = { node_modules: 1, '.git': 1 };
const SKIP_FILES = { 'ui-manifest.json': 1 };

/* اسم الأصل: ثابت من المسار، وفريد، ومفيهوش '/' لأن أسماء ملفات الإصدار
   مسطّحة. البادئة بصمة المسار نفسه، فالاسمين المختلفين ما يتلخبطوش. */
function assetName(rel) {
  const h = crypto.createHash('sha256').update(String(rel)).digest('hex').slice(0, 10);
  const base = String(rel).split('/').pop().replace(/[^A-Za-z0-9._-]/g, '_');
  return 'f-' + h + '-' + base;
}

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
    files[rel] = { size: buf.length, sha256: crypto.createHash('sha256').update(buf).digest('hex'), asset: assetName(rel) };
  });
  return files;
}

function main() {
  const root = path.resolve(__dirname, '..');
  const appDir = path.resolve(arg('dir', path.join(root, 'app')));
  const outFile = path.resolve(arg('out', path.join(appDir, 'ui-manifest.json')));
  const assetsDir = arg('assets-dir', '') ? path.resolve(arg('assets-dir', '')) : '';

  const pkg = JSON.parse(fs.readFileSync(path.join(appDir, 'package.json'), 'utf8'));
  const files = walk(appDir, '', {});
  const manifest = { version: String(pkg.version), at: new Date().toISOString(), files: files };
  fs.writeFileSync(outFile, JSON.stringify(manifest, null, 1), 'utf8');
  const names = Object.keys(files);

  if (assetsDir) {
    fs.rmSync(assetsDir, { recursive: true, force: true });
    fs.mkdirSync(assetsDir, { recursive: true });
    names.forEach(function (n) {
      fs.copyFileSync(path.join(appDir, n.split('/').join(path.sep)), path.join(assetsDir, files[n].asset));
    });
  }

  console.log('manifest: ' + names.length + ' files, version ' + manifest.version + ' -> ' + outFile);
  if (assetsDir) console.log('per-file assets: ' + names.length + ' -> ' + assetsDir);
  names.sort().forEach(function (n) { console.log('  ' + n + '  ' + files[n].size + 'B  ' + files[n].asset); });
}

if (require.main === module) main();

module.exports = { assetName: assetName, walk: walk };
