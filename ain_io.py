#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""عين: إخراج يتحمّل الكونسول اللي هو فيه.

المشكلة: الكونسول القديم في ويندوز (conhost مع PowerShell 5.1) مش بيعمل bidi،
فالعربي بيطلع حروفه وكلماته معكوسة. الحل هنا مش إننا نطلب من المستخدم يغيّر
الطرفية بتاعته، ولا إننا نطبع عربي مكسّر:

  - لو الكونسول بيعرض العربي صح: بنطبع عربي زي ما هو.
  - لو لأ: بنكتب الكلام كله في ملف UTF-8 (بـBOM عشان Notepad يقراه صح)،
    وبنطبع سطور إنجليزي قصيرة بالأرقام والمسار.
  - `--lang ar` بيجبر العربي، و`--lang en` بيجبر الوضع الإنجليزي،
    والافتراضي (auto) إنجليزي دايمًا: مش بيسأل الكونسول، لأن ده طلب محمد.
"""

import os
import sys
from datetime import datetime

from ain_core import HOME, say, out_lines, out_mode, out_cmd, guard_write, open_out

LONG_LINES = 30          # أكتر من كده مينفعش يتصب في كونسول
GOOD_TERMINALS = ("WT_SESSION", "TERM_PROGRAM", "ALACRITTY_WINDOW_ID",
                  "KITTY_WINDOW_ID", "WEZTERM_EXECUTABLE", "ConEmuANSI")


def console_can_show_arabic():
    """(بيعرض عربي صح؟, السبب). بيقرا البيئة، مش بيسأل المستخدم يغيّر حاجة."""
    forced = os.environ.get("AIN_BIDI")
    if forced in ("0", "1"):
        return forced == "1", "AIN_BIDI=%s" % forced
    if not sys.stdout.isatty():
        # ملف أو أنبوبة: النص UTF-8 بيتقرا صح في أي محرر أو أي أداة تانية
        return True, "الإخراج مش شاشة (ملف أو أنبوبة)"
    if os.name != "nt":
        return True, "مش ويندوز"
    for name in GOOD_TERMINALS:
        value = os.environ.get(name)
        if not value:
            continue
        if name == "TERM_PROGRAM" and value.lower() in ("apple_terminal",):
            continue
        if name == "TERM_PROGRAM" and value.lower() == "vscode":
            return True, "طرفية VS Code"
        return True, "طرفية حديثة: %s" % name
    if os.environ.get("POWERSHELL_DISTRIBUTION_CHANNEL"):
        # PowerShell 7+ بيعمل bidi في الكونسول الجديد
        return True, "PowerShell 7"
    return False, "conhost القديم (PowerShell 5.1) مش بيعمل bidi"


def decide_lang(forced):
    """'ar' أو 'en'. الإنجليزي هو الافتراضي، والعربي بـ--lang ar بس.

    وضع auto مش بيسأل الكونسول: بيرجّع إنجليزي دايمًا، لأن ده طلب محمد
    (الإخراج إنجليزي إلا لما يطلب عربي). console_can_show_arabic بتستخدم في
    ain status/doctor عشان تقول الكونسول بيعرض عربي ولا لأ، ومش بتغيّر اللغة.
    لو محمد طلب عربي يوم، ده بيتغيّر هنا وفي مكان واحد.
    """
    if forced in ("ar", "en"):
        return forced
    return "en"


def out_dir():
    path = os.path.join(HOME, "out")
    try:
        os.makedirs(path, exist_ok=True)
    except Exception:
        pass
    return path


def write_lines(cmd, lines):
    """بيكتب الكلام في ملف UTF-8 بـBOM، وبيرجع المسار."""
    # الثواني لوحدها كانت بتخلي أمرين في نفس الثانية يدوسوا على ملف بعض.
    path = os.path.join(out_dir(), "%s-%s-%d.txt" % (
        (cmd or "ain").replace(" ", "_"), datetime.now().strftime("%Y%m%d-%H%M%S"),
        os.getpid()))
    guard_write(path)
    with open_out(path, "w", encoding="utf-8-sig", newline="\r\n") as fh:
        fh.write("\n".join(lines) + "\n")
    return path


def flush(cmd, code, facts=None, save=False, can_arabic=None):
    """آخر الأمر: يقرر يطبع ولا يكتب ملف، ويطبع السطور الإنجليزية."""
    lines = out_lines()
    long_output = len(lines) > LONG_LINES
    if out_mode() == "console" and not save and not long_output:
        # في وضع الكونسول: التقصير ماكانش بيشتغل خالص، فأمر طويل كان بيغرق الشاشة.
        return None
    path = write_lines(cmd, lines) if (lines and (out_mode() != "console" or save or long_output)) else None
    try:
        from ain_core import out_misses
        misses = out_misses().get("count", 0)
    except Exception:
        misses = 0
    from ain_core import out_soft
    if code and not out_soft():
        print("FAILED: ain %s exited %s" % (cmd or "", code))
    # LOW-4: كود 2 بيطلع كمان لما الأمر بيقف على حالة عادية، و"FAILED" في الحالة
    # دي بتعلّم المستخدم إن الكلمة دي مش دقيقة. بقى فيه soft_exit() للأوامر دي.
    # السطر ده إنجليزي في الوضعين بشكل مقصود، مش سطر مااتسابش: هو السطر الوحيد
    # اللي بيتقرا بالبرامج (اسم الأمر، كود الخروج، عدد السطور، المسار)، ومفيهوش
    # كلام حر. ترجمته هتكسر أي بارسر بيقراه. اللي بيتكلم لغة الوضع هي سطور
    # الخلاصة اللي تحته.
    head = "ain %s: exit %s, %s" % (cmd or "", code,
                                    "1 line" if len(lines) == 1 else "%d lines" % len(lines))
    if misses:
        head += ", %s" % ("1 line not yet in English" if misses == 1
                          else "%d lines not yet in English" % misses)
    if path:
        head += " -> %s" % path
    print(head)
    for key, value in (facts or []):
        print("  %s=%s" % (key, value))
    if path and long_output:
        # قبل كده الأمر الطويل كان بيطلع سطر واحد بس على الشاشة، وماكانش بيقول
        # إن في كلام كتير مش معروض. دلوقتي بيقول.
        print("  (%d lines in total: all of them are in that file)" % len(lines))
    elif path:
        # الملف ده هو السجل العربي زي ما هو (say بيسجّل السطر العربي، والشاشة
        # بتاخد الترجمة)، فالجملة بتوصفه صح في الوضعين. الاختبار بيسأل الملف
        # نفسه بدل ما يثق في الوصف.
        print("  (full Arabic text is in that file; open it in Notepad or VS Code)")
    sys.stdout.flush()
    return path


def extract_flags(argv):
    """يسحب --lang و--save من أي مكان في الأمر، ويرجع (الباقي, اللغة, الحفظ)."""
    rest = []
    lang = "auto"
    save = False
    i = 0
    while i < len(argv):
        item = argv[i]
        if item == "--lang" and i + 1 < len(argv):
            lang = argv[i + 1]
            i += 2
            continue
        if item.startswith("--lang="):
            lang = item.split("=", 1)[1]
            i += 1
            continue
        if item == "--save":
            save = True
            i += 1
            continue
        rest.append(item)
        i += 1
    if lang not in ("ar", "en", "auto"):
        lang = "auto"
    return rest, lang, save


def add_global_args(parser):
    parser.add_argument("--lang", choices=("ar", "en", "auto"), default="auto",
                        help="لغة الإخراج: ar عربي، en سطور إنجليزي بالأرقام، auto زي الافتراضي (إنجليزي)")
    parser.add_argument("--save", action="store_true",
                        help="اكتب مخرجات الأمر في ملف واطبع مساره")
