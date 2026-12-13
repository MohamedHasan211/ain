#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""عين: النافذة. خانة تكتب فيها، وتحت منها شغل بيحصل قدامك سطر بسطر.

النافذة مش محرّك جديد: كل اللي بتعمله إنها تفهم الطلب، وتشغّل نفس أوامر ain
كعملية منفصلة، وتعرض المخرجات وهي بتطلع. أي عيب في أمر هو عيب هنا، ومفيش
نسخة تانية من المنطق.
"""

import os
import queue
import re
import subprocess
import sys
import threading

_SAID_PERMS = {"done": False}

HERE = os.path.dirname(os.path.abspath(__file__))
AIN = os.path.join(HERE, "ain.py")

HELP_LINES = [
    "I have no command for that, so I will try to build it.",
    "Things that run straight away:",
    "  open chrome / close chrome / write <text> / delete <file>",
    "  install vlc / report on Downloads / machine health / biggest files",
    "  find <name> / index / ask <words> / goals / add goal <text>",
    "  skills / apps / status / today",
]

BROWSERS = ["chrome", "msedge", "edge", "firefox", "brave", "opera", "vivaldi", "arc"]
BROWSER_WORDS = ("browser", "متصفح", "براوزر", "انترنت", "internet")
EXPLICIT = {
    "chrome": ["chrome", "كروم", "جوجل كروم"],
    "edge": ["edge", "ايدج", "إيدج"],
    "firefox": ["firefox", "فايرفوكس"],
    "brave": ["brave", "بريف"],
    "opera": ["opera", "اوبرا"],
    "vlc": ["vlc", "في ال سي"],
    "notepad": ["notepad", "نوتباد", "المفكرة"],
    "code": ["vs code", "vscode", "كود"],
    "word": ["word", "وورد"],
    "excel": ["excel", "اكسل"],
}
AR_DOWNLOADS = ("التنزيلات", "تنزيلات", "downloads")


def downloads_dir():
    home = os.path.expanduser("~")
    for name in ("Downloads", "Downloads "):
        path = os.path.join(home, name)
        if os.path.isdir(path):
            return path
    return home


QUOTED_RE = re.compile(r'"([^"]+)"' + r"|'([^']+)'")


def looks_like_path(token):
    return os.sep in token or "/" in token or "\\" in token or ":" in token


def find_path(text):
    # F78: مسار بين علامتي تنصيص بيتاخد كامل. قبل كده التنصيص كان بيتشال
    # والتقسيم بيحصل على المسافات، فـ"C:\My Files\a.txt" كان بيطلع "C:\My".
    for match in QUOTED_RE.finditer(text):
        quoted = (match.group(1) or match.group(2) or "").strip()
        if quoted and looks_like_path(quoted):
            return quoted.strip("،,.")
    for token in text.replace('"', " ").replace("'", " ").split():
        if looks_like_path(token):
            return token.strip("،,.")
    for word in AR_DOWNLOADS:
        if word in text.lower():
            return downloads_dir()
    return None


def _words(text, drop):
    out = []
    for token in text.split():
        low = token.lower().strip("،,.؟?")
        if low and low not in drop:
            out.append(token.strip("،,.؟?"))
    return out


def needs_confirmation(args):
    """أوامر بتشيل حاجة: لازم تتأكد من النافذة قبل ما تتنفّذ."""
    args = list(args or [])
    return args[:2] == ["do", "delete"] and "--yes" not in args


def confirm_args(args, yes):
    """بيتنفّذ ولا لأ. لو المستخدم قال آه بنضيف --yes، ولو قال لأ بنرجّع None.

    ain do delete بقى بيوقف بعد الخطة من غير --yes، فالنافذة لازم تسأل
    وتضيف --yes بنفسها، وإلا هتقول «مسحت» وماتكونش مستية حاجة.
    """
    args = list(args or [])
    if not needs_confirmation(args):
        return args
    if not yes:
        return None
    return args + ["--yes"]


def run_capture(args, timeout=60):
    """يشغّل أمر ويجمع مخرجاته (للقراءة بس، مش للعرض)."""
    cmd = [sys.executable, AIN] + list(args) + ["--lang", "ar"]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=timeout, cwd=HERE)
        return (proc.stdout or "") + (proc.stderr or "")
    except Exception:
        return ""


def installed_names():
    return run_capture(["app", "list"], timeout=60).lower()


def pick_program(text):
    """(الاسم, السبب) لو الطلب عن برنامج. بيختار الأقرب لو الطلب مش مسمّى."""
    low = text.lower()
    for name, words in EXPLICIT.items():
        for word in words:
            if word in low:
                return name, "you named it"
    if any(word in low for word in BROWSER_WORDS):
        listing = installed_names()
        for candidate in BROWSERS:
            if candidate and candidate in listing:
                return candidate, "the best browser I can see installed"
        return BROWSERS[0], "my default pick; I could not read the installed list to confirm"
    return None, ""


def route(text):
    """(أمر ain, ملاحظة, رد فعل مبدئي) أو (None, سبب, رد)."""
    low = (text or "").lower()
    if not low.strip():
        return None, "empty", "Type something first."
    path = find_path(text)

    if any(word in low for word in ("open", "افتح", "شغل", "شغّل", "ابدأ")):
        if path:
            return ["do", "open", path], "open %s" % path, None
        program, why = pick_program(text)
        if program:
            return (["do", "open", program], "open %s (%s)" % (program, why),
                    "Picked %s - %s." % (program, why))
        words = _words(text, {"open", "افتح", "شغل", "شغّل", "على", "the", "this", "pc"})
        if words:
            return (["do", "open"] + words, "open %s" % " ".join(words),
                    "No exact name in the request; trying %s." % " ".join(words))

    if any(word in low for word in ("close", "اقفل", "غلق", "قفل")):
        program, why = pick_program(text)
        if program:
            return ["do", "close", program], "close %s (%s)" % (program, why), "Closing %s." % program
        words = _words(text, {"close", "اقفل", "غلق", "قفل", "the", "برنامج"})
        if words:
            return ["do", "close"] + words, "close %s" % " ".join(words), None

    if any(word in low for word in ("delete", "remove", "امسح", "احذف")):
        if path:
            return ["do", "delete", path], "delete %s (Recycle Bin)" % path, None
        words = _words(text, {"delete", "remove", "امسح", "احذف", "الملف", "file", "the"})
        if words:
            return ["do", "delete"] + words, "delete %s (Recycle Bin)" % " ".join(words), None
        return None, "delete needs a path", "Which file? Give me a path."

    if any(word in low for word in ("install", "سطب", "سطّب")):
        program, why = pick_program(text)
        words = _words(text, {"install", "سطب", "سطّب", "program", "برنامج", "the"})
        target = program or (words[0] if words else None)
        if target:
            return (["app", "install", target], "install %s" % target,
                    "Installing %s." % target)
        return None, "install needs a program name", "Which program?"

    if any(word in low for word in ("write", "اكتب", "اكتبلي")):
        quoted = None
        for mark in ('"', "«", "\u201d"):
            if mark in text:
                parts = text.split(mark)
                if len(parts) > 2:
                    quoted = parts[1]
                    break
        if quoted:
            return (["do", "write", quoted], "type text into the foreground window",
                    "Typing it into whatever window is in front.")
        return None, "write needs the text in quotes", 'Put the text in quotes: write "hello"'

    if "تقرير" in low or "report" in low:
        if not path:
            return None, "report needs a folder", "Report on which folder? Say: report on Downloads"
        return ["do", "report", path], "report on %s" % path, None
    if "صحة" in low or "health" in low or "حرارة" in low or "بطارية" in low:
        return ["health"], "machine health", None
    if ("أكبر" in low or "اكبر" in low or "biggest" in low or "big" in low) and \
            ("ملف" in low or "files" in low or "file" in low):
        return ["big"], "biggest files", None
    if "فهرس" in low or "index" in low:
        return ["index"], "index the files", None
    if "مهارات" in low or "skills" in low:
        return ["skills", "list"], "list the skills ain wrote", None
    if "برامج" in low or "apps" in low or "programs" in low:
        return ["app", "list"], "list installed programs", None
    if "هدف" in low or "أهداف" in low or "goals" in low or "goal" in low:
        if "زوّد" in low or "زود" in low or "ضيف" in low or "add" in low:
            words = _words(text, {"زوّد", "زود", "ضيف", "هدف", "أهداف", "add", "goal", "goals",
                                  "عايز", "محتاج"})
            if not words:
                return None, "add goal needs the goal text", "Add which goal?"
            return ["goal", "add"] + words, "add a goal", None
        return ["goal", "list"], "list the goals", None
    if "حالة" in low or "status" in low:
        return ["status"], "status", None
    if "النهاردة" in low or "today" in low or "اليوم" in low:
        return ["auto", "today"], "what it did today", None
    if "اسأل" in low or "ask" in low or "ذاكرة" in low:
        words = _words(text, {"اسأل", "عن", "ask", "ذاكرة", "memory", "في", "على"})
        if not words:
            return None, "ask needs words", "Ask about what?"
        return ["ask"] + words, "search the memory", None
    if "دور" in low or "فين" in low or "find" in low or "لاقي" in low:
        words = _words(text, {"دور", "على", "فين", "عن", "find", "لاقي", "search", "for"})
        if not words:
            return None, "find needs a name", "Find what?"
        return ["find"] + words, "find a file by name", None
    return None, "no route", None


_BUSY = {"on": False}


def try_begin():
    """بيحجز الشغل. لو فيه طلب لسه شغال، بيرجع False.

    F79: كل Enter كان بيفتح ثريد جديد، فطلبين كانوا بيشتغلوا في نفس الوقت
    على نفس الملفات ونفس الشاشة.
    """
    if _BUSY["on"]:
        return False
    _BUSY["on"] = True
    return True


def finish():
    _BUSY["on"] = False


def run(args, emit, timeout=1800):
    """يشغّل أمر ain ويعرض كل سطر وهو طالع. بيرجع كود الخروج."""
    cmd = [sys.executable, AIN] + list(args) + ["--lang", "en"]
    env = dict(os.environ)
    env["AIN_WIN"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    emit("$ ain " + " ".join(args))
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace", env=env,
                                cwd=HERE)
    except Exception as exc:
        emit("could not start ain: %s" % exc)
        return 1
    # F79: لو الأمر علّق، الثريد كان بيموت بـTimeoutExpired من غير أي سطر في
    # الشاشة، والمستخدم يستنى على شغل مش جاي. دلوقتي بيتقفل ويتقال إنه اتوقف.
    timed_out = {"on": False}

    def kill():
        timed_out["on"] = True
        try:
            proc.kill()
        except Exception:
            pass

    timer = threading.Timer(timeout, kill)
    timer.daemon = True
    timer.start()
    try:
        for line in proc.stdout:
            emit(line.rstrip())
        try:
            proc.wait(timeout=max(1, timeout))
        except subprocess.TimeoutExpired:
            timed_out["on"] = True
            try:
                proc.kill()
            except Exception:
                pass
    finally:
        timer.cancel()
    if timed_out["on"]:
        emit("[stopped: it ran longer than %s seconds and was killed]" % timeout)
        return 1
    emit("[done: exit %d]" % proc.returncode)
    return proc.returncode


# ------------------------------------------------------------------ الواجهة
def main_window():
    import tkinter as tk
    from tkinter import scrolledtext

    root = tk.Tk()
    root.title("ain")
    root.geometry("900x600")
    root.configure(bg="#12141a")

    head = tk.Label(root, text="ain — type what you want, in Arabic or English",
                    bg="#12141a", fg="#d7dae0", anchor="w",
                    font=("Segoe UI", 11, "bold"), padx=10, pady=8)
    head.pack(fill="x")

    feed = scrolledtext.ScrolledText(root, wrap="word", bg="#0c0e13", fg="#e6e8ee",
                                     insertbackground="#e6e8ee", font=("Consolas", 11),
                                     borderwidth=0, padx=10, pady=8, state="disabled")
    feed.pack(fill="both", expand=True)

    box = tk.Frame(root, bg="#12141a")
    box.pack(fill="x", padx=10, pady=8)
    entry = tk.Entry(box, bg="#1b1f27", fg="#e6e8ee", insertbackground="#e6e8ee",
                     font=("Segoe UI", 12), borderwidth=0, relief="flat")
    entry.pack(side="left", fill="x", expand=True, ipady=8)

    events = queue.Queue()

    def emit(line):
        events.put(line)

    def pump():
        while True:
            try:
                line = events.get_nowait()
            except queue.Empty:
                break
            feed.configure(state="normal")
            feed.insert("end", line + "\n")
            feed.see("end")
            feed.configure(state="disabled")
        root.after(80, pump)

    def answer(text):
        args, note, reply = route(text)
        emit("")
        emit("> " + text)
        if reply:
            emit(reply)
        if args is not None:
            if needs_confirmation(args):
                answer = {"yes": False}
                asked = threading.Event()

                def ask():
                    # try/finally: لو الديالوج نفسه رمى (مفيش شاشة، خطأ Tk)،
                    # لازم الحدث يتفتح، وإلا الوركر يستنى للأبد والنافذة تتقفل.
                    try:
                        from tkinter import messagebox
                        answer["yes"] = bool(messagebox.askyesno(
                            "ain", "Delete this?\n\n%s\n\nIt goes to the Recycle Bin." %
                            "\n".join(args[2:])))
                    except Exception as exc:
                        answer["error"] = "%s: %s" % (type(exc).__name__, str(exc)[:160])
                        answer["yes"] = False
                    finally:
                        asked.set()

                root.after(0, ask)
                if not asked.wait(timeout=120):
                    # الديالوج ماردش: ده «لأ»، مش انتظار أبدي.
                    answer["yes"] = False
                    answer["error"] = answer.get("error") or "the confirmation dialog did not answer"
                confirmed = confirm_args(args, answer["yes"])
                if confirmed is None:
                    emit("cancelled: nothing was deleted.")
                    if answer.get("error"):
                        emit("(the confirmation could not be shown: %s)" % answer["error"])
                    return
                args = confirmed
            emit("(" + note + ")")
            run(args, emit)
            return
        if note in ("empty", "report needs a folder", "add goal needs the goal text",
                    "find needs a name", "ask needs words", "delete needs a path",
                    "install needs a program name", "write needs the text in quotes"):
            return
        emit("No command covers that yet. Building it: search, write, run, check.")
        if not _SAID_PERMS["done"]:
            emit("The code ain writes runs here with your own permissions: it can read, "
                 "write and delete the same files you can.")
            _SAID_PERMS["done"] = True
        emit("(this is: ain skills build \"" + text + "\")")
        run(["skills", "build", text, "--attempts", "3"], emit, timeout=900)

    def worker(text):
        try:
            answer(text)
        finally:
            finish()

    def submit(_event=None):
        text = entry.get().strip()
        if not text:
            return
        if not try_begin():
            emit("still working on the previous request - wait for it to finish.")
            return
        entry.delete(0, "end")
        threading.Thread(target=worker, args=(text,), daemon=True).start()

    send = tk.Button(box, text="Send", command=submit, bg="#2b6cf6", fg="white",
                     activebackground="#1f57cf", activeforeground="white",
                     borderwidth=0, padx=16, pady=6, font=("Segoe UI", 11, "bold"))
    send.pack(side="right", padx=(8, 0))
    entry.bind("<Return>", submit)

    emit("ain is ready. Type a request and press Enter.")
    for line in HELP_LINES[:1] + HELP_LINES[1:5]:
        emit(line)
    entry.focus_set()
    pump()
    root.mainloop()
    return 0


def cmd_win(args):
    try:
        return main_window()
    except Exception as exc:
        import ain_io
        print("ain win: cannot open the window: %s: %s" % (type(exc).__name__, exc))
        print("(needs a desktop session; on a server use the commands instead)")
        # النافذة اختيارية: مفيش داعي "FAILED" لما تكون هي بس الناقصة.
        from ain_core import soft_exit
        soft_exit()
        return 2


def add_subcommands(sub):
    p = sub.add_parser("win", help="افتح نافذة: اكتب الطلب وشوف الشغل بيحصل")
    p.set_defaults(func=cmd_win)
