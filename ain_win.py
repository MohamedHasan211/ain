#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""عين: النافذة. خانة تكتب فيها، وتحت منها شغل بيحصل قدامك سطر بسطر.

النافذة مش محرّك جديد: كل اللي بتعمله إنها تفهم الطلب، وتشغّل نفس أوامر ain
كعملية منفصلة، وتعرض المخرجات وهي بتطلع. أي عيب في أمر هو عيب هنا، ومفيش
نسخة تانية من المنطق.
"""

import os
import queue
import subprocess
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
AIN = os.path.join(HERE, "ain.py")

HELP_LINES = [
    "I did not understand that. Things I can do:",
    "  report on Downloads        -> ain do report",
    "  machine health             -> ain health",
    "  biggest files              -> ain big",
    "  find <name>                -> ain find",
    "  index                      -> ain index",
    "  goals / add goal <text>    -> ain goal list / ain goal add",
    "  skills                     -> ain skills list",
    "  apps                       -> ain app list",
    "  status                     -> ain status",
    "  ask <words>                -> ain ask",
]

AR_DOWNLOADS = ("التنزيلات", "تنزيلات", "downloads")


def downloads_dir():
    home = os.path.expanduser("~")
    for name in ("Downloads", "Downloads "):
        path = os.path.join(home, name)
        if os.path.isdir(path):
            return path
    return home


def find_path(text):
    """أي حاجة شكلها مسار في الكلام."""
    for token in text.replace('"', " ").replace("'", " ").split():
        if os.sep in token or "/" in token or "\\" in token or ":" in token:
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


def route(text):
    """(أمر ain, ملاحظة) أو (None, سبب)."""
    low = (text or "").lower()
    if not low.strip():
        return None, "empty"
    if "تقرير" in low or "report" in low:
        path = find_path(text)
        if not path:
            return None, "report needs a folder"
        return ["do", "report", path], "report on %s" % path
    if "صحة" in low or "health" in low or "حرارة" in low or "بطارية" in low:
        return ["health"], "machine health"
    if ("أكبر" in low or "اكبر" in low or "biggest" in low or "big" in low) and \
            ("ملف" in low or "files" in low or "file" in low):
        return ["big"], "biggest files"
    if "فهرس" in low or "index" in low:
        return ["index"], "index the files"
    if "مهارات" in low or "skills" in low:
        return ["skills", "list"], "list the skills ain wrote"
    if "برامج" in low or "apps" in low or "programs" in low:
        return ["app", "list"], "list installed programs"
    if "هدف" in low or "أهداف" in low or "goals" in low or "goal" in low:
        if "زوّد" in low or "زود" in low or "ضيف" in low or "add" in low:
            words = _words(text, {"زوّد", "زود", "ضيف", "هدف", "أهداف", "add", "goal", "goals", "عايز", "محتاج"})
            if not words:
                return None, "add goal needs the goal text"
            return ["goal", "add"] + words, "add a goal"
        return ["goal", "list"], "list the goals"
    if "حالة" in low or "status" in low:
        return ["status"], "status"
    if "اسأل" in low or "ask" in low or "ذاكرة" in low:
        words = _words(text, {"اسأل", "عن", "ask", "ذاكرة", "memory", "في", "على"})
        if not words:
            return None, "ask needs words"
        return ["ask"] + words, "search the memory"
    if "دور" in low or "فين" in low or "find" in low or "لاقي" in low:
        words = _words(text, {"دور", "على", "فين", "عن", "find", "لاقي", "search", "for"})
        if not words:
            return None, "find needs a name"
        return ["find"] + words, "find a file by name"
    return None, "no route"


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
    for line in proc.stdout:
        emit(line.rstrip())
    proc.wait(timeout=timeout)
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

    def worker(text):
        args, note = route(text)
        if args is None:
            emit("")
            emit("> " + text)
            if note in ("empty",):
                emit("Type something first.")
            elif note == "report needs a folder":
                emit("Report on which folder? Give me a path, or say: report on Downloads")
            elif note == "add goal needs the goal text":
                emit("Add which goal? e.g. add goal keep the laptop cool")
            elif note == "find needs a name":
                emit("Find what? e.g. find invoice")
            elif note == "ask needs words":
                emit("Ask about what? e.g. ask battery")
            else:
                for line in HELP_LINES:
                    emit(line)
            return
        emit("")
        emit("> " + text + "   (" + note + ")")
        run(args, emit)

    def submit(_event=None):
        text = entry.get().strip()
        entry.delete(0, "end")
        if text:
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
        return 2


def add_subcommands(sub):
    p = sub.add_parser("win", help="افتح نافذة: اكتب الطلب وشوف الشغل بيحصل")
    p.set_defaults(func=cmd_win)
