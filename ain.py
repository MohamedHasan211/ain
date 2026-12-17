import argparse
import hashlib
import json
import os
import sys
import time
from datetime import datetime

MAX_DEPTH = 64
DUP_MAX_MB = 2048

# بايثون المضمّن في النسخة (embeddable) بيقرا python312._pth، وده بيلغي إضافة
# فولدر السكربت لـsys.path. يعني ain.py بيتشغّل، وكل ملفات المحرّك جنبه،
# وبرضه مابيلاقيش ain_core: "No module named 'ain_core'". ده اللي وقع في أول
# تثبيت حقيقي: الملفات كانت كلها موجودة، والمحرّك مابقاش يعرف يستورد نفسه.
# الفولدر بيتضاف هنا، قبل أي import من المحرّك، فالشغل بيشتغل من أي مكان
# (المثبّت اللي بيشغّل المحرّك مباشرة، والنافذة اللي بتشغّله من فولدره).
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from ain_core import (
    VERSION,
    say2,
    out_config as ain_core_out_config,
    out_lang as ain_core_out_lang,
    out_facts,
    fact,
    HOME,
    CONFIG_PATH,
    INDEX_PATH,
    PREV_PATH,
    HASHES_PATH,
    SKIP_DIR_NAMES,
    SKIP_DIR_SUFFIXES,
    HASH_DEFAULT_MB,
    READONLY_NOTE,
    soft_exit,
    setup_stdout,
    human,
    files_word,
    dirs_word,
    groups_word,
    zero_ok,
    dt,
    ago,
    elapsed_word,
    say,
    guard_write,
    write_json,
    read_json,
    HIDDEN_ATTR,
    has_hidden_attr,
    skip_dir_reason,
    norm_ar,
)

# ---------------------------------------------------------------- اللغة
def _pick(ar, en):
    """الكلام اللي بيتكتب على الشاشة بلغة الواجهة اللي اتظبطت للأمر."""
    try:
        return en if ain_core_out_lang() == "en" else ar
    except Exception:
        return ar


PROGRESS_WIDTH = 72


def progress(ar, en, width=PROGRESS_WIDTH):
    """سطر تقدّم على الشاشة بس (بـ\r)، بلغة الواجهة، ومايدخلش ملف المخرجات.

    قبل كده كان بيتكتب عربي خام بـsys.stdout.write، فسطر التقدّم ماكانش بيعدي
    على طبقة اللغة خالص: الوضع الإنجليزي كان بيطلّع عربي على الشاشة.
    """
    text = _pick(ar, en)
    pad = " " * max(0, width - len(text))
    try:
        sys.stdout.write("\r" + text + pad)
        sys.stdout.flush()
    except UnicodeEncodeError:
        pass


def progress_clear(width=PROGRESS_WIDTH):
    """بيمسح سطر التقدّم من الشاشة."""
    try:
        sys.stdout.write("\r" + " " * width + "\r")
        sys.stdout.flush()
    except UnicodeEncodeError:
        pass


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


REPARSE_ATTR = 0x400
RECALL_ON_DATA_ACCESS = 0x400000


def is_cloud_placeholder(st):
    """ملف على السحابة مش موجود على القرص (OneDrive Files On-Demand).

    قرايته بتنزّل الملف على الجهاز: مساحة القرص تنقص من غير ما المستخدم
    يعرف ليه. الحجم والتاريخ بيتقروا من غير ما الملف يتفتح، ودي الحاجة
    الوحيدة اللي بناخدها منه — مفيش open ولا قراية.
    """
    return bool(getattr(st, "st_file_attributes", 0) & RECALL_ON_DATA_ACCESS)


def dir_identity(path):
    """هوية الفولدر الحقيقية: بعد فك أي رابط، وبنفس شكل حروف النظام.

    المقارنة كانت بالمسار المكتوب، ونفس الفولدر بييجي بمسار جديد كل لفة من
    جوه رابط، فالمشي كان بيرجع لنفس الشجرة من أول وجديد.
    """
    try:
        return os.path.normcase(os.path.realpath(path))
    except OSError:
        return os.path.normcase(os.path.abspath(path))


def is_link_dir(entry, st):
    """فولدر رابط: junction أو symlink أو أي reparse point. مش بنمشي وراه."""
    if getattr(st, "st_file_attributes", 0) & REPARSE_ATTR:
        return True
    try:
        return os.path.islink(entry.path)
    except OSError:
        return False


def scan(roots, hash_max_bytes, hash_cache, verbose=True):
    files = {}
    skipped = []
    total_bytes = 0
    started = time.time()
    last_report = started
    seen_dirs = 0
    excluded_dirs = 0
    hidden_files = 0
    cloud_skipped = 0
    progress_shown = False
    walked_roots = []
    missing_roots = []
    overlap_roots = []
    visited = set()

    for root in roots:
        root = os.path.abspath(os.path.expanduser(root))
        if not os.path.isdir(root):
            missing_roots.append(root)
            continue
        if dir_identity(root) in visited:
            # مسار جوه مسار تاني: الملفات بتتعد مرة واحدة، مش مرتين.
            overlap_roots.append(root)
            continue
        walked_roots.append(root)
        stack = [(root, 0)]
        while stack:
            current, depth = stack.pop()
            real = dir_identity(current)
            if real in visited:
                # جذر جوه جذر تاني: الملفات بتتعد مرة واحدة، مش مرتين.
                continue
            visited.add(real)
            if depth > MAX_DEPTH:
                skipped.append([current, "أعمق من الحد (%d مستوى)" % MAX_DEPTH])
                continue
            try:
                entries = list(os.scandir(current))
            except PermissionError:
                skipped.append([current, "الويندوز رفض القراءة (صلاحيات)"])
                continue
            except OSError as exc:
                skipped.append([current, "مقدرتش أقرا: %s" % (exc.strerror or str(exc))])
                continue
            seen_dirs += 1
            for entry in entries:
                try:
                    try:
                        dst = entry.stat(follow_symlinks=False)
                    except OSError:
                        dst = None
                    if entry.is_dir(follow_symlinks=False):
                        reason = skip_dir_reason(entry.name)
                        if reason:
                            excluded_dirs += 1
                            continue
                        if dst is not None and is_link_dir(entry, dst):
                            # الرابط بيلف على نفس الشجرة بمسار جديد كل مرة.
                            skipped.append([entry.path,
                                            "فولدر رابط (junction/symlink): مش بمشي وراه"])
                            continue
                        if dst is not None and has_hidden_attr(dst):
                            excluded_dirs += 1
                            continue
                        stack.append((entry.path, depth + 1))
                        continue
                    if not entry.is_file(follow_symlinks=False):
                        # مش ملف عادي: ممكن يكون رابط لفولدر أو junction. بنقوله
                        # ومانمشيش وراه، بدل ما يتشال في السر.
                        if dst is not None and is_link_dir(entry, dst):
                            try:
                                points_at_dir = os.path.isdir(entry.path)
                            except OSError:
                                points_at_dir = False
                            if points_at_dir:
                                skipped.append([entry.path,
                                                "فولدر رابط (junction/symlink): مش بمشي وراه"])
                        continue
                except OSError:
                    skipped.append([entry.path, "مقدرتش أقرا بيانات الملف"])
                    continue
                st = dst
                if st is None:
                    try:
                        st = entry.stat(follow_symlinks=False)
                    except OSError:
                        skipped.append([entry.path, "مقدرتش أقرا بيانات الملف"])
                        continue
                if has_hidden_attr(st):
                    hidden_files += 1
                    continue
                if is_cloud_placeholder(st):
                    # ملف على السحابة: قرايته بتنزّله، فبنعده ونسيبه زي ما هو.
                    cloud_skipped += 1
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
                progress("  ... جارٍ العد: %s في %s"
                         % (files_word(len(files)), dirs_word(seen_dirs)),
                         "  ... counting: %d files in %d folders"
                         % (len(files), seen_dirs))
    if verbose and progress_shown:
        progress_clear()
    return {
        "files": files,
        "skipped": skipped,
        "total_bytes": total_bytes,
        "dirs": seen_dirs,
        "roots": walked_roots,
        "missing_roots": missing_roots,
        "overlap_roots": overlap_roots,
        "excluded_dirs": excluded_dirs,
        "hidden_files": hidden_files,
        "cloud_skipped": cloud_skipped,
        "duration": time.time() - started,
    }


# ---------------------------------------------------------------- walker
def scan_any(roots, hash_max_bytes, hash_cache, verbose=True, use_walker=True):
    """بيجرّب الووكر بالرست الأول. لو مش موجود أو فشل، بيرجع للبايثون ويقول ده صريح."""
    if use_walker:
        try:
            import ain_walk
            result = ain_walk.scan(roots, hash_max_bytes, HASHES_PATH)
            if verbose:
                say("  الووكر بالرست شغال، والملفات اتقرت بيه.")
            return result, "rust"
        except Exception as exc:
            if verbose:
                say("  الووكر بالرست مش شغال هنا (%s)." % exc)
                say("  بمشي بمسار البايثون، وهو بيعمل نفس الشغل بالظبط.")
    result = scan(roots, hash_max_bytes, hash_cache, verbose=verbose)
    result["walker"] = "python"
    return result, "python"


# ---------------------------------------------------------------- commands
def ask_roots_first_run(home):
    say("دي أول مرة لعين على الجهاز ده، فمفيش مسارات متسجلة.")
    say("  اكتب مسار أو أكتر مفصولين بفاصلة. مثال: %s  أو  D:\\" % home)
    say("  لو سيبتها فاضية هستخدم فولدر المستخدم: %s" % home)
    try:
        answer = input(_pick("المسارات: ", "Paths: ")).strip()
    except (EOFError, KeyboardInterrupt):
        answer = ""
    say("")
    if not answer:
        return [home]
    parts = [p.strip().strip('"') for p in answer.replace("،", ",").split(",") if p.strip()]
    return parts or [home]


def save_index(result, walker):
    """Record one scan as the index, and keep the one before it for comparison.

    One place does this, so every caller - the command line and the Files screen
    - writes the same shape. The extra counts are what the screen needs to say
    what it left out without guessing: how many folders it skipped by name, and
    how many hidden files it did not count.
    """
    old_index = read_json(INDEX_PATH)
    new_cache = {}
    for path, info in result["files"].items():
        if info.get("h"):
            new_cache[path] = [info.get("s"), info.get("m"), info.get("h")]
    if old_index:
        write_json(PREV_PATH, old_index)
    now = time.time()
    index = {
        "version": 1,
        "scanned_at": now,
        "scanned_at_text": datetime.fromtimestamp(now).strftime("%Y-%m-%d %H:%M:%S"),
        "duration": result["duration"],
        "walker": walker,
        "roots": result["roots"],
        "missing_roots": result["missing_roots"],
        "files": result["files"],
        "skipped": result["skipped"],
        "file_count": len(result["files"]),
        "total_bytes": result["total_bytes"],
        "dirs": result["dirs"],
        "hashed_count": len(new_cache),
        "cloud_skipped": result.get("cloud_skipped") or 0,
        "excluded_dirs": result.get("excluded_dirs") or 0,
        "hidden_files": result.get("hidden_files") or 0,
        "overlap_roots": result.get("overlap_roots") or [],
    }
    write_json(INDEX_PATH, index)
    write_json(HASHES_PATH, new_cache)
    return index, bool(old_index)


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
    hash_max = int_safe(cfg.get("hash_max_mb"), HASH_DEFAULT_MB) * 1024 * 1024

    say("عين بيفهرس دلوقت. قراءة بس.")
    say("  المسارات: %s" % "، ".join(roots))
    say("  البصمة بتتحسب للملفات لحد %s بس، والباقي بالاسم والحجم والتاريخ."
        % human(hash_max))

    hash_cache = read_json(HASHES_PATH, {}) or {}
    result, walker = scan_any(roots, hash_max, hash_cache, verbose=True,
                              use_walker=bool(getattr(args, "walker", False)))
    index, had_previous = save_index(result, walker)

    say("خلصت في %s." % elapsed_word(result["duration"]))
    say("  المسار: %s." % ("الووكر بالرست" if walker == "rust" else "بايثون"))
    say("  شفت %s في %s." % (files_word(index["file_count"]), dirs_word(result["dirs"])))
    fact("files", index["file_count"])
    fact("dirs", result["dirs"])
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
    cloud = result.get("cloud_skipped") or 0
    if cloud:
        say(_pick("  وسيبت %s على السحابة زي ما هو: مش موجود على القرص، وقرايته بتنزّله."
                  % files_word(cloud),
                  "  Left %d cloud file%s alone: not on this disk, and reading one would download it."
                  % (cloud, "" if cloud == 1 else "s")))
    if result["missing_roots"]:
        say("  مسارات مش موجودة (اتخطيت): %s" % "، ".join(result["missing_roots"]))
    if result.get("overlap_roots"):
        say("  مسارات جوه مسارات تانية (اتعدّت مرة واحدة، مش مرتين): %s"
            % "، ".join(result["overlap_roots"]))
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
    if had_previous:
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
        soft_exit()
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
    if getattr(args, "json", False):
        # الشاشة بتقرا آخر سطر JSON. المسار نفسه هو اللي بيتبعت، مش تخمين
        # من الموديل: اللي بيجاوب هو الفهرسة.
        payload = {
            "cmd": "find",
            "words": list(args.words),
            "count": len(hits),
            "index_at": index.get("scanned_at_text", ""),
            "hits": [
                {"path": path, "name": os.path.basename(path), "size": info.get("s", 0), "mtime": info.get("m", 0)}
                for _, _, path, info in hits[: args.limit]
            ],
        }
        print(json.dumps(payload, ensure_ascii=False))
        return 0
    say("لقيت %s في فهرسة %s." % (files_word(len(hits)), index["scanned_at_text"]))
    fact("hits", len(hits))
    if hits:
        fact("first", hits[0][2])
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
    if args.n is None or args.n < 1:
        # -n 0 كان بيطبع هيدر وبس، و-n -1 كان بيطبع الكل ما عدا الأخير.
        say2("عدد الملفات لازم يكون 1 أو أكتر، مش %s." % args.n,
             "the number of files has to be 1 or more, not %s." % args.n)
        return 2
    items = sorted(index["files"].items(), key=lambda kv: -kv[1]["s"])[: args.n]
    say("أكبر %s في فهرسة %s (من إجمالي %s):"
        % (files_word(args.n), index["scanned_at_text"], human(index["total_bytes"])))
    fact("files", index["file_count"])
    fact("total", human(index["total_bytes"]))
    if items:
        fact("biggest", "%s %s" % (human(items[0][1]["s"]), os.path.basename(items[0][0])))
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
    cap_mb = getattr(args, "max_mb", None)
    if cap_mb is None:
        cap_mb = DUP_MAX_MB
    if cap_mb < 1:
        say2("حد المقارنة لازم يكون 1 ميجا أو أكتر، مش %s." % cap_mb,
             "the comparison limit has to be 1 MB or more, not %s." % cap_mb)
        return 2
    cap_bytes = cap_mb * 1024 * 1024
    say("عين بيبصم الملفات دلوقت عشان يلاقي المتكرر. ده بيقرا الملفات، ومش بيلمس حاجة.")
    by_size = {}
    empty_files = 0
    for path, info in files.items():
        if info["s"] == 0:
            # ملف فاضي: مالوش محتوى يتقارن، ومش بيوفّر مساحة لو اتشال.
            empty_files += 1
            continue
        by_size.setdefault(info["s"], []).append(path)
    candidates = [p for group in by_size.values() if len(group) > 1 for p in group]
    too_big = [p for p in candidates if files[p]["s"] > cap_bytes]
    candidates = [p for p in candidates if files[p]["s"] <= cap_bytes]
    skipped_hash = []
    new_cache = dict(cache)
    hashed_now = 0
    cloud_skipped = 0
    started = time.time()
    by_hash = {}
    last_report = started
    total_candidates = len(candidates)
    for done, path in enumerate(candidates, 1):
        if time.time() - last_report > 0.5:
            # التقدّم على الشاشة: قبل كده الأمر كان بيقف ساكت على فيديو كبير.
            last_report = time.time()
            progress("  ... بيبصم %d من %d" % (done, total_candidates),
                     "  ... hashing %d of %d" % (done, total_candidates))
        info = files[path]
        # F89: نفس حكاية الفهرس. الفهرس القديم ممكن يكون فيه ملفات على السحابة،
        # وحتى من غيره: الحارس هنا مش معتمد على إن الفهرس اتعاد بناؤه.
        try:
            st_now = os.stat(path)
        except OSError:
            st_now = None
        if st_now is not None and is_cloud_placeholder(st_now):
            cloud_skipped += 1
            continue
        cached = cache.get(path)
        digest = None
        if cached and cached[0] == info["s"] and cached[1] == info["m"]:
            digest = cached[2]
        else:
            try:
                digest = hash_file(path, cap_bytes)
                hashed_now += 1
                if digest:
                    new_cache[path] = [info["s"], info["m"], digest]
            except PermissionError:
                skipped_hash.append((path, "الويندوز رفض القراءة"))
                continue
            except OSError as exc:
                skipped_hash.append((path, str(exc)))
                continue
        if digest:
            by_hash.setdefault(digest, []).append(path)
    if total_candidates:
        progress_clear()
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
    if cloud_skipped:
        say(_pick("  وسيبت %s على السحابة زي ما هو: مش موجود على القرص، وقرايته بتنزّله."
                  % files_word(cloud_skipped),
                  "  Left %d cloud file%s alone: not on this disk, and reading one would download it."
                  % (cloud_skipped, "" if cloud_skipped == 1 else "s")))
    if skipped_hash:
        say("")
        say("%s مقدرتش أبصمهم (صلاحيات):" % files_word(len(skipped_hash)))
        for path, reason in skipped_hash[:10]:
            say("  - %s  (%s)" % (path, reason))
    if empty_files:
        say("")
        say("  استثنيت %s فاضي (صفر بايت): مالوش محتوى يتقارن، ومش بيوفّر مساحة."
            % files_word(empty_files))
    if too_big:
        say("")
        say("  %s أكبر من حد المقارنة (%s)، فمقارنتهم اتخطيت:"
            % (files_word(len(too_big)), human(cap_bytes)))
        for path in too_big[:10]:
            say("    %s  (%s)" % (path, human(files[path]["s"])))
        if len(too_big) > 10:
            say("    و%s غيرهم." % files_word(len(too_big) - 10))
        say("  عايز تقارنهم؟ زوّد الحد: ain dup --max-mb %d" % (cap_mb * 2))
    say("")
    say("بصمت دلوقت %s، والباقي كان محفوظ من قبل." % files_word(hashed_now))
    say("عين مابيمسحش المتكرر. بيعرضه وبس، والقرار ليك.")
    say(READONLY_NOTE)
    return 0


def cmd_status(args):
    index = read_json(INDEX_PATH)
    cfg = load_config()
    if getattr(args, "json", False):
        idx = index or {}
        payload = {
            "cmd": "status",
            "home": HOME,
            "roots": cfg.get("roots", []),
            "files": idx.get("file_count", 0),
            "size": idx.get("total_bytes", 0),
            "index_at": idx.get("scanned_at_text", ""),
            "roots_indexed": idx.get("roots", []),
            "missing_roots": idx.get("missing_roots", []),
        }
        print(json.dumps(payload, ensure_ascii=False))
        return 0
    say("عين — الحالة")
    say("  البيانات: %s" % HOME)
    say("  الإعدادات: %s" % CONFIG_PATH)
    say("  المسارات في الإعدادات: %s" % ("، ".join(cfg.get("roots", [])) or "مفيش"))
    try:
        import ain_mem
        st = ain_mem.memory_stats()
        say("  الذاكرة: %d مستند (%d صفحات، %d ملفات)، %s حرف، %s على القرص."
            % (st["docs"], st["pages"], st["files"],
               human(st["chars"]), human(st["bytes"])))
    except Exception:
        pass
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
    fact("files", index["file_count"])
    fact("size", human(index["total_bytes"]))
    fact("last_index", index["scanned_at_text"])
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
    say("  حد البصمة: %s" % human(int_safe(cfg.get("hash_max_mb"), HASH_DEFAULT_MB) * 1024 * 1024))
    try:
        import ain_io
        can_ar, why_ar = ain_io.console_can_show_arabic()
        say("  console can show Arabic: %s (%s)" % ("yes" if can_ar else "no", why_ar))
    except Exception:
        pass
    try:
        import ain_walk
        line = ain_walk.status_line()
        say("  الووكر بالرست: %s" % (line or "مش متسطّب، فالفهرسة بتمشي بمسار البايثون"))
    except Exception:
        pass
    if index.get("walker"):
        say("  آخر فهرسة مشت بـ: %s" % ("الووكر بالرست" if index["walker"] == "rust" else "بايثون"))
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


# ---------------------------------------------------------------- bench
def cache_from(result):
    return {path: [info.get("s"), info.get("m"), info.get("h")]
            for path, info in result["files"].items() if info.get("h")}


def write_bench_cache(path, cache):
    write_json(path, cache)


WARM_ROUNDS = 3


def speedup_interval(py_runs, rs_runs):
    """مدى معامل السرعة من قياسات متكررة، وهل المدى بيشمل ١ (يعني مفيش فرق).

    النسبة الواحدة مش بتقول حاجة عن نفسها: لو الرقمين بيتذبذبوا، ممكن تكون
    النسبة ١.٤ النهاردة و١.١ بكرة على نفس الجهاز. المدى بيقول الحقيقة: أرجع
    نسبة ممكنة ونسبة ممكنة، ولو ١ جوّاهم يبقى الفرق مش باين من القياس ده.
    """
    py_runs = [float(x) for x in py_runs if x and x > 0]
    rs_runs = [float(x) for x in rs_runs if x and x > 0]
    if not py_runs or not rs_runs:
        return None
    lo = min(py_runs) / max(rs_runs)
    hi = max(py_runs) / min(rs_runs)
    return {"low": round(lo, 3), "high": round(hi, 3),
            "overlaps_one": lo <= 1.0 <= hi,
            "py": [round(x, 4) for x in py_runs], "rs": [round(x, 4) for x in rs_runs]}


def record_bench(interval, cold_ratio):
    """المرصد: معامل السرعة ومداه، وهل الفرق باين، والعتبة اللي كانت بتقرر قبل."""
    try:
        import ain_obs
        row = ain_obs.record(
            "bench.compare", "walk",
            {"name": "bench.warm_speedup", "value": interval["high"] if interval else None,
             "unit": "python seconds / rust seconds",
             "inputs": {"interval": [interval["low"], interval["high"]] if interval else None,
                        "overlaps_one": interval["overlaps_one"] if interval else None,
                        "cold_ratio": cold_ratio,
                        "warm_runs": {"python": interval["py"], "rust": interval["rs"]} if interval else None,
                        "before_rule": "cold ratio below 1.3 was called not clear"}},
            "" if interval else "no interval: not enough measurements")
        return row
    except Exception:
        return None


def cmd_bench(args):
    cfg = load_config()
    roots = list(args.roots) if args.roots else list(cfg.get("roots", []))
    if not roots:
        say("مفيش مسارات. اكتب مسار: ain bench \"D:\\\"")
        return 2
    import ain_walk
    binary = ain_walk.find_binary()
    hash_max = int_safe(cfg.get("hash_max_mb"), HASH_DEFAULT_MB) * 1024 * 1024
    say("عين: مقارنة المسارين على نفس الشجرة")
    say("  المسارات: %s" % "، ".join(roots))
    say("  حد البصمة: %s" % human(hash_max))
    if not binary:
        say("")
        say("  الووكر بالرست مش متسطّب على الجهاز ده، فمفيش حاجة تتقارن.")
        say("  الملف المطلوب: %s (بيجي مع التثبيت، أو من إصدارات الريبو)." % ain_walk.BIN_NAME)
        say("  الفهرسة شغالة عادي بمسار البايثون من غيره.")
        say(READONLY_NOTE)
        soft_exit()
        return 2
    say("  الووكر: %s" % ain_walk.status_line())
    say("")
    cache_file = os.path.join(HOME, "bench-cache.json")
    rows = {}
    for label in ("بايثون", "رست"):
        cold = warm = None
        warm_runs = []
        result = None
        # الجولة الأولى هي الباردة الوحيدة الممكنة، والبقية سخنة: التكرار
        # بيقيس السخنة، والباردة بتفضل قياس واحد ومكتوب إنها كده.
        for round_no in range(1, 2 + WARM_ROUNDS):
            if label == "بايثون":
                cache = {} if round_no == 1 else cache_from(result)
                started = time.perf_counter()
                res = scan(roots, hash_max, cache, verbose=False)
                took = time.perf_counter() - started
            else:
                if round_no == 1:
                    if os.path.exists(cache_file):
                        try:
                            os.remove(cache_file)
                        except OSError:
                            pass
                    cpath = None
                else:
                    write_bench_cache(cache_file, cache_from(result))
                    cpath = cache_file
                started = time.perf_counter()
                res = ain_walk.scan(roots, hash_max, cpath)
                took = time.perf_counter() - started
            if round_no == 1:
                cold = took
            else:
                warm_runs.append(took)
                warm = took
            result = res
        rows[label] = (cold, warm, result, list(warm_runs))

    py = rows["بايثون"][2]
    rs = rows["رست"][2]
    same_set = set(py["files"]) == set(rs["files"])
    diff = 0
    if same_set:
        for path, info in py["files"].items():
            other = rs["files"][path]
            if info["s"] != other["s"] or info["m"] != other["m"] or info.get("h") != other.get("h"):
                diff += 1

    say("  %-8s %-14s %-14s %s" % ("المسار", "من غير كاش", "بالكاش", "ملفات"))
    for label in ("بايثون", "رست"):
        cold, warm, res = rows[label][0], rows[label][1], rows[label][2]
        say("  %-8s %-14s %-14s %s"
            % (label, elapsed_word(cold), elapsed_word(warm), files_word(len(res["files"]))))
    say("")
    say("  الحجم: %s في %s." % (human(py["total_bytes"]), dirs_word(py["dirs"])))
    if same_set and diff == 0:
        say("  نفس النتيجة؟ أيوه: نفس الملفات، ونفس الحجم والتاريخ والبصمة لكل ملف.")
    elif not same_set:
        say("  النتيجتين مختلفتين في الملفات! بايثون %s، رست %s."
            % (files_word(len(py["files"])), files_word(len(rs["files"]))))
    else:
        say("  تنبيه: %s فيهم اختلاف في الحجم أو التاريخ أو البصمة." % files_word(diff))
    say("")
    py_cold, py_warm, _, py_runs = rows["بايثون"]
    rs_cold, rs_warm, _, rs_runs = rows["رست"]
    r_cold = py_cold / rs_cold if rs_cold > 0 else 0
    r_warm = py_warm / rs_warm if rs_warm > 0 else 0
    say("  الفرق: رست أسرع %.1f مرة من غير كاش، و%.1f مرة بالكاش." % (r_cold, r_warm))
    interval = speedup_interval(py_runs, rs_runs)
    if interval:
        say("  بالكاش، من %d قياسات: النسبة بين %.2f و%.2f."
            % (len(py_runs), interval["low"], interval["high"]))
        if interval["overlaps_one"]:
            say("  والمدى ده فيه ١: يعني الفرق مش باين من القياس ده. مش معناها إنهم"
                " زي بعض — معناها إن الأرقام دي مش كفاية تقول أيهم أسرع.")
        else:
            say("  والمدى كله فوق ١ أو تحته: الفرق باين من القياس ده، مش تقدير.")
    else:
        say("  مفيش قياسات كفاية للسخنة، فمفيش مدى يتقال.")
    say("  من غير كاش فيه قياس واحد لكل مسار، والقياس الواحد ملهوش مدى:"
        " الرقم بيتقال زي ما هو ومش بيتحكم عليه.")
    record_bench(interval, round(r_cold, 3))
    say("  ملاحظة: الأرقام دي للقراءة بس. الوقت الكلي لـ`ain index` فيه كمان كتابة"
        " الفهرس بالبايثون (index.json و hashes.json)، ودي نفسها في المسارين، فبتاكل جزء من الفرق.")
    say("  الأرقام دي من الجهاز اللي شغّلت عليه الأمر، مش من جهاز تاني.")
    say(READONLY_NOTE)
    return 0


# ---------------------------------------------------------------- cli

def cmd_ask_plan(args):
    """جملة عربي → خطة على الجهاز. مفيش موديل، ومفيش تنفيذ: الخطة بس.

    اللي بيرجع: الفعل اللي اتفهم، والفولدر، والخطة كبيانات، والأمر اللي
    بيتنفّذ (apply_argv)، وأمر الترجيع. ولو حاجة مش مفهومة، بيقول أي حاجة،
    بدل ما يرد إجابة عامة.
    """
    import ain_plan
    text = args.sentence if isinstance(args.sentence, str) else " ".join(args.sentence or [])
    result = ain_plan.plan(text)
    if getattr(args, "json", False):
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result.get("ok") else 2
    lang = "ar"
    try:
        from ain_io import decide_lang
        lang = decide_lang(os.environ.get("AIN_LANG") or "auto")
    except Exception:
        pass
    for line in ain_plan.describe(result, lang=lang):
        say(line)
    if not result.get("ok"):
        return 2
    return 0

def cmd_doctor(args):
    """يفحص النسخة المتسطّبة: كل وحدة بتتحمّل؟ والبارسر بيتبني؟ لو لأ، بيقول أنهي وحدة."""
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    import ain_io
    can_ar = (ain_io.decide_lang("ar" if os.environ.get("AIN_BIDI") == "1" else "auto") == "ar")

    def t(ar, en):
        say(ar if can_ar else en)

    t("عين %s — فحص النسخة المتسطّبة" % VERSION, "ain %s - checking the installed copy" % VERSION)
    t("  المكان: %s" % here, "  dir: %s" % here)
    t("  بايثون: %s" % sys.version.split()[0], "  python: %s" % sys.version.split()[0])
    files = sorted(f for f in os.listdir(here) if f.endswith(".py"))
    bad = []
    ok_count = 0
    for name in files:
        mod = name[:-3]
        if mod == "ain":
            continue
        try:
            __import__(mod)
            ok_count += 1
        except Exception as exc:
            bad.append((name, "%s: %s" % (type(exc).__name__, exc)))
    t("  الوحدات: %d اتحمّلت، %d فشلت (من %d ملف)" % (ok_count, len(bad), len(files) - 1),
      "  modules: %d loaded, %d failed (of %d files)" % (ok_count, len(bad), len(files) - 1))
    for name, err in bad:
        say("  FAIL: %s - %s" % (name, err))
    # ain_doctor is the per-subsystem report: one verdict per piece, and it returns
    # how many things do not work, so the exit code follows from it. Guarded because
    # ain_doctor is not on main yet: an unguarded import would break `ain doctor`,
    # and the install workflow runs doctor and fails on a non-zero exit.
    try:
        import ain_doctor
    except ModuleNotFoundError as exc:
        if exc.name != "ain_doctor":
            raise
        ain_doctor = None
    if ain_doctor is not None:
        return ain_doctor.run()
    optional = []
    try:
        import tkinter  # noqa: F401
        t("  النافذة: tkinter موجود.", "  window: tkinter present.")
    except Exception as exc:
        # النافذة اختيارية: الأوامر كلها بتشتغل من غيرها. بتتسجل «اختياري مش موجود»،
        # مش فشل، وإلا نسخة سليمة تبان مكسورة على جهاز مفيهوش tkinter.
        optional.append(("tkinter (ain win)", "%s: %s" % (type(exc).__name__, exc)))
        t("  النافذة: مش موجودة (%s). الاختياري ده بس: ain win مش هيشتغل، والباقي تمام."
          % type(exc).__name__,
          "  window: not available (%s). Optional only: ain win will not run, everything else is fine."
          % type(exc).__name__)
    parser_ok = True
    try:
        build_parser()
    except Exception as exc:
        parser_ok = False
        t("  الأوامر مش بتتبني: %s: %s" % (type(exc).__name__, exc),
          "  commands do not build: %s: %s" % (type(exc).__name__, exc))
    if bad or not parser_ok:
        say("")
        t("النسخة دي ناقصة. مفيش حاجة هتشتغل كده. شغّل سطر التثبيت تاني، ولو كرر، ابعت السطور دي.",
          "This copy is incomplete and nothing will run. Re-run the install line; if it repeats, send these lines.")
        return 2
    t("  الأوامر بتتبني تمام.", "  commands build fine.")
    if optional:
        for name, err in optional:
            say("  optional, missing: %s - %s" % (name, err))
        t("الأساسيات كلها سليمة. النافذة بس هي اللي مش موجودة (اختيارية).",
          "The core is fine. Only the window is missing, and it is optional.")
        return 0
    t("كل حاجة سليمة.", "Everything is fine.")
    return 0


def build_parser():
    p = argparse.ArgumentParser(
        prog="ain",
        description=(
            "عين — بيقرا اللابتوب ويسجّله، ويقرا اللي إنت بتديهوله، وبيرتّب فولدر لما تطلب. "
            "وما بيمسحش حاجة من نفسه: `ain do delete` بيعرض الخطة الأول، وبيمسح بـ--yes بس. "
            "افتراضيًا الملفات بتروح سلة المحذوفات و`ain do undo` بيرجّعها؛ "
            "ولو زوّدت --permanent مع --yes، المسح نهائي ومفيش ترجيع."),
    )
    p.add_argument("--version", action="version", version="ain " + VERSION)
    import ain_io
    ain_io.add_global_args(p)
    sub = p.add_subparsers(dest="cmd")

    pi = sub.add_parser("index", help="يفهرس المسارات ويسجّل كل ملف")
    pi.add_argument("roots", nargs="*", help="مسارات للفهرسة (افتراضيًا اللي في config.json)")
    pi.add_argument("--walker", action="store_true",
                    help="يجرّب الووكر بالرست بدل مسار البايثون (قارن الأول: ain bench)")
    pi.set_defaults(func=cmd_index)

    pc = sub.add_parser("changes", help="اللي اتغير من آخر فهرسة")
    pc.set_defaults(func=cmd_changes)

    pf = sub.add_parser("find", help="يدوّر في الأسماء والمسارات")
    pf.add_argument("words", nargs="+")
    pf.add_argument("--limit", type=int, default=20)
    pf.add_argument("--json", action="store_true",
                    help="النتيجة كبيانات للشاشة: المسارات والأحجام ووقت الفهرسة")
    pf.set_defaults(func=cmd_find)

    pb = sub.add_parser("big", help="أكبر الملفات")
    pb.add_argument("-n", "--n", type=int, default=20)
    pb.set_defaults(func=cmd_big)

    pd = sub.add_parser("dup", help="الملفات المتطابقة بالبصمة")
    pd.add_argument("--limit", type=int, default=30)
    pd.add_argument("--max-mb", type=int, default=DUP_MAX_MB,
                    help="أكبر حجم يتقارن بالبصمة (ميجا). الأكبر منه بيتخطى ويتقال.")
    pd.set_defaults(func=cmd_dup)

    ps = sub.add_parser("status", help="آخر فهرسة وحجم البيانات")
    ps.add_argument("--json", action="store_true",
                    help="الحالة كبيانات للشاشة: المسارات وعدد الملفات ووقت آخر فهرسة")
    ps.set_defaults(func=cmd_status)

    pb2 = sub.add_parser("bench", help="يقارن مسار البايثون والووكر بالرست على نفس الشجرة")
    pb2.add_argument("roots", nargs="*")
    pb2.set_defaults(func=cmd_bench)

    pdoc = sub.add_parser("doctor", help="يفحص إن النسخة المتسطّبة كل وحداتها موجودة والأوامر بتشتغل")
    pdoc.set_defaults(func=cmd_doctor)

    pr = sub.add_parser("roots", help="المسارات المفهرسة: list / add / remove")
    pr.add_argument("action", nargs="?", default="list", choices=["list", "add", "remove"])
    pr.add_argument("paths", nargs="*")
    pr.set_defaults(func=cmd_roots)

    import ain_mem
    ain_mem.add_subcommands(sub)
    import ain_brain
    ain_brain.add_subcommands(sub)
    import ain_pack
    ain_pack.add_subcommands(sub)
    import ain_learn
    ain_learn.add_subcommands(sub)
    import ain_do
    ain_do.add_subcommands(sub)
    import ain_vec
    ain_vec.add_subcommands(sub)
    import ain_auto
    ain_auto.add_subcommands(sub)
    import ain_live
    ain_live.add_subcommands(sub)
    import ain_goal
    ain_goal.add_subcommands(sub)
    import ain_health
    ain_health.add_subcommands(sub)
    import ain_apps
    ain_apps.add_subcommands(sub)
    import ain_files
    ain_files.add_subcommands(sub)
    import ain_inventory
    ain_inventory.add_subcommands(sub)
    import ain_ui
    ain_ui.add_subcommands(sub)
    import ain_resolve
    ain_resolve.add_subcommands(sub)
    import ain_skill
    ain_skill.add_subcommands(sub)
    import ain_win
    ain_win.add_subcommands(sub)
    import ain_drive
    ain_drive.add_subcommands(sub)
    pp = sub.add_parser("ask-plan", help="جملة عادية تتحوّل لخطة على الجهاز، من غير موديل")
    pp.add_argument("sentence", nargs="+")
    pp.add_argument("--json", action="store_true", help="الخطة كبيانات، للشاشة")
    pp.set_defaults(func=cmd_ask_plan)

    pc = sub.add_parser("config", help="أماكن البيانات: list / set")
    pc.add_argument("action", nargs="?", default="list", choices=["list", "set"])
    pc.add_argument("key", nargs="?", default=None)
    pc.add_argument("path", nargs="?", default=None)
    pc.set_defaults(func=lambda a: ain_brain.cmd_config(a))
    return p


def commit_suffix():
    """الكوميت اللي اتسطّبت منه النسخة، لو المثبّت كتبه. عشان نعرف بنتكلم عن إيه بالظبط."""
    here = os.path.dirname(os.path.abspath(__file__))
    for path in (os.path.join(here, "ain.commit"), os.path.join(HOME, "ain.commit")):
        try:
            if os.path.isfile(path):
                with open(path, encoding="ascii", errors="replace") as fh:
                    sha = fh.read().strip()
                if sha:
                    return " (commit %s)" % sha[:12]
        except Exception:
            continue
    return ""


def int_safe(value, default):
    """إعدادات الملف ممكن تكون اتعدّلت بإيد: قيمة غلط مايوقفش الأداة."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def main(argv=None):
    setup_stdout()
    argv = list(sys.argv[1:] if argv is None else argv)
    # الاتنين دول بيشتغلوا قبل ما الأوامر تتبني، عشان النسخة المكسورة تقدر
    # تقول إنها مكسورة بدل ما ترمي ModuleNotFoundError من غير تفسير.
    if argv and argv[0] == "doctor":
        if "--lang" in argv:
            pos = argv.index("--lang")
            if pos + 1 < len(argv) and argv[pos + 1] == "ar":
                os.environ["AIN_BIDI"] = "1"
            elif pos + 1 < len(argv) and argv[pos + 1] == "en":
                os.environ["AIN_BIDI"] = "0"
        return cmd_doctor(None)
    if argv and argv[0] in ("--version", "-v"):
        say("ain %s%s" % (VERSION, commit_suffix()))
        return 0
    import ain_io
    argv, forced_lang, want_save = ain_io.extract_flags(argv)
    parser = build_parser()
    lang = ain_io.decide_lang(forced_lang)
    if lang == "en":
        try:
            import ain_help_en
            ain_help_en.apply_english(parser)
        except Exception:
            pass
    args = parser.parse_args(argv)
    if want_save and hasattr(args, "save"):
        # --save بيشيله extract_flags قبل argparse، فالأمر نفسه ما كانش بيشوفه.
        args.save = True
    if not getattr(args, "func", None):
        parser.print_help()
        return 0
    lang = ain_io.decide_lang(forced_lang)
    cmd_name = " ".join([getattr(args, "cmd", "") or "",
                         getattr(args, "action", "") or ""]).strip()
    ain_core_out_config("console" if lang == "ar" else "buffer", lang, cmd_name)
    code = 0
    try:
        code = args.func(args)
    except KeyboardInterrupt:
        say("")
        say("اتوقفت. مفيش حاجة اتغيرت بره فولدر البيانات.")
        code = 130
    except Exception as exc:
        # أي خطأ مش متوقع: سطر واحد بالإنجليزي، وكود خروج 1. قبل كده كان بيطلع
        # traceback، والـfinally كان بيطبع "exit 0" قبله.
        say2("مشيت على خطأ مش متوقع: %s: %s" % (type(exc).__name__, str(exc)[:200]),
             "stopped on an unexpected error: %s: %s" % (type(exc).__name__, str(exc)[:200]))
        code = 1
    except BrokenPipeError:
        try:
            sys.stdout.close()
        except Exception:
            pass
        code = 0
    finally:
        try:
            ain_io.flush(cmd_name, code, facts=out_facts(), save=want_save)
        except Exception as exc:
            print("ain %s: exit %s (could not write the output file: %s)"
                  % (cmd_name, code, type(exc).__name__))
    return code


if __name__ == "__main__":
    sys.exit(main())
