#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""عين: المرصد من ناحية المحرّك.

نفس شكل السطر اللي شاشة المرصد بتقراه (app/observe.js): {at, kind, subject,
measure:{name, value, unit, inputs}, detail}. المحرّك بيسجّل قراراته هنا، والشاشة
بتقرا الملف نفسه، فمفيش نسختين من الحقيقة.

المرصد بيسجل بس. مفيش دالة هنا بتغيّر أي حاجة برّه ملف المرصد، والفشل في
التسجيل مابيوقفش الأمر اللي كان بيسجّل: بيرجع None والدنيا ماشية.
"""

import json
import os
from datetime import datetime, timezone

DEFAULT_MAX_LINES = 5000


APP_HOME_FILE = "app-home.txt"


def engine_home():
    return os.environ.get("AIN_HOME") or os.path.join(os.path.expanduser("~"), ".ain")


def app_home():
    """فولدر بيانات النافذة، لو النافذة سجلته.

    النافذة بتكتب مكان بياناتها في app-home.txt جوه فولدر المحرّك أول ما تفتح.
    المحرّك بيقراه بدل ما يخمّن قواعد تسمية إلكترون (اللي بتختلف بين ويندوز
    ولينكس وماك) — لو خمّن غلط، يبقى فيه ملفين، وده بالظبط البج اللي بنقفله.
    """
    told = os.environ.get("AIN_APP_HOME")
    if told:
        return told
    try:
        with open(os.path.join(engine_home(), APP_HOME_FILE), encoding="utf-8") as fh:
            found = fh.read().strip()
    except OSError:
        return None
    return found if found and os.path.isdir(found) else None


def surface():
    """مين اللي كتب السطر: النافذة ولا الطرفية. النافذة بتقولها بنفسها."""
    told = os.environ.get("AIN_SURFACE")
    if told:
        return str(told)
    return "app" if os.environ.get("AIN_APP_HOME") else "terminal"


def obs_file():
    """مكان ملف المرصد: ملف واحد لكل الأسطح.

    AIN_OBS_FILE لو حد قاله (الاختبارات، أو حد عايز ملف تاني)، وإلا فولدر
    بيانات النافذة لو مسجل، وإلا فولدر المحرّك نفسه.
    """
    told = os.environ.get("AIN_OBS_FILE")
    if told:
        return told
    home = app_home() or engine_home()
    return os.path.join(home, "observations.jsonl")


def _stamp():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _row(kind, subject, measure, detail):
    row = {"at": _stamp(), "kind": str(kind or "note"), "subject": str(subject or ""),
           "surface": surface()}
    if isinstance(measure, dict) and measure.get("name"):
        row["measure"] = {
            "name": str(measure["name"]),
            "value": measure.get("value"),
            "unit": str(measure.get("unit") or ""),
            "inputs": measure.get("inputs"),
        }
    else:
        row["measure"] = None
    row["detail"] = "" if detail is None else str(detail)
    return row


def record(kind, subject, measure=None, detail="", path=None):
    """بيسجّل سطر ويرجع الصف اللي اتكتب، أو None لو الكتابة فشلت."""
    row = _row(kind, subject, measure, detail)
    target = path or obs_file()
    try:
        folder = os.path.dirname(target)
        if folder:
            os.makedirs(folder, exist_ok=True)
        with open(target, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        _trim(target)
    except (OSError, ValueError):
        return None
    return row


def _trim(target, max_lines=DEFAULT_MAX_LINES):
    """الملف بيتقصر من الأول: الأقدم بيروح والأحدث بيفضل (زي الشاشة)."""
    try:
        with open(target, encoding="utf-8") as fh:
            lines = [line for line in fh.read().split("\n") if line.strip()]
    except (OSError, ValueError):
        return 0
    if len(lines) <= max_lines:
        return len(lines)
    kept = lines[len(lines) - max_lines:]
    try:
        with open(target, "w", encoding="utf-8") as fh:
            fh.write("\n".join(kept) + "\n")
    except (OSError, ValueError):
        return len(lines)
    return len(kept)


def recent(limit=50, path=None):
    """الأحدث الأول. أي سطر مش JSON مفهوم بيتخطى."""
    target = path or obs_file()
    out = []
    try:
        with open(target, encoding="utf-8") as fh:
            lines = [line for line in fh.read().split("\n") if line.strip()]
    except (OSError, ValueError):
        return out
    for line in reversed(lines):
        if len(out) >= int(limit):
            break
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("kind"):
            out.append(row)
    return out


def unpacked_size_measure(archive, estimate, ratio, exact):
    """التقدير والقياس في سطر واحد: الرقم اللي اتخمن، والرقم اللي اتقاس، والنسبة.

    التقدير متعلّم إنه مش قياس (estimateExact: false)، والقياس هو قيمة السطر.
    لو القياس لسه مش موجود، value بتبقى None والسبب بيتكتب في detail.
    """
    return {
        "name": "download.unpacked_bytes",
        "value": int(exact) if exact else None,
        "unit": "bytes",
        "inputs": {
            "archive": str(archive or ""),
            "estimate": int(estimate or 0),
            "estimateExact": False,
            "ratio": float(ratio),
            "exact": int(exact) if exact else None,
        },
    }
