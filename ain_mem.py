#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""عين: الذاكرة. بيقرا صفحات وملفات، بيحفظ نصها في فولدر البيانات، وبيبحث فيه.

قراءة بس: ما بيعدلش ولا بيمسح أي حاجة بره فولدر بياناته.
"""

import hashlib
import html.parser
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib

import ain_fetch

from ain_core import (
    open_out,
    HOME, READONLY_NOTE, say, say2, human, files_word, dirs_word, docs_word, chars_word,
    pages_word, banned_word, failed_word, secs_word, dt, ago, elapsed_word,
    guard_write, write_json, read_json, norm_ar, clip_text, say_data, stored_text,
)

def _mem_root():
    """مكان الذاكرة: من الإعدادات لو المستخدم اختار مكان، وإلا جوه .ain."""
    try:
        cfg = read_json(os.path.join(HOME, "config.json"), {}) or {}
        chosen = (cfg.get("paths") or {}).get("memory")
        if chosen:
            return os.path.expanduser(chosen)
    except Exception:
        pass
    return os.path.join(HOME, "memory")


MEM_DIR = _mem_root()
PAGES_DIR = os.path.join(MEM_DIR, "pages")
INDEX_PATH = os.path.join(MEM_DIR, "index.jsonl")
QUEUE_PATH = os.path.join(MEM_DIR, "queue.json")

UA = ain_fetch.UA
DEFAULT_PAGES = 50      # سقف يدوي لما المستخدم يطلبه صريح؛ 0 = تنظيم تلقائي
BASE_DELAY = 1.0        # الفاصل اللي بنبدأ بيه
MAX_DELAY = 30.0        # أقصى فاصل بنوصل له لما الموقع يرفض
SLOW_SECS = 3.0         # لو الصفحة خدت أكتر من كده، الموقع بيتقل
MAX_REFUSALS = 3        # ٣ رفض ورا بعض = نقف
DEFAULT_RUN_SECONDS = 1200  # أقصى وقت للجولة الواحدة (20 دقيقة)
DEFAULT_DEPTH = 2
DEFAULT_DELAY = 1.0
MAX_BYTES = 5 * 1024 * 1024
MAX_FILE_BYTES = 64 * 1024 * 1024   # أقصى حجم لملف واحد يتقري في الذاكرة
TIMEOUT = 20
HEADER_LINES = 4

TEXT_EXT = {".txt", ".md", ".markdown", ".rst", ".log", ".csv", ".tsv", ".json", ".text",
            ".org", ".yaml", ".yml", ".ini", ".cfg", ".conf", ".py", ".js", ".html", ".htm",
            ".css", ".xml"}
SUB_EXT = {".srt", ".vtt", ".ass", ".ssa", ".sub"}
DOC_EXT = {".docx", ".pdf"}
SUPPORTED_EXT = TEXT_EXT | SUB_EXT | DOC_EXT


# ------------------------------------------------------------------ storage
CURRENT_SUBJECT = None


def doc_id(source):
    return hashlib.sha1(source.encode("utf-8")).hexdigest()[:16]


def doc_path(ident):
    return os.path.join(PAGES_DIR, ident + ".txt")


def save_doc(kind, source, title, text, extra=None):
    os.makedirs(PAGES_DIR, exist_ok=True)
    ident = doc_id(source)
    path = doc_path(ident)
    header = "URL: %s\nTITLE: %s\nFETCHED: %s\n---\n" % (
        source if kind == "page" else "FILE: " + source,
        (title or "").replace("\n", " ").strip()[:300],
        time.strftime("%Y-%m-%d %H:%M:%S"),
    )
    body = header + text
    guard_write(path)
    tmp = path + ".tmp"
    with open_out(tmp, "w", encoding="utf-8") as f:
        f.write(body)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    entry = {
        "id": ident,
        "kind": kind,
        "source": source,
        "title": (title or "").replace("\n", " ").strip()[:300],
        "at": time.time(),
        "at_text": time.strftime("%Y-%m-%d %H:%M:%S"),
        "chars": len(text),
        "lines": text.count("\n") + 1,
        "file": os.path.relpath(path, MEM_DIR),
    }
    if extra:
        entry.update(extra)
    if CURRENT_SUBJECT:
        entry["subject"] = CURRENT_SUBJECT
    append_index(entry)
    return entry


def append_index(entry):
    guard_write(INDEX_PATH)
    os.makedirs(MEM_DIR, exist_ok=True)
    with open_out(INDEX_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


def load_index():
    """يقرا الفهرس. لو المستند اتسجل أكتر من مرة، الأخير هو اللي بيتحسب."""
    entries = {}
    if not os.path.exists(INDEX_PATH):
        return []
    with open(INDEX_PATH, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            entries[entry.get("id", "")] = entry
    return list(entries.values())


def compact_index():
    """لو الفهرس اتخن بالسطور المتكررة، يتلم تاني مرة واحدة في آخر الجولة."""
    try:
        with open(INDEX_PATH, "r", encoding="utf-8", errors="replace") as f:
            lines = [line for line in f.read().splitlines() if line.strip()]
    except OSError:
        return
    parsed = []
    for line in lines:
        try:
            parsed.append(json.loads(line))
        except ValueError:
            continue
    uniq = {}
    for entry in parsed:
        uniq[entry.get("id", "")] = entry
    if len(parsed) <= len(uniq) + 20:
        return
    guard_write(INDEX_PATH)
    tmp = INDEX_PATH + ".tmp"
    with open_out(tmp, "w", encoding="utf-8") as f:
        for entry in uniq.values():
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, INDEX_PATH)


def read_doc_text(entry):
    """بيرجع نص المستند. بيحاول مكانه المسجل، وبعدين جنب الفهرس الحالي."""
    recorded = entry.get("file") or ""
    candidates = [os.path.join(MEM_DIR, recorded),
                  os.path.join(HOME, recorded),
                  os.path.join(PAGES_DIR, os.path.basename(recorded))]
    for path in candidates:
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                return f.read()
        except OSError:
            continue
    return None


def memory_stats():
    docs = load_index()
    chars = sum(d.get("chars", 0) for d in docs)
    pages = sum(1 for d in docs if d.get("kind") == "page")
    files = len(docs) - pages
    size = 0
    for name in ("index.jsonl", "queue.json"):
        try:
            size += os.path.getsize(os.path.join(MEM_DIR, name))
        except OSError:
            pass
    try:
        for fn in os.listdir(PAGES_DIR):
            size += os.path.getsize(os.path.join(PAGES_DIR, fn))
    except OSError:
        pass
    return {"docs": len(docs), "pages": pages, "files": files, "chars": chars, "bytes": size}


# ------------------------------------------------------------------ robots
class Robots:
    def __init__(self, text=""):
        self.groups = []
        cur = None
        for raw in (text or "").splitlines():
            line = raw.split("#", 1)[0].strip()
            if ":" not in line:
                continue
            key, val = line.split(":", 1)
            key = key.strip().lower()
            val = val.strip()
            if key == "user-agent":
                if cur is None or cur["rules"]:
                    cur = {"agents": [], "rules": [], "delay": None}
                    self.groups.append(cur)
                cur["agents"].append(val.lower())
            elif key in ("allow", "disallow"):
                if cur is None:
                    cur = {"agents": ["*"], "rules": [], "delay": None}
                    self.groups.append(cur)
                cur["rules"].append((key == "allow", val))
            elif key == "crawl-delay" and cur is not None:
                try:
                    cur["delay"] = float(val)
                except ValueError:
                    pass

    def group(self):
        mine = [g for g in self.groups
                if any(a == "ain" or a.startswith("ain/") or a.startswith("ain ") for a in g["agents"])]
        if mine:
            merged = {"agents": ["ain"], "rules": [], "delay": None}
            for g in mine:
                merged["rules"].extend(g["rules"])
                if g["delay"] is not None:
                    merged["delay"] = g["delay"]
            return merged
        star = [g for g in self.groups if "*" in g["agents"]]
        return star[0] if star else None

    def delay(self):
        g = self.group()
        return g["delay"] if g and g["delay"] is not None else None

    @staticmethod
    def _matches(pattern, path):
        if pattern == "":
            return False
        body = re.escape(pattern).replace("\\*", ".*")
        anchor = pattern.endswith("$")
        if anchor:
            body = body[:-2] + "$"
        return re.match("^" + body + ("" if anchor else ".*"), path) is not None

    def allowed(self, path):
        g = self.group()
        if g is None:
            return True, None
        best = None
        for allow, pattern in g["rules"]:
            if not pattern:
                continue
            if self._matches(pattern, path):
                cand = (len(pattern), allow, pattern)
                if best is None or cand[0] > best[0] or (cand[0] == best[0] and allow and not best[1]):
                    best = cand
        if best is None:
            return True, None
        allow, pattern = best[1], best[2]
        return allow, ("Allow: " if allow else "Disallow: ") + pattern


def fetch_robots(scheme, netloc):
    url = "%s://%s/robots.txt" % (scheme, netloc)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            data = resp.read(512 * 1024)
            charset = resp.headers.get_content_charset() or "utf-8"
            return Robots(data.decode(charset, "replace")), "ok", url
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return Robots(""), "missing", url
        if exc.code in (401, 403):
            return Robots("User-agent: *\nDisallow: /\n"), "denied", url
        return Robots(""), "error:%d" % exc.code, url
    except Exception as exc:
        return Robots(""), "error:%s" % exc, url


# ------------------------------------------------------------------ fetching
class PageParser(html.parser.HTMLParser):
    SKIP_TAGS = {"script", "style", "noscript", "template", "svg", "iframe", "canvas"}
    CHROME_TAGS = {"nav", "header", "footer", "aside"}
    BLOCK_TAGS = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section",
                  "article", "header", "footer", "pre", "blockquote", "td", "th", "dt", "dd",
                  "figcaption", "main", "aside", "nav", "form", "table", "ul", "ol"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = ""
        self._in_title = False
        self._skip = 0
        self._chrome = 0
        self.parts = []
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self._in_title = True
        if tag in self.SKIP_TAGS:
            self._skip += 1
        if tag in self.CHROME_TAGS:
            self._chrome += 1
        if tag in self.BLOCK_TAGS:
            self.parts.append("\n")
        if tag == "a" and not self._chrome:
            for key, val in attrs:
                if key == "href" and val:
                    self.links.append(val)

    def handle_startendtag(self, tag, attrs):
        if tag in self.BLOCK_TAGS:
            self.parts.append("\n")
        if tag == "a":
            for key, val in attrs:
                if key == "href" and val:
                    self.links.append(val)

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if tag in self.SKIP_TAGS and self._skip:
            self._skip -= 1
        if tag in self.CHROME_TAGS and self._chrome:
            self._chrome -= 1
        if tag in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
            return
        if self._skip or self._chrome:
            return
        self.parts.append(data)

    def text(self):
        raw = "".join(self.parts)
        lines = [re.sub(r"[ \t\u00a0]+", " ", line).strip() for line in raw.split("\n")]
        out = []
        blank = False
        for line in lines:
            if line and not re.search(r"[^\W\d_]", line, re.UNICODE):
                continue
            if line:
                out.append(line)
                blank = False
            elif not blank:
                out.append("")
                blank = True
        return "\n".join(out).strip()


def normalize_url(url, base=None):
    url = (url or "").strip()
    if not url:
        return ""
    if base:
        url = urllib.parse.urljoin(base, url)
    parsed = urllib.parse.urlsplit(url)
    if not parsed.scheme:
        url = "https://" + url
        parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in ("http", "https"):
        return ""
    # بنسيب الـ netloc زي ما هو (بعض المواقع شهادتها على www بس)،
    # والمقارنة بين المواقع بتتم في host_of اللي بتشيل www.
    path = parsed.path or "/"
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, path, parsed.query, ""))


def host_of(url):
    netloc = urllib.parse.urlsplit(url).netloc.lower()
    return netloc[4:] if netloc.startswith("www.") else netloc


def fetch_page(url):
    """HTTP عادي. بقى تحت ain_fetch، والواجهة القديمة زي ما هي."""
    got = ain_fetch.fetch_http(url, timeout=TIMEOUT, max_bytes=MAX_BYTES)
    return got["status"], got["ctype"], got["charset"], got["data"]


def extract_page(data, charset):
    try:
        markup = data.decode(charset, "replace")
    except LookupError:
        markup = data.decode("utf-8", "replace")
    parser = PageParser()
    try:
        parser.feed(markup)
        parser.close()
    except Exception:
        pass
    text = parser.text()
    if not text:
        text = re.sub(r"<[^>]+>", " ", markup)
        text = re.sub(r"[ \t\u00a0]+", " ", text)
        text = re.sub(r"\n\s*\n+", "\n\n", text).strip()
    title = re.sub(r"\s+", " ", parser.title).strip()
    return title, text, parser.links


# ------------------------------------------------------------------ extractors
class FileTooBig(Exception):
    """ملف أكبر من السقف: بنرفضه بالاسم بدل ما نحمّله كله في الذاكرة."""

    def __init__(self, path, size):
        self.path = path
        self.size = size
        Exception.__init__(
            self, "الملف أكبر من %d ميجا، فمقريتوش" % (MAX_FILE_BYTES // (1024 * 1024)))


def check_size(path):
    """بترفض الملف قبل ما يتفتح، لو أكبر من سقف القراءة."""
    try:
        size = os.path.getsize(path)
    except OSError:
        return
    if size > MAX_FILE_BYTES:
        raise FileTooBig(path, size)


def read_text_file(path):
    check_size(path)
    with open(path, "rb") as f:
        raw = f.read()
    for enc in ("utf-8-sig", "utf-8", "utf-16", "cp1256", "latin-1"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", "replace")


def subtitle_text(raw):
    out = []
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.isdigit() or "-->" in line or line.upper().startswith("WEBVTT"):
            continue
        line = re.sub(r"<[^>]+>", "", line)
        line = re.sub(r"\{\\[^}]*\}", "", line)
        if line:
            out.append(line)
    return "\n".join(out)


def docx_text(path):
    check_size(path)
    with zipfile.ZipFile(path) as zf:
        names = [n for n in zf.namelist() if re.match(r"word/(document|footnotes|endnotes)\.xml$", n)]
        parts = []
        for name in names:
            xml = zf.read(name).decode("utf-8", "replace")
            xml = re.sub(r"</w:p>", "\n", xml)
            xml = re.sub(r"<w:tab[^>]*/>", "\t", xml)
            xml = re.sub(r"<w:br[^>]*/>", "\n", xml)
            xml = re.sub(r"<[^>]+>", "", xml)
            parts.append(xml)
    text = "\n".join(parts)
    text = (text.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
                .replace("&quot;", '"').replace("&apos;", "'"))
    lines = [re.sub(r"[ \t\u00a0]+", " ", l).strip() for l in text.split("\n")]
    return "\n".join(l for l in lines if l)


def _pdf_builtin(path):
    check_size(path)
    data = open(path, "rb").read()
    chunks = []
    for match in re.finditer(rb"stream\r?\n?(.*?)endstream", data, re.S):
        blob = match.group(1)
        for attempt in (blob, blob.strip(b"\r\n")):
            try:
                chunks.append(zlib.decompress(attempt))
                break
            except zlib.error:
                continue
        else:
            chunks.append(blob)
    out = []
    for chunk in chunks:
        if b"BT" not in chunk and b"Tj" not in chunk and b"TJ" not in chunk:
            continue
        for tm in re.finditer(rb"\((?:\\.|[^()\\])*\)", chunk):
            piece = tm.group(0)[1:-1]
            piece = (piece.replace(b"\\(", b"(").replace(b"\\)", b")")
                          .replace(b"\\\\", b"\\").replace(b"\\n", b"\n").replace(b"\\r", b""))
            out.append(piece.decode("latin-1", "replace"))
        out.append("\n")
    text = "".join(out)
    return re.sub(r"[ \t]+", " ", text).strip()


def pdf_text(path):
    check_size(path)
    try:
        import pypdf  # نوعًا ما
        reader = pypdf.PdfReader(path)
        pages = []
        for page in reader.pages:
            try:
                pages.append(page.extract_text() or "")
            except Exception:
                pages.append("")
        text = "\n\n".join(pages).strip()
        if text:
            return text, "pypdf"
    except Exception:
        pass
    try:
        import PyPDF2  # النسخة القديمة
        reader = PyPDF2.PdfFileReader(open(path, "rb"))
        pages = []
        for i in range(reader.numPages):
            try:
                pages.append(reader.getPage(i).extractText() or "")
            except Exception:
                pages.append("")
        text = "\n\n".join(pages).strip()
        if text:
            return text, "PyPDF2"
    except Exception:
        pass
    return _pdf_builtin(path), "المستخرج المدمج"


def extract_file(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        text, method = pdf_text(path)
        return text, method
    if ext == ".docx":
        return docx_text(path), "docx"
    raw = read_text_file(path)
    if ext in SUB_EXT:
        return subtitle_text(raw), "subtitle"
    if ext in (".html", ".htm"):
        title, text, _ = extract_page(raw.encode("utf-8", "replace"), "utf-8")
        return text, "html"
    return raw, "text"


def docs_for_subject(docs, want):
    """F61: تصفية المستندات على موضوع واحد.

    `--subject` كان بيتقبل وبيتساب، فالبحث كان بيرجع من كل الموضوعات.
    """
    want = (want or "").strip()
    if not want:
        return docs
    low = norm_ar(want)
    return [d for d in docs if low in norm_ar(d.get("subject") or "")]


def subjects_in(docs):
    return sorted({d.get("subject") for d in docs if d.get("subject")})


# ------------------------------------------------------------------ read
def round_digest(host, started):
    """ملخص اللي حصل في الجولة دي، من اللوج اللي بيتكتب أصلًا.

    اللوج ده كان بيتكتب ومحدش بيقراه. بنقراه هنا عشان السؤال اللي بيتسأل لما
    القراية تاخد وقت: إيه اللي حصل جواها؟ ما بنكتبش أي حاجة جديدة فيه، وما
    بنغيّرش اللي بيتسجّل.
    """
    out = {"switch": 0, "slow": 0, "refused": 0, "stop": None}
    path = os.path.join(MEM_DIR, "crawl.log")
    if not os.path.isfile(path):
        return out
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except Exception:
                    continue
                if row.get("host") != host:
                    continue
                if float(row.get("t") or 0) < started:
                    continue
                event = row.get("event")
                if event in ("switch", "switch_blocked"):
                    out["switch"] += 1
                elif event == "slow":
                    out["slow"] += 1
                elif event == "refused":
                    out["refused"] += 1
                elif event == "stop":
                    out["stop"] = row.get("why")
    except Exception:
        return out
    # اللوج بيكتب السبب مرتين: "time" و"3 refusals in a row". التاني جملة
    # إنجليزي، فبيتحول لكود من الجدول المشترك (refused). سبب مش معروف بيتقال
    # "وقفت" من غير تفصيل، عشان ما نطبعش جملة مخزنة بلغة واحدة في وضع التانية.
    if out["stop"] is not None:
        why = str(out["stop"])
        if why == "time":
            out["stop"] = "time"
        elif "refusal" in why:
            out["stop"] = "refused"
        else:
            out["stop"] = ""
    return out


def say_round_digest(host, started):
    """بس لو فيه حاجة تتقال. قراية نضيفة ما بتطبعش سطر أصفار."""
    d = round_digest(host, started)
    ar, en = [], []
    # كل بند "التسمية: الرقم" عشان الجمع ما يبقاش مشكلة والقراية تبقى واحدة.
    if d["switch"]:
        ar.append("تغيير الطريقة: %d" % d["switch"])
        en.append("method switches: %d" % d["switch"])
    if d["slow"]:
        ar.append("صفحات بطيئة: %d" % d["slow"])
        en.append("slow pages: %d" % d["slow"])
    if d["refused"]:
        ar.append("رفض من الموقع: %d" % d["refused"])
        en.append("refusals: %d" % d["refused"])
    if d["stop"]:
        ar.append("وقفت: %s" % stored_text(d["stop"]))
        en.append("stopped: %s" % stored_text(d["stop"], "en"))
    elif d["stop"] is not None:
        ar.append("وقفت في نص الجولة")
        en.append("stopped partway")
    if not en:
        return
    say2("  " + "، ".join(ar), "  " + ", ".join(en))


def crawl_log(event, **fields):
    """سجل تنظيم السرعة: كل تعديل بيتكتب، والسبب معاه."""
    path = os.path.join(MEM_DIR, "crawl.log")
    row = {"t": time.time(), "at": time.strftime("%Y-%m-%d %H:%M:%S"), "event": event}
    row.update(fields)
    try:
        guard_write(path)
        with open_out(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            f.flush()
    except Exception:
        pass


def queue_path(host=None):
    """طابور لكل موقع لوحده، عشان المصادر ما تمسحش طابور بعض."""
    if not host:
        return os.path.join(MEM_DIR, "queue.json")
    safe = re.sub(r"[^a-z0-9._-]+", "_", host.lower())
    return os.path.join(MEM_DIR, "queue-%s.json" % safe)


def clean_pending(pending):
    """F62: بيصلّح عناصر الطابور قبل ما القراية تعتمد عليها.

    العنصر المفروض يكون [url, depth]. طابور اتعدّل بالإيد أو من نسخة قديمة
    ممكن يكون فيه عنصر نص بس، أو عنصر تلاتة، أو حاجة مش مفهومة،
    وكان `url, depth = pending[0]` بيوقع القراية كلها. بنصلّح اللي ينفع وبنشيل الباقي.

    بيرجع (العناصر السليمة، عدد اللي اتشال).
    """
    good = []
    bad = 0
    for item in pending or []:
        if isinstance(item, str):
            good.append([item, 0])
        elif isinstance(item, (list, tuple)) and item and isinstance(item[0], str):
            depth = item[1] if len(item) > 1 and isinstance(item[1], int) else 0
            good.append([item[0], depth])
        else:
            bad += 1
    return good, bad


def load_queue(host=None):
    data = read_json(queue_path(host))
    if data is None and host:
        legacy = read_json(os.path.join(MEM_DIR, "queue.json"))
        if legacy and legacy.get("host") == host:
            save_queue(legacy, host)
            data = legacy
    if isinstance(data, dict) and "pending" in data:
        data["pending"], bad = clean_pending(data.get("pending"))
        if bad:
            data["repaired"] = int(data.get("repaired") or 0) + bad
    return data


def save_queue(queue, host=None):
    queue["updated"] = time.time()
    write_json(queue_path(host), queue)


def site_already_read(queue, host, seed, fresh):
    """هل الموقع ده اتقري لآخره، والصفحة اللي اتطلبت هي نفسها واحدة منهم؟

    F88: الشرط كان بيسأل عن الموقع بس، فلو المستخدم سمّى صفحة تانية على
    نفس الموقع كان الأمر بيقول «اتقري قبل كده» ويخرج من غير ما يجيبها.
    الصفحة اللي اسمها متسجل في done هي وحدها اللي بتتخطى.
    """
    if fresh or not queue:
        return False
    if queue.get("host") != host or queue.get("status") != "done":
        return False
    done = queue.get("done") or []
    return bool(done) and seed in done


def cmd_read(args):
    seed = normalize_url(args.url)
    if not seed:
        say("الرابط مش مفهوم: %s — لازم يبدأ بـ http أو https." % args.url)
        return 2
    host = host_of(seed)
    parsed = urllib.parse.urlsplit(seed)

    robots, rstatus, robots_url = fetch_robots(parsed.scheme, parsed.netloc)
    if rstatus == "missing":
        say("robots.txt: مفيش، فمفيش قواعد تمنع.")
    elif rstatus == "ok":
        say("robots.txt: اتقرا من %s." % robots_url)
    elif rstatus == "denied":
        say("robots.txt: الموقع رفض يعطيني الملف (%s)، فاعتبرت إن كل حاجة ممنوعة." % robots_url)
    else:
        say("مقدرتش أقرا robots.txt (%s). مش هكمّل من غير ما أعرف القواعد." % rstatus)
        say("مفيش حاجة اتقرت، والطابور ماتلمسش.")
        return 2

    allowed, rule = robots.allowed(parsed.path or "/")
    if not allowed:
        say("")
        say("الموقع رافض المسار ده في robots.txt، فمش هقراه:")
        say("  %s" % seed)
        say("  القاعدة اللي طبقته: %s" % rule)
        say("مش هلفّ عليها بحجة إني متصفح، ومش هعيد المحاولة.")
        say("الذاكرة زي ما هي. مفيش حاجة اتقرت، والطابور ماتلمسش.")
        return 3

    queue = load_queue(host)
    if site_already_read(queue, host, seed, getattr(args, "fresh", False)):
        say("الموقع ده اتقري قبل كده لآخره، والصفحة دي كمان: %s محفوظة في الذاكرة."
            % pages_word(len(queue["done"])))
        say("مفيش حاجة مستنية في الطابور، فمش هطلب من الموقع حاجة تاني.")
        say("لو عايز تعيد القراءة من الأول: ain read %s --fresh" % seed)
        say(READONLY_NOTE)
        return 0
    resuming = bool(queue and queue.get("host") == host and queue.get("status") in ("running", "capped")
                    and not args.fresh)
    if args.fresh:
        # --fresh معناها اقرا من الأول. قبل كده كانت بتسيب الطابور زي ما هو،
        # فالصفحة المطلوبة كانت موجودة في "اتقروا" وبتتخطى: الأمر بيقول إني هقراها
        # وبعدين بيقول "0 صفحة" ويكمّل بنجاح. الطابور بيتفضّى دلوقت.
        queue = {"seed": seed, "host": host, "status": "running",
                 "pending": [[seed, 0]], "done": [], "failed": {}, "blocked": [],
                 "started": time.time(), "pages_total": 0}
        save_queue(queue, host)
        say2("بقرا من الأول: نسيت اللي اتقرا قبل كده على الموقع ده، وهقرا الصفحة دي تاني.",
             "reading from the start: I forgot what was read before on this site, and I will read this page again.")
    elif resuming:
        say("فيه قراءة ناقصة على نفس الموقع، هكمّل من مكانها.")
    elif queue and queue.get("host") == host and queue.get("done"):
        say("الصفحة دي مش من اللي اتقروا قبل كده، فهقراها لوحدها.")
    else:
        carried = list(queue.get("done") or []) if (queue and queue.get("host") == host) else []
        queue = {"seed": seed, "host": host, "status": "running",
                 "pending": [[seed, 0]], "done": carried, "failed": {}, "blocked": [],
                 "started": time.time(), "pages_total": 0}
        save_queue(queue, host)

    done = set(queue["done"])
    fresh_queue = not resuming
    already = set()
    for known in load_index():
        if known.get("kind") == "page" and known.get("source"):
            already.add(known["source"])
    pending = queue["pending"]
    if queue.get("repaired"):
        say("  (%s في الطابور مش مفهومين، اتشالوا عشان القراية تكمل.)" % pages_word(queue["repaired"]))
        queue.pop("repaired", None)
    if seed not in done and all(item[0] != seed for item in pending):
        pending.insert(0, [seed, 0])

    delay = args.delay if args.delay is not None else DEFAULT_DELAY
    site_delay = robots.delay()
    if site_delay is not None:
        delay = max(delay, min(site_delay, 30.0))
        say("الموقع طالب فاصل %s ثانية بين الطلبات، فماشي عليه." % site_delay)
    budget = max(0, args.pages)          # 0 = تنظيم تلقائي حسب رد الموقع
    run_seconds = args.seconds or DEFAULT_RUN_SECONDS
    depth_limit = max(0, args.depth)

    say("")
    if budget:
        say("هقرا من %s، على نفس الموقع (%s)، بعمق %d، وبسقف %s في الجولة دي (سقف انت طلبته)."
            % (seed, host, depth_limit, pages_word(budget)))
    else:
        say("هقرا من %s، على نفس الموقع (%s)، بعمق %d." % (seed, host, depth_limit))
        say("مفيش سقف رقمي: بقرا وببص على رد الموقع. لو رفض أو اتقل، بهدي السرعة لوحدي وبقول السبب.")
    say("بين كل صفحة والتانية %s، والاسم اللي بقدّم بيه نفسه: %s." % (secs_word(delay), ain_fetch.UA))
    say("أقصى وقت للجولة: %s، ولو الموقع رفض %d مرات ورا بعض بوقف."
        % (elapsed_word(run_seconds), MAX_REFUSALS))
    say("")

    method = getattr(args, "method", "auto") or "auto"
    headed = bool(getattr(args, "headed", False))
    profile = os.path.join(HOME, "chrome")
    use_browser = (method == "browser")
    switched = False
    browser_fetched = 0
    browser_problem = None
    if method == "browser":
        ok, path = ain_fetch.browser_available()
        if not ok:
            say("")
            say("طلبت مسار المتصفح، بس مش متاح على الجهاز ده: %s." % path)
            say("مفيش حاجة اتقريت، والطابور ماتلمسش.")
            return 2
        say("هجيب الصفحات بمتصفح %s الحقيقي (بروفايل في %s)، والتحكم عن طريق DevTools على localhost."
            % (os.path.basename(path), profile))
    elif method == "http":
        say("هجيب بـ HTTP عادي بس، ومن غير ما أغيّر الطريقة لو اترفض.")
    else:
        ok, path = ain_fetch.browser_available()
        remembered = (queue or {}).get("prefer_method")
        if remembered == "browser" and ok:
            use_browser = True
            say("المرة اللي فاتت الموقع ده رفض HTTP عادي، فهبدأ بالمتصفح على طول (البروفايل اللي في .ain).")
        elif ok:
            say("هجيب بـ HTTP عادي الأول. لو الموقع رفض، بغيّر الطريقة وأجيب بمتصفح %s الحقيقي وأقولك."
                % os.path.basename(path))
        else:
            browser_problem = path
            say("هجيب بـ HTTP عادي. لو الموقع رفض، مش هقدر أغيّر الطريقة: %s." % path)

    def escalate(url, code, why):
        """يقرر يغيّر طريقة الجلب. بيرجع True لو الطريقة اتغيرت ولازم نعيد نفس الصفحة."""
        nonlocal use_browser, switched, browser_problem
        if use_browser or method == "http":
            return False
        ok, path = ain_fetch.browser_available()
        if not ok:
            browser_problem = path
            crawl_log("switch_blocked", host=host, url=url, code=code,
                      method_from="http", method_to="browser", why=path)
            say("    كنت هغيّر الطريقة وأجيب بمتصفح حقيقي، بس مش متاح: %s" % path)
            return False
        use_browser = True
        switched = True
        queue["prefer_method"] = "browser"
        crawl_log("switch", host=host, url=url, code=code, refusal=why,
                  method_from="http", method_to="browser")
        say("    القرار: بغيّر الطريقة. من هنا ورايح بجيب من الموقع ده بمتصفح %s الحقيقي، مش HTTP عادي."
            % os.path.basename(path))
        say("    اللي حصل: %s. اللي هعمل: نفس الصفحة من نفس البروفايل اللي في .ain." % why)
        return True

    first_browser_page = True
    fetched = 0
    skipped_seen = 0
    started = time.time()
    refusals = 0
    ok_streak = 0
    base_delay = delay
    retried = set()
    try:
        while pending:
            if budget and fetched >= budget:
                queue["status"] = "capped"
                save_queue(queue, host)
                say("")
                say("وقفت عند السقف اللي انت طلبته: %s في الجولة دي." % pages_word(budget))
                say("فاضل %s في الطابور. كمّل بـ: ain read %s --pages %d"
                    % (pages_word(len(pending)), seed, budget * 2))
                break
            if time.time() - started >= run_seconds:
                queue["status"] = "capped"
                save_queue(queue, host)
                crawl_log("stop", host=host, why="time", delay=round(delay, 2),
                          fetched=fetched, pending=len(pending))
                say("")
                say("وقفت لأن وقت الجولة خلص (%s). فاضل %s في الطابور، ونفس الأمر هيكمّل."
                    % (elapsed_word(run_seconds), pages_word(len(pending))))
                break
            url, depth = pending[0]
            if url in done:
                pending.pop(0)
                skipped_seen += 1
                continue
            if url in already and not (fresh_queue and url == seed):
                # مقروء قبل كده في الذاكرة، مش هنعيد تحميله
                pending.pop(0)
                done.add(url)
                queue["done"].append(url)
                save_queue(queue, host)
                skipped_seen += 1
                continue
            path = urllib.parse.urlsplit(url).path or "/"
            allowed, rule = robots.allowed(path)
            if not allowed:
                pending.pop(0)
                queue["blocked"].append([url, rule])
                save_queue(queue, host)
                say("  ممنوع بـ robots.txt: %s  (%s)" % (url, rule))
                continue
            time.sleep(delay)
            t0 = time.time()
            method_used = "browser" if use_browser else "http"
            try:
                if use_browser:
                    got = ain_fetch.fetch_browser(url, profile, headed=headed, say=say)
                else:
                    got = ain_fetch.fetch_http(url, timeout=TIMEOUT, max_bytes=MAX_BYTES)
                status, ctype = got["status"], got["ctype"]
                charset, data = got["charset"], got["data"]
                if got.get("truncated"):
                    # F85: الصفحة بتتقص عند حد القراية، والمحفوظ منها جزء.
                    say2("  الصفحة أكبر من %s، فالمحفوظ منها أول جزء بس: %s"
                         % (human(got.get("limit") or 0), url),
                         "  the page is bigger than %s, so only its first part is saved: %s"
                         % (human(got.get("limit") or 0), url))
                    crawl_log("truncated", host=host, url=url, limit=got.get("limit"))
            except ain_fetch.BrowserUnavailable as exc:
                crawl_log("method_failed", host=host, url=url, method="browser",
                          why=str(exc)[:200])
                say("  المتصفح مش متاح: %s" % exc)
                if method == "browser":
                    pending.pop(0)
                    queue["failed"][url] = "المتصفح مش متاح (%s)" % str(exc)[:80]
                    say("    مفيش طريقة تانية في الأمر ده، فسجلتها ومشيت.")
                else:
                    use_browser = False
                    browser_problem = str(exc)
                    say("    راجع لـ HTTP عادي، والسجل فيه إن الطريقة اتغيرت وما نفعتش.")
                save_queue(queue, host)
                continue
            except ain_fetch.BrowserRefused as exc:
                crawl_log("refused", host=host, url=url, method="browser",
                          code=exc.status, why=exc.reason[:200])
                pending.pop(0)
                queue["failed"][url] = "المتصفح اترفض (%s)" % exc.reason[:80]
                say("  المتصفح بردو اترفض: %s" % exc.reason)
                say("    مش هلفّ حواليه بحيلة تالتة؛ مسجلتها ومشيت.")
                save_queue(queue, host)
                continue
            except urllib.error.HTTPError as exc:
                took = time.time() - t0
                code = exc.code
                if code in (429, 503):
                    retry_after = 0
                    try:
                        retry_after = int(float(exc.headers.get("Retry-After") or 0))
                    except Exception:
                        retry_after = 0
                    old_delay = delay
                    delay = min(MAX_DELAY, max(delay * 2, float(retry_after)))
                    refusals += 1
                    crawl_log("backoff", host=host, url=url, code=code,
                              delay_from=round(old_delay, 2), delay_to=round(delay, 2),
                              retry_after=retry_after, refusals=refusals)
                    say("  الموقع رد %d، فهدّيت السرعة: الفاصل بقى %s بدل %s."
                        % (code, secs_word(delay), secs_word(old_delay)))
                    if retry_after:
                        say("    الموقع طلب استنى %d ثانية، فماشي على كلامه." % retry_after)
                    if url in retried:
                        if escalate(url, code, "HTTP %d بعد إعادة المحاولة بعد التهدية" % code):
                            save_queue(queue, host)
                            continue
                        pending.pop(0)
                        queue["failed"][url] = "HTTP %d بعد إعادة المحاولة" % code
                        say("    جربتها تاني بعد التهدية وبردو رفض، فسجلتها ومشيت.")
                    else:
                        retried.add(url)
                        say("    هجرب الصفحة دي تاني مرة واحدة بعد التهدية.")
                    save_queue(queue, host)
                    if refusals >= MAX_REFUSALS:
                        queue["status"] = "backed_off"
                        save_queue(queue, host)
                        crawl_log("stop", host=host,
                                  why="%d refusals in a row" % refusals,
                                  delay=round(delay, 2), fetched=fetched,
                                  pending=len(pending))
                        say("")
                        say("الموقع رفض %d مرات ورا بعض، فوقفت. مش هفضل أخبط على بابه."
                            % refusals)
                        say("  الفاصل وصل %s. فاضل %s في الطابور، ونفس الأمر هيكمّل بعدين."
                            % (secs_word(delay), pages_word(len(pending))))
                        break
                    continue
                if code in (401, 403, 451):
                    if escalate(url, code, "الموقع رد %d على طلب HTTP عادي" % code):
                        save_queue(queue, host)
                        continue
                    pending.pop(0)
                    queue["failed"][url] = "الموقع رد %d (HTTP عادي)" % code
                    say("  %d: %s — مسجل ومش هعيد." % (code, url))
                    save_queue(queue, host)
                    continue
                pending.pop(0)
                queue["failed"][url] = "HTTP %d" % code
                say("  %d: %s" % (code, url))
                save_queue(queue, host)
                continue
            except Exception as exc:
                if isinstance(exc, (ConnectionResetError, ssl.SSLError, ssl.SSLCertVerificationError)) \
                        and escalate(url, None, "اتصال HTTP اتقطع (%s)" % type(exc).__name__):
                    save_queue(queue, host)
                    continue
                pending.pop(0)
                queue["failed"][url] = str(exc)[:120]
                say("  فشل: %s (%s)" % (url, str(exc)[:80]))
                save_queue(queue, host)
                continue
            took = time.time() - t0
            if method_used == "browser" and first_browser_page:
                # أول صفحة بالمتصفح بتشيل وقت تشغيل المتصفح نفسه، مش وقت الموقع
                first_browser_page = False
                crawl_log("browser_ready", host=host, url=url, seconds=round(took, 2))
            elif took > SLOW_SECS:
                old_delay = delay
                delay = min(MAX_DELAY, delay * 1.5)
                crawl_log("slow", host=host, url=url, seconds=round(took, 2),
                          delay_from=round(old_delay, 2), delay_to=round(delay, 2))
                say("  الصفحة خدت %s (أكتر من %s)، فالموقع بيتقل: الفاصل بقى %s."
                    % (secs_word(took), secs_word(SLOW_SECS), secs_word(delay)))
            pending.pop(0)
            if method_used == "browser":
                browser_fetched += 1
            crawl_log("page", host=host, url=url, method=method_used,
                      status=status, bytes=len(data), seconds=round(took, 2))
            ctype = ctype or ""
            if "html" not in ctype.lower() and "text/" not in ctype.lower():
                queue["failed"][url] = "مش نص (%s)" % (ctype.split(";")[0] or "نوع مش معروف")
                say("  اتخطى (مش نص): %s" % url)
                save_queue(queue, host)
                continue
            title, text, links = extract_page(data, charset)
            entry = save_doc("page", url, title, text, extra={"host": host})
            done.add(url)
            queue["done"].append(url)
            queue["pages_total"] = queue.get("pages_total", 0) + 1
            fetched += 1
            refusals = 0
            ok_streak += 1
            if ok_streak >= 5 and delay > base_delay:
                old_delay = delay
                delay = max(base_delay, delay * 0.8)
                ok_streak = 0
                crawl_log("recover", host=host, delay_from=round(old_delay, 2),
                          delay_to=round(delay, 2))
                say("  الموقع ماشي تمام، فرجّعت السرعة شوية: الفاصل بقى %s." % secs_word(delay))
            via = " — بمتصفح كروم" if method_used == "browser" else ""
            if budget:
                say("  [%d/%d] %s  (%s)%s" % (fetched, budget, url, human(len(text.encode("utf-8"))), via))
            else:
                say("  [%d] %s  (%s)%s" % (fetched, url, human(len(text.encode("utf-8"))), via))
            if depth < depth_limit:
                for href in links:
                    nxt = normalize_url(href, base=url)
                    if not nxt or host_of(nxt) != host:
                        continue
                    if nxt in done or any(item[0] == nxt for item in pending):
                        continue
                    pending.append([nxt, depth + 1])
            save_queue(queue, host)
        else:
            queue["status"] = "done"
            save_queue(queue, host)
    except KeyboardInterrupt:
        save_queue(queue, host)
        say("")
        say("وقفت في نص الطريق (Ctrl-C). الحالة محفوظة: %s خلصوا، %s لسه في الطابور."
            % (pages_word(len(done)), pages_word(len(pending))))
        say("نفس الأمر هي كمّل من مكانه من غير ما يعيد تحميل اللي خلص.")
        return 130
    finally:
        ain_fetch.close_browsers()

    compact_index()
    took = time.time() - started
    stats = memory_stats()
    say("")
    say("خلصت الجولة في %s: %s اتقروا دلوقت." % (elapsed_word(took), pages_word(fetched)))
    # إيه اللي حصل جوه الجولة - من اللوج، وبس لو فيه حاجة فعلًا.
    say_round_digest(host, started)
    if fetched:
        say("  يعني %.2f صفحة في الثانية، والوسط %.2f ثانية للصفحة."
            % (fetched / took if took else 0, took / fetched))
    if skipped_seen:
        say("  %s كانوا متسجلين قبل كده فمش اتعاد تحميلهم." % pages_word(skipped_seen))
    if queue["blocked"]:
        say("  %s بـ robots.txt." % banned_word(len(queue["blocked"])))
    if browser_fetched:
        if switched:
            say("  منهم %s بمتصفح كروم الحقيقي بعد ما HTTP عادي اترفض." % pages_word(browser_fetched))
        else:
            say("  منهم %s بمتصفح كروم الحقيقي (إنت اللي طلبت المسار ده)." % pages_word(browser_fetched))
    if switched:
        say("  الطريقة اتغيرت في الجولة دي، والتسجيل بالطريقة والرفض في %s."
            % os.path.join(MEM_DIR, "crawl.log"))
    if browser_problem and not use_browser:
        say("  المتصفح مش متاح هنا (%s)، فالصفحات اللي اترفضت مسجلة كفشل — مش مقروءة." % browser_problem)
    if queue["failed"]:
        say("  %s (الأسباب محفوظة في %s)." % (failed_word(len(queue["failed"])), queue_path(host)))
    if queue["status"] == "capped":
        say("  الطابور لسه فيه %s. شغّل نفس الأمر تاني وهيكمل." % pages_word(len(pending)))
    say("")
    say("الذاكرة دلوقت: %s، %s." % (docs_word(stats["docs"]), chars_word(stats["chars"])))
    say(READONLY_NOTE)
    return 0


# ------------------------------------------------------------------ add
def walk_files(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames
                       if not d.startswith(".") and d.lower() not in
                       ("node_modules", "appdata", "windows", "program files", "programdata",
                        "__pycache__", "$recycle.bin", "system volume information")]
        for name in filenames:
            if name.startswith("."):
                continue
            yield os.path.join(dirpath, name)


def cmd_add(args):
    docs = load_index()
    known = {d["source"] for d in docs}
    targets = []
    for path in args.paths:
        full = os.path.abspath(os.path.expanduser(path))
        if os.path.isdir(full):
            targets.extend(sorted(walk_files(full)))
        elif os.path.isfile(full):
            targets.append(full)
        else:
            say("مش لاقي: %s" % full)
    say("هقرا %s وأحفظ نصهم في الذاكرة. الملفات نفسها مش هتتلمس." % files_word(len(targets)))
    added = skipped_type = skipped_known = 0
    failed = []
    started = time.time()
    for path in targets:
        ext = os.path.splitext(path)[1].lower()
        if ext not in SUPPORTED_EXT:
            skipped_type += 1
            continue
        if path in known:
            skipped_known += 1
            continue
        try:
            text, method = extract_file(path)
        except Exception as exc:
            failed.append((path, str(exc)[:100]))
            continue
        text = (text or "").strip()
        if not text:
            failed.append((path, "مفيش نص مقروء جواه"))
            continue
        save_doc("file", path, os.path.basename(path), text, extra={"ext": ext, "method": method})
        known.add(path)
        added += 1
        if added <= 50:
            say("  %s  (%s)" % (os.path.basename(path), human(len(text.encode("utf-8")))))
    compact_index()
    took = time.time() - started
    say("")
    say("خلصت في %s: %s اتضافوا." % (elapsed_word(took), files_word(added)))
    if skipped_known:
        say("  %s كانوا في الذاكرة قبل كده." % files_word(skipped_known))
    if skipped_type:
        say("  %s نوعهم مش مدعوم (النص، markdown، PDF، DOCX، والترجمات بس)." % files_word(skipped_type))
    if failed:
        say("  %s مقدرتش أطلع منهم نص:" % files_word(len(failed)))
        for path, reason in failed[:10]:
            say("    - %s  (%s)" % (path, reason))
        if len(failed) > 10:
            say("    و%s غيرهم." % files_word(len(failed) - 10))
    stats = memory_stats()
    say("")
    say("الذاكرة دلوقت: %s (%d صفحات، %d ملفات)، %s."
        % (docs_word(stats["docs"]), stats["pages"], stats["files"], chars_word(stats["chars"])))
    say(READONLY_NOTE)
    return 0


# ------------------------------------------------------------------ ask


STOP = set("""
ايه إيه مين هو هي هم هما اللي اللي انت إنت انا أنا احنا إحنا في فى من على علي عن الى إلى
ازاي إزاي ليه لماذا امتى إمتى متى فين أين كام كم هل ده دي دا دة كده كدا ولا او أو ثم
بس ما لا إن أن كان كانت كانوا يكون تكون ال و يا اي أي كل بعد قبل لما عشان علشان
the a an of in on at to for from and or is are was were be been what who whom which
how why when where does do did can could would should i you he she it we they this that
""".split())


def _tokens(text):
    return [t for t in norm_ar(text).split() if t]


def retrieve_question(question, docs, limit=3):
    """بيرجّع أفضل المقاطع للسؤال. مابيطلبش كل الكلمات في سطر واحد زي البحث العادي."""
    terms = [t for t in _tokens(question) if t not in STOP and len(t) >= 3]
    if not terms:
        terms = _tokens(question)
    if not terms:
        return []
    variants = []
    for term in terms:
        group = {term}
        if term.startswith("ال") and len(term) > 4:
            group.add(term[2:])
        variants.append(group)
    need = 2 if len(terms) >= 2 else 1
    candidates = []
    bodies = {}
    for entry in docs:
        text = read_doc_text(entry)
        if text is None:
            continue
        body = text.split("\n")[HEADER_LINES:]
        for idx, line in enumerate(body):
            norm = norm_ar(line)
            if not norm:
                continue
            hits = sum(1 for group in variants if any(term in norm for term in group))
            if hits >= need:
                candidates.append((hits, entry["id"], idx))
                bodies[entry["id"]] = (entry, body)
    candidates.sort(key=lambda c: -c[0])
    chosen = []
    used = set()
    for hits, doc_id, idx in candidates:
        key = (doc_id, idx // 3)
        if key in used:
            continue
        used.add(key)
        entry, body = bodies[doc_id]
        start = max(0, idx - 1)
        end = min(len(body), idx + 2)
        passage = "\n".join(line for line in body[start:end] if line.strip())
        chosen.append({"entry": entry, "line": start + 1, "passage": passage[:700],
                       "score": hits * 10})
        if len(chosen) >= limit:
            break
    return chosen


def _timing_line(result):
    bits = []
    if result.get("secs"):
        bits.append("%.1f ثانية" % result["secs"])
    if result.get("tok_s"):
        bits.append("%.0f توكن/ثانية" % result["tok_s"])
    if result.get("rss_mb"):
        bits.append("أعلى رام %s" % human(int(result["rss_mb"]) * 1024 * 1024))
    return " | ".join(bits)


def _print_sources(passages, cited=None):
    say("")
    say("المصادر:")
    for index, passage in enumerate(passages, start=1):
        if cited and index not in cited:
            continue
        say("  [%d] %s  (السطر %d)" % (index, passage["src"], passage["line"]))
        for line in passage["text"].split("\n")[:3]:
            say("      | %s" % line[:220])


def answer_flow(args, shown, docs, hits):
    """يرجّع كود خروج لو خلّص، أو None لو المفروض نكمّل بالبحث العادي."""
    import ain_brain

    question = " ".join(shown)
    say("السؤال: %s" % question)
    if not hits:
        say("الذاكرة مفيهاش ولا مقطع فيه الكلمات دي، فمفيش إجابة أعرضها.")
        say("ومش هسأل الموديل: لو رد هنا يبقى بيرد من بره النص اللي عندي.")
        say("اتفتش في %s." % docs_word(len(docs)))
        say("")
        say(READONLY_NOTE)
        return 0
    if not ain_brain.is_installed():
        say("مفيش عقل متسطب، فمفيش إجابة من موديل. دي المقاطع اللي لقيتها في الذاكرة.")
        say("لو عايز العقل: ain brain setup")
        for hit in hits:
            say("")
            say("  %s" % hit["entry"]["source"])
            if hit["entry"].get("title"):
                say("  العنوان: %s" % hit["entry"]["title"])
            say("  السطر %d:" % hit["line"])
            for line in hit["passage"].split("\n")[:4]:
                say_data("    | %s" % line[:240])
        say("")
        say(READONLY_NOTE)
        return 0

    passages = []
    for hit in hits[:2]:
        flat = " ".join(line.strip() for line in hit["passage"].split("\n") if line.strip())
        passages.append({"src": hit["entry"]["source"], "line": hit["line"], "text": flat[:400]})
    say("بسأل الموديل المحلي على %s من الذاكرة." % files_word(len(passages)))
    result = ain_brain.answer(question, passages)
    reason = result.get("reason")

    if result.get("ok"):
        say("")
        say("الإجابة:")
        for line in result["text"].split("\n"):
            if line.strip():
                say("  %s" % line.strip())
        _print_sources(passages, result.get("cited"))
        timing = _timing_line(result)
        if timing:
            say("")
            say("  (%s)" % timing)
        say("")
        say(READONLY_NOTE)
        return 0

    if reason == "refusal":
        say("")
        say("الموديل شاف المقاطع وقال: مفيش في النص إجابة على السؤال ده.")
        say("فمفيش إجابة. ومش هجاوب من معرفتي، ولا من بره الكتب.")
        _print_sources(passages)
        timing = _timing_line(result)
        if timing:
            say("")
            say("  (%s)" % timing)
        say("")
        say(READONLY_NOTE)
        return 0

    if reason == "no_citation":
        say("")
        say("الموديل رد من غير ما يشاور على أي مقطع، فمش هعرضه كإجابة موثقة.")
        say("نصه زي ما هو، ومش منسوب لكتاب:")
        say("  «%s»" % result.get("text", "")[:400])
        _print_sources(passages)
        say("")
        say("الأولى تشوف المقاطع بنفسك: ain ask %s" % " ".join(shown))
        say(READONLY_NOTE)
        return 0

    say("")
    if reason == "empty_model":
        say("الموديل مردش بحاجة، فمفيش إجابة.")
    else:
        say("حصلت مشكلة في تشغيل الموديل: %s" % (result.get("error") or reason))
        say("فمفيش إجابة من العقل.")
    _print_sources(passages)
    say("")
    say(READONLY_NOTE)
    return 0



def record_passage_pick(hit):
    """المرصد: المقطع اللي اتاخد، وعدد سطوره المتتالية، وعدّ الكلمات، والرقم القديم."""
    try:
        import ain_obs
        ain_obs.record(
            "memory.passage_pick", str(hit.get("line")) + ":" + str((hit.get("entry") or {}).get("source", ""))[:60],
            {"name": "memory.passage_lines", "value": int(hit.get("group_lines") or 0),
             "unit": "consecutive matching lines",
             "inputs": {"line": hit.get("line"), "occurrences": hit.get("occurrences"),
                        "before_score": hit.get("before_score"),
                        "before_measure": "lines x 10 + occurrences"}},
            "")
    except Exception:
        return None

def cmd_ask(args):
    shown = [w for w in args.words if w.strip()]
    words = [norm_ar(w) for w in shown]
    words = [w for w in words if w]
    want = getattr(args, "subject", None)
    if getattr(args, "answer", False):
        docs = load_index()
        if not docs:
            say("الذاكرة فاضية. اقرا صفحة أو ضيف ملف الأول: ain read <url> / ain add <path>")
            return 2
        docs = docs_for_subject(docs, want)
        if not docs:
            say("مفيش حاجة في الذاكرة تحت الموضوع ده: %s" % want)
            return 2
        hits = retrieve_question(" ".join(shown), docs)
        return answer_flow(args, shown, docs, hits)
    if not words:
        say("اكتب كلمة على الأقل: ain ask عقد الإيجار")
        return 2
    docs = load_index()
    if not docs:
        say("الذاكرة فاضية. اقرا صفحة أو ضيف ملف الأول: ain read <url> / ain add <path>")
        return 2
    if want:
        docs = docs_for_subject(docs, want)
        if not docs:
            say("مفيش حاجة في الذاكرة تحت الموضوع ده: %s" % want)
            names = subjects_in(load_index())
            say("الموضوعات اللي عندي: %s" % ("، ".join(names) if names else "مفيش ولا موضوع مسجل"))
            say(READONLY_NOTE)
            return 0
        say("بدوّر في موضوع: %s" % want)
    if not getattr(args, "answer", False):
        say("ده بحث في النص اللي عندي، مش إجابة. مفيش موديل هنا بيقرا ويرد.")
    say("بدوّر على: %s في %s." % (" + ".join(shown), docs_word(len(docs))))
    say("")
    hits = []
    scanned_chars = 0
    missing = 0
    for entry in docs:
        text = read_doc_text(entry)
        if text is None:
            missing += 1
            continue
        scanned_chars += len(text)
        lines = text.split("\n")
        body = lines[HEADER_LINES:]
        norms = [norm_ar(line) for line in body]
        matched = []
        for idx, norm in enumerate(norms):
            if all(w in norm for w in words):
                matched.append(idx)
        if not matched:
            continue
        groups = []
        for idx in matched:
            if groups and idx - groups[-1][-1] <= 2:
                groups[-1].append(idx)
            else:
                groups.append([idx])
        for group in groups:
            start = max(0, group[0] - 1)
            end = min(len(body), group[-1] + 2)
            passage = "\n".join(line for line in body[start:end] if line.strip())
            # المقطع اللي فيه سطور متتالية أكتر هو اللي بيجاوب، ولو اتساوى
            # اتنين بعدد السطور اللي فيهم، عدد مرات الكلمة هو اللي بيفصل.
            # قبل كده كان فيه ١٠ مضروبة في عدد السطور: رقم مزوّق بيقول إن سطر
            # زيادة يساوي ١٠ مرات كلمة، من غير أي حاجة تتقاس تقول كده.
            occurrences = sum(norm_ar(passage).count(w) for w in words)
            hits.append({"entry": entry, "line": start + 1, "passage": passage[:700],
                         "passage_cut": len(passage) > 700, "passage_len": len(passage),
                         "group_lines": len(group), "occurrences": occurrences,
                         "before_score": len(group) * 10 + occurrences})
    hits.sort(key=lambda h: (-h["group_lines"], -h["occurrences"]))
    say("لقيت %d مقطع في %s. النص اللي اتقرا: %s."
        % (len(hits), docs_word(len(docs)), chars_word(scanned_chars)))
    if missing:
        say("  (%s مستند مفقود من الفولدر، اتخطى.)" % files_word(missing))
    if not hits:
        say("")
        say("مفيش أي مقطع فيه كل الكلمات دي مع بعض. جرّب كلمة أقل أو كلمة تانية.")
        say(READONLY_NOTE)
        return 0
    for hit in hits[: args.limit]:
        record_passage_pick(hit)
        entry = hit["entry"]
        say("")
        if entry["kind"] == "page":
            say("  %s" % entry["source"])
            if entry.get("title"):
                say("  العنوان: %s" % entry["title"])
        else:
            say("  %s" % entry["source"])
            if entry.get("title"):
                say("  الملف: %s" % entry["title"])
        say("  السطر %d من نص المستند، اتجمع %s" % (hit["line"], ago(entry["at"])))
        if hit.get("passage_cut"):
            say2("      (المقطع أطول من ٧٠٠ حرف: اللي تحت أوله بس، والنص الكامل في: %s)"
                 % entry["source"],
                 "      (the passage is longer than 700 characters: below is only its start, the full text is in: %s)"
                 % entry["source"])
        for line in hit["passage"].split("\n"):
            shown, cut = clip_text(line, 300)
            say_data("    | %s" % shown)
            if cut:
                say2("      (السطر أطول من 300 حرف، واللي فوق أوله)",
                     "      (the line is longer than 300 characters; above is its start)")
    if len(hits) > args.limit:
        say("")
        say("  و%d مقطع غيرهم (استخدم --limit)." % (len(hits) - args.limit))
    say("")
    say(READONLY_NOTE)
    return 0


# ------------------------------------------------------------------ cli
def add_subcommands(sub):
    p = sub.add_parser("read", help="يقرا موقع ويحفظ نص صفحاته في الذاكرة")
    p.add_argument("url")
    p.add_argument("--pages", type=int, default=0,
                   help="سقف صفحات يدوي (0 = تنظيم تلقائي حسب رد الموقع)")
    p.add_argument("--seconds", type=int, default=0,
                   help="أقصى وقت للجولة بالثواني (افتراضي 1200)")
    p.add_argument("--depth", type=int, default=DEFAULT_DEPTH, help="لحد أي عمق يمشي (افتراضي 2)")
    p.add_argument("--delay", type=float, default=None, help="فاصل بين الطلبات بالثواني (افتراضي 1)")
    p.add_argument("--fresh", action="store_true", help="يبدأ من الأول بدل ما يكمّل")
    p.add_argument("--method", choices=("auto", "http", "browser"), default="auto",
                   help="طريقة الجلب: auto (HTTP وبعدين متصفح لو اترفض)، http، أو browser")
    p.add_argument("--headed", action="store_true",
                   help="يخلي نافذة المتصفح ظاهرة بدل ما تشتغل مخفية")
    p.set_defaults(func=cmd_read)

    p = sub.add_parser("add", help="يضيف ملفات أو فولدرات للذاكرة")
    p.add_argument("paths", nargs="+")
    p.set_defaults(func=cmd_add)

    p = sub.add_parser("ask", help="يبحث في النص اللي اتحفظ ويرجع المقاطع")
    p.add_argument("words", nargs="+")
    p.add_argument("--limit", type=int, default=5)
    p.add_argument("--answer", action="store_true",
                   help="يجاوب من الذاكرة بموديل محلي، ومصادره معاه")
    p.add_argument("--subject", default=None, help="يبحث في موضوع واحد بس")
    p.set_defaults(func=cmd_ask)
