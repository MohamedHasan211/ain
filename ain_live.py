#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""عين (ain) - اللي صاحي طول ما الجهاز شغال.

عملية واحدة بتشتغل في الخلفية وهي مفتوحة:
- بتقرا عنوان النافذة اللي إنت شغال فيها، ونصها عن طريق UI Automation.
- بتسمع الكلام، بتفرّغه على الجهاز (whisper.cpp)، وبتكتب النص.
- بتكتب كل حاجة في لوج بالتاريخ والوقت، فتقدر تسأل: «كنت بعمل ايه الساعة ٤؟»

كله على الجهاز: مفيش أي حاجة بتطلع بره.
ما بيمسحش، وما بينقلش، وما بيفتح ملفاتك، وما بيلمس أي حساب، وما بيصرفش فلوس.
بيتوقف بأمر واحد: ain live stop
"""

import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
from datetime import datetime, timedelta

from ain_core import (
    open_out,
    VERSION,
    HOME,
    human,
    files_word,
    dirs_word,
    elapsed_word,
    dt,
    ago,
    say,
    say2,
    read_json,
    write_json,
    guard_write,
)

LIVE_DIR = os.path.join(HOME, "live")
STATE_PATH = os.path.join(LIVE_DIR, "state.json")
PID_PATH = os.path.join(LIVE_DIR, "live.pid")
COST_PATH = os.path.join(LIVE_DIR, "cost.json")
LOCK_PORT = 47831  # قفل بسيط: لو البورت ده مشغول، يبقى العملية شغالة

DEFAULTS = {
    "window_secs": 5,        # كل قد إيه يقرا عنوان النافذة
    "uia_secs": 20,          # كل قد إيه يقرا نص النافذة (أغلى)
    "audio": True,           # يسمع ويفرّغ
    "audio_chunk_secs": 30,  # طول قطعة التسجيل
    "keep_days": 30,         # بعد كده اللوج اليومي بيتقفل ومش بيتلمس
    "log_cap_mb": 200,       # لو اليوم وصل لكده، بيوقف الصوت ويقول
    "whisper_model": "ggml-base.bin",
    "whisper_lang": "ar",
}

NOTE_LIVE = ("كل حاجة على الجهاز: مفيش أي حاجة بتطلع منه. "
             "ما بيمسحش، وما بينقلش، وما بيلمس أي حساب، وما بيصرفش فلوس. "
             "بيتوقف بـ: ain live stop")


# ------------------------------------------------------------------ paths
def live_dir():
    os.makedirs(LIVE_DIR, exist_ok=True)
    return LIVE_DIR


def log_path(day=None):
    day = day or datetime.now().strftime("%Y-%m-%d")
    return os.path.join(live_dir(), "log-%s.jsonl" % day)


def load_state():
    st = read_json(STATE_PATH, {}) or {}
    for key, value in DEFAULTS.items():
        st.setdefault(key, value)
    return st


def save_state(st):
    write_json(STATE_PATH, st)


def append(event):
    guard_write(log_path())
    event.setdefault("t", time.time())
    event.setdefault("at", datetime.fromtimestamp(event["t"]).strftime("%H:%M:%S"))
    with open_out(log_path(), "a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")
        f.flush()


def read_day(day=None):
    path = log_path(day)
    rows = []
    if not os.path.isfile(path):
        return rows
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except Exception:
                continue
    return rows


# ------------------------------------------------------------------ lock
def _lock_handle():
    return os.path.join(HOME, "live.lock")


def _record_handle():
    """ملف تاني لبيانات المالك: قفل ويندوز إجباري، فمينفعش نقرا من الملف المقفول."""
    return os.path.join(HOME, "live.json")


_HELD = {"handle": None}


def _try_lock(path):
    """يحاول ياخد قفل الملف. بيرجع المقبض لو نجح، أو None لو حد تاني ماسكه.

    قبل كده القفل كان TCP: is_running() بتعمل connect ومفيش حد بيقبل، فالطابور
    بيمتلي وأول فحص بيقول شغال والباقي بيقول مش شغال.
    """
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fh = open(path, "a+b")
    try:
        if fh.seek(0, os.SEEK_END) == 0:
            # على ويندوز القفل على بايت مش موجود مايتمسكش: بنكتب بايت الأول.
            fh.write(b"\0")
            fh.flush()
        fh.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fh
    except OSError:
        try:
            fh.close()
        except Exception:
            pass
        return None


def is_running():
    """شغال؟ بنحاول ناخد القفل: لو مقدرناش، يبقى حد ماسكه."""
    if _HELD["handle"] is not None:
        return True
    path = _lock_handle()
    if not os.path.exists(path):
        return False
    handle = _try_lock(path)
    if handle is None:
        return True
    try:
        _unlock(handle)
    finally:
        pass
    return False


def _unlock(handle):
    if _HELD["handle"] is handle:
        _HELD["handle"] = None
    try:
        os.remove(_record_handle())
    except OSError:
        pass
    try:
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except Exception:
        pass
    try:
        handle.close()
    except Exception:
        pass


def acquire_lock():
    """بياخد قفل الملف ويكتب الـpid جواه. المقبض لازم يفضل مفتوح."""
    if _HELD["handle"] is not None:
        # نفس العملية: قفل ويندوز مايتعارضش مع نفسه، فبنسجّل إننا ماسكينه.
        return None
    handle = _try_lock(_lock_handle())
    if handle is None:
        return None
    _HELD["handle"] = handle
    record = {"pid": os.getpid(), "ain": os.path.abspath(sys.argv[0]),
              "home": os.path.abspath(HOME), "started": time.time()}
    try:
        with open(_record_handle(), "w", encoding="utf-8") as fh:
            json.dump(record, fh)
    except Exception:
        pass
    return handle


def read_lock_record():
    """اللي مكتوب في ملف القفل: pid، أمر عين اللي شغال، فولدر البيانات، وقت البدء."""
    try:
        with open(_record_handle(), "rb") as fh:
            raw = fh.read().strip()
        if not raw:
            return None
        try:
            record = json.loads(raw.decode("utf-8", "replace"))
        except Exception:
            # نسخة قديمة كانت بتكتب الـpid لوحده
            return {"pid": int(raw.decode("ascii", "ignore") or 0)}
        return record if isinstance(record, dict) else None
    except Exception:
        return None


def _pid_alive(pid):
    try:
        if os.name == "nt":
            res = subprocess.run(["tasklist", "/FI", "PID eq %d" % pid, "/FO", "CSV", "/NH"],
                                 capture_output=True, text=True, encoding="utf-8", errors="replace")
            return str(pid) in (res.stdout or "")
        os.kill(pid, 0)
        return True
    except Exception:
        return False


def _cmdline_args(cmdline):
    """أجزاء سطر الأمر ككلمات، واللي بين علامتين تنصيص بيفضل كلمة واحدة.

    قبل كده كان بيقسم على أي مسافة، فمسار فيه مسافة (C:\\Users\\Mohammed Hassan\\...)
    كان بيتقطع نصين، ومفيش حاجة بتساوي المسار الكامل — فالقفل كان بيتقال عليه
    "مش نسخة عين" على أي جهاز اسم المستخدم فيه مسافة.
    """
    words, cur, quoted = [], [], False
    for ch in cmdline or "":
        if ch == '"':
            quoted = not quoted
            cur.append(ch)
        elif ch in " \t\r\n\0" and not quoted:
            if cur:
                words.append("".join(cur))
                cur = []
        else:
            cur.append(ch)
    if cur:
        words.append("".join(cur))
    return words


def _unquote(word):
    word = (word or "").strip()
    if len(word) >= 2 and word[0] == '"' and word[-1] == '"':
        return word[1:-1]
    return word


def _same_path(a, b):
    """نفس الملف؟ بنقارن المسار النهائي، مش النص.

    realpath بيحل الاسم القصير (8.3) والرابط، وnormcase بيوحّد الحالة على
    ويندوز، فـC:\\PROGRA~1\\ain و C:\\Program Files\\ain يبقوا واحد.
    """
    if not a or not b:
        return False
    try:
        left = os.path.normcase(os.path.realpath(os.path.abspath(a)))
        right = os.path.normcase(os.path.realpath(os.path.abspath(b)))
        return left == right
    except Exception:
        return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _is_the_recorded_ain(cmdline, entry):
    """هل العملية دي هي نفس ain اللي في السجل بالظبط؟

    قبل كده كان الفحص «كلمة ain موجودة في سطر الأمر»، وأي عملية اسمها فيه
    «ain» أو مسارها فيه «main» كانت بتعدي الفحص وتتقتل. دلوقتي المسار الكامل
    المسجّل لازم يكون واحد من كلمات سطر الأمر بالظبط.
    """
    if not entry:
        return False
    for arg in _cmdline_args(cmdline):
        if _same_path(_unquote(arg), entry):
            return True
    return False


def lock_owner():
    """(الـpid, سبب). السبب فاضي لو مالك القفل اتأكد إنه عين، وإلا بيقول ليه لأ."""
    record = read_lock_record()
    if not record:
        return None, "no lock record"
    pid = record.get("pid")
    if not pid:
        return None, "the lock record has no pid"
    if not _pid_alive(pid):
        return None, "the recorded process is not running (stale lock)"
    if os.name == "nt":
        cmdline = _win_cmdline(pid)
        if cmdline is None:
            return None, "could not read the recorded process command line"
    else:
        try:
            with open("/proc/%d/cmdline" % pid, "rb") as fh:
                cmdline = fh.read().decode("utf-8", "replace")
        except Exception:
            return None, "could not read the recorded process"
    entry = record.get("ain") or ""
    if not _is_the_recorded_ain(cmdline, entry):
        return None, "the recorded process is not the ain copy in the record"
    return pid, ""


# ------------------------------------------------------------------ window (cheap)
def window_now():
    """عنوان النافذة والبرنامج. على ويندوز بس، ومن غير أي مكتبة."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    title = buf.value.strip()

    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    exe = ""
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if handle:
        try:
            size = wintypes.DWORD(1024)
            path_buf = ctypes.create_unicode_buffer(1024)
            if kernel32.QueryFullProcessImageNameW(handle, 0, path_buf, ctypes.byref(size)):
                exe = os.path.basename(path_buf.value)
        finally:
            kernel32.CloseHandle(handle)
    return {"title": title, "exe": exe, "pid": int(pid.value), "hwnd": int(hwnd)}


# ------------------------------------------------------------------ UIA text (via powershell, one long-lived process)
UIA_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$prev = ''
while ($true) {
  try {
    $el = [System.Windows.Automation.AutomationElement]::FocusedElement
    $walk = $el
    $name = ''
    for ($i = 0; $i -lt 6 -and $walk -ne $null; $i++) {
      if ($walk.Current.Name) { $name = $walk.Current.Name; break }
      $walk = [System.Windows.Automation.TreeWalker]::ControlViewWalker.GetParent($walk)
    }
    # نافذة المقدمة: بنطلع من العنصر اللي عليه التركيز لحد أعلى أب من نوع Window.
    $top = $el
    $window = ''
    for ($i = 0; $i -lt 12 -and $top -ne $null; $i++) {
      $parent = [System.Windows.Automation.TreeWalker]::ControlViewWalker.GetParent($top)
      if ($parent -eq $null) { break }
      $top = $parent
      if ($top.Current.ControlType -eq [System.Windows.Automation.ControlType]::Window) { $window = $top.Current.Name; break }
    }
    $text = ''
    try {
      $cond = New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ControlTypeProperty, [System.Windows.Automation.ControlType]::Document)
      # النص من نافذة المقدمة بس. قبل كده كان بيخد أول Document على الديسكتوب كله،
      # فكان بيسجّل نص نافذة تانية مع اسم العنصر اللي عليه التركيز.
      $doc = $null
      if ($el.Current.ControlType -eq [System.Windows.Automation.ControlType]::Document) { $doc = $el }
      if ($doc -eq $null -and $top -ne $null) { $doc = $top.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $cond) }
      if ($doc -ne $null) {
        $tp = $doc.GetCurrentPattern([System.Windows.Automation.TextPattern]::Pattern)
        if ($tp -ne $null) { $text = $tp.DocumentRange.GetText(1200) }
      }
    } catch { }
    $line = @{ name = $name; window = $window; type = $el.Current.ControlType.ProgrammaticName; text = $text } | ConvertTo-Json -Compress
    if ($line -ne $prev) { Write-Output $line; [Console]::Out.Flush(); $prev = $line }
  } catch {
    Write-Output (@{ error = $_.Exception.Message } | ConvertTo-Json -Compress); [Console]::Out.Flush()
  }
  Start-Sleep -Milliseconds 1500
}
"""


class UiaReader:
    """بيقرا نص النافذة من ويندوز عن طريق PowerShell واحد شغال طول الوقت."""

    def __init__(self):
        self.proc = None
        self.error = None

    def start(self):
        if os.name != "nt":
            self.error = "UI Automation على ويندوز بس"
            return False
        try:
            self.proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", UIA_SCRIPT],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, encoding="utf-8", errors="replace", bufsize=1)
            return True
        except Exception as exc:
            self.error = str(exc)
            return False

    def read(self):
        if not self.proc or self.proc.poll() is not None:
            return None
        # قراءة غير حاجزة: لو مفيش سطر جاهز، بنرجع فاضي
        try:
            import select
            ready, _, _ = select.select([self.proc.stdout], [], [], 0)
            if not ready:
                return None
            line = self.proc.stdout.readline()
            if not line:
                return None
            return json.loads(line)
        except Exception:
            return None

    def stop(self):
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=5)
            except Exception:
                self.proc.kill()


# ------------------------------------------------------------------ audio
WHISPER_NAMES = ("whisper-cli.exe", "main.exe", "whisper-cli", "main")


def whisper_binary():
    """المشغّل اللي بيتشغّل فعلًا: فولدر runner الأول، وبعده الملفات القديمة.

    قبل كده كان بيمشي على الفولدر من فوق وبياخد أول حاجة يلاقيها، فجهاز اتسطب
    على النظام القديم (المشغّل في وش الفولدر) كان بيفضل يشغّل القديم، والجديد
    اللي في runner/ مايتستخدمش.
    """
    import ain_brain
    root = os.path.join(ain_brain.brain_dir(), "whisper")
    runner_root = os.path.join(root, "runner")
    for base, _dirs, files in os.walk(runner_root):
        for name in files:
            if name in WHISPER_NAMES:
                return os.path.join(base, name)
    for base, dirs, files in os.walk(root):
        # runner/ اتشال فوق خلاص، مش بنرجعله
        dirs[:] = [d for d in dirs if os.path.join(base, d) != runner_root]
        for name in files:
            if name in WHISPER_NAMES:
                return os.path.join(base, name)
    return None


def whisper_lang():
    """لغة التفريغ. الافتراضي عربي زي ما كان، بس بقى متسجل في الحالة وبيتغير.

    قبل كده كانت `-l ar` مكتوبة جوه الأمر، فمكانش فيه طريقة تفرّغ كلام إنجليزي بشكل صح.
    """
    st = load_state()
    return (st.get("whisper_lang") or DEFAULTS["whisper_lang"]).strip() or DEFAULTS["whisper_lang"]


def whisper_cmd(binary, model, wav, lang=None):
    """أمر whisper.cpp باللغة اللي متسجلة (أو auto للكشف التلقائي)."""
    return [binary, "-m", model, "-f", wav, "-l", lang or whisper_lang(), "-nt", "--no-prints"]


def whisper_model():
    """الموديل اللي اتسطب فعلاً، مش الافتراضي دايمًا."""
    import ain_brain
    st = load_state()
    name = st.get("whisper_model") or DEFAULTS["whisper_model"]
    return os.path.join(ain_brain.brain_dir(), "whisper", name)


RECORD_SCRIPT = r"""
# F89: المسار والمدة بييجوا من البيئة. أي حاجة بعد -Command بتتحسب جزء من نص
# الأمر، فـparam() مايتعباش و$Out كان بيبقى فاضي فمفيش WAV بيتكتب.
$Out = $env:AIN_REC_OUT
$Seconds = 30
if ($env:AIN_REC_SECONDS) { $Seconds = [int]$env:AIN_REC_SECONDS }
if (-not $Out) { Write-Error 'no output path'; exit 2 }
$ErrorActionPreference = 'Stop'
Add-Type -TypeDefinition @"
using System;
using System.IO;
using System.Runtime.InteropServices;
public class Rec {
  [DllImport("winmm.dll")] public static extern int waveInGetNumDevs();
  [DllImport("winmm.dll")] public static extern int waveInOpen(out IntPtr h, int id, ref WAVEFORMATEX f, IntPtr cb, IntPtr inst, int flags);
  [DllImport("winmm.dll")] public static extern int waveInPrepareHeader(IntPtr h, IntPtr hdr, int size);
  [DllImport("winmm.dll")] public static extern int waveInAddBuffer(IntPtr h, IntPtr hdr, int size);
  [DllImport("winmm.dll")] public static extern int waveInStart(IntPtr h);
  [DllImport("winmm.dll")] public static extern int waveInStop(IntPtr h);
  [DllImport("winmm.dll")] public static extern int waveInClose(IntPtr h);
  [StructLayout(LayoutKind.Sequential)] public struct WAVEFORMATEX { public ushort wFormatTag, nChannels; public uint nSamplesPerSec, nAvgBytesPerSec; public ushort nBlockAlign, wBitsPerSample, cbSize; }
  public static void Record(string path, int seconds) {
    var fmt = new WAVEFORMATEX(); fmt.wFormatTag = 1; fmt.nChannels = 1; fmt.nSamplesPerSec = 16000; fmt.wBitsPerSample = 16;
    fmt.nBlockAlign = (ushort)(fmt.nChannels * fmt.wBitsPerSample / 8); fmt.nAvgBytesPerSec = fmt.nSamplesPerSec * fmt.nBlockAlign;
    IntPtr h;
    if (waveInOpen(out h, 0, ref fmt, IntPtr.Zero, IntPtr.Zero, 0) != 0) throw new Exception("no microphone");
    int total = fmt.nSamplesPerSec * seconds * fmt.nBlockAlign;
    IntPtr buf = Marshal.AllocHGlobal(total);
    byte[] hdr = new byte[64];
    GCHandle g = GCHandle.Alloc(hdr, GCHandleType.Pinned);
    Marshal.WriteInt32(g.AddrOfPinnedObject(), 0, 0); Marshal.WriteInt32(g.AddrOfPinnedObject(), 4, 0);
    Marshal.WriteInt32(g.AddrOfPinnedObject(), 8, buf.ToInt32()); Marshal.WriteInt32(g.AddrOfPinnedObject(), 12, total);
    waveInPrepareHeader(h, g.AddrOfPinnedObject(), 64);
    waveInAddBuffer(h, g.AddrOfPinnedObject(), 64);
    waveInStart(h);
    System.Threading.Thread.Sleep(seconds * 1000);
    waveInStop(h); waveInClose(h);
    byte[] data = new byte[total]; Marshal.Copy(buf, data, 0, total);
    using (var fs = new FileStream(path, FileMode.Create)) {
      var w = new BinaryWriter(fs);
      w.Write(new char[]{'R','I','F','F'}); w.Write(36 + total); w.Write(new char[]{'W','A','V','E'});
      w.Write(new char[]{'f','m','t',' '}); w.Write(16); w.Write(fmt.wFormatTag); w.Write(fmt.nChannels);
      w.Write(fmt.nSamplesPerSec); w.Write(fmt.nAvgBytesPerSec); w.Write(fmt.nBlockAlign); w.Write(fmt.wBitsPerSample);
      w.Write(new char[]{'d','a','t','a'}); w.Write(total); w.Write(data);
    }
  }
}
"@
[Rec]::Record($Out, $Seconds)
"""


def record_call(wav, seconds):
    """(الأمر، البيئة) لتسجيل قطعة صوت.

    المسار والمدة بيمشوا في البيئة، مش بعد -Command.
    """
    env = dict(os.environ)
    env["AIN_REC_OUT"] = wav
    env["AIN_REC_SECONDS"] = str(int(seconds))
    return (["powershell", "-NoProfile", "-NonInteractive", "-Command", RECORD_SCRIPT], env)


class AudioTap:
    """بيسجّل قطع قصيرة ويفرّغها على الجهاز. لو مفيش مايك أو مشغّل، بيقول وبيقف."""

    def __init__(self, chunk_secs):
        self.chunk_secs = chunk_secs
        self.error = None
        self.ok = False

    def check(self):
        if os.name != "nt":
            self.error = "التسجيل على ويندوز بس"
            return False
        if not whisper_binary():
            self.error = "مشغّل whisper مش متسطّب (شغّل: ain live setup)"
            return False
        if not os.path.isfile(whisper_model()):
            self.error = "موديل whisper مش متسطّب (شغّل: ain live setup)"
            return False
        self.ok = True
        return True

    def chunk(self):
        wav = os.path.join(live_dir(), "chunk.wav")
        try:
            args, env = record_call(wav, self.chunk_secs)
            res = subprocess.run(args, capture_output=True, timeout=self.chunk_secs + 30, env=env)
            if res.returncode != 0 or not os.path.isfile(wav):
                return None, (res.stderr or b"").decode("utf-8", "replace")[:200]
        except Exception as exc:
            return None, str(exc)
        binary = whisper_binary()
        model = whisper_model()
        try:
            out = subprocess.run(whisper_cmd(binary, model, wav),
                                 capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
        except Exception as exc:
            return None, str(exc)
        text = " ".join(line.strip() for line in (out.stdout or "").splitlines() if line.strip())
        try:
            os.remove(wav)
        except OSError:
            pass
        return text, None


# ------------------------------------------------------------------ the loop
def tick(state):
    """تكرار واحد في الحلقة. بيرجع False لو الوقت خلص.

    الجسم هنا مش جوه الحلقة، عشان أي خطأ في تكرار يتلفلف في مكان واحد ويبقى
    للحلقة إنها تسجله وتكمل بدل ما تقف من غير سبب.
    """
    st = state["st"]
    now = time.time()
    if state["args"].seconds and now - state["started"] >= state["args"].seconds:
        return False
    if now - state["last_seen"] >= st["window_secs"]:
        state["last_seen"] = now
        info = window_now()
        if info:
            if not state["last_window"] or info["title"] != state["last_window"]["title"]:
                append({"kind": "window", "title": info["title"], "exe": info["exe"]})
                state["last_window"] = info
                if state["uia_ok"]:
                    state["last_uia"] = 0.0  # نافذة جديدة: اقرا نصها فورًا
    if state["uia_ok"] and now - state["last_uia"] >= st["uia_secs"]:
        state["last_uia"] = now
        data = state["uia"].read()
        if data is None:
            # قارئ بيرجع None على طول معناها إن العملية اللي بيقرا بيها ماتت،
            # مش إن مفيش نص. قبل كده ده كان بيعدّي كأنه «مفيش حاجة» والتسجيل
            # بيقف في السكوت.
            state["dead_reads"] = int(state.get("dead_reads") or 0) + 1
            if state["dead_reads"] >= 3:
                append({"kind": "note", "what": "reader_dead",
                        "why": "the reader returned nothing %d times in a row" % state["dead_reads"]})
                state["uia_ok"] = False
                state["dead_reads"] = 0
        else:
            state["dead_reads"] = 0
        if data and data.get("text"):
            append({"kind": "text", "name": data.get("name", ""),
                    "type": (data.get("type") or "").split(".")[-1],
                    "text": data["text"][:800]})
        elif data and data.get("error"):
            append({"kind": "note", "what": "uia_error", "why": str(data["error"])[:200]})
    if state["audio_ok"] and now - state["last_audio"] >= st["audio_chunk_secs"]:
        state["last_audio"] = now
        text, err = state["audio"].chunk()
        if err:
            append({"kind": "note", "what": "audio_error", "why": err[:200]})
            state["audio_ok"] = False
        elif text:
            append({"kind": "speech", "text": text[:1200], "secs": st["audio_chunk_secs"]})
    size = os.path.getsize(log_path()) if os.path.isfile(log_path()) else 0
    if size > st["log_cap_mb"] * 1024 * 1024 and state["audio_ok"]:
        state["audio_ok"] = False
        append({"kind": "note", "what": "audio_stopped",
                "why": "لوج اليوم وصل %s، فوقفت الصوت ومكمل بالباقي" % human(size)})
    return True


def tick_safely(state):
    """(كمّل؟، رسالة الخطأ أو ""). بيستقبل أي خطأ ويكتبه في اللوج، ومابيرميش."""
    try:
        return tick(state), ""
    except Exception as exc:  # noqa: BLE001 - السبب بيتسجل، والحلقة بتكمل
        why = "%s: %s" % (type(exc).__name__, str(exc)[:200])
        append({"kind": "note", "what": "tick_failed", "why": why,
                "n": int(state.get("failures") or 0) + 1})
        return True, why


def run_loop(args):
    st = load_state()
    lock = acquire_lock()
    if lock is None:
        say("عين شغال خلاص (في عملية تانية). مش هشغّل نسخة كمان.")
        return 2
    with open_out(PID_PATH, "w", encoding="utf-8") as f:
        f.write(str(os.getpid()))
    append({"kind": "start", "version": VERSION, "pid": os.getpid(),
            "window_secs": st["window_secs"], "uia_secs": st["uia_secs"],
            "audio": st["audio"]})
    say("عين صاحي. بيسجّل من دلوقت في: %s" % log_path())
    say("  البص على النافذة كل %d ثانية، ونصها كل %d ثانية." % (st["window_secs"], st["uia_secs"]))
    uia = UiaReader()
    uia_ok = uia.start()
    if not uia_ok:
        append({"kind": "note", "what": "uia_unavailable", "why": uia.error})
        say("  نص النافذة مش متاح (%s). هسجّل العنوان والبرنامج بس." % uia.error)
    audio = AudioTap(st["audio_chunk_secs"])
    audio_ok = st["audio"] and audio.check()
    if st["audio"] and not audio_ok:
        append({"kind": "note", "what": "audio_unavailable", "why": audio.error})
        say("  الصوت مش متاح (%s)." % audio.error)

    state = {"st": st, "args": args, "uia": uia, "uia_ok": uia_ok, "audio": audio,
             "audio_ok": audio_ok, "last_window": None, "last_uia": 0.0,
             "last_audio": 0.0, "last_seen": 0.0, "started": time.time(),
             "restarts": 0, "failures": 0}
    try:
        while True:
            alive, err = tick_safely(state)
            if err:
                # الخطأ اتسجل والسبب مكتوب، والحلقة كمّلت: التسجيل مايقفش في السكوت.
                state["failures"] += 1
                if state["failures"] in (1, 5, 20):
                    say2("  حصل خطأ وأنا بقرا: %s. سجلته، وبكمل." % err[:160],
                         "  something failed while reading: %s. It is logged, and I am carrying on."
                         % err[:160])
                time.sleep(min(5.0, 0.5 * state["failures"]))
                continue
            state["failures"] = 0
            if not state["uia_ok"] and state["restarts"] < 3:
                # القارئ مات (رمى أو رجّع None على طول): بنحاول نبدأه تاني،
                # وبنقول لو مقدرناش.
                state["restarts"] += 1
                fresh = UiaReader()
                state["uia"] = fresh
                state["uia_ok"] = fresh.start()
                append({"kind": "note", "what": "reader_restart",
                        "ok": bool(state["uia_ok"]),
                        "why": "" if state["uia_ok"] else fresh.error,
                        "n": state["restarts"]})
                if not state["uia_ok"]:
                    say2("  القارئ وقف ومقدرتش أشغّله تاني (%s). بسجّل العنوان والبرنامج بس." % fresh.error,
                         "  the reader stopped and I could not start it again (%s). I am logging the window and the program only."
                         % fresh.error)
            if not alive:
                break
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        state["uia"].stop()
        append({"kind": "stop", "seconds": round(time.time() - state["started"], 1)})
        say("عين وقف.")
        lock.close()
        try:
            os.remove(PID_PATH)
        except OSError:
            pass
    return 0


# ------------------------------------------------------------------ commands
def cmd_live_start(args):
    if is_running():
        say("عين شغال خلاص.")
        return 0
    if os.name == "nt" and not args.foreground:
        here = os.path.dirname(os.path.abspath(__file__))
        cmd = os.path.join(here, "ain.cmd")
        subprocess.Popen(["cmd.exe", "/c", "start", "/min", cmd, "live", "loop"],
                         creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
        time.sleep(3)
        say("عين اشتغل في الخلفية." if is_running() else "مقدرتش أتأكد إنه اشتغل. جرّب: ain live status")
        say(NOTE_LIVE)
        return 0
    say("بشغّله في المقدمة. Ctrl-C بيوقفه.")
    return run_loop(args)


def _win_cmdline(pid):
    """سطر أوامر العملية على ويندوز، أو None لو مقدرناش نتأكد."""
    try:
        ps = ("Get-CimInstance Win32_Process -Filter \"ProcessId=%d\" | "
              "Select-Object -ExpandProperty CommandLine" % int(pid))
        res = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                             capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=20)
        if res.returncode != 0:
            return None
        out = (res.stdout or "").strip()
        return out or None
    except Exception:
        return None


def pid_looks_like_ain(pid):
    """نتأكد إن الـpid ده عين فعلاً قبل ما نقتله: ملف pid قديم ممكن يشاور على أي حاجة."""
    try:
        if os.name != "nt":
            with open("/proc/%d/cmdline" % pid, "rb") as fh:
                return b"ain" in fh.read()
        # على ويندوز: سطر الأوامر الكامل. لو مقدرناش نقراه، منقتلش حاجة (fail safe).
        cmdline = _win_cmdline(pid)
        if cmdline is None:
            return False
        return "ain" in cmdline.lower()
    except Exception:
        return False


def cmd_live_stop(args):
    if not is_running():
        say("عين مش شغال أصلاً.")
        return 0
    pid, why = lock_owner()
    if not pid:
        if "stale" in why:
            # ملف قفل قديم: بنشيله ونقول كده، مش بنقتل أي حاجة.
            for path in (_lock_handle(), _record_handle()):
                try:
                    os.remove(path)
                except OSError:
                    pass
            say2("  القفل كان قديم (%s)، وشيلته. مفيش عملية اتقتلت." % why,
                 "  the lock was stale (%s) and I removed it. No process was killed." % why)
            return 0
        say2("  مش قادر أتأكد إن اللي ماسك القفل ده عين (%s)، فمش هوقّف أي حاجة." % why,
             "  I cannot confirm that the lock holder is ain (%s), so I will not stop anything." % why)
        say2("  شوف بنفسك: ain live status، أو اقفل العملية من Task Manager.",
             "  check it yourself: ain live status, or close the process from Task Manager.")
        return 2
    if pid:
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True,
                               text=True, encoding="utf-8", errors="replace")
            else:
                os.kill(pid, signal.SIGTERM)
        except Exception as exc:
            say("مقدرتش أوقفه (pid %s): %s" % (pid, exc))
            return 2
    time.sleep(1.5)
    say("عين وقف." if not is_running() else "لسه شغال — جرّب تاني أو اقفل العملية من Task Manager.")
    return 0


def cmd_live_status(args):
    st = load_state()
    running = is_running()
    say("عين: الحالة")
    say("  شغال دلوقت: %s" % ("أيوه" if running else "لأ"))
    rows = read_day()
    if rows:
        say("  النهاردة: %d سطر مسجل" % len(rows))
        for kind in ("window", "text", "speech"):
            n = sum(1 for r in rows if r.get("kind") == kind)
            say("    %s: %d" % (kind, n))
        last = rows[-1]
        say("  آخر سطر: %s (%s)" % (last.get("at"), last.get("kind")))
    else:
        say("  النهاردة: مفيش أي سطر")
    size = os.path.getsize(log_path()) if os.path.isfile(log_path()) else 0
    say("  حجم لوج النهاردة: %s" % human(size))
    # MED-5: السطر ده كان بيوصف الإعدادات كأنها شغالة، جنب "شغال دلوقت: لأ".
    say("  الإعدادات لما يشتغل: النافذة كل %d ثانية، نصها كل %d ثانية، الصوت %s."
        % (st["window_secs"], st["uia_secs"], "مفتوح" if st["audio"] else "مقفول"))
    say("  أوامر: ain live stop / ain live day / ain live cost")
    say(NOTE_LIVE)
    return 0


def cmd_live_day(args):
    when = args.time
    today = datetime.now()
    if when:
        try:
            hh, mm = [int(x) for x in when.split(":")]
        except Exception:
            say("اكتب الوقت بالشكل ده: ain live day 16:00")
            return 2
        target = today.replace(hour=hh, minute=mm, second=0, microsecond=0)
    else:
        target = today
    rows = read_day()
    say("عين: يومك")
    if not rows:
        say("  مفيش أي حاجة مسجلة النهاردة. لو المفروض يسجّل: ain live status")
        say(NOTE_LIVE)
        return 0
    if when:
        lo = target - timedelta(minutes=10)
        hi = target + timedelta(minutes=10)
        window = [r for r in rows if lo.timestamp() <= r.get("t", 0) <= hi.timestamp()]
        say("  حوالين %s:" % when)
    else:
        window = rows
        say("  النهاردة كلها:")
    if not window:
        say("  مفيش أي حاجة مسجلة في الوقت ده.")
        say(NOTE_LIVE)
        return 0
    apps = {}
    for row in window:
        if row.get("kind") == "window":
            key = row.get("exe") or "؟"
            apps.setdefault(key, []).append(row)
    if apps:
        say("  البرامج اللي كنت فيها:")
        for exe, items in sorted(apps.items(), key=lambda kv: -len(kv[1]))[:6]:
            titles = []
            for item in items:
                title = (item.get("title") or "").strip()
                if title and title not in titles:
                    titles.append(title)
            say("    %s — %d مرة، آخر عنوان: %s" % (exe, len(items), (titles[-1] if titles else "؟")[:70]))
    speech = [r for r in window if r.get("kind") == "speech"]
    if speech:
        say("  الكلام اللي اتسمع:")
        for row in speech[:8]:
            say("    %s  %s" % (row.get("at"), (row.get("text") or "")[:160]))
    texts = [r for r in window if r.get("kind") == "text"]
    if texts:
        say("  نص من النافذة (آخر ٣):")
        for row in texts[-3:]:
            snippet = " ".join((row.get("text") or "").split())[:150]
            if snippet:
                say("    %s  %s" % (row.get("at"), snippet))
    say("  اللوج: %s" % log_path())
    say(NOTE_LIVE)
    return 0


def _self_cpu():
    """وقت المعالج بتاع العملية دي، بالثواني."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        class FILETIME(ctypes.Structure):
            _fields_ = [("lo", wintypes.DWORD), ("hi", wintypes.DWORD)]
        create, exit_, kernel, user = FILETIME(), FILETIME(), FILETIME(), FILETIME()
        handle = k32.GetCurrentProcess()
        if not k32.GetProcessTimes(handle, ctypes.byref(create), ctypes.byref(exit_),
                                   ctypes.byref(kernel), ctypes.byref(user)):
            return None
        def secs(ft):
            return (ft.hi << 32 | ft.lo) / 1e7
        return secs(kernel) + secs(user)
    try:
        with open("/proc/self/stat", "r") as f:
            parts = f.read().split()
        return (int(parts[13]) + int(parts[14])) / os.sysconf("SC_CLK_TCK")
    except Exception:
        return None


def _self_rss_mb():
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
        psapi = ctypes.WinDLL("psapi")
        counters = PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(counters)
        if psapi.GetProcessMemoryInfo(ctypes.windll.kernel32.GetCurrentProcess(),
                                      ctypes.byref(counters), counters.cb):
            return counters.WorkingSetSize / (1024 * 1024)
        return None
    try:
        with open("/proc/self/statm", "r") as f:
            pages = int(f.read().split()[1])
        return pages * os.sysconf("SC_PAGE_SIZE") / (1024 * 1024)
    except Exception:
        return None


def cmd_live_cost(args):
    seconds = args.seconds or 60
    st = load_state()
    say("عين: تكلفته")
    say("  بجرب العملية نفسها %d ثانية وأقيس." % seconds)
    cpu0 = _self_cpu()
    started = time.time()
    ticks = 0
    while time.time() - started < seconds:
        window_now()
        time.sleep(max(0.2, st["window_secs"] / 2.0))
        ticks += 1
    elapsed = time.time() - started
    cpu1 = _self_cpu()
    rss = _self_rss_mb()
    rows = read_day()
    size = os.path.getsize(log_path()) if os.path.isfile(log_path()) else 0
    if cpu0 is not None and cpu1 is not None:
        used = cpu1 - cpu0
        say("  المعالج: %.2f%% (%.2f ثانية معالج في %.1f ثانية، %d قراية نافذة)."
            % (100.0 * used / elapsed, used, elapsed, ticks))
    else:
        say("  المعالج: مقدرتش أقيسه على النظام ده.")
    say("  الذاكرة: %s" % (("%.0f ميجا" % rss) if rss else "؟"))
    if rows:
        per_line = size / len(rows)
        say("  اللوج: %d سطر = %s، يعني حوالي %s للسطر." % (len(rows), human(size), human(int(per_line))))
        # تقدير حقيقي من معدل الكتابة الفعلي
        span = max(1.0, (rows[-1].get("t", 0) - rows[0].get("t", 0)))
        rate = size / span
        say("  بمعدل النهاردة: حوالي %s في اليوم لو الجهاز شغال ٨ ساعات، و%s في ٢٤ ساعة."
            % (human(int(rate * 8 * 3600)), human(int(rate * 24 * 3600))))
    else:
        say("  اللوج: مفيش سطور لسه، فمفيش معدل أتكلم عليه.")
    say("  الصوت: لو شغال، بياخد قطعة %d ثانية ويفرّغها على الجهاز." % st["audio_chunk_secs"])
    if os.name != "nt":
        say("  تنبيه: على غير ويندوز قراية النافذة بترجع فاضي فورًا، فرقم المعالج ده مش")
        say("  تمثيل للي هيحصل على ويندوز. شغّل الأمر على جهازك عشان الرقم الحقيقي.")
    say("  ملاحظة: الأرقام دي من الجهاز اللي شغّلت عليه الأمر.")
    say(NOTE_LIVE)
    return 0


def cmd_live_install(args):
    if os.name != "nt":
        say("البدء مع الويندوز على ويندوز بس.")
        return 2
    import winreg
    here = os.path.dirname(os.path.abspath(__file__))
    cmd = os.path.join(here, "ain.cmd")
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    value = '"%s" live start' % cmd
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, "ain-live", 0, winreg.REG_SZ, value)
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_READ) as key:
        back, _ = winreg.QueryValueEx(key, "ain-live")
    if back != value:
        say("اتكتب بس مش رجع زي ما هو. مش هكمل.")
        return 2
    say("عين هيقوم لوحده مع الويندوز من المرة الجاية.")
    say("  وبيشتغل دلوقت كمان.")
    return cmd_live_start(args)


def cmd_live_uninstall(args):
    if os.name != "nt":
        say("مفيش حاجة متسجلة على النظام ده.")
        return 2
    import winreg
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    removed = False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, "ain-live")
            removed = True
    except FileNotFoundError:
        pass
    say("البدء مع الويندوز: %s" % ("اتشال" if removed else "ما كانش متسجل"))
    return cmd_live_stop(args)


WHISPER_RELEASES = "https://api.github.com/repos/ggml-org/whisper.cpp/releases?per_page=4"
WHISPER_ASSETS = {"nt": "whisper-bin-x64.zip", "posix": "whisper-bin-ubuntu-x64.tar.gz"}
WHISPER_MODELS = {
    "base": ("ggml-base.bin", "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.bin"),
    "small": ("ggml-small.bin", "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.bin"),
}

# أحجام الموديلات تقريبية (الحجم الرسمي مش منشور كرقم في الـAPI)، فبتتقال كده.
WHISPER_MODEL_SIZES = {"base": 148 * 1024 * 1024, "small": 488 * 1024 * 1024}


def install_whisper_archive(archive_path, target):
    """بيسطّب المشغّل كله مرة واحدة: فك في فولدر جانبي، وبعدين تبديل الفولدر.

    المشغّل بيعيش في فولدر لوحده (target/runner)، فالتبديل rename واحد: مفيش
    لحظة الفولدر نصّه قديم ونصّه جديد. لو التبديل نفسه فشل، القديم بيرجع مكانه.
    الموديل ملف واحد بيتنزّل في .part وبيتبدّل بـos.replace، فهو كمان مش بيتخلط.

    بيرجع (مسار المشغّل أو None، رسالة).
    """
    import ain_brain
    runner_root = os.path.join(target, "runner")
    staging = runner_root + ".new"
    backup = runner_root + ".old"
    if os.path.isdir(staging):
        shutil.rmtree(staging, ignore_errors=True)
    # نسخة متشالة جانبًا ومفيش مشغّل: دي الوحيدة، بترجع مش تتمسح.
    recovered = False
    if not os.path.isdir(runner_root) and os.path.isdir(backup):
        os.replace(backup, runner_root)
        recovered = True
    stage = "فك الضغط"
    try:
        ain_brain.extract_archive(archive_path, staging)
        found = None
        for root, _dirs, files in os.walk(staging):
            for name in files:
                if name in ("whisper-cli.exe", "main.exe", "whisper-cli", "main"):
                    found = os.path.join(root, name)
                    break
            if found:
                break
        if not found:
            shutil.rmtree(staging, ignore_errors=True)
            prefix = "رجّعت مشغّل قديم كان متشال جانبًا. " if recovered else ""
            return None, prefix + "مفيش مشغّل whisper جوه الأرشيف، واللي كان موجود فضل زي ما هو.", ""
        rel = os.path.relpath(found, staging)
        stage = "التبديل"
        had_old = os.path.isdir(runner_root)
        if had_old:
            os.replace(runner_root, backup)
        try:
            os.replace(staging, runner_root)
        except Exception:
            if had_old and not os.path.isdir(runner_root):
                os.replace(backup, runner_root)
            raise
        shutil.rmtree(backup, ignore_errors=True)
    except Exception as exc:
        shutil.rmtree(staging, ignore_errors=True)
        prefix = "رجّعت مشغّل قديم كان متشال جانبًا. " if recovered else ""
        return None, prefix + "فشل %s: %s — واللي كان موجود فضل زي ما هو." % (stage, exc), ""
    # القاعدة: اللي بيتشغّل هو اللي في runner/. الملفات القديمة اللي كانت في وش
    # الفولدر بتتشال بعد ما المشغّل الجديد اتسطّب، وبنقول إن ده حصل.
    legacy = []
    for name in WHISPER_NAMES:
        old_flat = os.path.join(target, name)
        if os.path.isfile(old_flat):
            try:
                os.remove(old_flat)
                legacy.append(name)
            except OSError:
                pass
    notes = []
    if recovered:
        notes.append("رجّعت مشغّل قديم كان متشال جانبًا.")
    if legacy:
        notes.append("شلت المشغّل القديم اللي كان في وش الفولدر (%s): اللي بيتشغّل هو اللي في runner/."
                     % "، ".join(legacy))
    return os.path.join(runner_root, rel), "", " ".join(notes)


def whisper_dir():
    import ain_brain
    return os.path.join(ain_brain.brain_dir(), "whisper")


def cmd_live_setup(args):
    """بينزّل whisper.cpp والموديل جوه فولدر البيانات، وبيقول الحجم والترخيص قبل ما ينزّل."""
    import ain_brain
    import platform
    target = whisper_dir()
    want = getattr(args, "model", None) or DEFAULTS["whisper_model"].replace("ggml-", "").replace(".bin", "")
    lang = (getattr(args, "lang", None) or DEFAULTS["whisper_lang"]).strip() or DEFAULTS["whisper_lang"]
    if want not in WHISPER_MODELS:
        want = "base"
    model_file, model_url = WHISPER_MODELS[want]

    say("عين: تجهيز السمع")
    say("  المشغّل: whisper.cpp (ترخيصه MIT)، بيتنزّل من إصدارات ggml-org/whisper.cpp.")
    say("  الموديل: %s (ترخيصه MIT كذلك، من ggerganov/whisper.cpp على Hugging Face)." % model_file)
    say("  لغة التفريغ: %s%s" % (lang, "  (ممكن تغيرها بـ--lang، و auto يخليه يكشف لوحده)" if lang == DEFAULTS["whisper_lang"] else ""))
    say("  المكان: %s" % target)
    say("")

    runner_sha_used = ""
    binary = whisper_binary()
    if binary:
        say("  المشغّل موجود خلاص: %s" % binary)
    else:
        say("  بدوّر على نسخة مناسبة للنظام ده (%s)..." % platform.system())
        try:
            releases = ain_brain.fetch_json(WHISPER_RELEASES)
        except Exception as exc:
            say("  مقدرتش أوصل لجيت هب: %s" % exc)
            return 2
        asset = None
        for rel in releases:
            names = {a["name"]: a for a in rel.get("assets", [])}
            key = "nt" if os.name == "nt" else "posix"
            if WHISPER_ASSETS[key] in names:
                asset = names[WHISPER_ASSETS[key]]
                break
        if not asset:
            say("  مفيش نسخة مناسبة من المشغّل للنظام ده. السمع مش هيشتغل هنا، والباقي شغال.")
            return 2
        say("  %s — %s" % (asset["name"], human(asset["size"])))
        if not getattr(args, "yes", False):
            # الحجم اللي بيتطبع لازم يكون الحجم اللي هيتنزّل فعلاً: الأمر ده
            # بينزّل المشغّل والموديل مع بعض، مش الأرشيف لوحده.
            model_missing = not os.path.isfile(os.path.join(target, model_file))
            model_size = WHISPER_MODEL_SIZES.get(want) or 0
            total = asset["size"] + (model_size if model_missing else 0)
            parts_ar = "المشغّل %s" % human(asset["size"])
            parts_en = "the runner %s" % human(asset["size"])
            if model_missing:
                parts_ar += " + الموديل %s (تقريبًا)" % human(model_size)
                parts_en += " + the model %s (approximate)" % human(model_size)
            say2("  ده اللي هيتنزّل: %s = حوالي %s. مفيش ولا ملف اتنزّل."
                 % (parts_ar, human(total)),
                 "  That is %s = about %s to download. No file has been downloaded."
                 % (parts_en, human(total)))
            say2("  لو ده اللي عايزه: ain live setup --yes",
                 "  If that is what you want: ain live setup --yes")
            return 2
        os.makedirs(target, exist_ok=True)
        archive = os.path.join(target, asset["name"])
        asset_sha = ain_brain.asset_digest(asset)
        if not asset_sha:
            say2("  الإصدار ده مش ناشر بصمة sha256 للأرشيف، فمش هسطّبه: الحجم مش تأكيد.",
                 "  That release publishes no sha256 for the archive, so I will not install it: size is not verification.")
            say2("  اللي شغال على الجهاز زي ما هو.", "  Whatever works on this machine stays as it is.")
            return 2
        say2("  بصمة الأرشيف منشورة (%s...)، وهتتأكد بعد التنزيل." % asset_sha[:12],
             "  The archive has a published digest (%s...); it is checked after the download." % asset_sha[:12])
        try:
            ain_brain.download(asset["browser_download_url"], archive, asset["size"],
                               asset["name"], sha256=asset_sha)
        except Exception as exc:
            say("  التنزيل فشل: %s" % exc)
            return 2
        binary, problem, note = install_whisper_archive(archive, target)
        try:
            os.remove(archive)
        except OSError:
            pass
        if note:
            say2("  %s" % note, "  %s" % note)
        if not binary:
            say2("  %s" % problem, "  %s" % problem)
            return 2
        runner_sha_used = asset_sha
        say("  المشغّل جاهز: %s" % binary)

    os.makedirs(target, exist_ok=True)
    model_path_target = os.path.join(target, model_file)
    model_sha = ain_brain.model_sha("ggerganov/whisper.cpp", model_file)
    # البصمة مش مطابقة معناها إن الملف اللي على القرص مش اللي المنشور، فبننزّل
    # من جديد — والقديم بيفضل مكانه لحد ما الجديد يتأكد.
    need_download = not os.path.isfile(model_path_target)
    if os.path.isfile(model_path_target):
        if model_sha:
            real = ain_brain.sha256_of(model_path_target)
            if real == model_sha:
                say2("  الموديل موجود، وبصمته مطابقة للمنشورة: %s" % human(os.path.getsize(model_path_target)),
                     "  The model is there and its digest matches the published one: %s" % human(os.path.getsize(model_path_target)))
            else:
                say2("  الموديل الموجود بصمته مش مطابقة للمنشورة، فهنزّله من جديد.",
                     "  The model on disk does not match the published digest, so it will be downloaded again.")
                # مش بنمسح الموجود قبل ما الجديد يتنزّل ويتأكد: التنزيل بيكتب
                # ملف .part وبيبدّل في الآخر، فلو فشل القديم بيفضل مكانه.
                say2("  الملف القديم بيفضل مكانه لحد ما الجديد يتأكد.",
                     "  The old file stays where it is until the new one is verified.")
                need_download = True
        else:
            # ملف موجود ومفيش بصمة منشورة: ده مش نجاح. مش هنقول «جاهز» على حاجة
            # مش متأكدين منها، ومش هنكمل كأن كل حاجة تمام.
            say2("  الموديل موجود (%s)، بس المصدر مش ناشر بصمة أتأكد بيها: الحجم مش تأكيد."
                 % human(os.path.getsize(model_path_target)),
                 "  The model is there (%s), but the source publishes no digest to check it against: size is not verification."
                 % human(os.path.getsize(model_path_target)))
            say2("  مش هكمّل على موديل مش متأكد منه. اللي شغال على الجهاز زي ما هو.",
                 "  I will not carry on with a model I cannot check. Whatever works on this machine stays as it is.")
            return 2
    if need_download:
        if not model_sha:
            say2("  Hugging Face مش ناشر بصمة للموديل ده، فمش هنزّله: الحجم مش تأكيد.",
                 "  Hugging Face publishes no digest for that model, so I will not download it: size is not verification.")
            return 2
        try:
            size = ain_brain.remote_size(model_url)
        except Exception:
            size = 0
        say("  هنزّل الموديل: %s%s" % (model_file, (" — " + human(size)) if size else ""))
        say2("  بصمة الموديل منشورة (%s...)، وهتتأكد بعد التنزيل." % model_sha[:12],
             "  The model has a published digest (%s...); it is checked after the download." % model_sha[:12])
        try:
            _, got, took = ain_brain.download(model_url, model_path_target, size, model_file,
                                              sha256=model_sha)
        except KeyboardInterrupt:
            say("  اتقطع. الجزء محفوظ، ونفس الأمر هيكمّل.")
            return 130
        except Exception as exc:
            say("  التنزيل فشل: %s" % exc)
            return 2
        say("  نزل %s في %s." % (human(got), elapsed_word(took)))

    st = load_state()
    st["whisper_model"] = model_file
    st["whisper_lang"] = lang
    st["whisper_model_sha256"] = model_sha
    if runner_sha_used:
        st["whisper_runner_sha256"] = runner_sha_used
    st["audio"] = True
    save_state(st)
    say("")
    say("  جاهز. عشان تسمع الكلام: ain live install  (أو ain live start)")
    say("  لو المايك مش متاح، بيسجل في اللوج إنه مش قادر يسمع ويكمّل بالباقي.")
    say(NOTE_LIVE)
    return 0


def add_subcommands(sub):
    p = sub.add_parser("live", help="اللي صاحي طول ما الجهاز شغال: نافذتك وكلامك في لوج")
    dsub = p.add_subparsers(dest="action")

    q = dsub.add_parser("start", help="يشغّله في الخلفية")
    q.add_argument("--foreground", action="store_true", help="خليه في المقدمة (للتجربة)")
    q.add_argument("--seconds", type=int, default=0)
    q.set_defaults(func=cmd_live_start)

    q = dsub.add_parser("loop", help="الحلقة نفسها (اللي المهمة بتشغّلها)")
    q.add_argument("--seconds", type=int, default=0)
    q.set_defaults(func=run_loop)

    q = dsub.add_parser("stop", help="يقفله — أمر واحد")
    q.set_defaults(func=cmd_live_stop)

    q = dsub.add_parser("status", help="شغال ولا لأ، واللي اتسجل النهاردة")
    q.set_defaults(func=cmd_live_status)

    q = dsub.add_parser("day", help="كنت بعمل ايه الساعة كذا")
    q.add_argument("time", nargs="?", default=None, help="مثال: 16:00")
    q.set_defaults(func=cmd_live_day)

    q = dsub.add_parser("cost", help="يقيس استهلاكه هو: معالج وذاكرة وحجم اللوج")
    q.add_argument("--seconds", type=int, default=60)
    q.set_defaults(func=cmd_live_cost)

    q = dsub.add_parser("setup", help="ينزّل whisper.cpp وموديل التفريغ (جوه فولدر البيانات)")
    q.add_argument("--yes", action="store_true", help="من غير سؤال قبل التنزيل")
    q.add_argument("--lang", default=None,
                   help="لغة التفريغ: ar (افتراضي)، en، أو auto للكشف التلقائي")
    q.add_argument("--model", default=None, choices=[None, "base", "small"],
                   help="base = ١٤٨ ميجا (افتراضي)، small = ٤٨٨ ميجا وأدق في العربي")
    q.set_defaults(func=cmd_live_setup)

    q = dsub.add_parser("install", help="يخليه يقوم مع الويندوز")
    q.add_argument("--foreground", action="store_true")
    q.add_argument("--seconds", type=int, default=0)
    q.set_defaults(func=cmd_live_install)

    q = dsub.add_parser("uninstall", help="يشيل البدء مع الويندوز ويقفله")
    q.set_defaults(func=cmd_live_uninstall)


def main(argv=None):
    from ain_core import setup_stdout
    setup_stdout()
    import argparse
    p = argparse.ArgumentParser(prog="ain live")
    sub = p.add_subparsers(dest="cmd")
    add_subcommands(sub)
    args = p.parse_args(argv)
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
