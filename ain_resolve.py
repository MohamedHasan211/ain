#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""عين: ريسولف. أمر واحد بس: يستورد مقطع، يعمله تايم لاين، ويرندره، ويقول الأرقام.

بيشتغل عن طريق السكريبت الخارجي بتاع Resolve (Studio). كل خطوة باسمها، ولو
فشلت بتقول اسم الخطوة وردّ Resolve نفسه — مش «حصل خطأ».
"""

import os
import struct
import subprocess
import sys
import time
from datetime import datetime

from ain_core import say, human, secs_word, READONLY_NOTE, HOME

STEPS = ("connect", "project", "import", "timeline", "render", "report")

API_CANDIDATES = [
    os.path.join(os.environ.get("PROGRAMDATA", r"C:\ProgramData"),
                 "Blackmagic Design", "DaVinci Resolve", "Support", "Developer", "Scripting"),
    r"C:\ProgramData\Blackmagic Design\DaVinci Resolve\Support\Developer\Scripting",
]
LIB_CANDIDATES = [
    r"C:\Program Files\Blackmagic Design\DaVinci Resolve\fusionscript.dll",
    r"C:\Program Files (x86)\Blackmagic Design\DaVinci Resolve\fusionscript.dll",
]


class StepFailed(Exception):
    def __init__(self, step, reason):
        Exception.__init__(self, reason)
        self.step = step
        self.reason = reason


# ------------------------------------------------------------------ ملفات الرندر
def output_snapshot(folder, base):
    """ملفات المخرجات اللي موجودة قبل الرندر: الاسم → (الحجم، وقت التعديل)."""
    out = {}
    try:
        names = os.listdir(folder)
    except OSError:
        return out
    for name in names:
        if not name.startswith(base):
            continue
        try:
            st = os.stat(os.path.join(folder, name))
        except OSError:
            continue
        out[name] = (st.st_size, st.st_mtime)
    return out


def produced_file(folder, base, before):
    """الملف اللي الرندر ده كتبه: جديد، أو اتغير حجمه أو وقته بعد الصورة اللي قبل الرندر.

    F83: الاختيار كان «أحدث ملف بيبدأ بالاسم»، فكان ممكن يقول على رندر قديم إنه
    ناتج الشغلة دي، ويطلع الحجم والمدة بتوعه. دلوقتي لازم يكون اتغير عن اللي
    كان موجود قبل ما الرندر يبدأ.
    """
    newest = None
    newest_at = None
    try:
        names = os.listdir(folder)
    except OSError:
        return None
    for name in names:
        if not name.startswith(base):
            continue
        path = os.path.join(folder, name)
        try:
            st = os.stat(path)
        except OSError:
            continue
        if before.get(name) == (st.st_size, st.st_mtime):
            continue
        if newest_at is None or st.st_mtime > newest_at:
            newest, newest_at = path, st.st_mtime
    return newest


# ------------------------------------------------------------------ عملية Resolve
def resolve_running():
    """(شغال؟, السطر اللي رجع من ويندوز)"""
    if os.name != "nt":
        return False, "الجهاز ده مش ويندوز، فمفيش Resolve أصلاً"
    try:
        proc = subprocess.run(["tasklist", "/FI", "IMAGENAME eq Resolve.exe", "/NH"],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20)
        out = (proc.stdout or "").strip()
        running = "resolve.exe" in out.lower()
        return running, out.splitlines()[0][:120] if out else ""
    except Exception as exc:
        return False, "مقدرتش أسأل ويندوز عن العمليات: %s" % exc


def _api_dir():
    for path in API_CANDIDATES:
        if os.path.isdir(os.path.join(path, "Modules")):
            return path
    for path in API_CANDIDATES:
        if os.path.isdir(path):
            return path
    return None


def connect():
    """بيرجع resolve، أو بيرمي StepFailed باسم الخطوة والسبب."""
    if os.name != "nt":
        raise StepFailed("connect", "الأمر ده بيشتغل على ويندوز بس (Resolve عندك هناك). "
                                    "الجهاز اللي بشتغل عليه دلوقت مش ويندوز.")
    running, line = resolve_running()
    if not running:
        raise StepFailed("connect", "مفيش عملية Resolve.exe شغالة. افتح Resolve الأول "
                                    "(وسيبه مفتوح)، وبعدين شغّل الأمر تاني.")
    api = _api_dir()
    if not api:
        raise StepFailed("connect", "مسار سكريبت Resolve مش موجود. دوّرت في: %s"
                                    % " | ".join(API_CANDIDATES))
    modules = os.path.join(api, "Modules")
    os.environ.setdefault("RESOLVE_SCRIPT_API", api)
    for lib in LIB_CANDIDATES:
        if os.path.isfile(lib):
            os.environ.setdefault("RESOLVE_SCRIPT_LIB", lib)
            break
    if modules not in sys.path:
        sys.path.append(modules)
    try:
        import DaVinciResolveScript as dvr
    except Exception as exc:
        raise StepFailed("connect", "مقدرتش أحمّل سكريبت Resolve من %s: %s" % (modules, exc))
    try:
        resolve = dvr.scriptapp("Resolve")
    except Exception:
        resolve = None
    if resolve is None:
        try:
            resolve = dvr.GetResolve()
        except Exception:
            resolve = None
    if resolve is None:
        raise StepFailed("connect", "Resolve شغال بس رافض الاسكريبت الخارجي. اتأكد إن "
                                    "Preferences → System → General → External scripting using = Local، "
                                    "وإن النسخة Studio.")
    return resolve


# ------------------------------------------------------------------ مدة الملف من الملف نفسه
def mp4_duration(path):
    """بيقرا مدة الفيديو من الـ mvhd جوه الملف نفسه (mp4/mov). بيرجع ثواني أو None."""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            pos = 0
            moov = None
            while pos < size - 8:
                f.seek(pos)
                head = f.read(8)
                if len(head) < 8:
                    break
                bsize = struct.unpack(">I", head[:4])[0]
                btype = head[4:8]
                hdr = 8
                if bsize == 1:
                    bsize = struct.unpack(">Q", f.read(8))[0]
                    hdr = 16
                elif bsize == 0:
                    bsize = size - pos
                if bsize < hdr:
                    break
                if btype == b"moov":
                    moov = (pos + hdr, pos + bsize)
                    break
                pos += bsize
            if not moov:
                return None
            pos = moov[0]
            while pos < moov[1] - 8:
                f.seek(pos)
                head = f.read(8)
                if len(head) < 8:
                    break
                bsize = struct.unpack(">I", head[:4])[0]
                btype = head[4:8]
                hdr = 8
                if bsize == 1:
                    bsize = struct.unpack(">Q", f.read(8))[0]
                    hdr = 16
                elif bsize == 0:
                    bsize = moov[1] - pos
                if bsize < hdr:
                    break
                if btype == b"mvhd":
                    f.seek(pos + hdr)
                    version = f.read(1)[0]
                    f.read(3)
                    if version == 1:
                        f.read(16)
                        timescale = struct.unpack(">I", f.read(4))[0]
                        duration = struct.unpack(">Q", f.read(8))[0]
                    else:
                        f.read(8)
                        timescale = struct.unpack(">I", f.read(4))[0]
                        duration = struct.unpack(">I", f.read(4))[0]
                    if not timescale:
                        return None
                    return duration / float(timescale)
                pos += bsize
    except Exception:
        return None
    return None


# ------------------------------------------------------------------ الأوامر
def cmd_resolve(args):
    clip = os.path.abspath(os.path.expanduser(args.clip))
    if not os.path.isfile(clip):
        say("المقطع مش موجود في المسار ده:")
        say("  %s" % clip)
        say("مفيش حاجة اتعملت. هات المسار الصح وحاول تاني.")
        return 2
    size = os.path.getsize(clip)
    ext = os.path.splitext(clip)[1].lower() or "؟"
    out_dir = os.path.abspath(os.path.expanduser(args.out)) if args.out else \
        os.path.join(os.path.dirname(clip), "ain_render")
    base = args.name or ("ain_" + os.path.splitext(os.path.basename(clip))[0])
    base = "".join(c for c in base if c not in '\\/:*?"<>|')
    timeout = args.timeout or 900

    say("عين: رندر بمشروع Resolve")
    say("  المقطع: %s (%s، %s)" % (clip, human(size), ext))
    say("  المخرج: %s" % out_dir)
    say("  الاسم: %s" % base)
    say("")

    step = "connect"
    try:
        resolve = connect()
        version = ""
        try:
            version = resolve.GetVersionString() or ""
        except Exception:
            pass
        say("  [1/6] connect: Resolve شغال%s." % (" (%s)" % version if version else ""))

        step = "project"
        pm = resolve.GetProjectManager()
        if pm is None:
            raise StepFailed("project", "GetProjectManager رجع None")
        project = pm.GetCurrentProject()
        created_project = None
        if project is None:
            created_project = "ain " + datetime.now().strftime("%Y-%m-%d %H.%M")
            project = pm.CreateProject(created_project)
            if project is None:
                raise StepFailed("project", "مفيش مشروع مفتوح، وجربت أعمل واحد باسم «%s» وResolve رفض"
                                            % created_project)
            say("  [2/6] project: مكانش فيه مشروع مفتوح، فعملت واحد جديد اسمه «%s»."
                % created_project)
        else:
            name = ""
            try:
                name = project.GetName() or ""
            except Exception:
                pass
            say("  [2/6] project: بمشي على المشروع المفتوح%s، من غير ما ألمسه غير بالتايم لاين الجديد."
                % (" «%s»" % name if name else ""))

        step = "import"
        pool = project.GetMediaPool()
        if pool is None:
            raise StepFailed("import", "GetMediaPool رجع None")
        root = None
        try:
            root = pool.GetRootFolder()
        except Exception:
            pass
        items = pool.ImportMedia([clip])
        if not items:
            raise StepFailed("import", "ImportMedia رجّع فاضي — Resolve مردّش المقطع. "
                                       "اتأكد إن النوع مدعوم (%s)." % ext)
        item = items[0]
        clip_frames = None
        clip_fps = None
        try:
            clip_frames = item.GetClipProperty("Frames")
            clip_fps = item.GetClipProperty("FPS")
        except Exception:
            pass
        say("  [3/6] import: المقطع دخل الميديا بول (%s)."
            % ("%s فريم على %s فريم/ثانية" % (clip_frames, clip_fps)
               if clip_frames else "من غير ما Resolve يقول عدد الفريمات"))

        step = "timeline"
        tl_name = args.timeline or ("ain " + os.path.splitext(os.path.basename(clip))[0])
        timeline = None
        try:
            timeline = pool.CreateTimelineFromClips(tl_name, [item])
        except Exception:
            timeline = None
        if timeline is None:
            try:
                timeline = project.CreateEmptyTimeline(tl_name)
                if timeline is not None:
                    pool.AppendToTimeline([item])
            except Exception:
                timeline = None
        if timeline is None:
            raise StepFailed("timeline", "مقدرتش أعمل تايم لاين باسم «%s» ولا ألزق فيه المقطع" % tl_name)
        say("  [4/6] timeline: تايم لاين «%s» جوه المشروع، وفيه المقطع." % tl_name)

        step = "render"
        fmt_ok = None
        try:
            fmt_ok = project.SetCurrentRenderFormatAndCodec("mp4", "H264")
        except Exception:
            fmt_ok = False
        os.makedirs(out_dir, exist_ok=True)
        before_render = output_snapshot(out_dir, base)
        settings = {"TargetDir": out_dir, "CustomName": base,
                    "SelectAllFrames": True, "ExportVideo": True, "ExportAudio": True}
        set_ok = None
        try:
            set_ok = project.SetRenderSettings(settings)
        except Exception:
            set_ok = False
        if not set_ok:
            raise StepFailed("render", "Resolve رفض إعدادات الرندر: %s" % settings)
        job = project.AddRenderJob()
        if not job:
            raise StepFailed("render", "AddRenderJob رجّع فاضي (مفيش جوب اتضاف)")
        if not project.StartRendering():
            raise StepFailed("render", "StartRendering رجّع False (الرندر ما بدأش)")
        say("  [5/6] render: بدأ الرندر (جوب %s)%s." %
            (job, "" if fmt_ok else "، بس Resolve رفض تحويل الصيغة لـ mp4/H264 فماشي على اللي هو عليه"))
        started = time.time()
        while time.time() - started < timeout:
            try:
                busy = project.IsRenderingInProgress()
            except Exception:
                busy = False
            if not busy:
                break
            time.sleep(2)
        else:
            raise StepFailed("render", "الرندر لسه شغال بعد %s، فوقفت أستنى (مش هقفله)" % secs_word(timeout))
        status = {}
        try:
            status = project.GetRenderJobStatus(job) or {}
        except Exception:
            status = {}
        job_state = status.get("JobStatus", "؟")
        if job_state not in ("Complete", "Completed"):
            raise StepFailed("render", "حالة الجوب بعد الرندر: %s %s"
                                       % (job_state, status.get("Error") or ""))

        step = "report"
        # F83: لازم الملف يكون الرندر ده اللي كتبه، مش ملف من تشغيل قديم.
        produced = produced_file(out_dir, base, before_render)
        if not produced or not os.path.isfile(produced):
            raise StepFailed("report", "الرندر خلص بس مفيش ملف في %s يبدأ بـ «%s»" % (out_dir, base))
        out_size = os.path.getsize(produced)
        dur = mp4_duration(produced)
        took = time.time() - started
        say("  [6/6] report: الملف اتكتب.")
        say("")
        say("خلص: %s" % produced)
        say("  الحجم: %s" % human(out_size))
        if dur is not None:
            say("  المدة المقروءة من الملف نفسه: %.2f ثانية" % dur)
        else:
            say("  المدة: مقدرتش أقراها من الملف (النوع %s مش mp4/mov، أو الـ mvhd مش موجود)."
                % (os.path.splitext(produced)[1] or "؟"))
        if clip_frames and clip_fps:
            try:
                say("  مدة المقطع الأصلي حسب Resolve: %.2f ثانية (%s فريم على %s)"
                    % (float(clip_frames) / float(clip_fps), clip_frames, clip_fps))
            except Exception:
                pass
        say("  الرندر نفسه خد %s." % secs_word(took))
        say("")
        say("اللي ظهر في مكتبة المشاريع بتاعتك (دي مساحة شغلك، فخد بالك):")
        if created_project:
            say("  - مشروع جديد اسمه «%s» — اتعمل عشان مكنش فيه مشروع مفتوح." % created_project)
        else:
            say("  - مفيش مشروع جديد؛ اشتغلت جوه المشروع اللي كان مفتوح.")
        say("  - تايم لاين اسمه «%s» جوه المشروع ده." % tl_name)
        say("  - المقطع في الميديا بول%s." % (" جوه فولدر «%s»" % root.GetName()
                                             if root is not None and hasattr(root, "GetName") else ""))
        say("مفيش حاجة اتمسحت. عايز تشيلهم؟ امسحهم بإيدك من Resolve.")
        return 0
    except StepFailed as exc:
        say("")
        say("فشل في الخطوة: %s" % exc.step)
        say("  Resolve/الجهاز قال: %s" % exc.reason)
        say("  المخرج اللي كان مطلوب: %s" % out_dir)
        say("  مفيش ملف اتكتب من ناحية عين.")
        return 2
    except Exception as exc:
        say("")
        say("فشل في الخطوة: %s" % step)
        say("  حصل استثناء مش متوقع: %s: %s" % (type(exc).__name__, exc))
        return 2


def add_subcommands(sub):
    p = sub.add_parser("resolve", help="رندر مقطع في Resolve وإثبات إنه اشتغل")
    dsub = p.add_subparsers(dest="action")
    q = dsub.add_parser("render", help="يستورد مقطع، يعمل تايم لاين، يرندره، ويقول الحجم والمدة")
    q.add_argument("clip", help="مسار المقطع (مطلوب)")
    q.add_argument("--out", default=None, help="فولدر المخرج (افتراضي: فولدر اسمه ain_render جنب المقطع)")
    q.add_argument("--name", default=None, help="اسم ملف المخرج من غير امتداد")
    q.add_argument("--timeline", default=None, help="اسم التايم لاين")
    q.add_argument("--timeout", type=int, default=900, help="أقصى وقت للرندر بالثواني")
    q.set_defaults(func=cmd_resolve)
