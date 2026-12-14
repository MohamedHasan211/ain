#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""عين (ain) - الأهداف.

إنت بتكتب أهدافك مرة واحدة، كل هدف وليه أولوية. عين بيمشي عليهم بالترتيب:
بيبص على حاله، بيختار الخطوة اللي تخدم الهدف اللي عليه الدور، بيعملها،
بيسجل ليه اختارها، ويكرر. لما يخلص هدف بيقول، ويروح للي بعده.

مفيش سؤال في كل خطوة، وفيه سقف خطوات بين كل تقرير.
ما بيمسحش، وما بينقلش حاجة بره فولدر سميته، وما بيلمس أي حساب، وما بيصرفش فلوس.
"""

import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime

from ain_core import (
    stored_text,
    open_out,
    fact,
    VERSION,
    HOME,
    human,
    files_word,
    pages_word,
    docs_word,
    elapsed_word,
    dt,
    ago,
    say,
    read_json,
    write_json,
    guard_write,
    out_lang,
    INDEX_PATH,
    norm_ar,
)

GOAL_DIR = os.path.join(HOME, "goal")
GOALS_PATH = os.path.join(GOAL_DIR, "goals.json")
LOG_PATH = os.path.join(GOAL_DIR, "log.jsonl")
MAX_STEPS = 5
MAX_SECONDS = 600

NOTE_GOAL = ("عين بيمشي على أهدافك بالترتيب لما اللوب يشتغل. "
             "ما بيمسحش، وما بينقلش حاجة بره فولدر سميته، وما بيلمس أي حساب، وما بيصرفش فلوس. "
             "توقفه بـ: ain goal stop")

WATCH_WORDS = ("راقب", "مراقبه", "شغلي", "رصد", "اتابع")


# ------------------------------------------------------------------ storage
def goal_dir():
    os.makedirs(GOAL_DIR, exist_ok=True)
    return GOAL_DIR


# F: الهدف الافتراضي بيتكتب بلغة المستخدم وقت الإنشاء، مش عربي وبيترجم في العرض بس.
BUILTIN_GOAL_TEXT = {"ar": "احمي اللابتوب: المساحة والحرارة والبطارية",
                     "en": "protect the laptop: space, heat and battery"}
BUILTIN_GOAL = {"text": BUILTIN_GOAL_TEXT["ar"],
                "priority": 1, "status": "open", "builtin": "health", "steps": 0}


def load_all():
    data = read_json(GOALS_PATH, {}) or {}
    data.setdefault("goals", [])
    data.setdefault("paused", False)
    data.setdefault("next_id", 1)
    if not data["goals"] and not data.get("seeded"):
        goal = dict(BUILTIN_GOAL)
        try:
            goal["text"] = BUILTIN_GOAL_TEXT["en" if out_lang() == "en" else "ar"]
        except Exception:
            pass
        goal["id"] = data["next_id"]
        goal["created"] = time.time()
        goal["created_at"] = dt(time.time())
        data["goals"].append(goal)
        data["next_id"] += 1
        data["seeded"] = True
        save_all(data)
    return data


def save_all(data):
    write_json(GOALS_PATH, data)


def sorted_goals(data):
    return sorted(data["goals"], key=lambda g: (g.get("priority", 5), g.get("id", 0)))


def open_goals(data):
    return [g for g in sorted_goals(data) if g.get("status") == "open"]


def find_goal(data, key):
    key = (key or "").strip()
    if key.isdigit():
        for goal in data["goals"]:
            if goal.get("id") == int(key):
                return goal
    low = norm_ar(key)
    for goal in data["goals"]:
        if low and low in norm_ar(goal.get("text", "")):
            return goal
    return None


def log(record):
    goal_dir()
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


# ------------------------------------------------------------------ state
def _part_index():
    part = {"index_age_hours": None, "index_files": 0}
    index = read_json(INDEX_PATH)
    if index:
        part["index_age_hours"] = (time.time() - index.get("scanned_at", 0)) / 3600.0
        part["index_files"] = index.get("file_count", 0)
    return part


def _part_mem():
    import ain_mem
    part = {"docs": 0, "chars": 0}
    try:
        stats = ain_mem.memory_stats()
        part["docs"] = stats.get("docs", 0)
        part["chars"] = stats.get("chars", 0)
    except Exception:
        pass
    return part


def _part_queue():
    import ain_auto
    part = {"queued": 0, "subject_pending": {}}
    try:
        import ain_learn
        for subject in ain_learn.SUBJECTS:
            pending = ain_auto.pending_for_subject(subject)
            if pending:
                part["subject_pending"][subject] = pending
                part["queued"] += pending
    except Exception:
        pass
    return part


def _part_folders():
    import ain_auto
    part = {"folders": [], "new_files": 0}
    conf = ain_auto.load_conf()
    part["folders"] = conf.get("folders", [])
    try:
        seen = ain_auto.load_seen()
        for folder in part["folders"]:
            if not os.path.isdir(folder):
                continue
            scan = ain_auto.scan_folder(folder)
            old = seen.get(folder, {})
            for path, info in scan["files"].items():
                if path not in old or old[path] != [info["s"], info["m"]]:
                    part["new_files"] += 1
    except Exception:
        pass
    return part


def _part_vectors():
    part = {"vectors": 0, "vec_model": False}
    try:
        import ain_vec
        part["vectors"] = len(ain_vec.load_chunks())
        part["vec_model"] = os.path.isfile(ain_vec.model_path())
    except Exception:
        part["vec_model"] = False
    return part


PARTS = {"index": _part_index, "mem": _part_mem, "queue": _part_queue,
         "folders": _part_folders, "vectors": _part_vectors}

# الخطوة بتغيّر إيه في الحالة. اللي مش مذكور هنا بيتشال من الكاش بعد أي خطوة
# مش معروفة، عشان ما نقراش قيمة قديمة على إنها الحالة دلوقت.
STEP_TOUCHES = {"index": ("index", "folders"), "report": ("folders",),
                "learn": ("queue",), "vec_index": ("vectors",), "health": ()}


def state(cache=None):
    """حالة عين اللي بيختار عليها الخطوة.

    قبل كده كل خطوة كانت بتعيد مسح كل فولدر متسجل وتحميل ملف المتجهات كله،
    فجولة من ٥ خطوات كانت بتعمل ٥ مسحات. دلوقت الـcache بيخلي الجزء الغالي
    يتمرة واحدة، و`invalidate` بتشيل اللي الخطوة اللي فاتت تقدر تغيّره.
    """
    if cache is None:
        cache = {}
    st = {}
    for name, build in PARTS.items():
        if name not in cache:
            cache[name] = build()
        for key, value in cache[name].items():
            if isinstance(value, dict):
                value = dict(value)
            elif isinstance(value, list):
                value = list(value)
            st[key] = value
    st.setdefault("index_files", 0)
    return st


def invalidate(cache, step):
    """بعد خطوة: ارمي من الكاش الحاجات اللي الخطوة دي تقدر تكون غيّرتها."""
    if cache is None:
        return
    for name in STEP_TOUCHES.get(step, tuple(PARTS)):
        cache.pop(name, None)


def goal_kind(goal):
    if goal.get("builtin") == "health":
        return "health"
    low = norm_ar(goal.get("text", ""))
    for word in ("صحة", "لابتوب", "بطاريه", "بطارية", "حراره", "حرارة", "مساحه", "مساحة"):
        if word in low:
            return "health"
    for word in WATCH_WORDS:
        if word in low:
            return "watch"
    return "build"


# ------------------------------------------------------------------ decide
def decide(st, goal):
    """بيرجّع (الخطوة، السبب). السبب بيتكتب في اللوج، عشان تعرف ليه اختار كده."""
    kind = goal_kind(goal)
    if kind == "health":
        import ain_health
        if ain_health.due():
            return ("health", "وقت قياس جديد لصحة الجهاز (آخر قياس بقاله أكتر من نص ساعة)")
        rows = ain_health.history()
        if rows:
            problems = ain_health.judge(rows[-1], rows[-2] if len(rows) > 1 else None)
            if problems:
                return ("health", problems[0]["line"])
        return ("idle_watch", "الجهاز متقاس من قريب ومفيش مشكلة فيه")
    if st.get("index_age_hours") is None:
        return ("index", "مفيش فهرس لسه، وأي حكم على الملفات محتاج فهرس")
    if st.get("new_files"):
        return ("report", "في %s جديد أو اتغير في الفولدرات اللي إنت سميتها" % files_word(st["new_files"]))
    if st.get("index_age_hours", 0) > 24 and kind == "watch":
        return ("index", "آخر فهرسة بقالها %.0f ساعة، والمراقبة محتاجة فهرس جديد" % st["index_age_hours"])
    if st.get("queued") and kind == "build":
        subject = max(st["subject_pending"], key=lambda k: st["subject_pending"][k])
        return ("learn", "في %s في الطابور، وأكترها في %s" % (pages_word(st["queued"]), subject))
    if st.get("docs") and not st.get("vectors") and st.get("vec_model") and kind == "build":
        return ("vec_index", "الذاكرة فيها %s ومفيش متجهات، فالبحث بالمعنى مش شغال" % docs_word(st["docs"]))
    if kind == "watch":
        return ("idle_watch", "الفولدرات مفيش فيها جديد، والمراقبة مكمّلة")
    return ("done", "اللي في الهدف اتعمل: الفهرس جديد، والطابور فاضي، ومفيش ملفات جديدة")


def _step_ar(step):
    return {"index": "أفهرس الملفات", "report": "أعمل تقرير عن الفولدر",
            "learn": "أكمّل التعلّم", "vec_index": "أبني المتجهات",
            "health": "أقيس صحة الجهاز",
            "idle_watch": "أستنى", "done": "خلصت"}.get(step, step)


# ------------------------------------------------------------------ act
def run_cmd(args, timeout=900, deadline=None):
    """بيشغّل أمر عين ويرجّع (الكود، آخر سطر).

    لو فيه deadline للجولة، الأمر بياخد الأقل بين وقته الطبيعي وبين اللي فاضل من السقف،
    عشان خطوة واحدة (مثل vec index بـ1800 ثانية) ما تعدّيش سقف الجولة والسقف مايتحسبش إلا بين الخطوات.
    """
    if deadline is not None:
        timeout = max(1, min(int(timeout), int(deadline - time.time())))
    here = os.path.dirname(os.path.abspath(__file__))
    cmd = [sys.executable, os.path.join(here, "ain.py")] + args
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                              env=dict(os.environ))
    except subprocess.TimeoutExpired:
        return 1, "خد وقت أطول من %d ثانية واتوقف" % timeout
    out = (proc.stdout or "").strip().splitlines()
    tail = [line for line in out if line.strip() and not line.startswith("الأداة دي")][-1:] or [""]
    return proc.returncode, tail[0][:200]


def act(step, st, deadline=None):
    if step == "index":
        code, line = run_cmd(["index"], deadline=deadline)
        return {"did": "ain index", "code": code, "result": line}
    if step == "report":
        folder = st["folders"][0] if st["folders"] else None
        if not folder:
            return {"did": "مفيش فولدر", "code": 0, "result": "مفيش فولدر متسجل"}
        code, line = run_cmd(["do", "report", folder], deadline=deadline)
        try:
            import ain_auto
            ain_auto.watch_once(ain_auto.load_conf(), "goal-report")
        except Exception:
            pass
        return {"did": "ain do report %s" % folder, "code": code, "result": line}
    if step == "learn":
        subject = max(st["subject_pending"], key=lambda k: st["subject_pending"][k])
        code, line = run_cmd(["learn", subject, "--seconds", "90"], timeout=900,
                             deadline=deadline)
        return {"did": "ain learn %s" % subject, "code": code, "result": line}
    if step == "health":
        code, line = run_cmd(["health", "--fix", "--quiet"], timeout=180, deadline=deadline)
        return {"did": "ain health --fix", "code": code,
                "result": line or "مفيش مشكلة دلوقت"}
    if step == "vec_index":
        code, line = run_cmd(["vec", "index"], timeout=1800, deadline=deadline)
        return {"did": "ain vec index", "code": code, "result": line}
    return {"did": None, "code": 0, "result": ""}


# ------------------------------------------------------------------ loop
def cmd_goal_run(args):
    data = load_all()
    if data.get("paused"):
        say("اللوب متوقف (ain goal stop). شغّله تاني بـ: ain goal start")
        return 2
    goals = open_goals(data)
    if not goals:
        say("مفيش أهداف مفتوحة. زوّد هدف: ain goal add \"اتعلم وطوّر نفسك\"")
        return 2
    max_steps = args.steps or MAX_STEPS
    max_seconds = args.seconds or MAX_SECONDS
    started = time.time()
    deadline = started + max_seconds
    cache = {}
    run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    say("عين: بمشي على أهدافك")
    for goal in goals:
        say("  #%d (أولوية %s): %s" % (goal["id"], goal.get("priority", 5), goal["text"]))
    say("  السقف: %s خطوة، أو %s." % (max_steps, elapsed_word(max_seconds)))
    say("")
    log({"kind": "run_start", "run": run_id, "goals": [g["id"] for g in goals],
         "max_steps": max_steps})

    steps_done = 0
    finished = []
    for goal in goals:
        if steps_done >= max_steps or time.time() - started >= max_seconds:
            break
        say("  الهدف #%d: %s" % (goal["id"], goal["text"]))
        while steps_done < max_steps and time.time() - started < max_seconds:
            st = state(cache)
            step, why = decide(st, goal)
            if step in ("done", "idle_watch"):
                if step == "done":
                    goal["status"] = "done"
                    goal["done_at"] = dt(time.time())
                    finished.append(goal)
                    say("    خلصت الهدف ده: %s" % why)
                    log({"kind": "goal_done", "run": run_id, "goal": goal["id"], "why": why})
                else:
                    say("    مفيش خطوة دلوقت: %s" % why)
                    log({"kind": "goal_idle", "run": run_id, "goal": goal["id"], "why": why})
                save_all(data)
                break
            say("    %d) %s — ليه؟ %s" % (steps_done + 1, _step_ar(step), why))
            log({"kind": "step_start", "run": run_id, "goal": goal["id"],
                 "n": steps_done + 1, "why": why, "step": step})
            result = act(step, st, deadline)
            invalidate(cache, step)
            say("       عملت: %s" % result["did"])
            say("       النتيجة: %s" % result["result"])
            log({"kind": "step", "run": run_id, "goal": goal["id"], "n": steps_done + 1,
                 "why": why, "did": result["did"], "code": result["code"],
                 "result": result["result"]})
            goal["steps"] = goal.get("steps", 0) + 1
            goal["last_step"] = dt(time.time())
            goal["last_did"] = result["did"]
            save_all(data)
            steps_done += 1
            if result["code"] != 0:
                say("       (رجع بكود %d، فوقفت هنا بدل ما أكرر اللي فشل)" % result["code"])
                break
        if steps_done >= max_steps or time.time() - started >= max_seconds:
            break

    took = time.time() - started
    still_open = [g for g in open_goals(load_all())]
    summary = ("عين: %d خطوة في %s. خلّصت %d هدف، وفاضل %d مفتوح."
               % (steps_done, elapsed_word(took), len(finished), len(still_open)))
    log({"kind": "run_end", "run": run_id, "steps": steps_done,
         "seconds": round(took, 1), "finished": [g["id"] for g in finished],
         "open": [g["id"] for g in still_open], "summary": summary})
    say("")
    say("  %s" % summary)
    for goal in finished:
        say("    خلص: #%d %s" % (goal["id"], goal["text"]))
    for goal in still_open:
        say("    فاضل: #%d %s (اتعمل عليه %d خطوة)"
            % (goal["id"], goal["text"], goal.get("steps", 0)))
    say("  اللوج: %s" % LOG_PATH)
    say("  شوف الأهداف وآخر ساعة: ain goal list")
    say(NOTE_GOAL)
    return 0


# ------------------------------------------------------------------ commands
def record_goal_priority(goal_id, priority, given):
    """المرصد: أولوية الهدف. لو محمد قالها، مفيش measure (حكمه هو، مش قياس).

    القرار اللي ملوش رقم بيتسجل من غير measure وبان إنه كده، بدل ما نخترع رقم.
    """
    try:
        import ain_obs
        if given:
            return ain_obs.record("goal.priority", "#%d" % goal_id, None,
                                  "his own judgement: he set priority %d" % priority)
        return ain_obs.record("goal.priority", "#%d" % goal_id, None,
                              "no priority given: placed last in the list, number %d is a "
                              "list position, not a measurement" % priority)
    except Exception:
        return None


def cmd_goal_add(args):
    text = " ".join(args.text) if isinstance(args.text, list) else args.text
    if not text.strip():
        say("اكتب الهدف: ain goal add \"اتعلم وطوّر نفسك\"")
        return 2
    data = load_all()
    # الأولوية رقم محمد هو اللي بيحدده، مش رقم بنحسبه. من غير --priority
    # الهدف بيروح آخر القايمة (قاعدة، مش رقم مخترع)، والرقم اللي بيتخزن
    # بيتسجل في المرصد على إنه ترتيب محسوب مش حكم منه.
    given = bool(args.priority)
    goal = {"id": data["next_id"], "text": text.strip(),
            "priority": args.priority if given else (len(data["goals"]) + 1),
            "status": "open", "created": time.time(), "created_at": dt(time.time()),
            "steps": 0}
    data["goals"].append(goal)
    data["next_id"] = data["next_id"] + 1
    data["paused"] = False
    save_all(data)
    log({"kind": "goal_add", "goal": goal["id"], "text": goal["text"],
         "priority": goal["priority"]})
    say("الهدف اتضاف: #%d (أولوية %d) «%s»" % (goal["id"], goal["priority"], goal["text"]))
    if not given:
        say("  مفيش أولوية اتقالت، فحطيته آخر القايمة. الأولوية رقمك إنت،"
            " مش حاجة عين حسبتها: ain goal add \"...\" --priority 1")
    record_goal_priority(goal["id"], goal["priority"], given)
    say("  الترتيب دلوقت: %s" % " ← ".join("#%d" % g["id"] for g in sorted_goals(data)))
    say("  عين هيمشي عليه لوحده. شوفهم: ain goal list   |   وقّفه: ain goal stop")
    say(NOTE_GOAL)
    return 0


def loop_run_in_progress():
    """معرّف الجولة اللي شغالة دلوقت، أو None.

    run_start من غير run_end بعده = فيه جولة شغالة. ده اللي بيخلي "شغال" في
    ain goal list كلمة حقيقية مش تمنّي.
    """
    current = None
    try:
        for row in read_log():
            kind = row.get("kind")
            if kind == "run_start":
                current = row.get("run")
            elif kind == "run_end" and row.get("run") == current:
                current = None
    except Exception:
        return None
    return current


def cmd_goal_list(args):
    data = load_all()
    goals = sorted_goals(data)
    fact("goals", len(goals))
    say("عين: الأهداف")
    if not goals:
        say("  مفيش أهداف. زوّد واحد: ain goal add \"اتعلم وطوّر نفسك\"")
        say(NOTE_GOAL)
        return 0
    # MED-4: "شغال" كانت بتقول إنه بيمشي، ومفيش حاجة بتمشيه: مفيش مجدول بينادي
    # ain goal run. السطر دلوقت بيقول الحقيقة: شغال بس لو فيه جولة مفتوحة في
    # اللوج، ومتوقف لو اتقفل، وغير كده بيقول إنه ما بيمشيش لوحده ويسمّي الأمر.
    open_run = loop_run_in_progress()
    if data.get("paused"):
        say("  اللوب: متوقف (ترجّعه: ain goal start)")
    elif open_run:
        say("  اللوب: شغال دلوقت (جولة %s)" % open_run)
    else:
        say("  اللوب: مش شغال. مفيش حاجة بتمشيه لوحده: ain goal run هو اللي بيمشيه.")
    for goal in goals:
        # الحالة كود متخزن، والعرض من الجدول المشترك في ain_core - كان فيه قاموس
        # تاني هنا، والقواميس المتفرقة هي اللي بتخلي قيمة تتكتب بلغة وتتعرض بلغة.
        state_word = stored_text(goal.get("status"))
        say("")
        say("  #%d  أولوية %s  %s  — %s" % (goal["id"], goal.get("priority", 5), state_word, goal["text"]))
        line = "     اتعمل عليه: %d خطوة" % goal.get("steps", 0)
        if goal.get("last_step"):
            line += "، آخر خطوة: %s (%s)" % (goal.get("last_did") or "؟", goal["last_step"])
        say(line)
        if goal.get("done_at"):
            say("     خلص في: %s" % goal["done_at"])
    cutoff = time.time() - 3600
    steps = [r for r in read_log() if r.get("kind") == "step" and r.get("t", 0) >= cutoff]
    say("")
    if steps:
        say("  آخر ساعة: %d خطوة" % len(steps))
        for row in steps[-6:]:
            say("    %s  (#%s) %s" % (row.get("at"), row.get("goal"), row.get("did") or "؟"))
            say("       ليه: %s" % row.get("why", ""))
    else:
        say("  آخر ساعة: مفيش أي خطوة")
    say("")
    # MED-3: الرقم في السطر ده كان ثابت 2، والأداة نفسها بتطبع أمر بيفشل لما
    # يكون فيه هدف واحد. بنستخدم أول هدف موجود بدل رقم مخترع.
    say("  تشيل هدف: ain goal remove %d   |   توقف اللوب: ain goal stop   |   ترجّعه: ain goal start"
        % goals[0]["id"])
    say(NOTE_GOAL)
    return 0


def cmd_goal_remove(args):
    data = load_all()
    goal = find_goal(data, args.goal)
    if not goal:
        say("مفيش هدف بالاسم أو الرقم ده: %s" % args.goal)
        say("شوف الأهداف: ain goal list")
        return 2
    data["goals"] = [g for g in data["goals"] if g.get("id") != goal["id"]]
    save_all(data)
    log({"kind": "goal_remove", "goal": goal["id"], "text": goal["text"]})
    say("اتشال: #%d «%s»" % (goal["id"], goal["text"]))
    left = sorted_goals(data)
    say("  الفاضل: %s" % ("، ".join("#%d %s" % (g["id"], g["text"]) for g in left) if left else "مفيش"))
    say(NOTE_GOAL)
    return 0


def cmd_goal_stop(args):
    data = load_all()
    data["paused"] = True
    save_all(data)
    log({"kind": "loop_stop"})
    say("اللوب اتوقف. الأهداف زي ما هي، مش اتشالت.")
    say("  ترجّعه: ain goal start   |   تشوفهم: ain goal list")
    say(NOTE_GOAL)
    return 0


def cmd_goal_start(args):
    data = load_all()
    data["paused"] = False
    save_all(data)
    log({"kind": "loop_start"})
    say("اللوب رجع شغال. هيمشي على الأهداف المفتوحة بالترتيب.")
    say(NOTE_GOAL)
    return 0


def add_subcommands(sub):
    p = sub.add_parser("goal", help="أهدافك بالترتيب، وهو بيمشي عليها لوحده")
    dsub = p.add_subparsers(dest="action")

    q = dsub.add_parser("add", help="زوّد هدف (وبأولوية لو عايز)")
    q.add_argument("text", nargs="+")
    q.add_argument("--priority", type=int, default=0, help="١ = الأول")
    q.set_defaults(func=cmd_goal_add)

    q = dsub.add_parser("list", help="الأهداف، واتعمل على كل واحد إيه، وآخر ساعة")
    q.set_defaults(func=cmd_goal_list)

    q = dsub.add_parser("remove", help="شيل هدف بالرقم أو بكلمة منه")
    q.add_argument("goal")
    q.set_defaults(func=cmd_goal_remove)

    q = dsub.add_parser("run", help="جولة واحدة ناحية الأهداف (محدودة)")
    q.add_argument("--steps", type=int, default=0)
    q.add_argument("--seconds", type=int, default=0)
    q.set_defaults(func=cmd_goal_run)

    q = dsub.add_parser("stop", help="يوقف اللوب")
    q.set_defaults(func=cmd_goal_stop)

    q = dsub.add_parser("start", help="يرجّع اللوب شغال")
    q.set_defaults(func=cmd_goal_start)


def main(argv=None):
    from ain_core import setup_stdout
    setup_stdout()
    import argparse
    p = argparse.ArgumentParser(prog="ain goal")
    sub = p.add_subparsers(dest="cmd")
    add_subcommands(sub)
    args = p.parse_args(argv)
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
