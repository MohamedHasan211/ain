'use strict';
/* عين — مكان المحرّك (ain.py) بالنسبالي.

   المشكلة اللي الحاجة دي بتحلها: في التطوير ain.py جنب app/، وجوه النسخة
   المتسطّبة مفيش ain.py خالص — النافذة كانت بتدور على resources/ain.py اللي
   مش موجود، فالخانة بتاعت المحرّك كانت بتفشل على جهاز محمد وهو أول واحد يشوفها.

   القاعدة: بنشوف الملف الأول في engine/ جوه التطبيق (النسخة اللي بتتشحن)، وبعده
   ain.py جنب app/ (التطوير). ولو مفيش ولا واحد، بنقول كده بدل ما ننادي مسار
   مستحيل. */

const fs = require('fs');
const path = require('path');

function firstExisting(paths) {
  for (let i = 0; i < paths.length; i++) {
    try { if (fs.statSync(paths[i]).isFile()) return paths[i]; } catch (e) {}
  }
  return null;
}

function resolveEngine(appDir) {
  const here = path.resolve(appDir || __dirname);
  const packaged = firstExisting([path.join(here, 'engine', 'ain.py')]);
  if (packaged) return { script: packaged, dir: path.dirname(packaged), where: 'bundled' };
  const dev = firstExisting([path.join(here, '..', 'ain.py')]);
  if (dev) return { script: dev, dir: path.dirname(dev), where: 'dev-tree' };
  return { script: null, dir: null, where: 'missing' };
}

/* مفسّر بايثون: المضمّن في النسخة الأول، وبعده اللي على الجهاز.
   الفرق مهم: «مفيش بايثون على الجهاز» عيب في النسخة، مش عيب في جهازه. */
function resolveInterpreter(appDir, platform) {
  const here = path.resolve(appDir || __dirname);
  const exe = (platform || process.platform) === 'win32' ? 'python.exe' : 'python3';
  const bundled = firstExisting([path.join(here, 'python', exe)]);
  if (bundled) return { exe: bundled, where: 'bundled' };
  return { exe: null, where: 'system' };
}

module.exports = { resolveEngine: resolveEngine, resolveInterpreter: resolveInterpreter };
