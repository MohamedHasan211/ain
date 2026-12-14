#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""عين: القدرة الناقصة. لما الهدف يحتاج حاجة مفيش أمر بيعملها، بتدوّر وتقرا،
وبتكتب الكود اللي ناقص، وبتشغّله، وبتقول النتيجة. من غير ما تسأل.

الكود اللي بتكتبه بيتحفظ في .ain\\skills\\<الاسم>\\ مع skill.json، وتقدر تشوفه
وتمسحه: ain skills list / show / remove.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime

from ain_core import (
    open_out,HOME, say, say2, human, read_json, write_json, guard_write,
                      secs_word, fact, clip_text, out_lang)

MAX_ATTEMPTS = 3
RESULT_TAG = "AIN_RESULT"
SELF_TAG = "SELF-TEST"
RUN_TIMEOUT = 120


def skills_root():
    return os.path.join(HOME, "skills")


def slugify(text):
    text = (text or "").strip().lower()
    text = re.sub(r"[\s\u064b-\u0652]+", "_", text)
    text = re.sub(r"[^\w\u0600-\u06ff]+", "_", text)
    text = re.sub(r"_+", "_", text).strip("_")
    return text[:40] or "skill"


def word_in(word, text):
    """الوصفة بتتطابق على كلمة كاملة، مش على جزء من كلمة.

    "mb" كانت بتتطابق جوه "number"، فالطلب «count the files ... number» اختار
    وصفة «عدد الملفات الأكبر من حجم» وطلعت نتيجة مش إجابة على اللي اتطلب.
    """
    word = (word or "").strip().lower()
    text = (text or "").lower()
    if not word:
        return False
    pattern = r"(?<![a-z])" + re.escape(word) + r"(?![a-z])"
    return re.search(pattern, text) is not None


TOP_SCOPE_WORDS = ("top level", "top-level", "top only", "top-level only", "only here",
                   "not subfolders", "no subfolders", "without subfolders", "shallow",
                   "surface level", "المستوى الأول", "غير متداخل",
                   "من غير الفولدرات الفرعية", "بدون فولدرات فرعية",
                   "مش الفولدرات الفرعية", "فوق بس")
ALL_SCOPE_WORDS = ("recursive", "recursively", "including subfolders", "include subfolders",
                   "all subfolders", "everything under", "every subfolder", "deep",
                   "بالتداخل", "مع الفولدرات الفرعية", "جوه الفولدرات الفرعية",
                   "كل حاجة جوه", "بشكل متداخل")


def scope_of(need):
    """نطاق السؤال من كلام المستخدم: "top" للمستوى الأول، "all" للكل، None مش واضح."""
    low = (need or "").lower()
    for word in TOP_SCOPE_WORDS:
        if word_in(word, low):
            return "top"
    for word in ALL_SCOPE_WORDS:
        if word_in(word, low):
            return "all"
    return None


def safe_skill_name(name):
    """الاسم لازم يفضل جوه فولدر المهارات: ".." أو مسار كامل مايتقبلش.

    نفس الحماية في build وshow وremove وrun — قبل كده كانت في remove بس.
    """
    if not name:
        return None
    root = os.path.abspath(skills_root())
    folder = os.path.abspath(skill_dir(name))
    if os.path.dirname(folder) != root or os.path.basename(folder) in ("", ".", ".."):
        return None
    return os.path.basename(folder)


def skill_dir(name):
    return os.path.join(skills_root(), name)


def meta_path(name):
    return os.path.join(skill_dir(name), "skill.json")


def code_path(name):
    return os.path.join(skill_dir(name), name + ".py")


def code_line_count(path):
    """عدد سطور كود المهارة، أو None لو الملف مش موجود.

    قبل كده كان open(...).read() من غير إغلاق، وكان بيقع لو الملف اختفى بين
    البناء والطبع.
    """
    try:
        with open(path, encoding="utf-8") as fh:
            return len(fh.read().splitlines())
    except OSError:
        return None


def write_attempt_log(path, rows):
    """attempts.jsonl: كل محاولة مرة واحدة.

    قبل كده كان بيتفتح بالإضافة في كل بناء، فإعادة نفس البناء كانت بتضيف نفس
    السطر تاني. دلوقتي السطر اللي موجود بنفس النص مابيتكتبش تاني، ومحاولات
    البناءات اللي فاتت بتفضل في الملف.
    """
    seen = []
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.rstrip("\n")
                if line and line not in seen:
                    seen.append(line)
    except OSError:
        seen = []
    for row in rows:
        line = json.dumps(row, ensure_ascii=False)
        if line in seen:
            continue
        seen.append(line)
    with open_out(path, "w", encoding="utf-8", newline="\n") as fh:
        for line in seen:
            fh.write(line + "\n")


def load_meta(name):
    return read_json(meta_path(name))


def all_skills():
    root = skills_root()
    out = []
    if not os.path.isdir(root):
        return out
    for name in sorted(os.listdir(root)):
        path = os.path.join(root, name)
        if not os.path.isdir(path):
            continue
        meta = read_json(os.path.join(path, "skill.json")) or {}
        meta.setdefault("name", name)
        meta["path"] = os.path.join(path, name + ".py")
        out.append(meta)
    return out


def find_by_need(need):
    want = slugify(need)
    for meta in all_skills():
        if meta.get("need_slug") == want:
            return meta
    return None


# ------------------------------------------------------------------ الوصفات
# وصفة = قالب كود حقيقي + كلمات بتدل عليها. الوصفة بتتكتب في ملف، وبتتشغّل كعملية
# منفصلة، وبتتحقق من نتيجتها. مش سكربت جوه الأداة.
# ------------------------------------------------------------------ الحساب التاني
# الأرقام اللي الوصفة المفروض تطلعها، محسوبة هنا في الأداة نفسها على نفس المُدخل
# اللي المستخدم إدّاه. ده اللي بيخلي «VERIFIED» معناها إن الرقم اتأكد، مش إن
# السكربت متفق مع نفسه.
def _walk_files(root, top_only=False):
    out = []
    if not os.path.isdir(root):
        return out
    if top_only:
        try:
            names = os.listdir(root)
        except OSError:
            return out
        for name in names:
            full = os.path.join(root, name)
            if os.path.isfile(full):
                out.append(full)
        return out
    for here, _dirs, files in os.walk(root):
        _dirs[:] = [d for d in _dirs if not _is_linked(os.path.join(here, d))]
        for name in files:
            out.append(os.path.join(here, name))
    return out


def _is_linked(path):
    """فولدر رابط: junction أو symlink أو أي reparse point.

    على ويندوز فولدر المستخدم فيه وصلات، وبعضها بيلف على نفسه. os.walk بيمشي
    ورا الـjunction لأنها مش symlink، فالمشي ما بيخلصش وبيتقفل بمهلة بدل نتيجة.
    ain.py عنده نفس القاعدة في الفهرس؛ دي نفسها هنا.
    """
    try:
        st = os.lstat(path)
    except OSError:
        return True
    if getattr(st, "st_file_attributes", 0) & 0x400:   # FILE_ATTRIBUTE_REPARSE_POINT
        return True
    try:
        return os.path.islink(path)
    except OSError:
        return True


def _args_root(args):
    return str(args[0]) if args else os.path.expanduser("~")


def truth_biggest_folders(args, scope=None):
    root = _args_root(args)
    if not os.path.isdir(root):
        return {}
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return {}
    limit = 5
    if len(args) > 1:
        try:
            limit = int(str(args[1]))
        except ValueError:
            limit = 5
    subs = [n for n in names if os.path.isdir(os.path.join(root, n))]
    return {"folders": min(len(subs), limit)}


def truth_count_threshold(args, scope=None):
    root = _args_root(args)
    try:
        threshold = float(str(args[1])) if len(args) > 1 else 1.0
    except ValueError:
        threshold = 1.0
    limit = threshold * 1024 * 1024
    count = 0
    for full in _walk_files(root, top_only=(scope == "top")):
        try:
            if os.path.getsize(full) >= limit:
                count += 1
        except OSError:
            pass
    return {"count": count}


def truth_count_by_ext(args, scope=None):
    root = _args_root(args)
    return {"files": len(_walk_files(root, top_only=(scope == "top")))}


def truth_text_stats(args, scope=None):
    path = str(args[0]) if args else ""
    if not path or not os.path.isfile(path):
        return {}
    try:
        size = os.path.getsize(path)
    except OSError:
        return {}
    # أكبر من الحد اللي السكربت بيقراه: الرقم هيكون عن جزء من الملف، ومش
    # هنسميه متحقق.
    if size > 4000000:
        return {}
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError:
        return {}
    data = raw.decode("utf-8", "replace")
    return {"lines": data.count("\n") + 1, "words": len(data.split()),
            "chars": len(data)}


RECIPES = [
    {
        "name": "biggest_folders",
        "does": ("أكبر الفولدرات جوه فولدر، وبكام ميجا كل واحد",
                 "the biggest folders inside a folder, with their size"),
        "truth": truth_biggest_folders,
        "words": ["اكبر فولدر", "أكبر فولدر", "اكبر مجلد", "أكبر مجلد", "فولدرات",
                  "المجلدات", "folders", "biggest folder", "بتاكل مساحة", "بياكل مساحة"],
        "needs_arg": "فولدر",
        "code": '''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""أكبر الفولدرات جوه فولدر إنت بتسميه، وبكام ميجا كل واحد."""
import json, os, sys
_EN = (os.environ.get("AIN_SKILL_LANG") or "").lower().startswith("en")
_TOP = (os.environ.get("AIN_SKILL_SCOPE") or "").lower() == "top"


def _say(ar, en):
    print(en if _EN else ar)

root = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~")
limit = int(sys.argv[2]) if len(sys.argv) > 2 else 5
safe = len(sys.argv) > 3 and sys.argv[3] == "safe"


def _linked(path):
    """وصلة: مش بنمشي وراها. على ويندوز وصلات فولدر المستخدم بيلفّوا على نفسهم."""
    try:
        st = os.lstat(path)
    except OSError:
        return True
    if getattr(st, "st_file_attributes", 0) & 0x400:
        return True
    try:
        return os.path.islink(path)
    except OSError:
        return True


def tree_size(path):
    total = 0
    if safe:
        try:
            for name in os.listdir(path):
                full = os.path.join(path, name)
                if os.path.isfile(full):
                    try:
                        total += os.path.getsize(full)
                    except OSError:
                        pass
        except OSError:
            pass
        return total
    for here, dirs, files in os.walk(path):
        dirs[:] = [d for d in dirs if not _linked(os.path.join(here, d))]
        for name in files:
            try:
                total += os.path.getsize(os.path.join(here, name))
            except OSError:
                pass
    return total


try:
    names = os.listdir(root)
except OSError as exc:
    print("%s " % "AIN_RESULT" + json.dumps({"ok": False, "error": str(exc), "root": root},
                                            ensure_ascii=False))
    sys.exit(1)

rows = []
for name in names:
    full = os.path.join(root, name)
    if os.path.isdir(full):
        rows.append([name, tree_size(full)])
rows.sort(key=lambda row: -row[1])
rows = rows[:limit]
for name, size in rows:
    _say("%9.1f ميجا  %s" % (size / 1048576.0, name),
         "%9.1f MB  %s" % (size / 1048576.0, name))
print("SELF-TEST: folders=%d" % len(rows))
print("AIN_RESULT " + json.dumps({"ok": True, "root": root, "folders": len(rows),
                                  "top": [[n, s] for n, s in rows[:3]]}, ensure_ascii=False))
''',
    },
    {
        "name": "count_threshold",
        "does": ("عدد الملفات الأكبر من حجم معيّن، وبتاخد الحجم والفولدر",
                 "how many files are bigger than a given size, and it takes the size and the folder"),
        "scope_aware": True,
        "truth": truth_count_threshold,
        "words": ["larger than", "bigger than", "اكبر من", "أكبر من", "اكبر من كام", "size",
                  "mb", "ميجا"],
        "needs_arg": "فولدر",
        "code": '''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""عدد الملفات اللي حجمها أكبر من حد معيّن (بالميجا) جوه فولدر."""
import json, os, sys
_EN = (os.environ.get("AIN_SKILL_LANG") or "").lower().startswith("en")
_TOP = (os.environ.get("AIN_SKILL_SCOPE") or "").lower() == "top"


def _say(ar, en):
    print(en if _EN else ar)

root = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~")
try:
    threshold = float(sys.argv[2]) if len(sys.argv) > 2 else 1.0
except ValueError:
    threshold = 1.0
limit_bytes = threshold * 1024 * 1024

if not os.path.isdir(root):
    print("AIN_RESULT " + json.dumps({"ok": False, "error": "not a folder: %s" % root},
                                     ensure_ascii=False))
    sys.exit(1)

def _linked(path):
    """وصلة: مش بنمشي وراها. على ويندوز وصلات فولدر المستخدم بيلفّوا على نفسهم."""
    try:
        st = os.lstat(path)
    except OSError:
        return True
    if getattr(st, "st_file_attributes", 0) & 0x400:
        return True
    try:
        return os.path.islink(path)
    except OSError:
        return True

count = 0
total = 0
biggest = 0
if _TOP:
    try:
        walk = [(root, [], [n for n in os.listdir(root)
                            if os.path.isfile(os.path.join(root, n))])]
    except OSError:
        walk = []
else:
    walk = os.walk(root)
for here, dirs, files in walk:
    dirs[:] = [d for d in dirs if not _linked(os.path.join(here, d))]
    for name in files:
        full = os.path.join(here, name)
        try:
            size = os.path.getsize(full)
        except OSError:
            continue
        total += 1
        if size >= limit_bytes:
            count += 1
            biggest = max(biggest, size)
_say("%d ملف أكبر من %.1f ميجا (من %d ملف)." % (count, threshold, total),
     "%d files larger than %.1f MB (out of %d files)." % (count, threshold, total))
print("SELF-TEST: count=%d" % count)
print("AIN_RESULT " + json.dumps({"ok": True, "root": root, "count": count,
                                  "files": total, "threshold_mb": threshold,
                                  "biggest_mb": round(biggest / 1048576.0, 1)},
                                 ensure_ascii=False))
''',
    },
    {
        "name": "count_by_ext",
        "does": ("عدد الملفات لكل امتداد في فولدر، والعدد الكلي",
                 "how many files of each extension are in a folder, and the total"),
        "scope_aware": True,
        "truth": truth_count_by_ext,
        "words": ["انواع الملفات", "أنواع الملفات", "نوع الملفات", "امتداد", "امتدادات",
                  "extension", "ext", "عدد الملفات", "count files", "كام ملف"],
        "needs_arg": "فولدر",
        "code": '''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""عدد الملفات وحجمها لكل امتداد جوه فولدر."""
import collections, json, os, sys
_EN = (os.environ.get("AIN_SKILL_LANG") or "").lower().startswith("en")
_TOP = (os.environ.get("AIN_SKILL_SCOPE") or "").lower() == "top"


def _say(ar, en):
    print(en if _EN else ar)

root = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~")
limit = int(sys.argv[2]) if len(sys.argv) > 2 else 8
safe = len(sys.argv) > 3 and sys.argv[3] == "safe"

def _linked(path):
    """وصلة: مش بنمشي وراها. على ويندوز وصلات فولدر المستخدم بيلفّوا على نفسهم."""
    try:
        st = os.lstat(path)
    except OSError:
        return True
    if getattr(st, "st_file_attributes", 0) & 0x400:
        return True
    try:
        return os.path.islink(path)
    except OSError:
        return True

counts = collections.Counter()
sizes = collections.Counter()
total = 0
if not os.path.isdir(root):
    print("AIN_RESULT " + json.dumps({"ok": False, "error": "مش فولدر: %s" % root},
                                     ensure_ascii=False))
    sys.exit(1)
walk = [(root, [], sorted(os.listdir(root)))] if (safe or _TOP) else os.walk(root)
for here, dirs, files in walk:
    dirs[:] = [d for d in dirs if not _linked(os.path.join(here, d))]
    for name in files:
        ext = os.path.splitext(name)[1].lower() or "(بدون امتداد)"
        counts[ext] += 1
        total += 1
        try:
            sizes[ext] += os.path.getsize(os.path.join(here, name))
        except OSError:
            pass
top = counts.most_common(limit)
_say("%d ملف في الفولدر." % total, "%d files in the folder." % total)
for ext, count in top:
    _say("%-16s %6d ملف   %9.1f ميجا" % (ext, count, sizes[ext] / 1048576.0),
         "%-16s %6d files  %9.1f MB" % (ext, count, sizes[ext] / 1048576.0))
print("SELF-TEST: files=%d" % total)
print("AIN_RESULT " + json.dumps({"ok": True, "root": root, "files": total,
                                  "extensions": len(counts),
                                  "top": [[e, c] for e, c in top[:3]]}, ensure_ascii=False))
''',
    },
    {
        "name": "text_stats",
        "does": ("عدد السطور والكلمات والحروف في ملف نصي",
                 "lines, words and characters in a text file"),
        "truth": truth_text_stats,
        "words": ["كلمات", "سطور", "حروف", "words", "lines", "chars", "احصاء نص",
                  "إحصاء نص", "احصائيات نص"],
        "needs_arg": "ملف",
        "code": '''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""عدد السطور والكلمات والحروف في ملف نصي."""
import json, os, sys
_EN = (os.environ.get("AIN_SKILL_LANG") or "").lower().startswith("en")
_TOP = (os.environ.get("AIN_SKILL_SCOPE") or "").lower() == "top"


def _say(ar, en):
    print(en if _EN else ar)

path = sys.argv[1] if len(sys.argv) > 1 else ""
safe = len(sys.argv) > 3 and sys.argv[3] == "safe"
if not path or not os.path.isfile(path):
    print("AIN_RESULT " + json.dumps({"ok": False, "error": "مفيش ملف في المسار: %s" % path},
                                     ensure_ascii=False))
    sys.exit(1)
try:
    size = os.path.getsize(path)
except OSError:
    size = 0
cap = 200000 if safe else 4000000
with open(path, "rb") as fh:
    raw = fh.read(cap)
partial = size > len(raw)
data = raw.decode("utf-8", "replace")
lines = data.count("\\n") + 1
words = len(data.split())
_say("سطور: %d، كلمات: %d، حروف: %d" % (lines, words, len(data)),
     "lines: %d, words: %d, chars: %d" % (lines, words, len(data)))
if partial:
    _say("(الملف أكبر من %d بايت، فالأرقام دي عن أول %d بايت بس — مش عن الملف كله)"
         % (cap, len(raw)),
         "(the file is bigger than %d bytes, so these numbers cover the first %d bytes only, "
         "not the whole file)" % (cap, len(raw)))
print("SELF-TEST: words=%d" % words)
print("AIN_RESULT " + json.dumps({"ok": True, "path": path, "lines": lines,
                                  "words": words, "chars": len(data),
                                  "partial": partial, "read_bytes": len(raw),
                                  "file_bytes": size}, ensure_ascii=False))
''',
    },
]


# ------------------------------------------------------------------ مطابقة الطلب
# الوصفات كانت بتتطابق على جُمل ثابتة، فالسؤال الطبيعي اللي معناه واضح
# («كام ملف في الفولدر ده؟» / «إيه اللي واخد مساحة؟») كان بيعدّي للكاتب من غير
# وصفة، فيرد «محتاج الموديل» على سؤال الأداة عارفة تجاوبه. المطابقة بقت على
# معاني: كلمات الطلب بتتنسّق الأول (حروف صغيرة، من غير تشكيل، همزات موحّدة،
# «ال» و«و» من أول الكلمة، والجمع الإنجليزي مفرد)، وبعدين بتتقارن بمعاني
# الوصفة، مش بجملة الوصفة.
CONCEPTS = {
    "file": ("file", "ملف", "ملفات", "مستند", "مستندات"),
    "folder": ("folder", "directory", "dir", "مجلد", "مجلدات", "فولدر", "فولدرات"),
    "count": ("count", "number", "total", "عد", "عدد", "كام", "كم"),
    "extension": ("extension", "ext", "type", "امتداد", "امتدادات", "نوع", "انواع"),
    "size": ("size", "big", "bigger", "biggest", "large", "larger", "largest", "huge",
             "mb", "gb", "kb", "حجم", "احجام", "كبير", "اكبر"),
    "space": ("space", "storage", "disk", "مساحه", "مساحات", "واخد", "بياخد", "بتاخد",
              "باكل", "بتاكل", "بياكل", "مستهلك", "ثقيل"),
    "text": ("word", "line", "char", "character", "كلمه", "كلمات", "سطر", "سطور",
             "حرف", "حروف"),
}
# جُمل بمعنى واحد: «how many» هي «عد»، و«taking up space» هي «واخد مساحة»،
# و«this folder» هي «الفولدر اللي إحنا فيه».
PHRASES = {
    "count": ("how many", "how much", "قد ايه"),
    "compare": ("larger than", "bigger than", "more than", "greater than", "over",
                "اكبر من", "اكتر من", "اكثر من", "فوق من"),
    "space": ("taking up space", "taking space", "واخد مساحه", "واخده مساحه"),
    "here": ("this folder", "this directory", "current folder", "current directory",
             "my folder", "my directory", "الفولدر ده", "المجلد ده", "الفولدر الحالي",
             "المجلد الحالي", "فولدرى", "فولدری", "مجلدى", "المجلد بتاعي", "هنا"),
}
AR_PREFIXES = ("وال", "بال", "كال", "فال", "ال", "و", "ب", "ل", "ف")


def _plain(text):
    """تنسيق الكلام: حروف صغيرة، من غير تشكيل، والهمزات والألف موحّدة."""
    low = (text or "").lower()
    low = re.sub(r"[\u064b-\u0652\u0640]", "", low)
    low = re.sub(r"[أإآ]", "ا", low)
    low = low.replace("ة", "ه").replace("ى", "ي")
    low = re.sub(r"[^\w\u0600-\u06ff]+", " ", low)
    return re.sub(r"\s+", " ", low).strip()


def _stem(token):
    """جمع إنجليزي بسيط: files -> file، types -> type، directories -> directory."""
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 4 and token.endswith("es"):
        short = token[:-2]
        # boxes/watch يخسروا es، لكن files/types بيخسروا s بس
        if short.endswith(("s", "x", "z", "ch", "sh")):
            return short
        return token[:-1]
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def _unprefix(token):
    """«الفولدر» و«وفولدر» و«بالفولدر» كلهم «فولدر»."""
    for prefix in AR_PREFIXES:
        if token.startswith(prefix) and len(token) - len(prefix) >= 2:
            return token[len(prefix):]
    return token


def _tokens(text):
    """كلمات الطلب بعد التنسيق: كل كلمة زي ما هي، ومن غير «ال»/«و» من أولها،
    والإنجليزي كمان مفرد."""
    plain = _plain(text).split()
    forms = []
    for token in plain:
        forms.append(token)
        bare = _unprefix(token)
        if bare != token:
            forms.append(bare)
        if re.match(r"^[a-z0-9.]+$", token):
            stemmed = _stem(token)
            if stemmed != token:
                forms.append(stemmed)
    return plain, forms


def concepts_in(need):
    """المعاني اللي في الطلب: ملف، فولدر، عدد، امتداد، حجم، مساحة، نص، مقارنة."""
    plain, forms = _tokens(need)
    known = set(forms)
    found = set()
    for name, words in CONCEPTS.items():
        for word in words:
            if _plain(word) in known:
                found.add(name)
                break
    for name, phrases in PHRASES.items():
        for phrase in phrases:
            want = _plain(phrase).split()
            if not want:
                continue
            for start in range(len(plain) - len(want) + 1):
                window = plain[start:start + len(want)]
                if window == want or [_unprefix(word) for word in window] == want:
                    found.add(name)
                    break
            if name in found:
                break
    return found


# الوصفة بتتقاس بحاجة واحدة: قد إيه من المعاني اللي هي محتاجاها موجودة في الطلب.
# قبل كده كانت أرقام مزوّقة بإيد (٦ و٤ و٥ و٣) لكل حالة، والرقم ماكانش معناه
# حاجة تقدر تشوفها: ليه ٦ وليه ٤؟ التغطية نسبة: المشترك على اللي الوصفة محتاجاه.
# والأرضية نص: أقل من نص معاني الوصفة معناه إن الطلب مش طالبها، مش إنها قريبة.
COVERAGE_FLOOR = 0.5
# وكل وصفة بتقول المعاني اللي مش بتخدمها. «عدّ أكبر الفولدرات» فيه «عدّ»،
# ووصفة أكبر الفولدرات بتعرض الأحجام مش بتعدّ حاجة — فبلاش نختارها ونقول
# للمستخدم بعدين إنها محتاجة فولدر. المعنى ده مش وزن، ده الفرق بين سؤالين.
RECIPE_CONFLICTS = {
    "biggest_folders": ("count",),
    "count_by_ext": ("compare",),
    "count_threshold": (),
    "text_stats": (),
}


def recipe_coverage(need):
    """تغطية كل وصفة: المعاني المشتركة، واللي الوصفة محتاجاه، والنسبة.

    «الفولدر اللي إحنا فيه» بمعنى فولدر: الطلب اللي بيقول «هنا» بيتكلم عن
    فولدر، فالوصفة اللي محتاجة فولدر بيخدمها.
    """
    found = concepts_in(need)
    if "here" in found:
        found.add("folder")
    out = {}
    for recipe in RECIPES:
        wants = RECIPE_NEEDS.get(recipe["name"], ())
        if not wants:
            continue
        shared = [concept for concept in wants if concept in found]
        out[recipe["name"]] = {
            "shared": shared,
            "needed": len(wants),
            "coverage": round(len(shared) / float(len(wants)), 4),
        }
    return out


def recipe_scores(need):
    """نسبة التغطية لكل وصفة. الاسم القديم، والقيمة بقت نسبة مش رقم مزوّق."""
    return {name: got["coverage"] for name, got in recipe_coverage(need).items()}


def hand_assigned_scores(need):
    """الأرقام اللي كانت بتقرر قبل التغطية (٦ و٤ و٥ و٣).

    مش بتقرر حاجة. موجودة عشان المرصد يقدر يقول الرقم اللي كان قبل واللي بقى
    على نفس الطلب، بدل ما التغيير يبان كأنه مكانش فيه رقم قبله.
    """
    found = concepts_in(need)
    number = request_number(need)
    scores = {}
    if "text" in found:
        scores["text_stats"] = 6
    if "file" in found and "compare" not in found:
        if "extension" in found:
            scores["count_by_ext"] = 6
        elif "count" in found:
            scores["count_by_ext"] = 4
    if "file" in found and ("compare" in found or ("size" in found and number is not None)):
        scores["count_threshold"] = 5 if "compare" in found else 3
    if "folder" in found and ("space" in found or "size" in found) and "count" not in found:
        scores["biggest_folders"] = 5
    return scores


def record_recipe_choice(need, chosen, coverage, runner_up, runner_coverage, margin):
    """المرصد: الوصفة اللي اختارت، وتغطيتها، واللي بعدها والفرق، والرقم القديم."""
    try:
        import ain_obs
        before = hand_assigned_scores(need)
        ain_obs.record(
            "recipe.pick", str(need)[:80],
            {"name": "recipe.coverage", "value": coverage, "unit": "shared meanings / needed",
             "inputs": {"recipe": chosen or "", "runner_up": runner_up or "",
                        "runner_up_coverage": runner_coverage, "margin": margin,
                        "floor": COVERAGE_FLOOR,
                        "before_hand_scores": before,
                        "before_hand_choice": (max(before, key=lambda n: before[n]) if before else "")}},
            "" if chosen else "no recipe reached the coverage floor")
    except Exception:
        return None


def pick_recipe(need):
    """الوصفة اللي بتخدم الطلب، من معناه مش من جملته."""
    coverage = recipe_coverage(need)
    if not coverage:
        return None
    order = [recipe["name"] for recipe in RECIPES]
    found = concepts_in(need)
    if "here" in found:
        found.add("folder")
    allowed = {name: got for name, got in coverage.items()
               if not any(concept in found for concept in RECIPE_CONFLICTS.get(name, ()))}
    ranked = sorted(allowed.items(), key=lambda kv: (-kv[1]["coverage"], order.index(kv[0])))
    if not ranked:
        record_recipe_choice(need, "", 0.0, "", None, None)
        return None
    best, got = ranked[0]
    runner_up, runner_coverage = (ranked[1][0], ranked[1][1]["coverage"]) if len(ranked) > 1 else ("", None)
    if got["coverage"] < COVERAGE_FLOOR:
        record_recipe_choice(need, "", got["coverage"], runner_up, runner_coverage, None)
        return None
    margin = got["coverage"] - runner_coverage if runner_coverage is not None else got["coverage"]
    record_recipe_choice(need, best, got["coverage"], runner_up, runner_coverage, round(margin, 4))
    for recipe in RECIPES:
        if recipe["name"] == best:
            return recipe
    return None


# ------------------------------------------------------------------ الكاتب
RECIPE_NEEDS = {
    "biggest_folders": ("folder", "space", "size"),
    "count_threshold": ("file", "compare", "size"),
    "count_by_ext": ("file", "count", "extension"),
    "text_stats": ("text",),
}


def closest_recipe(need):
    """أقرب وصفة للطلب: نفس مقياس التغطية، وأرضيته.

    «rename every photo in this folder» فيه فولدر، وتغطيته لأكبر وصفة أقل من
    الأرضية — وده مش قريب، فالأمانة إننا نقول مفيش.
    """
    coverage = recipe_coverage(need)
    if not coverage:
        return None
    order = [recipe["name"] for recipe in RECIPES]
    ranked = sorted(coverage.items(), key=lambda kv: (-kv[1]["coverage"], order.index(kv[0])))
    best, got = ranked[0]
    if got["coverage"] < COVERAGE_FLOOR:
        return None
    for recipe in RECIPES:
        if recipe["name"] == best:
            return recipe
    return None


def brain_ready():
    """الموديل المحلي متسطّب وجاهز؟ بنسأل من غير ما نرمي."""
    try:
        import ain_brain
        return bool(ain_brain.is_installed())
    except Exception:
        return False


def explain_no_recipe(need, quiet=False):
    """«مفيش وصفة» بتتقال كإجابة، مش كعطل في الموديل.

    الرد بيقول أقرب حاجة عندنا ومحتاجة إيه، أو بيقول صريح إن الطلب بره كل
    الوصفات، وبيعرض اللي الأداة بتعمله. الموديل مش بيتذكر هنا خالص: ده
    مشكلة عندنا، ومش إجابة عن سؤاله.
    """
    close = closest_recipe(need)
    if not quiet:
        say2("  مفيش وصفة عندي بتعمل الطلب ده زي ما هو مكتوب.",
             "  I have no recipe that does this request as written.")
        if close:
            say2("  أقرب حاجة عندي: %s." % close["does"][0],
                 "  the closest thing I have: %s." % close["does"][1])
            say2("  ومحتاجة إن الطلب يقول %s. قولها كده: ain skills build \"%s\" --args <%s>"
                 % (close.get("needs_arg") or "المُدخل", need,
                    close.get("needs_arg") or "المُدخل"),
                 "  and it needs the request to name a %s. Say it like this: ain skills build "
                 "\"%s\" --args <%s>"
                 % (close.get("needs_arg") or "input", need,
                    close.get("needs_arg") or "input"))
        else:
            say2("  والطلب ده بره كل الوصفات اللي عندي، مش نسخة من حاجة قريبة منها.",
                 "  and this request is outside every recipe I have, not a variant of a near one.")
        say2("  اللي بعمله من غير كود: %s."
             % " | ".join(recipe["does"][0] for recipe in RECIPES),
             "  what I do without writing code: %s."
             % " | ".join(recipe["does"][1] for recipe in RECIPES))
    return close


def write_template(recipe, variant=None):
    code = recipe["code"]
    if variant == "safe":
        code = code.replace('safe = len(sys.argv) > 3 and sys.argv[3] == "safe"', "safe = True")
    return code


def write_brain(need, passages, error=None, attempt=1):
    """بيخلّي الموديل المحلي يكتب السكربت. بيرمي لو الموديل مش متسطّب."""
    import ain_brain
    if not ain_brain.is_installed():
        raise RuntimeError("الموديل المحلي مش متسطّب (ain brain setup)")
    data = ain_brain.info()
    binary = (data or {}).get("runner_path")
    model_file = (data or {}).get("model_path")
    if not binary or not model_file or not os.path.isfile(model_file):
        raise RuntimeError("model files are missing - run: ain brain setup")
    prompt = (
        "You write one complete Python 3 script.\n\n"
        "TASK: " + need + "\n\n"
        "CHECKLIST (do every line, in this order):\n"
        "1. Every import you use is on the first lines (sys, os, json, re - import what you use).\n"
        "2. Standard library only. Inputs come from sys.argv in the order the task names them.\n"
        "3. The script never writes, moves or deletes a file.\n"
        "4. It prints ONE line starting with SELF-TEST: the exact value it computed, "
        "written as key=value (for example SELF-TEST: count=7).\n"
        "5. It then prints ONE last line: " + RESULT_TAG +
        " followed by json that contains ok true and the same key and value as the self-test.\n"
        "6. On failure it prints " + RESULT_TAG +
        " followed by json with ok false and an error string, and exits 1.\n"
        "7. Output one line starting with PLAN: saying which files or values it will look at and "
        "which condition decides the answer, then one ```python block, then nothing else.\n"
        "8. Do not copy any example: there is none. Solve the task above.\n"
    )
    if error:
        prompt += ("\n\nYour previous attempt failed with this exact error, fix that cause:\n%s"
                   % error[:800])
    got = ain_brain.generate(prompt, max_tokens=420, ctx=1536,
                             system="You write short, correct Python 3 scripts. "
                                    "Output only the script, no explanation.")
    if isinstance(got, dict):
        if got.get("error"):
            raise RuntimeError(str(got["error"])[:200])
        got = got.get("text") or ""
    return extract_code(got)


def extract_code(text):
    if not text:
        raise RuntimeError("الموديل رجّع كلام فاضي")
    block = re.search(r"```(?:python)?\s*(.+?)```", text, re.S)
    code = block.group(1) if block else text
    if "import" not in code:
        raise RuntimeError("اللي رجّع الموديل مش كود بايثون")
    return code.strip() + "\n"


# ------------------------------------------------------------------ التشغيل والتحقق
def request_number(need):
    """أول رقم في الطلب اللي جنبه وحدة (ميجا/كيلو/جيجا/mb/kb/gb)، أو None."""
    text = (need or "").lower()
    match = re.search(r"(\d+(?:\.\d+)?)\s*(?:mb|kb|gb|ميجا|كيلو|جيجا|byte|بايت)", text)
    if match:
        return match.group(1)
    return None


RISKY_CALLS = ("os.remove", "os.unlink", "os.rmdir", "shutil.rmtree", "os.rename",
                "os.replace", "subprocess.", "os.system", "shutil.move", "os.chmod",
                "os.popen", "os.truncate")

# الحاجات اللي مش بنشغّل كود فيها أبدًا: مسح، أوامر نظام، شبكة، صلاحيات.
# نفس القايمة بتتطبّق على المسار التلقائي وعلى التشغيل بالاسم.
BLOCKED_ACTIONS = ("shutil.rmtree", "os.remove", "os.unlink", "os.rmdir",
                   "os.system", "os.popen", "subprocess", "network", "os.chmod",
                   "os.rename", "os.replace", "shutil.move", "os.truncate")


def code_actions(script):
    """إيه اللي الكود المتولّد بيعمله فعلاً: كتابة، مسح، تشغيل أوامر، شبكة."""
    try:
        with open(script, encoding="utf-8") as fh:
            src = fh.read()
    except OSError:
        return []
    found = []
    for call in RISKY_CALLS:
        if call in src:
            found.append(call.rstrip("."))
    if re.search(r"open\([^)]*['\"][wa]", src):
        found.append("open(..., 'w')")
    if re.search(r"urllib|requests|socket", src):
        found.append("network")
    return found


def parse_self_test(out):
    """سطر SELF-TEST اللي الوصفة بتطلبه: key=value (وأكتر من واحد بفاصلة).

    بيرجع (dict، السطر زي ما هو). قبل كده السطر ده كان بيتطلب في الوصفة
    وبيتجاهل في التحقق، فأي رقم مكتوب فيه كان بيعدي.
    """
    for line in (out or "").splitlines():
        text = line.strip()
        if not text.upper().startswith(SELF_TAG):
            continue
        body = text[len(SELF_TAG):].lstrip(": ").strip()
        pairs = {}
        for part in body.split(","):
            if "=" not in part:
                continue
            key, value = part.split("=", 1)
            key = key.strip()
            if key:
                pairs[key] = value.strip()
        return pairs, text
    return {}, ""


def same_value(a, b):
    """مقارنة قيمة السطر بقيمة النتيجة: 7 و"7" و7.0 زي بعض."""
    if a == b:
        return True
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return False


# حارس التشغيل اللي بيتحط جنب السكربت. الفحص النصي مش حبس، والحارس ده بيبدأ
# مع العملية نفسها قبل أول سطر من السكربت: بيمنع الكتابة فوق ملف موجود، والمسح،
# والنقل، وتغيير الصلاحيات، وتشغيل أي عملية تانية، برّه فولدر شغل السكربت.
WRITE_GUARD = '''# ain runtime guard: this starts before the skill's first line.
# A skill may create files and work inside its own scratch folder. It may not
# replace or append to an existing file, delete anything, move anything in or
# out, change permissions, or start another process, when that touches a path
# outside the scratch folder.
import builtins
import io
import os

_real_open = builtins.open
_SCRATCH = os.path.realpath(os.getcwd())


def _inside(path):
    try:
        full = os.path.realpath(os.fsdecode(os.fspath(path)))
    except (TypeError, ValueError):
        return False
    return full == _SCRATCH or full.startswith(_SCRATCH + os.sep)


def _check(path, mode):
    if not isinstance(path, (str, bytes, os.PathLike)):
        return
    mode = mode or "r"
    # "x" بينشئ ملف جديد أو يفشل لو موجود، فمش خطر. "w" و"+" و"a" بيغيّروا ملف موجود.
    if "x" in mode or not ("w" in mode or "+" in mode or "a" in mode):
        return
    if _inside(path):
        return
    try:
        exists = os.path.exists(path)
    except OSError:
        return
    if exists:
        raise PermissionError(
            "عين: مش بكتب فوق ملف موجود / ain: will not replace an existing file: %s" % path)


def _guarded_open(file, mode="r", *a, **k):
    _check(file, mode)
    return _real_open(file, mode, *a, **k)


builtins.open = _guarded_open
io.open = _guarded_open


class _GuardedFileIO(io.FileIO):
    # io.FileIO بيفتح ملف من غير open، وكان بيتخطى قاعدة «مش بكتب فوق ملف موجود».
    def __init__(self, file, mode="r", *a, **k):
        _check(file, mode)
        super().__init__(file, mode, *a, **k)


io.FileIO = _GuardedFileIO


# os.fdopen بيكتب على واصف مفتوح، ومفيش مسار أقدر أتحقق منه على ويندوز.
# على لينكس بنقرا المسار من /proc؛ ولو مقدرناش نثبت إنه جوه الفولدر،
# بنرفض الفتح للكتابة.
_real_fdopen = os.fdopen


def _guarded_fdopen(fd, mode="r", *a, **k):
    mode = mode or "r"
    if any(ch in mode for ch in "wa+"):
        # نفس البحث اللي fchmod/fchown بيستخدموه: الواصف اللي المهارة فتحته
        # بنفسها معروف من غير /proc، وده اللي بيخلي tempfile يشتغل على ويندوز.
        path = _fd_path(fd)
        if path is None or not _inside(path):
            raise PermissionError(
                "عين: مش بفتح واصف ملف للكتابة من غير مسار أعرفه / "
                "ain: will not open a file descriptor for writing without a path it can check: %r"
                % (path,))
    return _real_fdopen(fd, mode, *a, **k)


os.fdopen = _guarded_fdopen


def _fd_path(fd):
    """مسار الواصف: اللي فتحناه بنفسنا معروف، والباقي من /proc لو موجود.

    ويندوز ماعندهوش /proc، فالمهارة اللي بتفتح ملف بنفسها (tempfile مثلًا)
    بتفضل شغالة هناك، والواصفات اللي جاية من برّه بايثون بترفض.
    """
    try:
        known = _FD_PATHS.get(int(fd))
    except (TypeError, ValueError):
        known = None
    if known:
        return known
    try:
        return os.readlink("/proc/self/fd/%d" % fd)
    except (OSError, TypeError, ValueError):
        return None


def _guard_fd(what, real):
    def _wrapped(fd, *a, **k):
        path = _fd_path(fd)
        if path is None or not _inside(path):
            raise PermissionError(
                "عين: مش بغيّر حاجة برّه فولدر شغلها من غير مسار أعرفه / "
                "ain: a skill may not %s without a path it can check: %s" % (what, fd))
        return real(fd, *a, **k)
    return _wrapped


# نفس قاعدة utime/chown، بس على واصف مفتوح للقراية: المسار مش في الإيد.
for _name in ("fchmod", "fchown", "futimes", "futimens"):
    _real = getattr(os, _name, None)
    if _real is not None:
        setattr(os, _name, _guard_fd("change metadata with os." + _name, _real))


def _refuse(what):
    def _blocked(*a, **k):
        raise PermissionError(
            "عين: المهارة دي مش بتعمل كده / ain: a skill may not %s" % what)
    return _blocked


def _guard_path(what, real):
    def _wrapped(*a, **k):
        target = a[0] if a else k.get("path", ".")
        if _inside(target):
            return real(*a, **k)
        raise PermissionError(
            "عين: المهارة دي مش بتمسح أو بتنقل حاجة برّه فولدر شغلها / "
            "ain: a skill may not %s outside its own scratch folder: %s" % (what, target))
    return _wrapped


def _guard_move(what, real):
    def _wrapped(src, dst, *a, **k):
        if not _inside(src):
            raise PermissionError(
                "عين: المهارة دي مش بتمسح أو بتنقل حاجة برّه فولدر شغلها / "
                "ain: a skill may not %s outside its own scratch folder: %s" % (what, src))
        if not _inside(dst):
            raise PermissionError(
                "عين: المهارة دي مش بتنقل حاجة لبرّه فولدر شغلها / "
                "ain: a skill may not %s to a path outside its own scratch folder: %s"
                % (what, dst))
        return real(src, dst, *a, **k)
    return _wrapped


# os.open بيفتح الملف من غير open، وكان بيتخطى قاعدة «مش بكتب فوق ملف موجود».
_real_os_open = os.open
_WRITE_BITS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND


_FD_PATHS = {}


def _guarded_os_open(path, flags, *a, **k):
    if flags & _WRITE_BITS:
        _check(path, "w")
    fd = _real_os_open(path, flags, *a, **k)
    try:
        # بنسجّل المسار محوّل لمساره الحقيقي: ويندوز بيرجّع أسماء 8.3
        # (C:\\Users\\RUNNER~1\\...) و«الفولدر اللي أنا فيه» بيتكتب بالاسم الطويل،
        # فمقارنة نصّين من الشكلين بتفشل من غير سبب.
        _FD_PATHS[int(fd)] = os.path.realpath(os.fsdecode(os.fspath(path)))
    except (TypeError, ValueError):
        pass
    return fd


os.open = _guarded_os_open
_real_os_close = os.close


def _guarded_os_close(fd):
    try:
        _FD_PATHS.pop(int(fd), None)
    except (TypeError, ValueError):
        pass
    return _real_os_close(fd)


os.close = _guarded_os_close

def _guard_link(what, real):
    def _wrapped(src, dst, *a, **k):
        for path in (src, dst):
            if not _inside(path):
                raise PermissionError(
                    "عين: المهارة دي مش بتربط ملف برّه فولدر شغلها / "
                    "ain: a skill may not %s that touches a path outside its own scratch "
                    "folder: %s" % (what, path))
        return real(src, dst, *a, **k)
    return _wrapped


for _name in ("link", "symlink"):
    _real = getattr(os, _name, None)
    if _real is not None:
        setattr(os, _name, _guard_link("create a " + _name, _real))

for _name in ("utime", "chown", "lchown", "chflags"):
    _real = getattr(os, _name, None)
    if _real is not None:
        setattr(os, _name, _guard_path("change metadata with os." + _name, _real))

for _name in ("remove", "unlink", "rmdir", "removedirs", "chmod", "truncate", "mkfifo"):
    _real = getattr(os, _name, None)
    if _real is not None:
        setattr(os, _name, _guard_path("delete, move or change " + _name, _real))

for _name in ("rename", "replace"):
    _real = getattr(os, _name, None)
    if _real is not None:
        setattr(os, _name, _guard_move("move with os." + _name, _real))

# كل طرق تشغيل عملية تانية من جوه بايثون. asyncio بيروح على subprocess.Popen،
# فهو مغطى باللي تحت.
for _name in ("system", "popen", "execv", "execve", "execl", "execle", "execlp",
              "execlpe", "execvp", "execvpe", "spawnv", "spawnve", "spawnl",
              "spawnle", "spawnvp", "spawnvpe", "posix_spawn", "posix_spawnp",
              "fork", "forkpty", "startfile"):
    if hasattr(os, _name):
        setattr(os, _name, _refuse("run commands"))

try:
    import subprocess
    subprocess.Popen = _refuse("run commands")
except ImportError:
    pass

# مدخل خاص في C بيشتغل من غير subprocess.Popen.
try:
    import _posixsubprocess
    _posixsubprocess.fork_exec = _refuse("run commands")
except ImportError:
    pass

try:
    import shutil
    shutil.rmtree = _guard_path("delete a folder tree", shutil.rmtree)
    shutil.move = _guard_move("move a file or folder", shutil.move)
except ImportError:
    pass
'''


def run_script(path, args, timeout=RUN_TIMEOUT, extra_env=None):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env.setdefault("PYTHONUTF8", "1")
    # الوصفة بتطبع بلغة الواجهة، مش بالعربي على طول.
    env.setdefault("AIN_SKILL_LANG", out_lang() or "ar")
    if extra_env:
        env.update(extra_env)
    cmd = [sys.executable, path] + [str(a) for a in args]
    # فولدر شغل مؤقت: الكود المتولّد بيشتغل من جوه فولدر فاضي، مش من فولدر بيانات عين.
    work = tempfile.mkdtemp(prefix="ain_run_")
    # الحارس بيتحمّل مع بداية العملية (sitecustomize) قبل أول سطر من السكربت.
    guard = os.path.join(work, "_guard")
    os.makedirs(guard, exist_ok=True)
    with open(os.path.join(guard, "sitecustomize.py"), "w", encoding="utf-8") as fh:
        fh.write(WRITE_GUARD)
    env["PYTHONPATH"] = guard + ((os.pathsep + env["PYTHONPATH"]) if env.get("PYTHONPATH") else "")
    t0 = time.time()
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, env=env, cwd=work)
    except subprocess.TimeoutExpired:
        return {"code": 124, "out": "", "err": "خد وقت أطول من %d ثانية" % timeout,
                "seconds": time.time() - t0, "result": None}
    out = proc.stdout or ""
    err = proc.stderr or ""
    result = None
    for line in out.splitlines():
        if line.startswith(RESULT_TAG):
            try:
                result = json.loads(line[len(RESULT_TAG):].strip())
            except Exception:
                result = {"ok": False, "error": "سطر النتيجة مش JSON مفهوم"}
    shutil.rmtree(work, ignore_errors=True)
    self_test, self_line = parse_self_test(out)
    return {"code": proc.returncode, "out": out.strip(), "err": err.strip()[-800:],
            "seconds": time.time() - t0, "result": result,
            "self_test": self_test, "self_test_line": self_line}


FIXTURES = []


def fixture(kind, words, build, key):
    FIXTURES.append({"kind": kind, "words": words, "build": build, "key": key})


def _fx_count_threshold(tmp):
    """نسختين بأرقام مختلفة: سكربت بيرجّع رقم ثابت بيفشل في التانية."""
    import os
    made = []
    for tag, over, under, want in (("a", 1, 1, 1), ("b", 2, 2, 2)):
        folder = os.path.join(tmp, "countfix_" + tag)
        os.makedirs(folder, exist_ok=True)
        for i in range(over):
            with open(os.path.join(folder, "over%d.bin" % i), "wb") as fh:
                fh.write(b"x" * (11 * 1024 * 1024))
        for i in range(under):
            with open(os.path.join(folder, "under%d.bin" % i), "wb") as fh:
                fh.write(b"y" * 100)
        made.append(([folder], {"count": want}))
    return made


def _fx_sum_list(tmp):
    import os
    made = []
    for tag, numbers, want in (("a", [1, 2, 3, 4, 5], 15), ("b", [7, 8, 9], 24)):
        path = os.path.join(tmp, "numbers_%s.txt" % tag)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(str(n) for n in numbers) + "\n")
        made.append(([path], {"sum": want}))
    return made


fixture("count_threshold", ["larger than", "bigger than", "اكبر من", "أكبر من", "size", "mb", "ميجا"],
        _fx_count_threshold, "count")
fixture("sum_list", ["sum", "total", "مجموع", "اجمع"], _fx_sum_list, "sum")


def fixture_scores(need):
    """كل عيّنة وعدد الكلمات اللي بتشغّلها من الطلب، وكام كلمة عندها."""
    low = (need or "").lower()
    out = []
    for item in FIXTURES:
        matched = [word for word in item["words"] if word_in(word, low)]
        out.append({"kind": item["kind"], "matched": len(matched),
                    "triggers": len(item["words"]), "words": matched, "item": item})
    return out


def record_fixture_choice(need, chosen, matched, runner_up, runner_matches, detail=""):
    """المرصد: العيّنة اللي اختارت، وعدد اللي شغّلها، واللي بعدها، والفرق."""
    try:
        import ain_obs
        ain_obs.record(
            "fixture.pick", str(need)[:80],
            {"name": "fixture.triggers_matched", "value": matched, "unit": "trigger words matched",
             "inputs": {"fixture": chosen or "", "runner_up": runner_up or "",
                        "runner_up_matches": runner_matches,
                        "margin": (matched - runner_matches) if runner_matches is not None else None,
                        "before_rule": "the first equal score won"}},
            detail)
    except Exception:
        return None


def pick_fixture(need):
    """العيّنة اللي بتقيس الطلب: أكتر كلمات مشغّلة، ولو اتعادلوا مفيش اختيار.

    قبل كده أول واحدة بتتعادل كانت بتاخدها. عيّنتين متعادلتين معناه إن الطلب
    ينفع الاتنين، والاختيار بينهم تخمين — والتخمين هنا معناه إن الرقم اللي
    بيتأكد عليه السكربت ممكن يكون رقم حاجة تانية.
    """
    scored = sorted(fixture_scores(need), key=lambda got: -got["matched"])
    if not scored or scored[0]["matched"] <= 0:
        record_fixture_choice(need, "", 0, "", None, "nothing in the request matches a fixture")
        return None
    best = scored[0]
    tie = [got for got in scored[1:] if got["matched"] == best["matched"]]
    runner = scored[1] if len(scored) > 1 else None
    if tie:
        record_fixture_choice(need, "", best["matched"], tie[0]["kind"], tie[0]["matched"],
                              "two fixtures fit the request equally: %s and %s"
                              % (best["kind"], tie[0]["kind"]))
        return None
    record_fixture_choice(need, best["kind"], best["matched"],
                          runner["kind"] if runner else "", runner["matched"] if runner else None)
    return best["item"]


def check_fixture(script, shape):
    """يشغّل السكربت على عيّنة بنيناها بنفسنا ويقارن الرقم بالمتوقع.

    بيرجع (صح؟, التفاصيل). ده اللي بيفرق بين «اشتغل» و«الرقم صح».
    """
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        made = shape["build"](tmp)
        variants = made if (made and isinstance(made[0], tuple)) else [made]
        seen = []
        for args, expected in variants:
            run = run_script(script, args, timeout=120)
            result = run.get("result") or {}
            if not result.get("ok"):
                return False, "the script failed on my own test folder: %s" % (
                    result.get("error") or run.get("err", "")[-120:] or "no result")
            for key, want in expected.items():
                value = result.get(key)
                if value is None:
                    # مفيش بدايل: المفتاح اللي العيّنة بتقيسه هو اللي لازم يطلع،
                    # وإلا أي رقم في أي مفتاح كان بيعدّي.
                    return False, "the script did not report %r (got keys: %s)" % (
                        key, ", ".join(sorted(result.keys())) or "none")
                if value != want:
                    return False, "wrong number: %s=%r, expected %r" % (key, value, want)
                seen.append("%s=%s" % (key, value))
        return True, "checked on %d of my own folders: %s" % (len(variants), ", ".join(seen))


def example_root(home=None):
    """فولدر مثال محدود لما المسار اللي طلبه مش موجود.

    ما بنجرّبش فولدر المستخدم كله: ده بيقرا بروفايل كامل (ومرات بيمشي على
    وصلات) مقابل إجابة عن سؤال تاني. بنجرّب أول فولدر معروف وصغير، وبنسأل
    المستوى الأول بس. بيرجع (المسار، الاسم بلغتين).
    """
    base = home or os.path.expanduser("~")
    for name, ar in (("Documents", "المستندات"), ("Desktop", "سطح المكتب"), ("Downloads", "التنزيلات")):
        cand = os.path.join(base, name)
        if os.path.isdir(cand):
            return cand, (ar, "your " + name)
    return base, ("فولدر المستخدم", "your home folder")


def check_on_your_input(recipe, args, run, scope=None):
    """قارن أرقام السكربت بحساب الأداة نفسه على نفس المُدخل.

    بيرجع ("match" | "mismatch" | "unknown"، التفاصيل).
    """
    truth = (recipe or {}).get("truth")
    if truth is None:
        return "unknown", ""
    try:
        want = truth(list(args or []), scope)
    except Exception:
        return "unknown", ""
    result = run.get("result") or {}
    if not want or not result:
        return "unknown", ""
    if all(k in result and same_value(result[k], v) for k, v in want.items()):
        return "match", ", ".join("%s=%s" % (k, v) for k, v in want.items())
    return "mismatch", ", ".join("%s=%s" % (k, v) for k, v in want.items())


def verify(run, require_self_test=False):
    """التحقق: نتيجة سليمة، كود صفر، وسطر SELF-TEST مطابق للنتيجة.

    السطر ده الوصفة بتطلبه من الكاتب، وكان بيتجاهل في التحقق: أي رقم فيه كان
    بيعدي من غير ما يتقارن بحاجة. دلوقتي بيتقارن مفتاح بمفتاح مع النتيجة.
    """
    if run.get("result") is None:
        return False, "مفيش سطر نتيجة (%s) في المخرجات" % RESULT_TAG
    if not run["result"].get("ok"):
        return False, "السكربت قال إنه فشل: %s" % (run["result"].get("error") or "من غير سبب")
    if run.get("code") != 0:
        return False, "الكود خلص بكود %s" % run.get("code")
    self_test = run.get("self_test") or {}
    if require_self_test and not self_test:
        return False, ("مفيش سطر %s في المخرجات، فمش قادر أتأكد إن الرقم اللي طلعه هو اللي بيقوله"
                       % SELF_TAG)
    for key, value in self_test.items():
        if key not in run["result"]:
            return False, ("سطر %s قال %s=%s، والنتيجة مش فيها المفتاح ده (المفاتيح: %s)"
                           % (SELF_TAG, key, value, ", ".join(sorted(run["result"].keys())) or "مفيش"))
        if not same_value(value, run["result"][key]):
            return False, ("سطر %s والنتيجة مش متفقين: %s=%s في السطر، %r في النتيجة"
                           % (SELF_TAG, key, value, run["result"][key]))
    return True, ""


# ------------------------------------------------------------------ البحث والقراءة
def gather(need, max_pages=3):
    """بيدوّر في الذاكرة، ولو ملقاش بيروح يقرا من مصدر لو الإدمان فيه رابط."""
    found = []
    try:
        import ain_mem
        docs = ain_mem.load_index()
        passages = ain_mem.retrieve_question(need, docs, limit=3)
        for item in passages:
            entry = item[0] if isinstance(item, (tuple, list)) else item
            source = entry.get("source") if isinstance(entry, dict) else None
            text = ""
            if isinstance(entry, dict):
                text = ain_mem.read_doc_text(entry) or ""
            if text:
                found.append({"source": source or "?", "text": text[:4000]})
    except Exception:
        pass
    url = None
    match = re.search(r"https?://[^\s،,]+", need or "")
    if match:
        url = match.group(0)
    if url and not found:
        try:
            import ain_fetch
            got = None
            why = ""
            try:
                got = ain_fetch.fetch_http(url)
            except Exception as exc:
                why = "HTTP عادي: %s" % exc
                ok, _ = ain_fetch.browser_available()
                if ok:
                    try:
                        got = ain_fetch.fetch_browser(url, os.path.join(HOME, "chrome"))
                        why += "، وبعدين المتصفح جابها"
                    except Exception as exc2:
                        why += "، والمتصفح كمان: %s" % exc2
            if got:
                title, text, _links = ain_mem.extract_page(got["data"], got["charset"])
                cut = bool(got.get("truncated"))
                if cut:
                    say2("  الصفحة أكبر من %s، فقريت أول جزء منها بس: %s"
                         % (human(got.get("limit") or 0), url),
                         "  the page is bigger than %s, so I read only the first part of it: %s"
                         % (human(got.get("limit") or 0), url))
                found.append({"source": url, "text": text[:4000], "title": title,
                              "truncated": cut})
                try:
                    ain_mem.save_doc("page", url, title, text, extra={"host": ain_mem.host_of(url)})
                except Exception:
                    pass
        except Exception as exc:
            found.append({"source": url, "text": "", "error": str(exc)[:200]})
    return found[:max_pages]


# ------------------------------------------------------------------ البناء
def build(need, args=None, name=None, attempts=MAX_ATTEMPTS, writer="auto",
          timeout=RUN_TIMEOUT, quiet=False):
    """الخطوة الكاملة: يدوّر ويقرا، يكتب، يشغّل، ويتحقق. بيرجع dict فيه كل حاجة."""
    slug = name or slugify(need)
    safe = safe_skill_name(slug)
    if safe is None:
        raise SystemExit("اسم غلط: «%s». المهارات جوّه %s بس." % (slug, skills_root()))
    slug = safe
    folder = skill_dir(slug)
    script = code_path(slug)
    run_args = list(args or [])
    asked_number = request_number(need)
    param_note = ""
    if asked_number is not None and not any(str(asked_number) in str(a) for a in run_args):
        # الطلب فيه رقم (مثلاً "أكبر من 10 ميجا") والسكربت ماخدهوش:
        # بنمرّره، ونقول إننا مرّرناه، بدل ما نعلّمها VERIFIED على رقم افتراضي.
        run_args.append(str(asked_number))
        param_note = "passed %s from your request" % asked_number
    started = time.time()
    record = {"need": need, "need_slug": slugify(need), "name": slug, "args": run_args,
              "created": datetime.now().isoformat(timespec="seconds"),
              "attempts": [], "sources": [], "status": "building", "writer": None}
    if not quiet:
        say("عين: محتاجة حاجة مش موجودة كأمر — هبنيها.")
        say("  الطلب: %s" % need)

    shape = pick_fixture(need)
    recipe = pick_recipe(need)
    # نطاق السؤال: المستوى الأول ولا كل حاجة تحت الفولدر. كلام المستخدم هو اللي
    # بيحدد، ومفيش قبول للاتنين.
    scope = scope_of(need)
    if writer == "auto":
        writer = "template" if recipe else "brain"
    record["writer"] = writer
    if writer == "brain" and not recipe and not brain_ready():
        # مفيش وصفة ومفيش كاتب: بنقول اللي نقدر نعمله، ومابنبدأش بمحاولة كاتب
        # هتفشل تلات مرات وتقول «الموديل مش متسطّب» على سؤال مش عن الموديل.
        close = explain_no_recipe(need, quiet=quiet)
        record["status"] = "no_recipe"
        record["closest"] = close["name"] if close else None
        return record

    sources = gather(need)
    record["sources"] = [{"source": s.get("source"), "chars": len(s.get("text") or "")}
                         for s in sources]
    if not quiet:
        if sources:
            say("  [بحث] لقيت %d مصدر في الذاكرة/الويب: %s"
                % (len(sources), "، ".join(str(s.get("source"))[:40] for s in sources)))
        else:
            say("  [بحث] مفيش مصدر في الذاكرة عن الحاجة دي، فهكتب من اللي أعرفه.")

    os.makedirs(folder, exist_ok=True)
    guard_write(folder)

    # مُدخل الوصفة: لو الطلب ماسمّاش فولدر، مش هنعدّ فولدر من عندنا ونسجّل الرقم
    # على إنه إجابة عن اللي إنت طلبته. «الفولدر ده» يعني الفولدر اللي عين شغالة
    # فيه، وبنقول ده؛ ولو الطلب مش بيقول «ده» ولا «هنا»، بنقول الوصفة محتاجة
    # إيه بدل ما نعدّ حاجة تانية في السكوت.
    input_default = None
    if writer == "template" and recipe and recipe.get("needs_arg") and not run_args:
        if recipe.get("needs_arg") == "فولدر" and "here" in concepts_in(need):
            input_default = os.getcwd()
            run_args = [input_default]
            record["args"] = run_args
            record["input_defaulted"] = input_default
            if not quiet:
                say2("  الطلب ماسمّاش فولدر، فحسبت الفولدر اللي عين شغالة فيه: %s" % input_default,
                     "  the request did not name a folder, so I used the folder ain is running "
                     "in: %s" % input_default)
        else:
            record["status"] = "needs_input"
            record["recipe"] = recipe["name"]
            record["needs_arg"] = recipe.get("needs_arg")
            if not quiet:
                say2("  الوصفة اللي بتعمل الطلب ده محتاجة %s، والطلب ماسمّاش واحد."
                     % recipe.get("needs_arg"),
                     "  the recipe that does this needs a %s, and the request did not name one."
                     % recipe.get("needs_arg"))
                say2("  قولها كده: ain skills build \"%s\" --args <%s>"
                     % (need, recipe.get("needs_arg")),
                     "  say it like this: ain skills build \"%s\" --args <%s>"
                     % (need, recipe.get("needs_arg")))
            return record

    if not quiet:
        say("  هدوّر الأول في اللي اتعلمته، وبعدين أكتب الكود وأشغّله.")
        say("")

    prev_error = None
    last_run = None
    ok = False
    # لو المُدخل اللي المستخدم إدّاه مش موجود، بنجرّب فولدر المستخدم كمثال —
    # بس بقول ده قبل ما أبدأ، ومش بسمّي النتيجة إنها عن اللي هو طلبه.
    asked_input = str(run_args[0]) if run_args else None
    swapped = None
    if writer == "template" and asked_input and not os.path.exists(asked_input):
        example, example_names = example_root()
        swapped = (asked_input, example)
        run_args = [example]
        # مثال محدود: المستوى الأول بس، والتحقق بيحسب بنفس النطاق، وإلا الرقمين
        # ما يتفقوش والسكربت يترفض لسبب مش حقيقي.
        scope = "top"
        if not quiet:
            say2("  المسار اللي إدّيته مش موجود: %s" % asked_input,
                 "  the path you gave is not there: %s" % asked_input)
            say2("  هجرّب %s كمثال (%s)، والمستوى الأول بس — مش هلف على الفولدر كله."
                 % (example_names[0], example),
                 "  I will use %s as an example (%s), and only its top level — I will not walk the whole folder."
                 % (example_names[1], example))
    for attempt in range(1, attempts + 1):
        changed = None
        code = None
        if writer == "template":
            if not recipe:
                break
            if attempt == 1:
                code = write_template(recipe)
                changed = "أول محاولة: الوصفة زي ما هي"
            elif attempt == 2:
                # المحاولة التانية بتغيّر حاجة واحدة في الكود، مش المُدخل:
                # المُدخل بتاع المستخدم مايتغيّرش في السكوت.
                code = write_template(recipe, variant="safe")
                changed = "غيّرت الطريقة: نفس الكود بنسخة أبسط (من غير مشي في الفولدرات الفرعية)"
            else:
                code = write_template(recipe, variant="safe")
                changed = "غيّرت حاجة واحدة: بسّطت الكود (من غير مشي في الفولدرات الفرعية)"
        else:
            try:
                code = write_brain(need, [s.get("text") or "" for s in sources],
                                   error=prev_error, attempt=attempt)
                changed = ("أول محاولة: كتبت من الموديل المحلي" if attempt == 1
                           else "غيّرت حاجة واحدة: رجّعت للموديل الخطأ اللي حصل وطلبت تصليحه بالظبط")
            except Exception as exc:
                record["attempts"].append({"n": attempt, "changed": "الكاتب فشل",
                                           "error": str(exc)[:300], "ok": False})
                prev_error = str(exc)
                if not quiet:
                    say("  [محاولة %d] الكاتب فشل: %s" % (attempt, exc))
                continue

        if code is None:
            if not os.path.isfile(script):
                record["attempts"].append({"n": attempt, "changed": changed, "ok": False,
                                           "error": "مفيش كود اتكتب"})
                continue
            reused = True
        else:
            reused = False
            with open_out(script, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(code)

        if not quiet:
            say("  [محاولة %d] %s" % (attempt, changed))
            if reused:
                say("    نفس الكود اللي كتبته قبل كده، شغّلته بمُدخل مختلف: %s"
                    % ("، ".join(str(a) for a in run_args) or "من غير مُدخلات"))
            else:
                say("    كتبت %s سطر في %s" % (len(code.splitlines()), script))

        actions = code_actions(script)
        if actions and not quiet:
            say2("  الكود ده بيعمل: %s. بيشتغل بصلاحياتك انت." % "، ".join(actions),
                 "  this code does: %s. It runs with your own permissions." % ", ".join(actions))
        blocked = [a for a in actions if a in BLOCKED_ACTIONS]
        if blocked:
            # مش بنقدر نحبس الكود (نفس المستخدم، نفس الملفات، نفس الشبكة)،
            # فالقرار: مانشغّلوش. ده منع فعلي، مش تحذير.
            why = ("refused to run: the code does %s, and I cannot limit what it can touch"
                   % ", ".join(blocked))
            if not quiet:
                say2("  الكود ده بيمسح أو بيشغّل أوامر أو بيوصل للشبكة، فمش هشغّله.",
                     "  this code deletes, runs commands or uses the network, so I will not run it.")
            record["attempts"].append({"n": attempt, "changed": changed, "ok": False,
                                       "verification": None, "code": None, "seconds": 0,
                                       "result": None, "error": why, "stderr": ""})
            prev_error = why
            continue
        if code is not None and writer != "template":
            # كود اتكتب من الموديل: مفيش تنفيذ تلقائي. فلتر الكلمات مش حبس،
            # فإحنا مانشغّلوش لوحدنا؛ بنسجله وبنقول لمحمد يشغّله هو لو عايز.
            if not quiet:
                say2("  الكود اتكتب واتحفظ، ومش هيتشغّل. أنا مش بقول إنه آمن يتشغّل.",
                     "  the code is written and saved, and it will not run. I am not saying it is safe to run.")
            record["attempts"].append({"n": attempt, "changed": changed, "ok": False,
                                       "verification": "not run", "code": None, "seconds": 0,
                                       "result": None,
                                       "error": "written by the model; not run automatically",
                                       "stderr": ""})
            prev_error = "written by the model; not run automatically"
            record["status"] = "written"
            break
        run = run_script(script, run_args, timeout=timeout,
                         extra_env={"AIN_SKILL_SCOPE": scope or "all"})
        last_run = run
        passed, why = verify(run, require_self_test=True)
        verification = None
        if passed:
            # الرقم بيتأكد لما الأداة تحسبه بنفسها على نفس المُدخل اللي المستخدم
            # إدّاه. عيّنة من عند الأداة بتقول إن السكربت متفق مع نفسه، مش إنه
            # بيرد على اللي اتطلب.
            destructive = any(a in actions for a in ("shutil.rmtree", "os.remove", "os.unlink",
                                                     "os.rmdir", "os.system", "subprocess"))
            values = run.get("result") or {}
            state, detail = check_on_your_input(recipe, run_args, run, scope)
            if destructive:
                verification = "unverified"
                record["verification_detail"] = ("it deletes or runs commands, so the number "
                                                 "is not called verified")
            elif values.get("partial"):
                verification = "partial"
                record["verification_detail"] = (
                    "read %s of %s bytes" % (values.get("read_bytes"), values.get("file_bytes")))
            elif state == "match":
                verification = "verified"
                record["verification_detail"] = detail
            elif state == "mismatch":
                passed = False
                verification = "wrong"
                why = ("my own count on the same input says %s, and the script said %s"
                       % (detail, json.dumps({k: v for k, v in (run.get("result") or {}).items()
                                              if k != "ok"}, ensure_ascii=False)))
            else:
                checked, fdetail = (False, "")
                if shape:
                    checked, fdetail = check_fixture(script, shape)
                if shape and not checked:
                    passed = False
                    verification = "wrong"
                    why = fdetail
                elif run.get("self_test"):
                    verification = "self_check_only"
                    record["verification_detail"] = (
                        "the script agreed with itself"
                        + (" and with a sample I built" if checked else "")
                        + "; nothing checked that it answers what you asked")
                else:
                    verification = "unverified"
        attempt_rec = {"n": attempt, "changed": changed, "ok": passed,
                       "verification": verification,
                       "code": run["code"], "seconds": round(run["seconds"], 2),
                       "self_test": run.get("self_test") or None,
                       "result": run.get("result"), "error": None if passed else why,
                       "stderr": (run.get("err") or "")[-300:]}
        record["attempts"].append(attempt_rec)
        if not quiet:
            if passed:
                values = {k: v for k, v in (run["result"] or {}).items() if k != "ok"}
                shown, cut = clip_text(json.dumps(values, ensure_ascii=False), 300)
                say("    اشتغل. النتيجة: %s" % shown)
                if cut:
                    say2("      (النتيجة أطول من كده: اللي فوق أول ٣٠٠ حرف؛ الكاملة بتتطبع في آخر الأمر ومحفوظة في attempts.jsonl)",
                         "      (the result is longer than that: above is the first 300 characters; the full one is printed at the end of this run and saved in attempts.jsonl)")
            else:
                say("    فشل: %s" % why)
                if run.get("err"):
                    say("    stderr: %s" % run["err"].splitlines()[-1][:200])
        if passed:
            ok = True
            break
        prev_error = why + ("\n" + (run.get("err") or "") if run.get("err") else "")

    if ok and (recipe or {}).get("scope_aware") and scope is None:
        # الطلب ماقالش إذا كان شامل الفولدرات الفرعية، فالقراءة اللي استخدمناها
        # بتتقال بدل ما تتخفي.
        record["scope_note"] = ("nothing in your request says whether subfolders count, so "
                                "I counted everything under the folder")
    if record.get("status") != "written":
        # مهارة كتبها الموديل ومتشغّلتش: «فشلت» غلط، لأن الكود اتحفظ وموجود.
        # الحالة لازم تقول الحقيقة اللي المستخدم محتاجها: اتكتبت، ومتشغّلتش.
        record["status"] = "ok" if ok else "gave_up"
    # الحكم اللي اتوصلنا له في آخر محاولة هو اللي بيتسجل: «اتحقق على عيّنة»
    # حاجة، و«سطر SELF-TEST متفق مع نتيجته» حاجة تانية، ومش نفس الحكم.
    if ok and verification:
        record["verification"] = verification
    else:
        record["verification"] = None
    record["self_test"] = bool((last_run or {}).get("self_test"))
    if swapped:
        # النتيجة عن فولدر تاني: بتتسجّل كده، فمش بتتقري كإجابة عن طلبه.
        record["input_swapped"] = {"asked": swapped[0], "used": swapped[1], "scope": scope or "all"}
        if not quiet:
            say2("  ملاحظة: النتيجة اللي فوق عن %s، لأن %s مش موجود. مش إجابة عن اللي إنت طلبته."
                 % (swapped[1], swapped[0]),
                 "  note: the result above is about %s, because %s is not there. It is not an answer about what you asked for."
                 % (swapped[1], swapped[0]))
    record["updated"] = datetime.now().isoformat(timespec="seconds")
    record["took"] = round(time.time() - started, 2)
    record["last"] = None if not last_run else {
        "code": last_run["code"], "result": last_run.get("result"),
        "out": last_run["out"][-1500:], "seconds": round(last_run["seconds"], 2)}
    write_json(meta_path(slug), record)
    write_attempt_log(os.path.join(folder, "attempts.jsonl"),
                      [dict(attempt_rec, need=need, at=record["updated"])
                       for attempt_rec in record["attempts"]])
    return record


def run_skill(name, args, timeout=RUN_TIMEOUT):
    """بيشغّل مهارة بالاسم. بيرجع (النتيجة أو None، رسالة عربي، رسالة إنجليزي).

    نفس المنع اللي المسار التلقائي بيعمله بيتطبّق هنا كمان: الكود اللي بيمسح أو
    بيشغّل أوامر أو بيوصل للشبكة مايتشغّلش لمجرد إن حد طلبه بالاسم. إحنا مش
    قادرين نحبس الكود، فالقرار رفض، وبنسمّي الحاجة اللي اترفضت.
    """
    meta = load_meta(name)
    if not meta:
        return None, "مفيش مهارة بالاسم ده", "there is no skill with that name"
    script = code_path(name)
    if not os.path.isfile(script):
        return None, "الملف مش موجود: %s" % script, "the file is not there: %s" % script
    blocked = [a for a in code_actions(script) if a in BLOCKED_ACTIONS]
    if blocked:
        return None, (
            "مش هشغّلها: الكود بتاعها بيعمل %s، وأنا مش قادر أحدّد هي تلمس إيه. "
            "الكود زي ما هو في %s" % ("، ".join(blocked), script)), (
            "I will not run it: its code does %s, and I cannot limit what it can touch. "
            "The code is unchanged in %s" % (", ".join(blocked), script))
    return run_script(script, args, timeout=timeout), "", ""


# ------------------------------------------------------------------ الأوامر
def cmd_skills(args):
    action = getattr(args, "action", None)
    if action == "list":
        metas = all_skills()
        if not metas:
            say("مفيش مهارات لسه. لو الهدف احتاج حاجة مش موجودة، اعملها بـ: ain skills build \"الحاجة\"")
            say("المكان اللي بتتحفظ فيه: %s" % skills_root())
            return 0
        fact("skills", len(metas))
        say("مهارات عين (%d) في %s" % (len(metas), skills_root()))
        for meta in metas:
            state = {"ok": "شغالة", "gave_up": "فشلت", "building": "بتتبني",
                     "written": "اتكتبت ومش متشغّلة"}.get(
                meta.get("status"), meta.get("status") or "؟")
            last = meta.get("last") or {}
            tail = ""
            if last.get("result"):
                shown, cut = clip_text(json.dumps(last["result"], ensure_ascii=False), 80)
                tail = " — آخر نتيجة: %s%s" % (shown, "…" if cut else "")
            check_tag = {"verified": " [verified]", "self_check_only": " [self-check only]"}.get(
                meta.get("verification"), "")
            tail += check_tag
            say("  %-28s %-8s محاولات: %d  %s%s"
                % (meta.get("name"), state, len(meta.get("attempts") or []),
                   meta.get("created", "")[:16], tail))
        say("")
        say("تشوف كود واحدة: ain skills show <الاسم> | تمسحها: ain skills remove <الاسم>")
        return 0
    if action == "show":
        name = safe_skill_name(args.name)
        if name is None:
            say("اسم غلط: «%s». المهارات جوّه %s بس." % (args.name, skills_root()))
            return 2
        meta = load_meta(name)
        if not meta:
            say("مفيش مهارة اسمها «%s». شوف القايمة: ain skills list" % name)
            return 2
        script = code_path(name)
        say("المهارة: %s" % name)
        say("  الطلب: %s" % meta.get("need"))
        say("  الحالة: %s" % meta.get("status"))
        say("  الكاتب: %s" % meta.get("writer"))
        if (meta.get("writer") or "template") != "template" and not meta.get("last"):
            # كود الموديل ماتشغّلش: الحالة لازم تقول ده، ومانقولش إنه آمن.
            say2("  الكود ده كتبه الموديل، ومانزلش يتشغّل. أنا مش بقول إنه آمن.",
                 "  the model wrote this code and it was not run. I am not saying it is safe.")
        checks = {
            "verified": "اتحقق على عيّنة أنا عملتها",
            "self_check_only": "سطر SELF-TEST متفق مع نتيجته بس (مش تحقق)",
            "unverified": "اشتغل، والرقم مش متحقق منه",
        }
        say("  التحقق: %s" % checks.get(meta.get("verification"), "؟"))
        say("  اتعملت: %s، آخر تحديث: %s، خدت %s ثانية"
            % (meta.get("created"), meta.get("updated"), meta.get("took")))
        say("  المصادر: %s" % ("، ".join(str(s.get("source")) for s in meta.get("sources") or [])
                              or "مفيش"))
        say("  الملف: %s (%s)" % (script, human(os.path.getsize(script)) if os.path.isfile(script) else "مش موجود"))
        say("")
        say("المحاولات:")
        for attempt in meta.get("attempts") or []:
            say("  %d) %s" % (attempt.get("n"), attempt.get("changed")))
            say("     النتيجة: %s" % ("نجحت" if attempt.get("ok") else
                                     "فشلت — %s" % (attempt.get("error") or "")))
        if os.path.isfile(script):
            say("")
            say("الكود:")
            with open(script, encoding="utf-8") as fh:
                for line in fh.read().splitlines():
                    say("  " + line)
        return 0
    if action == "remove":
        name = safe_skill_name(args.name) or args.name
        folder = os.path.abspath(skill_dir(name))
        if safe_skill_name(args.name) is None:
            say("اسم غلط: «%s». المهارات جوّه %s بس، ومفيش اسم بيطلع بره الفولدر ده." % (name, skills_root()))
            return 2
        if not os.path.isdir(folder):
            say("مفيش مهارة اسمها «%s»." % name)
            return 2
        size = sum(os.path.getsize(os.path.join(folder, f))
                   for f in os.listdir(folder) if os.path.isfile(os.path.join(folder, f)))
        guard_write(folder)
        shutil.rmtree(folder)
        say("اتمسحت: %s (%s)" % (folder, human(size)))
        say("عين مش هتستخدمها تاني. لو حبيت، تقدر تمسح فولدر %s بإيدك كمان." % skills_root())
        return 0
    if action == "build":
        record = build(args.need, args=getattr(args, "args", None) or [],
                       name=getattr(args, "name", None),
                       attempts=getattr(args, "attempts", MAX_ATTEMPTS),
                       writer=getattr(args, "writer", "auto"),
                       timeout=getattr(args, "timeout", RUN_TIMEOUT))
        say("")
        if record["status"] == "ok":
            last = record["last"] or {}
            values = {k: v for k, v in (last.get("result") or {}).items() if k != "ok"}
            shown, cut = clip_text(json.dumps(values, ensure_ascii=False), 300)
            detail = record.get("verification_detail", "")
            verdict = record.get("verification")
            if verdict == "verified":
                say("VERIFIED: %s" % shown)
                say2("  الرقم ده طابق حساب عملته أنا بنفسي على نفس المُدخل اللي إنت إدّيته: %s" % detail,
                     "  that number matched my own computation on the same input you gave: %s" % detail)
            elif verdict == "partial":
                say("PARTIAL: %s" % shown)
                say2("  الملف أكبر من الحد اللي بقراه، فالأرقام دي عن جزء منه بس (%s). "
                     "مش رقم عن الملف كله، ومش متحقق." % detail,
                     "  the file is bigger than the cap I read, so these numbers cover only part "
                     "of it (%s). Not a number about the whole file, and not verified." % detail)
            elif verdict == "self_check_only":
                say("SELF-CHECK ONLY: %s" % shown)
                say2("  ده معناه إن السكربت متفق مع نفسه (%s) — مش معناه إنه بيرد على اللي إنت طلبته. "
                     "مفيش حاجة هنا بتتأكد إن السكربت بيعمل اللي اتطلب، فأنا مش بقول إن الرقم صح."
                     % detail,
                     "  that means the script agrees with itself (%s). It does not mean it answers what "
                     "you asked: nothing here checks that the script does what you asked, so I am not "
                     "saying the number is right." % detail)
            else:
                say("UNVERIFIED: %s" % shown)
                say2("  اشتغل وطلع نتيجة، ومفيش حاجة بتأكد الرقم.",
                     "  it ran and printed a result, and nothing checks the number.")
            if record.get("scope_note"):
                say2("  مفيش حاجة في طلبك بتقول إذا كان شامل الفولدرات الفرعية، فحسبت كل حاجة جوه الفولدر.",
                     "  nothing in your request says whether subfolders count, so I counted "
                     "everything under the folder.")
            if cut:
                say2("  (اللي فوق أول ٣٠٠ حرف من القيم؛ النتيجة الكاملة محفوظة في skill.json)",
                     "  (above is the first 300 characters of the values; the full result is saved in skill.json)")
            if last.get("out"):
                rows = [line for line in last["out"].splitlines()
                        if not line.startswith(RESULT_TAG)
                        and not line.upper().startswith(SELF_TAG)]
                for line in rows[:12]:
                    say("  " + line)
                if len(rows) > 12:
                    say2("  (فاضل %d سطر من المخرجات مش معروضين هنا؛ الكل في attempts.jsonl)"
                         % (len(rows) - 12),
                         "  (%d more output lines are not shown here; all of them are in attempts.jsonl)"
                         % (len(rows) - 12))
            say("")
            code_file = code_path(record["name"])
            code_lines = code_line_count(code_file)
            say("الكود اللي كتبته: %s (%s)"
                % (code_file, "%s سطر" % code_lines if code_lines is not None
                   else "الملف مش موجود دلوقتي"))
            say("شغّلها تاني: ain skills run %s -- <المدخلات>" % record["name"])
            say("تشوفها: ain skills show %s | تمسحها: ain skills remove %s"
                % (record["name"], record["name"]))
            return 0
        if record["status"] == "no_recipe":
            say2("مفيش مهارة اتبنت.", "nothing was built.")
            if record.get("closest"):
                say2("أقرب حاجة: %s" % record["closest"], "closest: %s" % record["closest"])
            return 2
        if record["status"] == "needs_input":
            say2("مفيش مهارة اتبنت: الوصفة محتاجة %s، ومحاولتش أخمّنه."
                 % record.get("needs_arg"),
                 "nothing was built: the recipe needs a %s, and I did not guess one."
                 % record.get("needs_arg"))
            return 2
        say("وقفت بعد %d محاولات، والمهارة مسجلة باسم «%s» في %s."
            % (len(record["attempts"]), record["name"], skill_dir(record["name"])))
        say("آخر خطأ: %s" % ((record["attempts"][-1].get("error") if record["attempts"] else "؟")))
        say("تشوف المحاولات والكود: ain skills show %s | تمسحها: ain skills remove %s"
            % (record["name"], record["name"]))
        return 2
    if action == "run":
        safe = safe_skill_name(getattr(args, "name", "") or "")
        if safe is None:
            say("اسم غلط: «%s». المهارات جوّه %s بس." % (getattr(args, "name", ""), skills_root()))
            return 2
        _meta = load_meta(safe) or {}
        if (_meta.get("writer") or "") != "template":
            # مش بنشغّل كود كتبه الموديل بصلاحيات محمد: مفيش حبس، فمفيش تشغيل.
            say2("  دي مهارة كتبها الموديل، ومش هشغّلها: مش قادر أحدّد هي تقدر تلمس إيه.",
                 "  this skill was written by the model and I will not run it: I cannot limit what it can touch.")
            say2("  الكود محفوظ: ain skills show %s" % safe,
                 "  the code is saved: ain skills show %s" % safe)
            return 2
        name = args.name
        extra = [a for a in (args.rest or []) if a != "--"]
        run, why, why_en = run_skill(name, extra)
        if run is None:
            say2("  %s" % why, "  %s" % why_en)
            return 2
        if run.get("out"):
            for line in run["out"].splitlines():
                say(line)
        if run.get("err"):
            say("stderr: %s" % run["err"])
        wants_self_test = bool(_meta.get("self_test"))
        ok, reason = verify(run, require_self_test=wants_self_test)
        if not ok:
            say2("فشل: %s" % reason, "failed: %s" % reason)
            return 2
        if not run.get("self_test"):
            say2("  اشتغل، بس مفيش سطر %s في مخرجاته (مهارة قديمة)، فمفيش فحص ذاتي أتأكد منه." % SELF_TAG,
                 "  it ran, but there is no %s line in its output (an older skill), so there is no self-check to confirm." % SELF_TAG)
        return 0
    say("استخدم: ain skills list | show <اسم> | remove <اسم> | build \"الحاجة\" | run <اسم>")
    return 2


def add_subcommands(sub):
    p = sub.add_parser("skills", help="المهارات اللي عين كتبتها بنفسها لما احتاجت حاجة ناقصة")
    dsub = p.add_subparsers(dest="action")

    q = dsub.add_parser("list", help="كل المهارات وحالتها وآخر نتيجة")
    q.set_defaults(func=cmd_skills)

    q = dsub.add_parser("show", help="كود مهارة والمحاولات اللي حصلت")
    q.add_argument("name")
    q.set_defaults(func=cmd_skills)

    q = dsub.add_parser("remove", help="يمسح مهارة من على الجهاز")
    q.add_argument("name")
    q.set_defaults(func=cmd_skills)

    q = dsub.add_parser("build", help="يدوّر ويقرا ويكتب ويشغّل القدرة الناقصة")
    q.add_argument("need", help="الحاجة اللي ناقصة، بكلامك")
    q.add_argument("--args", nargs="*", default=[], help="مدخلات السكربت")
    q.add_argument("--name", default=None, help="اسم المهارة (افتراضي: من الطلب)")
    q.add_argument("--attempts", type=int, default=MAX_ATTEMPTS)
    q.add_argument("--writer", choices=("auto", "template", "brain"), default="auto")
    q.add_argument("--timeout", type=int, default=RUN_TIMEOUT)
    q.set_defaults(func=cmd_skills)

    q = dsub.add_parser("run", help="يشغّل مهارة موجودة")
    q.add_argument("name")
    q.add_argument("rest", nargs="*", help="مدخلات السكربت")
    q.set_defaults(func=cmd_skills)
