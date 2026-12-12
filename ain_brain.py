#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""عين: العقل. موديل صغير شغال على الجهاز، جوه فولدر البيانات، بيجاوب من الذاكرة بس.

ما بينزّلش حاجة بره فولدر البيانات، وما بيشغّلش أي خدمة في الخلفية.
"""

import ctypes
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
    HOME, READONLY_NOTE, say, human, files_word, docs_word, chars_word, dt, ago,
    elapsed_word, guard_write, write_json, read_json, norm_ar,
)

BRAIN_DIR = os.path.join(HOME, "brain")
RUNNER_DIR = os.path.join(BRAIN_DIR, "runner")
MODELS_DIR = os.path.join(BRAIN_DIR, "models")
DL_DIR = os.path.join(BRAIN_DIR, "downloads")
BRAIN_JSON = os.path.join(BRAIN_DIR, "brain.json")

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


def download(url, dest, expected=0, label=""):
    """بينزّل بجزء محفوظ (.part)، فلو اتقطع بيكمّل من مكانه."""
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    part = dest + ".part"
    have = os.path.getsize(part) if os.path.exists(part) else 0
    if have and expected and have >= expected:
        os.replace(part, dest)
        return dest, have, 0.0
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
                        sys.stdout.write("\r  %s: %s / %s  %s   "
                                         % (label, human(got), human(expected) if expected else "؟", pct))
                        sys.stdout.flush()
                f.flush()
                os.fsync(f.fileno())
    except KeyboardInterrupt:
        sys.stdout.write("\n")
        say("  اتقطع التحميل. الجزء محفوظ في: %s" % part)
        say("  نفس الأمر هيكمّل من عنده، مش من الأول.")
        raise
    sys.stdout.write("\r" + " " * 70 + "\r")
    if expected and got < expected:
        raise RuntimeError("نزل %d بايت من %d" % (got, expected))
    os.replace(part, dest)
    return dest, got, time.time() - started


def extract_archive(path, dest):
    os.makedirs(dest, exist_ok=True)
    if path.endswith(".zip"):
        with zipfile.ZipFile(path) as zf:
            for member in zf.infolist():
                name = member.filename
                target = os.path.abspath(os.path.join(dest, name))
                if not target.startswith(os.path.abspath(dest) + os.sep):
                    raise RuntimeError("مسار غريب في الأرشيف: %s" % name)
                zf.extract(member, dest)
    else:
        with tarfile.open(path, "r:*") as tf:
            for member in tf.getmembers():
                target = os.path.abspath(os.path.join(dest, member.name))
                if not target.startswith(os.path.abspath(dest) + os.sep):
                    raise RuntimeError("مسار غريب في الأرشيف: %s" % member.name)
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


def pick_asset(assets, want_gpu=False):
    system = platform.system().lower()
    machine = platform.machine().lower()
    arm = machine in ("arm64", "aarch64")
    if system == "windows":
        want = "bin-win-cpu-arm64.zip" if arm else "bin-win-cpu-x64.zip"
        gpu_want = "bin-win-cuda-12.4-x64.zip"
    elif system == "darwin":
        want = "bin-macos-arm64.tar.gz" if arm else "bin-macos-x64.tar.gz"
        gpu_want = None
    else:
        want = "bin-ubuntu-arm64.tar.gz" if arm else "bin-ubuntu-x64.tar.gz"
        gpu_want = "bin-ubuntu-cuda-13.5-x64.tar.gz"
    if want_gpu and gpu_want:
        for asset in assets:
            if asset["name"].endswith(gpu_want):
                return asset
    for asset in assets:
        if asset["name"].endswith(want):
            return asset
    return None


def find_runner():
    for root, _dirs, files in os.walk(RUNNER_DIR):
        for name in files:
            if name in ("llama-cli.exe", "llama-cli"):
                return os.path.join(root, name)
    return None


def runner_lib_dir(binary):
    return os.path.dirname(binary)


def info():
    data = read_json(BRAIN_JSON)
    if not data:
        return None
    binary = find_runner()
    model_path = data.get("model", {}).get("path")
    if not binary or not model_path:
        return None
    model_path = os.path.join(HOME, model_path) if not os.path.isabs(model_path) else model_path
    if not os.path.exists(model_path):
        return None
    data["runner_path"] = binary
    data["model_path"] = model_path
    return data


def is_installed():
    return info() is not None


# ------------------------------------------------------------------ commands
def cmd_setup(args):
    key = args.model
    spec = MODELS[key]
    say("عين: تنزيل العقل. كله جوه %s، ومفيش أي حاجة بتتسطب على النظام." % BRAIN_DIR)
    say("")

    gpu_name, vram_mb = gpu_info()
    use_gpu = bool(gpu_name)
    if use_gpu:
        say("لقيت كارت NVIDIA: %s (%s)." % (gpu_name, human(vram_mb * 1024 * 1024)))
        say("بدوّر على مشغّل llama.cpp بنسخة CUDA:")
    else:
        say("مفيش كارت NVIDIA على الجهاز، فهنستخدم نسخة CPU.")
        say("بدوّر على مشغّل llama.cpp بنسخة CPU:")
    try:
        release = fetch_json(RELEASES_API)[0]
    except Exception as exc:
        say("  مقدرتش أوصل لجيت هب: %s" % exc)
        return 2
    asset = pick_asset(release.get("assets", []), want_gpu=use_gpu)
    if not asset:
        say("  مفيش نسخة مناسبة لنظامك (%s/%s) في الإصدار %s."
            % (platform.system(), platform.machine(), release.get("tag_name")))
        say("  ده معناه إن العقل مش هيتسطب، وأوامر التقرير زي ما هي.")
        return 2
    runner_size = asset["size"]
    say("  %s  (%s)" % (asset["name"], human(runner_size)))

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
        model_size = head_size(model_url)
    say("  %s  (%s)  الترخيص: %s" % (spec["file"], human(model_size) if model_size else "حجمه مش معروف",
                                      spec["license"]))
    say("")

    total = runner_size + model_size
    say("اللي هنزّله: %s  (%s مشغّل + %s موديل)."
        % (human(total) if total else "حجمه مش معروف", human(runner_size),
           human(model_size) if model_size else "؟"))
    say("الموديل %s براميترز، والترخيص %s — مسموح للاستخدام الشخصي والتجاري بشرط ذكر الترخيص."
        % (spec["params"], spec["license"]))
    say("المكان: %s" % BRAIN_DIR)
    say("")
    if not args.yes:
        try:
            answer = input("نكمّل التنزيل؟ [y/N] ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            answer = ""
        if answer not in ("y", "yes", "نعم", "ايوه", "أيوه"):
            say("مفيش حاجة اتزلت. الذاكرة زي ما هي.")
            return 0

    os.makedirs(DL_DIR, exist_ok=True)
    os.makedirs(MODELS_DIR, exist_ok=True)

    say("")
    say("1) المشغّل:")
    runner_archive = os.path.join(DL_DIR, asset["name"])
    try:
        path, size, took = download(asset["browser_download_url"], runner_archive, runner_size,
                                    "المشغّل %s" % release.get("tag_name"))
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        say("  فشل التحميل: %s" % exc)
        say("  نفس الأمر هيكمّل من الجزء اللي نزل.")
        return 2
    say("  نزل %s في %s" % (human(size), elapsed_word(took)))
    say("  بفك الضغط جوه %s" % RUNNER_DIR)
    try:
        if os.path.isdir(RUNNER_DIR):
            shutil.rmtree(RUNNER_DIR)
        extract_archive(path, RUNNER_DIR)
    except Exception as exc:
        say("  فشل فك الضغط: %s" % exc)
        return 2
    binary = find_runner()
    if not binary:
        say("  مفيش llama-cli جوه الأرشيف. ده غريب، ومش هكمّل.")
        return 2
    say("  المشغّل: %s" % binary)
    try:
        os.remove(path)
    except OSError:
        pass

    say("")
    say("2) الموديل:")
    model_path = os.path.join(MODELS_DIR, spec["file"])
    try:
        path, size, took = download(model_url, model_path, model_size, "الموديل")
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
    say("  رد: %s" % (probe.get("text", "")[:80] or "(فاضي)"))

    rel_model = os.path.relpath(model_path, HOME)
    rel_runner = os.path.relpath(binary, HOME)
    old = read_json(BRAIN_JSON) or {}
    old_model = old.get("model", {}).get("path")
    write_json(BRAIN_JSON, {
        "version": 1,
        "gpu": {"name": gpu_name, "vram_mb": vram_mb, "offload": use_gpu},
        "installed_at": time.time(),
        "installed_at_text": time.strftime("%Y-%m-%d %H:%M:%S"),
        "runner": {"tag": release.get("tag_name"), "asset": asset["name"],
                   "path": rel_runner, "size": runner_size},
        "model": {"key": key, "repo": spec["repo"], "file": spec["file"], "params": spec["params"],
                  "license": spec["license"], "path": rel_model, "size": size},
    })
    if old_model and old_model != rel_model:
        old_path = os.path.join(HOME, old_model)
        if os.path.exists(old_path):
            try:
                os.remove(old_path)
                say("  شلت الموديل القديم بعد ما الجديد اتأكد إنه شغال: %s" % os.path.basename(old_path))
            except OSError:
                say("  الموديل القديم لسه موجود (مقدرتش أشيله): %s" % old_path)
    say("")
    say("خلص. العقل جاهز: %s + %s." % (spec["file"], release.get("tag_name")))
    say("  `ain ask \"سؤالك\" --answer` هيجاوب من الذاكرة بمصادره.")
    say("  `ain brain status` هيوريك الموديل وحجمه ورام الجهاز.")
    say(READONLY_NOTE)
    return 0


def cmd_status(args):
    data = info()
    total_ram, avail_ram = mem_info()
    say("عين: العقل")
    if not data:
        say("  مفيش عقل متسطب. `ain ask --answer` هيرجع للبحث العادي ويقولك كده.")
        say("  التركيب: ain brain setup  (بينزّل مشغّل + موديل جوه %s)" % BRAIN_DIR)
        if total_ram:
            say("  رام الجهاز: %s (فاضي %s) — %d معالج."
                % (human(total_ram), human(avail_ram), cpu_count()))
        say(READONLY_NOTE)
        return 0
    model = data["model"]
    runner = data["runner"]
    say("  الموديل: %s (%s براميترز، Q4_K_M)" % (model["file"], model.get("params", "؟")))
    say("  الترخيص: %s" % model.get("license", "؟"))
    say("  حجم الموديل على القرص: %s" % human(model.get("size", 0)))
    say("  المشغّل: llama.cpp %s (%s)" % (runner.get("tag", "؟"), runner.get("asset", "؟")))
    gpu = data.get("gpu") or {}
    if gpu.get("name"):
        say("  الكارت: %s (%s)، والشغل عليه: %s"
            % (gpu["name"], human(int(gpu.get("vram_mb", 0)) * 1024 * 1024),
               "على الكارت (CUDA)" if gpu.get("offload") else "على المعالج (CPU)"))
    else:
        say("  الكارت: مفيش NVIDIA، فالشغل على المعالج (CPU).")
    say("  المسار: %s" % os.path.dirname(data["model_path"]))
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
    for root, _dirs, files in os.walk(BRAIN_DIR):
        for name in files:
            try:
                size += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    say("  اللي العقل واخد على القرص: %s في %s" % (human(size), BRAIN_DIR))
    say(READONLY_NOTE)
    return 0


# ------------------------------------------------------------------ inference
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
    gpu = (read_json(BRAIN_JSON) or {}).get("gpu") or {}
    ngl = "99" if gpu.get("offload") else "0"
    cmd = [binary, "-m", model_path]
    if passages is not None:
        cmd += ["-sys", SYS_PROMPT]
    cmd += ["-p", user, "-st",
           "-n", str(max_tokens), "-c", str(ctx), "--temp", "0", "-ngl", ngl,
           "--no-warmup", "-t", threads, "--seed", "42"]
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
    text = out.replace("\b", "")
    if "\n> " in text:
        text = text.rsplit("\n> ", 1)[1]
    if "الإجابة:" in text:
        text = text.rsplit("الإجابة:", 1)[1]
    text = re.split(r"\[ Prompt:", text)[0]
    text = re.split(r"\n> ", text)[0]
    answer = text.strip()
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
        say("  %-4s %s (%s)" % (key, spec["file"], spec["params"]))
        say("       الترخيص: %s" % spec["license"])
        say("       التنزيل: %s" % (human(size) if size else "مش معروف دلوقت"))
        if need_ram:
            say("       يحتاج رام: حوالي %s، أو %s على الكارت."
                % (human(need_ram), human(int(size * 1.15))))
        if total_ram and need_ram and need_ram > total_ram:
            say("       على الجهاز ده: مش هيلاقي رام كفاية.")
        elif total_ram and need_ram and need_ram > avail_ram:
            say("       على الجهاز ده: الفاضي دلوقت أقل من كده.")
        say("       %s" % spec.get("tested", ""))
        say("")
    say("تركيب: ain brain setup --model 7b")
    say("الموديل القديم بيتشال بعد ما الجديد يتأكد إنه شغال، مش قبله.")
    say(READONLY_NOTE)
    return 0


def add_subcommands(sub):
    p = sub.add_parser("brain", help="العقل: تنزيل موديل محلي، وحالته")
    p.add_argument("action", nargs="?", default="status", choices=["setup", "status", "catalog"])
    p.add_argument("--model", default="medium", choices=sorted(MODELS))
    p.add_argument("--yes", action="store_true", help="من غير سؤال قبل التنزيل")
    def dispatch(a):
        if a.action == "setup":
            return cmd_setup(a)
        if a.action == "catalog":
            return cmd_catalog(a)
        return cmd_status(a)

    p.set_defaults(func=dispatch)
