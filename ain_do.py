#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""عين (ain) - الإيد.

أوامر بتحرّك حاجات جوه الفولدر اللي إنت بتسميه بس:
organize / report / open / find، ومعاهم undo و logs عشان ترجع أي حركة.

القواعد اللي ماسكة الأوامر دي:
- كل أمر بيقول هيعمل إيه الأول، وبعدين يعمله، وبعدين يقول عمل إيه.
- أي أمر بيحرّك أو بيكتب محتاج --yes. من غيره بيوقف بعد الخطة وما بيلمسش حاجة.
- مفيش مسح خالص: الترتيب بينقل جوه فولدر اسمه _organized، وكل حركة بتتكتب في لوج.
- لو حصلت مشكلة في النص، بيقول اتحرك إيه وفاضل إيه وإزاي ترجع.
"""

import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import time
from datetime import datetime

from ain_core import (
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
)

LOG_DIR = os.path.join(HOME, "logs")
REPORT_DIR = os.path.join(HOME, "reports")
ORGANIZED = "_organized"
MAX_SCAN = 20000

MOVE_NOTE = ("الأداة دي بتحرّك ملفات جوه الفولدر اللي إنت سميته بس: "
             "ما بتمسحش أي ملف، وما بتعدّلش محتوى أي ملف، وكل حركة مكتوبة في لوج تقدر ترجعها.")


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


def log_path(kind):
    os.makedirs(LOG_DIR, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return os.path.join(LOG_DIR, "%s-%s.jsonl" % (kind, stamp))


def log_line(handle, record):
    handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    handle.flush()
    os.fsync(handle.fileno())


def read_log(path):
    header, moves = None, []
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
                if "src" in rec:
                    moves.append(rec)
                else:
                    header = rec
    except OSError as e:
        say("مقدرتش أقرا اللوج: %s" % e)
        return None, []
    return header, moves


# ------------------------------------------------------------------ organize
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
    scanned_at, index = index_info()
    found, skipped = loose_files(folder)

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

    plan = []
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
            parts.append(type_of(name))
        if by in ("year", "type-year"):
            parts.append(year_of(mtime))
        target_dir = os.path.join(folder, *parts)
        plan.append({
            "src": path, "name": name, "dir": target_dir,
            "s": size, "m": mtime, "index": from_index,
        })

    total = sum(p["s"] for p in plan)
    new_dirs = sorted({p["dir"] for p in plan if not os.path.isdir(p["dir"])})

    say("الخطة: %s هتتحرك، إجمالي %s." % (files_word(len(plan)), human(total)))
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
        handle = open(logfile, "w", encoding="utf-8")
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
def cmd_undo(args):
    logfile = os.path.abspath(os.path.expanduser(args.log))
    if not os.path.isfile(logfile):
        say("مفيش لوج بالمسار ده: %s" % logfile)
        say("اللوجات في: %s   (ain do logs)" % LOG_DIR)
        return 2
    header, moves = read_log(logfile)
    if header is None:
        say("اللوج ده مش مقروء أو مش بتاع عين.")
        return 2
    done = [m for m in moves if m.get("ok")]
    say("عين: ترجيع حركة")
    say("  اللوج: %s" % logfile)
    say("  الحركة الأصلية: %s في %s" % (header.get("log", "؟"), header.get("at", "؟")))
    say("")
    if not done:
        say("اللوج ده مفيهوش أي حركة ناجحة، فمفيش حاجة ترجع.")
        say(READONLY_NOTE)
        return 0

    plan, missing, taken = [], [], []
    for m in done:
        src, dst = m["src"], m["dst"]
        if not os.path.exists(dst):
            missing.append(m)
            continue
        plan.append((dst, src, m))
        if os.path.exists(src):
            taken.append(m)

    say("الخطة: %s هترجع مكانها." % files_word(len(plan)))
    for dst, src, m in plan:
        note = "  (الاسم الأصلي بقى مشغول، فهيرجع باسم زيادة)" if os.path.exists(src) else ""
        say("  %s" % os.path.basename(dst))
        say("    → %s%s" % (src, note))
    if missing:
        say("")
        say("  %s من اللي في اللوج مش موجود في مكانه الجديد، فمش هيتلمس." % files_word(len(missing)))
    say("")
    if not args.yes:
        say("دي الخطة بس. مفيش أي ملف رجع.")
        say("عشان ترجّع فعلاً: نفس الأمر ومعاه --yes")
        say(READONLY_NOTE)
        return 0

    back, failed = [], []
    for dst, src, m in plan:
        try:
            os.makedirs(os.path.dirname(src), exist_ok=True)
            target = unique_target(src)
            shutil.move(dst, target)
            if os.path.exists(target):
                back.append((m, target))
            else:
                failed.append((m, "الملف مش موجود بعد الترجيع"))
                break
        except Exception as e:
            failed.append((m, str(e)))
            break

    say("")
    say("رجع مكانه: %s." % files_word(len(back)))
    if failed:
        m, why = failed[0]
        say("وقف عند: %s — %s" % (os.path.basename(m["dst"]), why))
        say("اللي رجع: %s. اللي لسه: %s." % (files_word(len(back)), files_word(len(plan) - len(back))))
        say(MOVE_NOTE)
        return 1
    empty = [os.path.dirname(m["dst"]) for m, _ in back]
    left = sorted({d for d in empty if os.path.isdir(d) and not os.listdir(d)})
    if left:
        say("فولدرات فاضية فضلت من الترتيب (مش بتمسح لوحدها):")
        for d in left:
            say("  %s" % d)
    say("كل الملفات اللي في اللوج رجعت مكانها، ونفس الأسماء.")
    say(MOVE_NOTE)
    return 0


# ------------------------------------------------------------------ logs
def cmd_logs(args):
    say("عين: لوجات الحركة")
    if not os.path.isdir(LOG_DIR):
        say("  مفيش أي حركة اتسجلت لسه. أول ترتيب بيعمل لوج هنا: %s" % LOG_DIR)
        say(READONLY_NOTE)
        return 0
    names = sorted([n for n in os.listdir(LOG_DIR) if n.endswith(".jsonl")], reverse=True)
    if not names:
        say("  مفيش أي حركة اتسجلت لسه.")
        say(READONLY_NOTE)
        return 0
    for name in names[: args.limit]:
        path = os.path.join(LOG_DIR, name)
        header, moves = read_log(path)
        ok = sum(1 for m in moves if m.get("ok"))
        say("")
        say("  %s" % name)
        say("    %s — %s، اتحرك %s من %s"
            % (header.get("log", "؟") if header else "؟",
               header.get("at", "؟") if header else "؟",
               files_word(ok), files_word(len(moves))))
        if header and header.get("folder"):
            say("    الفولدر: %s" % header["folder"])
        say("    ترجيع: ain do undo \"%s\" --yes" % path)
    if len(names) > args.limit:
        say("")
        say("  و%d لوج غيرهم." % (len(names) - args.limit))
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
    for label, (count, size) in sorted(by_type.items(), key=lambda kv: -kv[1][1])[:8]:
        add("  %s: %s، %s (%.0f%%)" % (label, files_word(count), human(size),
                                        100.0 * size / total if total else 0))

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
        with open(path, "w", encoding="utf-8") as f:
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
                score = sum(norm.count(w) for w in words)
                if best is None or score > best[0]:
                    best = (score, idx, line.strip())
        if best:
            slot = scored.setdefault(entry["source"], [0, best[1], best[2], entry])
            slot[0] += best[0]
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
