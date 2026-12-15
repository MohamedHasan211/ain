#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""عين: من جملة عربي لخطة على الجهاز — من غير موديل.

ده اللي بيدخل بين «نظّملي فولدر الداونلودز» وبين `ain do organize ... --yes`.
مفيش موديل في الطريق: الجملة بتتفهم من كلماتها ومعانيها (نفس تطبيع ain_skill)،
والخطة بتتبني من نفس الدالة اللي الأمر بينفّذها، فاللي بيتعرض على الشاشة هو
اللي بيتنفّذ بالظبط.

اللي بترجعه الخطة: الأمر اللي بيتنفّذ (`apply_argv`)، والخطة كبيانات، وأمر
الترجيع (`undo`). واللي مافهمتوش بيقول اسمه بدل ما يتحوّل لإجابة عامة.
"""

import os

from ain_core import HOME

# الأفعال اللي عين بتعرفها. الكلمة بتتقارن بعد التطبيع (حروف صغيرة، من غير
# تشكيل، همزات موحّدة، و«ال»/«و»/«ب» من أول الكلمة)، فـ«نظّملي» و«رتب» و«رتّب»
# كلهم فعل واحد.
ACTIONS = {
    # الإنجليزي هو اللي بيتكتب: organize/organise، sort، tidy، arrange، clean up.
    "organize": ("organize", "organise", "organizing", "organising", "sort", "tidy",
                 "arrange", "clean up", "نظم", "نظملي", "تنظيم", "رتب", "ترتيب"),
    "report": ("report", "summary", "summarize", "summarise", "what is in", "what's in",
               "تقرير", "ريبورت", "ايه اللي في", "قولي ايه في"),
    "big": ("big", "biggest", "largest", "taking space", "takes space", "taking up space",
            "how much space", "disk usage", "اكبر", "كبيره", "واخد مساحه", "بياخد مساحه",
            "بتاخد مساحه"),
    "dup": ("duplicate", "duplicates", "duplicated", "same file", "same files", "dupes",
            "متطابق", "مكرر", "مكرره"),
    "find": ("find", "search", "where is", "locate", "look for", "دور", "لاقي", "هات", "فين"),
    "delete": ("delete", "remove", "erase", "امسح", "احذف", "شيل"),
}

# الفولدرات اللي ليها اسم معروف على أي ويندوز. الاسم بيتحوّل لمساره الحقيقي،
# ولو مش موجود بنقول كده بدل ما نخترع مسار.
KNOWN_FOLDERS = (
    (("downloads", "download", "الداونلودز", "داونلودز", "التنزيلات", "تنزيلات"), "Downloads"),
    (("desktop", "سطح المكتب", "ديسكتوب"), "Desktop"),
    (("documents", "document", "docs", "المستندات", "مستندات"), "Documents"),
    (("pictures", "picture", "photos", "الصور"), "Pictures"),
    (("videos", "video", "movies", "الفيديوهات", "فيديوهات"), "Videos"),
)

# اللي عين بترفضه من جملة، وليه. الرفض جزء من الإجابة، مش سكوت.
REFUSED = {
    "delete": {
        "ar": "المسح مش هعمله من جملة. ده الأمر الوحيد اللي مابقبلوش من غير ما تشوف "
              "الأسماء بنفسك: اكتب `ain do delete <المسار>` وشوف الخطة، وبعدها زوّد --yes.",
        "en": "I will not delete from a sentence. It is the one thing I do not accept without "
              "you seeing the names: run `ain do delete <path>` to see the plan, then add --yes.",
    },
}

UNDO_HINT = {
    "ar": "الترجيع: ain do undo \"<ملف اللوج>\" --yes — ورقم اللوج بيطلع آخر التنفيذ، "
          "وقبل ما تأكد تقدر تشوف الخطة كلها.",
    "en": "To take it back: ain do undo \"<log file>\" --yes - the log path is printed when it "
          "finishes, and you can read the whole plan before you confirm.",
}


def _plain(text):
    """نفس تطبيع ain_skill: مصدر واحد لشكل الكلام."""
    import ain_skill
    return ain_skill._plain(text)


def _words(text):
    import ain_skill
    plain, forms = ain_skill._tokens(text)
    return plain, forms


def find_action(need):
    """الفعل اللي في الجملة، أو None. أطول عبارة بتغلب الكلمة الواحدة."""
    _plain_text, forms = _words(need)
    joined = " ".join(forms)
    best = None
    for action, words in ACTIONS.items():
        for word in words:
            flat = _plain(word)
            if not flat:
                continue
            hit = (" %s " % flat) in (" %s " % joined) if " " in flat else flat in forms
            if hit and (best is None or len(flat) > best[1]):
                best = (action, len(flat))
    return best[0] if best else None


PATH_RE = None


def _path_tokens(need):
    """المسارات من النص زي ما هو، مش من الكلمات المنسّقة.

    التنسيق بيحوّل أي علامة مش حرف لمسافة، فمسار زي /tmp/dl كان بيطلع «tmp dl»
    والفولدر يضيع. المسار بيتقرا من النص الأصلي: نص بين علامتي تنصيص، أو
    C:\\...، أو ~\\...، أو /...، أو كلمة فيها فاصل مسار.
    """
    import re as _re
    text = need or ""
    found = []
    for quoted in _re.findall(r'"([^"]+)"|\'([^\']+)\'|«([^»]+)»', text):
        candidate = next((part for part in quoted if part), "")
        if candidate and (os.sep in candidate or "/" in candidate or "\\" in candidate):
            found.append(candidate)
    for token in _re.findall(r"[^\s]+", text):
        if token in found:
            continue
        if (os.sep in token or "/" in token or "\\" in token or token.startswith("~")
                or (len(token) > 2 and token[1] == ":" and token[0].isalpha())):
            found.append(token)
    return found


def find_folder(need, home=None):
    """الفولدر اللي في الجملة: مسار مكتوب، أو اسم معروف. بيرجع (path, how) أو (None, why)."""
    home = home or os.path.expanduser("~")
    plain, forms = _words(need)
    for token in _path_tokens(need):
        path = os.path.abspath(os.path.expanduser(token))
        return path, "path"
    joined = " ".join(plain)
    for names, real in KNOWN_FOLDERS:
        for name in names:
            flat = _plain(name)
            if flat and (" %s " % flat) in (" %s " % joined):
                path = os.path.join(home, real)
                return path, "known"
    return None, "no-folder"


def plan(need, home=None, cwd=None):
    """الخطة كبيانات. مفيش أي تنفيذ هنا، ومفيش أي موديل."""
    need = (need or "").strip()
    if not need:
        return {"ok": False, "understood": False, "unclear": "empty",
                "message_ar": "مفيش جملة.", "message_en": "No sentence."}
    action = find_action(need)
    if not action:
        return {
            "ok": False, "understood": False, "unclear": "action",
            "message_ar": "مفهمتش المطلوب منها. الأفعال اللي أعرفها: ترتيب فولدر، تقرير عن فولدر، "
                          "أكبر حاجة واخدة مساحة، الملفات المتطابقة، تدوير على ملف.",
            "message_en": "I did not understand the action. What I can do: sort a folder, report "
                          "on a folder, show what takes the most space, find duplicate files, "
                          "find a file. Say the action and what you want done.",
            "can_do": sorted(ACTIONS),
        }
    if action in REFUSED:
        return {"ok": False, "understood": True, "action": action, "refused": True,
                "message_ar": REFUSED[action]["ar"], "message_en": REFUSED[action]["en"]}

    folder, how = find_folder(need, home=home)
    if action in ("organize", "report", "big", "dup") and not folder:
        return {
            "ok": False, "understood": True, "action": action, "unclear": "folder",
            "message_ar": "عرفت إنك عايز %s، بس مش عارف فولدر إيه. قول اسم فولدر معروف "
                          "(الداونلودز، سطح المكتب، المستندات) أو اكتب المسار." % _action_word(action),
            "message_en": "I understood the action, but not which folder. Name a known folder "
                          "(Downloads, Desktop, Documents) or write the path.",
        }
    if folder and not os.path.isdir(folder):
        return {"ok": False, "understood": True, "action": action, "folder": folder,
                "unclear": "folder-missing",
                "message_ar": "الفولدر ده مش موجود على الجهاز: %s" % folder,
                "message_en": "That folder does not exist on this machine: %s" % folder}
    if folder and (os.path.abspath(folder) == os.path.abspath(HOME) or
                   os.path.abspath(folder).startswith(os.path.abspath(HOME) + os.sep)):
        return {"ok": False, "understood": True, "action": action, "folder": folder,
                "unclear": "own-data",
                "message_ar": "ده فولدر بيانات عين نفسه. مش هلمسه.",
                "message_en": "That is ain's own data folder. I will not touch it."}

    if action == "organize":
        import ain_do
        built = ain_do.organize_plan(folder, "type")
        steps = []
        for item in built["items"]:
            rel = os.path.relpath(os.path.join(item["dir"], item["name"]), folder)
            steps.append({"from": item["src"], "to": os.path.join(item["dir"], item["name"]),
                          "name": item["name"], "relative": rel, "bytes": item["s"]})
        return {
            "ok": True, "understood": True, "action": "organize", "folder": folder,
            "folder_how": how,
            # نفس --by اللي الخطة اتحسبت بيه: من غيره الأمر بينفّذ ترتيب تاني
            # (نوع وسنة) واللي بيتحرك مش اللي اتقال على الشاشة.
            "apply_argv": ["do", "organize", folder, "--by", built["by"], "--yes"],
            "plan": {
                "moves": len(steps),
                "bytes": built["total"],
                "new_dirs": [os.path.relpath(d, folder) for d in built["new_dirs"]],
                "steps": steps[:200],
                "steps_cut": max(0, len(steps) - 200),
                "skipped": [{"name": name, "why": why} for name, why in built["skipped"][:50]],
                "skipped_count": len(built["skipped"]),
            },
            "undo": {"how": "log", "hint_ar": UNDO_HINT["ar"], "hint_en": UNDO_HINT["en"],
                     "command_after": "ain do undo \"<the log path printed at the end>\" --yes"},
            "message_ar": "الخطة: %d ملف هيتحرك في %s، وفولدرات جديدة: %d. مفيش حاجة اتحركت لسه."
                          % (len(steps), folder, len(built["new_dirs"])),
            "message_en": "The plan: %d files would move inside %s, %d new folders. Nothing has moved yet."
                          % (len(steps), folder, len(built["new_dirs"])),
        }
    if action == "dup":
        return {"ok": True, "understood": True, "action": "dup", "folder": folder,
                "folder_how": how, "apply_argv": ["dup", folder],
                "plan": {"moves": 0, "changes": []},
                "message_ar": "الملفات المتطابقة في %s — بيقرا البصمات بس، مابيلمسش حاجة." % folder,
                "message_en": "Duplicate files in %s - it compares hashes and touches nothing." % folder}
    if action == "report":
        return {"ok": True, "understood": True, "action": "report", "folder": folder,
                "folder_how": how, "apply_argv": ["do", "report", folder],
                "plan": {"moves": 0, "changes": []},
                "message_ar": "تقرير عن %s — بيقرا بس، مابيغيّرش حاجة." % folder,
                "message_en": "A report on %s - reads only, changes nothing." % folder}
    if action == "big":
        return {"ok": True, "understood": True, "action": "big", "folder": folder,
                "folder_how": how, "apply_argv": ["big", folder],
                "plan": {"moves": 0, "changes": []},
                "message_ar": "أكبر الحاجات في %s — بيقرا بس." % folder,
                "message_en": "The biggest things in %s - reads only." % folder}
    # find: الكلمات نفسها هي اللي بتتدوّر
    import ain_skill
    plain, forms = ain_skill._tokens(need)
    skip = set()
    for words in ACTIONS.values():
        for word in words:
            skip.update(_plain(word).split())
    wanted = [w for w in plain if w not in skip and len(w) > 1]
    if not wanted:
        return {"ok": False, "understood": True, "action": "find", "unclear": "words",
                "message_ar": "عايز أدوّر على إيه بالظبط؟",
                "message_en": "What exactly should I look for?"}
    return {"ok": True, "understood": True, "action": "find", "words": wanted,
            "apply_argv": ["find"] + wanted, "plan": {"moves": 0, "changes": []},
            "message_ar": "هندوّر على: %s — بيقرا الفهرس بس." % " ".join(wanted),
            "message_en": "Looking for: %s - reads the index only." % " ".join(wanted)}


def _action_word(action):
    return {"organize": "ترتيب فولدر", "report": "تقرير", "big": "أكبر حاجة واخدة مساحة",
            "dup": "الملفات المتطابقة", "find": "تدوير على ملف"}.get(action, action)


def describe(result, lang="ar"):
    """الخطة كسطور للطرفية. الشاشة بتقرا الـJSON، وده للعين اللي بتكتب أوامر."""
    lines = []
    ar = lang != "en"
    if not result.get("ok"):
        lines.append(result.get("message_ar") if ar else result.get("message_en"))
        if result.get("can_do"):
            lines.append("  " + "، ".join(result["can_do"]))
        return lines
    lines.append(result.get("message_ar") if ar else result.get("message_en"))
    plan_data = result.get("plan") or {}
    for step in plan_data.get("steps") or []:
        lines.append("  %s → %s" % (step["name"], step["relative"]))
    if plan_data.get("steps_cut"):
        lines.append("  و%d غيرهم." % plan_data["steps_cut"])
    if plan_data.get("new_dirs"):
        lines.append("  فولدرات هتتعمل: " + "، ".join(plan_data["new_dirs"]))
    if result.get("undo"):
        lines.append("  " + (result["undo"]["hint_ar"] if ar else result["undo"]["hint_en"]))
    if result.get("apply_argv"):
        verb = "Run" if not ar else "التنفيذ"
        lines.append("  %s: ain %s" % (verb, " ".join('"%s"' % a if " " in a else a
                                                      for a in result["apply_argv"])))
    return lines
