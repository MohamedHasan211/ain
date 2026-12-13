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


# Two rules of thumb for anything added below, learned the hard way:
# 1. Capture numbers, paths and names - never a whole Arabic phrase. A captured
#    phrase goes back through _units(), and if anything in it is still Arabic the
#    line comes out half English with no "[ar]" prefix, so it reads as a broken
#    translation rather than a miss ("total to store ... من الأصل" became
#    "من اnoصل" because an older rule turns "لأ" into "no" inside "الأصل").
# 2. Prefer one rule per sentence shape over a rule per sentence. The plural
#    forms are the usual trap: Arabic keeps the noun singular after a number.
# 3. Write the pattern from the literal in the source file, not from what the
#    console printed. A rule built from a half-remembered sentence never fires,
#    and a rule that never fires looks exactly like a bypass: the word layer
#    strips the Arabic words, the line comes out wrong, and there is no "[ar]"
#    prefix to tell you a rule was missing. Grep the source, copy the literal.
RULES = [
    # أضيق شكل الأول: "(0.1 ثانية)" بتتطابق كمان مع قاعدة عامة، والقاعدة العامة
    # بتلتقط "أقل من" وتسيبه عربي.
    # --- the do report's timing line
    (r"^\(أقل من 0\.1 ثانية\)$", "(under 0.1 s)"),
    (r"^\((\d+\.\d+) ثانية\)$", r"(\1 s)"),
    (r"^\((\d+) دقيقة\)$", r"(\1 min)"),
    (r"^\((\d+) دقيقة و(\d+) ثانية\)$", r"(\1 min \2 s)"),
    (r"^عين:\ موديل\ البحث\ بالمعنى$", "ain: the search-by-meaning model"),
    (r"^\ \ الملف:\ مش\ متسطّب\.\ شغّل:\ ain\ vec\ setup$", "  file: not installed. Run: ain vec setup"),
    (r"^\ \ المشغّل:\ مش\ موجود\ \(شغّل\ ain\ brain\ setup\)$", "  runner: not there (run ain brain setup)"),
    (r"^\ \ المتجهات:\ مفيش\.\ شغّل:\ ain\ vec\ index$", "  vectors: none. Run: ain vec index"),
    (r"^\ \ من\ غير\ موديل،\ `ain\ ask`\ بيدوّر\ بالكلمات\ زي\ الأول\ —\ وده\ شغال\ دايمًا\.$", "  without a model, `ain ask` searches by words as before - and that always works."),
    (r"^  الموديل: (.+) \(MIT \(.+\)\)$", r"  model: \1 (MIT; the original BAAI model, GGUF build by gpustack)"),
    # --- ain app / vec
    (r"^عين: البرامج على الجهاز$", "ain: programs on this machine"),
    (r"^  لقيت ولا برنامج في (.+)\.$", r"  found no program at \1."),
    (r"^  ملاحظة: ريجستري ويندوز مش متاح على النظام ده$",
     "  note: the Windows registry is not available on this system"),
    (r"^  ملاحظة: قائمة ابدأ مش موجودة على النظام ده$",
     "  note: the Start menu is not on this system"),
    (r"^  ملاحظة: winget مش موجود$", "  note: winget is not installed"),
    (r"^  القايمة محفوظة في: (.+)$", r"  the list is saved in: \1"),
    (r"^عين بيسطّب الحاجات المجانية بس، وما بيدفعش فلوس مكانك\. وأي تسطيب بيتأكد منه بعدين، مش من كود الخروج بتاع المُسطّب\.$",
     "ain installs free things only and never pays on your behalf. Any install is checked afterwards, not taken on the installer's exit code."),
    (r"^عين: البحث بالمعنى$", "ain: search by meaning"),
    (r"^  model: (.+) \(MIT \(.+\)\)$",
     r"  model: \1 (MIT; the original BAAI model, GGUF build by gpustack)"),
    (r"^  file: مش متسطّب\. شغّل: ain vec setup$", "  file: not installed. Run: ain vec setup"),
    (r"^  runner: missing \(شغّل ain brain setup\)$", "  runner: missing (run ain brain setup)"),
    (r"^  المتجهات: مفيش\. شغّل: ain vec index$", "  vectors: none. Run: ain vec index"),
    (r"^  من غير موديل، `ain ask` بيدوّر بالكلمات زي الأول — وده شغال دايمًا\.$",
     "  without a model, `ain ask` searches by words as before - and that always works."),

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
    (r"^لقيت (\d+) (?:ملفات|ملف) في فهرسة (.+)\.$", r"Found \1 files in the index of \2."),
    (r"^لقيت ملف واحد في فهرسة (.+)\.$", r"Found 1 file in the index of \1."),
    (r"^لقيت ملفين في فهرسة (.+)\.$", r"Found 2 files in the index of \1."),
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
    (r"^  البصمة اتحسبت لـ (.+)، والباقي \((.+)\) اتساب بالاسم والحجم والتاريخ\.$",
     r"  fingerprints computed for \1; the rest (\2) were left by name, size and date."),
    (r"^  استثنيت (\d+) فولدرات بالاسم.*$", r"  skipped \1 folders by name."),
    (r"^  كل فولدر في المسارات دي اتقرا من غير مشاكل\.$", "  every folder under those roots was read without problems."),
    (r"^  دي أول فهرسة، فمفيش حاجة تتقارن بيها لسه\.$", "  this is the first index, so there is nothing to compare with yet."),
    # --- the shared footer
    (r"^الأمر ده بيقرا بس:.*$",
     "This command only reads: it does not delete, move or change any file outside its own data folder."),
    (r"^عين بيقيس حاجة الجهاز وبيتصرف في اللي هو عمله بس:.*$",
     "ain measures the machine and only acts on what it created itself: it does not delete your files, "
     "does not close a program that is not its own, and does not touch any account."),
    (r"^عين بيمشي على أهدافك بالترتيب لما اللوب يشتغل.*$",
     "ain works through your goals in order when the loop runs. It does not delete, does not move anything "
     "outside a folder you named, does not touch accounts, does not spend money. Stop it with: ain goal stop"),

    # --- health
    (r"^عين: صحة الجهاز$", "ain: machine health"),
    (r"^  القرص (.+) فاضي (.+)، المعالج (.+)$", r"  disk \1 free \2, CPU \3"),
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



    # سطر حالة الجهاز: القرص والمعالج في سطر واحد، بيتجمّع من أجزاء.
    (r"^  القرص (.+?) فاضي (.+)$", r"  disk \1 free \2"),
    # --- ويندوز: أسطر ما بتطلعش على لينكس، فمفيش قاعدة كانت بتغطيها.
    # سطرين ain auto status اللي بيقروا المهمة المجدولة من schtasks. الاتنين
    # بيطلعوا على ويندوز بس، فماكانش لهم قاعدة، وكانوا بيطلعوا عربي في وضع
    # الإنجليزي على جهاز محمد — وده اللي كشفه رانر ويندوز.
    (r"^  المهمة في ويندوز: مسجلة$", "  the Windows task: registered"),
    (r"^  المهمة في ويندوز: مش مسجلة \(شغّل: ain auto setup\)$",
     "  the Windows task: not registered (run: ain auto setup)"),
    (r"^  الملف المطلوب: (.+) \(بيجي مع التثبيت، أو من إصدارات الريبو\)\.$",
     r"  file needed: \1 (it comes with the install, or from the repo releases)."),
    (r"^  المعالج: ([\d.]+)% \(([\d.]+) ثانية معالج في ([\d.]+) ثانية، (\d+) قراية نافذة\)\.$",
     r"  CPU: \1% (\2 s of CPU over \3 s, \4 window reads)."),
    (r"^  المعالج: مقدرتش أقيسه على النظام ده\.$",
     "  CPU: could not measure it on this system."),
    # --- ain index / status / find / big / dup (ain.py)
    (r"^  شفت (\d+) ملف(?:ات)? في (\d+) فولدر(?:ات)?\.$", r"  saw \1 files in \2 folders."),
    (r"^  استثنيت فولدر واحد بالاسم \(.+\)\.$",
     "  skipped 1 folder by name (Windows, Program Files, AppData, node_modules, and any hidden folder)."),
    (r"^  استثنيت فولدرين بالاسم \(.+\)\.$",
     "  skipped 2 folders by name (Windows, Program Files, AppData, node_modules, and any hidden folder)."),
    (r"^  استثنيت (\d+) فولدر بالاسم \(.+\)\.$",
     r"  skipped \1 folders by name (Windows, Program Files, AppData, node_modules, and any hidden folder)."),
    (r"^  واستثنيت ملف واحد مخفي\.$", "  and skipped 1 hidden file."),
    (r"^  واستثنيت ملفين مخفي\.$", "  and skipped 2 hidden files."),
    (r"^  واستثنيت (\d+) ملفات مخفي\.$", r"  and skipped \1 hidden files."),
    (r"^  واستثنيت (\d+) ملف مخفي\.$", r"  and skipped \1 hidden files."),
    (r"^  (.+) مقدرتش أقراه\. مش اتخطيته في السر:$", r"  could not read \1. It was not skipped silently:"),
    (r"^  فولدرين مقدرتش أقراها\. مش اتخطيتها في السر:$",
     "  could not read 2 folders. They were not skipped silently:"),
    (r"^  (\d+) فولدرات مقدرتش أقراها\. مش اتخطيتها في السر:$",
     r"  could not read \1 folders. They were not skipped silently:"),
    (r"^  (\d+) فولدر مقدرتش أقراها\. مش اتخطيتها في السر:$",
     r"  could not read \1 folders. They were not skipped silently:"),
    (r"^    - (.+)  \(فولدر رابط \(junction/symlink\): مش بمشي وراه\)$",
     r"    - \1  (a junction/symlink folder: not walking into it)"),
    (r"^  console can show Arabic: yes \(.+\)$",
     "  console can show Arabic: yes (the output is a file or a pipe, not a screen)"),
    (r"^مفيش فهرسة قديمة، فـ`ain changes` محتاج فهرسة تانية\.$",
     "no earlier index, so `ain changes` needs a second index."),
    (r"^  الووكر بالرست: مش متسطّب، فالفهرسة بتمشي بمسار البايثون$",
     "  the Rust walker is not installed, so indexing uses the Python path"),
    (r"^size: (.+) اتعدل: (.+)$", r"size: \1 modified: \2"),
    (r"^إجمالي الحجم: (.+)\.$", r"total size: \1."),
    (r"^أكبر (\d+) ملف في فهرسة (.+) \(من إجمالي (.+)\):$",
     r"the biggest \1 files in the index of \2 (of \3 in total):"),
    (r"^    اتعدل: (.+)$", r"    modified: \1"),
    (r"^عين بيبصم الملفات دلوقت عشان يلاقي المتكرر\. ده بيقرا الملفات، ومش بيلمس حاجة\.$",
     "ain is hashing the files now to find duplicates. That reads files; it touches nothing."),
    (r"^لقيت مجموعة واحدة متكررة، والمساحة الضايعة (.+)\.$",
     r"found 1 duplicate group, wasting \1."),
    (r"^لقيت مجموعتين متكررة، والمساحة الضايعة (.+)\.$",
     r"found 2 duplicate groups, wasting \1."),
    (r"^  (.+) × (\d+)  \(ضايع (.+)\)$", r"  \1 × \2  (wasting \3)"),
    (r"^بصمت دلوقت (\d+) (?:ملفات|ملف)، والباقي كان محفوظ من قبل\.$",
     r"hashed \1 files now; the rest were already on record."),
    (r"^بصمت دلوقت ملف واحد، والباقي كان محفوظ من قبل\.$",
     "hashed 1 file now; the rest were already on record."),
    (r"^بصمت دلوقت ملفين، والباقي كان محفوظ من قبل\.$",
     "hashed 2 files now; the rest were already on record."),
    (r"^مفيش ملفات متطابقة بالبصمة\. بصمت (\d+) (?:ملفات|ملف)\.$",
     r"no files match by hash. I hashed \1 files."),
    (r"^مفيش ملفات متطابقة بالبصمة\. بصمت ملف واحد\.$",
     "no files match by hash. I hashed 1 file."),
    (r"^مفيش ملفات متطابقة بالبصمة\. بصمت ملفين\.$",
     "no files match by hash. I hashed 2 files."),
    (r"^عين مابيمسحش المتكرر\. بيعرضه وبس، والقرار ليك\.$",
     "ain does not delete duplicates. It shows them; the decision is yours."),
    # --- ain do report
    (r"^ملفات تانية: (.+)$", r"other files: \1"),
    (r"^Duplicates: (.+), وده بيسيب (.+) زيادة على الديسك\.$",
     r"Duplicates: \1, wasting \2 on disk."),
    (r"^    و(\d+) غيرهم$", r"    and \1 more"),
    (r"^  (\d+) نسخ × (.+):$", r"  \1 copies × \2:"),
    (r"^اتغير من أسبوع: (.+)، إجمالي (.+)\.$", r"changed in the last week: \1, \2 in total."),
    (r"^سايب في وش الفولدر: (.+)، إجمالي (.+)\.$", r"left loose in the folder: \1, \2 in total."),
    (r"^سايب في وش الفولدر: (.+)\.$", r"left loose in the folder: \1."),
    # --- ain health
    (r"^  في حاجة محتاجة انتباه:$", "  something needs attention:"),
    (r"^    - (.+) بيكبر بسرعة: (.+) في الساعة\.$", r"    - \1 is growing fast: \2 per hour."),
    (r"^  أنضّف اللي عين عمله بنفسه: ain health --fix$",
     "  clean up what ain made itself: ain health --fix"),
    # --- ain ask
    (r"^هقرا (.+) ملف وأحفظ نصهم في الذاكرة\. الملفات نفسها مش هتتلمس\.$",
     r"about to read \1 files and keep their text in memory. The files themselves are not touched."),
    (r"^Finished in (.+): (.+) files اتضافوا\.$", r"Finished in \1: \2 files added."),
    (r"^الذاكرة دلوقت: (.+) (?:مستند|مستندات) \((.+) صفحات، (.+) ملفات\)، (.+) حرف\.$",
     r"memory now: \1 documents (\2 pages, \3 files), \4 characters."),
    (r"^الذاكرة دلوقت: مستند واحد \((.+) صفحات، (.+) ملفات\)، (.+) حرف\.$",
     r"memory now: one document (\1 pages, \2 files), \3 characters."),
    (r"^الذاكرة دلوقت: مستندين \((.+) صفحات، (.+) ملفات\)، (.+) حرف\.$",
     r"memory now: two documents (\1 pages, \2 files), \3 characters."),
    (r"^ده بحث في النص اللي عندي، مش إجابة\. مفيش موديل هنا بيقرا ويرد\.$",
     "this searches the text I hold; it is not an answer. No model here reads and replies."),
    # العدد في العربي ليه أربع أشكال (واحد، مستندين، 3-10 مستندات، 11+ مستند)،
    # فالقاعدة لازم تشيلهم كلهم وإلا السطر بيفضل عربي عند أرقام معيّنة.
    (r"^بدوّر على: (.+) في (\d+) (?:مستند|مستندات)\.$",
     r"looking for: \1 in \2 documents."),
    (r"^بدوّر على: (.+) في مستند واحد\.$", r"looking for: \1 in one document."),
    (r"^بدوّر على: (.+) في مستندين\.$", r"looking for: \1 in two documents."),
    # "مقطع واحد" لازم "1 passage"، و"2 مقطع" لازم "2 passages". القواعد تحت
    # متقسّمة على الرقم (1 لوحده، والباقي 0 أو 2+) عشان كل سطر يطابق قاعدة
    # واحدة بس، وصيغة عدد ما تبقاش مغطاة مرتين أو ناقصة.
    (r"^لقيت 1 مقطع في (\d+) (?:مستند|مستندات)\. النص اللي اتقرا: (.+) حرف\.$",
     r"found 1 passage in \1 documents. Text read: \2."),
    (r"^لقيت 1 مقطع في مستند واحد\. النص اللي اتقرا: (.+) حرف\.$",
     r"found 1 passage in one document. Text read: \1."),
    (r"^لقيت 1 مقطع في مستندين\. النص اللي اتقرا: (.+) حرف\.$",
     r"found 1 passage in two documents. Text read: \1."),
    (r"^لقيت (0|[2-9]|\d{2,}) مقطع في (\d+) (?:مستند|مستندات)\. النص اللي اتقرا: (.+) حرف\.$",
     r"found \1 passages in \2 documents. Text read: \3."),
    (r"^لقيت (0|[2-9]|\d{2,}) مقطع في مستند واحد\. النص اللي اتقرا: (.+) حرف\.$",
     r"found \1 passages in one document. Text read: \2."),
    (r"^لقيت (0|[2-9]|\d{2,}) مقطع في مستندين\. النص اللي اتقرا: (.+) حرف\.$",
     r"found \1 passages in two documents. Text read: \2."),
    (r"^اتفتش في (\d+) (?:مستند|مستندات)\.$", r"searched \1 documents."),
    (r"^اتفتش في مستند واحد\.$", "searched one document."),
    (r"^اتفتش في مستندين\.$", "searched two documents."),
    (r"^الذاكرة فاضية\. اقرا صفحة أو ضيف ملف الأول: ain read <url> / ain add <path>$",
     "memory is empty. Read a page or add a file first: ain read <url> / ain add <path>"),
    (r"^مفيش حاجة تتغلّف\. الذاكرة فاضية\.$",
     "nothing to pack. Memory is empty."),
    (r"^مفيش حاجة تتغلّف\. الذاكرة فاضية بالفلتر ده\.$",
     "nothing to pack. Memory is empty with this filter."),
    (r"^  العنوان: (.+)$", r"  title: \1"),
    (r"^مفيش أي مقطع فيه كل الكلمات دي مع بعض\. جرّب كلمة أقل أو كلمة تانية\.$",
     "no passage has all these words together. Try fewer words, or another word."),
    (r"^  و(\d+) مقطع غيرهم \(استخدم --limit\)\.$",
     r"  and \1 more passages (use --limit)."),
    (r"^  الملف: (.+)$", r"  file: \1"),
    (r"^  السطر (\d+) من نص المستند، اتجمع من (.+)$",
     r"  line \1 of the document text, saved \2 ago"),
    # --- ain pack
    (r"^هغلّف (.+) من الذاكرة \((.+) نص خام\)\.$", r"packing \1 from memory (\2 of raw text)."),
    (r"^  القاموس: (\d+) كلمة \(الكلمة اللي اتكررت مرتين أو أكتر\)\.$",
     r"  dictionary: \1 words (words that appear twice or more)."),
    (r"^  قبل: +(.+)$", r"  before:          \1"),
    (r"^  كود الكلمات: +(.+)  \((.+)\)$", r"  word code:       \1  (\2)"),
    (r"^  بعد ضغط zlib: +(.+)  \((.+)\)$", r"  after zlib:      \1  (\2)"),
    (r"^  القاموس لوحده: +(.+)$", r"  the dictionary:  \1"),
    (r"^  الإجمالي اللي هيتخزن: (.+)  \((.+)× من الأصل\)$",
     r"  total to store: \1  (\2× of the original)"),
    (r"^  الأرشيف: (.+)$", r"  archive: \1"),
    (r"^  القاموس: (.+)$", r"  dictionary: \1"),
    (r"^النص الأصلي زي ما هو في الذاكرة، والتغليف نسخة للخزن والنقل بس\.$",
     "the original text stays as it is in memory; the archive is a copy for storing and moving."),
    # --- ain unpack
    (r"^بفك (.+) في (.+)$", r"unpacking \1 into \2"),
    (r"^  الملفات المطابقة بالبصمة: (.+) من (.+)$", r"  files matching their hash: \1 of \2"),
    (r"^  الحجم اللي رجع: (.+)$", r"  size restored: \1"),
    (r"^  كل ملف رجع بايت ببايت زي الأصل\.$", "  every file came back byte for byte."),
    # --- ain read
    (r"^robots.txt: مفيش، فمفيش قواعد تمنع\.$", "robots.txt: not there, so no rules to respect."),
    (r"^هقرا من (.+)، على نفس الموقع \((.+)\)، بعمق (\d+)\.$",
     r"reading from \1, on the same site (\2), depth \3."),
    (r"^مفيش سقف رقمي: بقرا وببص على رد الموقع\. لو رفض أو اتقل، بهدي السرعة لوحدي وبقول السبب\.$",
     "no numeric cap: I read and watch how the site answers. If it refuses or slows down, I slow down and say why."),
    (r"^بين كل صفحة والتانية (.+)، والاسم اللي بقدّم بيه نفسه: (.+)\.$",
     r"between one page and the next \1, and the name I present: \2."),
    (r"^أقصى وقت للجولة: (.+)، ولو الموقع رفض (\d+) مرات ورا بعض بوقف\.$",
     r"max time for the round: \1, and if the site refuses \2 times in a row I stop."),
    (r"^هجيب بـ HTTP عادي الأول\. لو الموقع رفض، بغيّر الطريقة وأجيب بمتصفح (.+) الحقيقي وأقولك\.$",
     r"I fetch with plain HTTP first. If the site refuses, I change method and fetch with the real \1 browser, and tell you."),
    (r"^خلصت الجولة في (.+): صفحة واحدة اتقروا دلوقت\.$",
     r"the round finished in \1: 1 page read now."),
    (r"^خلصت الجولة في (.+): (\d+) صفحات? اتقروا دلوقت\.$",
     r"the round finished in \1: \2 pages read now."),
    (r"^  يعني (.+) صفحة في الثانية، والوسط (.+) ثانية للصفحة\.$",
     r"  that is \1 pages per second, \2 s per page."),
    (r"^الذاكرة دلوقت: (\d+) (?:مستند|مستندات)، (.+) حرف\.$",
     r"memory now: \1 documents, \2 characters."),
    (r"^الذاكرة دلوقت: مستند واحد، (.+) حرف\.$", r"memory now: one document, \1 characters."),
    (r"^الذاكرة دلوقت: مستندين، (.+) حرف\.$", r"memory now: two documents, \1 characters."),
    # --- ain roots
    (r"^اتزوّد: (.+)$", r"added: \1"),
    (r"^محفوظ في: (.+)$", r"saved in: \1"),
    (r"^شغّل `ain index` عشان يدخل في الفهرسة الجاية\.$",
     "run `ain index` so it goes into the next index."),
    (r"^اتشال: (.+)$", r"removed: \1"),
    (r"^مفيش أي تغيير بين فهرسة (.+) وفهرسة (.+)\.$",
     r"no change between the index of \1 and the index of \2."),
    (r"^مفيش فهرسة قديمة تتقارن\. الفهرسة اللي عندي من (.+)، وشغّل `ain index` تاني وبعدها `ain changes`\.$",
     r"nothing earlier to compare with. The index I have is from \1; run `ain index` again and then `ain changes`."),
    (r"^مفيش أي ملف جديد ولا متمسح ولا متنقل ولا اتغير محتواه\.$",
     "no file was added, removed, moved, or had its content changed."),
    (r"^اللي مقدرتش أقراه في آخر فهرسة: (.+)\.$",
     r"what could not be read in the last index: \1."),
    (r"^عين: مقارنة المسارين على نفس الشجرة$",
     "ain: comparing the two walkers on the same tree"),
    (r"^  الووكر بالرست مش متسطّب على الجهاز ده، فمفيش حاجة تتقارن\.$",
     "  the Rust walker is not installed on this machine, so there is nothing to compare."),
    (r"^  الملف المطلوب: ain_walk \(بيجي مع التثبيت، أو من إصدارات الريبو\)\.$",
     "  the file it needs: ain_walk (it comes with the install, or from the repo releases)."),
    (r"^  الفهرسة شغالة عادي بمسار البايثون من غيره\.$",
     "  indexing works normally on the Python path without it."),
    (r"^إعدادات الأماكن\. الافتراضي كله جوه (.+)\.$",
     r"where things are kept. Everything defaults inside \1."),
    (r"^  (brain|memory) +(.+)  \(الافتراضي\)$", r"  \1  \2  (default)"),
    (r"^          مكان المشغّل والموديلات$",
     "          where the runner and the models go"),
    (r"^          مكان الذاكرة \(نص الصفحات والملفات والفهرس\)$",
     "          where the memory goes (page text, files, index)"),
    (r"^النقل: ain config set memory (.+)$", r"to move it: ain config set memory \1"),
    (r"^المسارات المفهرسة:$", "indexed roots:"),
    (r"^  (.+)  \(موجود\)$", r"  \1  (exists)"),
    (r"^  (.+)  \(مش موجود\)$", r"  \1  (missing)"),
    # --- ain skills
    (r"^مفيش مهارات لسه\. لو الهدف احتاج حاجة مش موجودة، اعملها بـ: ain skills build .+$",
     'no skills yet. If a goal needs something that is missing, build it with: ain skills build "<the thing>"'),
    (r"^المكان اللي بتتحفظ فيه: (.+)$", r"where they are kept: \1"),
    (r"^مهارات عين \((\d+)\) في (.+)$", r"ain skills (\1) in \2"),
    (r"^  (.+) شغالة    محاولات: (\d+)  (.+) — آخر نتيجة: (.+)$",
     r"  \1 ok    attempts: \2  \3 - last result: \4"),
    (r"^  (.+) فشلت    محاولات: (\d+)  (.+) — آخر نتيجة: (.+)$",
     r"  \1 failed    attempts: \2  \3 - last result: \4"),
    (r"^تشوف كود واحدة: ain skills show <الاسم> \| تمسحها: ain skills remove <الاسم>$",
     "see one's code: ain skills show <name> | remove it: ain skills remove <name>"),
    # --- ain source / learn / auto / goal / live (status surfaces)
    # --- ain brain
    (r"^\ \ (.+):\ الملف\ الموجود\ مش\ سليم\ \((.+)\)،\ هينزل\ من\ جديد\.$",
     r"\1: the file there is not intact (\2), downloading it again."),
    (r"^\ \ (.+):\ الجزء\ اللي\ نزل\ قبل\ كده\ مش\ سليم،\ هينزل\ من\ الأول\.$",
     r"\1: the part downloaded before is not intact, starting again from the beginning."),
    (r"^\ \ (.+):\ فيه\ جزء\ نازل\ \((.+)\)،\ هكمّل\ من\ عنده\.$",
     r"\1: there is a part downloaded (\2), I will continue from there."),
    (r"^\ \ اتقطع\ التحميل\.\ الجزء\ محفوظ\ في:\ (.+)$",
     r"the download was cut off. The part is saved in: \1"),
    (r"^\ \ نفس\ الأمر\ هيكمّل\ من\ عنده،\ مش\ من\ الأول\.$",
     r"the same command will continue from there, not from the start."),
    (r"^حفظت\ المسار\ في\ الإعدادات\ بس\ مش\ رجع\ زي\ ما\ هو\ \((.+)\)\.\ مش\ هكمل\.$",
     r"saved the path in the settings but it did not come back as it was (\1). I will not go on."),
    (r"^هحط\ الملفات\ في:\ (.+)\ \ \(اتحفظ\ في\ الإعدادات،\ فمش\ محتاج\ تقولها\ تاني\)$",
     r"I will put the files in: \1  (saved in the settings, so you do not have to say it again)"),
    (r"^\ \ الفاضي\ على\ الدرايف:\ (.+)\ من\ (.+)\.$",
     r"free on the drive: \1 of \2."),
    (r"^\ \ (.+)\ \ \((.+)\)\ \ الترخيص:\ (.+)$",
     r"\1  (\2)  license: \3"),
    (r"^\ \ بصمة\ الأرشيف\ منشورة\ \((.+)\.\.\.\)،\ وهتتأكد\ بعد\ التنزيل\.$",
     r"the archive's fingerprint is published (\1...), and it will be confirmed after the download."),
    (r"^\ \ فشل\ التحميل:\ (.+)$",
     r"the download failed: \1"),
    (r"^\ \ نفس\ الأمر\ هيكمّل\ من\ الجزء\ اللي\ نزل\.$",
     r"the same command will continue from the part that came down."),
    (r"^\ \ بصمة\ الملف\ منشورة\ \((.+)\.\.\.\)،\ وهتتأكد\ بعد\ التنزيل\.$",
     r"the file's fingerprint is published (\1...), and it will be confirmed after the download."),
    (r"^\ \ فشل\ التحميل:\ (.+)$",
     r"the download failed: \1"),
    (r"^\ \ نفس\ الأمر\ هيكمّل\ من\ الجزء\ اللي\ نزل\.$",
     r"the same command will continue from the part that came down."),
    (r"^\ \ المشغّل\ رد\ بخطأ:\ (.+)$",
     r"the runner answered with an error: \1"),
    (r"^\ \ العقل\ مش\ جاهز\.\ الذاكرة\ والبحث\ شغالين\ زي\ ما\ هم\.$",
     r"the brain is not ready. Memory and search work as they are."),
    (r"^\ \ الموديل\ العام\ فضل\ مكانه\ \((.+)\):\ بيجاوب\ على\ الأسئلة،\ وموديل\ الكود\ بيكتب\.$",
     r"the general model stayed where it was (\1): it answers questions, and the code model writes."),
    (r"^\ \ الموديل\ القديم\ مسجّل\ بره\ فولدر\ العقل\ \((.+)\)،\ فمش\ هلمسه\.$",
     r"the old model is registered outside the brain folder (\1), so I will not touch it."),
    (r"^\ \ شلت\ الموديل\ القديم\ بعد\ ما\ الجديد\ اتأكد\ إنه\ شغال:\ (.+)$",
     r"removed the old model after the new one was confirmed working: \1"),
    (r"^\ \ الموديل\ القديم\ لسه\ موجود\ \(مقدرتش\ أشيله\):\ (.+)$",
     r"the old model is still there (I could not remove it): \1"),
    (r"^\ \ الموديل:\ (.+)\ \((.+)\ براميترز،\ Q4_K_M\)$",
     r"the model: \1 (\2 parameters, Q4_K_M)"),
    (r"^\ \ اتسطب:\ (.+)\ \((.+)\)$",
     r"installed: \1 (\2)"),
    (r"^\ \ التقدير:\ الموديل\ بيحتاج\ حوالي\ (.+)\ وقت\ الشغل\.$",
     r"the estimate: the model needs about \1 while it works."),
    (r"^\ \ الفاضي\ دلوقت\ أقل\ من\ كده\.\ اقفل\ شوية\ برامج،\ أو\ سيبها\ على\ مهلها\.$",
     r"the free memory now is less than that. Close a few programs, or leave it to take its time."),
    (r"^\ \ الفاضي\ كفاية\ ليه\.$",
     r"there is enough free memory for it."),
    (r"^\ \ مقدرتش\ أقرا\ رام\ الجهاز\ على\ النظام\ ده\.$",
     r"could not read the machine's RAM on this system."),
    (r"^\ \ اللي\ العقل\ واخد\ على\ القرص:\ (.+)\ في\ (.+)$",
     r"what the brain takes on disk: \1 in \2"),
    (r"^\ \ بنسخ\ (.+)\ من\ (.+)\ إلى\ (.+)$",
     r"copying \1 from \2 to \3"),
    (r"^\ \ اتأكدت\ من\ كل\ ملف\ \(حجم،\ وبصمة\ للملفات\ الصغيرة\)\.$",
     r"checked every file (size, and a fingerprint for the small ones)."),
    (r"^\ \ (.+)\ (.+)\ \ \(الافتراضي\)$",
     r"\1 \2  (the default)"),
    (r"^مفتاح\ مش\ معروف:\ (.+)\ \(المتاح:\ (.+)\)$",
     r"unknown key: \1 (available: \2)"),
    (r"^اكتب\ المسار:\ ain\ config\ set\ (.+)\ D:\\ain\-data$",
     r"type the path: ain config set \1 D:\ain-data"),
    (r"^مش\ هحط\ البيانات\ في\ مكان\ مش\ موجود،\ ومش\ هرجع\ للافتراضي\ في\ السر\.$",
     r"I will not put the data somewhere that is not there, and I will not go back to the default silently."),
    (r"^الفولدر\ مش\ قابل\ للكتابة:\ (.+)$",
     r"the folder is not writable: \1"),
    (r"^هو\ هو\ المكان\ الحالي:\ (.+)$",
     r"that is the current place: \1"),
    (r"^القديم\ زي\ ما\ هو\.\ مفيش\ حاجة\ اتغيرت\ في\ الإعدادات\.$",
     r"the old one is as it was. Nothing changed in the settings."),
    (r"^كتبت\ الإعدادات\ بس\ مش\ رجعت\ زي\ ما\ هي\ \((.+)\)\.\ راجع\ (.+)$",
     r"wrote the settings but they did not come back as they were (\1). Check \2"),
    (r"^\ \ الإعدادات\ اتقرت\ تاني:\ (.+)\ =\ (.+)$",
     r"the settings were read again: \1 = \2"),
    (r"^استخدم:\ ain\ config\ list\ \ أو\ \ ain\ config\ set\ <brain\|memory>\ <path>$",
     r"use: ain config list  or  ain config set <brain|memory> <path>"),
    (r"^موديلات\ عين\.\ كلها\ Apache\-2\.0،\ وكلها\ بتشتغل\ في\ نفس\ الفولدر\.$",
     r"ain models. All Apache-2.0, and all work in the same folder."),
    (r"^جهازك:\ رام\ (.+)\ \(فاضي\ (.+)\)،\ ([\d.]+)\ معالج(.+)\.$",
     r"your machine: RAM \1 (free \2), \3 processors\4."),
    (r"^\ \ \ \ \ \ \ التنزيل:\ (.+)$",
     r"download: \1"),
    (r"^\ \ \ \ \ \ \ يحتاج\ رام:\ حوالي\ (.+)،\ أو\ (.+)\ على\ الكارت\.$",
     r"needs RAM: about \1, or \2 on the card."),
    (r"^\ \ \ \ \ \ \ على\ الجهاز\ ده:\ مش\ هيلاقي\ رام\ كفاية\.$",
     r"on this machine: it will not find enough RAM."),
    (r"^\ \ \ \ \ \ \ على\ الجهاز\ ده:\ الفاضي\ دلوقت\ أقل\ من\ كده\.$",
     r"on this machine: the free memory now is less than that."),
    (r"^تركيب:\ ain\ brain\ setup\ \-\-model\ 7b$",
     r"install: ain brain setup --model 7b"),
    (r"^الموديل\ القديم\ بيتشال\ بعد\ ما\ الجديد\ يتأكد\ إنه\ شغال،\ مش\ قبله\.$",
     r"the old model is removed after the new one is confirmed working, not before."),
    # --- ain brain: سطر الموديل مع الترخيص
    (r"^  (.+)  \((.+)\)  الترخيص: (.+)$",
     r"  \1  (\2)  license: \3"),
    # --- ain brain: قايمة الموديلات. اللي جوه الأقواس كلام مكتوب عن الموديل
    # نفسه (بيانات)، فبيتطبع زي ما هو وما بيتحسبش ترجمة ناقصة.
    (r"^عين: المصادر$", "ain: sources"),
    (r"^  ([a-z]+) \(.+\):$", r"  \1:"),
    # --- ain do write: سطر النافذة وسطر النص
    (r"^\ \ النافذة:\ (.+)\ —\ (.+)$",
     r"  window: \1 - \2"),
    (r"^\ \ النص:\ (.+)$",
     r"  text: \1"),
    # --- ain dup
    (r"^مفيش\ فهرسة\ لسه\.\ شغّل:\ ain\ index$",
     r"no index yet. Run: ain index"),
    (r"^عين\ بيبصم\ الملفات\ دلوقت\ عشان\ يلاقي\ المتكرر\.\ ده\ بيقرا\ الملفات،\ ومش\ بيلمس\ حاجة\.$",
     r"ain is hashing the files now to find the duplicates. That reads files; it touches nothing."),
    (r"^لقيت\ (.+)\ متكررة،\ والمساحة\ الضايعة\ (.+)\.$",
     r"found \1, wasting \2."),
    (r"^\ \ (.+)\ ×\ (\d+)\ \ \(ضايع\ (.+)\)$",
     r"  \1 × \2  (wasted \3)"),
    (r"^\ \ و(.+)\ غيرهم\ \(استخدم\ \-\-limit\)\.$",
     r"  and \1 more (use --limit)."),
    (r"^(.+)\ مقدرتش\ أبصمهم\ \(صلاحيات\):$",
     r"\1 I could not hash (permissions):"),
    (r"^\ \ استثنيت\ (.+)\ فاضي\ \(صفر\ بايت\):\ مالوش\ محتوى\ يتقارن،\ ومش\ بيوفّر\ مساحة\.$",
     r"  empty files skipped (\1): zero bytes, nothing to compare, and it saves no space."),
    (r"^\ \ (.+)\ أكبر\ من\ حد\ المقارنة\ \((.+)\)،\ فمقارنتهم\ اتخطيت:$",
     r"  over the comparison limit (\2): \1 skipped:"),
    (r"^\ \ \ \ و(.+)\ غيرهم\.$",
     r"    and \1 more."),
    (r"^\ \ عايز\ تقارنهم؟\ زوّد\ الحد:\ ain\ dup\ \-\-max\-mb\ (\d+)$",
     r"  want to compare them? raise the limit: ain dup --max-mb \1"),
    (r"^عين\ مابيمسحش\ المتكرر\.\ بيعرضه\ وبس،\ والقرار\ ليك\.$",
     r"ain does not delete duplicates. It shows them, and the decision is yours."),
    # --- ain bench
    (r"^مفيش\ مسارات\.\ اكتب\ مسار:\ ain\ bench\ \"D:\\\"$",
     r"no paths. Write one: ain bench \"D:\\\""),
    (r"^\ \ المسارات:\ (.+)$",
     r"  paths: \1"),
    (r"^\ \ حد\ البصمة:\ (.+)$",
     r"  hash limit: \1"),
    (r"^\ \ الووكر\ بالرست\ مش\ متسطّب\ على\ الجهاز\ ده،\ فمفيش\ حاجة\ تتقارن\.$",
     r"  the Rust walker is not installed on this machine, so there is nothing to compare."),
    (r"^\ \ الملف\ المطلوب:\ (.+)\ \(بيجي\ مع\ التثبيت،\ أو\ من\ إصدارات\ الريبو\)\.$",
     r"  the file it needs: \1 (it comes with the install, or from the repo releases)."),
    (r"^\ \ الفهرسة\ شغالة\ عادي\ بمسار\ البايثون\ من\ غيره\.$",
     r"  indexing works fine on the Python path without it."),
    (r"^\ \ الووكر:\ (.+)$",
     r"  the walker: \1"),
    (r"^\ \ الحجم:\ (.+)\ في\ (.+)\.$",
     r"  size: \1 in \2."),
    (r"^\ \ نفس\ النتيجة؟\ أيوه:\ نفس\ الملفات،\ ونفس\ الحجم\ والتاريخ\ والبصمة\ لكل\ ملف\.$",
     r"  same result? Yes: the same files, and the same size, date and hash for each."),
    (r"^\ \ النتيجتين\ مختلفتين\ في\ الملفات!\ بايثون\ (.+)،\ رست\ (.+)\.$",
     r"  the two results differ on the files! Python \1, Rust \2."),
    (r"^\ \ تنبيه:\ (.+)\ فيهم\ اختلاف\ في\ الحجم\ أو\ التاريخ\ أو\ البصمة\.$",
     r"  note: \1 differ in size, date or hash."),
    (r"^\ \ الفرق:\ رست\ أسرع\ (.+)\ مرة\ من\ غير\ كاش،\ و(.+)\ مرة\ بالكاش\.$",
     r"  difference: Rust is \1x faster with no cache, and \2x with the cache."),
    (r"^\ \ وده\ مش\ فرق\ واضح\.\ لو\ الأرقام\ دي\ هي\ اللي\ على\ جهازك،\ الأفضل\ نسيب\ مسار\ البايثون\ هو\ الأساس\.$",
     r"  and that is not a clear difference. If these are the numbers on your machine, the Python path should stay the default."),
    (r"^\ \ ملاحظة:\ الأرقام\ دي\ للقراءة\ بس\.\ الوقت\ الكلي\ لـ`ain\ index`\ فيه\ كمان\ كتابة\ الفهرس\ بالبايثون\ \(index\.json\ و\ hashes\.json\)،\ ودي\ نفسها\ في\ المسارين،\ فبتاكل\ جزء\ من\ الفرق\.$",
     r"  note: these numbers are for reading only. The total time of `ain index` also includes writing"),
    (r"^\ \ الأرقام\ دي\ من\ الجهاز\ اللي\ شغّلت\ عليه\ الأمر،\ مش\ من\ جهاز\ تاني\.$",
     r"  these numbers come from the machine you ran this on, not from another one."),
    (r"^  زوّد مصدر بتاعك: ain learn add (.+) --subject (.+)$",
     r"  add a source of your own: ain learn add \1 --subject \2"),
    (r"^عين: التعلّم$", "ain: learning"),
    (r"^  لسه مبدأش\. أول موضوع: ain learn (.+)$", r"  not started yet. First subject: ain learn \1"),
    (r"^  المواضيع بترتيبه: (.+)$", r"  subjects in order: \1"),
    (r"^عين: الجولة التلقائية$", "ain: the automatic round"),
    (r"^  المواعيد: (.+)$", r"  times: \1"),
    (r"^  الفولدرات المراقبة: (.+)$", r"  watched folders: \1"),
    (r"^  المهمة المجدولة: على ويندوز بس$", "  the scheduled task: Windows only"),
    (r"^  آخر جولة: (.+)$", r"  last round: \1"),
    (r"^الأداة دي بتحرّك حاجة واحدة بس: بتكتب في فولدر بياناتها\. ما بتمسحش، وما بتنقلش، وما بتلمس أي حساب، وما بتصرفش أي فلوس\.$",
     "this tool changes one thing: it writes inside its own data folder. It does not delete, does not move, does not touch any account, and does not spend money."),
    (r"^عين: الأهداف$", "ain: goals"),
    (r"^  اللوب: متوقف \(ترجّعه: ain goal start\)$", "  the loop: stopped (restart it: ain goal start)"),
    (r"^  اللوب: شغال دلوقت \(جولة (.+)\)$", r"  the loop: running now (run \1)"),
    (r"^  اللوب: مش شغال\. مفيش حاجة بتمشيه لوحده: ain goal run هو اللي بيمشيه\.$",
     "  the loop: not running. Nothing starts it on its own: `ain goal run` is what runs it."),
    (r"^  اللوب: (.+)$", r"  the loop: \1"),
    (r"^  #(\d+)  أولوية (\d+)  (.+)  — (.+)$", r"  #\1  priority \2  \3  - \4"),
    (r"^  آخر ساعة: مفيش أي خطوة$", "  last hour: no steps"),
    (r"^  تشيل هدف: ain goal remove (\d+)   \|   توقف اللوب: ain goal stop   \|   ترجّعه: ain goal start$",
     r"  remove a goal: ain goal remove \1   |   stop the loop: ain goal stop   |   restart it: ain goal start"),
    (r"^  الإعدادات لما يشتغل: النافذة كل (\d+) ثانية، نصها كل (\d+) ثانية، الصوت مفتوح\.$",
     r"  settings when it runs: the window every \1 s, its text every \2 s, audio on."),
    (r"^  الإعدادات لما يشتغل: النافذة كل (\d+) ثانية، نصها كل (\d+) ثانية، الصوت مقفول\.$",
     r"  settings when it runs: the window every \1 s, its text every \2 s, audio off."),
    # --- ain ui (windows, tree, click, set, log)
    (r"^عين بيتحكم في البرامج عن طريق واجهة ويندوز نفسها \(UI Automation\)، وبيتحقق من كل حركة بعدها\. ما بيدّعيش إنه عمل حاجة وهو مش متأكد\.$",
     "ain drives programs through the Windows interface itself (UI Automation), and checks every action afterwards. It does not claim to have done something it is not sure about."),
    (r"^التحكم في واجهة البرامج محتاج ويندوز\. هنا مفيش نوافذ أتحكم فيها\.$",
     "driving a program's interface needs Windows. There are no windows to drive here."),
    (r"^التحكم في واجهة البرامج محتاج ويندوز\.$",
     "driving a program's interface needs Windows."),
    (r"^  للتجربة من غير ويندوز: AIN_UI_FAKE=(.+) ain ui windows$",
     r"  to try it without Windows: AIN_UI_FAKE=\1 ain ui windows"),
    (r"^عين: نوافذ مفتوحة \((.+)\)$", r"ain: open windows (\1)"),
    (r"^  مفيش نوافذ\.$", "  no windows."),
    (r"^قراية شجرة التحكم محتاجة ويندوز\.$", "reading the control tree needs Windows."),
    (r"^  مقدرتش أقرا الشجرة: (.+)$", r"  could not read the tree: \1"),
    (r"^عين: شجرة «(.+)» \(pid (.+)\) — ولا عنصر تحكم$",
     'ain: the "\1" tree (pid \2) - no controls'),
    (r"^عين: شجرة «(.+)» \(pid (.+)\) — عنصر واحد تحكم$",
     'ain: the "\1" tree (pid \2) - 1 control'),
    (r"^عين: شجرة «(.+)» \(pid (.+)\) — عنصرين تحكم$",
     'ain: the "\1" tree (pid \2) - 2 controls'),
    (r"^عين: شجرة «(.+)» \(pid (.+)\) — (\d+) عناصر تحكم$",
     'ain: the "\1" tree (pid \2) - \3 controls'),
    (r"^عين: شجرة «(.+)» \(pid (.+)\) — (\d+) عنصر تحكم$",
     'ain: the "\1" tree (pid \2) - \3 controls'),
    (r"^  الطريق: UI Automation \((.+)\)$", r"  route: UI Automation (\1)"),
    (r"^  مش لاقي النافذة\. قول اسمها: --window chrome، أو --pid 1234، أو --foreground$",
     "  window not found. Name it: --window chrome, or --pid 1234, or --foreground"),
    (r"^عين: كتابة في خانة$", "ain: writing into a field"),
    (r"^عين: دوس على زر$", "ain: clicking a button"),
    (r"^  النافذة: (.+) \(pid (.+)\)$", r"  window: \1 (pid \2)"),
    (r"^  التحكم: (.+)$", r"  control: \1"),
    (r"^  القيمة: (.+)$", r"  value: \1"),
    (r"^  الطريق اللي اتجرب: (.+)$", r"  routes tried: \1"),
    (r"^  النتيجة: الحاجة اللي طلبتها مش حصلت\.$",
     "  result: what you asked for did not happen."),
    (r"^  اتحقق: الخانة بقت «(.+)» عن طريق (.+)\.$",
     '  checked: the field now says "\1" via \2.'),
    (r"^  اتكتب عن طريق (.+)، بس مش متأكد إنه دخل \(قريت: (.+)\)\.$",
     r"  written via \1, but not sure it went in (read back: \2)."),
    (r"^  اتداس عن طريق (.+)، والواجهة قبلت الأمر\.$",
     r"  clicked via \1, and the interface accepted it."),
    (r"^  المسار اللي مشيت فيه: UI Automation \((.+)\) — متسجل في (.+)$",
     r"  route taken: UI Automation (\1) - logged in \2"),
    (r"^عين: آخر حركات التحكم$", "ain: recent control actions"),
    (r"^  مفيش حركات لسه\.$", "  no actions yet."),
    (r"^  (.+)  \(غير متحقق\)$", r"  \1  (not verified)"),
    # --- ain resolve render
    (r"^عين: رندر بمشروع Resolve$", "ain: render in a Resolve project"),
    (r"^  المقطع: (.+) \((.+)، (.+)\)$", r"  clip: \1 (\2, \3)"),
    (r"^  المخرج: (.+)$", r"  output: \1"),
    (r"^  الاسم: (.+)$", r"  name: \1"),
    (r"^المقطع مش موجود في المسار ده:$", "the clip is not at this path:"),
    (r"^مفيش حاجة اتعملت\. هات المسار الصح وحاول تاني\.$",
     "nothing was done. Give the right path and try again."),
    (r"^فشل في الخطوة: (.+)$", r"failed at step: \1"),
    (r"^  Resolve/الجهاز قال: (.+)$", r"  Resolve/the machine said: \1"),
    (r"^  المخرج اللي كان مطلوب: (.+)$", r"  the output that was asked for: \1"),
    (r"^  مفيش ملف اتكتب من ناحية عين\.$", "  no file was written by ain."),
    # --- ain find / big: a hit's own lines (the name and path are data, the labels are not)
    (r"^    الفولدر: (.+)$", r"    folder: \1"),
    (r"^    الحجم: (.+)   اتعدل: (.+)$", r"    size: \1   modified: \2"),
    (r"^    اتعدل: (.+)$", r"    modified: \1"),
    (r"^إجمالي الحجم: (.+)$", r"total size: \1"),
    (r"^  و(.+) غيرهم \(استخدم --limit عشان تشوف أكتر\)\.$",
     r"  and \1 more (use --limit to see more)."),
    (r"^الصفحة دي مش من اللي اتقروا قبل كده، فهقراها لوحدها\.$",
     "this page was not one of the ones read before, so I will read it on its own."),
    # --- ain read: robots.txt could not be read at all
    (r"^مقدرتش أقرا robots\.txt \((.+)\)\. مش هكمّل من غير ما أعرف القواعد\.$",
     r"could not read robots.txt (\1). I will not go on without knowing the rules."),
    (r"^مفيش حاجة اتقرت، والطابور ماتلمسش\.$", "nothing was read, and the queue was not touched."),
    # --- ain read: the "already read this one" path
    (r"^robots\.txt: مفيش، فمفيش قواعد تمنع\.$", "robots.txt: not there, so no rules to respect."),
    (r"^الموقع ده اتقري قبل كده لآخره، والصفحة دي كمان: (.+) محفوظة في الذاكرة\.$",
     r"this site was read to the end before, and so was this page: \1 saved in memory."),
    (r"^مفيش حاجة مستنية في الطابور، فمش هطلب من الموقع حاجة تاني\.$",
     "nothing is waiting in the queue, so I will not ask the site for anything again."),
    (r"^لو عايز تعيد القراءة من الأول: ain read (.+) --fresh$",
     r"to read it again from the start: ain read \1 --fresh"),
    # --- do open: the success path (the miss path had rules already)
    (r"^هفتح: (.+)$", r"opening: \1"),
    (r"^اتفتح بالبرنامج الافتراضي\. مفيش أي تعديل حصل مني\.$",
     "opened with the default program. I did not change anything."),
    # --- do find: the hit lines and the closing hint
    (r"^   السطر (\d+): (.+)$", r"   line \1: \2"),
    (r"^عايز المقاطع كاملة\؟ ain ask (.+)$", r"want the full passages? ain ask \1"),
    # --- do delete: the per-file lines and the permanent warning at the end
    (r"^  (.+)  \((.+)، ملف\)$", r"  \1  (\2, file)"),
    (r"^  (.+)  \((.+)، فولدر\)$", r"  \1  (\2, folder)"),
    (r"^    اتمسح$", "    deleted"),
    (r"^    اتمسح — اتنقل لسلة المحذوفات: (.+)$", r"    deleted - moved to the Recycle Bin: \1"),
    (r"^    لسه موجود بعد المحاولة$", "    still there after the attempt"),
    (r"^  ده مسح نهائي: مفيش ترجيع\.$", "  this was a permanent delete: there is no undo."),
    # --- organize: why a file is left alone
    (r"^  - (.+): اختصار \(shortcut\) — سايبه زي ما هو$", r"  - \1: a shortcut - left as it is"),
    (r"^  - (.+): ملف مخفي — سايبه زي ما هو$", r"  - \1: a hidden file - left as it is"),
    (r"^  - (.+): ملف عليه علامة مخفي — سايبه زي ما هو$", r"  - \1: a file marked hidden - left as it is"),
    # --- goal stop / remove
    (r"^اللوب اتوقف\. الأهداف زي ما هي، مش اتشالت\.$",
     "the loop is stopped. The goals are still there, nothing was removed."),
    (r"^  ترجّعه: ain goal start   \|   تشوفهم: ain goal list$",
     "  restart it: ain goal start   |   see them: ain goal list"),
    (r"^مفيش هدف بالاسم أو الرقم ده: (.+)$", r"there is no goal with that name or number: \1"),
    (r"^شوف الأهداف: ain goal list$", "see the goals: ain goal list"),
    # --- ain do organize
    (r"^عين: ترتيب فولدر$", "ain: sorting a folder"),
    (r"^  الترتيب: نوع ثم سنة$", "  order: type, then year"),
    (r"^  الترتيب: نوع$", "  order: type"),
    (r"^  الترتيب: سنة$", "  order: year"),
    (r"^  الفهرس: (.+) \(بستخدم تواريخه لما يكون الملف متسجل فيه\)$",
     r"  the index: \1 (I use its dates when the file is recorded in it)"),
    (r"^  الفهرس: مفيش فهرسة، فبستخدم تاريخ الملف من الديسك نفسه\.$",
     "  the index: none, so I use each file's own date from the disk."),
    (r"^  مفيش ملفات سايبة في وش الفولدر\. مفيش حاجة هتتحرك\.$",
     "  no loose files at the top of the folder. Nothing will move."),
    (r"^  \(فولدرات جوه الفولدر مش بتتلمس، والملفات المخفية والاختصارات بتتساب زي ما هي\.\)$",
     "  (folders inside the folder are not touched, and hidden files and shortcuts are left as they are.)"),
    (r"^الخطة: (.+) هتتحرك، إجمالي (.+)\.$", r"plan: \1 will move, \2 in total."),
    (r"^فولدرات هتتعمل: فولدر واحد$", "folders to be created: 1"),
    (r"^فولدرات هتتعمل: فولدرين$", "folders to be created: 2"),
    (r"^فولدرات هتتعمل: (\d+) فولدرات$", r"folders to be created: \1"),
    (r"^فولدرات هتتعمل: (\d+) فولدر$", r"folders to be created: \1"),
    (r"^فولدرات هتتعمل: (.+)$", r"folders to be created: \1"),
    (r"^حاجات مش هتتحرك \((.+)\):$", r"things that will not move (\1):"),
    (r"^  و(\d+) غيرهم\.$", r"  and \1 more."),
    (r"^دي الخطة بس\. مفيش أي ملف اتحرك، ومفيش أي فولدر اتعمل\.$",
     "this is the plan only. No file was moved and no folder was created."),
    (r"^عشان تنفّذها: نفس الأمر ومعاه --yes$", "to carry it out: the same command with --yes"),
    (r"^اتحرك فعلاً: (.+)، إجمالي (.+)، في (.+)\.$", r"actually moved: \1, \2 in total, in \3."),
    (r"^كل اللي في الخطة اتحرك\. مفيش ملف اتمسح، ومفيش حاجة خرجت من الفولدر\.$",
     "everything in the plan moved. No file was deleted and nothing left the folder."),
    (r"^ترجع كل حاجة مكانها: ain do undo \"(.+)\" --yes$",
     r'to put everything back: ain do undo "\1" --yes'),
    (r"^الأداة دي بتحرّك ملفات جوه الفولدر اللي إنت سميته بس: ما بتمسحش أي ملف، وما بتعدّلش محتوى أي ملف، وكل حركة مكتوبة في لوج تقدر ترجعها\.$",
     "this tool only moves files inside the folder you named: it deletes no file, changes no file's contents, and every move is written to a log you can undo."),
    # --- ain do open / find
    (r"^عين: فتح ملف$", "ain: open a file"),
    (r"^  بدوّر على: (.+) في فهرسة (.+)\.$", r"  looking for: \1 in the index of \2."),
    (r"^مفيش ملف في المسارات المفهرسة اسمه فيه: (.+)$",
     r"no file in the indexed roots has this in its name: \1"),
    (r"^جرّب كلمة أقل، أو: ain find (.+)   \(وبعد كده: ain roots add\)$",
     r"try fewer words, or: ain find \1   (and after that: ain roots add)"),
    (r"^مفيش فهرسة لسه، فمعرفش أدوّر على الملف\. شغّل: ain index$",
     "there is no index yet, so I cannot look for the file. Run: ain index"),
    (r"^عين: دوّر على الملف$", "ain: looking for the file"),
    (r"^  بدوّر على: (.+)$", r"  looking for: \1"),
    (r"^١\) بالاسم في الفهرس:$", "1) by name in the index:"),
    (r"^٢\) في النص اللي اتحفظ في الذاكرة:$", "2) in the text saved in memory:"),
    (r"^   مفيش فهرسة لسه\. شغّل: ain index$", "   there is no index yet. Run: ain index"),
    (r"^   مفيش ملف اسمه أو مساره فيه الكلمات دي \((.+)\)\.$",
     r"   no file whose name or path has these words (\1)."),
    (r"^   و(\d+) غيرهم \(--limit\)\.$", r"   and \1 more (--limit)."),
    (r"^   مفيش مستند في الذاكرة فيه الكلمات دي\. جرّب: ain ask (.+)$",
     r"   no document in memory has these words. Try: ain ask \1"),
    (r"^   الذاكرة فاضية\. ضيف ملفات: ain add \"(.+)\"$",
     r'   memory is empty. Add files: ain add "\1"'),
    # --- ain do delete
    (r"^  هيتمسح \((.+)\):$", r"  will be deleted (\1):"),
    (r"^  ومش هيتمسح \((.+)\):$", r"  and will not be deleted (\1):"),
    (r"^دي الخطة بس\. مفيش أي حاجة اتمسحت\.$", "this is the plan only. Nothing was deleted."),
    # --- ain do close / write
    (r"^قفل البرامج على ويندوز بس\. هنا مفيش نوافذ ويندوز أقفلها\.$",
     "closing programs is Windows only. There are no Windows windows here to close."),
    (r"^  بدوّر على العملية رقم: (\d+)$", r"  looking for the process with pid: \1"),
    (r"^  بدوّر على: (.+)$", r"  looking for: \1"),
    (r"^عين: كتابة في النافذة اللي في المقدمة$", "ain: typing into the foreground window"),
    (r"^  الكتابة في نوافذ ويندوز على ويندوز بس\.$", "  typing into windows is Windows only."),
    (r"^  مفيش حاجة اتكتبت\.$", "  nothing was typed."),
    (r"^كل حاجة على الجهاز: مفيش أي حاجة بتطلع منه\. .+$",
     "everything stays on this machine: nothing leaves it. It does not delete, does not move, does not touch any account, and does not spend money. Stop it with: ain live stop"),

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
    "شغال": "running", "شغالة": "ok", "متوقف": "stopped", "موقوف": "stopped",
    "مفتوح": "open", "خلص": "done",
}


_ORDERED = sorted(WORDS.items(), key=lambda kv: -len(kv[0]))


# صيغ العدد الأربعة لكل اسم الأداة بتطبعه: واحد، اتنين، 3-10، 11+.
# الأطول الأول دايمًا، وإلا "مستند واحد" بيتحول لـ"document واحد".
# الاختبار test_every_word_function_has_english_count_forms بيسأل كل دالة كلمة
# في ain_core عند 0 و1 و2 و3 و11، فأي صيغة جديدة بتفشل هناك.
COUNT_FORMS = (
    # مستند
    ("مستند واحد", "1 document"), ("مستندين", "2 documents"),
    ("مستندات", "documents"), ("مستند", "document"),
    # صفحة
    ("صفحة واحدة ممنوعة", "1 page banned"), ("صفحتين ممنوعتين", "2 pages banned"),
    ("صفحات ممنوعة", "pages banned"), ("صفحة ممنوعة", "page banned"),
    ("صفحة واحدة فشلت", "1 page failed"), ("صفحتين فشلتا", "2 pages failed"),
    ("صفحات فشلت", "pages failed"), ("صفحة فشلت", "page failed"),
    ("صفحة واحدة", "1 page"), ("صفحتين", "2 pages"),
    ("صفحات", "pages"), ("صفحة", "page"),
    # ملف
    ("ملف واحد", "1 file"), ("ملفين", "2 files"),
    ("ملفات", "files"), ("ملف", "file"),
    # فولدر
    ("فولدر واحد", "1 folder"), ("فولدرين", "2 folders"),
    ("فولدرات", "folders"), ("فولدر", "folder"),
    # مجموعة
    ("مجموعة واحدة", "1 group"), ("مجموعتين", "2 groups"),
    ("مجموعات", "groups"), ("مجموعة", "group"),
    # حرف ووقت
    ("حروف", "characters"), ("حرف", "characters"),
    ("أقل من", "under"),
    ("مللي ثانية", "ms"), ("ثانية", "s"),
)


PHRASES = [
    ("ملفات تانية", "other files"), ("files تانية", "other files"),
    ("احمي اللابتوب: المساحة والحرارة والبطارية", "protect the laptop: space, heat and battery"),
    ("من أقل من دقيقة", "less than a minute"),
    ("أقل من 0.1 ثانية", "under 0.1 s"), ("أقل من دقيقة", "less than a minute"),
    ("حجمه مش معروف", "its size is not known"),
    ("مش معروف دلوقت", "not known right now"),
    ("النسخة مش مطابقة بالبصمة", "the copy does not match by fingerprint"),
    ("مجموعة واحدة", "1 group"), ("مجموعتين", "2 groups"),
    ("مجموعات", "groups"), ("مجموعة", "group"),
    ("اتضافوا", "added"), ("اتضاف", "added"),
    ("زيادة على الديسك", "extra on disk"),
    ("وده بيسيب", "wasting"), ("بيكبر بسرعة", "growing fast"),
    ("في الساعة", "per hour"), ("من الأصل", "of the original"),
    ("مقدرتش أقراه", "could not read it"), ("مش بمشي وراه", "not walking into it"),
    ("مش موجود", "missing"), ("اتعدل", "modified"), ("إجمالي", "in total"),
    ("ضايع", "wasting"), ("موجود", "exists"), ("تانية", "other"),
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
    ("الأمر ده بيشتغل على ويندوز بس (Resolve عندك هناك). الجهاز اللي بشتغل عليه دلوقت مش ويندوز.",
     "this command only runs on Windows (that is where your Resolve is). The machine I am on now is not Windows."),
    ("الجهاز ده مش ويندوز، فمفيش Resolve أصلاً", "this machine is not Windows, so there is no Resolve at all"),
    ("مفيش عملية Resolve.exe شغالة. افتح Resolve الأول (وسيبه مفتوح)، وبعدين شغّل الأمر تاني.",
     "no Resolve.exe process is running. Open Resolve first (and leave it open), then run the command again."),
]


def _whole(text, ar, en):
    """استبدال الكلمة ككلمة كاملة: مش جوه اسم برنامج أو فولدر."""
    pattern = r"(?<![\w\u0600-\u06ff])" + re.escape(ar) + r"(?![\w\u0600-\u06ff])"
    return re.sub(pattern, en, text)


COUNT_NOUNS = ("file", "folder", "document", "page", "copy", "group", "passage",
               "word", "line", "site", "attempt", "hour", "day", "week", "month", "year")


def _plurals(text):
    """العربي بيحط الاسم مفرد بعد الرقم، والإنجليزي لازم يجمع:
    "3008 file" بتبقى "3008 files"، و"1 files" بتبقى "1 file".
    """
    def fix(m):
        number, noun = m.group(1), m.group(2)
        if number == "1":
            return "%s %s" % (number, noun)
        return "%s %ss" % (number, noun)

    pattern = r"\b(\d+) (%s)\b(?!s)" % "|".join(COUNT_NOUNS)
    return re.sub(pattern, fix, text)


# مسار أو اسم ملف فيه عربي هو بيانات، مش كلام. من غير الحماية دي، اسم فولدر
# زي "مستندات" جوه مسار بيتحول لـ"documents"، والسطر بيطبع مسار مش موجود على
# الديسك - وده أسوأ من سطر عربي: المستخدم يدوّر على فولدر مش موجود.
# الفاصلة والقوس العربي مش جزء من المسار: "،" بتفصل بين مسارين، ولو دخلت في
# التوكن بتاع المسار ما بتتحولش لـ"," ويفضل السطر عربي من غير سبب.
_PATH_TOKEN = re.compile(r"[^\s\"'«»\u060c\u061b\u061f]+[/\\][^\s\"'«»\u060c\u061b\u061f]*")

# التوكن اللي شكله مسار أو اسم ملف. حروف بس في الامتداد عشان "0.0 s"
# مايتحسبش اسم ملف.
_DATA_TOKEN = re.compile(
    r"[^\s\"'«»\u060c\u061b\u061f]+[/\\][^\s\"'«»\u060c\u061b\u061f]*"
    r"|[^\s\"'«»\u060c\u061b\u061f]*\.[A-Za-z]{1,5}\b")


def _arabic_inside_a_name(line):
    """عربي جوه اسم ملف أو مسار؟ ده بيانات محمد، مش كلام لسه مااتترجمش."""
    for m in _DATA_TOKEN.finditer(line):
        if ARABIC.search(m.group(0)):
            return True
    return False


def _sub_keeping_data(pattern, repl, line):
    """بيبدّل بالقاعدة وبيعدّي الناتج على طبقة الوحدات.

    حماية البيانات اللي جوه الالتقاط بتحصل في مكانين تانيين: المسارات وأسماء
    الملفات في _protect_paths، والنص الطويل اللي بيتعرض زي ما هو بيتطبع بـ
    say_data من مكانه. المحاولة إننا نخمّن من طول النص كانت بتسيب جمل عربي
    كاملة من غير ترجمة، فأتشالت.
    """
    return _units(pattern.sub(repl, line))


def _arabic_only_from_captures(pattern, line, out):
    """العربي اللي فاضل في الناتج هو نفسه اللي القاعدة لقطته؟

    القاعدة نفسها عربي (ده اللي بنترجمه)، فالسؤال مش "فين العربي في السطر"
    لكن "العربي اللي لسه باين في الناتج، هو حرف بحرف من اللي القاعدة لقطته؟"
    لو أيوه، يبقى ده كلام محمد نفسه (كلمة بحث، اسم، نص من مستنده) والقاعدة
    عملت شغلها: السطر بيتطبع إنجليزي والكلمة زي ما هي، من غير [ar] ومن غير
    ما يتحسب "لسه مش إنجليزي". لو فيه عربي تاني في الناتج، يبقى ده تسريب
    حقيقي وبيتحسب.
    """
    m = pattern.match(line)
    if not m:
        return False
    groups = [g for g in m.groups() if g]
    if not groups:
        return False
    for run in re.findall(r"[\u0600-\u06FF][\u0600-\u06FF\s\u064B-\u0652]*", out):
        run = run.strip()
        if not run:
            continue
        if not any(run in g for g in groups):
            return False
    return True


# اسم ملف من غير مسار: "مستندات.txt". ده برضه بيانات، ومفيش سبب نترجم جواه.
_NAME_TOKEN = re.compile(r"[^\s\"'«»\u060c\u061b\u061f]*\.[A-Za-z]{1,5}\b")


def _protect_paths(text, hold):
    def stash(m):
        key = "\x00%d\x00" % len(hold)
        hold[key] = m.group(0)
        return key

    def stash_name(m):
        # الاسم العربي بيتساب زي ما هو: "مستندات.txt" كان بيطلع
        # "documents.txt" - اسم ملف مش موجود على الديسك.
        if ARABIC.search(m.group(0)):
            return stash(m)
        return m.group(0)

    text = _PATH_TOKEN.sub(stash, text)
    return _NAME_TOKEN.sub(stash_name, text)


def _units(text):
    text = text.lstrip("\ufeff")
    hold = {}
    text = _protect_paths(text, hold)
    # "من 15 دقيقة" معناها "15 min ago": "من" لوحدها ما بتتحولش، فالسطر كان
    # بيطلع "من 15 min" - نص إنجليزي ونص عربي في نفس السطر.
    text = text.replace("من أقل من دقيقة", "less than a minute ago")
    text = re.sub(r"من (\d+) (دقيقة|ساعة|يوم|أيام)", r"\1 \2 ago", text)
    text = text.replace("من يوم", "a day ago")
    for ar, en in COUNT_FORMS:
        text = text.replace(ar, en)
    for ar, en in PHRASES:
        text = text.replace(ar, en)
    for ar, en in _ORDERED:
        text = _whole(text, ar, en)
    # أعداد بتحمل كلمة عربية: "765 ملف"، "12 فولدر"، والمثنى "ملفين"/"فولدرين".
    # القاعدة اللي بتاخد الرقم في مجموعة بترجّع النص اللي جوه، فلو الكلمة نفسها
    # عربية السطر بيطلع بـ[ar] — وده اللي حصل على رانر فيه 765 ملف.
    # أجزاء سطر حالة الجهاز: المعالج والحرارة والبطارية. الكلمات دي مالهاش
    # معنى تاني في مخرجات الأداة، فتحويلها هنا بيمنع [ar] على سطر اتجمّع من
    # أجزاء ومفيش قاعدة كاملة بتغطيه.
    text = text.replace("، المعالج ", ", CPU ").replace("المعالج ", "CPU ")
    text = text.replace("، الحرارة ", ", temp ").replace("الحرارة ", "temp ")
    text = text.replace("، البطارية ", ", battery ").replace("البطارية ", "battery ")
    text = text.replace("(على البطارية)", "(on battery)")
    text = re.sub(r"\b(\d+)\s*ملفات?\b", r"\1 files", text)
    text = re.sub(r"\b(\d+)\s*فولدرات?\b", r"\1 folders", text)
    text = text.replace("ملف واحد", "1 file").replace("ملفين", "2 files")
    text = text.replace("فولدر واحد", "1 folder").replace("فولدرين", "2 folders")
    text = re.sub(r"(\d+)\s*سطر", r"\1 lines", text)
    text = re.sub(r"(\d+)\s*سطور", r"\1 lines", text)
    text = _plurals(text)
    text = text.replace("،", ",").replace("؟", "?").replace("؛", ";")
    text = re.sub(r"لأ(?!ن)", "no", text)
    for key, value in hold.items():
        text = text.replace(key, value)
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
            out = _sub_keeping_data(pattern, repl, line)
            if ARABIC.search(out):
                # القاعدة اتطابقت بس النتيجة لسه فيها عربي. لو العربي كله جاي
                # من اللي القاعدة لقطته، يبقى ده كلام محمد نفسه والسطر خلاص
                # إنجليزي: بيتطبع زي ما هو من غير علامة ومن غير ما يتحسب.
                if _arabic_only_from_captures(pattern, line, out):
                    return out
                # غير كده العربي في نص القاعدة نفسها: ده تسريب حقيقي.
                return None
            return out
    stripped = line.strip()
    if stripped:
        lead = line[: len(line) - len(line.lstrip())]
        for pattern, repl in COMPILED_ANY:
            if pattern.match(stripped):
                out = lead + _sub_keeping_data(pattern, repl, stripped)
                if ARABIC.search(out):
                    if _arabic_only_from_captures(pattern, stripped, out):
                        return out
                    return None
                return out
    if not ARABIC.search(line):
        return line
    if not ARABIC.search(_PATH_TOKEN.sub("", line)):
        # العربي اللي فاضل كله جوه مسار: السطر ده مسار حقيقي، مش سطر لسه
        # مااتترجمش. بنسيبه زي ما هو بدل ما نحط عليه "[ar]" وندّعي إنه ناقص.
        return line
    if _arabic_inside_a_name(line):
        # الاسم العربي بتاع محمد جزء من بياناته، و"مستندات.txt" كان بيرجع
        # "documents.txt" أو "docsات.txt" - اسم ملف مش موجود. نسيبه عربي مع [ar]
        # بدل ما نترجم جوه الاسم.
        return None
    if ARABIC.search(_units(line)):
        return None
    return _units(line)
