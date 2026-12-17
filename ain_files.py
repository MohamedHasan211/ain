#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Ain - the files on this machine, and where every fact about them came from.

`ain index` already walks the folders he chose and records, for every file, its
size, its date and (when it is small enough) its hash. This module is the
answering side of that: it reads the index, and it answers three questions in
a form the Files screen can show without adding anything of its own.

  files status   what the index is: which file, written when, which folders it
                 read, what it left out, and what this build never does
  files search   every file whose path contains the words he typed
  files recent   the newest files in the index
  files reveal   open the folder that holds one file (nothing is changed)

Honesty rules, the same ones the driving module follows:
  * every row says which index file it came from and when that file was
    written, and which of its fields came from the index and which were read
    off the disk just now;
  * every row is checked against the disk before it is shown, so a file that
    changed after the index, or is gone, says so on its own line instead of
    looking current;
  * a field the index never recorded says it was not recorded, and why, rather
    than being filled in;
  * no index at all is a refusal that says so, never an empty list that could
    be read as "there is nothing here";
  * nothing is deleted, moved, renamed, uploaded or sent. The only thing that
    can change on disk is the folder a reveal opens, and that changes nothing.
"""

import json
import os
import subprocess
import sys
import time
from datetime import datetime

from ain_core import (
    INDEX_PATH,
    SKIP_DIR_NAMES,
    read_json,
)

MAX_LIMIT = 500

# The reasons `ain index` records for a folder it did not read. They are written
# in Arabic by the scanner, so each one is matched here and answered in English
# rather than printed at him. Anything that does not match a known shape is
# counted and named as uncategorised: no guessing at what it meant.
SKIP_SHAPES = [
    ("permission", "the system refused permission"),
    ("unreadable", "could not be read"),
    ("too-deep", "deeper than the folder limit"),
    ("link", "a junction or symlink, not followed"),
    ("hidden", "a hidden folder"),
    ("excluded", "excluded by name"),
]


def _plural(n, one, many=None):
    if many is None:
        many = one + "s"
    return "%d %s" % (n, one if n == 1 else many)


def _bytes_text(n):
    """A size in English, the way the screen says it. The engine's own helper
    speaks Arabic, and this screen is English everywhere."""
    n = int(n or 0)
    if n < 1024:
        return _plural(n, "byte")
    for unit, size in (("KB", 1024), ("MB", 1024 ** 2), ("GB", 1024 ** 3), ("TB", 1024 ** 4)):
        if n < size * 1024 or unit == "TB":
            return "%.1f %s" % (n / float(size), unit)
    return "%d bytes" % n


def _duration_text(seconds):
    seconds = float(seconds or 0)
    if seconds < 1:
        return "under a second"
    if seconds < 90:
        return _plural(int(round(seconds)), "second")
    if seconds < 5400:
        return _plural(int(seconds // 60), "minute")
    return _plural(int(seconds // 3600), "hour")


def _stamp(ts):
    """A date as this machine shows it, with its offset, so it cannot be read as
    another machine's clock."""
    if not ts:
        return "not recorded"
    try:
        return datetime.fromtimestamp(int(ts)).astimezone().strftime("%Y-%m-%d %H:%M:%S %z")
    except (ValueError, OSError, OverflowError):
        return "not a date this machine can show"


def _age_text(seconds):
    if seconds is None:
        return "unknown"
    if seconds < 0:
        return "in the future, which means the clock moved"
    if seconds < 90:
        return "just now"
    if seconds < 5400:
        return _plural(int(seconds // 60), "minute") + " ago"
    if seconds < 172800:
        return _plural(int(seconds // 3600), "hour") + " ago"
    return _plural(int(seconds // 86400), "day") + " ago"


def _shape_of(reason):
    """Which known shape a recorded skip reason has, by its own words."""
    text = str(reason or "")
    if "صلاحيات" in text or "رفض" in text:
        return "permission"
    if "مقدرتش أقرا" in text:
        return "unreadable"
    if "أعمق" in text:
        return "too-deep"
    if "رابط" in text:
        return "link"
    if "مخفي" in text:
        return "hidden"
    if "مستثنى" in text:
        return "excluded"
    return "other"


def _skip_label(shape):
    for key, label in SKIP_SHAPES:
        if key == shape:
            return label
    return "recorded with a reason this screen has no category for"


# ------------------------------------------------------------------ the index
def load_index():
    """The index, plus the one fact the screen needs first: is there one at all."""
    if not os.path.exists(INDEX_PATH):
        return None, {
            "ok": False,
            "code": "NO_INDEX",
            "why": "there is no index on this machine yet, so there is nothing to answer from",
            "note": "Nothing has been read. Run `ain index` once and this screen has something to read.",
            "looked_for": INDEX_PATH,
        }
    try:
        data = read_json(INDEX_PATH)
    except Exception as exc:  # a damaged index is a fact, not a crash
        return None, {
            "ok": False,
            "code": "BAD_INDEX",
            "why": "the index file is there but could not be read: %s" % (exc,),
            "looked_for": INDEX_PATH,
        }
    if not isinstance(data, dict) or not isinstance(data.get("files"), dict):
        return None, {
            "ok": False,
            "code": "BAD_INDEX",
            "why": "the index file is there but does not hold a file list",
            "looked_for": INDEX_PATH,
        }
    return data, None


def _index_facts(index):
    written = index.get("scanned_at") or 0
    age = (time.time() - float(written)) if written else None
    try:
        size_bytes = os.path.getsize(INDEX_PATH)
    except OSError:
        size_bytes = None
    files = index.get("files") or {}
    return {
        "path": INDEX_PATH,
        "size_bytes": size_bytes,
        "size_text": _bytes_text(size_bytes or 0),
        "written_at": written,
        "written_at_text": _stamp(written) if written else (index.get("scanned_at_text") or "not recorded"),
        "age_seconds": int(age) if age is not None else None,
        "age_text": _age_text(age),
        "files": index.get("file_count", len(files)),
        "folders": index.get("dirs"),
        "bytes": index.get("total_bytes"),
        "bytes_text": _bytes_text(index.get("total_bytes") or 0),
        "hashed": index.get("hashed_count"),
        "walker": index.get("walker") or "not recorded",
        "roots": index.get("roots") or [],
        "missing_roots": index.get("missing_roots") or [],
    }


def _read_lines(index, facts):
    """What the index read, in its own terms."""
    lines = []
    lines.append("The index is %s (%s), written %s, %s."
                 % (facts["path"], facts["size_text"], facts["written_at_text"], facts["age_text"]))
    roots = facts["roots"]
    lines.append("Folders it read: %s." % (", ".join(roots) if roots else "none recorded"))
    if facts["missing_roots"]:
        lines.append("Folders that were not there when it ran: %s." % ", ".join(facts["missing_roots"]))
    lines.append("It holds %s in %s, %s in total."
                 % (_plural(facts["files"] or 0, "file"), _plural(facts["folders"] or 0, "folder"),
                    facts["bytes_text"]))
    hashed = facts["hashed"]
    if hashed is None:
        lines.append("Hashes: not recorded in this index.")
    elif hashed == facts["files"]:
        lines.append("Hashes: recorded for every file.")
    else:
        lines.append("Hashes: recorded for %s of %s; the rest were only measured by name, size and date."
                     % (_plural(hashed, "file"), facts["files"]))
    walker = facts["walker"]
    lines.append("It was walked by %s."
                 % ("the Rust walker" if walker == "rust" else
                    ("the Python walker" if walker == "python" else "a walker it did not name")))
    excluded = index.get("excluded_dirs")
    if excluded is not None:
        lines.append("Left out by name: %s. The names it never walks into: %s."
                     % (_plural(excluded, "folder"),
                        ", ".join(sorted(SKIP_DIR_NAMES))))
    hidden = index.get("hidden_files")
    if hidden is not None:
        lines.append("Hidden files left out: %s." % _plural(hidden, "file"))
    cloud = index.get("cloud_skipped")
    if cloud is not None:
        lines.append("Files that live only in the cloud left alone: %s (reading one would download it)."
                     % _plural(cloud, "file"))
    skipped = index.get("skipped") or []
    if skipped:
        counts = {}
        for pair in skipped:
            reason = pair[1] if isinstance(pair, (list, tuple)) and len(pair) > 1 else ""
            shape = _shape_of(reason)
            counts[shape] = counts.get(shape, 0) + 1
        parts = ["%s: %s" % (_skip_label(shape), _plural(n, "folder")) for shape, n in sorted(counts.items())]
        lines.append("Folders it could not read: %s (%s)." % (_plural(len(skipped), "folder"), "; ".join(parts)))
    else:
        lines.append("Every folder in those roots was read without a problem.")
    return lines


def _limit_lines():
    """What this build never does, said plainly rather than implied."""
    return [
        "It reads names, sizes, dates and hashes from the index. It does not read inside any file.",
        "It never deletes, moves, renames, uploads or sends anything. Nothing leaves this machine.",
        "It does not download a file that lives only in the cloud: reading one would pull it down.",
        "The index is a picture from the moment it was written. A file changed after that is not in it "
        "until the index runs again, and every row below says whether the disk still matches it.",
    ]


# ------------------------------------------------------------------ the rows
def _row(path, info, written_at_text):
    index_size = int(info.get("s") or 0)
    index_mtime = int(info.get("m") or 0)
    row = {
        "path": path,
        "folder": os.path.dirname(path),
        "name": os.path.basename(path),
        "size": index_size,
        "size_text": _bytes_text(index_size),
        "modified": index_mtime,
        "modified_text": _stamp(index_mtime),
        "hash": info.get("h"),
        "index_says": {
            "size": index_size,
            "size_text": _bytes_text(index_size),
            "modified": index_mtime,
            "modified_text": _stamp(index_mtime),
        },
        "source": "the index file %s, written %s" % (INDEX_PATH, written_at_text),
    }
    row["fields"] = {
        "size": "the index",
        "modified": "the index",
        "hash": ("the index" if info.get("h")
                 else "not recorded: the file was bigger than the hash limit, or could not be read"),
    }
    try:
        st = os.stat(path)
    except FileNotFoundError:
        row["freshness"] = "gone"
        row["freshness_text"] = ("not on disk now. The index still has it from %s; the file has been "
                                 "deleted or moved since." % written_at_text)
        return row
    except OSError as exc:
        row["freshness"] = "unreadable"
        row["freshness_text"] = "could not be checked on the disk now: %s" % (exc.strerror or exc,)
        return row
    disk_mtime = int(st.st_mtime)
    row["disk"] = {"size": st.st_size, "size_text": _bytes_text(st.st_size),
                   "modified": disk_mtime, "modified_text": _stamp(disk_mtime)}
    row["fields"]["size"] = "the index, and the disk now"
    row["fields"]["modified"] = "the index, and the disk now"
    if st.st_size == index_size and disk_mtime == index_mtime:
        row["freshness"] = "matches"
        row["freshness_text"] = ("the disk matches the index: %s, changed %s"
                                 % (_bytes_text(st.st_size), _stamp(disk_mtime)))
    else:
        row["freshness"] = "changed"
        row["freshness_text"] = ("changed after the index was written. The index says %s, changed %s; "
                                 "the disk says %s, changed %s."
                                 % (_bytes_text(index_size), _stamp(index_mtime),
                                    _bytes_text(st.st_size), _stamp(disk_mtime)))
    return row


def _rows_answer(index, picked, matched, shown, limit, started, extra=None):
    facts = _index_facts(index)
    written = facts["written_at_text"]
    rows = [_row(path, index["files"][path], written) for path in picked]
    answer = {
        "ok": True,
        "index": facts,
        "count": len(rows),
        "matched": matched,
        "shown": shown,
        "truncated": matched > shown,
        "limit": limit,
        "rows": rows,
        "read": _read_lines(index, facts),
        "limits": _limit_lines(),
        "checked_at": time.time(),
        "checked_at_text": _stamp(time.time()),
        "seconds": round(time.time() - started, 2),
    }
    if extra:
        answer.update(extra)
    return answer


# ------------------------------------------------------------------ operations
def index_now():
    """Read the folders again, the same way `ain index` does, and answer in data.

    The scan itself and the writing of the index are the engine's own, called
    here rather than copied: one walker, one index shape. What this adds is an
    English account of what was read, because the screen shows his laptop, not
    a terminal that can render the engine's Arabic.
    """
    started = time.time()
    try:
        import ain
    except Exception as exc:
        return {"ok": False, "code": "NO_SCANNER",
                "why": "the part of the engine that reads folders could not be loaded: %s" % (exc,)}
    # Whether a folder had been chosen is read before anything is written: the
    # engine fills in a default config, and saying "the folders set in it" after
    # it wrote them would be a claim about a choice he never made.
    had_config = os.path.exists(ain.CONFIG_PATH)
    cfg = ain.load_config() or {}
    roots = [str(r) for r in (cfg.get("roots") or []) if str(r).strip()]
    if had_config and roots:
        source = "the folders set in %s" % ain.CONFIG_PATH
    elif roots:
        source = ("nothing had been chosen yet, so it read the home folder and recorded that in %s"
                  % ain.CONFIG_PATH)
    else:
        roots = [os.path.expanduser("~")]
        source = "nothing had been chosen yet, so it read the home folder"
    hash_max = int(ain.int_safe(cfg.get("hash_max_mb"), ain.HASH_DEFAULT_MB)) * 1024 * 1024
    hash_cache = read_json(ain.HASHES_PATH, {}) or {}
    result, walker = ain.scan_any(roots, hash_max, hash_cache, verbose=False, use_walker=True)
    index, had_previous = ain.save_index(result, walker)
    facts = _index_facts(index)
    read = _read_lines(index, facts)
    read.insert(0, "Folders: %s (%s)." % (", ".join(index.get("roots") or []), source))
    read.insert(1, "It took %s to read them." % _duration_text(result.get("duration") or 0))
    if had_previous:
        read.append("The index that was here before is kept, and `ain changes` compares the two.")
    return {
        "ok": True,
        "index": facts,
        "read": read,
        "limits": _limit_lines(),
        "roots_source": source,
        "seconds": round(time.time() - started, 2),
        "checked_at": time.time(),
        "checked_at_text": _stamp(time.time()),
    }


def status():
    started = time.time()
    index, refusal = load_index()
    if refusal:
        refusal["limits"] = _limit_lines()
        refusal["checked_at"] = time.time()
        refusal["checked_at_text"] = _stamp(time.time())
        return refusal
    facts = _index_facts(index)
    return {
        "ok": True,
        "index": facts,
        "read": _read_lines(index, facts),
        "limits": _limit_lines(),
        "checked_at": time.time(),
        "checked_at_text": _stamp(time.time()),
        "seconds": round(time.time() - started, 2),
    }


def search(words, limit=50):
    started = time.time()
    wanted = [str(w or "").strip().lower() for w in (words or []) if str(w or "").strip()]
    if not wanted:
        return {"ok": False, "code": "NO_WORDS",
                "why": "no words to look for, so nothing was looked up"}
    index, refusal = load_index()
    if refusal:
        refusal["limits"] = _limit_lines()
        return refusal
    files = index["files"]
    hits = []
    for path in files:
        low = path.lower()
        if all(w in low for w in wanted):
            hits.append(path)
    hits.sort(key=lambda p: int((files[p] or {}).get("m") or 0), reverse=True)
    limit = max(1, min(int(limit or 50), MAX_LIMIT))
    shown_paths = hits[:limit]
    extra = {"words": wanted}
    if not hits:
        extra["note"] = ("the index holds %s, and none of them has all of: %s"
                         % (_plural(len(files), "file"), ", ".join(wanted)))
    return _rows_answer(index, shown_paths, len(hits), len(shown_paths), limit, started, extra)


def recent(limit=20, days=None):
    started = time.time()
    index, refusal = load_index()
    if refusal:
        refusal["limits"] = _limit_lines()
        return refusal
    files = index["files"]
    floor = None
    if days:
        floor = time.time() - float(days) * 86400
    picked = []
    for path, info in files.items():
        m = int((info or {}).get("m") or 0)
        if floor is not None and m < floor:
            continue
        picked.append((m, path))
    picked.sort(reverse=True)
    limit = max(1, min(int(limit or 20), MAX_LIMIT))
    paths = [path for _m, path in picked[:limit]]
    extra = {"days": days}
    if not picked:
        extra["note"] = ("the index holds %s and none of them was changed in the last %s"
                         % (_plural(len(files), "file"), _plural(int(days), "day")))
    return _rows_answer(index, paths, len(picked), len(paths), limit, started, extra)


def reveal(path):
    """Open the folder that holds one file. This changes nothing on the disk."""
    started = time.time()
    index, refusal = load_index()
    if refusal:
        refusal["limits"] = _limit_lines()
        return refusal
    target = str(path or "")
    if not target:
        return {"ok": False, "code": "NO_PATH", "why": "no file was named"}
    if target not in index["files"]:
        return {"ok": False, "code": "NOT_INDEXED",
                "why": "that file is not in the index, so this screen has not read it",
                "looked_for": target}
    if not os.path.exists(target):
        return {"ok": False, "code": "GONE",
                "why": "the file is not on the disk any more; the folder it was in is all that is left",
                "looked_for": target}
    folder = os.path.dirname(target) or "."
    # Starting an opener is not the same as a folder appearing. On Windows the
    # call itself fails when there is nothing to open it with; everywhere else
    # the opener reports back, and its own answer decides what this says.
    opener = ""
    try:
        if hasattr(os, "startfile"):
            opener = "the system's own folder window"
            os.startfile(folder)
        else:
            opener = "open" if sys.platform == "darwin" else "xdg-open"
            try:
                res = subprocess.run([opener, folder], capture_output=True, timeout=25,
                                     text=True, encoding="utf-8", errors="replace")
            except subprocess.TimeoutExpired:
                # Still running: the opener took the folder and is waiting on a
                # window of its own. That is the normal case for a file manager.
                res = None
            if res is not None and res.returncode != 0:
                said = [l.strip() for l in ((res.stderr or "") + (res.stdout or "")).split("\n") if l.strip()]
                return {"ok": False, "code": "COULD_NOT_OPEN", "folder": folder, "file": target,
                        "why": "the folder was not opened: %s said %s"
                               % (opener, (said[-1] if said else "nothing")[:200])}
    except FileNotFoundError:
        return {"ok": False, "code": "NO_OPENER", "folder": folder, "file": target,
                "why": "this machine has no program that opens a folder (%s is not here)" % (opener or "the opener")}
    except Exception as exc:
        return {"ok": False, "code": "COULD_NOT_OPEN",
                "why": "the folder could not be opened: %s" % (exc,), "folder": folder}
    return {"ok": True, "folder": folder, "file": target, "opener": opener,
            "note": "opened the folder with %s. Nothing was changed, moved or deleted." % opener,
            "seconds": round(time.time() - started, 2)}


# ------------------------------------------------------------------ reporting
def _log_action(action, answer):
    """Every look the screen takes is written where he can see it, refusals too."""
    try:
        import ain_obs
    except Exception:
        return
    a = answer or {}
    ok = bool(a.get("ok"))
    inputs = {
        "action": action,
        "index": INDEX_PATH,
        "code": a.get("code"),
        "rows": a.get("count"),
        "matched": a.get("matched"),
        "words": a.get("words"),
        "path": a.get("file") or a.get("looked_for"),
    }
    subject = " ".join(a.get("words") or []) if a.get("words") else (a.get("file") or INDEX_PATH)
    if ok:
        if action in ("search", "recent"):
            detail = "%s shown of %s" % (a.get("shown"), a.get("matched"))
        elif action == "reveal":
            detail = "opened the folder"
        elif action == "index":
            detail = "read the folders: %s files" % (a.get("index", {}).get("files"),)
        else:
            detail = "read the index"
    else:
        detail = a.get("why") or a.get("code") or "refused"
    try:
        ain_obs.record("files." + action, subject,
                       {"name": "files." + action, "value": 1 if ok else 0, "inputs": inputs}, detail)
    except Exception:
        pass


def _emit(action, answer, as_json):
    _log_action(action, answer)
    if as_json:
        print(json.dumps(answer, ensure_ascii=False))
        return 0
    if answer.get("ok"):
        for line in answer.get("read") or []:
            print(line)
        if answer.get("note"):
            print("  " + answer["note"])
        if answer.get("truncated"):
            print("  showing %s of %s" % (answer.get("shown"), answer.get("matched")))
        for row in answer.get("rows") or []:
            print("  %s" % row["path"])
            print("    %s  %s" % (row["size_text"], row["modified_text"]))
            print("    %s" % row["freshness_text"])
        for line in answer.get("limits") or []:
            print("  " + line)
        return 0
    print("could not: %s - %s" % (answer.get("code"), answer.get("why")))
    if answer.get("note"):
        print("  " + answer["note"])
    return 1


def cmd_files(args):
    action = getattr(args, "action", "status") or "status"
    as_json = getattr(args, "json", False)
    if action == "index":
        return _emit("index", index_now(), as_json)
    if action == "status":
        return _emit("status", status(), as_json)
    if action == "search":
        return _emit("search", search(getattr(args, "words", None), getattr(args, "limit", 50)), as_json)
    if action == "recent":
        return _emit("recent", recent(getattr(args, "limit", 20), getattr(args, "days", None)), as_json)
    if action == "reveal":
        return _emit("reveal", reveal(getattr(args, "path", None)), as_json)
    print(json.dumps({"ok": False, "code": "UNKNOWN_ACTION", "why": action}))
    return 2


def add_subcommands(sub):
    p = sub.add_parser("files", help="The files on this machine: what the index holds, and where each fact came from")
    p.add_argument("action", nargs="?", default="status",
                   choices=["index", "status", "search", "recent", "reveal"])
    p.add_argument("words", nargs="*", default=[], help="for search: every word must appear in the path")
    p.add_argument("--limit", type=int, default=None, help="how many rows to show")
    p.add_argument("--days", type=float, default=None, help="for recent: only files changed in the last N days")
    p.add_argument("--path", default=None, help="for reveal: the file whose folder to open")
    p.add_argument("--json", action="store_true", help="the answer as data")
    p.set_defaults(func=cmd_files)


def main(argv=None):
    import argparse
    from ain_core import setup_stdout
    setup_stdout()
    p = argparse.ArgumentParser(prog="ain files")
    sub = p.add_subparsers(dest="cmd")
    add_subcommands(sub)
    args = p.parse_args(argv)
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
