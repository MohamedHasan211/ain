#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""عين (ain) - طبقة الحس على اللابتوب.

بتقرا بس. ما بتمسحش، وما بتنقلش، وما بتعدلش أي ملف بره فولدر بياناتها.
"""

import json
import os
import subprocess
import stat
import sys
import time
from datetime import datetime

VERSION = "1.9.1"


def _safe_stdout():
    """شاشة ويندوز بكود بيدج مش UTF-8 (cp1252) بترمي UnicodeEncodeError على العربي.

    ده كان بيوقّع الأداة نفسها وهي بتطبع رسالة عربي. بنحوّل الإخراج لـUTF-8
    بدل ما نقع، وبنستبدل اللي مايتطبعش بدل ما نرمي استثناء.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


_safe_stdout()


def _write(text):
    """طبع آمن: لو الترميز مايقبلش الحرف، بنستبدله بدل ما الأداة تقع."""
    try:
        sys.stdout.write(text + "\n")
    except UnicodeEncodeError:
        enc = getattr(sys.stdout, "encoding", None) or "ascii"
        sys.stdout.write((text + "\n").encode(enc, "replace").decode(enc, "replace"))
    try:
        sys.stdout.flush()
    except Exception:
        pass

HOME = os.environ.get("AIN_HOME") or os.path.join(os.path.expanduser("~"), ".ain")
CONFIG_PATH = os.path.join(HOME, "config.json")
INDEX_PATH = os.path.join(HOME, "index.json")
PREV_PATH = os.path.join(HOME, "index.prev.json")
HASHES_PATH = os.path.join(HOME, "hashes.json")

SKIP_DIR_NAMES = {
    "windows", "program files", "program files (x86)", "programdata", "appdata",
    "node_modules", "$recycle.bin", "system volume information", "windows.old",
    "recovery", "perflogs", "__pycache__", "site-packages", ".git",
}
SKIP_DIR_SUFFIXES = ("~",)
HASH_DEFAULT_MB = 8
# الجملة دي بتتطبع تحت أوامر بتقرا بس، فبتتكلم عن الأمر نفسه. قبل كده كانت
# بتقول "الأداة دي بتقرا بس"، وده بقى غلط: فيه `ain do delete`.
READONLY_NOTE = "الأمر ده بيقرا بس: ما بيمسحش وما بينقلش وما بيعدّلش أي ملف بره فولدر بياناتها."


import re
# ---------------------------------------------------------------- output helpers
def setup_stdout():
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
            ctypes.windll.kernel32.SetConsoleCP(65001)
        except Exception:
            pass
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def human(n):
    if n is None:
        return "؟"
    units = ["بايت", "كيلو", "ميجا", "جيجا", "تيرا"]
    v = float(n)
    i = 0
    while v >= 1024 and i < len(units) - 1:
        v /= 1024.0
        i += 1
    if i == 0:
        return "%d %s" % (int(v), units[i])
    return "%.1f %s" % (v, units[i])


def human_count(n, singular, plural, dual=None):
    if n == 1:
        return "ملف واحد" if singular == "ملف" else singular
    if n == 2 and dual:
        return dual
    if n <= 10:
        return "%d %s" % (n, plural)
    return "%d %s" % (n, plural)


def clip_text(text, limit):
    """قص النص للعرض، ومعاه علم إنه اتقص: عشان مايتقصش في السكوت.

    بيرجع (النص اللي يتعرض، اتقص؟).
    """
    text = "" if text is None else str(text)
    if limit is None or len(text) <= limit:
        return text, False
    return text[:limit], True


# ------------------------------------------------------------------ stored codes
# اللي بيتكتب في الملفات (لوجات، حالة، محاولات) ما يتكتبش كجملة عربية: بيتكتب كود
# ثابت زي "system_folder"، والعرض هو اللي بيترجمه. السبب: الجملة اللي في الملف
# بتتكتب بلغة واحدة وبعد كده تتعرض غلط في اللغة التانية، والملفات دي بتعيش.
#
# الجدول ده للكلام المغلق بس - سبب، حالة، نوع، طريقة - اللي ليه قايمة قيم معروفة.
# كلام محمد نفسه (اسم هدف، مسار، سؤال، نص) ما يدخلش هنا أبدًا: بيتعرض زي ما هو.
#
# STORED_TEXT: الكود -> (العربي اللي بيتعرض، الإنجليزي اللي بيتعرض)
STORED_TEXT = {
    # حالة هدف
    "open": ("مفتوح", "open"),
    "done": ("خلص", "done"),
    "stopped": ("موقوف", "stopped"),
    # أسباب ain do delete / undo
    "not_found": ("مش موجود", "not found"),
    "system_folder": ("فولدر نظام", "a system folder"),
    "program_folder": ("فولدر البرنامج", "the program's own folder"),
    "whole_drive": ("درايف كامل", "a whole drive"),
    "ain_data_folder": ("فولدر بيانات عين", "ain's data folder"),
    # كتابة في نافذة (F57)
    "no_focus": ("النافذة اللي في المقدمة مش هي اللي اتسجلت", "the window in front was not the one logged"),
    "focus_changed": ("التركيز اتحرك في نص الكتابة", "the focus moved mid-typing"),
    "uia_failed_keyboard_failed": ("UI Automation فشل، والكيبورد فشل", "UI Automation failed and so did the keyboard"),
    "sent_by_keyboard": ("اتبعت بالكيبورد، ومش متأكد إنه دخل", "sent by keyboard, not verified"),
    # ain mem crawl.log
    "time": ("خلص الوقت", "out of time"),
    "refused": ("الموقع رفض", "the site refused"),
    # طريقة الكتابة (ain do write): الطريقة اللي النص دخل بيها
    "uia_value": ("UI Automation (ValuePattern)", "UI Automation (ValuePattern)"),
    "keyboard": ("كيبورد (SendInput)", "keyboard (SendInput)"),
    "none": ("ولا واحد", "neither"),
    # تفاصيل الكتابة: اللي حصل فعلًا، مش اللي كان المفروض يحصل
    "value_ok": ("قريت النص تاني زي ما كتبته", "read back as written"),
    "no_text": ("النص وصل فاضي", "the text arrived empty"),
    "no_value_pattern": ("الخانة مش بتقبل كتابة بالطريقة دي", "the field does not take text that way"),
    "value_mismatch": ("اللي في الخانة مش اللي بعته", "what is in the field is not what I sent"),
}

# STORED_LEGACY: القيمة العربية القديمة اللي ممكن تكون متخزنة في ملف -> الكود.
# ملفات موجودة بالفعل ما بتتعدلش؛ بنقراها ونعرضها صح.
STORED_LEGACY = {
    "مش موجود": "not_found",
    "فولدر نظام": "system_folder",
    "فولدر البرنامج": "program_folder",
    "درايف كامل": "whole_drive",
    "فولدر بيانات عين": "ain_data_folder",
    "مفتوح": "open",
    "خلص": "done",
    "موقوف": "stopped",
    # لوجات ain do write القديمة: الطريقة كانت بتتكتب عربي أو نص إنجليزي
    "UI Automation (ValuePattern)": "uia_value",
    "كيبورد (SendInput)": "keyboard",
    "ولا واحد": "none",
    "اتأكدت إني قريت النص تاني زي ما كتبته": "value_ok",
    "sent by keyboard, not verified": "sent_by_keyboard",
    # ردود سكربت الكتابة زي ما كانت بتتكتب في اللوج
    "no-text": "no_text",
    "nofocus": "no_focus",
}

# قيم فيها رقم جوه الجملة: بنطابق أول الكلام، والرقم بيفضل زي ما هو في العرض.
STORED_LEGACY_PREFIX = (
    ("focus_changed after ", "focus_changed"),
    ("value_mismatch:", "value_mismatch"),
    ("value-mismatch:", "value_mismatch"),
    ("no_value_pattern:", "no_value_pattern"),
    ("no-value-pattern:", "no_value_pattern"),
)


def stored_text(value, lang=None):
    """بيعرض قيمة متخزنة: كود جديد، أو قيمة عربية قديمة، أو أي حاجة تانية زي ما هي.

    القيمة اللي مش في الجدول بتتعرض زي ما هي - ما بتتحولش لكلمة عامة ولا لنص فاضي.
    """
    if not isinstance(value, str) or not value:
        return value
    if value in STORED_TEXT:
        ar, en = STORED_TEXT[value]
        return en if (lang or _OUT.get("lang")) == "en" else ar
    code = STORED_LEGACY.get(value)
    if code:
        return stored_text(code, lang)
    for prefix, code in STORED_LEGACY_PREFIX:
        if value.startswith(prefix):
            rest = value[len(prefix):]
            return stored_text(code, lang) + (" " + rest if rest else "")
    return value


def files_word(n):
    if n == 1:
        return "ملف واحد"
    if n == 2:
        return "ملفين"
    if n <= 10:
        return "%d ملفات" % n
    return "%d ملف" % n


def dirs_word(n):
    if n == 1:
        return "فولدر واحد"
    if n == 2:
        return "فولدرين"
    if n <= 10:
        return "%d فولدرات" % n
    return "%d فولدر" % n


def zero_ok(n):
    return "ولا ملف" if n == 0 else files_word(n)


def groups_word(n):
    if n == 1:
        return "مجموعة واحدة"
    if n == 2:
        return "مجموعتين"
    if n <= 10:
        return "%d مجموعات" % n
    return "%d مجموعة" % n


def chars_word(n):
    if n < 1024:
        return "%d حرف" % n
    return human(n) + " حرف"


def pages_word(n):
    if n == 1:
        return "صفحة واحدة"
    if n == 2:
        return "صفحتين"
    if n <= 10:
        return "%d صفحات" % n
    return "%d صفحة" % n


def docs_word(n):
    if n == 1:
        return "مستند واحد"
    if n == 2:
        return "مستندين"
    if n <= 10:
        return "%d مستندات" % n
    return "%d مستند" % n


def banned_word(n):
    if n == 1:
        return "صفحة واحدة ممنوعة"
    if n == 2:
        return "صفحتين ممنوعتين"
    if n <= 10:
        return "%d صفحات ممنوعة" % n
    return "%d صفحة ممنوعة" % n


def failed_word(n):
    if n == 1:
        return "صفحة واحدة فشلت"
    if n == 2:
        return "صفحتين فشلتا"
    if n <= 10:
        return "%d صفحات فشلت" % n
    return "%d صفحة فشلت" % n


def secs_word(value):
    if value >= 1:
        return "%.1f ثانية" % value
    return "%d مللي ثانية" % int(round(value * 1000))


def dt(ts):
    try:
        return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return "؟"


def ago(ts):
    delta = time.time() - ts
    if delta < 90:
        return "من أقل من دقيقة"
    minutes = delta / 60.0
    if minutes < 60:
        return "من %d دقيقة" % int(minutes)
    hours = minutes / 60.0
    if hours < 24:
        return "من %d ساعة" % int(hours)
    days = int(hours / 24)
    if days == 1:
        return "من يوم"
    return "من %d أيام" % days


def elapsed_word(seconds):
    # "0.0 ثانية" على شغل واخد 0.05 ثانية بيقرا كإن مفيش حاجة حصلت، و"20 دقيقة
    # و0 ثانية" بيقرا كأنه آلة. الاتنين بيتقالوا بأرقام حقيقية.
    if seconds < 0.1:
        return "أقل من 0.1 ثانية"
    if seconds < 60:
        return "%.1f ثانية" % seconds
    minutes = int(seconds // 60)
    rest = int(seconds % 60)
    if rest == 0:
        return "%d دقيقة" % minutes
    return "%d دقيقة و%d ثانية" % (minutes, rest)


# ---------------------------------------------------------------- output mode
# العربية بتتقرا غلط في الكونسول القديم بتاع ويندوز (conhost + PowerShell 5.1)
# لأنه مش بيعمل bidi: الحروف والكلمات بتطلع معكوسة. فالأداة بتختار:
#   console: تطبع عربي زي ما هو (لما الكونسول بيعرف يعرضه، أو لو انت طلبت)
#   buffer:  ما تطبعش عربي مكسّر خالص — تجمّع الكلام وتكتبه في ملف UTF-8،
#            وتطبع سطور إنجليزي قصيرة بالأرقام والمسار.
_OUT = {"mode": "console", "lang": "ar", "lines": [], "facts": [], "cmd": "",
        "keep": False, "soft": False}


def soft_exit():
    """الأمر وقف على حالة عادية (مفيش فهرسة قديمة، الوكر مش متسطّب، مفيش نافذة).

    كود الخروج 2 بيفضل 2، بس "FAILED" على الشاشة بتوهم المستخدم إن حاجة كسرت.
    الأمر اللي حالته عادية بينادي الدالة دي قبل ما يرجّع.
    """
    _OUT["soft"] = True


def out_soft():
    return bool(_OUT["soft"])


def out_config(mode="console", lang="ar", cmd=""):
    _OUT["mode"] = mode
    _OUT["lang"] = lang
    _OUT["cmd"] = cmd
    _OUT["lines"] = []
    _OUT["facts"] = []


def out_mode():
    return _OUT["mode"]


def out_lang():
    return _OUT["lang"]


def out_lines():
    return list(_OUT["lines"])


def out_cmd():
    return _OUT["cmd"]


def out_facts():
    return list(_OUT["facts"])


_EN_UNITS = {"بايت": "B", "كيلو": "KB", "ميجا": "MB", "جيجا": "GB", "تيرا": "TB",
             "صفحة": "pages", "صفحات": "pages", "ملف": "files", "ملفات": "files",
             "مستند": "docs", "مستندات": "docs", "ثانية": "s", "دقيقة": "min"}


def _en_value(value):
    out = str(value)
    for ar, en in _EN_UNITS.items():
        out = out.replace(ar, en)
    return " ".join(out.split())


def fact(key, value):
    """حقيقة بالأرقام تطلع في الوضع الإنجليزي عشان تفضل مفهومة."""
    text = str(value)
    if _OUT.get("lang") == "en":
        text = _en_value(text)
    _OUT["facts"].append((str(key), text))


_MISSES = {"count": 0, "samples": []}



def console_codepage():
    """كود بيج الكونسول. 65001 معناه UTF-8، والكونسول القديم بيبقى 850 أو 1252.

    AIN_CONSOLE_CODEPAGE بيخلّي الفحص ممكن من غير ويندوز.
    """
    forced = (os.environ.get("AIN_CONSOLE_CODEPAGE") or "").strip()
    if forced.isdigit():
        return int(forced)
    if os.name != "nt":
        return 65001
    try:
        import ctypes
        return int(ctypes.windll.kernel32.GetConsoleOutputCP() or 0)
    except Exception:
        return 0


def can_print(text):
    """الكونسول ده يقدر يطبع النص ده؟

    على كونسول كود بيج 850 أو 1252 العربي بيطلع "?????"، وده أسوأ من إننا نقول
    الحقيقة بالإنجليزي أو مانطبعش السطر خالص.
    """
    if not text:
        return True
    code = console_codepage()
    enc = "utf-8" if code in (65001, 0) else "cp%d" % code
    try:
        text.encode(enc)
        return True
    except (UnicodeEncodeError, LookupError):
        return False

def say(line=""):
    if _OUT["mode"] != "console" and _OUT["lang"] == "en" and "\n" in line:
        # سطر كبير فيه أسطر كتير: بيترجم سطر سطر، والسطر الكبير مايتسجلش كمان.
        for part in line.split("\n"):
            say(part)
        return
    _OUT["lines"].append(line)
    if _OUT["mode"] != "console":
        if _OUT["lang"] == "en" and "\n" in line:
            # تقرير أو لوج بيتبعت كسطر واحد فيه أسطر كتير: نترجمه سطر سطر
            for part in line.split("\n"):
                say(part)
            return
        if _OUT["lang"] == "en" and line.strip():
            try:
                import ain_msg_en
                english = ain_msg_en.translate(line)
            except Exception:
                english = None
            if english is None:
                # مفيش ترجمة: السطر بيتطبع زي ما هو مع علامة، مش بيختفي.
                _MISSES["count"] += 1
                if len(_MISSES["samples"]) < 5:
                    _MISSES["samples"].append(line.strip()[:60])
                if can_print(line):
                    _write("[ar] " + line)
                elif _OUT["mode"] != "console":
                    _write("[ar] (this line is in Arabic and this console cannot show it; "
                           "it is in the saved output file)")
                else:
                    _write("[ar] (this line is in Arabic and this console cannot show it)")
                return
            _write(english)
            return
        return
    _write(line)


def say_data(text):
    """سطر من كلام محمد نفسه (نص مستنده، كلمة بحثه): بيتسجل وبيطلع زي ما هو.

    العربي هنا مش ترجمة ناقصة - ده نصه هو. علامة [ar] عليه بتقرا كأن الأداة
    بتشتكي من كتابته، وحسابه في "لسه مش إنجليزي" بيخلي الخلاصة تقول رقم غلط.
    """
    _OUT["lines"].append(text)
    if _OUT["mode"] != "console" and _OUT["lang"] != "en":
        return
    _write(text)


def say2(ar, en):
    """سطر بلغتين: العربي بيتسجل في الملف، والإنجليزي بيطلع على الشاشة في وضع en.

    بتستعملها لما الكلام يكون سبب فشل — الفشل لازم يتقري على الشاشة، مش في ملف.
    """
    _OUT["lines"].append(ar)
    if _OUT["mode"] == "console":
        # كونسول مايقدرش يطبع العربي: الإنجليزي، مش علامات استفهام.
        print(ar if can_print(ar) else en)
        sys.stdout.flush()
        return
    if _OUT["lang"] == "en":
        try:
            import ain_msg_en
            en = ain_msg_en.normalize(en)
        except Exception:
            pass
        print(en)
    else:
        print(ar)
    sys.stdout.flush()


def out_misses():
    return dict(_MISSES)


def ensure_parent(path):
    """يعمل فولدر الملف لو مش موجود. أي كتابة في الأداة لازم تعدي من هنا."""
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        try:
            os.makedirs(parent, exist_ok=True)
        except FileExistsError:
            pass
    return parent


def open_out(path, mode="w", encoding="utf-8", newline=None):
    """يفتح ملف للكتابة ويعمل الفولدر بتاعه الأول.

    الحماية مش هنا: اللي عايز يمنع الكتابة بره فولدر البيانات بينده guard_write
    بنفسه. الوصف القديم كان بيقول إنها بتحمي، وهي ما كانتش بتحمي.
    """
    ensure_parent(path)
    binary = "b" in mode
    if binary:
        return open(path, mode)
    return open(path, mode, encoding=encoding, newline=newline)


def guard_write(path):
    """كل كتابة لازم تكون جوه فولدر بيانات الأداة، أو جوه فولدر إنت اختارته بنفسك."""
    root = os.path.abspath(HOME)
    target = os.path.abspath(path)
    allowed = [root]
    try:
        cfg = read_json(os.path.join(HOME, "config.json"), {}) or {}
        for value in (cfg.get("paths") or {}).values():
            if value:
                allowed.append(os.path.abspath(os.path.expanduser(value)))
    except Exception:
        pass
    for base in allowed:
        try:
            if os.path.commonpath([base, target]) == base:
                return
        except ValueError:
            continue
    raise RuntimeError("محاولة كتابة بره فولدر البيانات اترفضت: %s" % target)


def write_json(path, data):
    guard_write(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    # اسم مؤقت فريد: الثابت كان بيخلي كاتبين في نفس اللحظة يدوسوا على بعض.
    tmp = "%s.%d.%d.tmp" % (path, os.getpid(), int(time.time() * 1000))
    ensure_parent(tmp)
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except Exception:
        return default


# ---------------------------------------------------------------- scanning
HIDDEN_ATTR = 0x2


def open_folder(folder):
    """Open a folder in whatever this machine opens folders with.

    Returns (ok, what opened it, why not). Starting an opener is not the same as
    a folder appearing, so where the opener reports back, its answer decides.
    """
    opener = ""
    try:
        if hasattr(os, "startfile"):
            opener = "the system's own folder window"
            os.startfile(folder)
            return True, opener, ""
        opener = "open" if sys.platform == "darwin" else "xdg-open"
        try:
            res = subprocess.run([opener, folder], capture_output=True, timeout=25,
                                 text=True, encoding="utf-8", errors="replace")
        except subprocess.TimeoutExpired:
            return True, opener, ""
        if res.returncode != 0:
            said = [l.strip() for l in ((res.stderr or "") + (res.stdout or "")).split("\n") if l.strip()]
            return False, opener, "the folder was not opened: %s said %s" % (opener, (said[-1] if said else "nothing")[:200])
        return True, opener, ""
    except FileNotFoundError:
        return False, opener, "this machine has no program that opens a folder (%s is not here)" % (opener or "the opener")
    except Exception as exc:
        return False, opener, "the folder could not be opened: %s" % (exc,)


def has_hidden_attr(st):
    return bool(getattr(st, "st_file_attributes", 0) & HIDDEN_ATTR)


def skip_dir_reason(name):
    low = name.lower()
    if low in SKIP_DIR_NAMES:
        return "فولدر مستثنى بالاسم (%s)" % name
    if low.startswith("."):
        return "فولدر مخفي (%s)" % name
    for suf in SKIP_DIR_SUFFIXES:
        if low.endswith(suf):
            return "نسخة مؤقتة (%s)" % name
    return None




def norm_ar(text):
    """تطبيع خفيف للعربي والإنجليزي عشان البحث يلاقي الكلمة مهما اتكتبت."""
    if not text:
        return ""
    text = text.casefold()
    text = re.sub(r"[\u064B-\u0652\u0670\u0640]", "", text)
    text = text.replace("\u0623", "\u0627").replace("\u0625", "\u0627").replace("\u0622", "\u0627")
    text = text.replace("\u0649", "\u064A").replace("\u0629", "\u0647")
    for src, dst in zip("\u0660\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668\u0669", "0123456789"):
        text = text.replace(src, dst)
    for src, dst in zip("\u06F0\u06F1\u06F2\u06F3\u06F4\u06F5\u06F6\u06F7\u06F8\u06F9", "0123456789"):
        text = text.replace(src, dst)
    # النقطة العشرية بتتحفظ: "3.5" كانت بتبقى "3 5"
    text = re.sub(r"(?<=\d)\.(?=\d)", "\x01", text)
    text = re.sub(r"[\u061F\u060C\u061B.,;:!?\"'\(\)\[\]\{\}<>\-_/\\|]+", " ", text)
    text = text.replace("\x01", ".")
    return re.sub(r"\s+", " ", text).strip()
