#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""عين (ain) - البرامج على الجهاز.

- بيعرف اللي متسطّب: من ريجستري ويندوز، ومن اختصارات قائمة ابدأ، ومن winget.
- بيسطّب برنامج بـ winget، بس بعد ما يتأكد إنه مش موجود، وبعدها بيتأكد إنه ظهر فعلاً.
- مابيدفعش فلوس: أي حاجة مدفوعة قراره هو.

كله بيتسجل: اللي عرفه، واللي سطّبه، وإيه اللي اتأكد منه.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import time

from ain_core import (
    VERSION,
    HOME,
    human,
    files_word,
    say,
    dt,
    ago,
    read_json,
    write_json,
    guard_write,
    norm_ar,
)

APPS_PATH = os.path.join(HOME, "apps.json")
NOTE_APPS = ("عين بيسطّب الحاجات المجانية بس، وما بيدفعش فلوس مكانك. "
             "وأي تسطيب بيتأكد منه بعدين، مش من كود الخروج بتاع المُسطّب.")


# ------------------------------------------------------------------ discovery
def registry_apps():
    if os.name != "nt":
        return None
    import winreg
    roots = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    found = []
    for hive, path in roots:
        try:
            key = winreg.OpenKey(hive, path)
        except OSError:
            continue
        count = winreg.QueryInfoKey(key)[0]
        for i in range(count):
            try:
                name = winreg.EnumKey(key, i)
                sub = winreg.OpenKey(key, name)
                def val(field):
                    try:
                        return winreg.QueryValueEx(sub, field)[0]
                    except OSError:
                        return None
                display = val("DisplayName")
                if not display:
                    continue
                found.append({
                    "name": display,
                    "version": val("DisplayVersion") or "",
                    "publisher": val("Publisher") or "",
                    "location": val("InstallLocation") or "",
                    "uninstall": val("UninstallString") or "",
                    "source": "registry",
                })
            except OSError:
                continue
    return found


def startmenu_shortcuts():
    if os.name != "nt":
        return None
    bases = [
        os.path.join(os.environ.get("ProgramData", ""), r"Microsoft\Windows\Start Menu\Programs"),
        os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs"),
    ]
    out = []
    for base in bases:
        if not base or not os.path.isdir(base):
            continue
        for root, _dirs, files in os.walk(base):
            for name in files:
                if name.lower().endswith(".lnk"):
                    out.append({"name": name[:-4], "path": os.path.join(root, name),
                                "source": "start-menu"})
    return out


def winget_present():
    return shutil.which("winget") is not None


def winget_list():
    if not winget_present():
        return None
    try:
        res = subprocess.run(["winget", "list", "--accept-source-agreements", "--disable-interactivity"],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    except Exception:
        return None
    if res.returncode != 0:
        return None
    lines = [l for l in (res.stdout or "").splitlines() if l.strip()]
    out = []
    started = False
    for line in lines:
        if line.strip().startswith("---"):
            started = True
            continue
        if not started:
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        out.append({"name": " ".join(parts[:-1]), "id": parts[-1], "source": "winget"})
    return out


def build_catalog(save=True):
    started = time.time()
    apps = []
    notes = []
    reg = registry_apps()
    if reg is None:
        notes.append("ريجستري ويندوز مش متاح على النظام ده")
    else:
        apps.extend(reg)
    menu = startmenu_shortcuts()
    if menu is None:
        notes.append("قائمة ابدأ مش موجودة على النظام ده")
    else:
        apps.extend(menu)
    winget = winget_list()
    if winget is None:
        notes.append("winget مش موجود" if not winget_present() else "winget موجود بس مش راضي يدّي القايمة")
    else:
        apps.extend(winget)
    catalog = {"at": time.time(), "at_text": dt(started), "seconds": round(time.time() - started, 1),
               "apps": apps, "notes": notes}
    if save:
        write_json(APPS_PATH, catalog)
    return catalog


def load_catalog(max_age=3600):
    data = read_json(APPS_PATH, {}) or {}
    if data.get("apps") and (time.time() - data.get("at", 0)) < max_age:
        return data
    return build_catalog()


# ------------------------------------------------------------------ install
def find_installed(catalog, words):
    hits = []
    for app in catalog.get("apps", []):
        low = norm_ar(app.get("name", "") + " " + app.get("id", ""))
        if all(w in low for w in words):
            hits.append(app)
    return hits


def winget_install(package_id):
    cmd = ["winget", "install", "--id", package_id, "-e",
           "--accept-source-agreements", "--accept-package-agreements",
           "--disable-interactivity", "--silent"]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800)
    return res.returncode, (res.stdout or "") + (res.stderr or "")


def cmd_app_list(args):
    catalog = build_catalog()
    apps = catalog["apps"]
    say("عين: البرامج على الجهاز")
    say("  لقيت %s في %s." % (apps_word(len(apps)), catalog["at_text"]))
    for note in catalog["notes"]:
        say("  ملاحظة: %s" % note)
    by_source = {}
    for app in apps:
        by_source[app.get("source", "؟")] = by_source.get(app.get("source", "؟"), 0) + 1
    if by_source:
        say("  من: %s" % "، ".join("%s %d" % (k, v) for k, v in by_source.items()))
    if args.words:
        words = [norm_ar(w) for w in args.words]
        hits = find_installed(catalog, words)
        say("")
        if not hits:
            say("  مفيش برنامج فيه: %s" % " ".join(args.words))
        for app in hits[: args.limit]:
            say("    - %s %s  (%s)" % (app["name"], app.get("version", ""), app.get("source")))
    say("  القايمة محفوظة في: %s" % APPS_PATH)
    say(NOTE_APPS)
    return 0


def exe_names_for(app, package_id=None, target=None):
    """أسماء ممكن يكون ملف التشغيل بتاع البرنامج واحد منها."""
    names = []
    for value in (app.get("name"), app.get("id"), package_id, target):
        if not value:
            continue
        names.append(norm_ar(str(value)))
        tail = re.split(r"[.\\/]", str(value))[-1]
        if tail:
            names.append(norm_ar(tail))
    return [n for n in names if n]


def pick_exe(hits, package_id=None, target=None):
    """ملف التشغيل اللي اسمه ليه علاقة بالبرنامج، مش أول exe في الفولدر.

    F81: كان بياخد أول .exe في فولدر التسطيب ويشغّله. ده ممكن يكون أي حاجة:
    uninstaller، أو مُسطّب، أو أداة تانية خالص. دلوقتي لازم الاسم يتطابق.
    """
    for app in hits or []:
        loc = app.get("location") or ""
        if not loc or not os.path.isdir(loc):
            continue
        wanted = exe_names_for(app, package_id, target)
        if not wanted:
            continue
        for name in sorted(os.listdir(loc)):
            if not name.lower().endswith(".exe"):
                continue
            stem = norm_ar(os.path.splitext(name)[0])
            if any(w and (w in stem or stem in w) for w in wanted):
                return os.path.join(loc, name)
    return None


def cmd_app_install(args):
    target = " ".join(args.name)
    if not target.strip():
        say("اكتب اسم البرنامج أو الـ id: ain app install vlc")
        return 2
    say("عين: تسطيب")
    if os.name != "nt":
        say("  التسطيب بـ winget على ويندوز بس. النظام ده مفيش فيه winget.")
        say("  البديل لويندوز من غير winget: نزّل المُسطّب من موقع البرنامج الرسمي.")
        return 2
    catalog = load_catalog()
    words = [norm_ar(w) for w in target.split()]
    already = find_installed(catalog, words)
    if already:
        say("  البرنامج موجود خلاص، مش هسطّبه تاني:")
        for app in already[:5]:
            say("    - %s %s (%s)" % (app["name"], app.get("version", ""), app.get("source")))
        say("  لو عايز تحدّثه: winget upgrade")
        say(NOTE_APPS)
        return 0
    if not winget_present():
        say("  winget مش موجود على الجهاز.")
        say("  البديل: نزّل «App Installer» من Microsoft Store، أو نزّل المُسطّب من موقع البرنامج الرسمي.")
        say("  مش هسطّب حاجة من غير winget، ومش هزوّر نجاح.")
        return 2
    package_id = args.id or target
    say("  البرنامج مش موجود. هسطّبه بـ winget: %s" % package_id)
    if args.id is None:
        say("  (لو الاسم مش مظبوط، استخدم الـ id بالظبط: ain app install --id VideoLAN.VLC)")
    code, out = winget_install(package_id)
    say("  كود الخروج من winget: %d" % code)
    tail = [l for l in out.splitlines() if l.strip()][-3:]
    for line in tail:
        say("    %s" % line[:160])
    say("")
    say("  بتأكد إنه ظهر فعلاً (مش باخد كود الخروج على عماه)...")
    after = build_catalog()
    hits = find_installed(after, words) if args.id is None else \
        [a for a in after["apps"] if norm_ar(args.id) in norm_ar(a.get("id", "") + " " + a.get("name", ""))]
    if not hits:
        say("  مش لاقيه في قايمة البرامج بعد التسطيب. يعني مش متأكد إنه اتسطّب.")
        say("  شوف بنفسك: ain app list %s" % target)
        return 1
    say("  ظهر في القايمة:")
    for app in hits[:3]:
        say("    - %s %s (%s)" % (app["name"], app.get("version", ""), app.get("source")))
    exe = pick_exe(hits, args.id, target)
    if exe:
        try:
            res = subprocess.run([exe, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
            first = (res.stdout or res.stderr or "").strip().splitlines()[:1]
            say("  وجربت أشغّله: %s%s" % (exe, (" — " + first[0][:80]) if first else ""))
        except Exception as exc:
            say("  لقيته بس مش عارف أشغّله من سطر الأوامر: %s" % str(exc)[:80])
    else:
        say("  لقيته في القايمة، بس مش لاقي ملف تشغيل باسمه أجربه.")
        say("  (مش بشغّل أول exe في الفولدر: ممكن يكون أي حاجة تانية.)")
    say("  كل ده مسجل في: %s" % APPS_PATH)
    say(NOTE_APPS)
    return 0


def cmd_app_find(args):
    catalog = load_catalog()
    words = [norm_ar(w) for w in args.words]
    hits = find_installed(catalog, words)
    say("عين: بدوّر على برنامج")
    if not hits:
        say("  مفيش برنامج فيه: %s" % " ".join(args.words))
        say("  (القايمة من %s، ولو لسه مسطّب حاجة جديدة: ain app list)" % catalog.get("at_text"))
        return 0
    for app in hits[: args.limit]:
        say("  - %s %s  (%s)" % (app["name"], app.get("version", ""), app.get("source")))
    say(NOTE_APPS)
    return 0


def apps_word(n):
    if n == 0:
        return "ولا برنامج"
    if n == 1:
        return "برنامج واحد"
    if n == 2:
        return "برنامجين"
    if n <= 10:
        return "%d برامج" % n
    return "%d برنامج" % n


def add_subcommands(sub):
    p = sub.add_parser("app", help="البرامج على الجهاز: يعرفهم، يدوّر فيهم، ويسطّب")
    dsub = p.add_subparsers(dest="action")

    q = dsub.add_parser("list", help="يعرض اللي متسطّب (أو يدوّر فيه)")
    q.add_argument("words", nargs="*")
    q.add_argument("--limit", type=int, default=20)
    q.set_defaults(func=cmd_app_list)

    q = dsub.add_parser("find", help="يدوّر على برنامج بالاسم")
    q.add_argument("words", nargs="+")
    q.add_argument("--limit", type=int, default=20)
    q.set_defaults(func=cmd_app_find)

    q = dsub.add_parser("install", help="يسطّب برنامج بـ winget، ويتأكد إنه ظهر")
    q.add_argument("name", nargs="+")
    q.add_argument("--id", default=None, help="winget id بالظبط")
    q.set_defaults(func=cmd_app_install)


def main(argv=None):
    from ain_core import setup_stdout
    setup_stdout()
    import argparse
    p = argparse.ArgumentParser(prog="ain app")
    sub = p.add_subparsers(dest="cmd")
    add_subcommands(sub)
    args = p.parse_args(argv)
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
