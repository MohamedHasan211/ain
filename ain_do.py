#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""عين (ain) - الإيد.

أوامر بتحرّك حاجات جوه الفولدر اللي إنت بتسميه بس:
organize / report / open / find، ومعاهم undo و logs عشان ترجع أي حركة.

القواعد اللي ماسكة الأوامر دي:
- كل أمر بيقول هيعمل إيه الأول، وبعدين يعمله، وبعدين يقول عمل إيه.
- أي أمر بيحرّك أو بيكتب محتاج --yes. من غيره بيوقف بعد الخطة وما بيلمسش حاجة.
- `ain do delete` بقى زي الباقي: خطة الأول (إيه هيتمسح وإيه لأ وليه)،
  والتنفيذ بـ--yes بس. الحماية فيه: سلة المحذوفات افتراضيًا، ورفض فولدرات
  النظام، وفولدر المستخدم نفسه، وفولدر بيانات عين، والفولدر اللي البرنامج
  شغال منه، وفولدرات إعدادات البرامج نفسها (AppData) مش اللي جواها.
- المسح مش تلقائي: organize بينقل جوه فولدر اسمه _organized، وdelete بيعرض خطة
  ويمسح بـ--yes بس. سلة المحذوفات افتراضيًا (و`ain do undo` بيرجّعها)، و--permanent
  نهائي وما بيرجعش.
- لو حصلت مشكلة في النص، بيقول اتحرك إيه وفاضل إيه وإزاي ترجع.
"""

import ctypes
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time
from datetime import datetime

from ain_core import (
    open_out,
    say2,
    VERSION,
    HOME,
    INDEX_PATH,
    READONLY_NOTE,
    human,
    files_word,
    dirs_word,
    docs_word,
    groups_word,
    dt,
    ago,
    say,
    guard_write,
    read_json,
    has_hidden_attr,
    norm_ar,
    SKIP_DIR_NAMES,
    stored_text,
)

LOG_DIR = os.path.join(HOME, "logs")
REPORT_DIR = os.path.join(HOME, "reports")
ORGANIZED = "_organized"
MAX_SCAN = 20000

MOVE_NOTE = ("الأداة دي بتحرّك ملفات جوه الفولدر اللي إنت سميته بس: "
             "ما بتمسحش أي ملف، وما بتعدّلش محتوى أي ملف، وكل حركة مكتوبة في لوج تقدر ترجعها.")

# الفوتر بتاع الكتابة: قبل كده كان بيقول إن الأداة بتنقل ملفات، واللي حصل فعلاً
# إنها كتبت في خانة. الفوتر لازم يوصف الحاجة اللي حصلت، مش حاجة تانية.
WRITE_NOTE = ("الأداة دي بتكتب في الخانة اللي عليها التركيز بس: "
              "مابتنقلش ملفات ومابتمسحش حاجة. اللي اتكتب بيتسجل في لوج تقدر تقرا منه إيه اللي دخل.")



# ------------------------------------------------------------------ helpers
TYPE_AR = {
    "صور": {"jpg", "jpeg", "png", "gif", "bmp", "webp", "heic", "heif", "tif", "tiff",
            "svg", "ico", "raw", "cr2", "nef", "arw", "psd"},
    "فيديو": {"mp4", "mkv", "avi", "mov", "wmv", "flv", "webm", "m4v", "mpg", "mpeg", "3gp", "ts"},
    "صوت": {"mp3", "wav", "flac", "aac", "ogg", "m4a", "wma", "opus", "amr"},
    "مستندات": {"pdf", "doc", "docx", "txt", "rtf", "odt", "md", "pages", "tex", "epub"},
    "جداول": {"xls", "xlsx", "csv", "ods", "tsv"},
    "عروض": {"ppt", "pptx", "odp", "key"},
    "أكواد": {"py", "js", "ts", "jsx", "tsx", "html", "css", "json", "xml", "yml", "yaml",
              "c", "h", "cpp", "hpp", "cs", "java", "rs", "go", "rb", "php", "swift", "kt",
              "sh", "ps1", "bat", "sql", "ipynb"},
    "أرشيف وبرامج": {"zip", "rar", "7z", "tar", "gz", "bz2", "xz", "iso", "exe", "msi", "apk", "dmg", "deb"},
}
TYPE_OTHER = "ملفات تانية"

# اسم الفولدر اللي بيتعمل على الديسك. عين إنجليزي، فالفولدرات اللي بيعملها
# إنجليزي كمان: أسماء عربي على جهازه معناها إن Explorer هيوريه فولدرات بلغة
# قال إنها مش عايزة. التقسيمة نفسها (TYPE_AR) لسه زي ما هي، وبنتحول هنا بس.
TYPE_DIR = {
    "صور": "Pictures",
    "فيديو": "Videos",
    "صوت": "Music",
    "مستندات": "Documents",
    "جداول": "Spreadsheets",
    "عروض": "Presentations",
    "أكواد": "Code",
    "أرشيف وبرامج": "Archives",
    "ملفات تانية": "Other",
}

# الاسم اللي بيتعرض في تقرير الفولدر. ده مش اسم الفولدر على الديسك.
TYPE_EN = {
    "صور": "images",
    "فيديو": "video",
    "صوت": "audio",
    "مستندات": "documents",
    "جداول": "spreadsheets",
    "عروض": "presentations",
    "أكواد": "code",
    "أرشيف وبرامج": "archives and programs",
    "ملفات تانية": "other files",
}


def en_human(size):
    """الحجم بالإنجليزي: 8 B، 1.2 MB. human() بيرجّع وحدات عربي."""
    units = ((1024 ** 4, "TB"), (1024 ** 3, "GB"), (1024 ** 2, "MB"), (1024, "KB"))
    for step, name in units:
        if size >= step:
            return "%.1f %s" % (size / step, name)
    return "%d B" % size


def type_shown(label):
    """اسم التصنيف للعرض: إنجليزي في وضع الإنجليزي، عربي غير كده."""
    from ain_core import out_lang
    if out_lang() == "en":
        return TYPE_EN.get(label, TYPE_EN[TYPE_OTHER])
    return label


def ext_of(name):
    if "." not in name:
        return ""
    return name.rsplit(".", 1)[1].lower()


def type_of(name):
    ext = ext_of(name)
    for label, exts in TYPE_AR.items():
        if ext in exts:
            return label
    return TYPE_OTHER


def unique_target(target):
    """مش بنكتب فوق أي ملف: لو الاسم موجود، بنزوّد (2) (3) ... """
    if not os.path.exists(target):
        return target
    base, ext = os.path.splitext(target)
    n = 2
    while True:
        cand = "%s (%d)%s" % (base, n, ext)
        if not os.path.exists(cand):
            return cand
        n += 1


def is_drive_root(path):
    drive, rest = os.path.splitdrive(os.path.abspath(path))
    rest = rest.replace("/", os.sep)
    return rest in ("", os.sep)


def inside(child, parent):
    try:
        return os.path.commonpath([os.path.abspath(child), os.path.abspath(parent)]) == os.path.abspath(parent)
    except ValueError:
        return False


def loose_files(folder):
    """الملفات السايبة في وش الفولدر بس (مش جوه فولدرات فرعية)."""
    found, skipped = [], []
    try:
        names = sorted(os.listdir(folder))
    except OSError as e:
        return found, [("الفولدر نفسه", str(e))]
    for name in names:
        path = os.path.join(folder, name)
        try:
            st = os.lstat(path)
        except OSError as e:
            skipped.append((name, str(e)))
            continue
        if stat.S_ISLNK(st.st_mode):
            skipped.append((name, "اختصار (shortcut) — سايبه زي ما هو"))
            continue
        if not stat.S_ISREG(st.st_mode):
            continue
        if name.startswith("."):
            skipped.append((name, "ملف مخفي — سايبه زي ما هو"))
            continue
        if has_hidden_attr(st):
            skipped.append((name, "ملف عليه علامة مخفي — سايبه زي ما هو"))
            continue
        found.append((path, name, st))
    return found, skipped


def year_of(ts):
    try:
        return datetime.fromtimestamp(ts).strftime("%Y")
    except Exception:
        return "غير معروف"


def index_info():
    idx = read_json(INDEX_PATH)
    if not idx or "files" not in idx:
        return None, {}
    return idx.get("scanned_at_text"), idx["files"]


def open_path(path):
    if os.name == "nt":
        os.startfile(path)  # noqa: S606
        return True
    opener = "open" if sys.platform == "darwin" else "xdg-open"
    try:
        subprocess.Popen([opener, path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:
        return False


_LOG_SEQ = {"n": 0}


def log_path(kind):
    """اسم لوج فريد لكل عملية.

    الثواني لوحدها كانت بتخلي عمليتين في نفس الثانية يكتبوا في نفس اللوج،
    فالترجيع بيخلط حركتين على بعض. ضفنا الـpid ورقم متزايد.
    """
    os.makedirs(LOG_DIR, exist_ok=True)
    _LOG_SEQ["n"] += 1
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return os.path.join(LOG_DIR, "%s-%s-%d-%d.jsonl" % (kind, stamp, os.getpid(), _LOG_SEQ["n"]))


def _restore_note(mode):
    """اللوج بيقول بنفسه يقدر يرجّع ولا لأ.

    لوج مسح نهائي شكله زي أي لوج تاني وما يقدرش يرجّع حاجة = أسوأ من مفيش لوج.
    """
    if mode == "permanent":
        return "none: this was a permanent delete, no copy is kept, so this log cannot restore anything"
    return "recycle: put the files back with: ain do undo <this log> --yes"


def log_line(handle, record):
    handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    handle.flush()
    os.fsync(handle.fileno())


def read_log(path):
    """بيرجع (الهيدر، كل السجلات اللي بعد الهيدر).

    الهيدر هو السطر اللي فيه "log" (نوع الحركة). قبل كده أي سطر مفيهوش src
    كان بيتحسب هيدر، وسجلات المسح (اللي فيها path مش src) كانت بتغطّي على
    الهيدر، فاللوج كان بيبان من غير نوعه. دلوقتي النوع هو اللي بيحدد الهيدر.
    """
    header, records = None, []
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except Exception:
                    continue
                if not isinstance(rec, dict):
                    continue
                if isinstance(rec.get("log"), str):
                    if header is None:
                        header = rec
                    continue
                records.append(rec)
    except OSError as e:
        say("مقدرتش أقرا اللوج: %s" % e)
        return None, []
    return header, records


# ------------------------------------------------------------------ organize
def organize_plan(folder, by="type"):
    """خطة الترتيب كبيانات، من غير أي طباعة ومن غير أي حركة.

    الأمر (`ain do organize`) وشاشة السؤال (`ain ask-plan`) بياخدوا نفس الخطة
    من هنا، عشان اللي بيتعرض على الشاشة هو اللي بيتنفّذ بالظبط.
    """
    scanned_at, index = index_info()
    found, skipped = loose_files(folder)
    items = []
    for path, name, st in found:
        info = index.get(path)
        mtime = st.st_mtime
        size = st.st_size
        from_index = False
        if info and abs(info.get("m", 0) - st.st_mtime) < 1 and info.get("s") == st.st_size:
            mtime = info["m"]
            size = info["s"]
            from_index = True
        parts = [ORGANIZED]
        if by in ("type", "type-year"):
            parts.append(TYPE_DIR.get(type_of(name), "Other"))
        if by in ("year", "type-year"):
            parts.append(year_of(mtime))
        target_dir = os.path.join(folder, *parts)
        items.append({"src": path, "name": name, "dir": target_dir,
                      "s": size, "m": mtime, "index": from_index})
    return {
        "folder": folder,
        "by": by,
        "scanned_at": scanned_at,
        "items": items,
        "skipped": skipped,
        "total": sum(item["s"] for item in items),
        "new_dirs": sorted({item["dir"] for item in items if not os.path.isdir(item["dir"])}),
    }


def cmd_organize(args):
    folder = os.path.abspath(os.path.expanduser(args.folder))
    if not os.path.isdir(folder):
        say("مفيش فولدر بالمسار ده: %s" % folder)
        return 2
    if is_drive_root(folder):
        say("مش هيرتّب درايف كامل (%s). سمّي فولدر بعينه." % folder)
        return 2
    if os.path.abspath(folder) == os.path.abspath(HOME) or inside(folder, HOME):
        say("ده فولدر بيانات عين نفسه (أو جواه). مش هلمسه.")
        return 2

    by = args.by
    built = organize_plan(folder, by)
    scanned_at, skipped = built["scanned_at"], built["skipped"]
    found = built["items"]

    say("عين: ترتيب فولدر")
    say("  الفولدر: %s" % folder)
    say("  الترتيب: %s" % ("نوع ثم سنة" if by == "type-year" else ("نوع" if by == "type" else "سنة")))
    if scanned_at:
        say("  الفهرس: %s (بستخدم تواريخه لما يكون الملف متسجل فيه)" % scanned_at)
    else:
        say("  الفهرس: مفيش فهرسة، فبستخدم تاريخ الملف من الديسك نفسه.")
    say("")

    if not found:
        say("  مفيش ملفات سايبة في وش الفولدر. مفيش حاجة هتتحرك.")
        say("  (فولدرات جوه الفولدر مش بتتلمس، والملفات المخفية والاختصارات بتتساب زي ما هي.)")
        say(READONLY_NOTE)
        return 0

    plan = found
    total = built["total"]
    new_dirs = built["new_dirs"]

    say("الخطة: %s هتتحرك، إجمالي %s." % (files_word(len(plan)), human(total)))
    # أسماء الفولدرات دي إنجليزي (TYPE_DIR فوق)، وده مش سطر لسه مااتترجمش:
    # دي أسماء حقيقية على الديسك. بنقولها مرة واحدة بدل ما نسيب المستخدم يسأل.
    say2("  أسماء الفولدرات اللي عين بتعملها إنجليزي، لأنها مسارات حقيقية على الديسك بتاعك.",
         "  the folder names ain creates are English, because they are real paths on your disk.")
    for item in plan:
        rel = os.path.relpath(item["dir"], folder)
        say("  %s" % item["name"])
        say("    → %s" % os.path.join(rel, item["name"]))
    if new_dirs:
        say("")
        say("فولدرات هتتعمل: %s" % dirs_word(len(new_dirs)))
        for d in new_dirs:
            say("  + %s" % os.path.relpath(d, folder))
    if skipped:
        say("")
        say("حاجات مش هتتحرك (%s):" % files_word(len(skipped)))
        for name, why in skipped[:20]:
            say("  - %s: %s" % (name, why))
        if len(skipped) > 20:
            say("  و%d غيرهم." % (len(skipped) - 20))

    say("")
    if not args.yes:
        say("دي الخطة بس. مفيش أي ملف اتحرك، ومفيش أي فولدر اتعمل.")
        say("عشان تنفّذها: نفس الأمر ومعاه --yes")
        say(READONLY_NOTE)
        return 0

    # التنفيذ
    logfile = log_path("organize")
    moved, failed = [], []
    started = time.time()
    handle = None
    try:
        handle = open_out(logfile, "w", encoding="utf-8")
        log_line(handle, {"log": "organize", "version": VERSION, "folder": folder,
                          "by": by, "at": dt(time.time())})
        for item in plan:
            try:
                os.makedirs(item["dir"], exist_ok=True)
                target = unique_target(os.path.join(item["dir"], item["name"]))
                shutil.move(item["src"], target)
                ok = os.path.exists(target) and os.path.getsize(target) == item["s"]
                log_line(handle, {"src": item["src"], "dst": target, "s": item["s"],
                                  "m": item["m"], "ok": bool(ok)})
                if ok:
                    moved.append((item, target))
                else:
                    failed.append((item, "الحجم مش زي ما كان بعد النقل"))
                    break
            except Exception as e:
                log_line(handle, {"src": item["src"], "dst": os.path.join(item["dir"], item["name"]),
                                  "s": item["s"], "m": item["m"], "ok": False, "err": str(e)})
                failed.append((item, str(e)))
                break
    finally:
        if handle:
            handle.close()

    rest = len(plan) - len(moved) - len(failed)
    say("")
    say("اتحرك فعلاً: %s، إجمالي %s، في %s."
        % (files_word(len(moved)), human(sum(i["s"] for i, _ in moved)), _elapsed(started)))
    if failed:
        item, why = failed[0]
        say("وقف عند: %s" % item["name"])
        say("  السبب: %s" % why)
        say("  اتحرك قبله: %s. اللي لسه مكانه: %s."
            % (files_word(len(moved)), files_word(rest + 1)))
        say("  كل حركة اتسجلت في: %s" % logfile)
        say("  ترجع اللي اتحرك: ain do undo \"%s\" --yes" % logfile)
        say(MOVE_NOTE)
        return 1
    say("كل اللي في الخطة اتحرك. مفيش ملف اتمسح، ومفيش حاجة خرجت من الفولدر.")
    say("اللوج: %s" % logfile)
    say("ترجع كل حاجة مكانها: ain do undo \"%s\" --yes" % logfile)
    say(MOVE_NOTE)
    return 0


def _elapsed(started):
    from ain_core import elapsed_word
    return elapsed_word(time.time() - started)


# ------------------------------------------------------------------ undo
KIND_AR = {"organize": "ترتيب", "delete": "مسح", "close": "قفل برامج",
           "write": "كتابة", "unknown": "حركة مش معروفة"}
KIND_EN = {"organize": "organize", "delete": "delete", "close": "closing programs",
           "write": "typing", "unknown": "unknown action"}


def en_files(n):
    return "1 file" if n == 1 else "%d files" % n


def en_plan_moves(n):
    return "put 1 file back where it was" if n == 1 else "put %d files back where they were" % n


def en_plan_delete(n):
    return ("put 1 file back in its original place" if n == 1
            else "put %d files back in their original place" % n)


def en_count(part, total):
    """عدد من عدد، بصيغة تصلح لأي رقم: "1 of 1 file"، "2 of 3 files"."""
    return "%d of %d %s" % (part, total, "file" if total == 1 else "files")


def log_kind(header, records):
    """نوع الحركة اللي في اللوج: من الهيدر، ومن شكل السجلات لو الهيدر قديم."""
    kind = (header or {}).get("log")
    if kind in KIND_AR:
        return kind
    if any("src" in r for r in records):
        return "organize"
    if any("path" in r for r in records):
        return "delete"
    return "unknown"


def _trash_entries():
    """اللي في سلة المهملات (freedesktop): (المسار الأصلي، ملف السلة، ملف الوصف)."""
    trash = _trash_dir()
    info_dir = os.path.join(trash, "info")
    files_dir = os.path.join(trash, "files")
    out = []
    try:
        names = os.listdir(info_dir)
    except OSError:
        return out
    for name in names:
        if not name.endswith(".trashinfo"):
            continue
        info = os.path.join(info_dir, name)
        stored = os.path.join(files_dir, name[: -len(".trashinfo")])
        if not os.path.exists(stored):
            continue
        original = ""
        try:
            with open(info, "r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    if line.startswith("Path="):
                        original = line[5:].strip()
                        break
        except OSError:
            continue
        if original:
            out.append((original, stored, info))
    return out


def trash_find(path, hint=""):
    """(ملف السلة، ملف الوصف) للحاجة اللي كانت في المسار ده، أو (None, None).

    بنجرّب المسار اللي اتكتب في اللوج الأول (ده أدق حاجة)، وبعد كده بندوّر في
    سلة المهملات على المسار الأصلي. لو نفس المسار اتمسح أكتر من مرة، بناخد
    أحدث نسخة، وبنقول ده في التقرير.
    """
    if hint and os.path.exists(hint):
        info = os.path.join(_trash_dir(), "info", os.path.basename(hint) + ".trashinfo")
        return hint, (info if os.path.isfile(info) else "")
    want = os.path.normcase(os.path.abspath(path))
    found = []
    for original, stored, info in _trash_entries():
        if os.path.normcase(os.path.abspath(original)) != want:
            continue
        try:
            stamp = os.path.getmtime(info)
        except OSError:
            stamp = 0.0
        found.append((stamp, stored, info))
    if not found:
        return None, None
    found.sort()
    return found[-1][1], found[-1][2]


def _restore_one(dst, src, size=None):
    """بيرجّع حاجة من مكانها الحالي لمكانها الأصلي.

    مفيش كتابة فوق أي حاجة: لو المسار الأصلي بقى مشغول، بترجع باسم زيادة.
    بيرجع (المسار اللي رجعت عليه، اتغيّر اسمها؟) وبيقيس إنها رجعت فعلاً.
    """
    parent = os.path.dirname(src)
    if parent:
        os.makedirs(parent, exist_ok=True)
    target = unique_target(src)
    shutil.move(dst, target)
    if not os.path.lexists(target):
        raise RuntimeError("مفيش حاجة في المسار بعد الترجيع")
    if size is not None and os.path.isfile(target) and os.path.getsize(target) != size:
        raise RuntimeError("الحجم بعد الترجيع مش زي الأول")
    return target, target != src


def describe_occupant(path, size):
    """اللي موجود في المسار الأصلي دلوقتي: نفس الحجم اللي اللوج مسجله، ولا حاجة تانية.

    بيرجع (عربي، إنجليزي) أو None لو المسار فاضي. مايقولش إنه «الملف اللي رجع»:
    الترجيع مش هو اللي حطه هناك، فمش من حقه يدّعي إنه هو نفسه.
    """
    if not os.path.lexists(path):
        return None
    try:
        if os.path.isfile(path) and size is not None:
            now = os.path.getsize(path)
            if now == size:
                return ("في ملف هنا بنفس الحجم اللي اللوج مسجله (%s) — عين مش اللي حطته في المرة دي، ومش قادر تأكد إنه هو نفسه." % human(size),
                        "there is a file here with the size the log recorded (%s) - ain did not put it here in this run and cannot confirm it is the same file." % human(size))
            return ("في ملف هنا بحجم مختلف عن اللي في اللوج (%s بدل %s) — ده مش الملف اللي كان في اللوج، وسبته زي ما هو." % (human(now), human(size)),
                    "there is a file here with a different size than the log recorded (%s instead of %s) - that is not the file from the log, and I left it alone." % (human(now), human(size)))
    except OSError:
        pass
    return ("في حاجة هنا، ومش قادر أقول إنها هي اللي كانت في اللوج — عين مش اللي رجّعتها في المرة دي.",
            "there is something here, and I cannot say it is the one from the log - ain did not put it here in this run.")


def say_occupants(entries, limit=5):
    """لكل حاجة مش لاقيها: يقول المسار الأصلي فيه إيه. entries: (الأصلي، الحجم، مسار اللوج)."""
    shown = 0
    for src, size, where in entries:
        if shown >= limit:
            break
        note = describe_occupant(src, size)
        say2("  %s" % src, "  %s" % src)
        if note:
            say2("    " + note[0], "    " + note[1])
        else:
            say2("    مش لاقي حاجة هنا، واللوج بيقول إنها كانت في: %s" % where,
                 "    nothing here, and the log says it was at: %s" % where)
        shown += 1
    if len(entries) > shown:
        say2("  و%d غيرهم." % (len(entries) - shown), "  and %d more." % (len(entries) - shown))


def _undo_moves(logfile, header, records, do_it):
    """ترجيع حركة نقل (ترتيب)."""
    moves = [m for m in records if m.get("src") and m.get("dst")]
    if not moves:
        say2("اللوج ده مفيهوش أي ملف اتحرك، فمفيش حاجة تترجع.",
             "nothing was moved in that log, so there is nothing to put back.")
        say(READONLY_NOTE)
        return 0
    plan, missing = [], []
    for m in moves:
        (plan if os.path.lexists(m["dst"]) else missing).append(m)
    if not plan:
        say("")
        say2("مفيش أي ملف من اللي في اللوج موجود في مكانه الجديد، فالمرة دي مفيش حاجة هترجع.",
             "none of the files in that log are where the log says they went, so this run puts nothing back.")
        say2("المسار الأصلي دلوقتي فيه إيه:", "what is at each original path now:")
        say_occupants([(m["src"], m.get("s"), m["dst"]) for m in missing])
        say2("مش بقول إن اللي في المسار الأصلي هو الملف اللي اتحرك: عين مش اللي حطته هناك، ومش قادرة تأكد إنه هو.",
             "I am not saying what is at the original path is the file that was moved: ain did not put it there, and cannot confirm it is the same file.")
        return 2

    say("")
    say2("الخطة: ترجيع %s لمكانها." % files_word(len(plan)),
         "the plan: %s." % en_plan_moves(len(plan)))
    for m in plan:
        busy = os.path.lexists(m["src"])
        say2("  %s" % os.path.basename(m["dst"]), "  %s" % os.path.basename(m["dst"]))
        say2("    → %s%s" % (m["src"], "  (الاسم الأصلي بقى مشغول، فهيرجع باسم زيادة)" if busy else ""),
             "    -> %s%s" % (m["src"], "  (the original name is taken, so it goes back under another name)" if busy else ""))
    if missing:
        say("")
        say2("  %s من اللي في اللوج مكانهم الجديد مش موجود، فمش هيتلمسوا." % files_word(len(missing)),
             "  %s from that log are not where the log says they went, so they stay untouched." % en_files(len(missing)))
    say("")
    if not do_it:
        say2("دي الخطة بس. مفيش أي ملف رجع.",
             "that is only the plan. nothing went back.")
        say2("عشان ترجّع فعلاً: نفس الأمر ومعاه --yes",
             "to actually put them back: the same command with --yes")
        say(READONLY_NOTE)
        return 0

    restored, renamed, failed = [], [], None
    for m in plan:
        try:
            target, changed = _restore_one(m["dst"], m["src"], m.get("s"))
            restored.append((m, target))
            if changed:
                renamed.append(target)
        except Exception as e:
            failed = (m, str(e))
            break

    say("")
    say2("رجع مكانه: %s من %s." % (files_word(len(restored)), files_word(len(plan))),
         "put back: %s." % en_count(len(restored), len(plan)))
    if renamed:
        say2("  %s منهم رجع باسم زيادة، لأن الاسم الأصلي بقى مشغول (اللي مكانه ما اتلمسش):"
             % files_word(len(renamed)),
             "  %s of them went back under another name because the original name is taken (whatever is there now was not touched):"
             % len(renamed))
        for target in renamed:
            say2("    %s" % target, "    %s" % target)
    if failed:
        m, why = failed
        say2("وقف عند: %s — %s" % (os.path.basename(m["dst"]), why),
             "stopped at: %s - %s" % (os.path.basename(m["dst"]), why))
        say2("اللي رجع: %s. اللي لسه: %s." % (files_word(len(restored)), files_word(len(plan) - len(restored))),
             "put back: %s. still where they are: %s."
             % (en_count(len(restored), len(plan)), en_count(len(plan) - len(restored), len(plan))))
        say(MOVE_NOTE)
        return 1
    if missing:
        say2("فاضل %s من اللوج مكانهم الجديد مش موجود، فمش رجعوا في المرة دي:" % files_word(len(missing)),
             "%s from that log are not where the log says, so this run did not put them back:" % en_files(len(missing)))
        say_occupants([(m["src"], m.get("s"), m["dst"]) for m in missing])
        say2("الترجيع مش كامل: اللي رجع هو اللي فوق بس.",
             "this undo is not complete: only what is listed above went back.")
        return 2
    empty = [os.path.dirname(m["dst"]) for m, _ in restored]
    left = sorted({d for d in empty if os.path.isdir(d) and not os.listdir(d)})
    if left:
        say2("فولدرات فاضية فضلت من الترتيب (مش بتمسح لوحدها):",
             "empty folders left behind by the sort (not deleted on their own):")
        for d in left:
            say2("  %s" % d, "  %s" % d)
    say2("كل الملفات اللي في اللوج رجعت مكانها، ونفس الأسماء.",
         "every file in that log went back to its place, under the same names.")
    say(MOVE_NOTE)
    return 0


def _undo_delete(logfile, header, records, do_it):
    """ترجيع مسح: من سلة المهملات على لينكس، ومن السلة بإيد المستخدم على ويندوز."""
    mode = header.get("mode") or "recycle"
    items = [r for r in records if r.get("path")]
    deleted = [r for r in items if r.get("ok")]
    if mode == "recycle":
        say2("  الطريقة: سلة المحذوفات", "  method: Recycle Bin")
    else:
        say2("  الطريقة: مسح نهائي", "  method: permanent delete")
    if not deleted:
        say("")
        say2("اللوج ده مفيهوش أي حاجة اتمسحت فعلاً، فمفيش حاجة ترجع.",
             "nothing was actually deleted in that log, so there is nothing to put back.")
        if items:
            say2("  اللي في اللوج (%s) اترفض أو فشل، ومكانه زي ما هو." % files_word(len(items)),
                 "  the %s in that log were refused or failed, and they are where they were."
                 % en_files(len(items)))
        return 0
    if mode != "recycle":
        say("")
        say2("ده مسح نهائي: مفيش نسخة في سلة المحذوفات، فعين مش قادرة ترجّع حاجة من اللوج ده.",
             "this was a permanent delete: there is no copy in the Recycle Bin, so ain cannot put anything from that log back.")
        say2("  اللي اتمسح: %s." % files_word(len(deleted)),
             "  deleted: %s." % en_files(len(deleted)))
        return 2
    if os.name == "nt":
        say("")
        say2("على ويندوز الترجيع مش من عين: النسخة في سلة المحذوفات، والترجيع من هناك.",
             "on Windows the restore is not done by ain: the copy is in the Recycle Bin and the restore happens there.")
        say2("  افتح سلة المحذوفات (Recycle Bin)، دوّر على المسار الأصلي، واختار Restore:",
             "  open the Recycle Bin, find the original path below, and choose Restore:")
        for r in deleted[:10]:
            say("    %s" % r["path"])
        if len(deleted) > 10:
            say2("    و%d غيرهم." % (len(deleted) - 10), "    and %d more." % (len(deleted) - 10))
        say2("  المسارات كلها في اللوج: %s" % logfile,
             "  every original path is in the log: %s" % logfile)
        return 2

    plan, missing = [], []
    for r in deleted:
        stored, info = trash_find(r["path"], r.get("trash") or "")
        if stored:
            plan.append((r, stored, info))
        else:
            missing.append(r)
    if not plan:
        say("")
        say2("مفيش أي حاجة من اللي اتمسحت لسه في سلة المهملات، فالمرة دي مفيش حاجة هترجع من عين.",
             "none of the deleted items are still in the Recycle Bin, so this run puts nothing back.")
        say2("المسار الأصلي دلوقتي فيه إيه:", "what is at each original path now:")
        say_occupants([(r["path"], r.get("size"), r["path"]) for r in missing])
        say2("مش بقول إن اللي في المسار الأصلي هو الملف اللي اتمسح: عين مش اللي رجّعته، ومش قادرة تأكد إنه هو.",
             "I am not saying what is at the original path is the file that was deleted: ain did not put it there, and cannot confirm it is the same file.")
        say2("لو مش موجود، الترجيع محتاج نسخة تانية: باكاب، أو استرجاع من برنامج تاني.",
             "if it is not there, recovery needs another copy: a backup, or a restore from another tool.")
        return 2

    say("")
    say2("الخطة: ترجيع %s لمكانها الأصلي." % files_word(len(plan)),
         "the plan: %s." % en_plan_delete(len(plan)))
    for r, stored, _info in plan:
        busy = os.path.lexists(r["path"])
        say2("  %s" % os.path.basename(stored), "  %s" % os.path.basename(stored))
        say2("    → %s%s" % (r["path"], "  (الاسم الأصلي بقى مشغول، فهترجع باسم زيادة)" if busy else ""),
             "    -> %s%s" % (r["path"], "  (the original name is taken, so it goes back under another name)" if busy else ""))
    say2("  من سلة المهملات بناخد أحدث نسخة لو نفس المسار اتمسح أكتر من مرة.",
         "  from the bin I take the newest copy if the same path was deleted more than once.")
    if missing:
        say("")
        say2("  %s من اللي في اللوج مش في السلة، فمش هيتلمسوا." % files_word(len(missing)),
             "  %s from that log are not in the bin, so they stay untouched." % en_files(len(missing)))
    say("")
    if not do_it:
        say2("دي الخطة بس. مفيش أي حاجة رجعت.", "that is only the plan. nothing went back.")
        say2("عشان ترجّع فعلاً: نفس الأمر ومعاه --yes",
             "to actually put them back: the same command with --yes")
        say(READONLY_NOTE)
        return 0

    restored, renamed, failed = [], [], None
    for r, stored, info in plan:
        try:
            target, changed = _restore_one(stored, r["path"], r.get("size"))
            restored.append((r, target))
            if changed:
                renamed.append(target)
            if info:
                try:
                    os.remove(info)
                except OSError:
                    pass
        except Exception as e:
            failed = (r, str(e))
            break

    say("")
    say2("رجع مكانه: %s من %s." % (files_word(len(restored)), files_word(len(plan))),
         "put back: %s." % en_count(len(restored), len(plan)))
    if renamed:
        say2("  %s منهم رجع باسم زيادة، لأن الاسم الأصلي بقى مشغول (اللي مكانه ما اتلمسش):"
             % files_word(len(renamed)),
             "  %s of them went back under another name because the original name is taken (whatever is there now was not touched):"
             % len(renamed))
        for target in renamed:
            say2("    %s" % target, "    %s" % target)
    if failed:
        r, why = failed
        say2("وقف عند: %s — %s" % (os.path.basename(r["path"]), why),
             "stopped at: %s - %s" % (os.path.basename(r["path"]), why))
        say2("اللي رجع: %s. اللي لسه: %s." % (files_word(len(restored)), files_word(len(plan) - len(restored))),
             "put back: %s. still where they are: %s."
             % (en_count(len(restored), len(plan)), en_count(len(plan) - len(restored), len(plan))))
        return 1
    if missing:
        say2("فاضل %s من اللي في اللوج مش في السلة، فمش رجعوا في المرة دي:" % files_word(len(missing)),
             "%s from that log are not in the bin, so this run did not put them back:" % en_files(len(missing)))
        say_occupants([(r["path"], r.get("size"), r["path"]) for r in missing])
        say2("الترجيع مش كامل: اللي رجع هو اللي فوق بس.",
             "this undo is not complete: only what is listed above went back.")
        return 2
    say2("كل اللي في اللوج رجع مكانه من سلة المحذوفات.",
         "everything in that log went back to its place from the Recycle Bin.")
    return 0


def cmd_undo(args):
    logfile = os.path.abspath(os.path.expanduser(args.log))
    if not os.path.isfile(logfile):
        say2("مفيش لوج بالمسار ده: %s" % logfile, "there is no log at that path: %s" % logfile)
        say2("اللوجات في: %s   (ain do logs)" % LOG_DIR,
             "the logs are in: %s   (ain do logs)" % LOG_DIR)
        return 2
    header, records = read_log(logfile)
    if header is None:
        say2("اللوج ده مش مقروء أو مش بتاع عين.",
             "that log cannot be read, or it is not one of ain's logs.")
        return 2
    kind = log_kind(header, records)
    say2("عين: ترجيع حركة", "ain: undo")
    say2("  اللوج: %s" % logfile, "  log: %s" % logfile)
    say2("  الحركة الأصلية: %s في %s" % (KIND_AR.get(kind, KIND_AR["unknown"]), header.get("at", "؟")),
         "  the original action: %s at %s" % (KIND_EN.get(kind, KIND_EN["unknown"]), header.get("at", "?")))
    if kind == "delete":
        return _undo_delete(logfile, header, records, args.yes)
    if kind in ("close", "write"):
        say("")
        say2("اللوج ده مش لحركة ملفات: ده %s، ومفيش حاجة تترجع منه." % KIND_AR[kind],
             "that log is not about files: it is %s, and there is nothing to put back." % KIND_EN[kind])
        return 2
    return _undo_moves(logfile, header, records, args.yes)


# ------------------------------------------------------------------ logs
def close_result(record):
    """نتيجة القفل من سجل: الكود الجديد، أو من النص الحر اللي في السجلات القديمة.

    اللوجات القديمة فيها جملة زي "WM_CLOSE ثم taskkill /F". نفس الفحص اللي
    الشاشة بتستعمله بيحدد النوع، من غير ما نعيد كتابة أي لوج.
    """
    code = record.get("result")
    if code in ("close_clean", "close_forced", "close_failed"):
        return code
    if record.get("closed") is False:
        return "close_failed"
    how = str(record.get("how") or "")
    if "taskkill /F" in how:
        return "close_forced"
    return "close_clean"


def cmd_logs(args):
    say2("عين: لوجات الحركة", "ain: activity logs")
    if not os.path.isdir(LOG_DIR):
        say2("  مفيش أي حركة اتسجلت لسه. أول ترتيب بيعمل لوج هنا: %s" % LOG_DIR,
             "  no activity recorded yet. the first sort writes a log here: %s" % LOG_DIR)
        say(READONLY_NOTE)
        return 0
    names = sorted([n for n in os.listdir(LOG_DIR) if n.endswith(".jsonl")], reverse=True)
    if not names:
        say2("  مفيش أي حركة اتسجلت لسه.", "  no activity recorded yet.")
        say(READONLY_NOTE)
        return 0
    for name in names[: args.limit]:
        path = os.path.join(LOG_DIR, name)
        header, records = read_log(path)
        kind = log_kind(header, records)
        ok = sum(1 for r in records if r.get("ok"))
        at = header.get("at", "؟") if header else "؟"
        if kind in ("write", "close"):
            # حركة كتابة أو قفل مش عن ملفات، فسطر "0 من 1 ملف" فيها كان
            # بيوهم. اللي بيتقال هو اللي حصل، في السطر اللي تحت.
            summary_ar = summary_en = None
        elif kind == "delete":
            summary_ar = "اتمسح %s من %s" % (files_word(ok), files_word(len(records)))
            summary_en = "deleted %s" % en_count(ok, len(records))
        elif kind == "organize":
            summary_ar = "اتحرك %s من %s" % (files_word(ok), files_word(len(records)))
            summary_en = "moved %s" % en_count(ok, len(records))
        else:
            summary_ar = "اتسجل %s من %s" % (files_word(ok), files_word(len(records)))
            summary_en = "recorded %s" % en_count(ok, len(records))
        say("")
        say("  %s" % name)
        if summary_ar is None:
            say2("    %s — %s" % (KIND_AR.get(kind, KIND_AR["unknown"]), at),
                 "    %s - %s" % (KIND_EN.get(kind, KIND_EN["unknown"]), at))
        else:
            say2("    %s — %s، %s" % (KIND_AR.get(kind, KIND_AR["unknown"]), at, summary_ar),
                 "    %s - %s, %s" % (KIND_EN.get(kind, KIND_EN["unknown"]), at, summary_en))
        if header and header.get("folder"):
            say("    %s" % header["folder"])
        # اللي حصل جوه الحركة نفسها. اللوج كان بيسجل السبب وطريقة الكتابة
        # ومحدش بيقراهم؛ هنا بيتقروا، ولو مفيش حاجة تتقال ما بنقولش سطر أصفار.
        if kind == "delete":
            bad = [r for r in records if r.get("ok") is False]
            if bad:
                counts = {}
                for r in bad:
                    code = r.get("why") or "unknown"
                    counts[code] = counts.get(code, 0) + 1
                say2("    مش اتمسح: %d (%s)" % (
                        len(bad),
                        "، ".join("%s: %d" % (stored_text(k), n)
                                  for k, n in sorted(counts.items()))),
                     "    not deleted: %d (%s)" % (
                        len(bad),
                        ", ".join("%s: %d" % (stored_text(k, "en"), n)
                                  for k, n in sorted(counts.items()))))
        elif kind == "close" and records:
            forced = sum(1 for r in records if close_result(r) == "close_forced")
            failed = sum(1 for r in records if close_result(r) == "close_failed")
            if forced:
                say2("    اتقفل بالإجبار: %d" % forced,
                     "    closed by force: %d" % forced)
            if failed:
                say2("    مقفلش: %d" % failed, "    did not close: %d" % failed)
        elif kind == "write" and records:
            last = records[-1]
            how = last.get("how")
            detail = last.get("detail") or ""
            partial = str(detail).startswith("focus_changed")
            if last.get("ok") and how:
                say2("    اتكتب عن طريق %s" % stored_text(how),
                     "    written with %s" % stored_text(how, "en"))
            elif partial:
                # الكيبورد وقف في نص الطريق: ده مش "اتبعت ومش متأكد"، ده نص ناقص.
                say2("    النص مش اتكتب كامل: %s" % detail_words(detail)[0],
                     "    the text did not go in whole: %s" % detail_words(detail)[1])
            elif detail == "sent_by_keyboard" or (how == "keyboard" and not detail):
                say2("    اتبعت عن طريق %s، ومش متأكد إنه دخل" % stored_text(how),
                     "    sent with %s, not verified" % stored_text(how, "en"))
            elif how or detail:
                say2("    النص مش اتكتب: %s" % detail_words(detail or how)[0],
                     "    the text was not written: %s" % detail_words(detail or how)[1])
        # الترجيع مش واحد لكل الأنواع: المسح النهائي مفيش ترجيع، وعلى ويندوز
        # الترجيع من سلة المحذوفات بإيد المستخدم، مش من عين.
        if kind == "organize":
            say2("    ترجيع: ain do undo \"%s\" --yes" % path,
                 "    undo: ain do undo \"%s\" --yes" % path)
        elif kind == "delete" and (header or {}).get("mode") == "recycle" and os.name != "nt":
            say2("    ترجيع من سلة المحذوفات: ain do undo \"%s\" --yes" % path,
                 "    restore from the Recycle Bin: ain do undo \"%s\" --yes" % path)
        elif kind == "delete" and (header or {}).get("mode") == "recycle":
            say2("    ترجيع: من سلة المحذوفات (Recycle Bin) بإيدك — المسارات الأصلية في اللوج ده.",
                 "    restore: from the Recycle Bin by hand - the original paths are in this log.")
        elif kind == "delete":
            say2("    ده مسح نهائي: مفيش ترجيع.", "    this was a permanent delete: there is no undo.")
        else:
            say2("    مفيش ترجيع للحركة دي.", "    there is no undo for that action.")
    if len(names) > args.limit:
        say("")
        say2("  و%d لوج غيرهم." % (len(names) - args.limit),
             "  and %d more logs." % (len(names) - args.limit))
    say(READONLY_NOTE)
    return 0


# ------------------------------------------------------------------ report
def walk_folder(folder):
    files, skipped, capped = [], 0, False
    for base, dirnames, filenames in os.walk(folder):
        dirnames[:] = [d for d in dirnames
                       if d.lower() not in SKIP_DIR_NAMES and not d.startswith(".")]
        for name in filenames:
            path = os.path.join(base, name)
            try:
                st = os.lstat(path)
            except OSError:
                skipped += 1
                continue
            if not stat.S_ISREG(st.st_mode):
                continue
            files.append((path, st.st_size, st.st_mtime))
            if len(files) >= MAX_SCAN:
                capped = True
                return files, skipped, capped
    return files, skipped, capped


def digest(path, limit_bytes):
    h = hashlib.blake2b(digest_size=16)
    total = 0
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 256)
            if not chunk:
                break
            total += len(chunk)
            if total > limit_bytes:
                return None
            h.update(chunk)
    return h.hexdigest()


def cmd_report(args):
    folder = os.path.abspath(os.path.expanduser(args.folder))
    if not os.path.isdir(folder):
        say("مفيش فولدر بالمسار ده: %s" % folder)
        return 2
    from ain_core import HASH_DEFAULT_MB
    cfg = read_json(os.path.join(HOME, "config.json"), {}) or {}
    limit_bytes = int(cfg.get("hash_max_mb", HASH_DEFAULT_MB)) * 1024 * 1024

    started = time.time()
    files, skipped, capped = walk_folder(folder)
    total = sum(f[1] for f in files)
    out = []
    add = out.append

    add("تقرير عن فولدر: %s" % folder)
    add("اتكتب: %s" % dt(time.time()))
    add("")
    add("الحجم: %s في %s." % (human(total), files_word(len(files))))
    if capped:
        add("  (وقفت عند %d ملف — الفولدر أكبر من كده، والأرقام دي عن أول %d بس.)"
            % (MAX_SCAN, MAX_SCAN))
    if skipped:
        add("  (%s مقدرتش أقرا بياناتهم، متحسبوش في الأرقام دي.)" % files_word(skipped))

    by_type = {}
    for path, size, mtime in files:
        label = type_of(os.path.basename(path))
        slot = by_type.setdefault(label, [0, 0])
        slot[0] += 1
        slot[1] += size
    add("")
    add("بيتكوّن من إيه:")
    from ain_core import out_lang
    english = out_lang() == "en"
    for label, (count, size) in sorted(by_type.items(), key=lambda kv: -kv[1][1])[:8]:
        pct = 100.0 * size / total if total else 0
        if english:
            # السطر كله إنجليزي: الاسم اللي بيتعرض، والعدد، والحجم.
            add("  %s: %s, %s (%.0f%%)" % (type_shown(label), en_files(count),
                                           en_human(size), pct))
        else:
            add("  %s: %s، %s (%.0f%%)" % (label, files_word(count), human(size), pct))

    add("")
    add("أكبر 5 حاجات:")
    for path, size, mtime in sorted(files, key=lambda f: -f[1])[:5]:
        add("  %s  %s" % (human(size), os.path.relpath(path, folder)))

    add("")
    by_size = {}
    for path, size, mtime in files:
        if size > 0:
            by_size.setdefault(size, []).append(path)
    groups = []
    hashed, unhashed = 0, 0
    for size, paths in by_size.items():
        if len(paths) < 2:
            continue
        by_hash = {}
        for path in paths:
            try:
                h = digest(path, limit_bytes)
            except OSError:
                unhashed += 1
                continue
            if h is None:
                unhashed += 1
                continue
            hashed += 1
            by_hash.setdefault(h, []).append(path)
        for h, same in by_hash.items():
            if len(same) > 1:
                groups.append((size, same))
    if groups:
        wasted = sum(size * (len(same) - 1) for size, same in groups)
        add("متكرر: %s، وده بيسيب %s زيادة على الديسك."
            % (groups_word(len(groups)), human(wasted)))
        for size, same in sorted(groups, key=lambda g: -g[0] * (len(g[1]) - 1))[:5]:
            add("  %d نسخ × %s:" % (len(same), human(size)))
            for path in same[:4]:
                add("    %s" % os.path.relpath(path, folder))
            if len(same) > 4:
                add("    و%d غيرهم" % (len(same) - 4))
    else:
        add("متكرر: مفيش ملفين متطابقين بالبصمة في الفولدر ده.")
    if unhashed:
        add("  (%s أكبر من حد البصمة (%d ميجا) أو مقدرتش أقراه، فمتفحصش.)"
            % (files_word(unhashed), limit_bytes // (1024 * 1024)))

    week = time.time() - 7 * 24 * 3600
    recent = [f for f in files if f[2] >= week]
    add("")
    if recent:
        add("اتغير من أسبوع: %s، إجمالي %s." % (files_word(len(recent)), human(sum(f[1] for f in recent))))
        for path, size, mtime in sorted(recent, key=lambda f: -f[2])[:5]:
            add("  %s — %s (%s)" % (ago(mtime), os.path.relpath(path, folder), human(size)))
    else:
        add("اتغير من أسبوع: مفيش أي ملف اتعدل في الأسبوع اللي فات.")

    loose, _ = loose_files(folder)
    add("")
    if loose:
        add("سايب في وش الفولدر: %s، إجمالي %s." % (files_word(len(loose)), human(sum(i[2].st_size for i in loose))))
        add("  ترتيبهم: ain do organize \"%s\"" % folder)
    else:
        add("سايب في وش الفولدر: مفيش حاجة، كله في فولدرات.")
    add("")
    add("التقرير ده قراءة بس: مفيش أي ملف اتلمس.")
    add("(%s)" % _elapsed(started))

    text = "\n".join(out)
    say(text)
    if args.save:
        os.makedirs(REPORT_DIR, exist_ok=True)
        name = "report-%s.txt" % datetime.now().strftime("%Y%m%d-%H%M%S")
        path = os.path.join(REPORT_DIR, name)
        guard_write(path)
        with open_out(path, "w", encoding="utf-8") as f:
            f.write(text + "\n")
        say("")
        say("التقرير اتحفظ: %s" % path)
    say(READONLY_NOTE)
    return 0


# ------------------------------------------------------------------ open
def cmd_open(args):
    words = [norm_ar(w) for w in args.name if w.strip()]
    words = [w for w in words if w]
    if not words:
        say("اكتب اسم الملف: ain do open \"تقرير 2025\"")
        return 2
    scanned_at, index = index_info()
    if not index:
        say("مفيش فهرسة لسه، فمعرفش أدوّر على الملف. شغّل: ain index")
        return 2
    exact, named, pathed = [], [], []
    for path, info in index.items():
        low_name = norm_ar(os.path.basename(path))
        low_path = norm_ar(path)
        if all(w in low_name for w in words):
            if low_name == " ".join(words) or low_name == norm_ar(" ".join(args.name)):
                exact.append((path, info))
            else:
                named.append((path, info))
        elif all(w in low_path for w in words):
            pathed.append((path, info))

    say("عين: فتح ملف")
    say("  بدوّر على: %s في فهرسة %s." % (" + ".join(args.name), scanned_at))
    say("")
    if not (exact or named or pathed):
        say("مفيش ملف في المسارات المفهرسة اسمه فيه: %s" % " ".join(args.name))
        say("جرّب كلمة أقل، أو: ain find %s   (وبعد كده: ain roots add)" % " ".join(args.name))
        say(READONLY_NOTE)
        return 0

    candidates = exact + named + pathed
    chosen = None
    if args.pick:
        if args.pick < 1 or args.pick > len(candidates):
            say("مفيش اختيار رقم %d، عندي %s." % (args.pick, files_word(len(candidates))))
            return 2
        chosen = candidates[args.pick - 1][0]
    elif len(candidates) == 1:
        chosen = candidates[0][0]
    elif len(exact) == 1:
        chosen = exact[0][0]

    if chosen is None:
        say("الاسم ده واقع على %s، ومش هفتح واحد منهم من غير ما تقولي أنهي واحد:"
            % files_word(len(candidates)))
        for i, (path, info) in enumerate(candidates[: args.limit], 1):
            say("")
            say("  %d) %s" % (i, os.path.basename(path)))
            say("     %s   %s   %s" % (human(info["s"]), dt(info["m"]), os.path.dirname(path)))
        if len(candidates) > args.limit:
            say("")
            say("  و%d غيرهم — زوّد كلمة في الاسم." % (len(candidates) - args.limit))
        say("")
        say("افتح واحد بعينه: ain do open %s --pick 2" % " ".join(args.name))
        say(READONLY_NOTE)
        return 0

    if not os.path.exists(chosen):
        say("الملف في الفهرس بس مش موجود على الديسك دلوقت (اتحرك أو اتمسح من برّه):")
        say("  %s" % chosen)
        say("شغّل ain index لو عايز الفهرس يتحدّث.")
        say(READONLY_NOTE)
        return 0

    say("هفتح: %s" % chosen)
    if open_path(chosen):
        say("اتفتح بالبرنامج الافتراضي. مفيش أي تعديل حصل مني.")
    else:
        say("مقدرتش أفتحه من هنا. المسار اهو: %s" % chosen)
    say(READONLY_NOTE)
    return 0


# ------------------------------------------------------------------ find

def record_line_pick(source, line_no, density, hits):
    """المرصد: أي سطر اتاخد، وكثافة الكلمة فيه، وعدد المرات اللي كان بيقرر قبل."""
    try:
        import ain_obs
        ain_obs.record(
            "memory.line_pick", str(source)[:80],
            {"name": "memory.word_density", "value": density, "unit": "matched words / words in the line",
             "inputs": {"line": int(line_no) + 1, "occurrences": hits,
                        "before_measure": "raw occurrences, longer lines won"}},
            "")
    except Exception:
        return None

def cmd_find(args):
    shown = [w for w in args.words if w.strip()]
    words = [norm_ar(w) for w in shown]
    words = [w for w in words if w]
    if not words:
        say("اكتب كلمة على الأقل: ain do find عقد الإيجار")
        return 2
    say("عين: دوّر على الملف")
    say("  بدوّر على: %s" % " + ".join(shown))
    say("")
    scanned_at, index = index_info()
    name_hits = []
    if index:
        for path, info in index.items():
            low = norm_ar(path)
            if all(w in low for w in words):
                name_hits.append((path, info))
    say("١) بالاسم في الفهرس:")
    if not index:
        say("   مفيش فهرسة لسه. شغّل: ain index")
    elif not name_hits:
        say("   مفيش ملف اسمه أو مساره فيه الكلمات دي (%s)." % files_word(len(index)))
    else:
        for path, info in name_hits[: args.limit]:
            say("   %s  %s" % (human(info["s"]), path))
        if len(name_hits) > args.limit:
            say("   و%d غيرهم (--limit)." % (len(name_hits) - args.limit))

    say("")
    say("٢) في النص اللي اتحفظ في الذاكرة:")
    import ain_mem
    docs = ain_mem.load_index()
    if not docs:
        say("   الذاكرة فاضية. ضيف ملفات: ain add \"D:\\docs\"")
        say(READONLY_NOTE)
        return 0
    scored = {}
    for entry in docs:
        text = ain_mem.read_doc_text(entry)
        if text is None:
            continue
        lines = text.split("\n")[ain_mem.HEADER_LINES:]
        best = None
        for idx, line in enumerate(lines):
            norm = norm_ar(line)
            if all(w in norm for w in words):
                # الترتيب بكثافة الكلمة في السطر، مش بعدد مراتها: سطر طويل
                # بيكرر كلمة خمس مرات كان بيغلب سطر قصير فيه كل الكلمات.
                # الكثافة نسبة (مرات / كلمات)، فالسطرين بيتقارنوا بنفس المقياس.
                hits = sum(norm.count(w) for w in words)
                line_words = max(1, len(norm.split()))
                score = round(hits / float(line_words), 6)
                if best is None or score > best[0]:
                    best = (score, idx, line.strip(), hits)
        if best:
            slot = scored.setdefault(entry["source"], [0, best[1], best[2], entry])
            slot[0] += best[0]
            record_line_pick(entry["source"], best[1], best[0], best[3])
    if not scored:
        say("   مفيش مستند في الذاكرة فيه الكلمات دي. جرّب: ain ask %s" % " ".join(shown))
        say(READONLY_NOTE)
        return 0
    for source, (score, line_no, line, entry) in sorted(scored.items(), key=lambda kv: -kv[1][0])[: args.limit]:
        say("")
        say("   %s" % source)
        if entry.get("title"):
            say("   %s" % entry["title"])
        say("   السطر %d: %s" % (line_no + 1, line[:220]))
    say("")
    say("عايز المقاطع كاملة؟ ain ask %s" % " ".join(shown))
    say(READONLY_NOTE)
    return 0


# ------------------------------------------------------------------ delete
TRASH_PS = r"""
$ErrorActionPreference = 'Stop'
$Path = $env:AIN_TRASH_PATH
$Kind = $env:AIN_TRASH_KIND
$Mode = $env:AIN_TRASH_MODE
if (-not $Path) { Write-Error 'no path'; exit 2 }
if ($Kind -eq 'dir') {
  if ($Mode -eq 'permanent') {
    [System.IO.Directory]::Delete($Path, $true)
  } else {
    Add-Type -AssemblyName Microsoft.VisualBasic
    [Microsoft.VisualBasic.FileIO.FileSystem]::DeleteDirectory($Path, 'OnlyErrorDialogs', 'SendToRecycleBin')
  }
} else {
  if ($Mode -eq 'permanent') {
    [System.IO.File]::Delete($Path)
  } else {
    Add-Type -AssemblyName Microsoft.VisualBasic
    [Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile($Path, 'OnlyErrorDialogs', 'SendToRecycleBin')
  }
}
"""


def _trash_dir():
    return os.path.join(os.path.expanduser("~"), ".local", "share", "Trash")


def recycle_linux(path):
    """سلة المهملات على لينكس (freedesktop): نقل لـ Trash/files مع ملف .trashinfo."""
    trash = _trash_dir()
    files_dir = os.path.join(trash, "files")
    info_dir = os.path.join(trash, "info")
    os.makedirs(files_dir, exist_ok=True)
    os.makedirs(info_dir, exist_ok=True)
    base = os.path.basename(path.rstrip(os.sep)) or "item"
    target = os.path.join(files_dir, base)
    n = 1
    while os.path.exists(target):
        target = os.path.join(files_dir, "%s.%d" % (base, n))
        n += 1
    info = os.path.join(info_dir, os.path.basename(target) + ".trashinfo")
    with open_out(info, "w", encoding="utf-8") as f:
        f.write("[Trash Info]\nPath=%s\nDeletionDate=%s\n"
                % (path.replace("\n", " "), time.strftime("%Y-%m-%dT%H:%M:%S")))
    shutil.move(path, target)
    return target


def recycle_windows(path, mode="recycle"):
    """بيمسح على ويندوز عن طريق PowerShell، والقيم بتوصل كمتغيّرات بيئة.

    قبل كده كانت بتتبعت كوسائط بعد -Command، والمسار اللي فيه ; كان ممكن
    يتنفّذ كأمر. دلوقتي السكربت في ملف مؤقت والقيم في البيئة، فمفيش نص
    بيتفسّر ككود.
    """
    kind = "dir" if os.path.isdir(path) else "file"
    import tempfile
    env = dict(os.environ)
    env["AIN_TRASH_PATH"] = path
    env["AIN_TRASH_KIND"] = kind
    env["AIN_TRASH_MODE"] = mode
    fd, ps1 = tempfile.mkstemp(suffix=".ps1")
    try:
        with os.fdopen(fd, "w", encoding="utf-8-sig") as fh:
            fh.write(TRASH_PS)
        res = subprocess.run(["powershell", "-NoProfile", "-NonInteractive",
                              "-ExecutionPolicy", "Bypass", "-File", ps1],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, env=env)
    finally:
        try:
            os.remove(ps1)
        except OSError:
            pass
    if res.returncode != 0:
        raise RuntimeError(((res.stderr or res.stdout) or "فشل").strip()[:200])
    if os.path.exists(path):
        raise RuntimeError("الملف لسه موجود بعد الأمر: المسح ما اتمش")


def path_size(path):
    if os.path.isfile(path):
        try:
            return os.path.getsize(path)
        except OSError:
            return 0
    total = 0
    for base, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(base, name))
            except OSError:
                continue
    return total


def is_system_folder(path):
    """فولدرات النظام وفولدرات عالية الأثر: المسح فيها مش غرض الأداة.

    الرفض هنا للمسار نفسه في الحالات اللي جواها استخدام عادي: التنزيلات
    والمستندات والديسكتوب لازم يفضلوا ينفعوا يتمسحوا، وكذلك فولدرات الكاش
    جوه AppData. اللي بيتقفل هو الفولدر اللي مسحه يخرب الجهاز أو يمسح
    إعدادات كل البرامج مرة واحدة.
    """
    target = os.path.normcase(os.path.abspath(path))
    if os.name != "nt":
        exact = {"/", "/usr", "/etc", "/bin", "/sbin", "/boot", "/lib", "/lib32",
                 "/lib64", "/libx32", "/var", "/home", "/root", "/opt", "/srv",
                 "/proc", "/sys", "/dev", "/run", "/tmp", "/snap", "/mnt", "/media"}
        if target in exact:
            return True
    # فولدرات النظام: نفسها واللي جواها.
    roots = [os.environ.get("SystemRoot") or "C:\\Windows",
             os.environ.get("ProgramFiles") or "C:\\Program Files",
             os.environ.get("ProgramFiles(x86)") or "C:\\Program Files (x86)",
             os.environ.get("ProgramData") or "C:\\ProgramData"]
    for root in roots:
        if not root:
            continue
        r = os.path.normcase(os.path.abspath(root))
        if target == r or target.startswith(r + os.sep):
            return True
    # فولدرات عالية الأثر: المسار نفسه بس، مش اللي جواه.
    profile = os.environ.get("USERPROFILE") or ""
    appdata = os.environ.get("APPDATA") or ""            # ...\\AppData\\Roaming
    localappdata = os.environ.get("LOCALAPPDATA") or ""   # ...\\AppData\\Local
    appdata_dir = os.path.dirname(appdata) if appdata else ""
    system_drive = os.environ.get("SystemDrive") or "C:"
    high_impact = [profile,
                   os.path.dirname(profile) if profile else "",
                   os.path.normcase(os.path.abspath(os.path.expanduser("~"))),
                   appdata, localappdata, appdata_dir,
                   os.path.join(appdata_dir, "LocalLow") if appdata_dir else "",
                   os.path.join(system_drive + os.sep, "$Recycle.Bin"),
                   os.path.join(system_drive + os.sep, "System Volume Information")]
    for cand in high_impact:
        if not cand:
            continue
        if target == os.path.normcase(os.path.abspath(cand)):
            return True
    return False


def cmd_delete(args):
    targets = [os.path.abspath(os.path.expanduser(p)) for p in args.paths]
    mode = "permanent" if args.permanent else "recycle"
    say("عين: مسح")
    say("  الطريقة: %s" % ("مسح نهائي" if mode == "permanent" else "سلة المحذوفات (ينفع ترجّعها)"))
    say("")
    # F51: نفس قاعدة باقي الأوامر اللي بتحرّك أو بتشيل حاجة — خطة الأول،
    # والتنفيذ بـ--yes بس. قبل كده كان بيمسح من غير ما يسأل.
    plan = []
    for path in targets:
        why = None
        # الأسباب بتتكتب في اللوج كأكواد ثابتة (not_found, system_folder...)،
        # والعرض بيترجم الكود. اللوج القديم فيه الجمل العربي زي ما هو،
        # stored_text بيفهمه برضه.
        if not os.path.exists(path):
            why = "not_found"
        elif is_system_folder(path):
            why = "system_folder"
        elif inside(path, os.path.dirname(os.path.abspath(sys.argv[0]))) or \
                os.path.abspath(path) == os.path.dirname(os.path.abspath(sys.argv[0])):
            why = "program_folder"
        elif is_drive_root(path):
            why = "whole_drive"
        elif os.path.abspath(path) == os.path.abspath(HOME) or inside(path, HOME) or inside(HOME, path):
            why = "ain_data_folder"
        plan.append((path, path_size(path) if why is None else 0, why))
    if not args.yes:
        will = [p for p, _s, why in plan if why is None]
        skipped = [(p, why) for p, _s, why in plan if why]
        say("  هيتمسح (%s):" % files_word(len(will)))
        for path, size, _why in plan:
            if _why is None:
                say("    %s  (%s)" % (path, human(size)))
        if skipped:
            say("  ومش هيتمسح (%s):" % files_word(len(skipped)))
            for path, why in skipped:
                say2("    - %s: %s" % (path, stored_text(why)),
                     "    - %s: %s" % (path, stored_text(why, "en")))
        say("")
        say("دي الخطة بس. مفيش أي حاجة اتمسحت.")
        say2("عشان تنفّذها: نفس الأمر ومعاه --yes",
             "to actually delete: the same command with --yes")
        if mode == "permanent":
            say2("  و--permanent معناها مسح نهائي: مفيش ترجيع بعد كده.",
                 "  and --permanent means a permanent delete: there is no undo after this.")
        say(READONLY_NOTE)
        return 0

    will = [p for p, _s, why in plan if why is None]
    if mode == "permanent":
        # السطر ده قبل التنفيذ مش بعده: اللي جاي ما بيرجعش، فلازم يتقال وهو لسه
        # قدامه، ومعه العدد.
        say2("  مسح نهائي: %s هتتشال دلوقت، ومفيش ترجيع بعد كده." % files_word(len(will)),
             "  permanent delete: %s will be removed now, and there is no undo after this."
             % en_files(len(will)))
    logfile = log_path("delete")
    handle = open_out(logfile, "w", encoding="utf-8")
    try:
        log_line(handle, {"log": "delete", "version": VERSION, "mode": mode,
                          "at": dt(time.time()), "restore": _restore_note(mode)})
        done = 0
        freed = 0
        failed = 0
        for path in targets:
            if not os.path.exists(path):
                say2("  مش موجود: %s" % path, "  not there: %s" % path)
                log_line(handle, {"path": path, "ok": False, "why": "not_found"})
                failed += 1
                continue
            if is_system_folder(path):
                say2("  ده فولدر نظام أو فولدر إعدادات مهم، مش همسحه: %s" % path,
                     "  that is a system folder or a folder that holds every program's settings, not deleting it: %s" % path)
                log_line(handle, {"path": path, "ok": False, "why": "system_folder"})
                failed += 1
                continue
            if inside(path, os.path.dirname(os.path.abspath(sys.argv[0]))) or \
                    os.path.abspath(path) == os.path.dirname(os.path.abspath(sys.argv[0])):
                say2("  ده الفولدر اللي عين نفسه شغال منه، مش همسحه: %s" % path,
                     "  that is the folder ain itself runs from, not deleting it: %s" % path)
                log_line(handle, {"path": path, "ok": False, "why": "program_folder"})
                failed += 1
                continue
            if is_drive_root(path):
                say2("  مش همسح درايف كامل: %s" % path,
                     "  not deleting a whole drive: %s" % path)
                log_line(handle, {"path": path, "ok": False, "why": "whole_drive"})
                failed += 1
                continue
            if os.path.abspath(path) == os.path.abspath(HOME) or inside(path, HOME) or inside(HOME, path):
                say2("  مش همسح فولدر بيانات عين أو أي حاجة حواليها: %s" % path,
                     "  not deleting ain's data folder or anything around it: %s" % path)
                log_line(handle, {"path": path, "ok": False, "why": "ain_data_folder"})
                failed += 1
                continue
            size = path_size(path)
            say("  %s  (%s، %s)" % (path, human(size), "فولدر" if os.path.isdir(path) else "ملف"))
            where = ""
            try:
                if mode == "permanent":
                    if os.path.isdir(path) and not os.path.islink(path):
                        shutil.rmtree(path)
                    else:
                        os.remove(path)
                else:
                    if os.name == "nt":
                        recycle_windows(path)
                    else:
                        where = recycle_linux(path)
            except Exception as exc:
                say("    فشل: %s" % str(exc)[:160])
                log_line(handle, {"path": path, "size": size, "mode": mode, "ok": False,
                                  "why": str(exc)[:200]})
                failed += 1
                continue
            ok = not os.path.exists(path)
            if not ok:
                failed += 1
                if os.name == "nt" and mode == "recycle":
                    say2("    المسح على ويندوز عن طريق سلة المحذوفات مش شغال هنا: الملف لسه موجود.",
                         "    Windows deletion through the Recycle Bin does not work here: the file is still there.")
            if ok:
                done += 1
                freed += size
            say2("    %s%s" % ("اتمسح" if ok else "لسه موجود بعد المحاولة",
                               (" — اتنقل لسلة المحذوفات: %s" % where) if where and ok else ""),
                 "    %s%s" % ("deleted" if ok else "still there after the attempt",
                              (" - moved to the Recycle Bin: %s" % where) if where and ok else ""))
            log_line(handle, {"path": path, "size": size, "mode": mode, "ok": ok,
                              "trash": where or None})
    finally:
        handle.close()
    say("")
    say("اتمسح فعلاً: %s، إجمالي %s." % (files_word(done), human(freed)))
    say("  المسار الكامل لكل حاجة اتشالت في اللوج: %s" % logfile)
    if mode == "recycle":
        say("  الترجيع: من سلة المحذوفات، والمسار الأصلي مكتوب في اللوج.")
    else:
        say("  ده مسح نهائي: مفيش ترجيع.")
    say("مافيش مسح لمجلد بيانات عين نفسه، ولا لدرايف كامل.")
    if failed:
        say2("  %d حاجة مااتمسحتش. التفاصيل فوق وفي اللوج." % failed,
             "  %d item(s) were not deleted. The details are above and in the log." % failed)
        return 2
    return 0


# ------------------------------------------------------------------ close
BLOCKED_EXES = {"explorer.exe", "csrss.exe", "winlogon.exe", "services.exe", "lsass.exe",
                "wininit.exe", "smss.exe", "dwm.exe", "svchost.exe", "system", "registry"}
WM_CLOSE = 0x0010


def list_windows():
    """كل النوافذ الظاهرة: المقبض، العملية، البرنامج، العنوان."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    out = []

    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        exe = ""
        handle = kernel32.OpenProcess(0x1000, False, pid.value)
        if handle:
            try:
                size = wintypes.DWORD(1024)
                path = ctypes.create_unicode_buffer(1024)
                if kernel32.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size)):
                    exe = os.path.basename(path.value)
            finally:
                kernel32.CloseHandle(handle)
        out.append({"hwnd": int(hwnd), "pid": int(pid.value), "exe": exe, "title": buf.value})
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return out


def cmd_close(args):
    if os.name != "nt":
        say("قفل البرامج على ويندوز بس. هنا مفيش نوافذ ويندوز أقفلها.")
        return 2
    words = [norm_ar(w) for w in args.target if w.strip()]
    words = [w for w in words if w]
    if not words:
        say("اكتب اسم البرنامج أو النافذة: ain do close chrome")
        return 2
    windows = list_windows() or []
    matches = []
    for win in windows:
        low_exe = norm_ar(win["exe"])
        low_title = norm_ar(win["title"])
        if args.pid:
            if win["pid"] == args.pid:
                matches.append(win)
            continue
        if all(w in low_exe or w in low_title for w in words):
            matches.append(win)
    say("عين: قفل")
    if args.pid:
        say("  بدوّر على العملية رقم: %d" % args.pid)
    else:
        say("  بدوّر على: %s" % " + ".join(args.target))
    say("")
    if not matches:
        say("  مفيش نافذة مفتوحة بالاسم ده. مفيش حاجة هتقفل.")
        if windows:
            say("  المفتوح دلوقت: %s" % "، ".join(sorted({w["exe"] for w in windows if w["exe"]})[:12]))
        say(READONLY_NOTE)
        return 0
    blocked = [w for w in matches if (w["exe"] or "").lower() in BLOCKED_EXES]
    if blocked:
        say("  دول مش هقفلهم، لأن قفلهم بيبوّظ الويندوز نفسه:")
        for win in blocked:
            say("    - %s (pid %d)" % (win["exe"], win["pid"]))
        matches = [w for w in matches if w not in blocked]
        say("")
    if not matches:
        say("  مفيش حاجة تانية اتطابقت. مفيش حاجة اتقفلت.")
        say(READONLY_NOTE)
        return 0
    if len(matches) > 1 and not args.pid and not args.all:
        say("  الاسم ده واقع على %s. مش هقفلهم كلهم من غير ما تقول أنهي واحد:"
            % files_word(len(matches)))
        for win in matches[: args.limit]:
            say("")
            say("    pid %-7d %-22s %s" % (win["pid"], win["exe"], win["title"][:60]))
        say("")
        say("  اقفل واحد بعينه: ain do close %s --pid %d" % (" ".join(args.target), matches[0]["pid"]))
        say("  أو كلهم: ain do close %s --all" % " ".join(args.target))
        say(READONLY_NOTE)
        return 0

    logfile = log_path("close")
    handle = open_out(logfile, "w", encoding="utf-8")
    try:
        log_line(handle, {"log": "close", "version": VERSION, "at": dt(time.time())})
        import ctypes
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        closed = 0
        for win in matches:
            say("  هقفل: %s (pid %d) — %s" % (win["exe"], win["pid"], win["title"][:70]))
            how = "WM_CLOSE"
            try:
                user32.PostMessageW(win["hwnd"], WM_CLOSE, 0, 0)
            except Exception as exc:
                how = "فشل إرسال WM_CLOSE: %s" % exc
            time.sleep(0.6)
            alive = any(w["pid"] == win["pid"] for w in (list_windows() or []))
            killed = False
            if alive and args.force:
                try:
                    subprocess.run(["taskkill", "/PID", str(win["pid"]), "/F"], capture_output=True)
                    killed = True
                    how += " ثم taskkill /F"
                    time.sleep(0.4)
                except Exception as exc:
                    how += " و taskkill فشل: %s" % exc
            alive = any(w["pid"] == win["pid"] for w in (list_windows() or []))
            # النتيجة كود مقفول: نضيف، أو بالإجبار، أو مقفلش. النص الحر اللي
            # في how بيفضل في اللوج للتشخيص وما بيتعرضش.
            if not alive:
                result = "close_forced" if killed else "close_clean"
            else:
                result = "close_failed"
            status = "اتقفل" if not alive else ("لسه شغال (رفض يقفل)" if how.startswith("WM_CLOSE") else "لسه شغال")
            if not alive:
                closed += 1
            say2("    النتيجة: %s" % status,
                 "    result: %s" % ("closed" if not alive else "still running"))
            # القفل النضيف ما بيقولش حاجة: هو اللي طلبه. الإجباري والفاشل
            # بيتقالوا، لأن الأول ممكن يضيّع شغل مش متحفظ والتاني معناه إنه لسه مفتوح.
            if result == "close_forced":
                say2("    اتقفل بالإجبار: العملية اتقتلت، وده ممكن يضيّع أي شغل مش متحفظ.",
                     "    closed by force: the process was killed, which can lose any unsaved work.")
            elif result == "close_failed":
                say2("    مش قادر أقفله. جرّب ain do close %s --force، أو اقفله من نفسه."
                     % " ".join(args.target),
                     "    I could not close it. Try ain do close %s --force, or close it yourself."
                     % " ".join(args.target))
            log_line(handle, {"exe": win["exe"], "pid": win["pid"], "title": win["title"],
                              "how": how, "result": result, "closed": not alive})
    finally:
        handle.close()
    say("")
    say("اتقفل فعلاً: %s من %s. اللوج: %s" % (files_word(closed), files_word(len(matches)), logfile))
    say("الترجيع مش ممكن: القفل مش بيتشال، بس البرنامج بيتفتح تاني عادي.")
    say(MOVE_NOTE)
    return 0


# ------------------------------------------------------------------ write
WRITE_PS = r"""
# F89: النص بييجي من البيئة. أي حاجة بعد -Command بتتحسب جزء من نص الأمر،
# فـparam() مايتعباش، والسكربت كان بياخد نص فاضي ويمسح الخانة ويقول إنه نجح.
$Text = $env:AIN_WRITE_TEXT
if ($null -eq $Text) { Write-Output 'no-text'; exit 2 }
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$el = [System.Windows.Automation.AutomationElement]::FocusedElement
if ($el -eq $null) { Write-Output 'nofocus'; exit 2 }
try {
  $vp = $el.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern)
  $vp.SetValue($Text)
  Start-Sleep -Milliseconds 120
  $read = $el.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).Current.Value
  if ($read -eq $Text) { Write-Output 'value-ok'; exit 0 }
  Write-Output ('value-mismatch:' + $read.Length); exit 3
} catch {
  Write-Output ('no-value-pattern:' + $_.Exception.Message); exit 4
}
"""


def foreground_hwnd():
    """مقبض النافذة اللي في المقدمة دلوقت. صفر على غير ويندوز."""
    if os.name != "nt":
        return 0
    try:
        import ctypes
        return int(ctypes.windll.user32.GetForegroundWindow() or 0)
    except Exception:
        return 0


# ---------------------------------------------------------------- keyboard
# أحجام صريحة، مش wintypes: wintypes.DWORD بيرجع 8 بايت على لينكس، فالحجم كان
# بيختلف بين المنصتين. SendInput بيرفض cbSize غلط، وINPUT لازم يكون 40 بايت
# على x64 و28 على 32 بت. والاتحاد لازم يشيل MOUSEINPUT، وهو أكبر عضو فيه:
# من غيره الحجم بيطلع 32 على x64.
class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_uint16), ("wScan", ctypes.c_uint16),
                ("dwFlags", ctypes.c_uint32), ("time", ctypes.c_uint32),
                ("dwExtraInfo", ctypes.c_void_p)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_int32), ("dy", ctypes.c_int32),
                ("mouseData", ctypes.c_uint32), ("dwFlags", ctypes.c_uint32),
                ("time", ctypes.c_uint32), ("dwExtraInfo", ctypes.c_void_p)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", ctypes.c_uint32), ("wParamL", ctypes.c_uint16),
                ("wParamH", ctypes.c_uint16)]


class INPUT(ctypes.Structure):
    """INPUT بتاع Win32، بنفس ترتيب الأعضاء اللي النظام بيستناه."""
    class _U(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]

    _anonymous_ = ("u",)
    _fields_ = [("type", ctypes.c_uint32), ("u", _U)]


def input_struct_size():
    """حجم INPUT اللي Win32 بيستناه، حسب عرض المؤشر."""
    return 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28


def send_unicode_char(ch, send=None):
    """بيبعت حرف واحد بـSendInput. بيرجع True لو اتبعت."""
    if send is None:
        if os.name != "nt":
            return False
        user32 = ctypes.WinDLL("user32", use_last_error=True)

        def send(inp):
            return user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))

    KEYEVENTF_UNICODE = 0x0004
    KEYEVENTF_KEYUP = 0x0002
    sent = 0
    for flags in (KEYEVENTF_UNICODE, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP):
        inp = INPUT(type=1)
        inp.ki = KEYBDINPUT(wVk=0, wScan=ord(ch), dwFlags=flags, time=0, dwExtraInfo=None)
        if send(inp):
            sent += 1
    return sent > 0


def type_into_window(text, expect_hwnd=0, get_foreground=None, send=None, pause=0.002):
    """بيكتب النص حرف حرف، وبيقف أول ما المقدمة تسيب النافذة اللي اتفقنا عليها.

    قبل كده الكيبورد كان بيبعت للنافذة اللي في المقدمة وقت البعت، فلو التركيز
    اتحرك في النص الكلام كان بيروح لنافذة تانية. دلوقت بنسأل قبل كل حرف، وبنقف.
    بيرجع (عدد الحروف اللي اتبعتت، السبب). السبب فاضي يعني النص كله اتبعت.
    """
    get_foreground = get_foreground or foreground_hwnd
    send = send or send_unicode_char
    if expect_hwnd and get_foreground() != expect_hwnd:
        return 0, "no_focus"
    sent = 0
    for ch in text:
        if expect_hwnd and get_foreground() != expect_hwnd:
            return sent, "focus_changed"
        if send(ch):
            sent += 1
        if pause:
            time.sleep(pause)
    return sent, ""


def send_unicode_keys(text):
    """كيبورد: بيكتب النص حرف حرف عن طريق SendInput. بيرجع True لو بعت."""
    sent, _why = type_into_window(text)
    return sent > 0


def write_ps_call(text):
    """(الأمر، البيئة) لكتابة النص في الخانة اللي عليها التركيز.

    النص بيمشي في متغيّر بيئة، مش بعد -Command: كل اللي بعد -Command بيتحسب
    جزء من نص الأمر، فالسكربت كان بياخد نص فاضي.
    """
    env = dict(os.environ)
    env["AIN_WRITE_TEXT"] = text
    return (["powershell", "-NoProfile", "-NonInteractive", "-Command", WRITE_PS], env)


def detail_words(detail):
    """(عربي، إنجليزي) لتفصيل الكتابة، والرقم بيتقال بالوحدة الصح في اللغتين.

    اللوج بيخزن كود ("focus_changed:4")، مش جملة: الجملة المخزنة بلغة واحدة
    كانت بتطلع نص إنجليزي جوه سطر عربي. اللوجات القديمة فيها الجملة الكاملة،
    وبتتفهم برضه.
    """
    raw = str(detail or "")
    code, _, rest = raw.partition(":")
    if code == "focus_changed" and rest.strip().isdigit():
        n = int(rest)
        return ("التركيز اتحرك بعد %d حرف" % n,
                "the focus moved after %d characters" % n)
    if code == "value_mismatch" and rest.strip().isdigit():
        n = int(rest)
        return ("اللي في الخانة مش اللي بعته (%d حرف)" % n,
                "what is in the field is not what I sent (%d characters)" % n)
    m = re.match(r"^focus_changed after (\d+) characters$", raw)
    if m:
        n = int(m.group(1))
        return ("التركيز اتحرك بعد %d حرف" % n,
                "the focus moved after %d characters" % n)
    if not raw:
        return ("سبب مش معروف", "no reason recorded")
    return (stored_text(raw), stored_text(raw, "en"))


def cmd_write(args):
    text = " ".join(args.text) if isinstance(args.text, list) else args.text
    if not text:
        say("اكتب النص: ain do write \"كلام يتكتب\"")
        return 2
    say("عين: كتابة في النافذة اللي في المقدمة")
    if os.name != "nt":
        say2("  الكتابة في نوافذ ويندوز على ويندوز بس.",
             "  typing into windows is Windows only.")
        say2("  مفيش حاجة اتكتبت.", "  nothing was written.")
        return 2
    win = None
    try:
        import ain_live
        win = ain_live.window_now()
    except Exception:
        pass
    expect = int((win or {}).get("hwnd") or 0)
    if win:
        say("  النافذة: %s — %s" % (win.get("exe", "؟"), (win.get("title") or "")[:70]))
    say("  النص: %s" % text[:120])
    # تشغيل الأمر نفسه بياخد التركيز للكونسول، فالخانة اللي هو عايز يكتب فيها
    # مش في المقدمة وقت الكتابة. بنستنى ثانيتين وبنقول له، بدل ما نكتب في اللي
    # كان في المقدمة بالغلط. --after 0 بيقفل الانتظار.
    wait = getattr(args, "after", None)
    if wait is None:
        # خمس ثواني على شاشة حقيقية: النافذة اللي شغّلت الأمر (كونسول أو Run) هي
        # اللي بتاخد التركيز، فلازم تفضل مفتوحة وهو بيضغط في الخانة اللي عايزها.
        wait = 5 if sys.stdout.isatty() else 0
    if wait > 0:
        say2("  هستنى %d ثانية: حط المؤشر في الخانة اللي عايز النص فيها دلوقت." % wait,
             "  waiting %d seconds: put the cursor in the field you want the text in now." % wait)
        for left in range(wait, 0, -1):
            say("    %d" % left)
            sys.stdout.flush()
            time.sleep(1)
    say("")
    logfile = log_path("write")
    handle = open_out(logfile, "w", encoding="utf-8")
    try:
        log_line(handle, {"log": "write", "version": VERSION, "at": dt(time.time()),
                          "window": win, "chars": len(text)})

        how = None
        ok = False
        detail = ""
        partial = None   # (اللي دخل، الطول الكامل) لو التركيز اتحرك في النص
        try:
            args, env = write_ps_call(text)
            res = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                                 errors="replace", timeout=40, env=env)
            out = (res.stdout or "").strip()
            if out == "value-ok":
                ok, how, detail = True, "uia_value", "value_ok"
            elif out in ("no-text", "nofocus"):
                # السكربت بيقول السبب بكلمة واحدة، وبنخزن الكود بتاعها.
                detail = "no_text" if out == "no-text" else "no_focus"
            elif out.startswith("value-mismatch:"):
                detail = "value_mismatch:" + out.split(":", 1)[1]
            elif out.startswith("no-value-pattern:"):
                detail = "no_value_pattern:" + out.split(":", 1)[1]
            else:
                detail = out[:200]
        except Exception as exc:
            detail = str(exc)[:200]

        if not ok:
            say2("  UI Automation مقدرش يحط النص (%s)." % detail_words(detail)[0],
                 "  UI Automation could not put the text in (%s)." % detail_words(detail)[1])
            # F57: الكيبورد بيكتب للنافذة اللي في المقدمة وقت البعت، فبنتأكد إنها
            # هي هي النافذة اللي اتسجلت، وبنقف أول ما التركيز يتحرك بدل ما النص
            # يروح لنافذة تانية. اللي دخل بيقول كام حرف دخل، مش "اتبعت".
            if expect and foreground_hwnd() != expect:
                how = "none"
                detail = "no_focus"
                say2("  النافذة اللي في المقدمة اتغيرت، فمفيش حاجة اتكتبت. مش هبعت النص لنافذة مش عارفها.",
                     "  the window in front changed, so nothing was typed. I will not send text to a window I do not know.")
            else:
                say2("  بجرب الكيبورد (SendInput)...", "  trying the keyboard (SendInput)...")
                sent, why = type_into_window(text, expect)
                if why == "focus_changed":
                    how = "keyboard"
                    partial = (sent, len(text))
                    detail = "focus_changed:%d" % sent
                    say2("  التركيز اتحرك من النافذة بعد %d حرف، فوقفت علشان مابعتش الباقي لنافذة تانية." % sent,
                         "  the focus left the window after %d characters, so I stopped instead of sending the rest to another window." % sent)
                    say2("  اللي اتكتب ناقص: %s" % text[:sent],
                         "  what went in, incomplete: %s" % text[:sent])
                elif sent:
                    how = "keyboard"
                    detail = "sent_by_keyboard"
                    say2("  اتبعت. الحقيقة: مش قادر أتأكد إن النص دخل فعلاً.",
                         "  sent. The honest part: I cannot confirm the text went in.")
                else:
                    how = "none"
                    detail = "uia_failed_keyboard_failed"
                    say2("  الكيبورد كمان فشل. النص مش اتكتب.",
                         "  the keyboard failed too. The text was not written.")

        log_line(handle, {"how": how, "ok": ok, "detail": detail})
    finally:
        handle.close()
    say("")
    # F57: الكتابة الناقصة ما تتقالش "اتبعت". اللي دخل معروف بالعدد، والخلاصة
    # كانت بتقول "اتبعت" على 2 حرف من 11.
    if partial:
        say2("النص دخل ناقص: %d من %d حرف، والباقي مااتبعتش." % partial,
             "text went in incomplete: %d of %d characters, and the rest was not sent." % partial)
    elif ok:
        say2("اتكتب عن طريق %s، ومتأكد منه." % stored_text(how),
             "written with %s, and verified." % stored_text(how, "en"))
    elif how == "keyboard":
        say2("اتبعت عن طريق %s، بس مش متأكد إنه دخل. شوف بعينك." % stored_text(how),
             "sent with %s, but not verified. Look at it yourself." % stored_text(how, "en"))
    else:
        say2("النص مش اتكتب. السبب: %s" % detail_words(detail)[0],
             "the text was not written. Reason: %s" % detail_words(detail)[1])
    say("اللوج: %s" % logfile)
    # النافذة اللي النص اتبعت لها فعلًا، مش اللي كنا بنستهدفها بس: لو الكونسول
    # خد التركيز واتقفل، "مفيش حاجة حصلت" هي نفس الإحساس، والسطر ده بيفرّق.
    landed = None
    try:
        import ain_live as _live
        landed = _live.window_now()
    except Exception:
        landed = None
    if landed:
        say2("  النص اتبعت للنافذة اللي كانت في المقدمة: %s — %s"
             % (landed.get("exe", "؟"), (landed.get("title") or "")[:60]),
             "  the text was sent to the window in front: %s - %s"
             % (landed.get("exe", "?"), (landed.get("title") or "")[:60]))
    say(WRITE_NOTE)
    return 0 if ok else 1


# ------------------------------------------------------------------ cli
def add_subcommands(sub):
    p = sub.add_parser("do", help="أوامر بتعمل حاجة: ترتيب، تقرير، فتح، بحث عن ملف")
    dsub = p.add_subparsers(dest="action")

    q = dsub.add_parser("organize", help="يرتّب ملفات فولدر في _organized حسب النوع والسنة")
    q.add_argument("folder")
    q.add_argument("--by", default="type-year", choices=["type-year", "type", "year"],
                   help="التقسيمة (افتراضي: نوع ثم سنة)")
    q.add_argument("--yes", action="store_true", help="نفّذ الخطة (من غيره بيوقف بعد الخطة)")
    q.set_defaults(func=cmd_organize)

    q = dsub.add_parser("report", help="تقرير بالعربي عن فولدر")
    q.add_argument("folder")
    q.add_argument("--save", action="store_true", help="احفظ التقرير في فولدر بيانات عين")
    q.set_defaults(func=cmd_report)

    q = dsub.add_parser("open", help="يلاقي ملف بالاسم ويفتحه بالبرنامج الافتراضي")
    q.add_argument("name", nargs="+")
    q.add_argument("--pick", type=int, default=0, help="اختار رقم من القايمة")
    q.add_argument("--limit", type=int, default=10)
    q.set_defaults(func=cmd_open)

    q = dsub.add_parser("find", help="يدوّر عن ملف بالاسم وفي نص الذاكرة")
    q.add_argument("words", nargs="+")
    q.add_argument("--limit", type=int, default=8)
    q.set_defaults(func=cmd_find)

    q = dsub.add_parser("delete", help="يمسح ملفات أو فولدرات — سلة المحذوفات افتراضيًا، و--permanent مفيش ترجيع بعده")
    q.add_argument("paths", nargs="+")
    q.add_argument("--permanent", action="store_true", help="مسح نهائي بدل سلة المحذوفات")
    q.add_argument("--yes", action="store_true", help="نفّذ المسح (من غيره بيوقف بعد الخطة)")
    q.set_defaults(func=cmd_delete)

    q = dsub.add_parser("close", help="يقفل برنامج أو نافذة بالاسم، أو بالـ pid")
    q.add_argument("target", nargs="+", help="اسم البرنامج أو النافذة")
    q.add_argument("--pid", type=int, default=0, help="اقفل العملية دي بعينها")
    q.add_argument("--all", action="store_true", help="اقفل كل اللي اتطابق")
    q.add_argument("--force", action="store_true", help="لو رفض يقفل، اقفله بالإجبار")
    q.add_argument("--limit", type=int, default=10)
    q.set_defaults(func=cmd_close)

    q = dsub.add_parser("write", help="يكتب نص في النافذة اللي في المقدمة")
    q.add_argument("text", nargs="+")
    q.add_argument("--after", type=int, default=None,
                   help="استنى كام ثانية قبل ما يكتب، عشان تحط الخانة في المقدمة")
    q.set_defaults(func=cmd_write)

    q = dsub.add_parser("undo", help="يرجّع ملفات حركة ترتيب مكانها من اللوج")
    q.add_argument("log")
    q.add_argument("--yes", action="store_true", help="نفّذ الترجيع")
    q.set_defaults(func=cmd_undo)

    q = dsub.add_parser("logs", help="لوجات الحركة اللي حصلت")
    q.add_argument("--limit", type=int, default=10)
    q.set_defaults(func=cmd_logs)


def main(argv=None):
    from ain_core import setup_stdout
    setup_stdout()
    import argparse
    p = argparse.ArgumentParser(prog="ain do")
    sub = p.add_subparsers(dest="cmd")
    add_subcommands(sub)
    args = p.parse_args(argv)
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
