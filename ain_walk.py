#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""عين (ain) - الووكر بالرست (اختياري).

بيمشي على نفس المسارات اللي `ain index` بيمشي عليها، وبيرجّع نفس الشكل
بالظبط، فالفهرس بيتكتب زي ما هو. لو الملف التنفيذي مش موجود، أو حصلت
مشكلة، ain بيرجع لمسار البايثون ويقول ده صريح — مفيش سقوط في السر.
"""

import json
import os
import subprocess
import sys

from ain_core import HOME

BIN_NAME = "ain_walk.exe" if os.name == "nt" else "ain_walk"


class WalkerUnavailable(Exception):
    pass


class WalkerFailed(Exception):
    pass


def candidate_paths():
    here = os.path.dirname(os.path.abspath(__file__))
    yield os.path.join(HOME, "bin", BIN_NAME)
    yield os.path.join(here, BIN_NAME)
    yield os.path.join(here, "walker", "target", "release", BIN_NAME)
    yield os.path.join(here, "walker", "target", "debug", BIN_NAME)


def find_binary():
    for path in candidate_paths():
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None


def version_of(path):
    try:
        out = subprocess.run([path, "--version"], capture_output=True, timeout=30)
        return out.stdout.decode("utf-8", "replace").strip() or "؟"
    except Exception:
        return "؟"


def scan(roots, hash_max_bytes, cache_path=None, timeout=3600):
    """بيشغّل الووكر ويرجّع dict بنفس مفاتيح scan() في ain.py."""
    binary = find_binary()
    if not binary:
        raise WalkerUnavailable(
            "الووكر بالرست مش متسطّب (ملف %s مش موجود)" % BIN_NAME)
    # F86: مسار البايثون بيحوّل الجذور لمسارات مطلقة ومتوسّعة، والووكر كان
    # بياخدها زي ما هي. فـ`ain index .` كان بيكتب مفاتيح نسبية مع الرست
    # ومطلقة مع البايثون، وبعد التبديل `ain changes` يقول كل حاجة اتشالت واتضافت.
    roots = [os.path.abspath(os.path.expanduser(root)) for root in roots]
    args = [binary, "--hash-max-bytes", str(int(hash_max_bytes))]
    if cache_path:
        args += ["--hash-cache", cache_path]
    for root in roots:
        args += ["--root", root]
    try:
        proc = subprocess.run(args, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise WalkerFailed("الووكر خد وقت أطول من %d ثانية واتوقف" % timeout)
    except OSError as exc:
        raise WalkerFailed("مقدرتش أشغّل الووكر: %s" % exc)
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", "replace").strip()
        raise WalkerFailed("الووكر رجع بكود %d: %s" % (proc.returncode, err[:300]))
    text = proc.stdout.decode("utf-8", "replace").strip()
    if not text:
        raise WalkerFailed("الووكر مطلّعش أي نتيجة")
    try:
        data = json.loads(text)
    except Exception as exc:
        raise WalkerFailed("نتيجة الووكر مش مقروءة: %s" % exc)
    for key in ("files", "skipped", "total_bytes", "dirs", "roots", "missing_roots"):
        if key not in data:
            raise WalkerFailed("نتيجة الووكر ناقصة (%s)" % key)
    data.setdefault("excluded_dirs", 0)
    data.setdefault("hidden_files", 0)
    data.setdefault("cloud_skipped", 0)
    data.setdefault("duration", 0.0)
    data["walker"] = "rust"
    return data


def status_line():
    binary = find_binary()
    if not binary:
        return None
    return "%s  (%s)" % (binary, version_of(binary))
