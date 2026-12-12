#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""English text for command output.

`say()` calls this when the output language is English. Rules are ordered and
the first match wins. A line with no rule is not printed to the console (the
console cannot show Arabic); it stays in the output file and is counted, so the
report always says how much is still untranslated instead of pretending.
"""

import re

RULES = [
    # --- the shared footer
    (r"^الأداة دي بتقرا بس:.*$",
     "This tool only reads: it does not delete, move or change any file outside its own data folder."),
    (r"^عين بيقيس حاجة الجهاز وبيتصرف في اللي هو عمله بس:.*$",
     "ain measures the machine and only acts on what it created itself: it does not delete your files, "
     "does not close a program that is not its own, and does not touch any account."),
    (r"^عين بيمشي لوحده على أهدافك بالترتيب.*$",
     "ain works through your goals in order on its own. It does not delete, does not move anything "
     "outside a folder you named, does not touch accounts, does not spend money. Stop it with: ain goal stop"),

    # --- health
    (r"^عين: صحة الجهاز$", "ain: machine health"),
    (r"^  (.+) فاضي (.+)، المعالج (.+)$", r"  \1 free \2, CPU \3"),
    (r"^  (.+) فاضي (.+) من (.+) \((.+)\)$", r"  \1 free \2 of \3 (\4)"),
    (r"^  حرارة المعالج: الحرارة مش متاحة على النظام ده$",
     "  CPU temperature: not available on this system"),
    (r"^  حرارة المعالج: (.+)°، ودي عالية$", r"  CPU temperature: \1° - that is high"),
    (r"^  حرارة المعالج: (.+)$", r"  CPU temperature: \1"),
    (r"^  البطارية: مش موجودة أو الويندوز مش بيقولها \(جهاز مكتبي غالبًا\)$",
     "  battery: not present, or Windows does not report it (likely a desktop)"),
    (r"^  البطارية: (.+)% ومش على الكهربا$", r"  battery: \1% and not on power"),
    (r"^  البطارية: (.+)$", r"  battery: \1"),
    (r"^  اللي عين نفسه واخده من القرص: (.+)$", r"  what ain itself uses on disk: \1"),
    (r"^  آخر قياس: (.+) \(من (.+)\)$", r"  last measurement: \1 (\2 ago)"),
    (r"^    (.+): زاد (.+)$", r"    \1: grew \2"),
    (r"^    (.+): قل (.+)$", r"    \1: shrank \2"),
    (r"^    (.+): زي ما هو$", r"    \1: unchanged"),
    (r"^  مفيش مشكلة دلوقت\.$", "  No problem right now."),
    (r"^  ([0-9]+) مشكلة:", r"  \1 problems:"),

    # --- do report
    (r"^تقرير عن فولدر: (.+)$", r"Report on folder: \1"),
    (r"^اتكتب: (.+)$", r"Written: \1"),
    (r"^الحجم: (.+) في (.+)\.$", r"Size: \1 in \2."),
    (r"^بيتكوّن من إيه:$", "What it is made of:"),
    (r"^  (.+): ([0-9]+) ملفات، (.+) \(([0-9]+)%\)$", r"  \1: \2 files, \3 (\4%)"),
    (r"^  (.+): ملف واحد، (.+) \(([0-9]+)%\)$", r"  \1: one file, \2 (\3%)"),
    (r"^أكبر ([0-9]+) حاجات:$", r"Biggest \1 items:"),
    (r"^  (.+)  (.+)$", r"  \1  \2"),
    (r"^متكرر: مفيش ملفين متطابقين بالبصمة في الفولدر ده\.$",
     "Duplicates: no two files in this folder have the same fingerprint."),
    (r"^متكرر: (.+)$", r"Duplicates: \1"),
    (r"^اتغير من أسبوع: ([0-9]+) ملفات، إجمالي (.+)\.$",
     r"Changed in the last week: \1 files, \2 in total."),
    (r"^  من أقل من دقيقة — (.+) \((.+)\)$", r"  under a minute ago - \1 (\2)"),
    (r"^  من (.+) — (.+) \((.+)\)$", r"  \1 ago - \2 (\3)"),
    (r"^سايب في وش الفولدر: ([0-9]+) ملفات، إجمالي (.+)\.$",
     r"Loose in the folder: \1 files, \2 in total."),
    (r"^  ترتيبهم: (.+)$", r"  sort them with: \1"),
    (r"^التقرير ده قراءة بس: مفيش أي ملف اتلمس\.$",
     "This report is read-only: no file was touched."),
    (r"^\((.+) ثانية\)$", r"(\1 s)"),
]

COMPILED = [(re.compile(pattern), repl) for pattern, repl in RULES]

WORDS = {
    "بايت": "B", "كيلو": "KB", "ميجا": "MB", "جيجا": "GB", "تيرا": "TB",
    "ملف": "file", "ملفات": "files", "مستند": "document", "مستندات": "documents",
    "فولدر": "folder", "فولدرات": "folders", "ثانية": "s", "دقيقة": "min",
    "ساعة": "hour", "ساعات": "hours", "يوم": "day", "أيام": "days",
    "من أقل من دقيقة": "under a minute",
}


_ORDERED = sorted(WORDS.items(), key=lambda kv: -len(kv[0]))


def _units(text):
    for ar, en in _ORDERED:
        text = text.replace(ar, en)
    out = []
    for line in text.split("\n"):
        lead = line[: len(line) - len(line.lstrip())]
        out.append(lead + " ".join(line.split()))
    return "\n".join(out)


def translate(line):
    """بيرجع النص الإنجليزي، أو None لو مفيش ترجمة للسطر ده."""
    for pattern, repl in COMPILED:
        if pattern.match(line):
            out = pattern.sub(repl, line)
            return _units(out)
    return None
