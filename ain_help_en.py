#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""English help text. Arabic stays the source; this maps each Arabic help line
to English so `ain --help` is readable in a console that cannot render Arabic.
Anything not in the table stays as it is (Arabic), never mangled in the default
English mode because long output goes to a file.
"""

HELP_EN = {
    # --- top level commands
    "يفهرس المسارات ويسجّل كل ملف": "walk the roots and record every file",
    "اللي اتغير من آخر فهرسة": "what changed since the last index",
    "يدوّر في الأسماء والمسارات": "search file names and paths",
    "أكبر الملفات": "the biggest files",
    "الملفات المتطابقة بالبصمة": "identical files by hash",
    "آخر فهرسة وحجم البيانات": "last index and data size",
    "يقارن مسار البايثون والووكر بالرست على نفس الشجرة": "compare the Python walker with the Rust walker on the same tree",
    "يفحص إن النسخة المتسطّبة كل وحداتها موجودة والأوامر بتشتغل": "check that the installed copy has every module and that the commands run",
    "المسارات المفهرسة: list / add / remove": "indexed roots: list / add / remove",
    "يقرا موقع ويحفظ نص صفحاته في الذاكرة": "read a site and keep its page text in memory",
    "يضيف ملفات أو فولدرات للذاكرة": "add files or folders to memory",
    "يبحث في النص اللي اتحفظ ويرجع المقاطع": "search saved text and return the passages",
    "العقل: تنزيل موديل محلي، وحالته": "the brain: download a local model, show its state",
    "يغلّف نص الذاكرة في كود كلمات + ضغط": "pack memory text into a word code plus compression",
    "يرجّع النص من الأرشيف ويتأكد إنه زي الأصل": "restore text from the archive and verify it matches",
    "يقرا مصادر مجانية بموضوعات، ويكمّل من مكانه": "read free sources by subject, resuming where it stopped",
    "مصادر التعلّم: زوّد مصدر انت اختارته، أو اعرضهم": "learning sources: add one you pick, or list them",
    "أوامر بتعمل حاجة: ترتيب، تقرير، فتح، بحث عن ملف": "actions: organize, report, open, find a file",
    "البحث بالمعنى: تنزيل موديل المتجهات، بناء المتجهات، والسؤال": "semantic search: download the model, build vectors, ask",
    "الجولة التلقائية: تعلّم ومراقبة من غير ما تطلب": "the automatic round: learn and watch without being asked",
    "اللي صاحي طول ما الجهاز شغال: نافذتك وكلامك في لوج": "always on: your windows and speech in a log",
    "أهدافك بالترتيب، وهو بيمشي عليها لوحده": "your goals in order; it works them on its own",
    "صحة الجهاز: مساحة، حرارة، بطارية — وبيتصرف في اللي عمله": "machine health: space, heat, battery - and it acts on what it caused",
    "البرامج على الجهاز: يعرفهم، يدوّر فيهم، ويسطّب": "programs on the machine: list, search, install",
    "التحكم في أي برنامج عن طريق واجهته: يقراها، يدوس، ويكتب": "drive any program through its own interface: read it, click, type",
    "رندر مقطع في Resolve وإثبات إنه اشتغل": "render a clip in Resolve and prove it ran",
    "المهارات اللي عين كتبتها بنفسها لما احتاجت حاجة ناقصة": "skills ain wrote itself when it needed something missing",
    "افتح نافذة: اكتب الطلب وشوف الشغل بيحصل": "open a window: type a request and watch the work happen",
    "أماكن البيانات: list / set": "data locations: list / set",
    "جملة عادية تتحوّل لخطة على الجهاز، من غير موديل":
        "turn a sentence into a plan on this machine, with no model",
    # --- common flags
    "لغة الإخراج: ar عربي، en سطور إنجليزي بالأرقام، auto زي الافتراضي (إنجليزي)":
        "output language: en (default), ar for Arabic, auto (the same as the default)",
    "اكتب مخرجات الأمر في ملف واطبع مساره": "write the command output to a file and print its path",
    "مسارات للفهرسة (افتراضيًا اللي في config.json)": "roots to index (defaults to config.json)",
    "يعرض اللي اسمه فيه الكلمات دي بس": "only entries whose name contains these words",
    "سقف صفحات يدوي (0 = تنظيم تلقائي حسب رد الموقع)": "page cap (0 = adapt to how the site answers)",
    "أقصى وقت للجولة بالثواني (افتراضي 1200)": "max seconds for the round (default 1200)",
    "لحد أي عمق يمشي (افتراضي 2)": "how deep to walk (default 2)",
    "فاصل بين الطلبات بالثواني (افتراضي 1)": "delay between requests in seconds (default 1)",
    "يبدأ من الأول بدل ما يكمّل": "start over instead of resuming",
    "طريقة الجلب: auto (HTTP وبعدين متصفح لو اترفض)، http، أو browser": "fetch method: auto (HTTP, then a real browser if refused), http, browser",
    "يخلي نافذة المتصفح ظاهرة بدل ما تشتغل مخفية": "keep the browser window visible",
    "يبحث في موضوع واحد بس": "search one subject only",
    "يجاوب من الذاكرة بموديل محلي، ومصادره معاه": "answer from memory with a local model, with its sources",
    "مكان تاني للمشغّل والموديلات (بيتحفظ في الإعدادات)": "another place for the runner and models (saved in config)",
    "من غير سؤال قبل التنزيل": "do not ask before downloading",
    "base = ١٤٨ ميجا (افتراضي)، small = ٤٨٨ ميجا وأدق في العربي": "base = 148 MB (default), small = 488 MB and better at Arabic",
    "مسار الفولدر": "folder path",
    "يغلّف المستندات اللي مصدرها فيه الكلمة دي بس": "only documents whose source contains this word",
    "مسار الأرشيف": "archive path",
    "مسار القاموس (افتراضيًا جنب الأرشيف)": "dictionary path (defaults next to the archive)",
    "مكان فك الضغط": "where to unpack",
    "الموضوع: %s": "subject: %s",
    "زوّد مصدر لموضوع": "add a source for a subject",
    "اعرض كل المصادر": "list every source",
    "مصادر بعينها بالنطاق: docs.python.org,doc.rust-lang.org": "specific sources by domain: docs.python.org,doc.rust-lang.org",
    "سقف صفحات لكل مصدر (0 = تنظيم تلقائي حسب رد الموقع)": "page cap per source (0 = adapt to the site)",
    "أقصى وقت للمصدر الواحد": "max seconds per source",
    "أقصى وقت للجولة": "max seconds for the round",
    "كل المواضيع بالترتيب": "all subjects in order",
    "سقف صفحات التعلّم في الجولة": "page cap for the learning round",
    "يحوّل نص الذاكرة لمتجهات ويحفظها جنب النص": "turn memory text into vectors and keep them next to it",
    "حالة الموديل والمتجهات": "model and vector state",
    "ينزّل موديل bge-m3 (متعدد اللغات) جوه فولدر البيانات": "download the bge-m3 model (multilingual) into the data folder",
    "بحث بالمعنى، وبيرجع للكلمات لو الموديل مش موجود": "semantic search, falling back to words when the model is missing",
    "يسجّل مهمة ويندوز مجدولة (٢-٣ مرات في اليوم)": "register a Windows scheduled task (2-3 times a day)",
    "مواعيد مفصولة بفاصلة، مثل 08:30,14:30,20:30": "comma-separated times, e.g. 08:30,14:30,20:30",
    "يشيل المهمة المجدولة": "remove the scheduled task",
    "جولة واحدة دلوقت (نفس اللي المهمة بتعمله)": "one round right now (what the task does)",
    "حالة المهمة والفولدرات وآخر جولة": "task state, watched folders, last round",
    "يزوّد فولدر للمراقبة، أو يعرضها، أو يشيلها بـ --remove": "add a folder to watch, list them, or remove with --remove",
    "يشيل الفولدر من المراقبة": "stop watching the folder",
    "اللي حصل النهاردة: اتعلّم إيه، لقى إيه، وآخر جولة": "what happened today: what it learned, found, and the last round",
    "ينزّل whisper.cpp وموديل التفريغ (جوه فولدر البيانات)": "download whisper.cpp and the transcription model (into the data folder)",
    "يسجّل عين إنه يقوم مع الويندوز ويشتغل": "register ain to start with Windows",
    "يشيل البدء مع الويندوز ويقفله": "remove the Windows startup entry and stop it",
    "شغال ولا لأ، واللي اتسجل النهاردة": "running or not, and what was recorded today",
    "كنت بعمل ايه الساعة كذا": "what it was doing at a given hour",
    "مثال: 16:00": "example: 16:00",
    "يقفله — أمر واحد": "stop it - one command",
    "يقيس استهلاكه هو: معالج وذاكرة وحجم اللوج": "measure its own use: CPU, memory, log size",
    "اللي حصل في اليوم ده": "what happened that day",
    "زوّد هدف (وبأولوية لو عايز)": "add a goal (with a priority if you want)",
    "الأهداف، واتعمل على كل واحد إيه، وآخر ساعة": "the goals, what was done on each, and the last hour",
    "شيل هدف بالرقم أو بكلمة منه": "remove a goal by number or by a word from it",
    "جولة واحدة ناحية الأهداف (محدودة)": "one bounded round toward the goals",
    "يوقف اللوب": "stop the loop",
    "يرجّع اللوب شغال": "start the loop again",
    "١ = الأول": "1 = first",
    "تاريخ القياسات": "the measurements history",
    "ينضّف اللي عين عمله بنفسه": "clean up only what ain created",
    "مايطبعش حاجة لو كله تمام": "print nothing when everything is fine",
    "يعرض اللي متسطّب (أو يدوّر فيه)": "list what is installed (or search it)",
    "يدوّر على برنامج بالاسم": "search for a program by name",
    "يسطّب برنامج بـ winget، ويتأكد إنه ظهر": "install a program with winget and verify it appeared",
    "winget id بالظبط": "the exact winget id",
    "النوافذ المفتوحة": "the open windows",
    "شجرة التحكم في نافذة (بأسماء الأزرار والخانات)": "a window's control tree (buttons and fields by name)",
    "يدوس على زر بالاسم": "click a button by name",
    "يحط قيمة في خانة بالاسم": "set a field's value by name",
    "النافذة اللي في المقدمة": "the foreground window",
    "خليه في المقدمة (للتجربة)": "bring it to the foreground (for testing)",
    "آخر حركات التحكم والمسار اللي مشيت فيه": "the last control actions and which route each took",
    "مسارات الأرشيف": "archive paths",
    "مسار المقطع (مطلوب)": "clip path (required)",
    "فولدر المخرج (افتراضي: فولدر اسمه ain_render جنب المقطع)": "output folder (default: ain_render next to the clip)",
    "اسم ملف المخرج من غير امتداد": "output file name without extension",
    "اسم التايم لاين": "timeline name",
    "أقصى وقت للرندر بالثواني": "max seconds for the render",
    "الحاجة اللي ناقصة، بكلامك": "the missing capability, in your words",
    "مدخلات السكربت": "the script's inputs",
    "اسم المهارة (افتراضي: من الطلب)": "skill name (default: from the request)",
    "كل المهارات وحالتها وآخر نتيجة": "every skill, its state and last result",
    "كود مهارة والمحاولات اللي حصلت": "a skill's code and the attempts it took",
    "يمسح مهارة من على الجهاز": "delete a skill from the machine",
    "يدوّر ويقرا ويكتب ويشغّل القدرة الناقصة": "search, read, write and run the missing capability",
    "يشغّل مهارة موجودة": "run an existing skill",
    "يجرّب الووكر بالرست بدل مسار البايثون (قارن الأول: ain bench)":
        "try the Rust walker instead of the Python path (compare first: ain bench)",
    "الموضوع: programming، math، business، science، philosophy، history، language، psychology":
        "subject: programming, math, business, science, philosophy, history, language, psychology",
    "يخليه يقوم مع الويندوز": "make it start with Windows",
    "يستورد مقطع، يعمل تايم لاين، يرندره، ويقول الحجم والمدة":
        "import a clip, build a timeline, render it, report size and duration",
    "يرتّب ملفات فولدر في _organized حسب النوع والسنة": "sort a folder's files into _organized by type and year",
    "تقرير بالعربي عن فولدر": "a report about a folder",
    "احفظ التقرير في فولدر بيانات عين": "save the report into ain's data folder",
    "يلاقي ملف بالاسم ويفتحه بالبرنامج الافتراضي": "find a file by name and open it with the default program",
    "يقفل برنامج أو نافذة بالاسم، أو بالـ pid": "close a program or window by name, or by pid",
    "يدوّر عن ملف بالاسم وفي نص الذاكرة": "search a file by name and in memory text",
    "يمسح ملفات أو فولدرات — سلة المحذوفات افتراضيًا، و--permanent مفيش ترجيع بعده":
        "delete files or folders - Recycle Bin by default, and --permanent has no undo after it",
    "مسح نهائي بدل سلة المحذوفات": "permanent delete instead of the Recycle Bin",
    "يرجّع ملفات حركة ترتيب مكانها من اللوج": "put back the files a sort moved, from the log",
    "نفّذ الترجيع": "actually run the restore",
    "لوجات الحركة اللي حصلت": "the action logs",
    "يكتب نص في النافذة اللي في المقدمة": "type text into the foreground window",
    "اسم البرنامج أو النافذة": "program or window name",
    "اقفل كل اللي اتطابق": "close everything that matched",
    "اقفل العملية دي بعينها": "close this exact process",
    "لو رفض يقفل، اقفله بالإجبار": "force it if it refuses to close",
    "يحاول يعرض إشعار ويندوز": "try to show a Windows notification",
    "التقسيمة (افتراضي: نوع ثم سنة)": "the layout (default: type then year)",
    "نفّذ الخطة (من غيره بيوقف بعد الخطة)": "carry out the plan (otherwise it stops after planning)",
    "اختار رقم من القايمة": "pick a number from the list",
    "status يعرض الحالة": "status shows the state",
    "فاصل بين الطلبات": "delay between requests",
    "الملفات المتطابقة بالبصمة، والمساحة الضايعة": "identical files by hash, and the space wasted",
    "يعرض حتى اللي بدون اسم": "include entries without a name",
    "يشغّله في الخلفية": "run it in the background",
    "الحلقة نفسها (اللي المهمة بتشغّلها)": "the loop itself (what the task runs)",
    "مسارات الأرشيف للتحقق": "archive paths to verify",
    "يجاوب من الذاكرة": "answer from memory",
    "الأهداف": "the goals",
    "الحالة": "status",
    "الصحة": "health",
    "البرامج": "programs",
    "النافذة": "window",
    "المهارات": "skills",
    "أوقف": "stop",
    "ابدأ": "start",
}


HELP_EN.update({
    "نفّذ المسح (من غيره بيوقف بعد الخطة)": "run the delete (without this it stops after the plan)",
})


DESCRIPTIONS = {
    "عين — بيقرا اللابتوب ويسجّله، ويقرا اللي إنت بتديهوله، وبيرتّب فولدر لما تطلب. "
    "وما بيمسحش حاجة من نفسه: `ain do delete` بيعرض الخطة الأول، وبيمسح بـ--yes بس. "
    "افتراضيًا الملفات بتروح سلة المحذوفات و`ain do undo` بيرجّعها؛ "
    "ولو زوّدت --permanent مع --yes، المسح نهائي ومفيش ترجيع.":
        "ain - reads your laptop and records it, reads what you give it, and sorts a folder when asked. "
        "It never deletes anything on its own: `ain do delete` shows the plan first and deletes only "
        "with --yes. By default the files go to the Recycle Bin and `ain do undo` puts them back; "
        "add --permanent as well and the delete is permanent, with no undo.",
}


def translate(text):
    return HELP_EN.get(text)


def apply_english(parser):
    """يترجم نصوص المساعدة في البارسر وشطاراته الفرعية للإنجليزي."""
    import argparse

    def walk(p):
        for action in list(getattr(p, "_actions", [])):
            if getattr(action, "help", None):
                english = translate(action.help)
                if english:
                    action.help = english
            if isinstance(action, argparse._SubParsersAction):
                for pseudo in list(getattr(action, "_choices_actions", [])):
                    english = translate(getattr(pseudo, "help", None))
                    if english:
                        pseudo.help = english
                for sub in action.choices.values():
                    walk(sub)

    walk(parser)
    description = getattr(parser, "description", None)
    if description:
        english = DESCRIPTIONS.get(description)
        if english:
            parser.description = english
    return parser
