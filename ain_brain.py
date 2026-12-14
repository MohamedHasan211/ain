#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""عين: العقل. موديل صغير شغال على الجهاز، جوه فولدر البيانات، بيجاوب من الذاكرة بس.

ما بينزّلش حاجة بره فولدر البيانات، وما بيشغّلش أي خدمة في الخلفية.
"""

import ctypes
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request
import zipfile

from ain_core import (
    say_data,
    say2,
    open_out,
    HOME, READONLY_NOTE, say, human, files_word, docs_word, chars_word, dt, ago,
    elapsed_word, guard_write, write_json, read_json, norm_ar,
)

def _cfg():
    return read_json(os.path.join(HOME, "config.json"), {}) or {}


def data_dir(key, default):
    """مكان أي حاجة من إعدادات المستخدم، وإلا الافتراضي جوه .ain."""
    paths = (_cfg().get("paths") or {})
    chosen = paths.get(key)
    if chosen:
        return os.path.expanduser(chosen)
    return default


def brain_dir():
    return data_dir("brain", os.path.join(HOME, "brain"))


# brain_dir() واخواتها كانوا ثوابت بتتقرا مرة واحدة، فلو غيّرت المكان بـain brain dir
# الأداة تفضل شايفة القديم. بقوا دوال بتقرا الإعدادات كل مرة.
def BRAIN_DIR():
    return brain_dir()


def RUNNER_DIR():
    return os.path.join(brain_dir(), "runner")


def MODELS_DIR():
    return os.path.join(brain_dir(), "models")


def DL_DIR():
    return os.path.join(brain_dir(), "downloads")
def brain_json_path():
    return os.path.join(brain_dir(), "brain.json")


def BRAIN_JSON():
    return os.path.join(brain_dir(), "brain.json")

UA = "ain/1.2 (personal reading tool; +https://github.com/MohamedHasan211/ain)"
RELEASES_API = "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=1"

# الموديلات اللي اتجربت فعلاً وبتلتزم بالقواعد. مفيش غير واحد عن قصد:
# الأصغر منه (0.5B) اتجرب وهلوس (قال «أستراليا» و«رئيس مصر» من بره النص)، فمش موجود هنا.
MODELS = {
    "1.5b": {
        "repo": "Qwen/Qwen2.5-1.5B-Instruct-GGUF",
        "file": "qwen2.5-1.5b-instruct-q4_k_m.gguf",
        "params": "1.5B", "license": "Apache-2.0",
        "tested": "اتجرب هنا: بيرفض أمين، وبيجاوب بمصدر في الإنجليزي، وبيرفض في العربي أكتر من اللازم.",
    },
    "coder": {
        "repo": "Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF",
        "file": "qwen2.5-coder-1.5b-instruct-q4_k_m.gguf",
        "params": "1.5B", "license": "Apache-2.0",
        "tested": "موديل مكتوب للكود: ده اللي كاتب الكود بيستخدمه، والموديل العام بيفضل للإجابة.",
    },
    "7b": {
        "repo": "Qwen/Qwen2.5-7B-Instruct-GGUF",
        "file": "qwen2.5-7b-instruct-q3_k_m.gguf",
        "params": "7B (Q3_K_M: الملف الواحد الكبير مقسوم جزئين في النسخة q4، فاخترت النسخة اللي ملف واحد)", "license": "Apache-2.0",
        "tested": "مش مقدر يجرب على الجهاز اللي بنيت عليه (رام ٢ جيجا). محتاج تجربه عندك.",
    },
}

# مفيش 3B هنا عن قصد: موديل Qwen2.5-3B على Hugging Face ترخيصه «other»
# (رخصة بحثية مش Apache-2.0)، فمش مسموح بالاستخدام اللي إحنا عايزينه.
REFUSAL = "مفيش في النص اللي عندي إجابة على السؤال ده."

SYS_PROMPT = (
    "أنت تجيب من المقاطع اللي تحت بس، وممنوع تستعمل أي معلومة من بره المقاطع. "
    "لو الإجابة موجودة، اكتبها في جملة واحدة قصيرة بالعربي، وبعدها رقم المقطع بالشكل [1]. "
    "لو الإجابة مش موجودة، اكتب بالظبط: " + REFUSAL
)


# ------------------------------------------------------------------ machine
def mem_info():
    """إجمالي الرام والفاضي، من النظام نفسه."""
    if os.name == "nt":
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

        stat = MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        try:
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
            return int(stat.ullTotalPhys), int(stat.ullAvailPhys)
        except Exception:
            return 0, 0
    try:
        page = os.sysconf("SC_PAGE_SIZE")
        total = os.sysconf("SC_PHYS_PAGES") * page
        avail = os.sysconf("SC_AVPHYS_PAGES") * page
        return int(total), int(avail)
    except (ValueError, OSError, AttributeError):
        return 0, 0


def cpu_count():
    try:
        return os.cpu_count() or 1
    except Exception:
        return 1


# ------------------------------------------------------------------ http
def fetch_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def head_size(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA}, method="HEAD")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            length = resp.headers.get("Content-Length")
            return int(length) if length else 0
    except Exception:
        return 0


def range_size(url):
    """حجم الملف من طلب بايت واحد: Content-Range: bytes 0-0/12345.

    في سيرفرات بترفض HEAD أو بترجّع من غيره، والفحص بيبقى أعمى. طلب المدى
    بياخد نفس المعلومة من غير ما ينزّل الملف: بنقرا الترويسة وبنسيب الجسم.
    """
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Range": "bytes=0-0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            match = re.match(r"bytes\s+\d+-\d+/(\d+)",
                             (resp.headers.get("Content-Range") or "").strip())
            if match:
                return int(match.group(1))
            length = resp.headers.get("Content-Length")
            if getattr(resp, "status", 0) == 200 and length:
                # السيرفر تجاهل المدى وبيبدأ يبعت الملف كله: بنقفل قبل ما نقرا جسم
                return int(length)
    except Exception:
        return 0
    return 0


def remote_size(url):
    """حجم الملف قبل التنزيل: HEAD الأول، ولو ما جابش حاجة، طلب مدى بايت واحد."""
    size = head_size(url)
    if size:
        return size
    return range_size(url)


def model_sha(repo, filename):
    """بصمة sha256 اللي Hugging Face بينشرها للملف، أو "" لو مش منشورة."""
    try:
        url = "https://huggingface.co/api/models/%s?blobs=true" % repo
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
        for sib in data.get("siblings") or []:
            if sib.get("rfilename") == filename:
                lfs = sib.get("lfs") or {}
                return lfs.get("sha256") or lfs.get("oid") or ""
    except Exception:
        return ""
    return ""


def safe_asset_name(name):
    """اسم الأصل من JSON جيت هب: اسم ملف عادي بس، مش مسار.

    الاسم ده بيستخدم كمسار تنزيل، فلو فيه فاصل مسار أو `..` أو حرف درايف،
    الملف ممكن يتكتب بره فولدر التنزيل. بنرفضه بدل ما نصلّحه في السر.
    """
    name = (name or "").strip()
    if not name or name in (".", ".."):
        return ""
    if name.startswith("."):
        return ""
    if os.path.basename(name) != name:
        return ""
    for bad in ("/", "\\", ":"):
        if bad in name:
            return ""
    return name


def asset_digest(asset):
    """بصمة sha256 اللي جيت هب بينشرها للأصل، أو "" لو مش منشورة.

    الأصل اللي مش منشور له بصمة مايتعاملش على إن حجمه تأكيد: الحجم مش بصمة.
    """
    digest = (asset or {}).get("digest") or ""
    if not isinstance(digest, str):
        return ""
    digest = digest.strip().lower()
    if digest.startswith("sha256:"):
        digest = digest[len("sha256:"):]
    if len(digest) == 64 and all(c in "0123456789abcdef" for c in digest):
        return digest
    return ""


def sha256_of(path, chunk=1024 * 1024):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def download(url, dest, expected=0, label="", sha256=None):
    """بينزّل بجزء محفوظ (.part)، فلو اتقطع بيكمّل من مكانه.

    الحجم بيتأكد دايمًا: ملف موجود مش معناه إنه كامل. لو الحجم مش معروف،
    ملف صفر بايت مايتقبلش. ولو المصدر بينشر بصمة، البصمة بتتأكد كمان.
    """
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    part = dest + ".part"
    if os.path.exists(dest):
        have_size = os.path.getsize(dest)
        ok = have_size > 0 and (not expected or have_size == expected)
        if ok and sha256:
            ok = sha256_of(dest) == sha256
        elif ok and not expected:
            # F32: حجم مش معروف ومفيش بصمة منشورة. ملف موجود بأي حجم مش تأكيد
            # إنه الملف الصح، فبننزّله من جديد بدل ما نقول خلص.
            ok = False
        if ok:
            return dest, have_size, 0.0
        say("  %s: الملف الموجود مش سليم (%s)، هينزل من جديد." % (label, human(have_size)))
    have = os.path.getsize(part) if os.path.exists(part) else 0
    if have and expected and have >= expected:
        ok_part = have == expected and (not sha256 or sha256_of(part) == sha256)
        if ok_part:
            os.replace(part, dest)
            return dest, have, 0.0
        say("  %s: الجزء اللي نزل قبل كده مش سليم، هينزل من الأول." % label)
        try:
            os.remove(part)
        except OSError:
            pass
        have = 0
    headers = {"User-Agent": UA}
    if have:
        headers["Range"] = "bytes=%d-" % have
        say("  %s: فيه جزء نازل (%s)، هكمّل من عنده." % (label, human(have)))
    req = urllib.request.Request(url, headers=headers)
    started = time.time()
    got = have
    last = 0.0
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            mode = "ab" if have and resp.status == 206 else "wb"
            if mode == "wb":
                got = 0
            with open(part, mode) as f:
                while True:
                    chunk = resp.read(1024 * 256)
                    if not chunk:
                        break
                    f.write(chunk)
                    got += len(chunk)
                    now = time.time()
                    if now - last > 1.0:
                        last = now
                        pct = ("%d%%" % (100 * got / expected)) if expected else ""
                        bar = "  %s: %s / %s  %s   " % (
                            label, human(got), human(expected) if expected else "?", pct)
                        try:
                            # سطر التقدّم بيطلع على طول (مش عن طريق say)، فبنحوّل وحداته هنا.
                            import ain_core
                            if ain_core._OUT.get("lang") == "en":
                                import ain_msg_en
                                bar = ain_msg_en._units(bar)
                        except Exception:
                            pass
                        sys.stdout.write("\r" + bar)
                        sys.stdout.flush()
                f.flush()
                os.fsync(f.fileno())
    except KeyboardInterrupt:
        sys.stdout.write("\n")
        say("  اتقطع التحميل. الجزء محفوظ في: %s" % part)
        say("  نفس الأمر هيكمّل من عنده، مش من الأول.")
        raise
    sys.stdout.write("\r" + " " * 70 + "\r")
    if expected and got != expected:
        raise RuntimeError("نزل %d بايت والمتوقع %d" % (got, expected))
    if not expected and got <= 0:
        raise RuntimeError("نزل ملف فاضي (0 بايت) من %s" % url)
    if sha256:
        real = sha256_of(part)
        if real != sha256:
            raise RuntimeError("البصمة مش مطابقة: المتوقع %s واللي نزل %s" % (sha256[:12], real[:12]))
    os.replace(part, dest)
    return dest, got, time.time() - started


def install_runner(archive_path, runner_dir, extra_archives=()):
    """بيفك المشغّل في فولدر جانبي، وبيبدّل بس لما يلاقي llama-cli جواه.

    بيرجع (مسار المشغّل أو None، الرسالة، ملاحظة). لو الفك فشل أو مفيش مشغّل،
    الفولدر القديم بيفضل زي ما هو: التثبيت الشغال مايتلمسش. ولو لقى نسخة
    متشالة جانبًا ومفيش مشغّل، بيرجّعها الأول.
    """
    staging = runner_dir + ".new"
    backup = runner_dir + ".old"
    if os.path.isdir(staging):
        shutil.rmtree(staging, ignore_errors=True)
    # لو تشغيلة قديمة وقعت بعد ما شالت المشغّل جانبًا، النسخة دي هي الوحيدة
    # اللي موجودة: بترجع مكانها بدل ما تتمسح.
    recovered = False
    if not os.path.isdir(runner_dir) and os.path.isdir(backup):
        os.replace(backup, runner_dir)
        recovered = True
    stage = "فك الضغط"
    try:
        extract_archive(archive_path, staging)
        for extra in extra_archives:
            extract_archive(extra, staging)
        found = None
        for root, _dirs, files in os.walk(staging):
            for name in files:
                if name in ("llama-cli.exe", "llama-cli"):
                    found = os.path.join(root, name)
                    break
            if found:
                break
        if not found:
            shutil.rmtree(staging, ignore_errors=True)
            prefix = "رجّعت مشغّل قديم كان متشال جانبًا. " if recovered else ""
            return None, prefix + "مفيش llama-cli جوه الأرشيف، والمشغّل القديم فضل مكانه زي ما هو.", ""
        rel = os.path.relpath(found, staging)
        # بنشيل القديم جانبًا الأول، وبعدين بنبدّل. لو التبديل نفسه فشل، القديم
        # بيرجع مكانه: مفيش لحظة يبقى فيها الجهاز من غير مشغّل شغال.
        stage = "التبديل"
        if os.path.isdir(backup):
            shutil.rmtree(backup, ignore_errors=True)
        had_old = os.path.isdir(runner_dir)
        if had_old:
            os.replace(runner_dir, backup)
        try:
            os.replace(staging, runner_dir)
        except Exception:
            if had_old and not os.path.isdir(runner_dir):
                os.replace(backup, runner_dir)
            raise
        shutil.rmtree(backup, ignore_errors=True)
        note = "رجّعت مشغّل قديم كان متشال جانبًا (%s)." % os.path.basename(runner_dir) if recovered else ""
        return os.path.join(runner_dir, rel), "", note
    except Exception as exc:
        shutil.rmtree(staging, ignore_errors=True)
        prefix = "رجّعت مشغّل قديم كان متشال جانبًا. " if recovered else ""
        return None, prefix + "فشل %s: %s — والمشغّل القديم فضل مكانه زي ما هو." % (stage, exc), ""


def _inside(dest, path):
    """جوه الفولدر ولا لأ. مقارنة مش حساسة لحالة الحرف، عشان ويندوز."""
    root = os.path.normcase(os.path.abspath(dest))
    target = os.path.normcase(os.path.abspath(path))
    return target == root or target.startswith(root + os.sep)


def extract_archive(path, dest):
    """بيفك الأرشيف جوه dest بس، ومبيرضاش أي عضو بيشاور بره.

    الفحص على اسم العضو لوحده مش كفاية: عضو link (symlink/hardlink) ليه هدف،
    وعضو تاني بيمشي من خلاله، فبيتكتب بره الفولدر من غير ما اسمه يبان غريب.
    """
    os.makedirs(dest, exist_ok=True)
    if path.endswith(".zip"):
        with zipfile.ZipFile(path) as zf:
            for member in zf.infolist():
                name = member.filename
                target = os.path.abspath(os.path.join(dest, name))
                if not _inside(dest, target):
                    raise RuntimeError("مسار غريب في الأرشيف: %s" % name)
                zf.extract(member, dest)
    else:
        with tarfile.open(path, "r:*") as tf:
            members = tf.getmembers()
            for member in members:
                target = os.path.abspath(os.path.join(dest, member.name))
                if not _inside(dest, target):
                    raise RuntimeError("مسار غريب في الأرشيف: %s" % member.name)
                if member.issym() or member.islnk():
                    # هدف الرابط بيتحسب من مكان العضو نفسه، ولو طلع بره: مفيش فك.
                    base = dest if member.islnk() else os.path.dirname(target)
                    linked = os.path.abspath(os.path.join(base, member.linkname))
                    if not _inside(dest, linked):
                        raise RuntimeError("رابط في الأرشيف بيشاور بره الفولدر: %s -> %s"
                                           % (member.name, member.linkname))
            tf.extractall(dest)
    for root, _dirs, files in os.walk(dest):
        for name in files:
            if name.startswith("llama") or name.endswith(".so") or name.endswith(".dylib"):
                try:
                    os.chmod(os.path.join(root, name), 0o755)
                except OSError:
                    pass


# ------------------------------------------------------------------ runner
def gpu_info():
    """بيرجع (اسم الكارت، رام الكارت بالميجا) أو (None, 0)."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total",
                              "--format=csv,noheader,nounits"],
                             capture_output=True, timeout=15)
        text = (out.stdout or b"").decode("utf-8", "replace").strip().splitlines()
        if text:
            parts = [p.strip() for p in text[0].split(",")]
            name = parts[0]
            vram = int(float(parts[1])) if len(parts) > 1 else 0
            return name, vram
    except Exception:
        pass
    return None, 0


def driver_cuda_version():
    """إصدار CUDA اللي الـdriver بيشيله، من nvidia-smi. (major، minor) أو None.

    الرقم ده هو سقف اللي يشتغل: حزمة CUDA أحدث منه مش هتشتغل على الجهاز.
    """
    try:
        out = subprocess.run(["nvidia-smi"], capture_output=True, timeout=15)
        text = (out.stdout or b"").decode("utf-8", "replace")
        match = re.search(r"CUDA Version:\s*(\d+)\.(\d+)", text)
        if match:
            return (int(match.group(1)), int(match.group(2)))
    except Exception:
        pass
    return None


# أقل قدرة حسابية (compute capability) كل إصدار CUDA كبير محتاجها.
# CUDA 13 ساب Maxwell وPascal وVolta، فبتبدأ من 7.5.
CUDA_MIN_COMPUTE = {13: (7, 5), 12: (5, 0), 11: (5, 0)}


def compute_capability():
    """(major، minor) لقدرة الكارت الحسابية من nvidia-smi، أو None لو مش مقروءة.

    مش كل إصدارات الـdriver بتطبع الحقل ده؛ لو مش موجود بنقول إننا مقدرناش
    نقراه بدل ما نخمّن.
    """
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=compute_cap", "--format=csv,noheader"],
                             capture_output=True, timeout=15)
        lines = (out.stdout or b"").decode("utf-8", "replace").strip().splitlines()
        if lines:
            match = re.match(r"(\d+)\.(\d+)", lines[0].strip())
            if match:
                return (int(match.group(1)), int(match.group(2)))
    except Exception:
        pass
    return None


def cuda_build_runs_on(major, cap):
    """هل حزمة CUDA بالإصدار الكبير ده تشتغل على كارت بقدرة حسابية cap؟

    إصدار كبير مش في الجدول بيترفض: مش عارفينه، وفي المجهول القرار إن الحزمة
    ماتتعرضش، مش إنها تتعرض وتفشل عند محمد.
    """
    need = CUDA_MIN_COMPUTE.get(int(major))
    if need is None:
        # إصدار كبير مش في الجدول: مرفوض سواء قدرت أقرا القدرة أو لأ. المجهول
        # مايتعرضش، وإلا حزمة CUDA 14 تتحط على كارت قديم أول ما قراية القدرة تفشل.
        return False
    if cap is None:
        return None
    return tuple(cap) >= tuple(need)


def split_assets(assets):
    """يفصل حزم التنفيذ عن حزم الـruntime (cudart).

    أسماء الـruntime بتخلص بنفس نهاية اسم حزمة التنفيذ بالظبط، فالمطابقة
    بـendswith كانت بتختار cudart-... (اللي مفيهاش llama-cli) على أجهزة
    CUDA، والتسطيب كان بيقف عند «مفيش llama-cli جوه الأرشيف».
    """
    main, runtime = [], []
    for asset in assets or []:
        name = (asset.get("name") or "")
        (runtime if name.startswith("cudart-") else main).append(asset)
    return main, runtime


def pick_asset(assets, want_gpu=False, driver_cuda=None, compute_cap=None):
    """يختار حزمة التنفيذ، ومعاها حزمة الـruntime لو محتاجة.

    بيرجع dict: {"asset": حزمة التنفيذ أو None، "runtime": حزمة cudart أو None،
    "why": سبب إن الحزمة اللي اتطلبت مش متاحة (فاضي لو اتاختارت)}.

    حزمة CUDA بتتاختار بس لو إصدار الـCUDA بتاعها أقل من أو يساوي إصدار الـdriver.
    """
    system = platform.system().lower()
    machine = platform.machine().lower()
    arm = machine in ("arm64", "aarch64")
    arch = "arm64" if arm else "x64"
    main, runtime = split_assets(assets)
    why = ""
    why_en = ""
    pattern = None
    if system == "windows":
        cpu = "bin-win-cpu-arm64.zip" if arm else "bin-win-cpu-x64.zip"
        pattern = r"-bin-win-cuda-(\d+)\.(\d+)(?:\.\d+)?-(arm64|x64)\.zip$"
    elif system == "darwin":
        cpu = "bin-macos-arm64.tar.gz" if arm else "bin-macos-x64.tar.gz"
    else:
        cpu = "bin-ubuntu-arm64.tar.gz" if arm else "bin-ubuntu-x64.tar.gz"
        pattern = r"-bin-ubuntu-cuda-(\d+)\.(\d+)(?:\.\d+)?-(arm64|x64)\.tar\.gz$"
    if want_gpu and pattern:
        best = None
        too_new = []
        too_weak = []
        unknown_major = []
        for asset in main:
            match = re.search(pattern, asset["name"])
            if not match or match.group(3) != arch:
                continue
            version = (int(match.group(1)), int(match.group(2)))
            if driver_cuda and version > driver_cuda:
                too_new.append(version)
                continue
            runs = cuda_build_runs_on(version[0], compute_cap)
            if runs is False:
                if version[0] not in CUDA_MIN_COMPUTE:
                    # إصدار كبير مش في جدول القدرات: مش بنعرضه.
                    unknown_major.append(version)
                else:
                    # الكارت أقدم من إصدار CUDA ده: الحزمة مش هتشتغل عليه.
                    too_weak.append(version)
                continue
            if best is None or version > best[0]:
                best = (version, asset)
        if best:
            version, asset = best
            runtime_asset = None
            for cand in runtime:
                match = re.search(pattern, cand["name"])
                if not match or match.group(3) != arch:
                    continue
                if (int(match.group(1)), int(match.group(2))) == version:
                    runtime_asset = cand
                    break
            return {"asset": asset, "runtime": runtime_asset, "why": "", "why_en": ""}
        if driver_cuda is None:
            why = "مقدرتش أقرا إصدار CUDA بتاع الـdriver من nvidia-smi"
            why_en = "could not read the driver's CUDA version from nvidia-smi"
        elif unknown_major:
            major = min(unknown_major)[0]
            if compute_cap is None:
                why = ("في حزمة CUDA %d.%d منشورة، وقدرة الكارت مش مقروءة من nvidia-smi، "
                       "والإصدار الكبير ده مش في جدول القدرات عندي، فمش بعرضها" % (major, min(unknown_major)[1]))
                why_en = ("a CUDA %d.%d build is published, the card's compute capability could not be "
                          "read from nvidia-smi, and that major version is not in my capability table, "
                          "so I am not offering it" % (major, min(unknown_major)[1]))
            else:
                why = ("في حزمة CUDA %d.%d منشورة، والإصدار الكبير ده مش في جدول القدرات "
                       "اللي عندي، فمش بعرضها" % (major, min(unknown_major)[1]))
                why_en = ("a CUDA %d.%d build is published and that major version is not in my "
                          "capability table, so I am not offering it" % (major, min(unknown_major)[1]))
        elif too_weak:
            need = CUDA_MIN_COMPUTE.get(min(too_weak)[0], ("?", "?"))
            why = ("قدرة الكارت الحسابية %d.%d، وأقل حزمة CUDA منشورة محتاجة %d.%d"
                   % (compute_cap[0], compute_cap[1], need[0], need[1]))
            why_en = ("the card is compute capability %d.%d and the oldest published CUDA build needs %d.%d"
                      % (compute_cap[0], compute_cap[1], need[0], need[1]))
        elif too_new:
            why = ("الـdriver بيشيل CUDA %d.%d، وأقل حزمة CUDA منشورة محتاجة %d.%d"
                   % (driver_cuda[0], driver_cuda[1], min(too_new)[0], min(too_new)[1]))
            why_en = ("the driver supports CUDA %d.%d and the oldest published CUDA build needs %d.%d"
                      % (driver_cuda[0], driver_cuda[1], min(too_new)[0], min(too_new)[1]))
        else:
            why = ("مفيش حزمة CUDA للمعمارية دي (%s/%s)"
                   % (platform.system(), platform.machine()))
            why_en = ("there is no CUDA build for this architecture (%s/%s)"
                      % (platform.system(), platform.machine()))
    for asset in main:
        if asset["name"].endswith(cpu):
            return {"asset": asset, "runtime": None, "why": why, "why_en": why_en}
    return {"asset": None, "runtime": None, "why": why, "why_en": why_en}


def plan_runner(assets, gpu_name=None, driver_cuda=None, compute_cap=None):
    """قرار المشغّل كله في مكان واحد: الحزمة، الـruntime، وهل نعتمد على الكارت.

    القاعدة: مفيش offload إلا لو الحزمة نفسها CUDA، وإصدار الـdriver مقروء
    ومغطّي إصدار الحزمة، والمعمارية مدعومة. أي واحدة مش متأكد منها = CPU،
    والسبب بيتقال صريح بدل ما يتقال «بيشغّل على الكارت» وهو مش شغال.

    بيرجع dict: asset، runtime، offload، reason_ar، reason_en.
    """
    # من غير إصدار driver مقروء مفيش توافق نعرف نتأكد منه: CPU.
    want_gpu = bool(gpu_name) and driver_cuda is not None
    picked = pick_asset(assets, want_gpu=want_gpu, driver_cuda=driver_cuda,
                        compute_cap=compute_cap)
    asset = picked.get("asset")
    offload = bool(asset) and bool(gpu_name) and "cuda" in (asset.get("name") or "").lower()
    if not gpu_name:
        reason_ar = "CPU: مفيش كارت NVIDIA على الجهاز"
        reason_en = "CPU: there is no NVIDIA card on this machine"
    elif offload:
        version = ""
        match = re.search(r"-cuda-(\d+)\.(\d+)", asset["name"])
        if match:
            version = " %s.%s" % (match.group(1), match.group(2))
        reason_ar = "CUDA%s على الكارت %s (الـdriver بيشيل CUDA %d.%d)" % (
            version, gpu_name, driver_cuda[0], driver_cuda[1])
        reason_en = "CUDA%s on the %s card (the driver supports CUDA %d.%d)" % (
            version, gpu_name, driver_cuda[0], driver_cuda[1])
        if compute_cap:
            reason_ar += "، وقدرته الحسابية %d.%d" % compute_cap
            reason_en += ", compute capability %d.%d" % compute_cap
        else:
            # مقدرناش نقرا القدرة الحسابية: بنقول ده، مش بنسيب حد يفهم إننا اتأكدنا منها.
            reason_ar += ". قدرتة الكارت الحسابية مش مقروءة من nvidia-smi، فالتأكيد على إصدار الـdriver بس"
            reason_en += ". The card's compute capability could not be read from nvidia-smi, so this rests on the driver version alone"
    elif gpu_name and driver_cuda is None:
        reason_ar = ("CPU: مقدرتش أقرا إصدار CUDA بتاع الـdriver من nvidia-smi، "
                     "فمش هعتمد على الكارت والرد هيبقى على المعالج")
        reason_en = ("CPU: I could not read the driver's CUDA version from nvidia-smi, "
                     "so I will not rely on the card and answers run on the CPU")
    else:
        reason_ar = "CPU: %s" % (picked.get("why") or "مفيش حزمة CUDA مناسبة")
        reason_en = "CPU: %s" % (picked.get("why_en") or "no suitable CUDA build")
        reason_ar += "، فالرد هيبقى على المعالج مش على الكارت"
        reason_en += ", so answers run on the CPU, not on the card"
    return {"asset": asset, "runtime": picked.get("runtime"), "offload": offload,
            "reason_ar": reason_ar, "reason_en": reason_en}


def effective_gpu(record):
    """هل نعتمد على الكارت فعلًا؟ من السجل نفسه، ومتأكدين من اسم المشغّل.

    سجلات النسخة اللي فاتت كانت بتكتب offload=true مع حزمة معالج، فالأعلام
    كانت بتطلب طبقات على الكارت من مشغّل معالج. بنصلّحها وقت القراءة، وبنقول
    إن السجل مش متسق — من غير ما نعدّل ملف المستخدم في السكوت.

    بيرجع (offload: bool، ملاحظة عربي، ملاحظة إنجليزي). الملاحظة فاضية لو
    السجل متسق.
    """
    record = record or {}
    gpu = record.get("gpu") or {}
    runner = record.get("runner") or {}
    asset = str(runner.get("asset") or "")
    recorded = bool(gpu.get("offload"))
    if recorded and asset and "cuda" not in asset.lower():
        return False, (
            "السجل بيقول إن الرد على الكارت، والمشغّل المتسطّب حزمة معالج (%s). "
            "مشيت على إن الرد على المعالج، وملفك زي ما هو." % asset), (
            "The record says answers run on the card, but the installed build is a CPU package (%s). "
            "I am treating answers as running on the CPU, and your file is unchanged." % asset)
    return recorded, "", ""


def launch_flags(offload, max_tokens, ctx, threads):
    """أعلام التشغيل. عدد طبقات الكارت بيتبع الحزمة اللي اتسطّبت، مش وجود الكارت."""
    return ["-st", "-n", str(max_tokens), "-c", str(ctx), "--temp", "0",
            "-ngl", "99" if offload else "0",
            "--no-warmup", "-t", str(threads), "--seed", "42"]


def find_runner():
    for root, _dirs, files in os.walk(os.path.join(brain_dir(), "runner")):
        for name in files:
            if name in ("llama-cli.exe", "llama-cli"):
                return os.path.join(root, name)
    return None


def runner_lib_dir(binary):
    return os.path.dirname(binary)


def model_path_problem():
    """مسار موديل نسبي بيطلع بره فولدر بيانات عين: بيرجّعه، وإلا None.

    المسار المطلق مقبول: الأداة نفسها بتسجّله كده لما الموديل يبقى على درايف
    تاني، وفيه اختبار بيحرس الحالة دي. المشكلة في المسار النسبي: «..» فيه
    بيخلي os.path.join(HOME, p) يطلع بره فولدر البيانات، والأداة تحمّل أي ملف
    على الجهاز على إنه الموديل.
    """
    data = read_json(brain_json_path()) or {}
    raw = (data.get("model") or {}).get("path")
    if not raw or os.path.isabs(raw):
        return None
    full = os.path.abspath(os.path.join(HOME, raw))
    root = os.path.abspath(HOME)
    if full == root or full.startswith(root + os.sep):
        return None
    return full


def info(allow_damaged=False):
    data = read_json(os.path.join(brain_dir(), "brain.json"))
    if not data:
        return None
    if model_path_problem():
        # مش هنقول «متسطب» ولا هنحمّل الملف ده: المسار بره فولدر بيانات عين.
        return None
    binary = find_runner()
    model_path = data.get("model", {}).get("path")
    if not binary or not model_path:
        return None
    # سجلات قديمة كانت بتخزّن مسار نسبي لـ HOME؛ بنقبل الاتنين.
    model_path = os.path.abspath(os.path.join(HOME, model_path)) if not os.path.isabs(model_path) else model_path
    if not os.path.exists(model_path):
        return None
    # brain.json لوحده مش دليل: الملف ممكن يكون ناقص أو صفر بايت.
    real_size = os.path.getsize(model_path)
    want = data.get("model", {}).get("size") or 0
    if real_size <= 0 or (want and real_size != want):
        # موجود بس ناقص أو مقاسه غلط: ده «متلف» مش «مش متسطب».
        # الفرق مهم: «مش متسطب» بيتبعه تنزيل جيجا من الأول ببلاش.
        if not allow_damaged:
            return None
        data["damaged"] = True
        data["real_size"] = real_size
        data["want_size"] = want
        data["runner_path"] = binary
        data["model_path"] = model_path
        return data
    data["runner_path"] = binary
    data["model_path"] = model_path
    return data


def is_installed():
    return info() is not None


# ------------------------------------------------------------------ commands
# تقدير المساحة اللي الأرشيف بيفكها، قبل ما الأرشيف يبقى على القرص.
#
# ده تقدير مش قياس، والاسم بيقول كده. الرقم الحقيقي معروف بدقة: كل أرشيف
# zip أو tar بيدّي الحجم غير المضغوط في قايمته، وبنقراه بعد التنزيل
# (archive_uncompressed_size) قبل الفك. النسبة دي بتتستخدم في الفحص اللي
# بيحصل قبل التنزيل بس، والمخرجات بتقول إنها تقدير.
EXTRACT_ESTIMATE_RATIO = 2.7
EXTRACT_RATIO = EXTRACT_ESTIMATE_RATIO   # الاسم القديم، لسه بيتقري


def archive_uncompressed_size(path):
    """مجموع الأحجام غير المضغوطة من قايمة الأرشيف نفسه. صفر لو مش مقروء.

    ده الرقم الصح للمساحة اللي هتتفك، مش حجم الأرشيف المضغوط.
    """
    try:
        if path.endswith(".zip"):
            with zipfile.ZipFile(path) as zf:
                return sum(int(i.file_size) for i in zf.infolist())
        if path.endswith((".tar.gz", ".tgz", ".tar")):
            # البث (r|) بيمشي على الأرشيف مرة واحدة من غير ما يرجع لورا؛
            # r:gz كان بيفك الضغط تاني كل مرة يحتاج يقفز لمكان.
            mode = "r|gz" if path.endswith((".tar.gz", ".tgz")) else "r|"
            with tarfile.open(path, mode) as tf:
                return sum(int(m.size) for m in tf.getmembers() if m.isfile())
    except Exception:
        return 0
    return 0


def record_unpacked_size(archive, estimate, ratio, exact):
    """بيسجل التقدير والقياس في المرصد. الفشل في التسجيل مابيوقفش التسطيب."""
    try:
        import ain_obs
        return ain_obs.record(
            "download.size", archive,
            ain_obs.unpacked_size_measure(archive, estimate, ratio, exact),
            "" if exact else "no exact size: the archive index could not be read")
    except Exception:
        return None


def download_footprint_detail(runner_size, runtime_size, model_sizes):
    """التقدير قبل التنزيل، ومعاه اللي بيبين إنه تقدير.

    بيرجع {bytes, exact, ratio, archives, models}: exact=False دايماً هنا،
    لأن الأرشيف لسه مش على القرص. بعد التنزيل بنستخدم
    archive_uncompressed_size ودي exact=True.
    """
    archives = int(runner_size or 0) + int(runtime_size or 0)
    extracted = int(archives * EXTRACT_ESTIMATE_RATIO)
    models = sum(int(s or 0) for s in model_sizes)
    return {"bytes": archives + extracted + models, "exact": False,
            "ratio": EXTRACT_ESTIMATE_RATIO, "archives": archives, "extracted": extracted, "models": models}


def download_footprint(runner_size, runtime_size, model_sizes):
    """نفس التقدير، بالرقم لوحده (اللي بينده من غير ما يهمه التفصيل)."""
    return download_footprint_detail(runner_size, runtime_size, model_sizes)["bytes"]


def other_drive_with_room(need_bytes):
    """أي درايف تاني فيه مساحة تكفي. بيرجع حرفه (D:) أو None."""
    if os.name != "nt":
        return None
    found = []
    for letter in "DEFGHIJKLMNOPQRSTUVWXYZ":
        root = letter + ":\\"
        try:
            usage = shutil.disk_usage(root)
        except OSError:
            continue
        if usage.free >= need_bytes * 1.1:
            found.append((letter + ":", usage.free))
    if not found:
        return None
    found.sort(key=lambda item: -item[1])
    return found[0][0]


def dir_report(path):
    """يرجّع (موجود، قابل للكتابة، فاضي بايت، إجمالي بايت) للمسار."""
    path = os.path.expanduser(path)
    if not os.path.isdir(path):
        return False, False, 0, 0
    try:
        probe = os.path.join(path, ".ain-write-test")
        with open_out(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        try:
            os.remove(probe)
        except OSError:
            pass
        writable = True
    except Exception:
        # F42: الفحص ده بيتنادي قبل أي تنزيل، وأي استثناء منه بيوقف الأمر كله
        # برسالة مش مفهومة. OSError مش الوحيد الممكن: open_out ممكن ترمي
        # RuntimeError كمان. أي فشل هنا معناه «مش قابل للكتابة»، وخلاص.
        writable = False
    try:
        usage = shutil.disk_usage(path)
        return True, writable, usage.free, usage.total
    except OSError:
        return True, writable, 0, 0


def cmd_dir(args):
    """يعرض أو يغيّر مكان الموديلات."""
    current = brain_dir()
    if not getattr(args, "path", None):
        exists, writable, free, total = dir_report(current)
        say("ain brain dir")
        say2("  المكان الحالي: %s" % current, "  current location: %s" % current)
        say2("  موجود: %s، قابل للكتابة: %s" % (exists, writable),
             "  exists: %s, writable: %s" % (exists, writable))
        if exists:
            say2("  الفاضي: %s من %s." % (human(free), human(total)),
                 "  free: %s of %s." % (human(free), human(total)))
        say2("  تغييره: ain brain dir D:\\ain-models",
             "  change it: ain brain dir D:\\ain-models")
        return 0
    target = os.path.abspath(os.path.expanduser(args.path))
    try:
        os.makedirs(target, exist_ok=True)
    except OSError as exc:
        say2("مقدرتش أعمل الفولدر %s: %s" % (target, exc),
             "Could not create the folder %s: %s" % (target, exc))
        return 2
    exists, writable, free, total = dir_report(target)
    if not writable:
        say2("الفولدر مش قابل للكتابة: %s" % target,
             "That folder is not writable: %s" % target)
        return 2
    cfg = _cfg()
    paths = dict(cfg.get("paths") or {})
    paths["brain"] = target
    cfg["paths"] = paths
    write_json(os.path.join(HOME, "config.json"), cfg)
    say2("مكان الموديلات بقى: %s (اتحفظ في الإعدادات)." % target,
         "The models folder is now: %s (saved in the config)." % target)
    say2("  الفاضي هناك: %s من %s." % (human(free), human(total)),
         "  free there: %s of %s." % (human(free), human(total)))
    moved = 0
    old_dir = os.path.join(HOME, "brain", "models")
    new_models = os.path.join(target, "models")
    if os.path.isdir(old_dir) and os.path.abspath(old_dir) != os.path.abspath(new_models):
        os.makedirs(new_models, exist_ok=True)
        for name in os.listdir(old_dir):
            src = os.path.join(old_dir, name)
            dst = os.path.join(new_models, name)
            if os.path.isfile(src) and not os.path.exists(dst):
                try:
                    shutil.move(src, dst)
                    moved += 1
                except OSError:
                    pass
    if moved:
        say2("  نقلت %d ملف موديل للمكان الجديد." % moved,
             "  moved %d model file(s) to the new place." % moved)
    say2("  عايز تنزّل تاني: ain brain setup", "  to download again: ain brain setup")
    return 0


def cmd_setup(args):
    key = args.model
    spec = MODELS[key]

    target = None
    if getattr(args, "dir", None):
        target = os.path.abspath(os.path.expanduser(args.dir))
        exists, writable, free, total = dir_report(target)
        if not exists:
            say2("الفولدر اللي طلبته مش موجود: %s" % target,
                 "That folder does not exist: %s" % target)
            say2("مش هحط الموديلات في مكان تاني من غير ما تقول. اعمل الفولدر الأول، أو اكتب مسار موجود.",
                 "Create it first, or give a path that exists. (ain brain setup --dir D:\\ain-models)")
            return 2
        if not writable:
            say2("الفولدر موجود بس مش قابل للكتابة: %s" % target,
                 "That folder exists but is not writable: %s" % target)
            say2("مش هكمل. صلّح الصلاحيات أو اختار مكان تاني.",
                 "Not continuing. Fix permissions or pick another folder with --dir.")
            return 2
        cfg = _cfg()
        paths = dict(cfg.get("paths") or {})
        paths["brain"] = target
        cfg["paths"] = paths
        write_json(os.path.join(HOME, "config.json"), cfg)
        back = (_cfg().get("paths") or {}).get("brain")
        if back != target:
            say("حفظت المسار في الإعدادات بس مش رجع زي ما هو (%s). مش هكمل." % back)
            return 2
        say("هحط الملفات في: %s  (اتحفظ في الإعدادات، فمش محتاج تقولها تاني)" % target)
        say("  الفاضي على الدرايف: %s من %s." % (human(free), human(total)))

    bdir = brain_dir()
    say("عين: تنزيل العقل. كله جوه %s، ومفيش أي حاجة بتتسطب على النظام." % bdir)
    say("")

    gpu_name, vram_mb = gpu_info()
    use_gpu = bool(gpu_name)
    if use_gpu:
        say("لقيت كارت NVIDIA: %s (%s)." % (gpu_name, human(vram_mb * 1024 * 1024)))
        say2("  الموديل الافتراضي 1.5B مناسب لكارت بالحجم ده.",
             "  The default 1.5B model fits a card this size.")
        if vram_mb and vram_mb < 6000:
            say2("  لو اخترت 7B: الموديل لوحده أكبر من الذاكرة بتاعة الكارت (%s)، "
                 "فجزء كبير منه هيمشي على المعالج، والرد يبقى بطيء (دقايق مش ثواني)، "
                 "والتنزيل 3.3 جيجا بدل 1.0." % human(vram_mb * 1024 * 1024),
                 "  If you pick 7B: the model alone is bigger than this card's memory (%s), "
                 "so much of it runs on the CPU, answers get slow (minutes, not seconds), "
                 "and the download is 3.3 GB instead of 1.0."
                 % human(vram_mb * 1024 * 1024))
        say2("بدوّر على مشغّل llama.cpp. بفضّل نسخة CUDA لو الـdriver بيشيلها:",
             "Looking for a llama.cpp build. I prefer a CUDA build if the driver supports it:")
    else:
        say("مفيش كارت NVIDIA على الجهاز، فهنستخدم نسخة CPU.")
        say("بدوّر على مشغّل llama.cpp بنسخة CPU:")
    release = None
    api_error = None
    try:
        release = fetch_json(RELEASES_API)[0]
    except urllib.error.HTTPError as exc:
        api_error = "HTTP %s" % exc.code
        if exc.code in (403, 429):
            api_error += " (rate limited: GitHub allows 60 uncounted calls an hour)"
    except Exception as exc:
        api_error = "%s: %s" % (type(exc).__name__, exc)
    if release is None:
        say2("  مقدرتش أقرا قايمة إصدارات llama.cpp من جيت هب: %s" % api_error,
             "  Could not read the llama.cpp release list from GitHub: %s" % api_error)
        say2("  التنزيل مش هيكمل. مفيش حاجة اتغيرت على الجهاز.",
             "  Not downloading. Nothing on this machine was changed.")
        say2("  اللي تعمله: استنى دقيقتين وشغّل نفس الأمر تاني (حد جيت هب بيرجع لوحده)، "
             "ولو كرر اتأكد إن النت شغال.",
             "  What to do: wait a couple of minutes and run the same command again "
             "(GitHub's limit resets on its own); if it repeats, check the connection.")
        return 2
    driver_cuda = driver_cuda_version()
    compute_cap = compute_capability() if gpu_name else None
    plan = plan_runner(release.get("assets", []), gpu_name=gpu_name, driver_cuda=driver_cuda,
                       compute_cap=compute_cap)
    asset = plan.get("asset")
    runtime_asset = plan.get("runtime")
    use_gpu = bool(plan.get("offload"))
    if gpu_name and driver_cuda:
        say2("  الـdriver بيشيل CUDA %d.%d." % (driver_cuda[0], driver_cuda[1]),
             "  The driver supports CUDA %d.%d." % (driver_cuda[0], driver_cuda[1]))
    # الحزمة اللي هتنزل هي اللي بتحدد لو الرد هيمشي على الكارت ولا لأ.
    say2("  الاختيار: %s" % plan["reason_ar"], "  Choice: %s" % plan["reason_en"])
    if gpu_name and not use_gpu:
        say2("  يعني مش هعتمد على الكارت في الرد. ده مش خطأ في التسطيب.",
             "  So I will not rely on the card for answers. That is not an install error.")
    if not asset:
        names = [a.get("name", "") for a in release.get("assets", [])]
        say2("  مفيش نسخة مناسبة لنظامك (%s/%s) في الإصدار %s."
             % (platform.system(), platform.machine(), release.get("tag_name")),
             "  No asset matches this system (%s/%s) in release %s."
             % (platform.system(), platform.machine(), release.get("tag_name")))
        say2("  ده معناه إن العقل مش هيتسطب، وأوامر التقرير زي ما هي.",
             "  So the brain cannot be installed; the other commands stay as they are.")
        if names:
            say2("  الموجود في الإصدار: %s" % "، ".join(names[:8]),
                 "  What the release does have: %s" % ", ".join(names[:8]))
        return 2
    runner_size = asset["size"]
    runtime_size = (runtime_asset or {}).get("size", 0)
    say("  %s  (%s)" % (asset["name"], human(runner_size)))
    if runtime_asset:
        say2("  ومعاها حزمة الـruntime بتاعة نفس إصدار CUDA: %s (%s)"
             % (runtime_asset["name"], human(runtime_size)),
             "  plus the runtime package for the same CUDA version: %s (%s)"
             % (runtime_asset["name"], human(runtime_size)))

    # اللي هننزّله كله: المشغّل + موديل الإجابة + موديل الكود (لو مش موجود)
    wanted = [(key, spec)]
    if key != "coder" and not getattr(args, "no_coder", False):
        if not model_path_for("coder"):
            wanted.append(("coder", MODELS["coder"]))
    planned = []
    for mkey, mspec in wanted:
        if model_path_for(mkey):
            continue
        murl = "https://huggingface.co/%s/resolve/main/%s" % (mspec["repo"], mspec["file"])
        msize = 0
        try:
            mdata = fetch_json("https://huggingface.co/api/models/%s?blobs=true" % mspec["repo"])
            for sib in mdata.get("siblings", []):
                if sib.get("rfilename") == mspec["file"]:
                    msize = int(sib.get("size") or 0)
        except Exception:
            pass
        if not msize:
            msize = remote_size(murl)
        planned.append({"key": mkey, "spec": mspec, "url": murl, "size": msize})
    need_plan = download_footprint_detail(runner_size, runtime_size,
                                          [item["size"] for item in planned])
    need_total = need_plan["bytes"]
    bdir = brain_dir()
    try:
        os.makedirs(bdir, exist_ok=True)
    except OSError as exc:
        say2("مقدرتش أعمل فولدر الموديلات %s: %s" % (bdir, exc),
             "Could not create the models folder %s: %s" % (bdir, exc))
        return 2
    exists, writable, free, total = dir_report(bdir)
    if not writable:
        say2("فولدر الموديلات مش قابل للكتابة: %s" % bdir,
             "The models folder is not writable: %s" % bdir)
        say2("اختار مكان تاني: ain brain dir D:\\ain-models",
             "Pick another place: ain brain dir D:\\ain-models")
        return 2
    say("")
    say2("اللي هننزّله: %s (مشغّل %s + %d موديل)." % (human(need_total), human(runner_size), len(planned)),
         "To download: %s (runner %s + %d model(s))." % (human(need_total), human(runner_size), len(planned)))
    say2("  الرقم ده تقدير: الأرشيف + اللي بيفكه (×%.1f) + الموديلات. الرقم الحقيقي بيتقري من قايمة الأرشيف بعد التنزيل." % need_plan["ratio"],
         "  that number is an estimate: archives + what they unpack to (x%.1f) + models. The exact size is read from the archive's own index once it is downloaded." % need_plan["ratio"])
    for item in planned:
        say2("  %s  (%s، ترخيص %s)" % (item["spec"]["file"], human(item["size"]), item["spec"]["license"]),
             "  %s  (%s, license %s)" % (item["spec"]["file"], human(item["size"]), item["spec"]["license"]))
    say2("  الفاضي على %s: %s من %s." % (bdir, human(free), human(total)),
         "  free on %s: %s of %s." % (bdir, human(free), human(total)))
    if need_total and need_total > free:
        short = need_total - free
        say("")
        say2("مش هينفع أبدأ: محتاج %s والفاضي %s — ناقص %s."
             % (human(need_total), human(free), human(short)),
             "Not starting: this needs %s and only %s is free - short by %s."
             % (human(need_total), human(free), human(short)))
        other = other_drive_with_room(need_total)
        if other:
            say2("فيه مساحة كفاية على %s. حط الموديلات هناك بأمر واحد: ain brain dir \"%s\\ain-models\""
                 % (other, other),
                 "There is enough room on %s. Put the models there with one command: ain brain dir \"%s\\ain-models\""
                 % (other, other))
        else:
            say2("فضّي مساحة أو اختار درايف تاني: ain brain dir D:\\ain-models",
                 "Free some space, or pick another drive: ain brain dir D:\\ain-models")
        say2("مفيش حاجة اتنزّلت، ومفيش حاجة اتغيرت.", "Nothing was downloaded and nothing was changed.")
        return 2

    model_url = "https://huggingface.co/%s/resolve/main/%s" % (spec["repo"], spec["file"])
    say("بدوّر على الموديل:")
    model_size = 0
    try:
        data = fetch_json("https://huggingface.co/api/models/%s?blobs=true" % spec["repo"])
        for sib in data.get("siblings", []):
            if sib.get("rfilename") == spec["file"]:
                model_size = int(sib.get("size") or 0)
    except Exception:
        pass
    if not model_size:
        model_size = remote_size(model_url)
    say("  %s  (%s)  الترخيص: %s" % (spec["file"], human(model_size) if model_size else "حجمه مش معروف",
                                      spec["license"]))
    say("")

    download_total = runner_size + model_size
    say("اللي هنزّله: %s  (%s مشغّل + %s موديل)."
        % (human(download_total) if download_total else "حجمه مش معروف", human(runner_size),
           human(model_size) if model_size else "؟"))
    say("الموديل %s براميترز، والترخيص %s — مسموح للاستخدام الشخصي والتجاري بشرط ذكر الترخيص."
        % (spec["params"], spec["license"]))
    say("المكان: %s" % brain_dir())
    bdir = brain_dir()
    try:
        os.makedirs(bdir, exist_ok=True)
    except OSError as exc:
        say2("مقدرتش أعمل فولدر الموديلات %s: %s" % (bdir, exc),
             "Could not create the models folder %s: %s" % (bdir, exc))
        say2("اختار مكان تاني بـ --dir.", "Pick another folder with --dir.")
        return 2
    exists, writable, free, total = dir_report(bdir)
    if not exists or not writable:
        say2("فولدر الموديلات مش جاهز: %s (موجود=%s، قابل للكتابة=%s)" % (bdir, exists, writable),
             "The models folder is not ready: %s (exists=%s, writable=%s)" % (bdir, exists, writable))
        say2("مش هبدأ تنزيل. اختار مكان تاني بـ --dir.",
             "Not starting the download. Pick another folder with --dir.")
        return 2

    # السؤال قبل التنزيل: الخطة فوق بالسايز، والمستخدم لازم يقول --yes.
    # من غيره مفيش ولا بايت بيتنزّل. نفس قاعدة ain do delete: خطة، وبعدين --yes.
    if not getattr(args, "yes", False):
        say2("  ده اللي هيتنزّل: %s." % (human(download_total) if download_total else "الحجم مش معروف"),
             "  That is %s to download." % (human(download_total) if download_total else "the size is unknown"))
        say2("  مفيش ولا ملف اتنزّل. اللي حصل لحد هنا: فولدر الموديلات اتجهّز%s."
             % ("، والمسار الجديد اتحفظ في الإعدادات" if getattr(args, "dir", None) else ""),
             "  No file has been downloaded. What did happen: the models folder was created%s."
             % (", and the new path was saved in the settings" if getattr(args, "dir", None) else ""))
        say2("  لو ده اللي عايزه: ain brain setup --yes",
             "  If that is what you want: ain brain setup --yes")
        return 2

    say("")

    dl_dir = os.path.join(bdir, "downloads")
    models_dir = os.path.join(bdir, "models")
    runner_dir = os.path.join(bdir, "runner")
    os.makedirs(dl_dir, exist_ok=True)
    os.makedirs(models_dir, exist_ok=True)

    say("")
    say("1) المشغّل:")
    archive_name = safe_asset_name(asset.get("name"))
    if not archive_name:
        say2("  اسم الأرشيف اللي جاي من الإصدار مش اسم ملف عادي: %r" % (asset.get("name"),),
             "  The archive name in the release is not a plain file name: %r" % (asset.get("name"),))
        say2("  مش هنزّل حاجة باسم مش عارف أتحقق منه. مفيش حاجة اتغيرت.",
             "  Not downloading anything under a name I cannot check. Nothing was changed.")
        return 2
    runner_archive = os.path.join(dl_dir, archive_name)
    runner_sha = asset_digest(asset)
    if not runner_sha:
        # الحجم مش بصمة. من غير بصمة منشورة، مفيش تأكيد إن اللي نزل هو اللي المنشور،
        # فمش بنسطّب حاجة. اللي شغال على الجهاز بيفضل زي ما هو.
        say2("  الإصدار %s مش ناشر بصمة sha256 للأرشيف ده، فمش هسطّبه: الحجم مش تأكيد."
             % release.get("tag_name"),
             "  Release %s publishes no sha256 for that archive, so I will not install it: size is not verification."
             % release.get("tag_name"))
        say2("  اللي شغال على الجهاز زي ما هو، ومفيش حاجة اتغيرت.",
             "  Whatever works on this machine stays as it is, and nothing was changed.")
        return 2
    say("  بصمة الأرشيف منشورة (%s...)، وهتتأكد بعد التنزيل." % runner_sha[:12])
    try:
        path, size, took = download(asset["browser_download_url"], runner_archive, runner_size,
                                    "المشغّل %s" % release.get("tag_name"), sha256=runner_sha)
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        say("  فشل التحميل: %s" % exc)
        say("  نفس الأمر هيكمّل من الجزء اللي نزل.")
        return 2
    say("  نزل %s في %s" % (human(size), elapsed_word(took)))
    # F39: دلوقتي الأرشيف على القرص، فبنقرا الحجم الحقيقي بعد الفك من قايمة
    # الأرشيف نفسه بدل النسبة التقريبية، وبنقول على الشاشة الرقم جاي منين.
    exact_unpacked = archive_uncompressed_size(path)
    if exact_unpacked:
        # التقدير اللي اتقال قبل التنزيل والرقم الحقيقي بيتقالوا مع بعض، عشان
        # أي حد يقدر يشوف الفرق بين اللي اتخمن واللي اتقاس.
        say2("  المساحة بعد الفك: تقدير قبل التنزيل %s، والرقم من قايمة الأرشيف %s."
             % (human(need_plan["extracted"]), human(exact_unpacked)),
             "  unpacked size: the pre-download estimate was %s, the archive's own index says %s."
             % (human(need_plan["extracted"]), human(exact_unpacked)))
        # المرصد بيسجل الاتنين مع بعض: التقدير متعلّم إنه تقدير، والقياس جنبه.
        # السطر ده هو اللي بيخلي «اللي اتخمن» و«اللي اتقاس» يتشافوا في مكان واحد.
        record_unpacked_size(archive_name, need_plan["extracted"],
                             need_plan["ratio"], exact_unpacked)
        try:
            _e, _w, free_now, _t = dir_report(bdir)
        except Exception:
            free_now = 0
        need_models = sum(int(item["size"] or 0) for item in planned)
        if free_now and free_now < exact_unpacked + need_models:
            say2("  الأرشيف اللي نزل بيتفك لـ%s (الرقم من قايمة الأرشيف نفسه)، والموديلات محتاجة %s، والفاضي %s."
                 % (human(exact_unpacked), human(need_models), human(free_now)),
                 "  the archive unpacks to %s (read from the archive's own index), the models need %s, and free space is %s."
                 % (human(exact_unpacked), human(need_models), human(free_now)))
            say2("  مش هفك الضغط على مساحة مش كفاية. الأرشيف سايبه زي ما هو، ومفيش حاجة اتغيرت على الجهاز.",
                 "  I will not unpack onto space that is not there. The archive is left as it is and nothing on the machine was changed.")
            return 2
    runtime_path = None
    if runtime_asset:
        runtime_sha = asset_digest(runtime_asset)
        if not runtime_sha:
            say2("  حزمة الـruntime مش ناشرة بصمة، فمش هسطّبها: الحجم مش تأكيد.",
                 "  The runtime package publishes no digest, so I will not install it: size is not verification.")
            return 2
        runtime_name = safe_asset_name(runtime_asset.get("name"))
        if not runtime_name:
            say2("  اسم حزمة الـruntime في الإصدار مش اسم ملف عادي: %r" % (runtime_asset.get("name"),),
                 "  The runtime package name in the release is not a plain file name: %r"
                 % (runtime_asset.get("name"),))
            say2("  مش هنزّل حاجة باسم مش عارف أتحقق منه. مفيش حاجة اتغيرت.",
                 "  Not downloading anything under a name I cannot check. Nothing was changed.")
            return 2
        runtime_path = os.path.join(dl_dir, runtime_name)
        try:
            download(runtime_asset["browser_download_url"], runtime_path, runtime_size,
                     "runtime", sha256=runtime_sha)
        except KeyboardInterrupt:
            return 130
        except Exception as exc:
            say2("  تنزيل حزمة الـruntime فشل: %s" % exc,
                 "  The runtime package download failed: %s" % exc)
            return 2
    say("  بفك الضغط جوه %s" % runner_dir)
    binary, problem, note = install_runner(path, runner_dir,
                                           extra_archives=[runtime_path] if runtime_path else [])
    if note:
        say2("  %s" % note, "  %s" % note)
    if not binary:
        say2("  %s" % problem, "  %s" % problem)
        return 2
    say("  المشغّل: %s" % binary)
    for leftover in (path, runtime_path):
        if not leftover:
            continue
        try:
            os.remove(leftover)
        except OSError:
            pass

    say("")
    say("2) الموديل:")
    # النص التاني من F39: الفحص كان بيحصل مرة واحدة قبل التنزيل، وبعد ما
    # المشغّل اتفك المساحة اللي على القرص بقت أقل. بنعيد الفحص دلوقت، بالمقاس
    # اللي الموديل محتاجه فعلًا، قبل ما نبدأ نزّله.
    try:
        _exists, _writable, free_now, _total = dir_report(bdir)
    except Exception:
        free_now = 0
    if model_size and free_now and free_now < model_size:
        say2("  بعد فك المشغّل، الفاضي بقى %s والموديل لوحده محتاج %s — ناقص %s."
             % (human(free_now), human(model_size), human(model_size - free_now)),
             "  after unpacking the runner, free space is %s and the model alone needs %s - short by %s."
             % (human(free_now), human(model_size), human(model_size - free_now)))
        say2("  مش هبدأ تنزيل الموديل. المشغّل المتسطّب فضل مكانه، وشغّل ain brain setup تاني بعد ما تفضّي مساحة.",
             "  I will not start the model download. The runner that is installed stays, and run ain brain setup again after freeing space.")
        return 2
    model_path = os.path.join(models_dir, spec["file"])
    try:
        published_sha = model_sha(spec["repo"], spec["file"])
        if not published_sha:
            # نفس القاعدة: من غير بصمة منشورة، الحجم مش تأكيد.
            say2("  Hugging Face مش ناشر بصمة للملف ده، فمش هنزّله: الحجم مش تأكيد.",
                 "  Hugging Face publishes no digest for that file, so I will not download it: size is not verification.")
            say2("  مفيش حاجة اتغيرت على الجهاز.", "  Nothing on this machine was changed.")
            return 2
        say("  بصمة الملف منشورة (%s...)، وهتتأكد بعد التنزيل." % published_sha[:12])
        path, size, took = download(model_url, model_path, model_size, "الموديل",
                                    sha256=published_sha)
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        say("  فشل التحميل: %s" % exc)
        say("  نفس الأمر هيكمّل من الجزء اللي نزل.")
        return 2
    say("  نزل %s في %s" % (human(size), elapsed_word(took)))

    say("")
    say("3) بنتأكد إنه بيشتغل فعلاً (سؤال صغير، مش من الذاكرة):")
    probe = run_model(binary, model_path, "اكتب كلمة واحدة بس: تمام", None, max_tokens=12)
    if probe.get("error"):
        say("  المشغّل رد بخطأ: %s" % probe["error"][:200])
        say("  العقل مش جاهز. الذاكرة والبحث شغالين زي ما هم.")
        return 2
    say("  المشغّل شغال ورد على الاختبار.")

    # مسار مطلق: relpath بيرمي ValueError لو الموديل على درايف تاني (B: مثلًا)
    rel_model = os.path.abspath(model_path)
    rel_runner = os.path.abspath(binary)
    old = read_json(brain_json_path()) or {}
    old_model = old.get("model", {}).get("path")
    write_json(brain_json_path(), {
        "version": 1,
        "gpu": {"name": gpu_name, "vram_mb": vram_mb, "offload": use_gpu,
                "driver_cuda": ("%d.%d" % driver_cuda) if driver_cuda else "",
                "compute_cap": ("%d.%d" % compute_cap) if compute_cap else "",
                "reason": plan["reason_ar"], "reason_en": plan["reason_en"]},
        "installed_at": time.time(),
        "installed_at_text": time.strftime("%Y-%m-%d %H:%M:%S"),
        "runner": {"tag": release.get("tag_name"), "asset": asset["name"],
                   "path": rel_runner, "size": runner_size,
                   "sha256": runner_sha, "verified": "sha256"},
        "model": ({"key": key, "repo": spec["repo"], "file": spec["file"],
                   "params": spec["params"], "license": spec["license"],
                   "path": rel_model, "size": size,
                   "sha256": published_sha, "verified": "sha256"} if key != "coder" else _answer_model_record()),
    })
    # موديل الكود بيفضل جنب الموديل العام: ده بيجاوب، وده بيكتب الكود.
    if key == "coder" and old_model and old_model != rel_model:
        say("  الموديل العام فضل مكانه (%s): بيجاوب على الأسئلة، وموديل الكود بيكتب."
            % os.path.basename(old_model))
    elif old_model and old_model != rel_model and \
            os.path.basename(old_model) not in [m["file"] for m in MODELS.values()]:
        old_path = os.path.abspath(os.path.join(HOME, old_model))
        # مسار مخزّن مطلق ممكن يشاور على أي حاجة بره فولدر العقل: مانمسحهوش.
        brain_root = os.path.abspath(brain_dir())
        if not (old_path == brain_root or old_path.startswith(brain_root + os.sep)):
            say("  الموديل القديم مسجّل بره فولدر العقل (%s)، فمش هلمسه." % old_path)
            old_path = None
        if old_path and os.path.exists(old_path):
            try:
                os.remove(old_path)
                say("  شلت الموديل القديم بعد ما الجديد اتأكد إنه شغال: %s" % os.path.basename(old_path))
            except OSError:
                say("  الموديل القديم لسه موجود (مقدرتش أشيله): %s" % old_path)
    say("")
    say("خلص. العقل جاهز: %s + %s." % (spec["file"], release.get("tag_name")))
    say("  `ain ask \"سؤالك\" --answer` هيجاوب من الذاكرة بمصادره.")
    try:
        free_after = shutil.disk_usage(bdir).free
        say("  الفاضي في %s بعد التنزيل: %s." % (bdir, human(free_after)))
    except OSError:
        pass
    say("  `ain brain status` هيوريك الموديل وحجمه ورام الجهاز.")
    say(READONLY_NOTE)
    return 0


def cmd_status(args):
    data = info(allow_damaged=True)
    total_ram, avail_ram = mem_info()
    say("عين: العقل")
    if not data:
        outside = model_path_problem()
        if outside:
            say2("  السجل بيقول إن الموديل في %s، وده بره فولدر بيانات عين، فمش بحمّله على إنه الموديل." % outside,
                 "  the record points the model at %s, which is outside ain's data folder, so I will not load it as the model." % outside)
            say2("  شغّل ain brain setup من جديد.", "  Run ain brain setup again.")
            say(READONLY_NOTE)
            return 0
        say("  مفيش عقل متسطب. `ain ask --answer` هيرجع للبحث العادي ويقولك كده.")
        say("  التركيب: ain brain setup  (بينزّل مشغّل + موديل جوه %s)" % brain_dir())
        if total_ram:
            say("  رام الجهاز: %s (فاضي %s) — %d معالج."
                % (human(total_ram), human(avail_ram), cpu_count()))
        say(READONLY_NOTE)
        return 0
    if data.get("damaged"):
        say2("  الموديل موجود بس مقاسه غلط: %s من %s. شغّل: ain brain setup"
             % (human(data.get("real_size") or 0), human(data.get("want_size") or 0)),
             "  the model file is there but the wrong size: %s of %s. Run: ain brain setup"
             % (human(data.get("real_size") or 0), human(data.get("want_size") or 0)))
        say2("  المسار: %s" % data.get("model_path"),
             "  path: %s" % data.get("model_path"))
        return 0
    model = data["model"]
    runner = data["runner"]
    say("  الموديل: %s (%s براميترز، Q4_K_M)" % (model["file"], model.get("params", "؟")))
    say("  الترخيص: %s" % model.get("license", "؟"))
    say("  حجم الموديل على القرص: %s" % human(model.get("size", 0)))
    say("  المشغّل: llama.cpp %s (%s)" % (runner.get("tag", "؟"), runner.get("asset", "؟")))
    gpu = data.get("gpu") or {}
    offload, note_ar, note_en = effective_gpu(data)
    if not note_ar:
        # السبب المسجّل بيتطبع بس لما يكون لسه صح. لو السجل مختلف مع المتسطّب،
        # السبب القديم بيتشال والملاحظة هي اللي بتشرح.
        say2("  المشغّل اللي اتختار: %s" % (gpu.get("reason") or "مش مسجّل"),
             "  the build that was chosen: %s" % (gpu.get("reason_en") or gpu.get("reason") or "not recorded"))
    say2("  الرد على: %s" % ("الكارت" if offload else "المعالج (مش الكارت)"),
         "  answers run on: %s" % ("the graphics card" if offload else "the CPU, not the card"))
    if note_ar:
        say2("  ملاحظة: %s" % note_ar, "  note: %s" % note_en)
    say("  المسار: %s" % os.path.dirname(data["model_path"]))
    exists, writable, free, total = dir_report(brain_dir())
    if exists:
        say("  فاضي على الدرايف ده: %s من %s." % (human(free), human(total)))
    say("  اتسطب: %s (%s)" % (data.get("installed_at_text", "؟"), ago(data.get("installed_at", time.time()))))
    if total_ram:
        need = int(model.get("size", 0) * 1.7)
        say("  رام الجهاز: %s (فاضي دلوقت %s)، %d معالج." % (human(total_ram), human(avail_ram), cpu_count()))
        say("  التقدير: الموديل بيحتاج حوالي %s وقت الشغل." % human(need))
        if avail_ram and avail_ram < need:
            say("  الفاضي دلوقت أقل من كده. اقفل شوية برامج، أو سيبها على مهلها.")
        else:
            say("  الفاضي كفاية ليه.")
    else:
        say("  مقدرتش أقرا رام الجهاز على النظام ده.")
    size = 0
    for root, _dirs, files in os.walk(brain_dir()):
        for name in files:
            try:
                size += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    say("  اللي العقل واخد على القرص: %s في %s" % (human(size), brain_dir()))
    say(READONLY_NOTE)
    return 0


# ------------------------------------------------------------------ inference
def extract_answer(out, prompt_text):
    """الجواب من مخرجات المشغّل: بنشيل السؤال اللي إحنا بعتناه بالظبط.

    قبل كده كان بيقطع عند «الإجابة:» أو «[ Prompt:» — ولو أي واحدة فيهم ظهرت
    جوه الجواب نفسه، الجواب كان بيتقطع في نصه. السؤال اللي بعتناه إحنا عارفينه
    بالظبط، فبنشيله هو، مش أي علامة شبهه.
    """
    text = (out or "").replace("\b", "")
    if prompt_text and prompt_text in text:
        text = text.split(prompt_text, 1)[1]
    else:
        # مفيش نسخة من السؤال في المخرجات (مشغّل مش بيطبع السؤال): بنشيل الرد
        # التفاعلي لو موجود، وبعدين بنقطع عند إحصائيات المشغّل بس.
        if "\n> " in text:
            text = text.rsplit("\n> ", 1)[1]
        if "الإجابة:" in text:
            text = text.rsplit("الإجابة:", 1)[1]
    for tail in ("\nllama_perf", "\nllama_print_timings", "\nload time:", "\nsample time:",
                 "\nllama_", "\nggml_", "\n[ Prompt:"):
        cut = text.find(tail)
        if cut != -1:
            text = text[:cut]
    return text.strip()


def run_model(binary, model_path, question, passages, max_tokens=160, ctx=1536):
    env = dict(os.environ)
    libdir = runner_lib_dir(binary)
    if os.name == "nt":
        env["PATH"] = libdir + os.pathsep + env.get("PATH", "")
    else:
        env["LD_LIBRARY_PATH"] = libdir + os.pathsep + env.get("LD_LIBRARY_PATH", "")

    if passages is None:
        user = question
    else:
        ctx_text = "\n".join("[%d] (المصدر: %s، السطر %d)\n%s" % (i + 1, p["src"], p["line"], p["text"])
                             for i, p in enumerate(passages))
        user = "السؤال: %s\n\nالمقاطع:\n%s\n\nالإجابة:" % (question, ctx_text)
    threads = str(max(1, min(cpu_count(), 8)))
    record = read_json(brain_json_path()) or {}
    offload, _note_ar, _note_en = effective_gpu(record)
    cmd = [binary, "-m", model_path]
    if passages is not None:
        cmd += ["-sys", SYS_PROMPT]
    cmd += ["-p", user]
    cmd += launch_flags(offload, max_tokens, ctx, threads)
    started = time.time()
    try:
        proc = subprocess.run(cmd, capture_output=True, env=env, timeout=600,
                              stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return {"error": "الموديل خد وقت أطول من 10 دقايق واتوقف.", "secs": 600}
    except OSError as exc:
        return {"error": "مقدرتش أشغّل المشغّل: %s" % exc}
    took = time.time() - started
    out = (proc.stdout or b"").decode("utf-8", "replace")
    err = (proc.stderr or b"").decode("utf-8", "replace")
    answer = extract_answer(out, user)
    if not answer and proc.returncode != 0:
        return {"error": (err or out).strip()[-300:] or "المشغّل خرج بكود %d" % proc.returncode,
                "secs": took}
    tok_s = None
    match = re.search(r"Generation:\s*([\d.]+)\s*t/s", out + err)
    if match:
        tok_s = float(match.group(1))
    rss_mb = None
    try:
        import resource
        rss_mb = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024.0
    except Exception:
        rss_mb = None
    return {"text": answer, "secs": took, "tok_s": tok_s, "rss_mb": rss_mb}


def _answer_model_record():
    """الموديل اللي بيجاوب: العام لو منزّل، وإلا الكود."""
    old = (read_json(brain_json_path()) or {}).get("model") or {}
    general = MODELS["1.5b"]["file"]
    if old.get("file") == general:
        return old
    path = os.path.join(brain_dir(), "models", general)
    if os.path.isfile(path):
        spec = MODELS["1.5b"]
        return {"key": "1.5b", "repo": spec["repo"], "file": spec["file"],
                "params": spec["params"], "license": spec["license"],
                "path": os.path.abspath(path), "size": os.path.getsize(path)}
    return old


def model_path_for(key):
    """مسار موديل معيّن جوه فولدر الموديلات، أو None لو مش منزّل."""
    spec = MODELS.get(key)
    if not spec:
        return None
    path = os.path.join(brain_dir(), "models", spec["file"])
    return path if os.path.isfile(path) else None


def generate(prompt, max_tokens=700, ctx=2048, system=None, model="coder"):
    """توليد نص حر من الموديل — من غير قاعدة «جاوب من المقاطع بس».

    الكود بيتكتب بموديل الكود (coder)، ولو مش منزّل بيرجع للموديل العام ويقول كده.
    """
    data = info()
    if not data:
        return {"error": "model files are missing - run: ain brain setup"}
    chosen = model
    path = model_path_for(model)
    if not path:
        chosen = "general"
        path = data["model_path"]
    got = run_model(data["runner_path"], path, prompt, None,
                    max_tokens=max_tokens, ctx=ctx)
    if isinstance(got, dict):
        got["model"] = chosen
    return got


def answer(question, passages):
    """يرجّع dict: ok/reason/text/cited/secs/tok_s/rss_mb."""
    data = info()
    if not data:
        return {"ok": False, "reason": "no_brain"}
    if not passages:
        return {"ok": False, "reason": "empty"}
    result = run_model(data["runner_path"], data["model_path"], question, passages)
    if result.get("error"):
        return {"ok": False, "reason": "error", "error": result["error"]}
    text = (result.get("text") or "").strip()
    if not text:
        return {"ok": False, "reason": "empty_model", "secs": result["secs"]}
    norm = norm_ar(text)
    refusal_norm = norm_ar(REFUSAL)
    if refusal_norm in norm or norm.startswith(norm_ar("مفيش في النص")) or norm_ar("لا توجد معلومات") in norm:
        return {"ok": False, "reason": "refusal", "text": text, "secs": result["secs"],
                "tok_s": result.get("tok_s"), "rss_mb": result.get("rss_mb")}
    cited = []
    for match in re.finditer(r"\[(\d+)\]", text):
        n = int(match.group(1))
        if 1 <= n <= len(passages) and n not in cited:
            cited.append(n)
    if not cited:
        return {"ok": False, "reason": "no_citation", "text": text, "secs": result["secs"],
                "tok_s": result.get("tok_s"), "rss_mb": result.get("rss_mb")}
    return {"ok": True, "text": text, "cited": cited, "secs": result["secs"],
            "tok_s": result.get("tok_s"), "rss_mb": result.get("rss_mb")}



KEYS = {
    "brain": ("مكان المشغّل والموديلات", lambda: brain_dir()),
    "memory": ("مكان الذاكرة (نص الصفحات والملفات والفهرس)", None),
}


def _memory_dir():
    from ain_mem import MEM_DIR
    return data_dir("memory", MEM_DIR)


def _live_running():
    """عين live شغال دلوقت؟ بنسأل القفل نفسه، مش ملف pid."""
    try:
        import ain_live
        return bool(ain_live.is_running())
    except Exception:
        return False


def _tree_size(path):
    total = 0
    files = 0
    for root, _dirs, names in os.walk(path):
        for name in names:
            try:
                total += os.path.getsize(os.path.join(root, name))
                files += 1
            except OSError:
                pass
    return total, files


def _move_tree(src, dst):
    """ينسخ، يتأكد، وبعدين يشيل القديم. بيرجع (اتنقل، رسالة)."""
    src = os.path.abspath(src)
    dst = os.path.abspath(dst)
    if not os.path.isdir(src):
        return False, "مفيش حاجة تتنقل: %s مش موجود" % src
    if os.path.abspath(dst).startswith(src + os.sep):
        return False, "مش هحط الفولدر جوه نفسه"
    need, files = _tree_size(src)
    exists, writable, free, total = dir_report(dst)
    if not exists:
        return False, "الفولدر الجديد مش موجود: %s" % dst
    if not writable:
        return False, "الفولدر الجديد مش قابل للكتابة: %s" % dst
    if need > free:
        return False, "مش هينفع: المطلوب %s والفاضي %s — ناقص %s" % (
            human(need), human(free), human(need - free))
    say("  بنسخ %s من %s إلى %s" % (files_word(files), human(need), dst))
    import hashlib
    for root, _dirs, names in os.walk(src):
        rel = os.path.relpath(root, src)
        target_root = os.path.join(dst, rel) if rel != "." else dst
        os.makedirs(target_root, exist_ok=True)
        for name in names:
            source = os.path.join(root, name)
            target = os.path.join(target_root, name)
            shutil.copy2(source, target)
            size_ok = os.path.getsize(source) == os.path.getsize(target)
            if not size_ok:
                return False, "النسخة مش بنفس الحجم: %s" % target
            if os.path.getsize(source) <= 256 * 1024 * 1024:
                def digest(p):
                    h = hashlib.sha256()
                    with open(p, "rb") as f:
                        for chunk in iter(lambda: f.read(1024 * 1024), b""):
                            h.update(chunk)
                    return h.hexdigest()
                if digest(source) != digest(target):
                    return False, "النسخة مش مطابقة بالبصمة: %s" % target
    say("  اتأكدت من كل ملف (حجم، وبصمة للملفات الصغيرة).")
    # قبل الشيل: لو عين شغال على الفولدر ده، مفيش حاجة تتشال تحت إيده.
    if _live_running():
        return False, "عين شغال دلوقت (ain live)، ومش هشيل القديم وهو بيكتب فيه"
    removed = 0
    for root, dirs, names in os.walk(src, topdown=False):
        for name in names:
            try:
                os.remove(os.path.join(root, name))
                removed += 1
            except OSError:
                pass
        for name in dirs:
            try:
                os.rmdir(os.path.join(root, name))
            except OSError:
                pass
    try:
        os.rmdir(src)
    except OSError:
        pass
    return True, "اتنقل %s، واتشال القديم بعد التحقق" % files_word(removed)


def cmd_config(args):
    cfg = _cfg()
    paths = dict(cfg.get("paths") or {})
    if args.action in (None, "list"):
        say("إعدادات الأماكن. الافتراضي كله جوه %s." % HOME)
        for key, (label, _getter) in KEYS.items():
            current = paths.get(key)
            if key == "brain":
                where = brain_dir()
            else:
                where = _memory_dir()
            if current:
                exists, writable, free, total = dir_report(where)
                state = "مختار عندك" + ("" if exists and writable else " (فيه مشكلة!)")
                say("  %-7s %s" % (key, where))
                say("          %s — %s، فاضي %s" % (label, state, human(free) if exists else "؟"))
            else:
                say("  %-7s %s  (الافتراضي)" % (key, where))
                say("          %s" % label)
        say("")
        say("النقل: ain config set memory ~/ain-data")
        say(READONLY_NOTE)
        return 0

    if args.action == "set":
        key = args.key
        if key not in KEYS:
            say("مفتاح مش معروف: %s (المتاح: %s)" % (key, "، ".join(sorted(KEYS))))
            return 2
        if not args.path:
            say("اكتب المسار: ain config set %s D:\\ain-data" % key)
            return 2
        target = os.path.abspath(os.path.expanduser(args.path))
        exists, writable, free, total = dir_report(target)
        if not exists:
            say("الفولدر مش موجود: %s" % target)
            say("مش هحط البيانات في مكان مش موجود، ومش هرجع للافتراضي في السر.")
            return 2
        if not writable:
            say("الفولدر مش قابل للكتابة: %s" % target)
            return 2
        current = brain_dir() if key == "brain" else _memory_dir()
        if os.path.abspath(current) == target:
            say("هو هو المكان الحالي: %s" % target)
            return 0
        # لسه ناقص: `ain auto run` و`ain learn` بيشتغلوا دقايق وبيكتبوا في نفس
        # الفولدر، ومفيش لهم قفل نسأله زي ain live. عشان يتغطوا صح محتاجين
        # واحد من اتنين: قفل لكل واحد فيهم زي live.lock، أو قفل واحد للنقل
        # بيمسكه أي كاتب طويل وبيتسأل هنا قبل النسخ والشيل.
        if key == "memory" and _live_running():
            # العملية الشغالة مسكت المسار وقت ما بدأت، فلو نقلنا الذاكرة وهي
            # شغالة، هتفضل تكتب في القديم وهو بيتمسح. نقف هنا.
            say("عين شغال دلوقت (ain live). اقفله الأول، وبعدين انقل الذاكرة.")
            say("القديم زي ما هو. مفيش حاجة اتغيرت.")
            return 2
        ok, message = _move_tree(current, target)
        if not ok:
            say("وقف النقل: %s" % message)
            say("القديم زي ما هو. مفيش حاجة اتغيرت في الإعدادات.")
            return 2
        say("  %s" % message)
        paths[key] = target
        cfg["paths"] = paths
        write_json(os.path.join(HOME, "config.json"), cfg)
        back = (_cfg().get("paths") or {}).get(key)
        if back != target:
            say("كتبت الإعدادات بس مش رجعت زي ما هي (%s). راجع %s" % (back, os.path.join(HOME, "config.json")))
            return 2
        say("  الإعدادات اتقرت تاني: %s = %s" % (key, back))
        say(READONLY_NOTE)
        return 0

    say("استخدم: ain config list  أو  ain config set <brain|memory> <path>")
    return 2


def cmd_catalog(args):
    total_ram, avail_ram = mem_info()
    gpu_name, vram_mb = gpu_info()
    say("موديلات عين. كلها Apache-2.0، وكلها بتشتغل في نفس الفولدر.")
    if total_ram:
        say("جهازك: رام %s (فاضي %s)، %d معالج%s."
            % (human(total_ram), human(avail_ram), cpu_count(),
               ("، كارت %s (%s)" % (gpu_name, human(vram_mb * 1024 * 1024))) if gpu_name else "، مفيش كارت NVIDIA"))
    say("")
    for key in ("1.5b", "7b"):
        spec = MODELS[key]
        size = 0
        try:
            data = fetch_json("https://huggingface.co/api/models/%s?blobs=true" % spec["repo"])
            for sib in data.get("siblings", []):
                if sib.get("rfilename") == spec["file"]:
                    size = int(sib.get("size") or 0)
        except Exception:
            pass
        need_ram = int(size * 1.7) if size else 0
        # سطر الموديل جواه كلام مكتوب عن الموديل نفسه (بيانات)، واللي في
        # spec["tested"] كلام كامل بالعربي: بيتطبعوا زي ما هما وما بيتحسبوش
        # ترجمة ناقصة.
        say_data("  %-4s %s (%s)" % (key, spec["file"], spec["params"]))
        say("       الترخيص: %s" % spec["license"])
        say("       التنزيل: %s" % (human(size) if size else "مش معروف دلوقت"))
        if need_ram:
            say("       يحتاج رام: حوالي %s، أو %s على الكارت."
                % (human(need_ram), human(int(size * 1.15))))
        if total_ram and need_ram and need_ram > total_ram:
            say("       على الجهاز ده: مش هيلاقي رام كفاية.")
        elif total_ram and need_ram and need_ram > avail_ram:
            say("       على الجهاز ده: الفاضي دلوقت أقل من كده.")
        say_data("       %s" % spec.get("tested", ""))
        say("")
    say("تركيب: ain brain setup --model 7b")
    say("الموديل القديم بيتشال بعد ما الجديد يتأكد إنه شغال، مش قبله.")
    say(READONLY_NOTE)
    return 0


def add_subcommands(sub):
    p = sub.add_parser("brain", help="العقل: تنزيل موديل محلي، وحالته")
    p.add_argument("action", nargs="?", default="status",
                   choices=["setup", "status", "catalog", "dir"])
    p.add_argument("path", nargs="?", default=None,
                   help="مكان الموديلات الجديد (مع brain dir)")
    p.add_argument("--model", default="1.5b", choices=sorted(MODELS))
    p.add_argument("--no-coder", action="store_true",
                   help="ماينزّلش موديل الكود (بيوفر ١ جيجا)")
    p.add_argument("--yes", action="store_true", help="من غير سؤال قبل التنزيل")
    p.add_argument("--dir", default=None, help="مكان تاني للمشغّل والموديلات (بيتحفظ في الإعدادات)")
    def dispatch(a):
        if a.action == "setup":
            return cmd_setup(a)
        if a.action == "catalog":
            return cmd_catalog(a)
        if a.action == "dir":
            return cmd_dir(a)
        return cmd_status(a)

    p.set_defaults(func=dispatch)
