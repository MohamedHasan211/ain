"""حارس كود الخروج في وركفلو التسطيب — ملف صغير لوحده، مش جوه run_tests.py.

السبب: الخطوة اللي بتسطّب من الـzip بتخلص بـ`exit 0` مقصود، لأن آخر أمر فيها
بيفشل عن قصد (ملف مبدّل بيتقبلش). من غير `exit 0` الخطوة بتطلع حمرا وهي شغالة
صح. ومن غير فحص `$null -eq $code` الفحص بيعدّي من غير ما يجرّب حاجة أصلاً، لأن
`$LASTEXITCODE` الفاضي مش بيساوي صفر.

الحارس ده بيثبت إن الاتنين لسه مكانهم، وإن `exit 0` مش بيمسح فشل حقيقي: كل فحص
في الخطوة بيفشل بـ`throw`، والـ`exit 0` هو آخر سطر وبس.

بيشتغل لوحده: python tests/test_workflow_exit_codes.py
(ومش محتاج run_tests.py ولا أي مكتبة برّه بايثون نفسه.)
"""

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(ROOT, ".github", "workflows", "build-windows.yml")
STEP_NAME = "Install from the built zip, the way a person would"

failures = []
checks = 0


def check(cond, msg):
    global checks
    checks += 1
    if not cond:
        failures.append(msg)
        print("FAIL: %s" % msg)


def step_block(text, name):
    """نص الخطوة من سطر `- name:` لحد الخطوة اللي بعدها."""
    lines = text.splitlines()
    start = None
    for i, line in enumerate(lines):
        if line.strip() == "- name: " + name:
            start = i
            break
    if start is None:
        return None
    out = []
    for line in lines[start + 1:]:
        if re.match(r"^      - name:", line) or re.match(r"^      - uses:", line):
            break
        out.append(line)
    return "\n".join(out)


def main():
    if not os.path.isfile(WORKFLOW):
        print("FAIL: the workflow is not here: %s" % WORKFLOW)
        return 1
    text = open(WORKFLOW, encoding="utf-8").read()

    block = step_block(text, STEP_NAME)
    check(block is not None, "the install step '%s' is gone from build-windows.yml" % STEP_NAME)
    if block is None:
        print("%d checks, %d failed" % (checks, len(failures)))
        return 1

    body = [l for l in block.splitlines() if l.strip()]
    code = [l for l in body if not l.strip().startswith("#")]
    # الفحوص كلها على الكود نفسه: التعليق فوق الفحص فيه نفس النص، ولو قريت
    # التعليق الحارس بيبقى بيوافق على كود اتشال — ده اللي حصل في أول نسخة.
    code_text = "\n".join(code)

    # ١) آخر سطر بيتنفّذ في الخطوة هو exit 0
    last = code[-1].strip() if code else ""
    check(last == "exit 0",
          "the install step does not end with 'exit 0' (it ends with %r), so a run that worked "
          "goes red because the last command failed on purpose" % last)

    # ٢) ومفيش exit تاني قبلها — الـexit 0 مش بيغطي فشل ولا بينجّح خطوة وقعت في النص
    exits = [(i, l.strip()) for i, l in enumerate(code) if re.match(r"^exit\b", l.strip())]
    check(len(exits) == 1,
          "the install step has %d exit statements, not one: %s"
          % (len(exits), ", ".join("%s (line %d)" % (s, i) for i, s in exits)))

    # ٣) فحص الملف المبدّل بيفحص $null قبل الكود
    check("$null -eq $code" in code_text,
          "the tampered-file check no longer tests $null -eq $code, so a step where the installer "
          "never ran passes: an empty $LASTEXITCODE is not 0")
    null_at = code_text.find("$null -eq $code")
    zero_at = code_text.find("-eq 0", null_at if null_at >= 0 else 0)
    check(null_at >= 0 and zero_at > null_at,
          "the $null check is not part of the same condition as -eq 0")

    # ٤) الفشل كله بـthrow، عشان الـexit 0 مايكونش هو اللي بيبلع الأخطاء
    throws = len(re.findall(r"\bthrow\b", code_text))
    check(throws >= 5,
          "the install step only throws %d times: a failing check would not stop the step" % throws)

    # ٥) أي أمر بيفشل بيوقف الخطوة: ErrorActionPreference Stop
    check("$ErrorActionPreference = 'Stop'" in code_text,
          "the install step does not set $ErrorActionPreference = 'Stop', so a failed command "
          "would not stop it and 'exit 0' would report success")

    # ٦) الخطوة مش مسموح لها تفشل بهدوء
    check("continue-on-error" not in block,
          "the install step is allowed to fail quietly (continue-on-error)")

    # ٧) خطوة النشر متقفلة على مدخل صريح: ديسپاتش عادي ماينشرش
    publish = step_block(text, "Publish")
    check(publish is not None, "there is no Publish step")
    if publish is not None:
        check("github.event.inputs.publish == 'true'" in publish,
              "Publish is not gated on inputs.publish == 'true': a dispatch would publish a release")
        check("contents: write" in text or "GH_TOKEN" in publish,
              "Publish has no token to publish with")

    # ٨) والحارس نفسه بيتشغّل: الخطوة اللي بتشغّله موجودة في نفس الوركفلو
    check("tests/test_workflow_exit_codes.py" in text,
          "this guard is not wired into build-windows.yml, so nothing runs it")

    if failures:
        print("%d checks, %d failed" % (checks, len(failures)))
        return 1
    print("%d checks, 0 failed" % checks)
    return 0


if __name__ == "__main__":
    sys.exit(main())
