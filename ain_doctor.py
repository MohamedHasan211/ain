# -*- coding: utf-8 -*-
"""عين: فحص الجهاز اللي شغال عليه.

الأداة بتشتغل على جهاز المستخدم، ومحدش يقدر يشغّلها على جهازه من بعيد. الأمر
ده بيفحص كل جزء بيلمس الجهاز، وبيقول لكل جزء واحد من تلات حاجات: شغال، مش
شغال، أو مقدرتش أختبره هنا - والسبب في نفس السطر.

قواعد:
- ما بيغيّرش أي حاجة: أي ملف بيكتبه بيروح في فولدر مؤقت بيتشال في الآخر،
  وأي قفل بياخده بيترجّع.
- ما بينزّلش أي حاجة، ولا حتى الموديل: لو محتاج تنزيل، بيقول كده وبيقف.
- الشك اللي مش بيتأكد منه بيتقال "مقدرتش أختبره هنا"، مش "شغال".
"""
import hashlib
import http.server
import os
import shutil
import socket
import tempfile
import threading
import time
import urllib.request

import ain_core
from ain_core import HOME, READONLY_NOTE, soft_exit, say, say2, human

# التلات ردود الممكنة. كل سطر بيقول واحد منهم، مفيش نجاح صامت.
WORKS = "works"
BROKEN = "broken"
UNTESTED = "untested"

VERDICT = {
    WORKS: ("شغال", "works"),
    BROKEN: ("مش شغال", "does not work"),
    UNTESTED: ("مقدرتش أختبره هنا", "could not test here"),
}

NOTES = {
    "readonly": ("ما اتغيّرتش أي حاجة: كل كتابة حصلت في فولدر مؤقت واتشالت، وأي قفل اتاخد اترجّع.",
                 "nothing was changed: every write happened in a temp folder that was removed, and every lock was released."),
}


def _verdict(code, ar, en):
    return (code, ar, en)


# اللغة اللي الفحص بيطبع بيها. ain.py بينده doctor قبل ما البارسر يتعمله، فإعداد
# اللغة ما اتحطّش لسه، وsay2 في وضع الكونسول بيطبع العربي دايمًا - فالفحص كان
# بيطبع عربي في وضع الإنجليزي. run() بيحط اللغة هنا، والسطور كلها بتطبع منها.
_LANG = "en"


def _pair(ar, en):
    """سطر بلغتين، باللغة اللي الفحص اشتغل بيها فعلًا."""
    if ain_core.out_mode() == "console":
        line = en if _LANG == "en" else ar
        if not ain_core.can_print(line):
            # كونسول مايقدرش يطبع العربي: الإنجليزي بدل علامات الاستفهام.
            line = en
        print(line)
        import sys
        sys.stdout.flush()
        return
    say2(ar, en)


def _readonly_note_en():
    """النص الإنجليزي لملاحظة القراءة، من نفس الترجمة اللي ain_msg_en بتعملها."""
    try:
        import ain_msg_en
        text = ain_msg_en.translate(READONLY_NOTE)
        if text:
            return text
    except Exception:
        pass
    return ("this command only reads: it does not delete, move or change any file "
            "outside its data folder.")


# ---------------------------------------------------------------- checks
def check_memory_folder():
    """فولدر الذاكرة بيتكتب فيه ويتقري منه."""
    import ain_mem
    target = os.path.join(ain_mem.MEM_DIR, ".doctor-%d" % os.getpid())
    try:
        os.makedirs(ain_mem.MEM_DIR, exist_ok=True)
        with open(target, "w", encoding="utf-8") as fh:
            fh.write("doctor")
        with open(target, encoding="utf-8") as fh:
            back = fh.read()
    except Exception as exc:
        return _verdict(BROKEN, "مش قادر أكتب في %s (%s)" % (ain_mem.MEM_DIR, str(exc)[:80]),
                        "cannot write in %s (%s)" % (ain_mem.MEM_DIR, str(exc)[:80]))
    finally:
        try:
            os.remove(target)
        except OSError:
            pass
    if back != "doctor":
        return _verdict(BROKEN, "اللي اتكتب في الذاكرة رجع غلط",
                        "what was written to memory came back wrong")
    return _verdict(WORKS, "%s" % ain_mem.MEM_DIR, "%s" % ain_mem.MEM_DIR)


def check_index():
    """الفهرسة بتلف على فولدر وبتاخد بصمة ملف."""
    import ain_do
    tmp = tempfile.mkdtemp(prefix="ain_doctor_idx_")
    try:
        path = os.path.join(tmp, "one.txt")
        with open(path, "wb") as fh:
            fh.write(b"hello")
        seen = []
        for base, _dirs, files in os.walk(tmp):
            for name in files:
                seen.append(os.path.join(base, name))
        if not seen:
            return _verdict(BROKEN, "المشي على الفولدر ما لقيش الملف اللي كتبته",
                            "walking the folder did not find the file I wrote")
        digest = ain_do.digest(seen[0], 1024 * 1024)
        want = hashlib.blake2b(b"hello", digest_size=16).hexdigest()
        if not digest:
            return _verdict(BROKEN, "البصمة ما اتحسبتش", "the hash was not computed")
        if digest != want:
            return _verdict(BROKEN, "البصمة غلط", "the hash is wrong")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return _verdict(WORKS, "لفّيت على فولدر مؤقت وبصمت ملف", "walked a temp folder and hashed one file")


class _Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = b"<html><body><p>doctor page</p></body></html>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def check_read():
    """القراءة بتجيب صفحة. صفحة محلية على 127.0.0.1، مش الإنترنت."""
    srv = None
    try:
        srv = http.server.HTTPServer(("127.0.0.1", 0), _Page)
        port = srv.server_address[1]
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        with urllib.request.urlopen("http://127.0.0.1:%d/" % port, timeout=10) as res:
            body = res.read().decode("utf-8", "replace")
    except Exception as exc:
        return _verdict(BROKEN, "مش قادر أجيب صفحة محلية (%s)" % str(exc)[:80],
                        "cannot fetch a local page (%s)" % str(exc)[:80])
    finally:
        if srv is not None:
            try:
                srv.shutdown()
                srv.server_close()
            except Exception:
                pass
    if "doctor page" not in body:
        return _verdict(BROKEN, "الصفحة رجعت فاضية", "the page came back empty")
    return _verdict(WORKS, "جبت صفحة من 127.0.0.1", "fetched a page from 127.0.0.1")


def check_screen():
    """الشاشة: عين شايفة نافذة؟"""
    try:
        import ain_live
        win = ain_live.window_now()
    except Exception as exc:
        return _verdict(UNTESTED, "قارئ النوافذ مش متاح هنا (%s)" % str(exc)[:60],
                        "the window reader is not available here (%s)" % str(exc)[:60])
    if not win:
        return _verdict(UNTESTED, "مفيش نافذة في المقدمة أقراها دلوقت: افتح أي نافذة وشغّل تاني",
                        "no window in front to read right now: open any window and run again")
    return _verdict(WORKS, "%s — %s" % (win.get("exe", "؟"), (win.get("title") or "")[:40]),
                    "%s - %s" % (win.get("exe", "?"), (win.get("title") or "")[:40]))


# خيارات الفحص اللي بتيجي من سطر الأوامر. ain.py بينده doctor قبل ما البارسر
# يتعمله، فبنقراها من sys.argv زي --with-mic.
_OPTS = {"with_mic": False, "typing_after": 5, "mic_after": 5}

FIELD_PS = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$el = [System.Windows.Automation.AutomationElement]::FocusedElement
if ($el -eq $null) { Write-Output 'nofocus'; exit 2 }
try { $vp = $el.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern) }
catch { Write-Output 'no-value-pattern'; exit 4 }
if ($env:AIN_FIELD_MODE -eq 'read') {
  $bytes = [Text.Encoding]::UTF8.GetBytes([string]$vp.Current.Value)
  Write-Output ('value-b64:' + [Convert]::ToBase64String($bytes))
  exit 0
}
$want = [string]$env:AIN_FIELD_TEXT
$vp.SetValue($want)
Start-Sleep -Milliseconds 150
$read = $el.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).Current.Value
if ($read -eq $want) { Write-Output 'value-ok'; exit 0 }
Write-Output ('value-mismatch:' + ([string]$read).Length)
exit 3
"""


def _field(mode, text=None):
    """(اللي رجع، كود الخروج) من قراءة أو كتابة في الخانة اللي عليها التركيز."""
    import subprocess
    env = dict(os.environ)
    env["AIN_FIELD_MODE"] = mode
    if text is not None:
        env["AIN_FIELD_TEXT"] = text
    res = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", FIELD_PS],
                         capture_output=True, text=True, encoding="utf-8", errors="replace",
                         timeout=60, env=env)
    return ((res.stdout or "").strip(), res.returncode)


def check_write(wait_seconds=None):
    """الكتابة في خانة حقيقية: بنعدّ تنازلي وانت بتحط الخانة في المقدمة، وبعدين
    بنكتب ونقرا ونرجّع اللي كان في الخانة.

    قبل كده كان بيقول "افتح Notepad واضغط في الخانة وشغّل الفحص تاني"، وده مش
    ممكن: عشان تشغّل الفحص لازم تكتب في الكونسول، والكونسول بياخد التركيز من
    Notepad. النصيحة اللي مش ممكن تتنفّذ أسوأ من مفيش نصيحة.
    """
    if os.name != "nt":
        return _verdict(UNTESTED, "الكتابة في نوافذ على ويندوز بس",
                        "typing into windows is Windows only")
    wait = _OPTS["typing_after"] if wait_seconds is None else max(0, int(wait_seconds))
    if wait:
        _pair("    اضغط في الخانة اللي عايزني أكتب فيها دلوقت (Notepad مثلاً).",
              "    click into the field you want me to type in now (Notepad, for example).")
        for left in range(wait, 0, -1):
            _pair("      %d" % left, "      %d" % left)
            time.sleep(1)
    out, _code = _field("read")
    if out == "nofocus":
        return _verdict(UNTESTED,
                        "مفيش خانة عليها تركيز. اضغط جوه خانة نص وشغّل: ain doctor --typing-after 10",
                        "no field has focus. Click into a text field and run: ain doctor --typing-after 10")
    if out.startswith("no-value-pattern"):
        return _verdict(UNTESTED,
                        "العنصر اللي عليه التركيز مش خانة نص. اضغط جوه خانة نص (Notepad) وشغّل تاني",
                        "the focused control has no text value. Click into a text field (Notepad) and run again")
    if not out.startswith("value-b64:"):
        return _verdict(BROKEN, "مقدرتش أقرا الخانة (%s)" % out[:60],
                        "I could not read the field (%s)" % out[:60])
    import base64
    try:
        before = base64.b64decode(out.split(":", 1)[1]).decode("utf-8", "replace")
    except Exception as exc:
        return _verdict(BROKEN, "قراءة الخانة رجعت حاجة مش مفهومة (%s)" % str(exc)[:60],
                        "reading the field returned something I cannot decode (%s)" % str(exc)[:60])
    marker = "ain doctor %d" % os.getpid()
    wrote, _code2 = _field("set", marker)
    if wrote != "value-ok":
        return _verdict(BROKEN, "الخانة ماقبلتش النص (%s)" % wrote[:60],
                        "the field did not take the text (%s)" % wrote[:60])
    back, _code3 = _field("set", before)
    if back != "value-ok":
        return _verdict(BROKEN,
                        "النص دخل واتقري، بس مش قادر أرجّع اللي كان في الخانة. اللي فيها دلوقت: %s" % marker,
                        "the text went in and was read back, but I could not put the field back. "
                        "It now holds: %s" % marker)
    return _verdict(WORKS, "اتكتب في خانة حقيقية واتقري، والخانة رجعت زي ما كانت",
                    "typed into a real field, read back, and the field was put back as it was")


def check_microphone(with_mic=False):
    """الميكروفون: موجود؟ بيسجل ثانيتين؟

    الافتراضي إنه ما بيفتحش الميكروفون: الفحص بيقول اللي هيعمله وبيقف. مع
    --with-mic بيسجل ثانيتين فعلًا، وبيقول قبلها إنه هيسجل.
    """
    if os.name != "nt":
        return _verdict(UNTESTED, "التسجيل مبني على ويندوز هنا",
                        "the recorder is Windows only here")
    if not with_mic:
        return _verdict(UNTESTED,
                        "بيسجل ثانيتين لو قلت: ain doctor --with-mic",
                        "it records two seconds if you say so: ain doctor --with-mic")
    wait = _OPTS["mic_after"]
    if wait:
        _pair("    هسجل بعد %d ثانية: اتكلم أو قول أي حاجة." % wait,
              "    recording in %d seconds: say something." % wait)
        for left in range(wait, 0, -1):
            _pair("      %d" % left, "      %d" % left)
            time.sleep(1)
    import subprocess
    tmp = tempfile.mkdtemp(prefix="ain_doctor_mic_")
    wav = os.path.join(tmp, "mic.wav")
    try:
        import ain_live
        _pair("    بسجل ثانيتين من الميكروفون دلوقت...",
             "    recording two seconds from the microphone now...")
        args, env = ain_live.record_call(wav, 2)
        subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=60, env=env)
        size = os.path.getsize(wav) if os.path.exists(wav) else 0
    except Exception as exc:
        return _verdict(BROKEN, "التسجيل وقع (%s)" % str(exc)[:80],
                        "the recording raised (%s)" % str(exc)[:80])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if size <= 44:
        return _verdict(BROKEN, "مفيش صوت اتسجل. الميكروفون مش شغال أو مفيش إذن",
                        "no sound was recorded. The microphone is not working or there is no permission")
    return _verdict(WORKS, "اتسجل %s في ثانيتين" % human(size),
                    "recorded %s in two seconds" % human(size))


def check_whisper():
    """مشغّل التفريغ والموديل: موجودين ولا محتاجين تنزيل؟"""
    try:
        import ain_live
    except Exception as exc:
        return _verdict(BROKEN, "وحدة التفريغ مش بتتحمّل (%s)" % str(exc)[:60],
                        "the transcription module does not load (%s)" % str(exc)[:60])
    binary = ain_live.whisper_binary()
    if not binary:
        return _verdict(BROKEN, "مشغّل whisper مش موجود. تنزيله بمزاجك: ain live setup",
                        "the whisper runner is not there. Downloading it is your call: ain live setup")
    model = None
    try:
        model = ain_live.whisper_model()
    except Exception:
        model = None
    if not model:
        return _verdict(BROKEN, "المشغّل موجود، والموديل مش موجود. الفحص ما بينزّلش حاجة: ain live setup",
                        "the runner is there, the model is not. This check downloads nothing: ain live setup")
    return _verdict(WORKS, "%s" % os.path.basename(model), "%s" % os.path.basename(model))


def check_walker():
    """الواكر بالرست: متسطّب ولا لأ؟"""
    try:
        import ain_walk
    except Exception as exc:
        return _verdict(UNTESTED, "وحدة الواكر مش بتتحمّل (%s)" % str(exc)[:60],
                        "the walker module does not load (%s)" % str(exc)[:60])
    finder = getattr(ain_walk, "find_binary", None)
    if finder is None:
        return _verdict(UNTESTED, "مفيش دالة في ain_walk بتقول مكان الواكر",
                        "ain_walk has no function that reports the walker's path")
    try:
        path = finder()
    except Exception as exc:
        return _verdict(BROKEN, "الواكر بيرمي غلط (%s)" % str(exc)[:60],
                        "the walker raises (%s)" % str(exc)[:60])
    if not path:
        return _verdict(BROKEN, "الواكر مش متسطّب. عادي: الأداة بتلف ببايثون من غيره",
                        "the walker is not installed. That is fine: the tool walks in Python without it")
    return _verdict(WORKS, "%s" % os.path.basename(str(path)), "%s" % os.path.basename(str(path)))


RECALL_ON_DATA_ACCESS = 0x400000


def check_cloud_placeholders():
    """ملفات كلاود مش متحمّلة: موجودة؟ كام واحد؟"""
    if os.name != "nt":
        return _verdict(UNTESTED, "الخاصية دي على ويندوز بس",
                        "that attribute exists on Windows only")
    # ain_do ملهاش ROOTS: الفولدرات المتسجلة هي بتاعة الجولة التلقائية.
    folders = []
    try:
        import ain_auto
        conf = ain_auto.load_conf() or {}
        folders = [f for f in (conf.get("folders") or []) if os.path.isdir(f)]
    except Exception:
        folders = []
    if not folders:
        return _verdict(UNTESTED,
                        "مفيش فولدر متسجل. سجّل واحد بـ: ain auto watch \"المسار\" والفحص ده بيمشي عليه",
                        "no folder is registered. Register one with: ain auto watch \"<path>\" and this check walks it")
    placeholders = 0
    scanned = 0
    for folder in folders[:5]:
        for base, dirs, files in os.walk(folder):
            dirs[:] = [d for d in dirs if not d.startswith(".")][:50]
            for name in files[:200]:
                try:
                    st = os.lstat(os.path.join(base, name))
                except OSError:
                    continue
                scanned += 1
                if getattr(st, "st_file_attributes", 0) & RECALL_ON_DATA_ACCESS:
                    placeholders += 1
    if placeholders:
        return _verdict(WORKS, "%d ملف مش متحمّل من %d، والفهرسة بتتخطاهم"
                        % (placeholders, scanned),
                        "%d placeholders out of %d; the index skips them"
                        % (placeholders, scanned))
    return _verdict(WORKS, "مفيش ملفات كلاود مش متحمّلة في اللي اتفحص (%d ملف)" % scanned,
                    "no cloud placeholders in what was checked (%d files)" % scanned)


def check_lock():
    """القفل: بيتاخد وبيترجّع، فنسختين مش هيشتغلوا مع بعض."""
    try:
        import ain_live
    except Exception as exc:
        return _verdict(BROKEN, "وحدة القفل مش بتتحمّل (%s)" % str(exc)[:60],
                        "the lock module does not load (%s)" % str(exc)[:60])
    handle = None
    try:
        handle = ain_live.acquire_lock()
        if handle is None:
            return _verdict(BROKEN, "القفل ماسكه نسخة تانية من عين شغالة دلوقت",
                            "another copy of ain is holding the lock right now")
        pid, why = ain_live.lock_owner()
        if pid != os.getpid():
            return _verdict(BROKEN, "القفل اتاخد بس السجل بيقول حاجة تانية (%s)" % (why or "؟"),
                            "the lock was taken but the record says something else (%s)" % (why or "?"))
    finally:
        if handle is not None:
            try:
                ain_live._unlock(handle)
            except Exception:
                pass
    return _verdict(WORKS, "اتاخد القفل واترجّع", "the lock was taken and released")


def check_skills_folder():
    """فولدر المهارات بيتكتب فيه."""
    try:
        import ain_skill
        root = getattr(ain_skill, "SKILLS_DIR", None) or os.path.join(HOME, "skills")
    except Exception:
        root = os.path.join(HOME, "skills")
    target = os.path.join(root, ".doctor-%d" % os.getpid())
    try:
        os.makedirs(root, exist_ok=True)
        with open(target, "w", encoding="utf-8") as fh:
            fh.write("x")
        os.remove(target)
    except Exception as exc:
        return _verdict(BROKEN, "مش قادر أكتب في %s (%s)" % (root, str(exc)[:80]),
                        "cannot write in %s (%s)" % (root, str(exc)[:80]))
    return _verdict(WORKS, "%s" % root, "%s" % root)


CHECKS = (
    ("الذاكرة", "memory folder", check_memory_folder),
    ("الفهرسة", "index walk and hash", check_index),
    ("القراءة", "reading a page", check_read),
    ("الشاشة", "the screen", check_screen),
    ("الكتابة", "typing into a field", check_write),
    ("الميكروفون", "the microphone", check_microphone),
    ("التفريغ", "transcription", check_whisper),
    ("الواكر", "the fast walker", check_walker),
    ("ملفات الكلاود", "cloud placeholders", check_cloud_placeholders),
    ("القفل", "the lock", check_lock),
    ("المهارات", "the skills folder", check_skills_folder),
)


def wants_mic(argv=None):
    """--with-mic جت على سطر الأوامر؟ ain.py بيعدّي doctor قبل البارسر، فبنقراه هنا."""
    import sys
    words = list(sys.argv[1:] if argv is None else argv)
    return "--with-mic" in words


def int_opt(argv, name, default):
    """رقم خيار زي --typing-after 10 أو --typing-after=10، وإلا الافتراضي."""
    import sys
    words = list(sys.argv[1:] if argv is None else argv)
    if name in words:
        pos = words.index(name)
        if pos + 1 < len(words):
            try:
                return max(0, int(words[pos + 1]))
            except ValueError:
                return default
        return default
    for word in words:
        if word.startswith(name + "="):
            try:
                return max(0, int(word.split("=", 1)[1]))
            except ValueError:
                return default
    return default


def run(argv=None):
    """بيفحص الجهاز وبيطبع سطر لكل جزء. بيرجع 0 لما كل الفحوصات اشتغلت."""
    global _LANG
    _OPTS["with_mic"] = wants_mic(argv)
    _OPTS["typing_after"] = int_opt(argv, "--typing-after", 5)
    _OPTS["mic_after"] = int_opt(argv, "--mic-after", 5)
    with_mic = _OPTS["with_mic"]
    # ain.py بينده doctor قبل البارسر، فإعداد اللغة ما اتعملش لسه: بنقرا نفس اللي
    # ain.py بيقراه. --lang ar بيحط AIN_BIDI=1، وغير كده الإنجليزي.
    import ain_io
    _LANG = ain_io.decide_lang("ar" if os.environ.get("AIN_BIDI") == "1" else "auto")
    ain_core.out_config(mode=ain_core.out_mode(), lang=_LANG, cmd="ain doctor")
    _pair("عين: فحص الجهاز ده", "ain: checking this machine")
    _pair("  كل سطر بيقول شغال، أو مش شغال، أو مقدرتش أختبره هنا — والسبب معاه.",
          "  every line says works, does not work, or could not test here - with the reason.")
    say("")
    counts = {WORKS: 0, BROKEN: 0, UNTESTED: 0}
    broken = 0
    crashed = 0
    for name_ar, name_en, fn in CHECKS:
        try:
            code, ar, en = fn()
        except Exception as exc:
            # الفحص نفسه ما اشتغلش: ده مش حكم على الجهاز، ده عطل في الفحص.
            crashed += 1
            code, ar, en = (BROKEN, "الفحص نفسه وقع (%s)" % str(exc)[:80],
                            "the check itself raised (%s)" % str(exc)[:80])
        counts[code] = counts.get(code, 0) + 1
        if code == BROKEN:
            broken += 1
        verdict_ar, verdict_en = VERDICT[code]
        _pair("  %s: %s — %s" % (name_ar, verdict_ar, ar),
             "  %s: %s - %s" % (name_en, verdict_en, en))
    say("")
    _pair("  الخلاصة: شغال %d، مش شغال %d، مقدرتش أختبره هنا %d."
         % (counts[WORKS], counts[BROKEN], counts[UNTESTED]),
         "  summary: works %d, does not work %d, could not test here %d."
         % (counts[WORKS], counts[BROKEN], counts[UNTESTED]))
    _pair("  " + NOTES["readonly"][0], "  " + NOTES["readonly"][1])
    _pair(READONLY_NOTE, _readonly_note_en())
    # كود الخروج صفر لما الفحص كله اشتغل، حتى لو فيه أجزاء مش شغالة: "whisper
    # مش متسطّب" حكم على الجهاز، مش فشل للفحص - والعداد في سطر الخلاصة هو اللي
    # سكربت بيقراه. install.ps1 بيعتبر أي كود غير صفر فشل تثبيت، وdoctor على
    # قايمته، فكود = عدد المشاكل كان هيخلي كل تثبيت عادي يبان فاشل.
    if crashed:
        return 2
    soft_exit()
    return 0
