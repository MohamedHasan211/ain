#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""عين (ain) - صحة الجهاز.

بيقيس اللي الويندوز بيدي، ومابيدّعيش حاجة مش موجودة:
- المساحة الفاضية على كل درايف، واللي بيكبر.
- حمل المعالج، وحرارة المعالج لو الويندوز عرضها.
- البطارية: نسبة الشحن، وهل على الكهربا ولا لأ، وقد إيه عين نفسه منها.
- وبيتصرف لوحده في الحاجات الآمنة: يقفل اللي هو بدأه، وينضّف اللي هو عمله.

ما بيمسحش أي ملف من ملفاتك. الأمر الوحيد اللي بيمسح حاجة هو اللي عمله عين بنفسه.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime

from ain_core import (
    open_out,
    VERSION,
    HOME,
    human,
    files_word,
    elapsed_word,
    dt,
    ago,
    say,
    read_json,
    write_json,
    guard_write,
)

HEALTH_DIR = os.path.join(HOME, "health")
HISTORY_PATH = os.path.join(HEALTH_DIR, "history.jsonl")
STATE_PATH = os.path.join(HEALTH_DIR, "state.json")

FREE_MIN_GB = 5.0          # أقل من كده مشكلة
FREE_MIN_PCT = 10.0        # أو أقل من ١٠٪ من الدرايف
TEMP_MAX_C = 85.0          # حرارة معالج عالية
BATTERY_LOW = 15           # نسبة قلق
SAMPLE_EVERY_SECS = 1800   # كل نص ساعة
AIN_BYTES_MAX_AGE = 6 * 3600   # حجم فولدر عين نفسه: بيتقاس مرة كل ٦ ساعات، مش مع كل قياس

NOTE_HEALTH = ("عين بيقيس حاجة الجهاز وبيتصرف في اللي هو عمله بس: "
               "ما بيمسحش أي ملف من ملفاتك، وما بيقفلش برنامج مش بتاعه، وما بيلمس أي حساب.")


# ------------------------------------------------------------------ storage
def health_dir():
    os.makedirs(HEALTH_DIR, exist_ok=True)
    return HEALTH_DIR


def append(row):
    health_dir()
    row.setdefault("t", time.time())
    row.setdefault("at", dt(row["t"]))
    guard_write(HISTORY_PATH)
    with open_out(HISTORY_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
        f.flush()


def history():
    rows = []
    if not os.path.isfile(HISTORY_PATH):
        return rows
    with open(HISTORY_PATH, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except Exception:
                continue
    return rows


# ------------------------------------------------------------------ measures
def drives():
    """كل درايف أو مسار بنقيسه: جذور الفهرسة + فولدر المستخدم + فولدر البيانات."""
    import ain_brain
    cfg = read_json(os.path.join(HOME, "config.json"), {}) or {}
    seen = []
    roots = list(cfg.get("roots") or [])
    roots.append(os.path.expanduser("~"))
    roots.append(HOME)
    for root in roots:
        try:
            path = os.path.abspath(os.path.expanduser(root))
        except Exception:
            continue
        if os.name == "nt":
            drive = os.path.splitdrive(path)[0] or path
            if not drive.endswith("\\"):
                drive += "\\"
            key = drive.upper()
        else:
            key = "/"
        if key not in [k for k, _ in seen]:
            seen.append((key, path))
    out = []
    for key, path in seen:
        try:
            usage = shutil.disk_usage(path)
        except Exception:
            continue
        out.append({"drive": key, "path": path, "total": usage.total,
                    "free": usage.free, "used": usage.used})
    return out


def cpu_load():
    """حمل المعالج من الفرق بين قراءتين. بيرجع نسبة مئوية."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)

        class FILETIME(ctypes.Structure):
            _fields_ = [("lo", wintypes.DWORD), ("hi", wintypes.DWORD)]

        def read():
            idle, kern, user = FILETIME(), FILETIME(), FILETIME()
            k32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kern), ctypes.byref(user))
            def v(ft):
                return (ft.hi << 32 | ft.lo)
            return v(idle), v(kern), v(user)

        i1, k1, u1 = read()
        time.sleep(1.0)
        i2, k2, u2 = read()
        idle = i2 - i1
        total = (k2 - k1) + (u2 - u1)
        if total <= 0:
            return None
        return max(0.0, min(100.0, 100.0 * (1.0 - idle / float(total))))
    try:
        with open("/proc/stat", "r") as f:
            a = [int(x) for x in f.readline().split()[1:]]
        time.sleep(1.0)
        with open("/proc/stat", "r") as f:
            b = [int(x) for x in f.readline().split()[1:]]
        idle = b[3] - a[3]
        total = sum(b) - sum(a)
        if total <= 0:
            return None
        return max(0.0, min(100.0, 100.0 * (1.0 - idle / float(total))))
    except Exception:
        return None


def temperature():
    """حرارة المعالج. على ويندوز بيحاول من WMI. لو مش متاحة، بيرجع None بصراحة."""
    if os.name != "nt":
        return None, "الحرارة مش متاحة على النظام ده"
    script = ("$ErrorActionPreference='SilentlyContinue';"
              "$t=Get-CimInstance -Namespace root/wmi -ClassName MSAcpi_ThermalZoneTemperature;"
              "if($t){foreach($z in $t){ '{0:N1}' -f (($z.CurrentTemperature / 10) - 273.15) } }")
    try:
        res = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=25)
        vals = [float(x) for x in (res.stdout or "").split() if x.strip()]
        if vals:
            return max(vals), ""
        return None, "الويندوز مش بيوفر حرارة المعالج على الجهاز ده"
    except Exception as exc:
        return None, "مقدرتش أقرا الحرارة: %s" % str(exc)[:80]


def battery():
    if os.name != "nt":
        return None
    import ctypes

    class SYSTEM_POWER_STATUS(ctypes.Structure):
        _fields_ = [("ACLineStatus", ctypes.c_byte), ("BatteryFlag", ctypes.c_byte),
                    ("BatteryLifePercent", ctypes.c_byte), ("SystemStatusFlag", ctypes.c_byte),
                    ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]

    status = SYSTEM_POWER_STATUS()
    if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
        return None
    return {"percent": status.BatteryLifePercent,
            "on_ac": status.ACLineStatus == 1,
            "seconds_left": status.BatteryLifeTime if status.BatteryLifeTime != 0xFFFFFFFF else None}


def self_usage():
    """استهلاك عين نفسه: معالج وذاكرة."""
    try:
        import ain_live
        return {"rss_mb": ain_live._self_rss_mb()}
    except Exception:
        return {}


def measure():
    row = {"t": time.time(), "at": dt(time.time())}
    row["drives"] = drives()
    row["cpu_load"] = cpu_load()
    temp, temp_note = temperature()
    row["temp_c"] = temp
    if temp_note:
        row["temp_note"] = temp_note
    row["battery"] = battery()
    row["self"] = self_usage()
    row["ain_bytes"] = ain_bytes()
    return row


def ain_bytes(max_age=None):
    """حجم فولدر بيانات عين. المشي على الفولدر كله غالي، فالرقم بيتخزن ويتعاد كل مدة.

    F77: كان بيتمشى على فولدر البيانات كله في كل قياس (كل نص ساعة من حلقة
    الأهداف)، والقياس ده في حد ذاته كان بياكل قرص.
    """
    if max_age is None:
        max_age = AIN_BYTES_MAX_AGE
    state = read_json(STATE_PATH, {}) or {}
    now = time.time()
    cached = state.get("ain_bytes")
    cached_at = state.get("ain_bytes_at") or 0
    if isinstance(cached, int) and (now - cached_at) < max_age:
        return cached
    size = tree_size(HOME)
    try:
        state["ain_bytes"] = size
        state["ain_bytes_at"] = now
        health_dir()
        guard_write(STATE_PATH)
        write_json(STATE_PATH, state)
    except Exception:
        pass
    return size


def tree_size(path):
    total = 0
    for base, dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(base, name))
            except OSError:
                continue
    return total


# ------------------------------------------------------------------ judge
def judge(row, previous):
    """بيرجّع لستة مشاكل، كل واحدة بالرقم والسبب."""
    problems = []
    for drive in row.get("drives", []):
        free_gb = drive["free"] / (1024.0 ** 3)
        pct = 100.0 * drive["free"] / drive["total"] if drive["total"] else 100.0
        if free_gb < FREE_MIN_GB or pct < FREE_MIN_PCT:
            problems.append({
                "kind": "space", "drive": drive["drive"],
                "line": "%s فاضي فيه %s بس (%.0f%% من الدرايف)."
                        % (drive["drive"], human(drive["free"]), pct),
                "free_gb": round(free_gb, 1), "pct": round(pct, 1)})
    if row.get("temp_c") and row["temp_c"] >= TEMP_MAX_C:
        problems.append({"kind": "temp", "line": "حرارة المعالج %0.0f°، ودي عالية." % row["temp_c"],
                         "temp_c": row["temp_c"]})
    bat = row.get("battery")
    if bat and not bat.get("on_ac") and bat.get("percent") is not None and bat["percent"] <= BATTERY_LOW:
        problems.append({"kind": "battery",
                         "line": "البطارية %d%% ومش على الكهربا." % bat["percent"],
                         "percent": bat["percent"]})
    if previous:
        prev = {d["drive"]: d for d in previous.get("drives", [])}
        for drive in row.get("drives", []):
            old = prev.get(drive["drive"])
            if not old:
                continue
            grew = drive["used"] - old["used"]
            hours = (row["t"] - previous["t"]) / 3600.0
            if hours > 0 and grew > 0:
                per_hour = grew / hours
                if per_hour > 200 * 1024 * 1024:
                    problems.append({
                        "kind": "growth", "drive": drive["drive"],
                        "line": "%s بيكبر بسرعة: %s في الساعة." % (drive["drive"], human(int(per_hour))),
                        "per_hour": int(per_hour)})
    return problems


# ------------------------------------------------------------------ safe actions
LIVE_LOG_RE = re.compile(r"^log-\d{4}-\d{2}-\d{2}\.jsonl$")
UNDO_KEEP = 60 * 24 * 3600


def _live_running():
    """عين live شغال دلوقت؟ القفل هو اللي يجاوب، مش وجود ملف."""
    try:
        import ain_live
        return bool(ain_live.is_running())
    except Exception:
        return False


def safe_actions():
    """اللي عين مسموح له يعمله لوحده: ينضّف اللي هو عمله، ويقفل اللي هو بدأه.

    اللي بيتشال هنا هو لوجات ain live اليومية بس، بالاسم والتاريخ، وأقدم من
    ٦٠ يوم. لوجات `ain do` (اللي `ain do undo` بيرجع منها) مش بتتلمس هنا خالص،
    عشان الترجيع ما يقفش من غير ما حد يقول. وchunk.wav بتاع التسجيل بيتساب
    لو ain live شغال وبيكتب فيه دلوقت.
    """
    done = []
    skipped = []
    freed = 0

    chunk = os.path.join(HOME, "live", "chunk.wav")
    if os.path.isfile(chunk):
        if _live_running():
            skipped.append("سجل الصوت شغال دلوقت، فسايب الـchunk مكانه")
        else:
            try:
                size = os.path.getsize(chunk)
                os.remove(chunk)
                freed += size
                done.append("شلت ملف مؤقت عين عمله: chunk.wav (%s)" % human(size))
            except OSError:
                pass

    cutoff = time.time() - UNDO_KEEP
    live_dir = os.path.join(HOME, "live")
    if os.path.isdir(live_dir):
        for name in sorted(os.listdir(live_dir)):
            if not LIVE_LOG_RE.match(name):
                continue
            path = os.path.join(live_dir, name)
            try:
                if os.path.isfile(path) and os.path.getmtime(path) < cutoff:
                    size = os.path.getsize(path)
                    os.remove(path)
                    freed += size
                    done.append("شلت لوج قديم بتاعي: %s (%s)" % (name, human(size)))
            except OSError:
                pass

    kept = os.path.join(HOME, "logs")
    if os.path.isdir(kept) and any(n.endswith(".jsonl") for n in os.listdir(kept)):
        done.append("لوجات ain do (اللي ain do undo بيرجع منها) زي ما هي، مش بتتمسح")

    if freed:
        done.append("المجموع اللي اتحرر: %s" % human(freed))
    return done + skipped


# ------------------------------------------------------------------ commands
def cmd_health_check(args):
    row = measure()
    rows = history()
    previous = rows[-1] if rows else None
    problems = judge(row, previous)
    append(row)
    line = None
    if problems:
        line = "عين: " + " ".join(p["line"] for p in problems[:3])
    actions = []
    if problems and args.fix:
        actions = safe_actions()
        if actions:
            line = (line or "") + " عملت: " + "، ".join(actions[:3])
    if args.json:
        print(json.dumps({"problems": problems, "actions": actions, "row": row},
                         ensure_ascii=False))
    elif problems:
        say(line)
    else:
        if not args.quiet:
            say("عين: الجهاز مظبوط — %s" % _state_line(row))
    if args.quiet and not problems:
        return 0
    if not args.quiet:
        say(NOTE_HEALTH)
    return 0


def _state_line(row):
    parts = []
    for drive in row.get("drives", [])[:2]:
        # كان بيسيب المسار لوحده في أول السطر ("/ free 495.9 GB")، وده بيقرا
        # كأن السطر مقطوع. الكلمة "القرص" بتخلي أول السطر مفهوم.
        parts.append("القرص %s فاضي %s" % (drive["drive"], human(drive["free"])))
    if row.get("cpu_load") is not None:
        parts.append("المعالج %0.0f%%" % row["cpu_load"])
    if row.get("temp_c"):
        parts.append("الحرارة %0.0f°" % row["temp_c"])
    bat = row.get("battery")
    if bat and bat.get("percent") is not None and bat["percent"] != 255:
        parts.append("البطارية %d%%%s" % (bat["percent"], "" if bat.get("on_ac") else " (على البطارية)"))
    return "، ".join(parts)


def cmd_health(args):
    if getattr(args, "history", False):
        return cmd_health_history(args)
    rows = history()
    row = measure()
    previous = rows[-1] if rows else None
    problems = judge(row, previous)
    if getattr(args, "json", False):
        print(json.dumps({"problems": problems, "row": row}, ensure_ascii=False))
        append(row)
        return 0
    if getattr(args, "quiet", False):
        append(row)
        if not problems:
            return 0
        line = "عين: " + " ".join(p["line"] for p in problems[:3])
        if args.fix:
            actions = safe_actions()
            if actions:
                line += " عملت: " + "، ".join(actions[:3])
        say(line)
        return 0
    say("عين: صحة الجهاز")
    say("  %s" % _state_line(row))
    say("")
    for drive in row.get("drives", []):
        pct = 100.0 * drive["free"] / drive["total"] if drive["total"] else 0
        say("  %-4s فاضي %s من %s (%.0f%%)"
            % (drive["drive"], human(drive["free"]), human(drive["total"]), pct))
    if row.get("temp_c"):
        say("  حرارة المعالج: %0.1f°" % row["temp_c"])
    elif row.get("temp_note"):
        say("  حرارة المعالج: %s" % row["temp_note"])
    bat = row.get("battery")
    if bat and bat.get("percent") is not None and bat["percent"] != 255:
        say("  البطارية: %d%%، %s" % (bat["percent"], "على الكهربا" if bat.get("on_ac") else "على البطارية"))
        if bat.get("seconds_left"):
            say("  الفاضي منها: %s" % elapsed_word(bat["seconds_left"]))
    else:
        say("  البطارية: مش موجودة أو الويندوز مش بيقولها (جهاز مكتبي غالبًا)")
    say("  اللي عين نفسه واخده من القرص: %s" % human(row.get("ain_bytes", 0)))
    if previous:
        hours = (row["t"] - previous["t"]) / 3600.0
        say("  آخر قياس: %s (من %.1f ساعة)" % (previous.get("at", "؟"), hours))
        for drive in row.get("drives", []):
            old = next((d for d in previous.get("drives", []) if d["drive"] == drive["drive"]), None)
            if old:
                delta = drive["used"] - old["used"]
                say("    %s: %s %s" % (drive["drive"], "زاد" if delta >= 0 else "قل", human(abs(delta))))
    say("")
    if problems:
        say("  في حاجة محتاجة انتباه:")
        for problem in problems:
            say("    - %s" % problem["line"])
        if args.fix:
            actions = safe_actions()
            say("  عملت اللي هو من حقي:")
            for action in actions or ["مفيش حاجة من اللي عملته عين كانت محتاجة تنضيف"]:
                say("    - %s" % action)
        else:
            say("  أنضّف اللي عين عمله بنفسه: ain health --fix")
    else:
        say("  مفيش مشكلة دلوقت.")
    append(row)
    say(NOTE_HEALTH)
    return 0


def cmd_health_history(args):
    rows = history()
    say("عين: تاريخ القياسات")
    if not rows:
        say("  مفيش قياسات لسه. أول قياس: ain health")
        return 0
    for row in rows[-args.limit:]:
        say("  %s  %s" % (row.get("at"), _state_line(row)))
    say("  المجموع: %d قياس" % len(rows))
    say(NOTE_HEALTH)
    return 0


def due():
    """هل وقت قياس جديد؟ (كل نص ساعة)"""
    rows = history()
    if not rows:
        return True
    return (time.time() - rows[-1].get("t", 0)) >= SAMPLE_EVERY_SECS


def add_subcommands(sub):
    p = sub.add_parser("health", help="صحة الجهاز: مساحة، حرارة، بطارية — وبيتصرف في اللي عمله")
    p.add_argument("--fix", action="store_true", help="ينضّف اللي عين عمله بنفسه")
    p.add_argument("--quiet", action="store_true", help="مايطبعش حاجة لو كله تمام")
    p.add_argument("--json", action="store_true")
    p.add_argument("--history", action="store_true", help="تاريخ القياسات")
    p.add_argument("--limit", type=int, default=12)
    p.set_defaults(func=cmd_health)


def main(argv=None):
    from ain_core import setup_stdout
    setup_stdout()
    import argparse
    p = argparse.ArgumentParser(prog="ain health")
    sub = p.add_subparsers(dest="cmd")
    add_subcommands(sub)
    h = sub.add_parser("history", help="تاريخ القياسات")
    h.add_argument("--limit", type=int, default=12)
    h.set_defaults(func=cmd_health_history)
    args = p.parse_args(argv)
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
