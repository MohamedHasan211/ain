#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Arabic string coverage gate for ain.

Every Arabic string literal in the user-facing source has to be one of three
things, and this file proves which:

  1. translated - ain_msg_en.translate() turns the line it builds into English,
     and the report names the rule that matched it;
  2. paired - it is the Arabic half of a t()/say2()/_pick() call, or the key of
     an entry in a table that carries its English value next to it;
  3. accounted data - listed in tests/arabic_allowlist.json with a one-line
     reason: a regex, a keyword list, a folder name, a log diagnosis.

Anything else fails the gate, and the failure names the file, the line and the
literal.

ain_msg_en.py and ain_help_en.py are the translation tables themselves: the
Arabic there is the data the rules and the help map are made of, so those two
files are named here and not scanned. That is a stated exclusion, not coverage.

What this cannot see, stated plainly so nobody reads it as full coverage:
- strings built at runtime (concatenation, format(), joins, f-strings whose
  Arabic comes from a variable): there is no literal to find;
- Arabic that arrives from data - file names, search words, a page title;
- whether a rule is CORRECT. A rule that fires and produces bad English passes
  this gate. It proves nothing is silently uncovered, not that the English is
  right;
- Rust (walker/src/main.rs) and any non-Python file.

One limit of the tests that run this, said here so nobody assumes otherwise: the
wrapper in the suite cannot catch this file importing the wrong ain_msg_en,
because the suite already has the repo root on sys.path, so the import succeeds
there either way. That failure is caught only by running this file as a script,
which is how it is meant to run, and that is what the self-check is for.

How an allowlist entry is decided, so the next person follows this instead of
inventing their own rule. Find the line that uses the string and read what
happens to it: if it reaches the screen - say(), print(), an exception that
prints, argparse help - it is a message and it needs a rule or a paired English,
never an entry here. If it never reaches the screen (a word compared against what
the user typed, a stopword set, a regex, a folder name that exists on disk, a
script written out to a file, a prompt sent to a model, a phrase the code
compares against), it is data and gets an entry with one line saying which of
those it is. When you cannot tell, run the command that uses it and look at the
output; do not guess in either direction. Prefer one scope entry naming a table
or a function over many exact entries, because the scope entry pins a count and
an exact entry only pins one line. Never add an entry because a rule is hard to
write: that is the one reason that is always wrong.

Usage:
    python tests/check_arabic_coverage.py            # gate: exit 1 on a gap
    python tests/check_arabic_coverage.py --report   # counts, and the gaps, exit 0
"""

import ast
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
ALLOWLIST = os.path.join(HERE, "arabic_allowlist.json")
ARABIC = re.compile(r"[\u0600-\u06ff]")

# The rules and the help map live in the modules next to this file, so the repo
# root has to be importable even when this runs as a script from tests/.
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# The user-facing surface: the modules that print for him. tests/ and the
# walker are out of scope, and the checker says so rather than implying more.
SOURCES = ["ain.py", "ain_core.py", "ain_io.py", "ain_brain.py", "ain_mem.py",
           "ain_skill.py", "ain_do.py", "ain_live.py", "ain_goal.py", "ain_health.py",
           "ain_apps.py", "ain_pack.py", "ain_resolve.py", "ain_vec.py", "ain_ui.py",
           "ain_win.py", "ain_auto.py", "ain_learn.py", "ain_fetch.py", "ain_walk.py"]

# The translation tables: the Arabic in these IS the data the rules and the help
# map are built from. Named here so the exclusion is visible.
TABLES = ["ain_msg_en.py", "ain_help_en.py"]

# A call that carries the Arabic and its English side by side.
PAIRED_CALLS = ("t", "say2", "_pick")


def load_allowlist():
    """(exact entries by (file, text), scope entries by (file, scope))."""
    exact, scopes = {}, {}
    if not os.path.isfile(ALLOWLIST):
        return exact, scopes
    with io.open(ALLOWLIST, encoding="utf-8") as f:
        raw = json.load(f)
    for item in raw.get("allowed", []):
        # keyed by line too: the same word can be data in one place and a message in
        # another, and an entry here must not cover an occurrence nobody looked at.
        exact[(item["file"], item.get("line"), item["text"])] = item.get("why") or ""
    for item in raw.get("scopes", []):
        scopes[(item["file"], item["scope"])] = (item.get("count", -1), item.get("why") or "")
    return exact, scopes


def _scope_of(tree):
    """The name a literal sits under: a module-level assignment, or a function."""
    parent = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parent[child] = node
    out = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
            continue
        name = None
        p = parent.get(node)
        while p is not None:
            if name is None and isinstance(p, (ast.FunctionDef, ast.AsyncFunctionDef)):
                name = p.name
            if name is None and isinstance(p, ast.Assign):
                for target in p.targets:
                    if isinstance(target, ast.Name):
                        name = target.id
                        break
                    if isinstance(target, ast.Attribute):
                        name = target.attr
                        break
            p = parent.get(p)
        out[id(node)] = name or "<module>"
    return out


def _sample(literal):
    """The line this literal builds, with numbers in place of the arguments."""
    text = literal
    text = text.replace("%s", "1").replace("%d", "1").replace("%.1f", "1.0")
    text = re.sub(r"%\(\w+\)[sdf]", "1", text)
    text = text.replace("%%", "%")
    return text


def _rule_for(sample):
    """The rule that matches this line, or None when nothing does."""
    try:
        import ain_msg_en
    except Exception:
        return None
    for pattern in getattr(ain_msg_en, "COMPILED", []):
        try:
            if pattern.match(sample):
                return pattern.pattern
        except Exception:
            continue
    try:
        if ain_msg_en.translate(sample) is not None:
            return "translate() (ordered pass, no single pattern)"
    except Exception:
        return None
    return None


def _paired_literals(tree):
    """Literals that sit in a t()/say2()/_pick() call next to their English."""
    found = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        name = getattr(fn, "id", None) or getattr(fn, "attr", None)
        if name not in PAIRED_CALLS or len(node.args) < 2:
            continue
        for arg in node.args[:1]:
            for sub in ast.walk(arg):
                if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                    found.add(id(sub))
    return found


def _table_keys(tree):
    """Arabic keys of a dict literal whose value is an English string."""
    found = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        for key, val in zip(node.keys, node.values):
            if isinstance(key, ast.Constant) and isinstance(key.value, str) \
                    and ARABIC.search(key.value) \
                    and isinstance(val, ast.Constant) and isinstance(val.value, str):
                found.add(id(key))
    return found


def _help_line(literal):
    """The English help line for this Arabic one, or None."""
    try:
        import ain_help_en
    except Exception:
        return None
    return ain_help_en.HELP_EN.get(literal)


def _tuple_pairs(tree):
    """Arabic followed by an English string in the same tuple: the pair is the point."""
    found = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Tuple) or len(node.elts) < 2:
            continue
        for first, second in zip(node.elts, node.elts[1:]):
            if isinstance(first, ast.Constant) and isinstance(first.value, str) \
                    and ARABIC.search(first.value) \
                    and isinstance(second, ast.Constant) and isinstance(second.value, str) \
                    and not ARABIC.search(second.value) and second.value.strip():
                found.add(id(first))
    return found


def _docstrings(tree):
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = getattr(node, "body", [])
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
                    and isinstance(body[0].value.value, str):
                found.add(id(body[0].value))
    return found


def scan_file(path):
    """(translated, paired, allowed, unaccounted) for one file."""
    with io.open(path, encoding="utf-8") as f:
        source = f.read()
    tree = ast.parse(source)
    docstrings = _docstrings(tree)
    paired = _paired_literals(tree) | _table_keys(tree) | _tuple_pairs(tree)
    allow, scopes = load_allowlist()
    scope_of = _scope_of(tree)
    scope_hits = {}
    scope_gaps = {}
    found = {"translated": [], "paired": [], "allowed": [], "unaccounted": []}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
            continue
        literal = node.value
        if not ARABIC.search(literal):
            continue
        line = node.lineno
        if id(node) in docstrings:
            found["allowed"].append((line, literal, "docstring: not printed"))
            continue
        if id(node) in paired:
            found["paired"].append((line, literal, "Arabic with its English next to it"))
            continue
        rule = _rule_for(_sample(literal))
        if rule:
            found["translated"].append((line, literal, rule))
            continue
        help_en = _help_line(literal)
        if help_en is not None:
            found["translated"].append((line, literal, "HELP_EN: " + help_en[:60]))
            continue
        why = allow.get((os.path.basename(path), line, literal))
        if why:
            found["allowed"].append((line, literal, why))
            continue
        scope_name = scope_of.get(id(node), "<module>")
        if (os.path.basename(path), scope_name) in scopes:
            scope_hits[scope_name] = scope_hits.get(scope_name, 0) + 1
            found["allowed"].append((line, literal, "scope " + scope_name))
            continue
        found["unaccounted"].append((line, literal, ""))
        scope_name = scope_of.get(id(node), "<module>")
        scope_gaps[scope_name] = scope_gaps.get(scope_name, 0) + 1
    found["scope_hits"] = scope_hits
    found["scope_gaps"] = scope_gaps
    found["scopes"] = scopes
    return found


def self_check():
    """Problems that make this gate meaningless. Empty means it can be trusted.

    The first version of this file imported ain_msg_en from tests/ instead of the
    repo root, so every rule lookup failed, nothing was translated, and it
    reported 0 translated / 1807 unaccounted while looking like it worked. A
    checker that cannot see is worse than no checker, so it now says so.
    """
    problems = []
    try:
        import ain_msg_en
    except Exception as exc:
        problems.append("ain_msg_en did not import: %s: %s" % (type(exc).__name__, exc))
    else:
        where = os.path.dirname(os.path.abspath(getattr(ain_msg_en, "__file__", "")))
        if where != ROOT:
            problems.append("ain_msg_en came from %s, not from %s: the rules being "
                            "checked are not this repo's" % (where, ROOT))
        if not getattr(ain_msg_en, "COMPILED", None):
            problems.append("ain_msg_en.COMPILED is empty: no rule can match anything")
        if not getattr(ain_msg_en, "RULES", None):
            problems.append("ain_msg_en.RULES is empty: no rule can match anything")
    try:
        import ain_help_en
    except Exception as exc:
        problems.append("ain_help_en did not import: %s: %s" % (type(exc).__name__, exc))
    else:
        where = os.path.dirname(os.path.abspath(getattr(ain_help_en, "__file__", "")))
        if where != ROOT:
            problems.append("ain_help_en came from %s, not from %s" % (where, ROOT))
        if not getattr(ain_help_en, "HELP_EN", None):
            problems.append("ain_help_en.HELP_EN is empty: no help line can match anything")
    scanned = 0
    for name in SOURCES:
        path = os.path.join(ROOT, name)
        if not os.path.isfile(path):
            problems.append("%s is not next to tests/: the scan would see nothing" % name)
            continue
        with io.open(path, encoding="utf-8") as f:
            scanned += len(ARABIC.findall(f.read()))
    if scanned < 1000:
        problems.append("only %d Arabic characters found in %d files: the scan is not "
                        "reading the source" % (scanned, len(SOURCES)))
    return problems


SCOPE_SEEN = {}
SCOPE_DECLARED = {}
ALL_SCOPES = []


def scope_problems(declared):
    """A scope entry whose count no longer matches: the list changed, so decide again."""
    problems = []
    for (name, scope), (count, _why) in sorted(declared.items()):
        actual = SCOPE_SEEN.get((name, scope), 0)
        if count != actual:
            problems.append("%s:%s is allowlisted for %d Arabic strings but now holds %d"
                            % (name, scope, count, actual))
    return problems


def coverage():
    """(totals, per_file, gaps) over every user-facing module."""
    totals = {"translated": 0, "paired": 0, "allowed": 0, "unaccounted": 0}
    gaps = []
    per_file = []
    for name in SOURCES:
        path = os.path.join(ROOT, name)
        if not os.path.isfile(path):
            continue
        found = scan_file(path)
        for scope, hits in (found.get("scope_hits") or {}).items():
            SCOPE_SEEN[(name, scope)] = hits
        for (fname, scope), spec in (found.get("scopes") or {}).items():
            if fname == name:
                SCOPE_DECLARED[(fname, scope)] = spec
        ALL_SCOPES.append((name, found.get("scope_gaps") or {}))
        for key in totals:
            totals[key] += len(found[key])
        per_file.append((name, len(found["translated"]), len(found["paired"]),
                         len(found["allowed"]), len(found["unaccounted"])))
        for line, literal, why in found["unaccounted"]:
            gaps.append((name, line, literal))
    return totals, per_file, gaps


def main(argv):
    report = "--report" in argv
    problems = self_check()
    if problems:
        print("the gate cannot see, so it proves nothing:")
        for problem in problems:
            print("  " + problem)
        return 2
    totals, per_file, gaps = coverage()
    drift = scope_problems(SCOPE_DECLARED)
    if drift:
        print("an allowlisted scope changed size, so its reason has to be looked at again:")
        for problem in drift:
            print("  " + problem)
        return 2
    print("arabic string coverage: %d translated, %d paired, %d accounted data, "
          "%d unaccounted" % (totals["translated"], totals["paired"],
                              totals["allowed"], totals["unaccounted"]))
    print("not scanned, by name: %s (the translation tables themselves)"
          % ", ".join(TABLES))
    if "--scopes" in argv:
        print("")
        print("unaccounted per scope (file, scope, count):")
        for name, found in ALL_SCOPES:
            for scope, count in sorted(found.items(), key=lambda kv: -kv[1]):
                print("  %-16s %-26s %4d" % (name, scope, count))
        return 0
    if report:
        print("")
        print("%-16s %10s %7s %7s %11s" % ("file", "translated", "paired", "data", "unaccounted"))
        for name, a, b, c, d in per_file:
            print("%-16s %10d %7d %7d %11d" % (name, a, b, c, d))
    if not gaps:
        print("every arabic literal in the user-facing source is accounted for")
        return 0
    print("")
    print("unaccounted arabic strings (%d). Each one is either a missing rule in "
          "ain_msg_en, an Arabic line with no English next to it, or an entry in "
          "tests/arabic_allowlist.json:" % len(gaps))
    for name, line, literal in gaps[:80]:
        print("  %s:%d  %s" % (name, line, literal.replace("\n", " ")[:110]))
    if len(gaps) > 80:
        print("  ... and %d more" % (len(gaps) - 80))
    return 0 if report else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
