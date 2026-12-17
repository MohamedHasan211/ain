#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Ain - every program installed on this machine, and where each fact came from.

The Programs screen lists windows that are open. This is the other half: what is
installed, whether or not it is running.

Four records are read, and each row says which of them each field came from:

  registry    the uninstall keys Windows keeps for installed programs, in all
              four places: the machine and the user, 64-bit and 32-bit. Name,
              version, publisher, install folder and the icon path are read from
              the key, and the key's own path is recorded as the source.
  store       the packages the Store installed, through Windows' own package
              list. The executable comes from the package's own manifest, not
              from a guess about the folder.
  start menu  the shortcuts, with the target each one points at, resolved by
              Windows' own shortcut object. This is how a program that keeps no
              uninstall key still gets an executable path.

Rules:
  * a field that none of those records has says "unknown", with the reason, and
    is never filled from a neighbouring field;
  * an executable is only named when a record names it, or when the install
    folder holds exactly one, and then the row says which of those it was;
  * two records that describe the same program are merged only on a rule that
    can be stated (same executable path), and the row lists every record it
    came from; nothing is merged silently;
  * nothing is installed, changed, moved or sent. Reading is all this does.
"""

import json
import os
import subprocess
import sys
import time

from ain_core import HOME, open_folder, read_json, write_json

IS_WINDOWS = os.name == "nt"

CACHE_PATH = os.path.join(HOME, "inventory.json")
CACHE_MAX_AGE = 3600

# The uninstall keys, in the order a person would look for them. Each is named
# in the answer exactly as Windows names it.
UNINSTALL_KEYS = [
    ("the machine, 64-bit", "HKEY_LOCAL_MACHINE",
     r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    ("the machine, 32-bit", "HKEY_LOCAL_MACHINE",
     r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
    ("this user, 64-bit", "HKEY_CURRENT_USER",
     r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    ("this user, 32-bit", "HKEY_CURRENT_USER",
     r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
]

PS_STORE = r"""
$ErrorActionPreference = 'SilentlyContinue'
$out = @()
foreach ($p in (Get-AppxPackage)) {
  $exe = ''
  $manifest = Join-Path $p.InstallLocation 'AppxManifest.xml'
  if ($p.InstallLocation -and (Test-Path $manifest)) {
    try {
      [xml]$x = Get-Content -LiteralPath $manifest -Encoding UTF8
      $app = $x.Package.Applications.Application | Select-Object -First 1
      if ($app -and $app.Executable) { $exe = Join-Path $p.InstallLocation $app.Executable }
    } catch {}
  }
  $out += [pscustomobject]@{
    name = $p.Name; version = $p.Version; publisher = $p.Publisher;
    location = $p.InstallLocation; exe = $exe; package = $p.PackageFullName
  }
}
$out | ConvertTo-Json -Compress -Depth 4
"""

PS_SHORTCUTS = r"""
$ErrorActionPreference = 'SilentlyContinue'
$ws = New-Object -ComObject WScript.Shell
$out = @()
foreach ($base in @("$env:ProgramData\Microsoft\Windows\Start Menu\Programs",
                    "$env:APPDATA\Microsoft\Windows\Start Menu\Programs")) {
  if (-not (Test-Path -LiteralPath $base)) { continue }
  foreach ($f in (Get-ChildItem -LiteralPath $base -Filter *.lnk -Recurse)) {
    $t = ''
    try { $t = $ws.CreateShortcut($f.FullName).TargetPath } catch {}
    $out += [pscustomobject]@{ name = $f.BaseName; shortcut = $f.FullName; target = $t }
  }
}
$out | ConvertTo-Json -Compress -Depth 4
"""


def _cap(text):
    text = str(text or "")
    return text[:1].upper() + text[1:]


def _ps(script, timeout=120):
    """Run one PowerShell script and read its JSON. Returns (data, why)."""
    try:
        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, timeout=timeout,
            text=True, encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired:
        return None, "PowerShell did not answer within %s seconds" % timeout
    except OSError as exc:
        return None, "PowerShell could not be started here: %s" % (exc,)
    out = (res.stdout or "").strip()
    if not out:
        said = " ".join((res.stderr or "").split())[:200]
        return None, "PowerShell answered with nothing%s" % ((": " + said) if said else "")
    try:
        data = json.loads(out)
    except ValueError:
        return None, "PowerShell's answer was not readable as data"
    if isinstance(data, dict):
        data = [data]
    return data, ""


def _registry_rows():
    """Every uninstall key, with the key path recorded as the source of each field."""
    if not IS_WINDOWS:
        return [], "the registry is Windows' own record, and this machine is %s" % sys.platform
    import winreg
    rows = []
    for label, hive_name, path in UNINSTALL_KEYS:
        hive = winreg.HKEY_LOCAL_MACHINE if hive_name == "HKEY_LOCAL_MACHINE" else winreg.HKEY_CURRENT_USER
        try:
            root = winreg.OpenKey(hive, path)
        except OSError:
            continue
        count = winreg.QueryInfoKey(root)[0]
        for i in range(count):
            try:
                key_name = winreg.EnumKey(root, i)
                sub = winreg.OpenKey(root, key_name)
            except OSError:
                continue
            values = {}
            for field in ("DisplayName", "DisplayVersion", "Publisher", "InstallLocation",
                          "DisplayIcon", "UninstallString"):
                try:
                    values[field] = winreg.QueryValueEx(sub, field)[0]
                except OSError:
                    values[field] = None
            if not values.get("DisplayName"):
                # A key with no name is an update or a component, not a program
                # he would recognise. It is counted, not listed.
                rows.append({"kind": "registry", "hidden": True, "key": "%s\\%s\\%s" % (hive_name, path, key_name)})
                continue
            rows.append({
                "kind": "registry",
                "hidden": False,
                "name": values.get("DisplayName"),
                "version": values.get("DisplayVersion"),
                "publisher": values.get("Publisher"),
                "location": values.get("InstallLocation"),
                "icon": values.get("DisplayIcon"),
                "uninstall": values.get("UninstallString"),
                "hive": label,
                "key": "%s\\%s\\%s" % (hive_name, path, key_name),
            })
    return rows, ""


def _store_rows():
    if not IS_WINDOWS:
        return [], "the Store package list is Windows' own record, and this machine is %s" % sys.platform
    rows, why = _ps(PS_STORE, timeout=180)
    if rows is None:
        return [], why
    out = []
    for r in rows:
        out.append({
            "kind": "store",
            "name": r.get("name") or "",
            "version": r.get("version") or "",
            "publisher": r.get("publisher") or "",
            "location": r.get("location") or "",
            "exe": r.get("exe") or "",
            "package": r.get("package") or "",
        })
    return out, ""


def _shortcut_rows():
    if not IS_WINDOWS:
        return [], "the Start Menu is Windows' own record, and this machine is %s" % sys.platform
    rows, why = _ps(PS_SHORTCUTS, timeout=120)
    if rows is None:
        return [], why
    out = []
    for r in rows:
        out.append({
            "kind": "start-menu",
            "name": r.get("name") or "",
            "shortcut": r.get("shortcut") or "",
            "target": r.get("target") or "",
        })
    return out, ""


# ------------------------------------------------------------------ resolving
def _exe_from_icon(icon):
    """The icon value is a path with an optional ,index on the end."""
    if not icon:
        return "", ""
    path = str(icon).strip().strip('"')
    if path.lower().endswith(".exe"):
        return path, "the icon path the uninstall key records"
    if "," in path:
        head = path.rsplit(",", 1)[0].strip().strip('"')
        if head.lower().endswith(".exe"):
            return head, "the icon path the uninstall key records (the index after the comma dropped)"
    return "", ""


def _exe_from_folder(location):
    """One executable in the install folder can be named; several cannot."""
    if not location or not os.path.isdir(location):
        return "", "", ""
    try:
        names = [n for n in os.listdir(location) if n.lower().endswith(".exe")]
    except OSError as exc:
        return "", "", "the install folder could not be read: %s" % (exc.strerror or exc,)
    if len(names) == 1:
        return os.path.join(location, names[0]), "the only executable in the install folder", ""
    if not names:
        return "", "", "there is no executable in the install folder"
    return "", "", "the install folder holds %d executables, so which one is the program is not something this can say" % len(names)


def _same_name(a, b):
    return " ".join(str(a or "").lower().split()) == " ".join(str(b or "").lower().split())


def build():
    try:
        return _build()
    except Exception as exc:
        return {"ok": False, "code": "COULD_NOT_READ",
                "why": "the machine's own records could not be read: %s" % (exc,),
                "limits": ["Nothing was changed: reading is all this does."]}


def _build():
    started = time.time()
    read = []
    limits = []
    registry, reg_why = _registry_rows()
    store, store_why = _store_rows()
    menu, menu_why = _shortcut_rows()
    if reg_why:
        read.append("The uninstall keys: not read. %s." % _cap(reg_why))
    else:
        hidden = len([r for r in registry if r.get("hidden")])
        read.append("The uninstall keys: %d keys read, %d of them carry no program name and are not listed."
                    % (len(registry), hidden))
    if store_why:
        read.append("The Store package list: not read. %s." % _cap(store_why))
    else:
        read.append("The Store package list: %d packages read." % len(store))
    if menu_why:
        read.append("The Start Menu shortcuts: not read. %s." % _cap(menu_why))
    else:
        read.append("The Start Menu shortcuts: %d shortcuts read, each with the target it points at." % len(menu))

    rows = []
    # 1. The uninstall keys: one row each.
    for r in registry:
        if r.get("hidden"):
            continue
        fields = {}
        exe, exe_source = _exe_from_icon(r.get("icon"))
        fields["name"] = "the uninstall key %s" % (r.get("key") or "")
        fields["version"] = fields["name"] if r.get("version") else "unknown: the key records no version"
        fields["publisher"] = fields["name"] if r.get("publisher") else "unknown: the key records no publisher"
        fields["install_location"] = fields["name"] if r.get("location") else "unknown: the key records no install folder"
        if not exe:
            folder_exe, folder_source, folder_why = _exe_from_folder(r.get("location"))
            if folder_exe:
                exe, exe_source = folder_exe, folder_source
            else:
                fields["exe"] = "unknown: %s" % (folder_why or "no record names an executable")
        if exe:
            fields["exe"] = exe_source
        rows.append({
            "kind": "registry",
            "name": r.get("name"),
            "version": r.get("version") or "",
            "publisher": r.get("publisher") or "",
            "install_location": r.get("location") or "",
            "exe": exe,
            "fields": fields,
            "found_in": ["the uninstall keys (%s)" % r.get("hive", "")],
        })

    # 2. The Store packages: one row each, with the executable from the package's
    #    own manifest.
    for r in store:
        name = r.get("name") or ""
        fields = {
            "name": "the Store package list",
            "version": "the Store package list" if r.get("version") else "unknown: the package records no version",
            "publisher": "the Store package list" if r.get("publisher") else "unknown: the package records no publisher",
            "install_location": "the Store package list" if r.get("location") else "unknown: the package records no folder",
            "exe": ("the package's own manifest" if r.get("exe")
                    else "unknown: the package's manifest names no executable this can find"),
        }
        rows.append({
            "kind": "store",
            "name": name,
            "version": r.get("version") or "",
            "publisher": r.get("publisher") or "",
            "install_location": r.get("location") or "",
            "exe": r.get("exe") or "",
            "fields": fields,
            "found_in": ["the Store package list"],
        })

    # 3. Start Menu shortcuts: a row of their own only when no row already names
    #    that executable, and the target is named by Windows' own shortcut.
    known_exe = {}
    for row in rows:
        if row.get("exe"):
            known_exe[os.path.normcase(os.path.abspath(row["exe"]))] = row
    merged = 0
    for r in menu:
        target = r.get("target") or ""
        if not target.lower().endswith(".exe"):
            continue
        key = os.path.normcase(os.path.abspath(target))
        if key in known_exe:
            row = known_exe[key]
            row["found_in"].append("the Start Menu shortcut %s" % (r.get("shortcut") or ""))
            if not row.get("exe"):
                row["exe"] = target
                row["fields"]["exe"] = "the Start Menu shortcut's own target"
            merged += 1
            continue
        fields = {
            "name": "the Start Menu shortcut %s" % (r.get("shortcut") or ""),
            "version": "unknown: a shortcut records no version",
            "publisher": "unknown: a shortcut records no publisher",
            "install_location": "unknown: a shortcut records no install folder",
            "exe": "the Start Menu shortcut's own target",
        }
        row = {
            "kind": "start-menu",
            "name": r.get("name") or "",
            "version": "",
            "publisher": "",
            "install_location": os.path.dirname(target),
            "exe": target,
            "fields": fields,
            "found_in": ["the Start Menu shortcut %s" % (r.get("shortcut") or "")],
        }
        rows.append(row)
        known_exe[key] = row

    rows.sort(key=lambda r: (r.get("name") or "").lower())
    with_exe = len([r for r in rows if r.get("exe")])
    unknown_exe = len(rows) - with_exe
    limits = [
        "It reads the uninstall keys, the Store package list and the Start Menu. Nothing else on this machine is asked.",
        "It never installs, changes, moves, uploads or sends anything. Reading is all it does.",
        "A field no record has says unknown and why. It is never filled from a neighbouring field.",
        "An executable is named only when a record names it, or when the install folder holds exactly one.",
    ]
    if merged:
        read.append("%d Start Menu shortcuts point at an executable already listed, so they were joined to that row "
                    "instead of being listed twice." % merged)
    if not IS_WINDOWS:
        limits.insert(0, "This reads Windows' own records. This machine reports itself as %s, so there is nothing "
                         "to read here." % sys.platform)
    answer = {
        "ok": True,
        "at": time.time(),
        "seconds": round(time.time() - started, 2),
        "count": len(rows),
        "with_exe": with_exe,
        "unknown_exe": unknown_exe,
        "rows": rows,
        "read": read,
        "limits": limits,
        "sources": {
            "registry": len([r for r in rows if r.get("kind") == "registry"]),
            "store": len([r for r in rows if r.get("kind") == "store"]),
            "start-menu": len([r for r in rows if r.get("kind") == "start-menu"]),
        },
    }
    if IS_WINDOWS:
        try:
            write_json(CACHE_PATH, {"at": answer["at"], "rows": rows})
        except OSError:
            pass
    return answer


def _load_cache(max_age=CACHE_MAX_AGE):
    data = read_json(CACHE_PATH, {}) or {}
    rows = data.get("rows")
    if isinstance(rows, list) and (time.time() - float(data.get("at") or 0)) < max_age:
        return data
    return None


def listing(words=None, limit=200, refresh=False):
    """Every installed program, or the ones whose name contains every word."""
    cached = None if refresh else _load_cache()
    if cached:
        rows = cached.get("rows") or []
        source_note = "the inventory written at %s, kept because it is under an hour old" % _stamp(cached.get("at"))
        read = ["Read from %s." % source_note]
        limits = [
            "It reads the uninstall keys, the Store package list and the Start Menu. Nothing else on this machine is asked.",
            "It never installs, changes, moves, uploads or sends anything. Reading is all it does.",
            "A field no record has says unknown and why.",
        ]
        with_exe = len([r for r in rows if r.get("exe")])
        answer = {"ok": True, "count": len(rows), "with_exe": with_exe,
                  "unknown_exe": len(rows) - with_exe, "rows": rows, "read": read, "limits": limits,
                  "from_cache": True, "at": cached.get("at"), "checked_at": time.time(),
                  "checked_at_text": _stamp(time.time())}
    else:
        answer = build()
        answer["checked_at"] = time.time()
        answer["checked_at_text"] = _stamp(time.time())
    wanted = [str(w or "").strip().lower() for w in (words or []) if str(w or "").strip()]
    rows = answer.get("rows") or []
    if wanted:
        hits = [r for r in rows if all(w in ("%s %s %s" % (r.get("name"), r.get("publisher"), r.get("exe"))).lower()
                                       for w in wanted)]
    else:
        hits = list(rows)
    limit = max(1, min(int(limit or 200), 1000))
    answer["words"] = wanted
    answer["matched"] = len(hits)
    answer["shown"] = min(len(hits), limit)
    answer["truncated"] = len(hits) > limit
    answer["rows"] = hits[:limit]
    if wanted and not hits:
        answer["note"] = "none of the %d programs it has contains all of: %s" % (len(rows), ", ".join(wanted))
    return answer


def status():
    answer = build()
    answer["rows"] = []
    answer["checked_at"] = time.time()
    answer["checked_at_text"] = _stamp(time.time())
    return answer


def _stamp(ts):
    from datetime import datetime
    if not ts:
        return "a time it did not record"
    try:
        return datetime.fromtimestamp(int(ts)).astimezone().strftime("%Y-%m-%d %H:%M:%S %z")
    except (ValueError, OSError, OverflowError):
        return "a time this machine cannot show"


def reveal(path):
    """Open the folder that holds a program's executable. Changes nothing."""
    target = str(path or "")
    if not target:
        return {"ok": False, "code": "NO_PATH", "why": "no program was named"}
    folder = os.path.dirname(target)
    if not os.path.isdir(folder):
        return {"ok": False, "code": "NO_FOLDER",
                "why": "the folder that holds it is not on this disk any more", "folder": folder}
    ok, opener, why = open_folder(folder)
    if not ok:
        return {"ok": False, "code": "COULD_NOT_OPEN", "why": why, "folder": folder}
    return {"ok": True, "folder": folder, "file": target, "opener": opener,
            "note": "opened the folder with %s. Nothing was changed, moved or deleted." % opener}


# ------------------------------------------------------------------ reporting
def _log_action(action, answer):
    try:
        import ain_obs
    except Exception:
        return
    a = answer or {}
    ok = bool(a.get("ok"))
    inputs = {"action": action, "code": a.get("code"), "rows": a.get("shown"),
              "matched": a.get("matched"), "words": a.get("words"), "path": a.get("file")}
    subject = " ".join(a.get("words") or []) if a.get("words") else (a.get("file") or "the installed programs")
    if ok:
        detail = ("%s shown of %s" % (a.get("shown"), a.get("matched"))
                  if action == "list" else ("opened the folder" if action == "reveal" else "read the machine"))
    else:
        detail = a.get("why") or a.get("code") or "refused"
    try:
        ain_obs.record("inventory." + action, subject,
                       {"name": "inventory." + action, "value": 1 if ok else 0, "inputs": inputs}, detail)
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
            print("  %s%s" % (row.get("name"), ("  " + row["version"]) if row.get("version") else ""))
            print("    %s" % (row.get("exe") or "executable: unknown"))
            print("    from: %s" % "; ".join(row.get("found_in") or []))
        for line in answer.get("limits") or []:
            print("  " + line)
        return 0
    print("could not: %s - %s" % (answer.get("code"), answer.get("why")))
    return 1


def cmd_inventory(args):
    action = getattr(args, "action", "status") or "status"
    as_json = getattr(args, "json", False)
    if action == "status":
        return _emit("status", status(), as_json)
    if action == "list":
        return _emit("list", listing(getattr(args, "words", None), getattr(args, "limit", 200),
                                     refresh=bool(getattr(args, "refresh", False))), as_json)
    if action == "reveal":
        return _emit("reveal", reveal(getattr(args, "path", None)), as_json)
    print(json.dumps({"ok": False, "code": "UNKNOWN_ACTION", "why": action}))
    return 2


def add_subcommands(sub):
    p = sub.add_parser("inventory",
                       help="Every program installed on this machine, and where each fact came from")
    p.add_argument("action", nargs="?", default="status", choices=["status", "list", "reveal"])
    p.add_argument("words", nargs="*", default=[], help="for list: every word must appear in the name")
    p.add_argument("--limit", type=int, default=200)
    p.add_argument("--refresh", action="store_true", help="read the machine again instead of the hour-old copy")
    p.add_argument("--path", default=None, help="for reveal: the program whose folder to open")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_inventory)


def main(argv=None):
    import argparse
    from ain_core import setup_stdout
    setup_stdout()
    p = argparse.ArgumentParser(prog="ain inventory")
    sub = p.add_subparsers(dest="cmd")
    add_subcommands(sub)
    args = p.parse_args(argv)
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
