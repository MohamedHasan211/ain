#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""عين (ain) - اللي بيشتغل من غير ما تطلب.

جولة واحدة بتحصل لوحدها كذا مرة في اليوم (مهمة مجدولة في ويندوز):
- بتكمّل التعلّم من الموضوع اللي وقف عنده.
- بتبص على الفولدرات اللي إنت سميتها وتقول الجديد واللي اتغير.
- بتكتب كل جولة في لوج: سطر بداية، وسطر نهاية، والنتيجة صريحة.

ما بتمسحش، وما بتنقلش، وما بتلمس أي حساب، وما بتصرف أي فلوس.
ولو مقدرتش تفحص حاجة، بتقول إنها مقدرتش — مش «مفيش حاجة».
"""

import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import datetime

from ain_core import (
    open_out,
    VERSION,
    HOME,
    READONLY_NOTE,
    human,
    files_word,
    pages_word,
    dirs_word,
    docs_word,
    secs_word,
    elapsed_word,
    dt,
    ago,
    say,
    read_json,
    write_json,
    guard_write,
)

AUTO_DIR = os.path.join(HOME, "auto")
LOG_PATH = os.path.join(AUTO_DIR, "log.jsonl")
SEEN_PATH = os.path.join(AUTO_DIR, "seen.json")
CONF_PATH = os.path.join(AUTO_DIR, "config.json")
TASK_NAME = "ain-auto"

DEFAULT_TIMES = ["08:30", "14:30", "20:30"]
DEFAULT_BUDGET = 300          # أقصى ثواني تعلّم في الجولة الواحدة
PAGES_PER_SOURCE = 40

NOTE_AUTO = ("الأداة دي بتحرّك حاجة واحدة بس: بتكتب في فولدر بياناتها. "
             "ما بتمسحش، وما بتنقلش، وما بتلمس أي حساب، وما بتصرفش أي فلوس.")


# ------------------------------------------------------------------ storage
def auto_dir():
    os.makedirs(AUTO_DIR, exist_ok=True)
    return AUTO_DIR


def load_conf():
    conf = read_json(CONF_PATH, {}) or {}
    conf.setdefault("folders", [])
    conf.setdefault("times", list(DEFAULT_TIMES))
    # الاسم القديم pages_budget كان بيتساب، والافتراضي كان بيتحط فوقه،
    # فالجولة تقرا ٣٠٠ والسطر يطبع حاجة تانية. بننقل الرقم القديم لاسمه
    # الجديد مرة واحدة، وبعدها مفيش اتنين يقولوا رقمين.
    if not conf.get("seconds_budget") and conf.get("pages_budget"):
        conf["seconds_budget"] = conf["pages_budget"]
    conf.setdefault("seconds_budget", DEFAULT_BUDGET)
    return conf


def save_conf(conf):
    write_json(CONF_PATH, conf)


def log(record):
    auto_dir()
    record = dict(record)
    record.setdefault("t", time.time())
    record.setdefault("at", dt(record["t"]))
    guard_write(LOG_PATH)
    with open_out(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


def read_log():
    rows = []
    if not os.path.isfile(LOG_PATH):
        return rows
    with open(LOG_PATH, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except Exception:
                continue
    return rows


def load_seen():
    return read_json(SEEN_PATH, {}) or {}


def save_seen(data):
    write_json(SEEN_PATH, data)


# ------------------------------------------------------------------ learning
def pages_by_subject():
    import ain_mem
    counts = {}
    for entry in ain_mem.load_index():
        subject = entry.get("subject")
        if subject:
            counts[subject] = counts.get(subject, 0) + 1
    return counts


def pending_for_subject(subject):
    import ain_learn
    import ain_mem
    hosts = set()
    for src in ain_learn.sources_for(subject):
        hosts.add(_host(src["url"]))
    total = 0
    try:
        names = os.listdir(ain_mem.MEM_DIR)
    except OSError:
        names = []
    for name in names:
        if not name.startswith("queue-"):
            continue
        data = read_json(os.path.join(ain_mem.MEM_DIR, name), {}) or {}
        if data.get("host") in hosts:
            total += len(data.get("pending", []))
    return total


def _host(url):
    import urllib.parse
    return urllib.parse.urlsplit(url).netloc.lower()


def pick_subject(conf):
    """الموضوع اللي عليه الدور: اللي لسه في طابوره صفحات، وإلا اللي مجرّبش."""
    import ain_learn
    tried = load_state()
    for subject in ain_learn.SUBJECTS:
        if pending_for_subject(subject) > 0:
            return subject, "فيه صفحات في الطابور"
    for subject in ain_learn.SUBJECTS:
        keys = [k for k in tried if k.startswith(subject + "|")]
        if not keys:
            return subject, "لسه مبدأش"
    for subject in ain_learn.SUBJECTS:
        if pending_for_subject(subject) > 0:
            return subject, "فيه صفحات في الطابور"
    return None, "كل المواضيع خلصت"


def budget_seconds(conf):
    """سقف التعلّم بالثواني، من مكان واحد.

    `seconds_budget` هو الاسم الصح. `pages_budget` اسم قديم لسه في إعدادات
    ناس، وبيتقري كثواني برضه عشان السطر اللي بيتطبع والجولة يتفقوا.
    """
    for key in ("seconds_budget", "pages_budget"):
        try:
            value = int(conf.get(key) or 0)
        except (TypeError, ValueError):
            value = 0
        if value > 0:
            return value
    return DEFAULT_BUDGET


def load_state():
    import ain_learn
    return ain_learn.load_state()


def learn_once(conf, run_id):
    """بياخد موضوع واحد ويكمّل فيه لحد ما الميزانية تخلص."""
    import ain_learn
    budget = budget_seconds(conf)
    before = pages_by_subject()
    subject, why = pick_subject(conf)
    if not subject:
        return {"subject": None, "pages": 0, "why": why, "ok": True}
    sources = ain_learn.sources_for(subject) or [{}]
    left = budget
    ran = []
    for src in sources:
        if left <= 0:
            break
        args = type("A", (), {})()
        args.subject = subject
        args.action = None
        args.all = False
        args.pages = 0          # تنظيم تلقائي: الموقع هو اللي يحدد
        args.seconds = max(30, int(left / max(1, len(sources))))
        args.delay = None
        args.only = _host(src["url"])
        started = time.time()
        try:
            ain_learn.cmd_learn(args)
        except KeyboardInterrupt:
            raise
        except Exception as exc:
            ran.append({"source": src["name"], "pages": 0, "error": str(exc)})
            continue
        after = pages_by_subject()
        got = after.get(subject, 0) - before.get(subject, 0)
        got = max(0, got)
        # الميزانية بالثواني زي اسمها: بنخصم الوقت اللي المصدر خده فعلاً،
        # مش عدد الصفحات. صفحة واحدة كانت بتخصم ثانية واحدة، فالجولة كانت
        # تكمل بعد ما الوقت يخلص بكتير.
        spent = max(0.0, time.time() - started)
        left -= max(1.0, spent)
        before = after
        ran.append({"source": src["name"], "pages": got,
                    "seconds": round(time.time() - started, 1)})
        log({"kind": "learn", "run": run_id, "subject": subject,
             "source": src["name"], "pages": got})
        if got == 0:
            # مفيش صفحات جديدة من المصدر ده: نكمّل للي بعده
            continue
    total = sum(item.get("pages", 0) for item in ran)
    seconds = sum(item.get("seconds", 0) for item in ran)
    return {"subject": subject, "why": why, "pages": total,
            "seconds": round(seconds, 1), "sources": ran, "ok": True}


# ------------------------------------------------------------------ watching
def scan_folder(folder):
    from ain import scan
    return scan([folder], 0, {}, verbose=False)


def watch_once(conf, run_id):
    folders = [os.path.abspath(os.path.expanduser(f)) for f in conf.get("folders", [])]
    if not folders:
        return {"folders": [], "new": 0, "changed": 0, "missing": [], "checked": 0}
    seen = load_seen()
    result = {"folders": [], "new": 0, "changed": 0, "missing": [], "checked": 0,
              "items": [], "baseline": []}
    for folder in folders:
        if not os.path.isdir(folder):
            result["missing"].append(folder)
            continue
        result["checked"] += 1
        try:
            scan = scan_folder(folder)
        except Exception as exc:
            result["missing"].append("%s (%s)" % (folder, exc))
            continue
        current = {path: [info["s"], info["m"]] for path, info in scan["files"].items()}
        first_time = folder not in seen
        old = seen.get(folder, {})
        if first_time:
            seen[folder] = current
            result["baseline"].append({"folder": folder, "count": len(current)})
            log({"kind": "watch", "run": run_id, "folder": folder, "baseline": True,
                 "count": len(current)})
            result["folders"].append({"folder": folder, "new": 0, "changed": 0,
                                      "removed": 0, "baseline": True})
            continue
        new_files = [p for p in current if p not in old]
        changed = [p for p in current if p in old and current[p] != old[p]]
        removed = [p for p in old if p not in current]
        seen[folder] = current
        result["new"] += len(new_files)
        result["changed"] += len(changed)
        for path in sorted(new_files + changed, key=lambda p: -current[p][0])[:5]:
            result["items"].append({"folder": folder, "path": path,
                                    "size": current[path][0],
                                    "new": path in new_files})
        result["folders"].append({"folder": folder, "new": len(new_files),
                                  "changed": len(changed), "removed": len(removed)})
        log({"kind": "watch", "run": run_id, "folder": folder,
             "new": len(new_files), "changed": len(changed), "removed": len(removed),
             "names": [os.path.basename(p) for p in (new_files + changed)[:5]]})
    save_seen(seen)
    return result


# ------------------------------------------------------------------ network
def reachable(host):
    for scheme in ("https", "http"):
        try:
            req = urllib.request.Request("%s://%s/robots.txt" % (scheme, host),
                                         headers={"User-Agent": "ain/%s" % VERSION})
            with urllib.request.urlopen(req, timeout=8) as resp:
                if resp.status < 500:
                    return True, ""
        except Exception as exc:
            last = str(exc)
    return False, last if 'last' in dir() else "مفيش اتصال"


# ------------------------------------------------------------------ notify
def notify(line):
    """إشعار ويندوز. لو مش بينفع، السطر بيفضل في اللوج وما بنكذبش."""
    if os.name != "nt":
        return False
    script, env = toast_script_and_env(line)
    try:
        proc = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                              capture_output=True, timeout=25, env=env)
        return proc.returncode == 0
    except Exception:
        return False


def toast_script_and_env(line):
    """(سكربت الإشعار، البيئة اللي فيها النص).

    النص كان بيتحط جوه السكربت بـjson.dumps: العربي كان بيطلع على شكل
    هروب يونيكود، لأن PowerShell مايفهمش الهروب ده، وأي علامة تنصيص كانت
    بتكسر الأمر. دلوقتي النص
    بيروح في متغير بيئة، وPowerShell بيقراه يونيكود زي ما هو.
    """
    script = (
        "$ErrorActionPreference='SilentlyContinue';"
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null;"
        "$t=[Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02);"
        "$x=$t.GetElementsByTagName('text');"
        "$x.Item(0).AppendChild($t.CreateTextNode($env:AIN_TOAST_TITLE)) | Out-Null;"
        "$x.Item(1).AppendChild($t.CreateTextNode($env:AIN_TOAST)) | Out-Null;"
        "$n=[Windows.UI.Notifications.ToastNotification]::new($t);"
        "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('Microsoft.Windows.Shell.RunDialog').Show($n);"
    )
    env = dict(os.environ)
    env["AIN_TOAST"] = line
    env["AIN_TOAST_TITLE"] = "عين"
    return script, env


# ------------------------------------------------------------------ one run
def run_once(args):
    conf = load_conf()
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    started = time.time()
    log({"kind": "start", "run": run_id, "version": VERSION,
         "reason": getattr(args, "reason", "scheduled"),
         "folders": conf.get("folders", [])})
    say("عين: جولة لوحدها (%s)" % run_id)
    say("  الوقت: %s" % dt(started))

    learn = {"subject": None, "pages": 0, "why": "", "sources": []}
    learn_error = None
    try:
        learn = learn_once(conf, run_id)
    except Exception as exc:
        learn_error = str(exc)
        log({"kind": "error", "run": run_id, "where": "learn", "detail": str(exc)})

    watch = {"folders": [], "new": 0, "changed": 0, "missing": [], "checked": 0,
             "items": [], "baseline": []}
    watch_error = None
    try:
        watch = watch_once(conf, run_id)
    except Exception as exc:
        watch_error = str(exc)
        log({"kind": "error", "run": run_id, "where": "watch", "detail": str(exc)})

    # الحالة بصراحة: اشتغلت ومفيش حاجة / مقدرتش أفحص / حصل خطأ
    status = "ok"
    detail = []
    if learn_error:
        status = "error"
        detail.append("التعلّم وقف: %s" % learn_error)
    if watch_error:
        status = "error"
        detail.append("المراقبة وقفت: %s" % watch_error)
    if learn["pages"] == 0 and not learn_error:
        if learn["subject"] is None:
            detail.append("التعلّم: %s" % (learn["why"] or "مفيش موضوع عليه الدور"))
        else:
            ok, why = reachable(_host(_first_source(learn["subject"])))
            if not ok:
                status = "unreachable"
                detail.append("التعلّم: مقدرتش أوصل للنت (%s)" % why)
            else:
                detail.append("التعلّم: النت شغال، بس مفيش صفحات جديدة اتقرت")
    if not conf.get("folders"):
        detail.append("المراقبة: مفيش فولدر متسجل. زوّد واحد: ain auto watch \"D:\\مجلد\"")
    elif watch["missing"]:
        if status == "ok":
            status = "unreachable"
        detail.append("المراقبة: مش لاقي الفولدر: %s" % "، ".join(watch["missing"]))
    elif watch.get("baseline"):
        detail.append("المراقبة: أول مرة أشوف %s، سجّلت اللي فيه (%s) وبعد كده هقول الجديد."
                      % ("، ".join(os.path.basename(b["folder"]) for b in watch["baseline"]),
                         files_word(sum(b["count"] for b in watch["baseline"]))))
    elif watch["new"] == 0 and watch["changed"] == 0:
        detail.append("المراقبة: فحصت %s، مفيش جديد ولا متغير"
                      % dirs_word(watch["checked"]))
    if status == "ok" and learn["pages"] == 0 and (watch["new"] + watch["changed"]) == 0:
        status = "nothing"

    elapsed = time.time() - started
    line = summary_line(learn, watch, status)
    log({"kind": "end", "run": run_id, "status": status, "seconds": round(elapsed, 1),
         "learned": learn["pages"], "subject": learn["subject"],
         "new": watch["new"], "changed": watch["changed"], "detail": detail,
         "line": line})
    say("")
    say("  " + line)
    for item in detail:
        say("    - %s" % item)
    say("  خدت %s." % elapsed_word(elapsed))
    showed = False
    if args.notify and (watch["new"] or watch["changed"] or learn["pages"]):
        showed = notify(line)
    say("  اللوج: %s" % LOG_PATH)
    say("  شوف النهاردة: ain auto today")
    say(NOTE_AUTO)
    return 0


def _first_source(subject):
    import ain_learn
    sources = ain_learn.SOURCES.get(subject) or []
    return sources[0]["url"] if sources else "https://example.com"


def new_word(n):
    if n == 1:
        return "ملف واحد جديد"
    if n == 2:
        return "ملفين جداد"
    if n <= 10:
        return "%d ملفات جديدة" % n
    return "%d ملف جديد" % n


def changed_word(n):
    if n == 1:
        return "ملف واحد اتغير"
    if n == 2:
        return "ملفين اتغيروا"
    if n <= 10:
        return "%d ملفات اتغيرت" % n
    return "%d ملف اتغير" % n


def summary_line(learn, watch, status):
    parts = []
    if learn.get("pages"):
        parts.append("تعلّمت %s جديد في %s" % (files_word(learn["pages"]), learn["subject"]))
    if watch.get("new"):
        parts.append("لقيت " + new_word(watch["new"]))
    if watch.get("changed"):
        parts.append("و" + changed_word(watch["changed"]))
    if status == "unreachable":
        return "عين: جولة حصلت بس مقدرتش تفحص كل حاجة — " + ("، ".join(parts) if parts else "مفيش نت أو الفولدر مش موجود")
    if not parts:
        return "عين: جولة حصلت، ومفيش جديد ولا متغير."
    return "عين: " + "، و".join(parts) + "."


# ------------------------------------------------------------------ windows task
TASK_XML = """<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>ain: learning and watching in the background (no password stored, runs as the signed-in user)</Description>
  </RegistrationInfo>
  <Triggers>
{triggers}
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{user}</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <IdleSettings>
      <StopOnIdleEnd>false</StopOnIdleEnd>
      <RestartOnIdle>false</RestartOnIdle>
    </IdleSettings>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <RunOnlyIfIdle>false</RunOnlyIfIdle>
    <ExecutionTimeLimit>PT40M</ExecutionTimeLimit>
    <Priority>7</Priority>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>cmd.exe</Command>
      <Arguments>/c ""{cmd}" auto run"</Arguments>
    </Exec>
  </Actions>
</Task>
"""

TRIGGER = """    <CalendarTrigger>
      <StartBoundary>2026-01-01T{time}:00</StartBoundary>
      <Enabled>true</Enabled>
      <ScheduleByDay>
        <DaysInterval>1</DaysInterval>
      </ScheduleByDay>
    </CalendarTrigger>"""


def task_xml(conf):
    times = conf.get("times") or DEFAULT_TIMES
    triggers = "\n".join(TRIGGER.format(time=t) for t in times)
    user = os.environ.get("USERNAME") or os.environ.get("USER") or "user"
    domain = os.environ.get("USERDOMAIN")
    who = ("%s\\%s" % (domain, user)) if domain else user
    here = os.path.dirname(os.path.abspath(__file__))
    cmd = os.path.join(here, "ain.cmd")
    return TASK_XML.format(triggers=triggers, user=who, cmd=cmd)


def schtasks(args):
    return subprocess.run(["schtasks"] + args, capture_output=True, text=True, encoding="utf-8", errors="replace")


def cmd_auto_setup(args):
    conf = load_conf()
    if getattr(args, "times", None):
        conf["times"] = [t.strip() for t in args.times.split(",") if t.strip()]
    if getattr(args, "budget", None):
        # الجولة بتقرا seconds_budget، فالكتابة في pages_budget لوحدها كانت بتضيع.
        conf["seconds_budget"] = int(args.budget)
    save_conf(conf)
    if os.name != "nt":
        say("عين: الإعدادات اتحفظت (المواعيد: %s، سقف التعلّم: %s)."
            % ("، ".join(conf["times"]),
               secs_word(budget_seconds(conf))))
        say("تسجيل المهمة المجدولة بيحصل على ويندوز بس. الجولة نفسها شغالة في أي مكان: ain auto run")
        return 2
    xml = task_xml(conf)
    path = os.path.join(auto_dir(), "task.xml")
    guard_write(path)
    with open_out(path, "w", encoding="utf-16") as f:
        f.write(xml)
    say("عين: تسجيل الجولة التلقائية")
    say("  المواعيد: %s كل يوم" % "، ".join(conf["times"]))
    say("  بتشتغل بحسابك (%s)، من غير أي باسورد محفوظ، وبأقل صلاحيات." % os.environ.get("USERNAME", "؟"))
    say("  لو الجهاز كان مقفول في الميعاد، بتشتغل أول ما يرجع (StartWhenAvailable).")
    say("  سقف التعلّم في الجولة: %s." % secs_word(budget_seconds(conf)))
    res = schtasks(["/Create", "/TN", TASK_NAME, "/XML", path, "/F"])
    out = (res.stdout or "") + (res.stderr or "")
    if res.returncode != 0:
        say("  التسجيل فشل (كود %d): %s" % (res.returncode, out.strip()[:300]))
        return 2
    q = schtasks(["/Query", "/TN", TASK_NAME, "/FO", "LIST"])
    ok = q.returncode == 0
    say("  المهمة اتسجلت: %s" % ("أيوه، ومتأكد بالسؤال عليها" if ok else "مش متأكد — السؤال عليها فشل"))
    for line in (q.stdout or "").splitlines():
        if "Next Run Time" in line or "Status" in line or "TaskName" in line:
            say("    %s" % line.strip())
    say("")
    say("  إزالتها بأمر واحد: ain auto remove")
    say("  تجربة فورًا: ain auto run --notify")
    say(NOTE_AUTO)
    return 0


def cmd_auto_remove(args):
    if os.name != "nt":
        say("مفيش مهمة مجدولة على النظام ده أصلاً.")
        return 2
    res = schtasks(["/Delete", "/TN", TASK_NAME, "/F"])
    out = ((res.stdout or "") + (res.stderr or "")).strip()
    if res.returncode == 0:
        say("المهمة اتشالت. مفيش حاجة هتشتغل لوحدها تاني.")
    else:
        say("مقدرتش أشيلها (كود %d): %s" % (res.returncode, out[:200]))
        return 2
    say(NOTE_AUTO)
    return 0


def cmd_auto_watch(args):
    conf = load_conf()
    folders = conf.get("folders", [])
    args.action = "remove" if getattr(args, "remove", False) else "add"
    if not args.folder:
        say("عين: الفولدرات اللي بيراقبها")
        if not folders:
            say("  مفيش ولا واحد. زوّد: ain auto watch \"D:\\مجلد\"")
        for folder in folders:
            say("  %s  %s" % (folder, "" if os.path.isdir(folder) else "(مش موجود دلوقت)"))
        say(NOTE_AUTO)
        return 0
    if args.action == "remove":
        target = os.path.abspath(os.path.expanduser(args.folder))
        if target in folders:
            folders.remove(target)
            conf["folders"] = folders
            save_conf(conf)
            say("اتشال من المراقبة: %s" % target)
        else:
            say("مش في القايمة: %s" % target)
        say(NOTE_AUTO)
        return 0
    folder = os.path.abspath(os.path.expanduser(args.folder))
    if not os.path.isdir(folder):
        say("مفيش فولدر بالمسار ده: %s" % folder)
        return 2
    if folder not in folders:
        folders.append(folder)
        conf["folders"] = folders
        save_conf(conf)
    say("عين هيبص على الفولدر ده في كل جولة: %s" % folder)
    say("  أول جولة بعد كده بتسجّل اللي موجود، والجولات اللي بعدها بتقول الجديد.")
    say("  ما بيمسحش، وما بينقلش، وما بيفتح الملفات: بيقرا الاسم والحجم والتاريخ بس.")
    say(NOTE_AUTO)
    return 0


def cmd_auto_today(args):
    rows = read_log()
    say("عين: النهاردة")
    if not rows:
        say("  مفيش أي جولة اتسجلت. لو المفروض يشتغل لوحده: ain auto setup")
        say(NOTE_AUTO)
        return 0
    today = datetime.now().strftime("%Y-%m-%d")
    todays = [r for r in rows if r.get("at", "").startswith(today)]
    ends = [r for r in rows if r.get("kind") == "end"]
    last = ends[-1] if ends else None
    if last:
        say("  آخر جولة: %s (%s) — %s" % (last["at"], ago(last["t"]), last.get("line", "")))
    starts_today = [r for r in todays if r.get("kind") == "start"]
    if not starts_today:
        say("  النهاردة لسه مجراش حاجة.")
        if last:
            say("  آخر مرة اشتغل: %s." % last["at"])
        say(NOTE_AUTO)
        return 0
    say("  جولات النهاردة: %d" % len(starts_today))
    learned = [r for r in todays if r.get("kind") == "learn" and r.get("pages")]
    if learned:
        total = sum(r["pages"] for r in learned)
        say("  اتعلّم النهاردة: %s." % files_word(total))
        agg = {}
        for r in learned:
            key = (r.get("subject"), r.get("source"))
            agg[key] = agg.get(key, 0) + r["pages"]
        for (subject, source), count in agg.items():
            say("    - %s: %s من %s" % (subject, files_word(count), source))
    else:
        say("  اتعلّم النهاردة: مفيش صفحات جديدة.")
    watched = [r for r in todays if r.get("kind") == "watch"]
    if watched:
        found = [(r, r.get("names") or []) for r in watched if (r.get("new") or r.get("changed"))]
        if found:
            say("  لقى:")
            for r, names in found:
                say("    - %s: %s جديد، %s اتغيروا  %s"
                    % (os.path.basename(r.get("folder", "")), r.get("new", 0),
                       r.get("changed", 0), "، ".join(names[:3])))
        else:
            say("  المراقبة: فحص الفولدرات، مفيش جديد ولا متغير.")
    ends_today = [r for r in todays if r.get("kind") == "end"]
    if ends_today:
        status = ends_today[-1].get("status")
        words = {"ok": "اشتغلت ولقت حاجة", "nothing": "اشتغلت، مفيش حاجة جديدة",
                 "unreachable": "اشتغلت بس مقدرتش تفحص كل حاجة",
                 "error": "حصل خطأ"}
        say("  آخر جولة النهاردة: %s" % words.get(status, status))
        for line in ends_today[-1].get("detail", [])[:4]:
            say("    - %s" % line)
    errors = [r for r in todays if r.get("kind") == "error"]
    if errors:
        say("  أخطاء: %d" % len(errors))
        for r in errors[-3:]:
            say("    - %s: %s" % (r.get("where"), r.get("detail", "")[:120]))
    say("")
    say("  اللوج الكامل: %s" % LOG_PATH)
    say(NOTE_AUTO)
    return 0


def cmd_auto_status(args):
    conf = load_conf()
    say("عين: الجولة التلقائية")
    say("  المواعيد: %s" % "، ".join(conf.get("times") or DEFAULT_TIMES))
    say("  سقف التعلّم في الجولة: %s" % secs_word(budget_seconds(conf)))
    folders = conf.get("folders") or []
    say("  الفولدرات المراقبة: %s" % ("، ".join(folders) if folders else "مفيش"))
    if os.name == "nt":
        q = schtasks(["/Query", "/TN", TASK_NAME, "/FO", "LIST"])
        if q.returncode == 0:
            say("  المهمة في ويندوز: مسجلة")
            for line in (q.stdout or "").splitlines():
                if "Next Run Time" in line or "Status" in line:
                    say("    %s" % line.strip())
        else:
            say("  المهمة في ويندوز: مش مسجلة (شغّل: ain auto setup)")
    else:
        say("  المهمة المجدولة: على ويندوز بس")
    rows = [r for r in read_log() if r.get("kind") == "end"]
    if rows:
        say("  آخر جولة: %s (%s)" % (rows[-1]["at"], ago(rows[-1]["t"])))
    else:
        say("  آخر جولة: مفيش")
    say(NOTE_AUTO)
    return 0


def add_subcommands(sub):
    p = sub.add_parser("auto", help="الجولة التلقائية: تعلّم ومراقبة من غير ما تطلب")
    dsub = p.add_subparsers(dest="action")

    q = dsub.add_parser("setup", help="يسجّل مهمة ويندوز مجدولة (٢-٣ مرات في اليوم)")
    q.add_argument("--times", default=None, help="مواعيد مفصولة بفاصلة، مثل 08:30,14:30,20:30")
    q.add_argument("--budget", type=int, default=None, help="سقف صفحات التعلّم في الجولة")
    q.set_defaults(func=cmd_auto_setup)

    q = dsub.add_parser("remove", help="يشيل المهمة المجدولة")
    q.set_defaults(func=cmd_auto_remove)

    q = dsub.add_parser("watch", help="يزوّد فولدر للمراقبة، أو يعرضها، أو يشيلها بـ --remove")
    q.add_argument("folder", nargs="?", default=None, help="مسار الفولدر")
    q.add_argument("--remove", action="store_true", help="يشيل الفولدر من المراقبة")
    q.set_defaults(func=cmd_auto_watch)

    q = dsub.add_parser("run", help="جولة واحدة دلوقت (نفس اللي المهمة بتعمله)")
    q.add_argument("--notify", action="store_true", help="يحاول يعرض إشعار ويندوز")
    q.add_argument("--reason", default="manual")
    q.set_defaults(func=run_once)

    q = dsub.add_parser("today", help="اللي حصل النهاردة: اتعلّم إيه، لقى إيه، وآخر جولة")
    q.set_defaults(func=cmd_auto_today)

    q = dsub.add_parser("status", help="حالة المهمة والفولدرات وآخر جولة")
    q.set_defaults(func=cmd_auto_status)


def main(argv=None):
    from ain_core import setup_stdout
    setup_stdout()
    import argparse
    p = argparse.ArgumentParser(prog="ain auto")
    sub = p.add_subparsers(dest="cmd")
    add_subcommands(sub)
    args = p.parse_args(argv)
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
