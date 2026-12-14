#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""عين (ain) - البحث بالمعنى.

بيحوّل نص الذاكرة لمتجهات بموديل bge-m3 (متعدد اللغات)، ويخزّن المتجهات
جنب النص في .ain\\memory\\vectors، وبيدوّر بالمعنى مش بالكلمة.

لو الموديل مش متسطّب أو المشغّل مش شغال، بيرجع للبحث بالكلمات ويقول ده صريح.
بيقرا بس: ما بيكتبش أي حاجة بره فولدر بيانات عين.
"""

import base64
import json
import math
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from array import array

from ain_core import (
    open_out,
    VERSION,
    HOME,
    READONLY_NOTE,
    human,
    files_word,
    docs_word,
    chars_word,
    elapsed_word,
    dt,
    say,
    say2,
    read_json,
    write_json,
)

MODEL = {
    "key": "bge-m3",
    "name": "bge-m3",
    "repo": "gpustack/bge-m3-GGUF",
    "file": "bge-m3-Q8_0.gguf",
    "size": 634553760,
    "dim": 1024,
    "license": "MIT (الموديل الأصلي BAAI/bge-m3، ونسخة GGUF من gpustack/bge-m3-GGUF)",
    "url": "https://huggingface.co/gpustack/bge-m3-GGUF/resolve/main/bge-m3-Q8_0.gguf?download=true",
}

CHUNK_CHARS = 700
CHUNK_OVERLAP = 120
BATCH = 8
MIN_CHUNK = 40


def vec_dir():
    import ain_mem
    return os.path.join(ain_mem.MEM_DIR, "vectors")


def chunks_path():
    return os.path.join(vec_dir(), "chunks.jsonl")


def meta_path():
    return os.path.join(vec_dir(), "meta.json")


def model_dir():
    import ain_brain
    return ain_brain.MODELS_DIR()


def model_path():
    return os.path.join(model_dir(), MODEL["file"])


def server_binary():
    """llama-server جنب llama-cli اللي ain brain نزّله."""
    import ain_brain
    cli = ain_brain.find_runner()
    if not cli:
        return None
    name = "llama-server.exe" if os.name == "nt" else "llama-server"
    candidate = os.path.join(os.path.dirname(cli), name)
    return candidate if os.path.isfile(candidate) else None


# ------------------------------------------------------------------ server
def gb_word(n):
    """حجم بالإنجليزي للسطر الإنجليزي: human() بترجع وحدات عربية دايمًا."""
    for unit, size in (("GB", 1024 ** 3), ("MB", 1024 ** 2), ("KB", 1024)):
        if n >= size:
            return "%.1f %s" % (n / float(size), unit)
    return "%d bytes" % n


def free_port():
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
    finally:
        s.close()


class Engine:
    START_ATTEMPTS = 3
    SLOW_ATTEMPTS = 2
    READY_SECONDS = 180

    def __init__(self):
        self.proc = None
        self.port = None

    def __enter__(self):
        binary = server_binary()
        if not binary:
            raise RuntimeError("مفيش مشغّل llama.cpp (شغّل: ain brain setup)")
        path = model_path()
        if not os.path.isfile(path):
            raise RuntimeError("موديل المتجهات مش متسطّب (شغّل: ain vec setup)")
        # F84: البورت بيتحجز ساعة وبعدين المشغّل بيفتحه بعدين، فممكن حد ياخده
        # في النص. دلوقتي لو المشغّل وقف فورًا، بنجرّب بورت تاني مش بنستسلم.
        last = None
        slow_tries = 0
        for _attempt in range(self.START_ATTEMPTS):
            self.port = free_port()
            args = [binary, "-m", path, "--embedding", "--port", str(self.port),
                    "-c", "512", "-b", "512", "-ub", "512", "--no-webui"]
            self.proc = subprocess.Popen(args, cwd=os.path.dirname(binary),
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            ok, why, kind = self._wait_ready()
            if ok:
                return self
            last = why
            self._stop()
            if kind == "timeout":
                # مشغّل شغال ومش بيرد: ده مش بورت مأخوذ، لكن ممكن يكون بداية
                # بطيئة على جهاز تعبان. محاولة تانية واحدة بس، وبعدها رسالة
                # بتقول اللي حصل واللي يتعمل — مش استنيا أطول ولا فشل من أول مرة.
                slow_tries += 1
                if slow_tries >= self.SLOW_ATTEMPTS:
                    raise RuntimeError(
                        "المشغّل فتح على 127.0.0.1:%d بس ماردش في %d ثانية، ومحاولتين زي كده "
                        "مش هيزودوا حاجة. جرّب: ain vec setup (يتأكد إن الموديل كامل)، "
                        "ولو فيه نسخة قديمة شغالة سيبها تخلص أو اقفلها."
                        % (self.port, self.READY_SECONDS))
                continue
        raise RuntimeError("المشغّل مقامش بعد %d محاولات: %s" % (self.START_ATTEMPTS, last))

    def _wait_ready(self):
        """(نجح؟، السبب، نوع الفشل: died أو timeout)."""
        deadline = time.time() + self.READY_SECONDS
        while time.time() < deadline:
            if self.proc.poll() is not None:
                return False, "وقف فورًا (كود %s)" % self.proc.returncode, "died"
            try:
                with urllib.request.urlopen("http://127.0.0.1:%d/health" % self.port, timeout=2) as r:
                    if r.status == 200:
                        return True, "", ""
            except Exception:
                time.sleep(0.5)
        return False, "مقامش في الوقت المتوقع", "timeout"

    def _stop(self):
        if not self.proc:
            return
        try:
            if self.proc.poll() is None:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=10)
                except Exception:
                    self.proc.kill()
        except Exception:
            pass
        self.proc = None

    def __exit__(self, *exc):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except Exception:
                self.proc.kill()
        return False

    def embed(self, texts):
        body = json.dumps({"input": texts, "model": MODEL["name"]}).encode("utf-8")
        req = urllib.request.Request(
            "http://127.0.0.1:%d/v1/embeddings" % self.port, data=body,
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=600) as r:
            data = json.load(r)
        return [item["embedding"] for item in data["data"]]


# ------------------------------------------------------------------ vectors
def pack(vec):
    return base64.b64encode(array("f", vec).tobytes()).decode("ascii")


def unpack(text):
    raw = base64.b64decode(text.encode("ascii"))
    arr = array("f")
    arr.frombytes(raw)
    return arr


MIN_COSINE = 0.25
"""أقل تشابه يبقى دليل. تحت كده المقطع بيتشال من النتايج، وعدد اللي اتشال
بيتقال — السكوت عن مقطع ضعيف بيخلي القايمة كلها تبدو أقوى من حقيقتها."""


def rank(pairs, limit=None, floor=MIN_COSINE):
    """ترتيب المقاطع: الرقم محسوب، والترتيب ثابت لنفس المدخلات.

    - الترتيب بالتشابه، وبعد تقريبه لأربع خانات، ثم بالمصدر ثم برقم السطر.
      نفس المدخلات = نفس الترتيب في كل مرة.
    - اللي تحت الحد بيتمسح، وبيرجع عدد اللي اتمسح مع النتايج.
    """
    scored = []
    dropped = 0
    for score, row in pairs:
        value = round(float(score), 4)
        if value < floor:
            dropped += 1
            continue
        scored.append((value, str(row.get("d", "")), int(row.get("l", 0) or 0), row))
    scored.sort(key=lambda item: (-item[0], item[1], item[2]))
    hits = [{"score": s, "doc": d, "line": l, "row": r} for (s, d, l, r) in scored]
    if limit is not None:
        hits = hits[: int(limit)]
    return hits, dropped


def cosine(a, b):
    num = 0.0
    na = 0.0
    nb = 0.0
    for x, y in zip(a, b):
        num += x * y
        na += x * x
        nb += y * y
    if na <= 0 or nb <= 0:
        return 0.0
    return num / math.sqrt(na * nb)


def split_chunks(text):
    """بيرجّع [(سطر البداية، النص)] — فقرات، والفقرة الطويلة بتتقسم بتراكب."""
    lines = text.split("\n")
    out = []
    start = None
    buf = []
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            if buf:
                out.append((start, "\n".join(buf)))
                buf = []
                start = None
            continue
        if start is None:
            start = idx
        buf.append(stripped)
    if buf:
        out.append((start, "\n".join(buf)))

    pieces = []
    for start_line, block in out:
        if len(block) <= CHUNK_CHARS:
            if len(block) >= MIN_CHUNK:
                pieces.append((start_line, block))
            continue
        offset = 0
        while offset < len(block):
            piece = block[offset:offset + CHUNK_CHARS]
            if len(piece) >= MIN_CHUNK:
                pieces.append((start_line, piece))
            offset += CHUNK_CHARS - CHUNK_OVERLAP
    return pieces


def load_chunks():
    rows = []
    path = chunks_path()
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


def load_meta():
    return read_json(meta_path(), {}) or {}


def word_search(shown, limit):
    """البحث القديم بالكلمات — بيستخدم كخط رجوع."""
    import ain_mem
    args = type("A", (), {})()
    args.words = shown
    args.limit = limit
    args.answer = False
    args.subject = None
    return ain_mem.cmd_ask(args)


# ------------------------------------------------------------------ commands
def cmd_vec_setup(args):
    import ain_brain
    path = model_path()
    say("عين: موديل البحث بالمعنى")
    say("  الموديل: %s" % MODEL["name"])
    say("  المصدر: huggingface.co/%s" % MODEL["repo"])
    say("  الملف: %s — %s" % (MODEL["file"], human(MODEL["size"])))
    say("  الترخيص: %s" % MODEL["license"])
    say("  بيتحط في: %s" % model_dir())
    say("  بيدوّر ١٠٢٤ رقم لكل مقطع، وبيفهم عربي وإنجليزي و١٠٠ لغة تانية.")
    say("")
    if os.path.isfile(path) and os.path.getsize(path) == MODEL["size"]:
        say("  الملف موجود خلاص، مش هعيد التنزيل.")
    else:
        if not getattr(args, "yes", False):
            say2("  ده اللي هيتنزّل: %s. مفيش ولا ملف اتنزّل." % human(MODEL["size"]),
                 "  That is %s to download. No file has been downloaded." % gb_word(MODEL["size"]))
            say2("  لو ده اللي عايزه: ain vec setup --yes",
                 "  If that is what you want: ain vec setup --yes")
            return 2
        say("  بنزّل دلوقت. لو اتقطع، نفس الأمر بيكمّل من مكانه.")
        try:
            _, got, took = ain_brain.download(MODEL["url"], path, MODEL["size"], MODEL["file"])
        except KeyboardInterrupt:
            say("  اتقطع. الجزء محفوظ، ونفس الأمر هيكمّل.")
            return 130
        except Exception as exc:
            say("  التنزيل فشل: %s" % exc)
            return 2
        say("  نزل %s في %s." % (human(got), elapsed_word(took)))
    binary = server_binary()
    say("  المشغّل: %s" % (binary or "مش موجود — شغّل ain brain setup الأول"))
    write_json(meta_path(), {
        "model": MODEL["name"], "file": MODEL["file"], "dim": MODEL["dim"],
        "license": MODEL["license"], "chunk_chars": CHUNK_CHARS,
        "overlap": CHUNK_OVERLAP, "created": dt(time.time()),
    })
    say("")
    say("بعد كده: ain vec index   ثم   ain vec ask كلمات")
    say(READONLY_NOTE)
    return 0


def cmd_vec_index(args):
    import ain_mem
    docs = ain_mem.load_index()
    if not docs:
        say("الذاكرة فاضية. اقرا صفحة أو ضيف ملف الأول: ain read <url> / ain add <path>")
        return 2
    if not os.path.isfile(model_path()):
        say("موديل المتجهات مش متسطّب. شغّل: ain vec setup")
        return 2
    os.makedirs(vec_dir(), exist_ok=True)
    started = time.time()
    say("عين: تحويل الذاكرة لمتجهات (%s)." % MODEL["name"])
    say("  المستندات: %s" % docs_word(len(docs)))
    total_chunks = 0
    written = 0
    tmp = chunks_path() + ".tmp"
    try:
        with Engine() as engine, open_out(tmp, "w", encoding="utf-8") as out:
            batch, pending = [], []

            def flush():
                nonlocal written
                if not batch:
                    return
                vectors = engine.embed([c["text"] for c in batch])
                for chunk, vec in zip(batch, vectors):
                    row = {"d": chunk["d"], "l": chunk["l"], "t": len(chunk["text"]),
                           "v": pack(vec)}
                    out.write(json.dumps(row, ensure_ascii=False) + "\n")
                    written += 1
                out.flush()
                batch.clear()

            for entry in docs:
                text = ain_mem.read_doc_text(entry)
                if text is None:
                    continue
                body_lines = text.split("\n")[ain_mem.HEADER_LINES:]
                body = "\n".join(body_lines)
                ident = ain_mem.doc_id(entry["source"])
                for line_no, piece in split_chunks(body):
                    total_chunks += 1
                    batch.append({"d": ident, "l": line_no, "text": piece})
                    if len(batch) >= BATCH:
                        flush()
                        if total_chunks % 40 == 0:
                            sys.stdout.write("\r  ... %d مقطع" % written)
                            sys.stdout.flush()
            flush()
    except KeyboardInterrupt:
        say("")
        say("اتوقف في النص. الملف الناقص اتشال، والمتجهات القديمة زي ما هي.")
        try:
            os.remove(tmp)
        except OSError:
            pass
        return 130
    except Exception as exc:
        say("  وقفت: %s" % exc)
        try:
            os.remove(tmp)
        except OSError:
            pass
        say("  المتجهات القديمة زي ما هي، ومفيش حاجة اتغيرت.")
        return 2
    os.replace(tmp, chunks_path())
    meta = load_meta()
    meta.update({"model": MODEL["name"], "dim": MODEL["dim"], "docs": len(docs),
                 "chunks": written, "built": dt(time.time())})
    write_json(meta_path(), meta)
    say("")
    say("  اتكتب %d مقطع من %s في %s."
        % (written, docs_word(len(docs)), elapsed_word(time.time() - started)))
    say("  المتجهات في: %s" % vec_dir())
    say("  النص نفسه ما اتغيرش: المتجهات جنبه، مش بداله.")
    say("بعد كده: ain vec ask كلمات")
    say(READONLY_NOTE)
    return 0


def cmd_vec_ask(args):
    import ain_mem
    shown = [w for w in args.words if w.strip()]
    if not shown:
        say("اكتب كلمة على الأقل: ain vec ask عقد الإيجار")
        return 2
    rows = load_chunks()
    if not rows:
        say("مفيش متجهات لسه، فمفيش بحث بالمعنى. شغّل: ain vec index")
        say("وبدوّر بالكلمات دلوقت:")
        say("")
        return word_search(shown, args.limit)
    try:
        with Engine() as engine:
            query = engine.embed([" ".join(shown)])[0]
    except Exception as exc:
        say("محرك المتجهات مش شغال (%s)." % exc)
        say("برجع للبحث بالكلمات، وده بحث بالكلمة مش بالمعنى:")
        say("")
        return word_search(shown, args.limit)

    pairs = []
    for row in rows:
        try:
            vec = unpack(row["v"])
        except Exception:
            continue
        pairs.append((cosine(query, vec), row))
    hits, dropped = rank(pairs, limit=args.limit)

    say("عين: بحث بالمعنى (%s)" % MODEL["name"])
    say("  بدوّر على: %s" % " + ".join(shown))
    say("  المقاطع: %d من %s" % (len(rows), docs_word(len({r["d"] for r in rows}))))
    say("  الترتيب بالتشابه، والحد الأدنى %.2f؛ %d مقطع تحت الحد ما اتعرضش." % (MIN_COSINE, dropped))
    say("")
    docs = {ain_mem.doc_id(entry["source"]): entry for entry in ain_mem.load_index()}
    shown_count = 0
    for hit in hits:
        score, row = hit["score"], hit["row"]
        entry = docs.get(row["d"])
        if not entry:
            continue
        text = ain_mem.read_doc_text(entry)
        if text is None:
            continue
        lines = text.split("\n")[ain_mem.HEADER_LINES:]
        start = row["l"]
        piece = "\n".join(lines[start:start + 12])
        piece = piece[: row.get("t", 400)]
        shown_count += 1
        say("  %.3f  %s" % (score, entry["source"]))
        if entry.get("title"):
            say("         %s" % entry["title"])
        say("         السطر %d" % (start + 1))
        for line in piece.split("\n")[:4]:
            if line.strip():
                say("           | %s" % line.strip()[:220])
        say("")
    if not shown_count:
        say("  مفيش نتايج. جرّب كلمات تانية، أو: ain ask %s" % " ".join(shown))
    say("  الرقم اللي قبل كل نتيجة هو قد إيه قريب بالمعنى (من ١ لـ١).")
    say(READONLY_NOTE)
    return 0


def cmd_vec_status(args):
    import ain_brain
    meta = load_meta()
    rows = load_chunks()
    path = model_path()
    say("عين: البحث بالمعنى")
    say("  الموديل: %s (%s)" % (MODEL["name"], MODEL["license"]))
    if os.path.isfile(path):
        say("  الملف: %s — %s في %s" % (MODEL["file"], human(os.path.getsize(path)), model_dir()))
    else:
        say("  الملف: مش متسطّب. شغّل: ain vec setup")
    say("  المشغّل: %s" % (server_binary() or "مش موجود (شغّل ain brain setup)"))
    if rows:
        docs = len({r["d"] for r in rows})
        size = os.path.getsize(chunks_path())
        say("  المتجهات: %d مقطع من %s، %s على القرص."
            % (len(rows), docs_word(docs), human(size)))
        if meta.get("built"):
            say("  آخر بناء: %s" % meta["built"])
        if meta.get("model") and meta["model"] != MODEL["name"]:
            say("  تنبيه: المتجهات اتعملت بموديل تاني (%s). شغّل: ain vec index" % meta["model"])
    else:
        say("  المتجهات: مفيش. شغّل: ain vec index")
    say("  من غير موديل، `ain ask` بيدوّر بالكلمات زي الأول — وده شغال دايمًا.")
    say(READONLY_NOTE)
    return 0


def add_subcommands(sub):
    p = sub.add_parser("vec", help="البحث بالمعنى: تنزيل موديل المتجهات، بناء المتجهات، والسؤال")
    dsub = p.add_subparsers(dest="action")

    q = dsub.add_parser("setup", help="ينزّل موديل bge-m3 (متعدد اللغات) جوه فولدر البيانات")
    q.add_argument("--yes", action="store_true", help="من غير سؤال قبل التنزيل")
    q.set_defaults(func=cmd_vec_setup)

    q = dsub.add_parser("index", help="يحوّل نص الذاكرة لمتجهات ويحفظها جنب النص")
    q.set_defaults(func=cmd_vec_index)

    q = dsub.add_parser("ask", help="بحث بالمعنى، وبيرجع للكلمات لو الموديل مش موجود")
    q.add_argument("words", nargs="+")
    q.add_argument("--limit", type=int, default=5)
    q.set_defaults(func=cmd_vec_ask)

    q = dsub.add_parser("status", help="حالة الموديل والمتجهات")
    q.set_defaults(func=cmd_vec_status)


def main(argv=None):
    from ain_core import setup_stdout
    setup_stdout()
    import argparse
    p = argparse.ArgumentParser(prog="ain vec")
    sub = p.add_subparsers(dest="cmd")
    add_subcommands(sub)
    args = p.parse_args(argv)
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
