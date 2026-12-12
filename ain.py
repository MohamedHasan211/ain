#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""عين (ain) - طبقة الحس على اللابتوب.

بتقرا بس. ما بتمسحش، وما بتنقلش، وما بتعدلش أي ملف بره فولدر بياناتها.
"""

import argparse
import hashlib
import json
import os
import stat
import sys
import time
from datetime import datetime, timedelta

VERSION = "1.0.0"

HOME = os.environ.get("AIN_HOME") or os.path.join(os.path.expanduser("~"), ".ain")
CONFIG_PATH = os.path.join(HOME, "config.json")
INDEX_PATH = os.path.join(HOME, "index.json")
PREV_PATH = os.path.join(HOME, "index.prev.json")
HASHES_PATH = os.path.join(HOME, "hashes.json")

SKIP_DIR_NAMES = {
    "windows", "program files", "program files (x86)", "programdata", "appdata",
    "node_modules", "$recycle.bin", "system volume information", "windows.old",
    "recovery", "perflogs", "__pycache__", "site-packages", ".git",
}
SKIP_DIR_SUFFIXES = ("~",)
HASH_DEFAULT_MB = 8
READONLY_NOTE = "الأداة دي بتقرا بس: ما بتمسحش وما بتنقلش وما بتعدلش أي ملف بره فولدر بياناتها."


# ---------------------------------------------------------------- output helpers
def setup_stdout():
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
            ctypes.windll.kernel32.SetConsoleCP(65001)
        except Exception:
            pass
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def human(n):
    if n is None:
        return "؟"
    units = ["بايت", "كيلو", "ميجا", "جيجا", "تيرا"]
    v = float(n)
    i = 0
    while v >= 1024 and i < len(units) - 1:
        v /= 1024.0
        i += 1
    if i == 0:
        return "%d %s" % (int(v), units[i])
    return "%.1f %s" % (v, units[i])


def human_count(n, singular, plural, dual=None):
    if n == 1:
        return "ملف واحد" if singular == "ملف" else singular
    if n == 2 and dual:
        return dual
    if n <= 10:
        return "%d %s" % (n, plural)
    return "%d %s" % (n, plural)


def files_word(n):
    if n == 1:
        return "ملف واحد"
    if n == 2:
        return "ملفين"
    if n <= 10:
        return "%d ملفات" % n
    return "%d ملف" % n


def dirs_word(n):
    if n == 1:
        return "فولدر واحد"
    if n == 2:
        return "فولدرين"
    if n <= 10:
        return "%d فولدرات" % n
    return "%d فولدر" % n


def zero_ok(n):
    return "ولا ملف" if n == 0 else files_word(n)


def groups_word(n):
    if n == 1:
        return "مجموعة واحدة"
    if n == 2:
        return "مجموعتين"
    if n <= 10:
        return "%d مجموعات" % n
    return "%d مجموعة" % n


def dt(ts):
    try:
        return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return "؟"


def ago(ts):
    delta = time.time() - ts
    if delta < 90:
        return "من أقل من دقيقة"
    minutes = delta / 60.0
    if minutes < 60:
        return "من %d دقيقة" % int(minutes)
    hours = minutes / 60.0
    if hours < 24:
        return "من %d ساعة" % int(hours)
    days = int(hours / 24)
    if days == 1:
        return "من يوم"
    return "من %d أيام" % days


def elapsed_word(seconds):
    if seconds < 60:
        return "%.1f ثانية" % seconds
    minutes = int(seconds // 60)
    rest = int(seconds % 60)
    return "%d دقيقة و%d ثانية" % (minutes, rest)


def say(line=""):
    print(line)
    sys.stdout.flush()


def guard_write(path):
    """كل كتابة لازم تكون جوه فولدر بيانات الأداة."""
    root = os.path.abspath(HOME)
    target = os.path.abspath(path)
    if os.path.commonpath([root, target]) != root:
        raise RuntimeError("محاولة كتابة بره فولدر البيانات اترفضت: %s" % target)


def write_json(path, data):
    guard_write(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except Exception:
        return default


# ---------------------------------------------------------------- config
def default_config():
    home = os.path.expanduser("~")
    return {
        "version": 1,
        "roots": [home],
        "hash_max_mb": HASH_DEFAULT_MB,
        "created": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "note": "زوّد أي درايف أو فولدر في roots. كل حاجة بترجع للفولدر ده.",
    }


def load_config():
    cfg = read_json(CONFIG_PATH)
    if cfg is None:
        cfg = default_config()
        write_json(CONFIG_PATH, cfg)
    cfg.setdefault("roots", [])
    cfg.setdefault("hash_max_mb", HASH_DEFAULT_MB)
    return cfg


# ---------------------------------------------------------------- scanning
HIDDEN_ATTR = 0x2


def has_hidden_attr(st):
    return bool(getattr(st, "st_file_attributes", 0) & HIDDEN_ATTR)


def skip_dir_reason(name):
    low = name.lower()
    if low in SKIP_DIR_NAMES:
        return "فولدر مستثنى بالاسم (%s)" % name
    if low.startswith("."):
        return "فولدر مخفي (%s)" % name
    for suf in SKIP_DIR_SUFFIXES:
        if low.endswith(suf):
            return "نسخة مؤقتة (%s)" % name
    return None


def hash_file(path, limit_bytes):
    h = hashlib.blake2b(digest_size=20)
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


def scan(roots, hash_max_bytes, hash_cache, verbose=True):
    files = {}
    skipped = []
    total_bytes = 0
    started = time.time()
    last_report = started
    seen_dirs = 0
    excluded_dirs = 0
    hidden_files = 0
    progress_shown = False
    walked_roots = []
    missing_roots = []

    for root in roots:
        root = os.path.abspath(os.path.expanduser(root))
        if not os.path.isdir(root):
            missing_roots.append(root)
            continue
        walked_roots.append(root)
        stack = [(root, 0)]
        while stack:
            current, depth = stack.pop()
            try:
                entries = list(os.scandir(current))
            except PermissionError:
                skipped.append([current, "الويندوز رفض القراءة (صلاحيات)"])
                continue
            except OSError as exc:
                skipped.append([current, "مقدرتش أقرا: %s" % exc.strerror or str(exc)])
                continue
            seen_dirs += 1
            for entry in entries:
                try:
                    if entry.is_dir(follow_symlinks=False):
                        reason = skip_dir_reason(entry.name)
                        if reason:
                            excluded_dirs += 1
                            continue
                        try:
                            if has_hidden_attr(entry.stat(follow_symlinks=False)):
                                excluded_dirs += 1
                                continue
                        except OSError:
                            pass
                        stack.append((entry.path, depth + 1))
                        continue
                    if not entry.is_file(follow_symlinks=False):
                        continue
                except OSError:
                    skipped.append([entry.path, "مقدرتش أقرا بيانات الملف"])
                    continue
                try:
                    st = entry.stat(follow_symlinks=False)
                except OSError:
                    skipped.append([entry.path, "مقدرتش أقرا بيانات الملف"])
                    continue
                if has_hidden_attr(st):
                    hidden_files += 1
                    continue
                size = st.st_size
                mtime = int(st.st_mtime)
                digest = None
                cached = hash_cache.get(entry.path)
                if size <= hash_max_bytes:
                    if cached and cached[0] == size and cached[1] == mtime:
                        digest = cached[2]
                    else:
                        try:
                            digest = hash_file(entry.path, hash_max_bytes)
                        except PermissionError:
                            digest = None
                        except OSError:
                            digest = None
                files[entry.path] = {"s": size, "m": mtime, "h": digest}
                total_bytes += size
            if verbose and (time.time() - last_report) > 2.0:
                last_report = time.time()
                progress_shown = True
                sys.stdout.write("\r  ... جارٍ العد: %s في %s"
                                 % (files_word(len(files)), dirs_word(seen_dirs)))
                sys.stdout.flush()
    if verbose and progress_shown:
        sys.stdout.write("\r" + " " * 70 + "\r")
        sys.stdout.flush()
    return {
        "files": files,
        "skipped": skipped,
        "total_bytes": total_bytes,
        "dirs": seen_dirs,
        "roots": walked_roots,
        "missing_roots": missing_roots,
        "excluded_dirs": excluded_dirs,
        "hidden_files": hidden_files,
        "duration": time.time() - started,
    }


# ---------------------------------------------------------------- commands
def ask_roots_first_run(home):
    say("دي أول مرة لعين على الجهاز ده، فمفيش مسارات متسجلة.")
    say("  اكتب مسار أو أكتر مفصولين بفاصلة. مثال: %s  أو  D:\\" % home)
    say("  لو سيبتها فاضية هستخدم فولدر المستخدم: %s" % home)
    try:
        answer = input("المسارات: ").strip()
    except (EOFError, KeyboardInterrupt):
        answer = ""
    say("")
    if not answer:
        return [home]
    parts = [p.strip().strip('"') for p in answer.replace("،", ",").split(",") if p.strip()]
    return parts or [home]


def cmd_index(args):
    existed = os.path.exists(CONFIG_PATH)
    cfg = load_config()
    if not args.roots and not existed and sys.stdin.isatty():
        chosen = ask_roots_first_run(os.path.expanduser("~"))
        cfg["roots"] = chosen
        write_json(CONFIG_PATH, cfg)
        say("اتحفظت في %s" % CONFIG_PATH)
        say("تقدر تزوّد بعدين: ain roots add \"D:\\\"")
        say("")
    roots = list(args.roots) if args.roots else list(cfg["roots"])
    if not roots:
        say("مفيش أي مسار مظبوط في %s" % CONFIG_PATH)
        say("شغّل: ain roots add \"D:\\\"   أو: ain index \"D:\\\"")
        return 2
    hash_max = int(cfg.get("hash_max_mb", HASH_DEFAULT_MB)) * 1024 * 1024

    say("عين بيفهرس دلوقت. قراءة بس.")
    say("  المسارات: %s" % "، ".join(roots))
    say("  البصمة بتتحسب للملفات لحد %s بس، والباقي بالاسم والحجم والتاريخ."
        % human(hash_max))

    old_index = read_json(INDEX_PATH)
    hash_cache = read_json(HASHES_PATH, {}) or {}
    result = scan(roots, hash_max, hash_cache, verbose=True)

    new_cache = {}
    for path, info in result["files"].items():
        if info["h"]:
            new_cache[path] = [info["s"], info["m"], info["h"]]

    if old_index:
        write_json(PREV_PATH, old_index)
    now = time.time()
    index = {
        "version": 1,
        "scanned_at": now,
        "scanned_at_text": datetime.fromtimestamp(now).strftime("%Y-%m-%d %H:%M:%S"),
        "duration": result["duration"],
        "roots": result["roots"],
        "missing_roots": result["missing_roots"],
        "files": result["files"],
        "skipped": result["skipped"],
        "file_count": len(result["files"]),
        "total_bytes": result["total_bytes"],
        "dirs": result["dirs"],
        "hashed_count": len(new_cache),
    }
    write_json(INDEX_PATH, index)
    write_json(HASHES_PATH, new_cache)

    say("خلصت في %s." % elapsed_word(result["duration"]))
    say("  شفت %s في %s." % (files_word(index["file_count"]), dirs_word(result["dirs"])))
    say("  الحجم الكلي: %s." % human(index["total_bytes"]))
    if index["hashed_count"] == index["file_count"]:
        say("  البصمة اتحسبت لكل الملفات.")
    else:
        say("  البصمة اتحسبت لـ %s، والباقي (%s) اتساب بالاسم والحجم والتاريخ."
            % (files_word(index["hashed_count"]),
               files_word(index["file_count"] - index["hashed_count"])))
    if result["excluded_dirs"]:
        say("  استثنيت %s بالاسم (ويندوز، البرامج، AppData، node_modules، وأي فولدر مخفي)."
            % dirs_word(result["excluded_dirs"]))
    if result["hidden_files"]:
        say("  واستثنيت %s مخفي." % files_word(result["hidden_files"]))
    if result["missing_roots"]:
        say("  مسارات مش موجودة (اتخطيت): %s" % "، ".join(result["missing_roots"]))
    if result["skipped"]:
        n_skip = len(result["skipped"])
        if n_skip == 1:
            say("  فولدر واحد مقدرتش أقراه. مش اتخطيته في السر:")
        else:
            say("  %s مقدرتش أقراها. مش اتخطيتها في السر:" % dirs_word(n_skip))
        for path, reason in result["skipped"][:15]:
            say("    - %s  (%s)" % (path, reason))
        if len(result["skipped"]) > 15:
            say("    و%s غيرهم. القايمة الكاملة في: %s"
                % (dirs_word(len(result["skipped"]) - 15), INDEX_PATH))
    else:
        say("  كل فولدر في المسارات دي اتقرا من غير مشاكل.")
    if old_index:
        say("  الفهرسة اللي قبلها محفوظة، و`ain changes` بيقارن بيها.")
    else:
        say("  دي أول فهرسة، فمفيش حاجة تتقارن بيها لسه.")
    say("  البيانات: %s" % HOME)
    say(READONLY_NOTE)
    return 0


def _split_changes(prev_files, cur_files):
    prev_paths = set(prev_files)
    cur_paths = set(cur_files)
    deleted = sorted(prev_paths - cur_paths)
    added = sorted(cur_paths - prev_paths)
    grown, shrunk, touched, modified = [], [], [], []
    for path in sorted(prev_paths & cur_paths):
        a, b = prev_files[path], cur_files[path]
        if b["s"] > a["s"]:
            grown.append((path, a["s"], b["s"]))
        elif b["s"] < a["s"]:
            shrunk.append((path, a["s"], b["s"]))
        elif a["m"] != b["m"]:
            if a.get("h") and b.get("h") and a["h"] != b["h"]:
                modified.append(path)
            else:
                touched.append(path)

    deleted_by_hash, added_by_hash = {}, {}
    for path in deleted:
        h = prev_files[path].get("h")
        if h:
            deleted_by_hash.setdefault(h, []).append(path)
    for path in added:
        h = cur_files[path].get("h")
        if h:
            added_by_hash.setdefault(h, []).append(path)

    moved, moved_from, moved_to = [], set(), set()
    for h, from_paths in deleted_by_hash.items():
        to_paths = added_by_hash.get(h)
        if to_paths and len(from_paths) == 1 and len(to_paths) == 1:
            moved.append((from_paths[0], to_paths[0]))
            moved_from.add(from_paths[0])
            moved_to.add(to_paths[0])

    real_deleted = [p for p in deleted if p not in moved_from]
    real_added = [p for p in added if p not in moved_to]
    return real_added, real_deleted, moved, grown, shrunk, touched, modified


def cmd_changes(args):
    cur = read_json(INDEX_PATH)
    prev = read_json(PREV_PATH)
    if not cur:
        say("مفيش فهرسة لسه. شغّل: ain index")
        return 2
    if not prev:
        say("مفيش فهرسة قديمة تتقارن. الفهرسة اللي عندي من %s، وشغّل `ain index` تاني "
            "وبعدها `ain changes`." % cur["scanned_at_text"])
        return 2

    added, deleted, moved, grown, shrunk, touched, modified = _split_changes(
        prev["files"], cur["files"])
    total = len(added) + len(deleted) + len(moved) + len(grown) + len(shrunk) + len(modified)
    if total:
        say("التغييرات بين فهرسة %s وفهرسة %s: %s."
            % (prev["scanned_at_text"], cur["scanned_at_text"], files_word(total)))
    else:
        say("مفيش أي تغيير بين فهرسة %s وفهرسة %s."
            % (prev["scanned_at_text"], cur["scanned_at_text"]))

    if moved:
        say("")
        say("اتنقل (%s):" % files_word(len(moved)))
        for old, new in moved:
            say("  %s" % old)
            say("      -> %s" % new)
            say("      نفس البصمة بالظبط، فالملف هو هو بس مكانه اتغير.")
    if deleted:
        say("")
        say("اتمسح (%s):" % files_word(len(deleted)))
        for path in deleted:
            say("  %s  (%s)" % (path, human(prev["files"][path]["s"])))
    if added:
        say("")
        say("جديد (%s):" % files_word(len(added)))
        for path in added:
            say("  %s  (%s)" % (path, human(cur["files"][path]["s"])))
    if grown:
        say("")
        say("كبر (%s):" % files_word(len(grown)))
        for path, before, after in grown:
            say("  %s  %s -> %s (+%s)" % (path, human(before), human(after), human(after - before)))
    if modified:
        say("")
        say("اتعدل محتواه بنفس الحجم (%s):" % files_word(len(modified)))
        for path in modified:
            say("  %s  (%s)" % (path, human(cur["files"][path]["s"])))
    if shrunk:
        say("")
        say("صغر (%s):" % files_word(len(shrunk)))
        for path, before, after in shrunk:
            say("  %s  %s -> %s" % (path, human(before), human(after)))

    if not total:
        say("مفيش أي ملف جديد ولا متمسح ولا متنقل ولا اتغير محتواه.")
    if touched:
        say("")
        say("وفيه %s وقت تعديلهم اتغير بس المحتوى هو هو، فمش محسوبين تغيير."
            % files_word(len(touched)))
    unhashed_new = [p for p in added if not cur["files"][p].get("h")]
    unhashed_gone = [p for p in deleted if not prev["files"][p].get("h")]
    if unhashed_new or unhashed_gone:
        say("")
        say("تنبيه: %s من اللي اتغيروا أكبر من حد البصمة، فمقدرتش أتأكد إن "
            "الملف اللي اتمسح هو هو اللي ظهر في مكان تاني."
            % files_word(len(set(unhashed_new) | set(unhashed_gone))))
    say("")
    n_sk = len(cur.get("skipped", []))
    say("اللي مقدرتش أقراه في آخر فهرسة: %s." % ("ولا فولدر" if n_sk == 0 else dirs_word(n_sk)))
    say(READONLY_NOTE)
    return 0


def cmd_find(args):
    index = read_json(INDEX_PATH)
    if not index:
        say("مفيش فهرسة لسه. شغّل: ain index")
        return 2
    words = [w.lower() for w in args.words if w.strip()]
    if not words:
        say("اكتب كلمة على الأقل: ain find تقرير")
        return 2
    hits = []
    for path, info in index["files"].items():
        low = path.lower()
        if all(w in low for w in words):
            name = os.path.basename(path).lower()
            name_hit = all(w in name for w in words)
            hits.append((0 if name_hit else 1, -info["s"], path, info))
    hits.sort()
    say("لقيت %s في فهرسة %s." % (files_word(len(hits)), index["scanned_at_text"]))
    if not hits:
        say("مفيش أي ملف في المسارات المفهرسة فيه: %s" % " ".join(args.words))
        say("جرّب كلمة أقصر، أو زوّد مسار: ain roots add \"D:\\\"")
        say(READONLY_NOTE)
        return 0
    total = sum(info["s"] for _, _, _, info in hits)
    for _, _, path, info in hits[: args.limit]:
        say("")
        say("  %s" % os.path.basename(path))
        say("    الحجم: %s   اتعدل: %s" % (human(info["s"]), dt(info["m"])))
        say("    الفولدر: %s" % os.path.dirname(path))
    if len(hits) > args.limit:
        say("")
        say("  و%s غيرهم (استخدم --limit عشان تشوف أكتر)." % files_word(len(hits) - args.limit))
    say("")
    say("إجمالي الحجم: %s." % human(total))
    say(READONLY_NOTE)
    return 0


def cmd_big(args):
    index = read_json(INDEX_PATH)
    if not index:
        say("مفيش فهرسة لسه. شغّل: ain index")
        return 2
    items = sorted(index["files"].items(), key=lambda kv: -kv[1]["s"])[: args.n]
    say("أكبر %s في فهرسة %s (من إجمالي %s):"
        % (files_word(args.n), index["scanned_at_text"], human(index["total_bytes"])))
    for path, info in items:
        say("")
        say("  %s  %s" % (human(info["s"]), os.path.basename(path)))
        say("    اتعدل: %s" % dt(info["m"]))
        say("    الفولدر: %s" % os.path.dirname(path))
    say(READONLY_NOTE)
    return 0


def cmd_dup(args):
    index = read_json(INDEX_PATH)
    if not index:
        say("مفيش فهرسة لسه. شغّل: ain index")
        return 2
    cache = read_json(HASHES_PATH, {}) or {}
    files = index["files"]
    say("عين بيبصم الملفات دلوقت عشان يلاقي المتكرر. ده بيقرا الملفات كلها، ومش بيلمس حاجة.")
    by_size = {}
    for path, info in files.items():
        by_size.setdefault(info["s"], []).append(path)
    candidates = [p for group in by_size.values() if len(group) > 1 for p in group]
    skipped_hash = []
    new_cache = dict(cache)
    hashed_now = 0
    started = time.time()
    by_hash = {}
    for path in candidates:
        info = files[path]
        cached = cache.get(path)
        digest = None
        if cached and cached[0] == info["s"] and cached[1] == info["m"]:
            digest = cached[2]
        else:
            try:
                digest = hash_file(path, 1 << 62)
                hashed_now += 1
                new_cache[path] = [info["s"], info["m"], digest]
            except PermissionError:
                skipped_hash.append((path, "الويندوز رفض القراءة"))
                continue
            except OSError as exc:
                skipped_hash.append((path, str(exc)))
                continue
        if digest:
            by_hash.setdefault(digest, []).append(path)
    if hashed_now:
        write_json(HASHES_PATH, new_cache)

    groups = [(h, sorted(paths)) for h, paths in by_hash.items() if len(paths) > 1]
    groups.sort(key=lambda g: -(files[g[1][0]]["s"] * (len(g[1]) - 1)))
    wasted_total = sum(files[paths[0]]["s"] * (len(paths) - 1) for _, paths in groups)
    say("")
    if not groups:
        say("مفيش ملفات متطابقة بالبصمة. بصمت %s." % files_word(len(candidates)))
    else:
        say("لقيت %s متكررة، والمساحة الضايعة %s."
            % (groups_word(len(groups)), human(wasted_total)))
        for _, paths in groups[: args.limit]:
            size = files[paths[0]]["s"]
            say("")
            say("  %s × %d  (ضايع %s)" % (human(size), len(paths), human(size * (len(paths) - 1))))
            for path in paths:
                say("    %s" % path)
        if len(groups) > args.limit:
            say("")
            say("  و%s غيرهم (استخدم --limit)." % groups_word(len(groups) - args.limit))
    if skipped_hash:
        say("")
        say("%s مقدرتش أبصمهم (صلاحيات):" % files_word(len(skipped_hash)))
        for path, reason in skipped_hash[:10]:
            say("  - %s  (%s)" % (path, reason))
    say("")
    say("بصمت دلوقت %s، والباقي كان محفوظ من قبل." % files_word(hashed_now))
    say("عين مابيمسحش المتكرر. بيعرضه وبس، والقرار ليك.")
    say(READONLY_NOTE)
    return 0


def cmd_status(args):
    index = read_json(INDEX_PATH)
    cfg = load_config()
    say("عين — الحالة")
    say("  البيانات: %s" % HOME)
    say("  الإعدادات: %s" % CONFIG_PATH)
    say("  المسارات في الإعدادات: %s" % ("، ".join(cfg.get("roots", [])) or "مفيش"))
    if not index:
        say("  آخر فهرسة: مفيش. شغّل: ain index")
        say(READONLY_NOTE)
        return 0
    if index.get("roots"):
        say("  اللي اتفهرس آخر مرة: %s" % "، ".join(index["roots"]))
    say("  آخر فهرسة: %s (%s، خدت %s)"
        % (index["scanned_at_text"], ago(index["scanned_at"]), elapsed_word(index["duration"])))
    say("  الملفات: %s" % files_word(index["file_count"]))
    say("  الحجم: %s" % human(index["total_bytes"]))
    say("  الفولدرات المقروءة: %s" % dirs_word(index.get("dirs", 0)))
    n_sk = len(index.get("skipped", []))
    say("  اللي مقدرتش أقراه: %s" % ("ولا فولدر" if n_sk == 0 else dirs_word(n_sk)))
    if index.get("skipped"):
        for path, reason in index["skipped"][:5]:
            say("    - %s  (%s)" % (path, reason))
    prev = read_json(PREV_PATH)
    if prev:
        say("  فيه فهرسة قديمة محفوظة من %s، فـ`ain changes` شغال." % prev["scanned_at_text"])
    else:
        say("  مفيش فهرسة قديمة، فـ`ain changes` محتاج فهرسة تانية.")
    size = 0
    for name in ("index.json", "index.prev.json", "hashes.json", "config.json"):
        try:
            size += os.path.getsize(os.path.join(HOME, name))
        except OSError:
            pass
    say("  حجم بيانات الأداة نفسها: %s" % human(size))
    say("  حد البصمة: %s" % human(int(cfg.get("hash_max_mb", HASH_DEFAULT_MB)) * 1024 * 1024))
    say(READONLY_NOTE)
    return 0


def cmd_roots(args):
    cfg = load_config()
    roots = list(cfg.get("roots", []))
    if args.action == "list" or args.action is None:
        say("المسارات المفهرسة:")
        if not roots:
            say("  مفيش. زوّد واحد: ain roots add \"D:\\\"")
        for root in roots:
            exists = "موجود" if os.path.isdir(os.path.expanduser(root)) else "مش موجود دلوقت"
            say("  %s  (%s)" % (root, exists))
        say("  الملف: %s" % CONFIG_PATH)
        say(READONLY_NOTE)
        return 0
    if args.action == "add":
        if not args.paths:
            say("اكتب المسار: ain roots add \"D:\\\"")
            return 2
        for path in args.paths:
            full = os.path.abspath(os.path.expanduser(path))
            if not os.path.isdir(full):
                say("مش لاقي فولدر بالمسار ده: %s — مش هزوّده." % full)
                continue
            if full in roots:
                say("موجود أصلاً: %s" % full)
                continue
            roots.append(full)
            say("اتزوّد: %s" % full)
        cfg["roots"] = roots
        write_json(CONFIG_PATH, cfg)
        say("محفوظ في: %s" % CONFIG_PATH)
        say("شغّل `ain index` عشان يدخل في الفهرسة الجاية.")
        say(READONLY_NOTE)
        return 0
    if args.action == "remove":
        if not args.paths:
            say("اكتب المسار: ain roots remove \"D:\\\"")
            return 2
        for path in args.paths:
            full = os.path.abspath(os.path.expanduser(path))
            if full in roots:
                roots.remove(full)
                say("اتشال: %s" % full)
            else:
                say("مش موجود في القايمة: %s" % full)
        cfg["roots"] = roots
        write_json(CONFIG_PATH, cfg)
        say(READONLY_NOTE)
        return 0
    say("أمر مش معروف: %s (استخدم list / add / remove)" % args.action)
    return 2


# ---------------------------------------------------------------- cli
def build_parser():
    p = argparse.ArgumentParser(
        prog="ain",
        description="عين — بيقرا اللابتوب ويسجّل اللي فيه. قراءة بس، مفيش مسح ولا نقل.",
    )
    p.add_argument("--version", action="version", version="ain " + VERSION)
    sub = p.add_subparsers(dest="cmd")

    pi = sub.add_parser("index", help="يفهرس المسارات ويسجّل كل ملف")
    pi.add_argument("roots", nargs="*", help="مسارات للفهرسة (افتراضيًا اللي في config.json)")
    pi.set_defaults(func=cmd_index)

    pc = sub.add_parser("changes", help="اللي اتغير من آخر فهرسة")
    pc.set_defaults(func=cmd_changes)

    pf = sub.add_parser("find", help="يدوّر في الأسماء والمسارات")
    pf.add_argument("words", nargs="+")
    pf.add_argument("--limit", type=int, default=20)
    pf.set_defaults(func=cmd_find)

    pb = sub.add_parser("big", help="أكبر الملفات")
    pb.add_argument("-n", "--n", type=int, default=20)
    pb.set_defaults(func=cmd_big)

    pd = sub.add_parser("dup", help="الملفات المتطابقة بالبصمة")
    pd.add_argument("--limit", type=int, default=30)
    pd.set_defaults(func=cmd_dup)

    ps = sub.add_parser("status", help="آخر فهرسة وحجم البيانات")
    ps.set_defaults(func=cmd_status)

    pr = sub.add_parser("roots", help="المسارات المفهرسة: list / add / remove")
    pr.add_argument("action", nargs="?", default="list", choices=["list", "add", "remove"])
    pr.add_argument("paths", nargs="*")
    pr.set_defaults(func=cmd_roots)
    return p


def main(argv=None):
    setup_stdout()
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 0
    try:
        return args.func(args)
    except KeyboardInterrupt:
        say("")
        say("اتوقفت. مفيش حاجة اتغيرت بره فولدر البيانات.")
        return 130
    except BrokenPipeError:
        try:
            sys.stdout.close()
        except Exception:
            pass
        return 0


if __name__ == "__main__":
    sys.exit(main())
