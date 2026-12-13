#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""English text for command output.

`say()` calls this when the output language is English. Rules are ordered and
the first match wins. A line with no rule is not printed to the console (the
console cannot show Arabic); it stays in the output file and is counted, so the
report always says how much is still untranslated instead of pretending.
"""

import re

ARABIC = re.compile(r"[\u0600-\u06ff]")


RULES = [
    # --- ain do delete
    (r"^عين: مسح$", "ain: delete"),
    (r"^  الطريقة: سلة المحذوفات \(ينفع ترجّعها\)$", "  method: Recycle Bin (you can restore it)"),
    (r"^  الطريقة: مسح نهائي$", "  method: permanent delete"),
    (r"^  مش همسح فولدر بيانات عين أو أي حاجة حواليها: (.+)$",
     r"  not deleting ain's data folder or anything around it: \1"),
    (r"^  مش همسح درايف كامل: (.+)$", r"  not deleting a whole drive: \1"),
    (r"^  ده فولدر نظام أو فولدر إعدادات مهم، مش همسحه: (.+)$",
     r"  that is a system folder or a folder that holds every program's settings, not deleting it: \1"),
    (r"^  ده فولدر نظام، مش همسحه: (.+)$", r"  that is a system folder, not deleting it: \1"),
    (r"^  مش موجود: (.+)$", r"  not there: \1"),
    (r"^اتمسح فعلاً: (.+)، إجمالي (.+)\.$", r"actually deleted: \1, \2 total."),
    (r"^  المسار الكامل لكل حاجة اتشالت في اللوج: (.+)$",
     r"  the full path of everything removed is in the log: \1"),
    (r"^  الترجيع: من سلة المحذوفات، والمسار الأصلي مكتوب في اللوج\.$",
     "  restore: from the Recycle Bin; the original path is in the log."),
    (r"^مافيش مسح لمجلد بيانات عين نفسه، ولا لدرايف كامل\.$",
     "nothing deleted ain's own data folder or a whole drive."),
    (r"^  متأكد إن دي الحاجة الصح\? .+$", "  that is the right thing to remove."),
    (r"^  شفت ملف واحد في فولدر واحد\.$", "  saw 1 file in 1 folder."),
    (r"^  شفت ملف واحد في فولدرين\.$", "  saw 1 file in 2 folders."),
    (r"^  شفت ملف واحد في (\d+) فولدرات\.$", r"  saw 1 file in \1 folders."),
    (r"^  شفت (\d+) ملفات في فولدر واحد\.$", r"  saw \1 files in 1 folder."),
    (r"^  شفت ملفين في فولدر واحد\.$", "  saw 2 files in 1 folder."),
    (r"^  شفت ملفين في فولدرين\.$", "  saw 2 files in 2 folders."),
    (r"^  شفت ملفين في (\d+) فولدرات\.$", r"  saw 2 files in \1 folders."),
    (r"^  شفت (\d+) ملفات في فولدرين\.$", r"  saw \1 files in 2 folders."),
    # --- brain setup (long download, progress lines)
    (r"^عين: تنزيل العقل\. كله جوه (.+)، ومفيش أي حاجة بتتسطب على النظام\.$",
     r"ain: downloading the brain. all of it inside \1, nothing is installed on the system."),
    (r"^اللي هننزّله: (.+) \((.+)\)\.$", r"about to download: \1 (\2)."),
    (r"^  الفاضي على (.+): (.+) من (.+)\.$", r"  free on \1: \2 of \3."),
    (r"^  الفاضي في (.+) بعد التنزيل: (.+)\.$", r"  free in \1 after the download: \2."),
    (r"^  (\S+\.gguf)  \((.+)\)  الترخيص: (.+)$", r"  \1  (\2)  license: \3"),
    (r"^الموديل (.+) براميترز، والترخيص (.+) — مسموح للاستخدام الشخصي والتجاري بشرط ذكر الترخيص\.$",
     r"the model has \1 parameters, license \2 - personal and commercial use allowed with attribution."),
    (r"^  نزل (.+) في (.+)$", r"  downloaded \1 in \2"),
    (r"^  بفك الضغط جوه (.+)$", r"  unpacking into \1"),
    (r"^  بصمة الملف منشورة، وهتتأكد بعد التنزيل\.$",
     "  the file's published hash will be checked after the download."),
    (r"^(\d+)\) بنتأكد إنه بيشتغل فعلاً \(سؤال صغير، مش من الذاكرة\):$",
     r"\1) checking that it really runs (a tiny question, not from memory):"),
    (r"^  المشغّل شغال ورد على الاختبار\.$", "  the runner works and answered the test."),
    (r"^خلص\. العقل جاهز: (.+) \+ (.+)\.$", r"Done. The brain is ready: \1 + \2."),
    (r"^  `ain ask \"سؤالك\" --answer` هيجاوب من الذاكرة بمصادره\.$",
     "  `ain ask \"your question\" --answer` answers from memory, with its sources."),
    (r"^  `ain brain status` هيوريك الموديل وحجمه ورام الجهاز\.$",
     "  `ain brain status` shows the model, its size and the machine's RAM."),
    (r"^  \[محاولة (\d+)\] الكاتب فشل: (.+)$", r"  [attempt \1] the writer failed: \2"),
    (r"^تشوف المحاولات والكود: ain skills show (.+) \| تمسحها: ain skills remove (.+)$",
     r"see the attempts and the code: ain skills show \1 | remove it: ain skills remove \2"),
    (r"^VERIFIED: (.+)$", r"VERIFIED: \1"),
    # --- skills build (long command progress lines)
    (r"^عين: محتاجة حاجة مش موجودة كأمر — هبنيها\.$",
     "ain: this needs something I do not have as a command - building it."),
    (r"^  الطلب: (.+)$", r"  request: \1"),
    (r"^  هدوّر الأول في اللي اتعلمته، وبعدين أكتب الكود وأشغّله\.$",
     "  first I look in what I already learned, then I write the code and run it."),
    (r"^  \[بحث\] مفيش مصدر في الذاكرة عن الحاجة دي، فهكتب من اللي أعرفه\.$",
     "  [search] nothing in memory about this, so I write it from what I know."),
    (r"^  \[محاولة (\d+)\] (.+)$", r"  [attempt \1] \2"),
    (r"^    كتبت (\d+) سطر في (.+)$", r"    wrote \1 lines in \2"),
    (r"^    اشتغل\. النتيجة: (.+)$", r"    it ran. result: \1"),
    (r"^    فشل: (.+)$", r"    failed: \1"),
    (r"^  الرقم ده اتأكد على عيّنة أنا عملتها: (.+)$",
     r"  that number was checked on fixtures I built: \1"),
    (r"^النتيجة: (.+)$", r"result: \1"),
    (r"^الكود اللي كتبته: (.+)$", r"the code I wrote: \1"),
    (r"^شغّلها تاني: ain skills run (.+)$", r"run it again: ain skills run \1"),
    (r"^تشوفها: ain skills show (.+) \| تمسحها: ain skills remove (.+)$",
     r"see it: ain skills show \1 | remove it: ain skills remove \2"),
    (r"^وقفت بعد (\d+) محاولات، والمهارة مسجلة باسم «(.+)» في (.+)\.$",
     r"stopped after \1 attempts. the skill is saved as \"\2\" in \3."),
    (r"^آخر خطأ: (.+)$", r"last error: \1"),
    (r"^  (\d+) ملف أكبر من ([\d.]+) ميجا \(من (\d+) ملف\)\.$",
     r"  \1 files larger than \2 MB (out of \3 files)."),
    (r"^  مفيش عقل متسطب\. `ain ask --answer` هيرجع للبحث العادي ويقولك كده\.$",
     "  no brain installed. `ain ask --answer` falls back to plain search and says so."),
    (r"^  رام الجهاز: (.+) \(فاضي (.+)\) — (\d+) معالج\.$",
     r"  machine RAM: \1 (free \2) - \3 cores."),
    (r"^  التركيب: ain brain setup  \(بينزّل مشغّل \+ موديل جوه (.+)\)$",
     r"  to install: ain brain setup (downloads a runner + a model into \1)"),
    (r"^  الووكر بالرست: (.+)  \((.+)\)$", r"  rust walker: \1 (\2)"),
    (r"^  آخر فهرسة مشت بـ: (.+)$", r"  last index ran with: \1"),
    (r"^لقيت (\d+) ملفات في فهرسة (.+)\.$", r"Found \1 files in the index of \2."),
    (r"^لقيت ملف واحد في فهرسة (.+)\.$", r"Found 1 file in the index of \1."),
    (r"^مفيش أي ملف في المسارات المفهرسة فيه: (.+)$", r"No file under the indexed roots contains: \1"),
    (r"^جرّب كلمة أقصر، أو زوّد مسار: (.+)$", r"Try a shorter word, or add a root: \1"),
    (r"^  اللي اتفهرس آخر مرة: (.+)$", r"  indexed last time: \1"),
    (r"^  آخر فهرسة: (.+) \((.+)، خدت (.+)\)$", r"  last index: \1 (\2, took \3)"),
    (r"^  فيه فهرسة قديمة محفوظة من (.+)، فـ`ain changes` شغال\.$",
     r"  an older index from \1 is saved, so `ain changes` works."),
    (r"^  حجم بيانات الأداة نفسها: (.+)$", r"  the tool's own data size: \1"),
    (r"^  حد البصمة: (.+)$", r"  fingerprint limit: \1"),
    (r"^  شفت (\d+) ملفات في (.+)\.$", r"  saw \1 files in \2."),
    (r"^  الفهرسة اللي قبلها محفوظة، و`ain changes` بيقارن بيها\.$",
     "  the previous index is saved, and `ain changes` compares against it."),
    (r"^  اللي مقدرتش أقراه: ولا فولدر$", "  could not read: none"),
    (r"^  فيه فهرسة قديمة محفوظة من (.+)\.$", r"  an older index from \1 is saved."),
    # --- status
    (r"^عين — الحالة$", "ain - status"),
    (r"^  البيانات: (.+)$", r"  data: \1"),
    (r"^  الإعدادات: (.+)$", r"  config: \1"),
    (r"^  المسارات في الإعدادات: (.+)$", r"  roots in the config: \1"),
    (r"^  الذاكرة: (\d+) مستند \((\d+) صفحات، (\d+) ملفات\)، (.+) حرف، (.+) على القرص\.$",
     r"  memory: \1 documents (\2 pages, \3 files), \4 chars, \5 on disk."),
    (r"^  آخر فهرسة: مفيش\. شغّل: ain index$", "  last index: none. Run: ain index"),
    (r"^  الملفات: (.+)$", r"  files: \1"),
    (r"^  الحجم: (.+)$", r"  size: \1"),
    (r"^  الفولدرات المقروءة: (.+)$", r"  folders read: \1"),
    (r"^  اللي مقدرتش أقراه: (.+)$", r"  could not read: \1"),

    # --- index
    (r"^عين بيفهرس دلوقت\. قراءة بس\.$", "ain is indexing. Read only."),
    (r"^  المسارات: (.+)$", r"  roots: \1"),
    (r"^  البصمة بتتحسب للملفات لحد (.+) بس، والباقي بالاسم والحجم والتاريخ\.$",
     r"  fingerprints are computed for files up to \1 only; the rest by name, size and date."),
    (r"^خلصت في (.+)\.$", r"Finished in \1."),
    (r"^  المسار: بايثون\.$", "  walker: python."),
    (r"^  شفت (\d+) ملفات في (\d+) فولدرين\.$", r"  saw \1 files in \2 folders."),
    (r"^  الحجم الكلي: (.+)\.$", r"  total size: \1."),
    (r"^  البصمة اتحسبت لكل الملفات\.$", "  fingerprints computed for every file."),
    (r"^  استثنيت (\d+) فولدرات بالاسم.*$", r"  skipped \1 folders by name."),
    (r"^  كل فولدر في المسارات دي اتقرا من غير مشاكل\.$", "  every folder under those roots was read without problems."),
    (r"^  دي أول فهرسة، فمفيش حاجة تتقارن بيها لسه\.$", "  this is the first index, so there is nothing to compare with yet."),
    # --- the shared footer
    (r"^الأداة دي بتقرا بس:.*$",
     "This tool only reads: it does not delete, move or change any file outside its own data folder."),
    (r"^عين بيقيس حاجة الجهاز وبيتصرف في اللي هو عمله بس:.*$",
     "ain measures the machine and only acts on what it created itself: it does not delete your files, "
     "does not close a program that is not its own, and does not touch any account."),
    (r"^عين بيمشي لوحده على أهدافك بالترتيب.*$",
     "ain works through your goals in order on its own. It does not delete, does not move anything "
     "outside a folder you named, does not touch accounts, does not spend money. Stop it with: ain goal stop"),

    # --- health
    (r"^عين: صحة الجهاز$", "ain: machine health"),
    (r"^  (.+) فاضي (.+)، المعالج (.+)$", r"  \1 free \2, CPU \3"),
    (r"^  (.+) فاضي (.+) من (.+) \((.+)\)$", r"  \1 free \2 of \3 (\4)"),
    (r"^  حرارة المعالج: الحرارة مش متاحة على النظام ده$",
     "  CPU temperature: not available on this system"),
    (r"^  حرارة المعالج: (.+)°، ودي عالية$", r"  CPU temperature: \1° - that is high"),
    (r"^  حرارة المعالج: (.+)$", r"  CPU temperature: \1"),
    (r"^  البطارية: مش موجودة أو الويندوز مش بيقولها \(جهاز مكتبي غالبًا\)$",
     "  battery: not present, or Windows does not report it (likely a desktop)"),
    (r"^  البطارية: (.+)% ومش على الكهربا$", r"  battery: \1% and not on power"),
    (r"^  البطارية: (.+)$", r"  battery: \1"),
    (r"^  اللي عين نفسه واخده من القرص: (.+)$", r"  what ain itself uses on disk: \1"),
    (r"^  آخر قياس: (.+) \(من (.+)\)$", r"  last measurement: \1 (\2 ago)"),
    (r"^    (.+): زاد (.+)$", r"    \1: grew \2"),
    (r"^    (.+): قل (.+)$", r"    \1: shrank \2"),
    (r"^    (.+): زي ما هو$", r"    \1: unchanged"),
    (r"^  مفيش مشكلة دلوقت\.$", "  No problem right now."),
    (r"^  ([0-9]+) مشكلة:", r"  \1 problems:"),

    # --- do report
    (r"^تقرير عن فولدر: (.+)$", r"Report on folder: \1"),
    (r"^اتكتب: (.+)$", r"Written: \1"),
    (r"^الحجم: (.+) في (.+)\.$", r"Size: \1 in \2."),
    (r"^بيتكوّن من إيه:$", "What it is made of:"),
    (r"^  (.+): ([0-9]+) ملفات، (.+) \(([0-9]+)%\)$", r"  \1: \2 files, \3 (\4%)"),
    (r"^  (.+): ملف واحد، (.+) \(([0-9]+)%\)$", r"  \1: one file, \2 (\3%)"),
    (r"^أكبر ([0-9]+) حاجات:$", r"Biggest \1 items:"),
    (r"^متكرر: مفيش ملفين متطابقين بالبصمة في الفولدر ده\.$",
     "Duplicates: no two files in this folder have the same fingerprint."),
    (r"^متكرر: (.+)$", r"Duplicates: \1"),
    (r"^اتغير من أسبوع: ([0-9]+) ملفات، إجمالي (.+)\.$",
     r"Changed in the last week: \1 files, \2 in total."),
    (r"^  من أقل من دقيقة — (.+) \((.+)\)$", r"  under a minute ago - \1 (\2)"),
    (r"^  من (.+) — (.+) \((.+)\)$", r"  \1 ago - \2 (\3)"),
    (r"^سايب في وش الفولدر: ([0-9]+) ملفات، إجمالي (.+)\.$",
     r"Loose in the folder: \1 files, \2 in total."),
    (r"^  ترتيبهم: (.+)$", r"  sort them with: \1"),
    (r"^التقرير ده قراءة بس: مفيش أي ملف اتلمس\.$",
     "This report is read-only: no file was touched."),
    (r"^\((.+) ثانية\)$", r"(\1 s)"),
    # --- automatic round (auto)
    (r"^عين: جولة لوحدها \((.+)\)$", r"ain: a round on its own (\1)"),
    (r"^      الوقت: (.+)$", r"      time: \1"),
    (r"^      خدت (.+)\.$", r"      took \1."),
    (r"^      اللوج: (.+)$", r"      log: \1"),
    (r"^      شوف النهاردة: ain auto today$", "      see today: ain auto today"),
    (r"^عين: الإعدادات اتحفظت \(المواعيد: (.+)، سقف التعلّم: (.+)\)\.$",
     r"ain: settings saved (times: \1, learning cap: \2)."),
    (r"^تسجيل المهمة المجدولة بيحصل على ويندوز بس\. الجولة نفسها شغالة في أي مكان: ain auto run$",
     "Registering the scheduled task happens on Windows only. The round itself works anywhere: ain auto run"),
    (r"^عين: تسجيل الجولة التلقائية$", "ain: registering the automatic round"),
    (r"^      المواعيد: (.+) كل يوم$", r"      times: \1 every day"),
    (r"^      بتشتغل بحسابك \((.+)\)، من غير أي باسورد محفوظ، وبأقل صلاحيات\.$",
     r"      runs as you (\1), with no saved password and the fewest permissions."),
    (r"^      لو الجهاز كان مقفول في الميعاد، بتشتغل أول ما يرجع \(StartWhenAvailable\)\.$",
     "      if the machine was off at that time it runs as soon as it is back (StartWhenAvailable)."),
    (r"^      سقف التعلّم في الجولة: (.+)\.$", r"      learning cap per round: \1."),
    (r"^  سقف التعلّم في الجولة: (.+)$", r"  learning cap per round: \1"),
    (r"^      التسجيل فشل \(كود (\d+)\): (.+)$", r"      registration failed (code \1): \2"),
    (r"^      المهمة اتسجلت: (.+)$", r"      task registered: \1"),
    (r"^      إزالتها بأمر واحد: ain auto remove$", "      remove it with one command: ain auto remove"),
    (r"^      تجربة فورًا: ain auto run --notify$", "      try it now: ain auto run --notify"),
    (r"^    مفيش مهمة مجدولة على النظام ده أصلاً\.$", "    There is no scheduled task on this system."),
    (r"^    المهمة اتشالت\. مفيش حاجة هتشتغل لوحدها تاني\.$",
     "    The task was removed. Nothing runs on its own now."),
    (r"^    مقدرتش أشيلها \(كود (\d+)\): (.+)$", r"    Could not remove it (code \1): \2"),
    (r"^عين: الفولدرات اللي بيراقبها$", "ain: the folders it watches"),
    (r"^      مفيش ولا واحد\. زوّد: ain auto watch .*$",
     "      None yet. Add one: ain auto watch <folder>"),
    (r"^    اتشال من المراقبة: (.+)$", r"    No longer watched: \1"),
    (r"^    مش في القايمة: (.+)$", r"    Not in the list: \1"),
    (r"^    مفيش فولدر بالمسار ده: (.+)$", r"    No folder at that path: \1"),
    (r"^عين هيبص على الفولدر ده في كل جولة: (.+)$",
     r"ain will look at this folder every round: \1"),
    (r"^      أول جولة بعد كده بتسجّل اللي موجود، والجولات اللي بعدها بتقول الجديد\.$",
     "      the next round records what is there; later rounds report what is new."),
    (r"^      ما بيمسحش، وما بينقلش، وما بيفتح الملفات: بيقرا الاسم والحجم والتاريخ بس\.$",
     "      it does not delete, move or open files: it reads name, size and date only."),
    (r"^عين: النهاردة$", "ain: today"),
    (r"^      مفيش أي جولة اتسجلت\. لو المفروض يشتغل لوحده: ain auto setup$",
     "      No round was recorded. If it should run on its own: ain auto setup"),
    (r"^      آخر جولة: (.+) \((.+)\) — (.+)$", r"      last round: \1 (\2) - \3"),
    (r"^      النهاردة لسه مجراش حاجة\.$", "      Nothing has run today yet."),

    # --- always-on (live)
    (r"^عين شغال خلاص \(في عملية تانية\)\. مش هشغّل نسخة كمان\.$",
     "ain is already running (in another process). Not starting a second copy."),
    (r"^عين صاحي\. بيسجّل من دلوقت في: (.+)$", r"ain is awake. Recording from now into: \1"),
    (r"^      البص على النافذة كل (\d+) ثانية، ونصها كل (\d+) ثانية\.$",
     r"      window check every \1 s, its text every \2 s."),
    (r"^      نص النافذة مش متاح \((.+)\)\. هسجّل العنوان والبرنامج بس\.$",
     r"      window text not available (\1). Recording the title and program only."),
    (r"^      الصوت مش متاح \((.+)\)\.$", r"      audio not available (\1)."),
    (r"^عين وقف\.$", "ain stopped."),
    (r"^عين شغال خلاص\.$", "ain is already running."),
    (r"^عين اشتغل في الخلفية\.$", "ain started in the background."),
    (r"^بشغّله في المقدمة\. Ctrl-C بيوقفه\.$", "Running in the foreground. Ctrl-C stops it."),
    (r"^عين مش شغال أصلاً\.$", "ain is not running."),
    (r"^مقدرتش أوقفه \(pid (.+)\): (.+)$", r"Could not stop it (pid \1): \2"),
    (r"^عين: الحالة$", "ain: status"),
    (r"^      شغال دلوقت: (.+)$", r"      running now: \1"),
    (r"^وقف النقل: (.+)$", r"stopped the move: \1"),
    (r"^القديم زي ما هو\. مفيش حاجة اتغيرت\.$",
     "the old folder is as it was. nothing changed."),
    (r"^عين شغال دلوقت \(ain live\)\. اقفله الأول، وبعدين انقل الذاكرة\.$",
     "ain is running right now (ain live). Stop it first, then move the memory."),
    (r"^عين شغال دلوقت \(ain live\)، ومش هشيل القديم وهو بيكتب فيه$",
     "ain is running right now (ain live); the old folder will not be removed while it is writing there"),
    (r"^    - (.+)  \(الملف أكبر من (\d+) ميجا، فمقريتوش\)$",
     r"    - \1  (the file is larger than \2 MB, so it was not read)"),
    (r"^      النهاردة: (\d+) سطر مسجل$", r"      today: \1 lines recorded"),
    (r"^      النهاردة: مفيش أي سطر$", "      today: no lines"),
    (r"^      آخر سطر: (.+) \((.+)\)$", r"      last line: \1 (\2)"),
    (r"^      حجم لوج النهاردة: (.+)$", r"      today's log size: \1"),
    (r"^      أوامر: ain live stop / ain live day / ain live cost$",
     "      commands: ain live stop / ain live day / ain live cost"),
    (r"^اكتب الوقت بالشكل ده: ain live day 16:00$", "Write the time like this: ain live day 16:00"),
    (r"^عين: يومك$", "ain: your day"),
    (r"^      مفيش أي حاجة مسجلة النهاردة\. لو المفروض يسجّل: ain live status$",
     "      Nothing recorded today. If it should record: ain live status"),
    (r"^      حوالين (.+):$", r"      around \1:"),
    (r"^      النهاردة كلها:$", "      all of today:"),
    (r"^      مفيش أي حاجة مسجلة في الوقت ده\.$", "      Nothing recorded in that time."),
    (r"^      البرامج اللي كنت فيها:$", "      programs you were in:"),
    (r"^        (.+) — (\d+) مرة، آخر عنوان: (.+)$", r"        \1 - \2 times, last title: \3"),
    (r"^      الكلام اللي اتسمع:$", "      speech it heard:"),
    (r"^      نص من النافذة \(آخر ٣\):$", "      window text (last 3):"),
    (r"^      اللوج: (.+)$", r"      log: \1"),
    (r"^عين: تكلفته$", "ain: what it costs"),
    (r"^      بجرب العملية نفسها (\d+) ثانية وأقيس\.$", r"      measuring the process itself for \1 s."),
    # --- the brain
    (r"^عين: العقل$", "ain: the brain"),
    (r"^  الموديل: (.+)$", r"  model: \1"),
    (r"^  الترخيص: (.+)$", r"  license: \1"),
    (r"^  حجم الموديل على القرص: (.+)$", r"  model size on disk: \1"),
    (r"^  المشغّل: (.+)$", r"  runner: \1"),
    (r"^  المشغّل اللي اتختار: CPU لأن مفيش كارت NVIDIA على الجهاز$",
     "  runner chosen: CPU build (no NVIDIA card on this machine)"),
    (r"^  المشغّل اللي اتختار: (.+)$", r"  runner chosen: \1"),
    (r"^  المسار: (.+)$", r"  path: \1"),
    (r"^  فاضي على الدرايف ده: (.+) من (.+)\.$", r"  free on this drive: \1 of \2."),
    (r"^  اتسطب: (.+) \(من (.+)\)$", r"  installed: \1 (\2 ago)"),
    (r"^  رام الجهاز: (.+) \(فاضي دلوقت (.+)\)، (\d+) معالج\.$",
     r"  machine RAM: \1 (free now \2), \3 CPU cores."),
    (r"^  التركيب: (.+)$", r"  to install: \1"),
    (r"^عين: تنزيل العقل\. كله جوه (.+)، ومفيش أي حاجة بتتسطب على النظام\.$",
     r"ain: downloading the brain. Everything goes in \1; nothing is installed system-wide."),
    (r"^مفيش كارت NVIDIA على الجهاز، فهنستخدم نسخة CPU\.$",
     "No NVIDIA card on this machine, so the CPU build is used."),
    (r"^لقيت كارت NVIDIA: (.+)\.$", r"Found an NVIDIA card: \1."),
    (r"^بدوّر على مشغّل llama.cpp بنسخة (.+):$", r"Looking for the llama.cpp build for \1:"),
    (r"^بدوّر على الموديل:$", "Looking for the model:"),
    (r"^اللي هنزّله: (.+)\s+\((.+) مشغّل \+ (.+) موديل\)\.$",
     r"To download: \1 (\2 runner + \3 model)."),
    (r"^المكان: (.+)$", r"Location: \1"),
    (r"^  الفاضي في (.+) قبل التنزيل: (.+)\.$", r"  free in \1 before the download: \2."),
    (r"^1\) المشغّل:$", "1) the runner:"),
    (r"^2\) الموديل:$", "2) the model:"),
    (r"^العقل جاهز\.$", "The brain is ready."),

    (r"^لأ$", "no"),
    (r"^أيوه$", "yes"),
    (r"^شغال$", "running"),
    # --- goals and skills lists
    (r"^  #(\d+) أولوية (\d+) مفتوح — (.+)$", r"  #\1 priority \2 open - \3"),
    (r"^     اتعمل عليه: (\d+) خطوة$", r"     done on it: \1 steps"),
    (r"^  تشيل هدف: ain goal remove (\d+) \| توقف اللوب: ain goal stop \| ترجّعه: ain goal start$",
     "  remove a goal: ain goal remove <n> | stop the loop: ain goal stop | restart: ain goal start"),
    (r"^  (.+) فشلت محاولات: (\d+) (.+)$", r"  \1 failed, attempts: \2 \3"),
    (r"^  (.+) شغالة محاولات: (\d+) (.+)$", r"  \1 ok, attempts: \2 \3"),



]

COMPILED = [(re.compile(pattern), repl) for pattern, repl in RULES]


def _dedent_pattern(pattern):
    return re.sub(r"^\^ +", "^", pattern)


def _dedent_repl(repl):
    return re.sub(r"^ +", "", repl)


# نفس القواعد من غير مسافات أول السطر — الأوامر بتستخدم مسافات مختلفة لنفس المعنى
COMPILED_ANY = [(re.compile(_dedent_pattern(pattern)), _dedent_repl(repl))
                for pattern, repl in RULES]

WORDS = {
    "بايت": "B", "كيلو": "KB", "ميجا": "MB", "جيجا": "GB", "تيرا": "TB",
    "ملف": "file", "ملفات": "files", "مستند": "document", "مستندات": "documents",
    "فولدر": "folder", "فولدرات": "folders", "ثانية": "s", "دقيقة": "min",
    "ساعة": "hour", "ساعات": "hours", "يوم": "day", "أيام": "days",
    "من أقل من دقيقة": "under a minute",
    "مش متاح": "not available",
    "براميترز": "parameters", "معالج": "CPU", "كارت": "card", "فاضي": "free",
}


_ORDERED = sorted(WORDS.items(), key=lambda kv: -len(kv[0]))


PHRASES = [
    ("الفولدر", "the folder"), ("الملفات", "the files"), ("الملف", "the file"),
    ("ملف واحد", "1 file"), ("فولدر واحد", "1 folder"),
    ("ملفين", "2 files"), ("فولدرين", "2 folders"),
    ("أول محاولة: كتبت من الموديل المحلي", "first try: written by the local model"),
    ("السكربت قال إنه فشل: ", "the script said it failed: "),
    ("سطر النتيجة مش JSON مفهوم", "its result line is not valid JSON"),
    ("مفيش سطر نتيجة", "no result line"),
    ("الموديل المحلي مش متسطّب", "the local model is not installed"),
    ("المدخلات", "inputs"),
    ("أول محاولة: الوصفة زي ما هي", "first try: the recipe as it is"),
    ("غيّرت الطريقة: جرّبت نفس الوصفة بمُدخل مختلف (فولدر المستخدم)",
     "changed the approach: same recipe on a different input (the user folder)"),
    ("غيّرت حاجة واحدة: بسّطت الكود (من غير مشي في الفولدرات الفرعية)",
     "changed one thing: simplified the code (no walking subfolders)"),
    ("نفس الكود اللي كتبته قبل كده، شغّلته بمُدخل مختلف",
     "the same code as before, run with a different input"),
    ("بايثون", "python"), ("فولدرين", "2 folders"), ("فولدرات", "folders"),
    ("فولدر", "folder"), ("ملفات", "files"), ("ملف", "file"),
    ("من أقل من دقيقة", "less than a minute"), ("ثانية", "s"), ("ثواني", "s"),
    ("دقيقة", "min"), ("دقايق", "min"), ("ساعة", "hour"), ("ساعات", "hours"),
    ("يوم", "day"), ("أيام", "days"), ("أسبوع", "week"), ("شهر", "month"),
    ("سنة", "year"), ("مفيش", "none"), ("صفحة", "page"), ("صفحات", "pages"),
]


def _whole(text, ar, en):
    """استبدال الكلمة ككلمة كاملة: مش جوه اسم برنامج أو فولدر."""
    pattern = r"(?<![\w\u0600-\u06ff])" + re.escape(ar) + r"(?![\w\u0600-\u06ff])"
    return re.sub(pattern, en, text)


def _units(text):
    text = text.lstrip("\ufeff")
    for ar, en in PHRASES:
        text = text.replace(ar, en)
    for ar, en in _ORDERED:
        text = _whole(text, ar, en)
    text = re.sub(r"(\d+)\s*سطر", r"\1 lines", text)
    text = re.sub(r"(\d+)\s*سطور", r"\1 lines", text)
    text = text.replace("،", ",")
    text = re.sub(r"لأ(?!ن)", "no", text)
    out = []
    for line in text.split("\n"):
        lead = line[: len(line) - len(line.lstrip())]
        out.append(lead + " ".join(line.split()))
    return "\n".join(out)


def normalize(text):
    """يصلّح الوحدات في نص إنجليزي جاهز (زي اللي بيتبعت من say2)."""
    return _units(text)


def translate(line):
    """بيرجع النص الإنجليزي، أو None لو مفيش ترجمة للسطر ده."""
    line = line.lstrip("\ufeff")
    for pattern, repl in COMPILED:
        if pattern.match(line):
            return _units(pattern.sub(repl, line))
    stripped = line.strip()
    if stripped:
        lead = line[: len(line) - len(line.lstrip())]
        for pattern, repl in COMPILED_ANY:
            if pattern.match(stripped):
                return lead + _units(pattern.sub(repl, stripped))
    if not ARABIC.search(line):
        return line
    if ARABIC.search(_units(line)):
        return None
    return _units(line)
