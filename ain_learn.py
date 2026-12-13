#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""عين: التعلّم. بيدوّر على مصادر مجانية مسموح قراءتها، بموضوعات مرتّبة، وبيقراها بالطابور نفسه.

كل مصدر مكتوب هنا بإيدينا: الاسم، الرابط، بيغطي إيه، والترخيص.
مفيش أي حاجة مدفوعة، ومفيش أي موقع بيقول في robots.txt إنه مش عايز يتقري.
"""

import json
import os
import time
import urllib.parse

from ain_core import (
    HOME, READONLY_NOTE, say, human, files_word, docs_word, elapsed_word, read_json, write_json,
)

SUBJECTS = ["programming", "math", "business", "science", "philosophy", "history",
            "language", "psychology"]

SUBJECT_AR = {
    "programming": "البرمجة",
    "math": "الرياضيات",
    "business": "الأعمال بفروعها",
    "science": "العلوم",
    "philosophy": "الفلسفة والمنطق",
    "history": "التاريخ",
    "language": "اللغة والأدب",
    "psychology": "علم النفس والسلوك",
}

# كل مصدر: الرابط اللي نبدأ منه، عنوانه، بيغطي إيه، والترخيص.
SOURCES = {
    "programming": [
        {"url": "https://docs.python.org/3/tutorial/", "name": "Python Tutorial",
         "covers": "أساسيات بايثون من الدوكس الرسمي", "license": "PSF License",
         "depth": 2},
        {"url": "https://doc.rust-lang.org/book/", "name": "The Rust Book",
         "covers": "لغة رست من الأول للآخر", "license": "MIT / Apache-2.0", "depth": 2},
        {"url": "https://developer.mozilla.org/en-US/docs/Learn_web_development",
         "name": "MDN Learn Web Development",
         "covers": "HTML وCSS وJavaScript للمبتدئين", "license": "CC BY-SA 2.5", "depth": 2},
        {"url": "https://git-scm.com/book/en/v2", "name": "Pro Git",
         "covers": "جيت من الصفر للاحتراف", "license": "CC BY-NC-SA 3.0", "depth": 2},
        {"url": "https://mitpress.mit.edu/sites/default/files/sicp/full-text/book/book.html",
         "name": "SICP",
         "covers": "بناء برامج الحاسب وفكر البرمجة", "license": "CC BY-SA 4.0", "depth": 1},
        {"url": "https://allendowney.github.io/ThinkPython/", "name": "Think Python",
         "covers": "بايثون للمبتدئين بتمارين", "license": "CC BY-NC 4.0", "depth": 2},
    ],
    "math": [
        {"url": "https://openstax.org/subjects/math", "name": "OpenStax Mathematics",
         "covers": "الجبر والتفاضل والإحصاء بكتب مفتوحة", "license": "CC BY 4.0", "depth": 2},
    ],
    "business": [
        {"url": "https://openstax.org/subjects/business", "name": "OpenStax Business",
         "covers": "إدارة ومحاسبة وتسويق واقتصاد", "license": "CC BY 4.0", "depth": 2},
    ],
    "science": [
        {"url": "https://openstax.org/subjects/science", "name": "OpenStax Science",
         "covers": "فيزياء وكيمياء وأحياء وعلوم أرض", "license": "CC BY 4.0", "depth": 2},
    ],
    "philosophy": [
        {"url": "https://plato.stanford.edu/", "name": "Stanford Encyclopedia of Philosophy",
         "covers": "مرجع الفلسفة والمنطق", "license": "موسوعة أكاديمية محكّمة، القراءة مسموحة", "depth": 1},
    ],
    "history": [
        {"url": "https://www.gutenberg.org/", "name": "Project Gutenberg",
         "covers": "كتب تاريخية في الملكية العامة", "license": "Public domain", "depth": 1},
    ],
    "language": [
        {"url": "https://www.gutenberg.org/", "name": "Project Gutenberg (Literature)",
         "covers": "أدب ولغة في الملكية العامة", "license": "Public domain", "depth": 1},
    ],
    "psychology": [
        {"url": "https://openstax.org/subjects/social-sciences", "name": "OpenStax Social Sciences",
         "covers": "علم نفس وسلوك ومجتمع", "license": "CC BY 4.0", "depth": 2},
    ],
}


def state_path():
    from ain_mem import MEM_DIR
    return os.path.join(MEM_DIR, "learn.json")


def load_state():
    return read_json(state_path(), {}) or {}


def save_state(state):
    write_json(state_path(), state)


CUSTOM_PATH = os.path.join(HOME, "memory", "sources.json")


def load_custom():
    data = read_json(CUSTOM_PATH, {}) or {}
    return data.get("sources", [])


def save_custom(items):
    write_json(CUSTOM_PATH, {"sources": items})


def sources_for(subject):
    """مصادرك انت الأول، وبعدين القايمة اللي جوه الأداة. القايمة ترتيب بداية، مش سور."""
    mine = [s for s in load_custom() if s.get("subject") == subject]
    return mine + list(SOURCES.get(subject, []))


def cmd_learn_add(args):
    url = args.url.strip()
    if not url.startswith("http"):
        say("لازم يبدأ بـ http أو https: %s" % url)
        return 2
    subject = args.subject or "programming"
    if subject not in SUBJECTS:
        say("موضوع مش معروف: %s" % subject)
        say("المواضيع: %s" % "، ".join(SUBJECTS))
        return 2
    host = urllib.parse.urlsplit(url).netloc.lower()
    items = load_custom()
    for item in items:
        if item.get("url") == url:
            say("المصدر ده متسجل خلاص: %s" % url)
            return 0
    item = {"url": url, "name": args.name or host, "subject": subject,
            "license": "انت اللي اخترته", "covers": "من عندك",
            "depth": args.depth, "added": time.strftime("%Y-%m-%d %H:%M:%S")}
    items.append(item)
    save_custom(items)
    say("اتضاف: %s (%s) في %s" % (item["name"], url, SUBJECT_AR.get(subject, subject)))
    say("  هيبقى أول مصدر في الموضوع ده، قبل القايمة الأصلية.")
    say("  وأول قراءة: ain learn %s" % subject)
    say("  ملاحظة: robots.txt بيتحكم زي أي موقع تاني، ولو الموقع رافض مش هيتقري.")
    say(READONLY_NOTE)
    return 0


def cmd_learn_sources(args):
    say("عين: المصادر")
    for subject in SUBJECTS:
        mine = [s for s in load_custom() if s.get("subject") == subject]
        say("")
        say("  %s (%s):" % (subject, SUBJECT_AR.get(subject, subject)))
        for src in mine:
            say("    * %s — %s   (بتاعك)" % (src["name"], src["url"]))
        for src in SOURCES.get(subject, []):
            say("    - %s — %s" % (src["name"], src["url"]))
    say("")
    say("  زوّد مصدر بتاعك: ain learn add https://example.com --subject programming")
    say(READONLY_NOTE)
    return 0


def cmd_learn(args):
    import ain_mem

    if args.action == "status" or args.subject == "status" or (args.subject is None and not args.all):
        return show_status()

    subjects = SUBJECTS if args.all else [args.subject]
    for subject in subjects:
        if subject not in SOURCES:
            say("موضوع مش معروف: %s" % subject)
            say("المواضيع: %s" % "، ".join(SUBJECTS))
            return 2
    state = load_state()
    delay = args.delay if args.delay is not None else 1.0
    only = [h.strip() for h in (args.only or "").split(",") if h.strip()]

    for subject in subjects:
        say("")
        say("=== %s (%s) ===" % (subject, SUBJECT_AR.get(subject, subject)))
        for source in sources_for(subject):
            host = urllib.parse.urlsplit(source["url"]).netloc.lower()
            if only and not any(host.endswith(o) or o in host for o in only):
                continue
            key = "%s|%s" % (subject, source["url"])
            entry = state.get(key, {})
            say("")
            say("-- %s (%s) — %s" % (source["name"], source["license"], source["covers"]))
            say("   %s" % source["url"])
            ain_mem.CURRENT_SUBJECT = subject
            fake = type("A", (), {})()
            fake.url = source["url"]
            fake.pages = args.pages
            fake.seconds = getattr(args, "seconds", 0)
            fake.depth = source.get("depth", 2)
            fake.delay = delay
            fake.fresh = False
            try:
                code = ain_mem.cmd_read(fake)
            except KeyboardInterrupt:
                save_state(state)
                say("اتوقفت. الطابور محفوظ، ونفس الأمر هيكمّل.")
                return 130
            finally:
                ain_mem.CURRENT_SUBJECT = None
            entry["name"] = source["name"]
            entry["license"] = source["license"]
            entry["last_run"] = time.strftime("%Y-%m-%d %H:%M:%S")
            entry["last_code"] = code
            state[key] = entry
            save_state(state)
    say("")
    say("الحالة بعد الجولة:")
    show_status()
    return 0


def show_status():
    import ain_mem
    state = load_state()
    docs = ain_mem.load_index()
    def pending_for(subject):
        hosts = set()
        for src in SOURCES.get(subject, []):
            hosts.add(urllib.parse.urlsplit(src["url"]).netloc.lower())
        total = 0
        try:
            names = os.listdir(ain_mem.MEM_DIR)
        except OSError:
            names = []
        for name in names:
            if not name.startswith("queue-"):
                continue
            data = read_json(os.path.join(ain_mem.MEM_DIR, name), {}) or {}
            if data.get("host") in hosts:
                total += len(data.get("pending", []))
        return total
    say("عين: التعلّم")
    if not state:
        say("  لسه مبدأش. أول موضوع: ain learn programming")
        # الترتيب بيتمشي من الأول للآخر، فالسهم لازم يشاور لقدام.
        say("  المواضيع بترتيبه: %s" % " → ".join(SUBJECTS))
        say(READONLY_NOTE)
        return 0
    for subject in SUBJECTS:
        keys = [k for k in state if k.startswith(subject + "|")]
        if not keys:
            continue
        pages = sum(1 for d in docs if d.get("subject") == subject)
        pending = pending_for(subject)
        say("")
        say("  %s (%s): %s متقرية، %s في الطابور."
            % (subject, SUBJECT_AR.get(subject, subject), files_word(pages), files_word(pending)))
        for key in keys:
            entry = state[key]
            say("    - %s — آخر جولة: %s"
                % (entry.get("name", key.split("|")[1]), entry.get("last_run", "؟")))
    total_pages = sum(1 for d in docs if d.get("subject"))
    say("")
    say("  الإجمالي: %s متسجلة بموضوع، من %s في الذاكرة."
        % (files_word(total_pages), docs_word(len(docs))))
    say("  الوقت التقريبي للباقي: الصفحة بتاخد حوالي ١ ثانية فاصل + وقت التحميل.")
    say("  ain learn --all بيكمّل المواضيع كلها بالترتيب، وبيقف لوحده لما موضوع يخلص.")
    say(READONLY_NOTE)
    return 0


def add_subcommands(sub):
    p = sub.add_parser("learn", help="يقرا مصادر مجانية بموضوعات، ويكمّل من مكانه")
    p.add_argument("subject", nargs="?", default=None,
                   help="الموضوع: %s" % "، ".join(SUBJECTS))
    p.add_argument("action", nargs="?", default=None, choices=[None, "status"],
                   help="status يعرض الحالة")
    p.add_argument("--all", action="store_true", help="كل المواضيع بالترتيب")
    p.add_argument("--pages", type=int, default=0,
                   help="سقف صفحات لكل مصدر (0 = تنظيم تلقائي حسب رد الموقع)")
    p.add_argument("--delay", type=float, default=None, help="فاصل بين الطلبات")
    p.add_argument("--seconds", type=int, default=0, help="أقصى وقت للمصدر الواحد")
    p.add_argument("--only", default=None, help="مصادر بعينها بالنطاق: docs.python.org,doc.rust-lang.org")
    p.set_defaults(func=cmd_learn)

    q = sub.add_parser("source", help="مصادر التعلّم: زوّد مصدر انت اختارته، أو اعرضهم")
    qsub = q.add_subparsers(dest="action")
    a = qsub.add_parser("add", help="زوّد مصدر لموضوع")
    a.add_argument("url")
    a.add_argument("--subject", default="programming")
    a.add_argument("--name", default=None)
    a.add_argument("--depth", type=int, default=2)
    a.set_defaults(func=cmd_learn_add)
    b = qsub.add_parser("list", help="اعرض كل المصادر")
    b.set_defaults(func=cmd_learn_sources)
