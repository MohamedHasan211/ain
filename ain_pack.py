#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""عين: التغليف. بيحوّل نص الذاكرة لكود كلمات + ضغط، ويرجّعه زي ما هو بالظبط.

مابيلمسش النص الأصلي: بيقرا منه ويكتب أرشيف في فولدر بياناته.
"""

import hashlib
import json
import os
import re
import sys
import time
import zlib

from ain_core import (
    open_out,
    HOME, READONLY_NOTE, say, say2, human, files_word, dt, elapsed_word,
    guard_write, write_json, read_json,
)

TOKEN_RE = re.compile(r"\s+|[^\s]+")
PACK_DIR = os.path.join(HOME, "pack")
MAX_ENTRIES = 60000
MIN_FREQ = 2
MAX_UNPACKED_BYTES = 1024 * 1024 * 1024   # أقصى حجم بعد فك الضغط: ١ جيجا


class TooBig(Exception):
    """الأرشيف بيكبر أكتر من الحد."""


class Corrupt(Exception):
    """الأرشيف نفسه مش سليم: الضغط اللي جواه مش مقروء."""


def decompress_capped(packed, limit):
    """فك الضغط بحد أقصى للحجم. الأرشيف اللي بيكبر أكتر من كده بيترفض.

    F82: zlib.decompress كان بيفك أي حاجة من غير حد، فأرشيف صغير متعمّل
    يقدر يفضّي الرام. هنا بنفك بالحد وبنسأل هل فضل داتا مش مفكوكة.
    """
    obj = zlib.decompressobj()
    try:
        raw = obj.decompress(packed, limit + 1)
    except zlib.error as exc:
        raise Corrupt(str(exc))
    if len(raw) > limit or obj.unconsumed_tail:
        raise TooBig(str(limit))
    if not obj.eof:
        raise Corrupt("the compressed stream ends early")
    return raw


def gb_word(n):
    """حجم بالإنجليزي، للسطر الإنجليزي. human() بترجع وحدات عربية دايمًا."""
    for unit, size in (("GB", 1024 ** 3), ("MB", 1024 ** 2), ("KB", 1024)):
        if n >= size:
            return "%.1f %s" % (n / float(size), unit)
    return "%d bytes" % n


def varint(n):
    out = bytearray()
    while True:
        byte = n & 0x7F
        n >>= 7
        if n:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def read_varint(buf, pos):
    shift = 0
    value = 0
    while True:
        byte = buf[pos]
        pos += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, pos
        shift += 7


def tokenize(text):
    return TOKEN_RE.findall(text)


def build_dict(texts, max_entries=MAX_ENTRIES, min_freq=MIN_FREQ):
    counts = {}
    for text in texts:
        for token in tokenize(text):
            counts[token] = counts.get(token, 0) + 1
    items = [(count, token) for token, count in counts.items() if count >= min_freq]
    items.sort(key=lambda item: (-item[0], item[1]))
    words = [token for _count, token in items[:max_entries]]
    return words, {token: index + 1 for index, token in enumerate(words)}


def encode(text, codes):
    out = bytearray()
    for token in tokenize(text):
        code = codes.get(token)
        if code:
            out += varint(code)
        else:
            blob = token.encode("utf-8")
            out += varint(0)
            out += varint(len(blob))
            out += blob
    return bytes(out)


def decode(blob, words):
    parts = []
    pos = 0
    size = len(blob)
    while pos < size:
        code, pos = read_varint(blob, pos)
        if code == 0:
            length, pos = read_varint(blob, pos)
            parts.append(blob[pos:pos + length].decode("utf-8"))
            pos += length
        else:
            parts.append(words[code - 1])
    return "".join(parts)


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def corpus_files(filter_text=None):
    """كل مستندات الذاكرة، اختياريًا اللي مصدرها فيه كلمة معينة."""
    from ain_mem import load_index, read_doc_text
    docs = load_index()
    chosen = []
    for entry in docs:
        if filter_text and filter_text not in (entry.get("source") or ""):
            continue
        text = read_doc_text(entry)
        if text is None:
            continue
        chosen.append((entry, text))
    return chosen


def cmd_pack(args):
    started = time.time()
    items = corpus_files(args.filter)
    if not items:
        say("مفيش حاجة تتغلّف. الذاكرة فاضية" + (" بالفلتر ده." if args.filter else "."))
        return 2
    original = sum(len(text.encode("utf-8")) for _entry, text in items)
    say("هغلّف %s من الذاكرة (%s نص خام)." % (files_word(len(items)), human(original)))
    words, codes = build_dict([text for _entry, text in items])
    say("  القاموس: %d كلمة (الكلمة اللي اتكررت مرتين أو أكتر)." % len(words))

    files_meta = []
    payload = bytearray()
    encoded_total = 0
    for entry, text in items:
        raw = text.encode("utf-8")
        blob = encode(text, codes)
        encoded_total += len(blob)
        source = str(entry.get("source") or "")
        name = ""
        if source and not source.lower().startswith(("http://", "https://")):
            name = os.path.basename(source.replace("\\", "/").rstrip("/"))
        if not name:
            name = os.path.basename(entry.get("file") or (entry["id"] + ".txt"))
        files_meta.append({"name": name, "source": entry.get("source"),
                           "size": len(raw), "sha256": sha256_bytes(raw), "enc": len(blob)})
        payload += blob

    header = {"version": 1, "dict_entries": len(words), "files": files_meta}
    header_bytes = json.dumps(header, ensure_ascii=False).encode("utf-8")
    raw_container = varint(len(header_bytes)) + header_bytes + bytes(payload)
    packed = zlib.compress(raw_container, 9)

    os.makedirs(PACK_DIR, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    base = args.out or os.path.join(PACK_DIR, "memory-%s.ainpack" % stamp)
    dict_path = base + ".dict.json"
    # كتابة الأرشيف بره فولدر البيانات مش مسموحة، ولما ترفض لازم تقول كده
    # كقاعدة مقصودة مع المكان المسموح، مش تتطلع كأنها انهيار في الكود.
    outside = None
    try:
        guard_write(base)
        guard_write(dict_path)
    except RuntimeError:
        outside = base
    if outside:
        say2("  مش هكتب الأرشيف هنا: %s" % outside,
             "  not writing the archive there: %s" % outside)
        say2("  عين بيكتب جوه فولدر بياناته بس: %s" % HOME,
             "  ain writes inside its own data folder only: %s" % HOME)
        say2("  ولو عايز مكان تاني: حطه في config.json في paths، أو اكتب الأرشيف في الفولدر اللي فوق.",
             "  To use another place: add it to paths in config.json, or write the archive inside the folder above.")
        say2("  مفيش أي ملف اتكتب، والذاكرة زي ما هي.",
             "  No file was written and the memory is untouched.")
        say(READONLY_NOTE)
        return 2
    with open_out(base, "wb") as f:
        f.write(packed)
    dict_bytes = json.dumps({"version": 1, "words": words}, ensure_ascii=False).encode("utf-8")
    with open_out(dict_path, "wb") as f:
        f.write(dict_bytes)
    took = time.time() - started

    total_after = len(packed) + len(dict_bytes)
    say("")
    say("  قبل:            %s" % human(original))
    say("  كود الكلمات:    %s  (%.2f×)" % (human(encoded_total),
                                          original / encoded_total if encoded_total else 0))
    say("  بعد ضغط zlib:   %s  (%.2f×)" % (human(len(packed)),
                                          original / len(packed) if packed else 0))
    say("  القاموس لوحده:  %s" % human(len(dict_bytes)))
    say("  الإجمالي اللي هيتخزن: %s  (%.2f× من الأصل)"
        % (human(total_after), original / total_after if total_after else 0))
    say("  الوقت: %s" % elapsed_word(took))
    say("")
    say("  الأرشيف: %s" % base)
    say("  القاموس: %s" % dict_path)
    say("النص الأصلي زي ما هو في الذاكرة، والتغليف نسخة للخزن والنقل بس.")
    say(READONLY_NOTE)
    return 0


def original_name(meta):
    """الاسم الأصلي للعضو: من مسار المصدر لو موجود، وإلا الاسم اللي في الهيدر.

    F87: الأرشيف بيحفظ مسار المصدر جنب الاسم، وكان بيتجاهله، فالمستندات
    بترجع بأسماء داخلية (00034e8644442c49.txt) بدل أسمائها.
    """
    name = str(meta.get("name") or "")
    source = str(meta.get("source") or "")
    if not source or source.lower().startswith(("http://", "https://")):
        return name
    base = os.path.basename(source.replace("\\", "/").rstrip("/"))
    if base and "%s" not in base and not base.startswith("000"):
        return base
    return name


def cmd_unpack(args):
    started = time.time()
    archive = os.path.abspath(os.path.expanduser(args.archive))
    dict_path = args.dict or (archive + ".dict.json")
    if not os.path.exists(archive):
        say("مفيش أرشيف بالمسار ده: %s" % archive)
        return 2
    if not os.path.exists(dict_path):
        say("مفيش قاموس جنبه: %s" % dict_path)
        say("الأرشيف لوحده مش كفاية، لازم القاموس اللي اتكتب معاه.")
        return 2
    words = (read_json(dict_path) or {}).get("words") or []
    if not words:
        say("القاموس فاضي أو مش مقروء: %s" % dict_path)
        return 2
    with open(archive, "rb") as f:
        packed = f.read()
    try:
        raw = decompress_capped(packed, MAX_UNPACKED_BYTES)
    except TooBig:
        say2("  مش هفك الأرشيف: بيكبر أكتر من %s." % human(MAX_UNPACKED_BYTES),
             "  not unpacking: it expands past %s." % gb_word(MAX_UNPACKED_BYTES))
        say(READONLY_NOTE)
        return 2
    except Corrupt:
        say2("  مش هفك الأرشيف: الملف نفسه مش سليم (الضغط اللي جواه مش مقروء).",
             "  not unpacking: the file is not a valid archive (its compressed data is corrupt).")
        say(READONLY_NOTE)
        return 2
    header_len, pos = read_varint(raw, 0)
    header = json.loads(raw[pos:pos + header_len].decode("utf-8"))
    pos += header_len
    target = os.path.abspath(os.path.expanduser(args.to or os.path.join(PACK_DIR, "unpacked")))
    os.makedirs(target, exist_ok=True)
    say("بفك %s في %s" % (files_word(len(header["files"])), target))
    ok = 0
    bad = []
    used = {}
    renamed = []
    for meta in header["files"]:
        blob = raw[pos:pos + meta["enc"]]
        pos += meta["enc"]
        text = decode(blob, words)
        data = text.encode("utf-8")
        digest = sha256_bytes(data)
        # اسم من هيدر الأرشيف: لازم يفضل جوه فولدر الفك، وإلا أرشيف متعمّل بيكتب بره.
        name = original_name(meta)
        path = os.path.abspath(os.path.join(target, name))
        if not path.startswith(os.path.abspath(target) + os.sep) or ".." in name.split("/"):
            say2("  سايب ملف اسمه غريب: %s" % name,
                 "  skipping a member whose name leaves the folder: %s" % name)
            bad.append((name, "", "outside the target folder"))
            continue
        if name in used:
            stem, ext = os.path.splitext(name)
            n = used[name] + 1
            while ("%s-%d%s" % (stem, n, ext)) in used:
                n += 1
            fresh = "%s-%d%s" % (stem, n, ext)
            used[name] = n
            used[fresh] = 1
            renamed.append((name, fresh))
            name = fresh
            path = os.path.abspath(os.path.join(target, name))
        else:
            used[name] = 1
        with open_out(path, "wb") as f:
            f.write(data)
        if digest == meta["sha256"] and len(data) == meta["size"]:
            ok += 1
        else:
            bad.append((meta["name"], meta["sha256"], digest))
    took = time.time() - started
    total = sum(meta["size"] for meta in header["files"])
    say("")
    if renamed:
        say2("  فيه %s كان هياخدوا نفس الاسم، فاتحطوا بأسماء مرقّمة:"
             % files_word(len(renamed)),
             "  %s would have had the same name, so they were written with a number added:"
             % files_word(len(renamed)))
        for old_name, new_name in renamed[:10]:
            say("    %s → %s" % (old_name, new_name))
    say("  الملفات المطابقة بالبصمة: %s من %s" % (files_word(ok), files_word(len(header["files"]))))
    say("  الحجم اللي رجع: %s" % human(total))
    say("  الوقت: %s" % elapsed_word(took))
    if bad:
        say("")
        say("  ملفات مش مطابقة (ده خطأ، مش تحذير):")
        for name, want, got in bad[:10]:
            say("    %s  المتوقع %s… واللي طلع %s…" % (name, want[:12], got[:12]))
        say(READONLY_NOTE)
        return 2
    say("  كل ملف رجع بايت ببايت زي الأصل.")
    say(READONLY_NOTE)
    return 0


def add_subcommands(sub):
    p = sub.add_parser("pack", help="يغلّف نص الذاكرة في كود كلمات + ضغط")
    p.add_argument("--out", default=None,
                   help="مسار الأرشيف؛ لازم يكون جوه فولدر بيانات عين (%s) أو مسار متضاف في paths" % HOME)
    p.add_argument("--filter", default=None, help="يغلّف المستندات اللي مصدرها فيه الكلمة دي بس")
    p.set_defaults(func=cmd_pack)

    p = sub.add_parser("unpack", help="يرجّع النص من الأرشيف ويتأكد إنه زي الأصل")
    p.add_argument("archive")
    p.add_argument("--dict", default=None, help="مسار القاموس (افتراضيًا جنب الأرشيف)")
    p.add_argument("--to", default=None, help="مكان فك الضغط")
    p.set_defaults(func=cmd_unpack)
