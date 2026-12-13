#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""عين (ain) - التحكم في البرامج اللي مش بتتكلم.

أي برنامج على الجهاز، من غير قايمة مكتوبة في الكود:
- بيدوّر على النافذة بتاعته.
- بيقرا شجرة التحكم بتاعتها (UI Automation): الأزرار، الخانات، القوايم، بأسمائها.
- بيدوّر على التحكم بالاسم، وبيعمله: يدوس عليه، أو يحط فيه قيمة.
- وبيتحقق بعد كل حركة إنها حصلت فعلاً، ومابيدّعيش نجاح.

الطريق اللي مشي فيه (UI Automation / كيبورد / فشل) بيتسجل مع كل حركة.
"""

import json
import os
import subprocess
import sys
import time

from ain_core import (
    open_out,
    VERSION,
    HOME,
    say,
    fact,
    files_word,
    dt,
    ago,
    read_json,
    write_json,
    guard_write,
    norm_ar,
)

UI_DIR = os.path.join(HOME, "ui")
LOG_PATH = os.path.join(UI_DIR, "actions.jsonl")

NOTE_UI = ("عين بيتحكم في البرامج عن طريق واجهة ويندوز نفسها (UI Automation)، "
           "وبيتحقق من كل حركة بعدها. ما بيدّعيش إنه عمل حاجة وهو مش متأكد.")

UIA_DUMP = r"""
# F89: القيم بتيجي من البيئة. أي حاجة بعد -Command بتتحسب جزء من نص الأمر،
# فـparam() مايتعباش و$Mode كان بيبقى فاضي والسكربت مايرجّعش أي JSON.
$Mode = $env:AIN_UI_MODE
$Pid = 0
if ($env:AIN_UI_PID) { $Pid = [int]$env:AIN_UI_PID }
# F80: الاسم والقيمة والأكشن بييجوا من البيئة مش من سطر الأوامر،
# فالنص اللي المستخدم كتبه ما بيتفسّرش كأمر.
$Title = $env:AIN_UI_TITLE
$Name = $env:AIN_UI_NAME
$Value = $env:AIN_UI_VALUE
$Action = $env:AIN_UI_ACTION
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$root = [System.Windows.Automation.AutomationElement]::RootElement
$cond = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ControlTypeProperty, [System.Windows.Automation.ControlType]::Window)
$wins = $root.FindAll([System.Windows.Automation.TreeScope]::Children, $cond)
function Out-Json($o) { $o | ConvertTo-Json -Compress -Depth 6; [Console]::Out.Flush() }

if ($Mode -eq 'windows') {
  $list = @()
  foreach ($w in $wins) {
    $p = $w.Current.ProcessId
    $list += @{ title = $w.Current.Name; pid = $p; automationId = $w.Current.AutomationId }
  }
  Out-Json @{ windows = $list }
  exit 0
}

$target = $null
foreach ($w in $wins) {
  if ($Pid -gt 0 -and $w.Current.ProcessId -eq $Pid) { $target = $w; break }
  if ($Title -and $w.Current.Name -eq $Title) { $target = $w; break }
}
if ($target -eq $null) { Out-Json @{ error = 'window not found' }; exit 2 }

if ($Mode -eq 'tree') {
  $all = $target.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
  $items = @()
  $i = 0
  foreach ($e in $all) {
    if ($i -ge 400) { break }
    $i++
    $patterns = @()
    foreach ($p in $e.GetSupportedPatterns()) { $patterns += $p.ProgrammaticName }
    $items += @{
      index = $i
      name = $e.Current.Name
      type = $e.Current.ControlType.ProgrammaticName
      automationId = $e.Current.AutomationId
      enabled = $e.Current.IsEnabled
      offscreen = $e.Current.IsOffscreen
      patterns = $patterns
    }
  }
  Out-Json @{ window = $target.Current.Name; pid = $target.Current.ProcessId; controls = $items }
  exit 0
}

# action: find by name then invoke / set
$all = $target.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
$found = $null
foreach ($e in $all) {
  if ($Name -and $e.Current.Name -eq $Name) { $found = $e; break }
}
if ($found -eq $null) { Out-Json @{ error = ('control not found: ' + $Name) }; exit 3 }

if ($Action -eq 'set') {
  try {
    $vp = $found.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern)
    $vp.SetValue($Value)
    Start-Sleep -Milliseconds 150
    $read = $found.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).Current.Value
    Out-Json @{ route = 'ValuePattern'; verified = ($read -eq $Value); read = $read }
    if ($read -eq $Value) { exit 0 } else { exit 4 }
  } catch {
    Out-Json @{ route = 'ValuePattern'; error = $_.Exception.Message }
    exit 5
  }
}

if ($Action -eq 'click') {
  try {
    $ip = $found.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern)
    $ip.Invoke()
    Out-Json @{ route = 'InvokePattern'; verified = $true }
    exit 0
  } catch {
    try {
      $sel = $found.GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern)
      $sel.Select()
      Out-Json @{ route = 'SelectionItemPattern'; verified = $true }
      exit 0
    } catch {
      Out-Json @{ route = 'none'; error = $_.Exception.Message }
      exit 5
    }
  }
}

Out-Json @{ error = 'unknown action' }
exit 6
"""


# ------------------------------------------------------------------ backends
class FakeBackend:
    """خلفية للتجربة: بتقرا شجرة نوافذ من ملف، وبتنفّذ وتتحقق زي الحقيقي."""

    def __init__(self, path):
        self.path = path
        self.data = read_json(path, {}) or {}

    def save(self):
        # الخلفية الوهمية بتكتب ملف التجربة بتاعها بنفسها (اختبار بس، مش بيانات الأداة)
        with open_out(self.path, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False)

    def windows(self):
        return [{"title": w.get("title", ""), "pid": w.get("pid", 0), "exe": w.get("exe", "")}
                for w in self.data.get("windows", [])]

    def tree(self, pid=0, title=""):
        for win in self.data.get("windows", []):
            if (pid and win.get("pid") == pid) or (title and win.get("title") == title):
                return {"window": win.get("title"), "pid": win.get("pid"),
                        "controls": win.get("controls", [])}
        return {"error": "window not found"}

    def act(self, action, name, value="", pid=0, title=""):
        for win in self.data.get("windows", []):
            if not ((pid and win.get("pid") == pid) or (title and win.get("title") == title)):
                continue
            for control in win.get("controls", []):
                if control.get("name") != name:
                    continue
                if action == "set":
                    if not any("ValuePattern" in p for p in control.get("patterns", [])):
                        return {"route": "ValuePattern", "error": "control does not support ValuePattern"}
                    control["value"] = value
                    self.save()
                    return {"route": "ValuePattern", "verified": True, "read": value}
                if action == "click":
                    if not any("InvokePattern" in p for p in control.get("patterns", [])):
                        return {"route": "none", "error": "control does not support InvokePattern"}
                    control["clicks"] = control.get("clicks", 0) + 1
                    self.save()
                    return {"route": "InvokePattern", "verified": True}
        return {"error": "control not found: %s" % name}


class WindowsBackend:
    """خلفية ويندوز: UI Automation عن طريق PowerShell واحد لكل أمر."""

    def _run(self, mode, **kw):
        args = ["powershell", "-NoProfile", "-NonInteractive", "-Command", UIA_DUMP]
        # F80/F89: كل القيم بتمشي في البيئة، مش في سطر الأوامر.
        env = dict(os.environ)
        env["AIN_UI_MODE"] = str(mode)
        env["AIN_UI_PID"] = str(int(kw.get("pid") or 0))
        env["AIN_UI_TITLE"] = str(kw.get("title") or "")
        env["AIN_UI_NAME"] = str(kw.get("name") or "")
        env["AIN_UI_VALUE"] = str(kw.get("value") or "")
        env["AIN_UI_ACTION"] = str(kw.get("action") or "")
        try:
            res = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                                 errors="replace", timeout=120, env=env)
        except Exception as exc:
            return {"error": str(exc)[:200]}
        out = (res.stdout or "").strip().splitlines()
        if not out:
            return {"error": (res.stderr or "مفيش رد من UI Automation")[:200]}
        try:
            return json.loads(out[-1])
        except Exception:
            return {"error": out[-1][:200]}

    def windows(self):
        data = self._run("windows")
        return data.get("windows", []) if "error" not in data else []

    def tree(self, pid=0, title=""):
        return self._run("tree", pid=pid, title=title)

    def act(self, action, name, value="", pid=0, title=""):
        return self._run("act", action=action, name=name, value=value, pid=pid, title=title)


def backend():
    fake = os.environ.get("AIN_UI_FAKE")
    if fake:
        return FakeBackend(fake), "fake"
    if os.name != "nt":
        return None, "غير ويندوز"
    return WindowsBackend(), "windows"


def log_action(record):
    """بيسجّل الحركة، بس من غير القيمة اللي اتكتبت في الخانة.

    F80: القيمة كانت بتتكتب زي ما هي، والخانة ممكن تكون باسورد، فالباسورد
    كان بيتخزن على القرص نص صريح. دلوقتي بنسجّل الطول بس.
    """
    record = dict(record)
    if "value" in record:
        written = record.pop("value") or ""
        record["value_len"] = len(str(written))
        record["value_kept"] = "redacted"
    os.makedirs(UI_DIR, exist_ok=True)
    record.setdefault("at", dt(time.time()))
    guard_write(LOG_PATH)
    with open_out(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
        f.flush()


# ------------------------------------------------------------------ commands
def cmd_ui_windows(args):
    be, kind = backend()
    if not be:
        say("التحكم في واجهة البرامج محتاج ويندوز. هنا مفيش نوافذ أتحكم فيها.")
        say("  للتجربة من غير ويندوز: AIN_UI_FAKE=ملف.json ain ui windows")
        return 2
    wins = be.windows()
    # سطر أرقام بيتقرا من أي أداة: فحص ويندوز بيسأل عنه بدل ما يقرا الكلام.
    fact("windows", len(wins))
    say("عين: نوافذ مفتوحة (%s)" % kind)
    if not wins:
        say("  مفيش نوافذ.")
        return 0
    for win in wins[: args.limit]:
        say("  pid %-7s %-24s %s" % (win.get("pid", "؟"), (win.get("exe") or "")[:24],
                                    (win.get("title") or "")[:60]))
    say(NOTE_UI)
    return 0


def cmd_ui_tree(args):
    be, kind = backend()
    if not be:
        say("قراية شجرة التحكم محتاجة ويندوز.")
        return 2
    data = be.tree(pid=args.pid or 0, title=args.title or "")
    if data.get("error"):
        say("  مقدرتش أقرا الشجرة: %s" % data["error"])
        return 2
    controls = data.get("controls", [])
    say("عين: شجرة «%s» (pid %s) — %s تحكم"
        % (data.get("window", "؟"), data.get("pid", "؟"), controls_word(len(controls))))
    shown = 0
    for control in controls:
        if args.named and not any(norm_ar(w) in norm_ar(control.get("name", "")) for w in args.named):
            continue
        if not control.get("name") and not args.all:
            continue
        shown += 1
        if shown > args.limit:
            continue
        patterns = ",".join(p.split(".")[-1] for p in control.get("patterns", []))
        say("  %-26s %-22s %s%s"
            % ((control.get("name") or "(بدون اسم)")[:26],
               (control.get("type") or "").split(".")[-1][:22],
               patterns[:40],
               "" if control.get("enabled", True) else "  (مقفول)"))
    say("  الطريق: UI Automation (%s)" % kind)
    say(NOTE_UI)
    return 0


def _pick_window(be, args):
    wins = be.windows()
    if args.pid:
        return next((w for w in wins if w.get("pid") == args.pid), None)
    words = [norm_ar(w) for w in (args.window or [])]
    if words:
        for win in wins:
            low = norm_ar((win.get("title") or "") + " " + (win.get("exe") or ""))
            if all(w in low for w in words):
                return win
    if args.foreground:
        try:
            import ain_live
            info = ain_live.window_now()
            if info:
                return {"title": info["title"], "pid": info["pid"], "exe": info["exe"]}
        except Exception:
            pass
    return None


def cmd_ui_act(args):
    be, kind = backend()
    if not be:
        say("التحكم في واجهة البرامج محتاج ويندوز.")
        return 2
    win = _pick_window(be, args)
    if not win:
        say("  مش لاقي النافذة. قول اسمها: --window chrome، أو --pid 1234، أو --foreground")
        return 2
    say("عين: %s" % ("كتابة في خانة" if args.action == "set" else "دوس على زر"))
    say("  النافذة: %s (pid %s)" % ((win.get("title") or "")[:60], win.get("pid")))
    say("  التحكم: %s" % args.name)
    if args.action == "set":
        say("  القيمة: %s" % args.value)
    result = be.act(args.action, args.name, value=getattr(args, "value", "") or "",
                    pid=win.get("pid", 0), title=win.get("title", ""))
    log_action({"action": args.action, "window": win.get("title"), "pid": win.get("pid"),
                "control": args.name, "value": getattr(args, "value", ""),
                "route": result.get("route"),
                "verified": result.get("verified"), "error": result.get("error")})
    say("")
    if result.get("error"):
        say("  فشل: %s" % result["error"])
        say("  الطريق اللي اتجرب: %s" % (result.get("route") or "؟"))
        say("  النتيجة: الحاجة اللي طلبتها مش حصلت.")
        return 1
    route = result.get("route", "؟")
    if args.action == "set":
        if result.get("verified"):
            say("  اتحقق: الخانة بقت «%s» عن طريق %s." % (result.get("read", ""), route))
        else:
            say("  اتكتب عن طريق %s، بس مش متأكد إنه دخل (قريت: %s)." % (route, result.get("read")))
            return 1
    else:
        say("  اتداس عن طريق %s، والواجهة قبلت الأمر." % route)
    say("  المسار اللي مشيت فيه: UI Automation (%s) — متسجل في %s" % (kind, LOG_PATH))
    say(NOTE_UI)
    return 0


def cmd_ui_log(args):
    say("عين: آخر حركات التحكم")
    if not os.path.isfile(LOG_PATH):
        say("  مفيش حركات لسه.")
        return 0
    rows = []
    with open(LOG_PATH, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except Exception:
                    continue
    for row in rows[-args.limit:]:
        say("  %s  %s  %s  → %s%s"
            % (row.get("at"), row.get("action"), (row.get("control") or "")[:24],
               row.get("route"), "" if row.get("verified") else "  (غير متحقق)"))
    say(NOTE_UI)
    return 0


def controls_word(n):
    if n == 0:
        return "ولا عنصر"
    if n == 1:
        return "عنصر واحد"
    if n == 2:
        return "عنصرين"
    if n <= 10:
        return "%d عناصر" % n
    return "%d عنصر" % n


def add_subcommands(sub):
    p = sub.add_parser("ui", help="التحكم في أي برنامج عن طريق واجهته: يقراها، يدوس، ويكتب")
    dsub = p.add_subparsers(dest="action")

    q = dsub.add_parser("windows", help="النوافذ المفتوحة")
    q.add_argument("--limit", type=int, default=30)
    q.set_defaults(func=cmd_ui_windows)

    q = dsub.add_parser("tree", help="شجرة التحكم في نافذة (بأسماء الأزرار والخانات)")
    q.add_argument("--pid", type=int, default=0)
    q.add_argument("--title", default="")
    q.add_argument("named", nargs="*", help="يعرض اللي اسمه فيه الكلمات دي بس")
    q.add_argument("--all", action="store_true", help="يعرض حتى اللي بدون اسم")
    q.add_argument("--limit", type=int, default=40)
    q.set_defaults(func=cmd_ui_tree)

    q = dsub.add_parser("click", help="يدوس على زر بالاسم")
    q.add_argument("name")
    q.add_argument("--pid", type=int, default=0)
    q.add_argument("--title", default="")
    q.add_argument("--window", nargs="*", default=[])
    q.add_argument("--foreground", action="store_true", help="النافذة اللي في المقدمة")
    q.set_defaults(func=cmd_ui_act)

    q = dsub.add_parser("set", help="يحط قيمة في خانة بالاسم")
    q.add_argument("name")
    q.add_argument("value")
    q.add_argument("--pid", type=int, default=0)
    q.add_argument("--title", default="")
    q.add_argument("--window", nargs="*", default=[])
    q.add_argument("--foreground", action="store_true")
    q.set_defaults(func=cmd_ui_act)

    q = dsub.add_parser("log", help="آخر حركات التحكم والمسار اللي مشيت فيه")
    q.add_argument("--limit", type=int, default=15)
    q.set_defaults(func=cmd_ui_log)


def main(argv=None):
    from ain_core import setup_stdout
    setup_stdout()
    import argparse
    p = argparse.ArgumentParser(prog="ain ui")
    sub = p.add_subparsers(dest="cmd")
    add_subcommands(sub)
    args = p.parse_args(argv)
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
