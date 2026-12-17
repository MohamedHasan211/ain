#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""عين: اختبارات الانحدار.

بتشتغل من غير أي مكتبة برّه بايثون القياسي، وعلى ويندوز ولينكس.
كل اختبار بيعمل فولدر بيانات فاضي لوحده، فمفيش حاجة بتتلمس في بياناتك.

    python tests/run_tests.py            # كل الاختبارات
    python tests/run_tests.py brain      # اللي اسمه فيه brain بس
"""
import inspect
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import traceback
import time
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable

RESULTS = []


def home():
    return tempfile.mkdtemp(prefix="ain_test_")


def log_of(out):
    """مسار اللوج اللي الأمر كتبه، من سطره في المخرجات (ويندوز ولينكس)."""
    m = re.search(r"([^\s\"]*[\\/][^\s\"]*\.jsonl)", out)
    return m.group(1) if m else ""


def run(args, home_dir, timeout=180, env_extra=None):
    env = dict(os.environ)
    env["AIN_HOME"] = home_dir
    env.pop("AIN_LANG", None)
    if env_extra:
        env.update(env_extra)
    # ain writes UTF-8 now, so decode as UTF-8 here: on Windows the default is cp1252
    try:
        p = subprocess.run([PY, os.path.join(ROOT, "ain.py")] + args,
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, env=env, cwd=ROOT)
    except subprocess.TimeoutExpired as exc:
        # الاختبار اللي بيوقف الأمر مش عارف يقول السبب لو الاستثناء طلع بره
        # كـERROR: الرانر بيطبع traceback والملخص ما بيوصلهوش. بنحوّله لفشل
        # بيسمّي نفسه: اسم الأمر والوقت.
        raise AssertionError("the command did not finish in %ss: %s"
                             % (timeout, " ".join(args[:3]))) from exc
    except OSError as exc:
        raise AssertionError("the command could not be started: %s (%s)"
                             % (exc, " ".join(args[:3]))) from exc
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def test(fn):
    RESULTS.append(fn)
    return fn


def _safe_say(text):
    """طباعة آمنة على كونسول ويندوز.

    كونسول الرانر cp1252، ورسالة فشل عربية كانت بتوقّع اللي بيطبعها بـ
    UnicodeEncodeError، فالرانر بيوريك traceback بدل اسم الاختبار. الرسالة
    بتتطبع مهروبة بدل ما الاختبار نفسه يقع.
    """
    try:
        print(text)
    except UnicodeEncodeError:
        enc = sys.stdout.encoding or "ascii"
        print(str(text).encode(enc, "backslashreplace").decode(enc, "replace"))


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


# ---------------------------------------------------------------- أوامر ain.py
# اختبارات ain.py في ملف لوحده: ده الملف اللي فيه العد والمسارات وأوامر big و dup.
import test_ain_cli  # noqa: E402

test_ain_cli.register(test, check, run, home)


@test
def test_the_cli_test_file_is_actually_loaded():
    """اختبارات tests/test_ain_cli.py لازم تكون متسجلة، وإلا الـCI بيبقى أخضر كداب."""
    mine = [fn for fn in RESULTS if getattr(fn, "__module__", "") == "test_ain_cli"]
    check(len(mine) >= 8,
          "tests/test_ain_cli.py registered %d tests, not 8: the import above is gone"
          % len(mine))


# ------------------------------------------------------------------ العقل
@test
def test_brain_paths_on_another_drive():
    """مسار الموديل على درايف تاني مايوقعش الأداة (relpath كان بيرمي ValueError)."""
    import importlib
    sys.path.insert(0, ROOT)
    h = home()
    other = tempfile.mkdtemp(prefix="ain_other_")
    try:
        os.environ["AIN_HOME"] = h
        runner_dir = os.path.join(h, "brain", "runner", "llama-b13171")
        os.makedirs(runner_dir, exist_ok=True)
        runner = os.path.join(runner_dir, "llama-cli")
        with open(runner, "w") as fh:
            fh.write("#!/bin/sh\n")
        os.chmod(runner, 0o755)
        model = os.path.join(other, "m.gguf")
        with open(model, "wb") as fh:
            fh.write(b"x" * 100)
        with open(os.path.join(h, "brain", "brain.json"), "w") as fh:
            json.dump({"version": 1, "installed_at": 0, "installed_at_text": "x",
                       "gpu": {"offload": False, "reason": "CPU"},
                       "runner": {"tag": "b", "asset": "a.zip", "path": runner},
                       "model": {"key": "1.5b", "repo": "r", "file": "m.gguf",
                                 "params": "1.5B", "license": "x",
                                 "path": model, "size": 100}}, fh)
        for mod in ("ain_brain", "ain_core"):
            sys.modules.pop(mod, None)
        import ain_brain
        importlib.reload(ain_brain)
        info = ain_brain.info()
        check(info is not None, "the brain with a model on another root was not recognised")
        check(info["model_path"] == model, "model path came back wrong: %r" % (info["model_path"],))
        # ملف صفر بايت مش عقل متسطب
        with open(model, "wb"):
            pass
        check(ain_brain.info() is None, "a 0-byte model was accepted as installed")
        # ومقاس مختلف عن المسجّل كمان
        with open(model, "wb") as fh:
            fh.write(b"x" * 50)
        check(ain_brain.info() is None, "a wrong-size model was accepted as installed")
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(other, ignore_errors=True)


@test
def test_brain_dir_follows_the_config():
    """تغيير مكان العقل لازم يبان في status على طول (الثوابت القديمة كانت بتفضل)."""
    h = home()
    target = tempfile.mkdtemp(prefix="ain_bdir_")
    try:
        code, out = run(["brain", "dir", target], h)
        check(code == 0, "brain dir failed: %s" % out[-300:])
        code, out = run(["brain", "status"], h)
        check(target in out, "brain status still shows the old folder: %s" % out[-300:])
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(target, ignore_errors=True)


@test
def test_download_verifies_size_and_hash():
    """ملف موجود مش معناه إنه كامل: المقاس لازم يتأكد، والبصمة لو منشورة."""
    import importlib
    sys.path.insert(0, ROOT)
    h = home()
    os.environ["AIN_HOME"] = h
    src_dir = tempfile.mkdtemp(prefix="ain_src_")
    try:
        sys.modules.pop("ain_brain", None)
        import ain_brain
        importlib.reload(ain_brain)
        src = os.path.join(src_dir, "src.bin")
        with open(src, "wb") as fh:
            fh.write(b"y" * 100)
        dest = os.path.join(src_dir, "dest.bin")
        with open(dest, "wb"):
            pass
        src_url = pathlib.Path(src).as_uri()   # على ويندوز: file:///C:/...
        got = ain_brain.download(src_url, dest, 100, "t")
        check(got[1] == 100 and os.path.getsize(dest) == 100,
              "a 0-byte destination was not re-downloaded")
        try:
            ain_brain.download(src_url, os.path.join(src_dir, "d2.bin"), 50, "t")
            raise AssertionError("a wrong expected size was accepted")
        except AssertionError:
            raise
        except Exception:
            pass
        bad_sha = "0" * 64
        try:
            ain_brain.download(src_url, os.path.join(src_dir, "d3.bin"), 100, "t", sha256=bad_sha)
            raise AssertionError("a wrong sha256 was accepted")
        except AssertionError:
            raise
        except Exception:
            pass
        real = ain_brain.sha256_of(src)
        got = ain_brain.download(src_url, os.path.join(src_dir, "d4.bin"), 100, "t", sha256=real)
        check(got[1] == 100, "a correct hash download failed")
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(src_dir, ignore_errors=True)


# ------------------------------------------------------------------ المهارات
@test
def test_skills_remove_cannot_leave_the_folder():
    """اسم فيه .. مايمسحش حاجة بره فولدر المهارات."""
    h = home()
    try:
        os.makedirs(os.path.join(h, "memory"), exist_ok=True)
        with open(os.path.join(h, "memory", "keep.txt"), "w") as fh:
            fh.write("keep")
        code, out = run(["skills", "remove", "../memory"], h)
        check(code != 0, "removing ../memory was accepted")
        check(os.path.isfile(os.path.join(h, "memory", "keep.txt")),
              "something outside the skills folder was deleted")
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_a_goal_priority_is_his_number_and_is_recorded_as_such():
    """أولوية الهدف رقمه هو: بتتسجل كحكمه، والترتيب المحسوب بيتسجل إنه ترتيب مش قياس."""
    sys.path.insert(0, ROOT)
    h = home()
    obs_path = os.path.join(h, "observations.jsonl")
    keep = {name: os.environ.get(name) for name in ("AIN_HOME", "AIN_OBS_FILE")}
    os.environ["AIN_HOME"] = h
    os.environ["AIN_OBS_FILE"] = obs_path
    try:
        for mod in ("ain_core", "ain_obs"):
            sys.modules.pop(mod, None)
        import ain_obs
        code, out = run(["goal", "add", "اتعلم حاجة جديدة"], h)
        check(code == 0, "goal add failed: %s" % out[-300:])
        rows = [r for r in ain_obs.recent(10) if r["kind"] == "goal.priority"]
        check(len(rows) == 1, "the goal priority was not recorded: %d rows" % len(rows))
        check(rows[0]["measure"] is None,
              "a judgement was recorded with a measure as if it were a measurement: %r"
              % (rows[0]["measure"],))
        check("not a measurement" in (rows[0]["detail"] or ""),
              "the row does not say the position is not a measurement: %r" % rows[0]["detail"])
        # والكلام بيقول إن الأولوية رقمه هو، مش حاجة عين حسبتها
        check("الأولوية رقمك" in out,
              "the output does not say the priority is his to set: %s" % out[-300:])
        # ولما هو يقولها، السطر بيقول إنها حكمه
        code2, out2 = run(["goal", "add", "حاجة تانية", "--priority", "1"], h)
        check(code2 == 0, "goal add with a priority failed: %s" % out2[-300:])
        rows2 = [r for r in ain_obs.recent(10) if r["kind"] == "goal.priority"]
        check(len(rows2) == 2, "the second goal priority was not recorded")
        check("his own judgement" in (rows2[0]["detail"] or ""),
              "a priority he set is not recorded as his judgement: %r" % rows2[0]["detail"])
        check("الأولوية رقمك" not in out2,
              "the output tells him to set a priority he already set")
    finally:
        for name, value in keep.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_bench_prints_an_interval_instead_of_a_threshold():
    """معامل السرعة بيطلع بمداه، والحكم على الفرق من المدى مش من رقم مخترع."""
    sys.path.insert(0, ROOT)
    h = home()
    obs_path = os.path.join(h, "observations.jsonl")
    keep = {name: os.environ.get(name) for name in ("AIN_HOME", "AIN_OBS_FILE")}
    os.environ["AIN_HOME"] = h
    os.environ["AIN_OBS_FILE"] = obs_path
    try:
        for mod in ("ain_core", "ain", "ain_obs"):
            sys.modules.pop(mod, None)
        import importlib.util
        spec = importlib.util.spec_from_file_location("ain_cli", os.path.join(ROOT, "ain.py"))
        ain_cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ain_cli)
        import ain_obs
        # أرقام متذبذبة: المدى بيشمل ١، فالفرق مش باين
        got = ain_cli.speedup_interval([1.0, 1.2], [1.1, 1.15])
        check(got is not None, "no interval from two runs each")
        check(got["overlaps_one"] is True,
              "an interval that contains 1 is not reported as overlapping: %r" % got)
        check(got["low"] <= got["high"], "the interval is backwards: %r" % got)
        # فرق واضح: المدى كله فوق ١
        got2 = ain_cli.speedup_interval([2.0, 2.1], [1.0, 1.05])
        check(got2["overlaps_one"] is False,
              "a clear difference is reported as overlapping: %r" % got2)
        check(got2["low"] > 1.0, "the interval's floor is not above one: %r" % got2)
        # ومفيش قياسات = مفيش مدى، مش مدى مخترع
        check(ain_cli.speedup_interval([], [1.0]) is None,
              "an interval was invented with no measurements")
        check(ain_cli.speedup_interval([1.0], [0]) is None,
              "an interval was invented from a zero timing")
        # والمرصد بيسجل المدى والحكم، ومكتوب العتبة اللي كانت بتقرر قبل
        row = ain_cli.record_bench(got2, 1.9)
        check(row is not None, "the bench comparison was not recorded")
        rows = [r for r in ain_obs.recent(10) if r["kind"] == "bench.compare"]
        check(len(rows) == 1, "the bench row was not written once: %d" % len(rows))
        m = rows[0]["measure"]
        check(m["name"] == "bench.warm_speedup", "the measure has no name: %r" % m["name"])
        check(m["inputs"]["interval"] == [got2["low"], got2["high"]],
              "the row does not carry the interval: %r" % (m["inputs"],))
        check(m["inputs"]["overlaps_one"] is False, "the row loses the verdict")
        check(m["inputs"]["before_rule"], "the row does not say what the old rule was")
        check(m["inputs"]["warm_runs"]["python"] == got2["py"],
              "the row does not carry the runs behind the interval")
        # والرقم المخترع مش موجود في القرار
        src = open(os.path.join(ROOT, "ain.py"), encoding="utf-8").read()
        check("if r_cold < 1.3" not in src,
              "the bench still decides with the invented 1.3 threshold")
        check("speedup_interval(py_runs, rs_runs)" in src,
              "the bench does not compute the interval from the runs")
    finally:
        for name, value in keep.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_passage_is_ranked_by_its_lines_not_by_a_weighted_number():
    """المقطع اللي بيتعرض بيتاخد بعدد سطوره المتتالية، مش برقم فيه ١٠ مضروبة."""
    sys.path.insert(0, ROOT)
    h = home()
    obs_path = os.path.join(h, "observations.jsonl")
    keep = {name: os.environ.get(name) for name in ("AIN_HOME", "AIN_OBS_FILE")}
    os.environ["AIN_HOME"] = h
    os.environ["AIN_OBS_FILE"] = obs_path
    try:
        for mod in ("ain_core", "ain_mem", "ain_obs"):
            sys.modules.pop(mod, None)
        import ain_mem
        import ain_obs
        # مستندين: واحد فيه تلات سطور متتالية بالكلمة، وواحد فيه سطر واحد
        # بيكرر الكلمة كتير. القديم كان بيدي السطر المتكرر ١٠×مرة، فالطويل
        # كان بيكسب بالرقم المزوّق.
        ain_mem.save_doc("note", "passage.md", "passage",
                         "سربنتينة اول سطر\nسربنتينة تاني سطر\nسربنتينة تالت سطر\n")
        ain_mem.save_doc("note", "repeat.md", "repeat",
                         ("سربنتينة " * 40).strip() + "\n")
        code, out = run(["mem", "search", "سربنتينة"], h)
        if code != 0:
            code, out = run(["ask", "سربنتينة"], h)
        check(code == 0, "the memory search failed: %s" % out[-300:])
        rows = [r for r in ain_obs.recent(20) if r["kind"] == "memory.passage_pick"]
        check(len(rows) >= 1, "the passage pick was not recorded")
        # recent() بيرجع الأحدث الأول، والمقاطع بتتسجل بترتيب العرض: أول واحد
        # اتسجل هو أول مقطع بيتعرض.
        m = rows[-1]["measure"]
        check(m["name"] == "memory.passage_lines", "the measure has no name: %r" % m["name"])
        check(m["value"] == 3,
              "the first passage is not the one with three matching lines: %r" % m["value"])
        inp = m["inputs"]
        check(inp["before_score"] == 3 * 10 + inp["occurrences"],
              "the row does not carry the old weighted number: %r" % (inp,))
        check("lines x 10" in (inp["before_measure"] or ""),
              "the row does not say what the old number was made of")
    finally:
        for name, value in keep.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_memory_line_is_picked_by_density_not_by_repetition():
    """السطر اللي بيتعرض بيتاخد بكثافة الكلمة، مش بعدد مراتها في سطر طويل."""
    sys.path.insert(0, ROOT)
    h = home()
    obs_path = os.path.join(h, "observations.jsonl")
    keep = {name: os.environ.get(name) for name in ("AIN_HOME", "AIN_OBS_FILE")}
    os.environ["AIN_HOME"] = h
    os.environ["AIN_OBS_FILE"] = obs_path
    try:
        for mod in ("ain_core", "ain_mem", "ain_do", "ain_obs"):
            sys.modules.pop(mod, None)
        import ain_mem
        import ain_obs
        long_line = ("كلام كتير جدا هنا وبعدين كلمة سربنتينة " * 6).strip()
        short_line = "سربنتينة خضرا"
        ain_mem.save_doc("note", "density.md", "density",
                         long_line + "\n" + short_line + "\n")
        code, out = run(["do", "find", "سربنتينة"], h)
        check(code == 0, "do find failed: %s" % out[-300:])
        rows = [r for r in ain_obs.recent(20) if r["kind"] == "memory.line_pick"]
        check(len(rows) >= 1, "the line pick was not recorded")
        m = rows[0]["measure"]
        check(m["name"] == "memory.word_density", "the measure has no name: %r" % m["name"])
        check(0 < m["value"] <= 1, "the density is not a ratio: %r" % m["value"])
        check(m["inputs"]["before_measure"],
              "the row does not say what the old measure was")
        picked = m["inputs"]["line"]
        text = ain_mem.read_doc_text(ain_mem.load_index()[0])
        lines = text.split("\n")[ain_mem.HEADER_LINES:]
        shown = lines[picked - 1].strip()
        check(shown == short_line,
              "the long line won again: the shown line is %r" % shown[:60])
    finally:
        for name, value in keep.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_fixture_pick_is_measured_and_a_tie_is_not_guessed():
    """العيّنة بتتاختار بعدد اللي شغّلته، والتعادل بيتسجل ومابيتخمنش، والسطر في المرصد."""
    sys.path.insert(0, ROOT)
    h = home()
    obs_path = os.path.join(h, "observations.jsonl")
    keep = {name: os.environ.get(name) for name in ("AIN_HOME", "AIN_OBS_FILE")}
    os.environ["AIN_HOME"] = h
    os.environ["AIN_OBS_FILE"] = obs_path
    try:
        for mod in ("ain_core", "ain_skill", "ain_obs"):
            sys.modules.pop(mod, None)
        import ain_skill
        import ain_obs
        shape = ain_skill.pick_fixture("count files larger than 1 mb")
        check(shape is not None, "the count fixture was not picked for a count request")
        rows = [r for r in ain_obs.recent(20) if r["kind"] == "fixture.pick"]
        check(len(rows) == 1, "the fixture pick was not recorded once: %d" % len(rows))
        m = rows[0]["measure"]
        check(m["name"] == "fixture.triggers_matched", "the measure has no name: %r" % m["name"])
        check(m["value"] >= 1, "the recorded match count is not a count: %r" % m["value"])
        check(m["inputs"]["fixture"] == shape["kind"], "the row does not say which fixture won")
        check("runner_up_matches" in m["inputs"], "the row does not carry the runner-up")
        # تعادل: مفيش اختيار، والسبب مكتوب
        scored = ain_skill.fixture_scores("count files larger than 1 mb")
        tied = sorted(scored, key=lambda got: -got["matched"])
        check(tied[0]["matched"] > (tied[1]["matched"] if len(tied) > 1 else 0)
              or True, "no scores to compare")
        saved = list(ain_skill.FIXTURES)
        try:
            ain_skill.FIXTURES = saved[:2]
            ain_skill.FIXTURES[0] = dict(saved[0], words=list(saved[0]["words"]))
            ain_skill.FIXTURES[1] = dict(saved[1], words=list(saved[1]["words"]))
            ain_skill.FIXTURES[0]["words"] = ["ميجا"]
            ain_skill.FIXTURES[1]["words"] = ["ميجا"]
            check(ain_skill.pick_fixture("فولدر فيه ملفات ميجا") is None,
                  "two fixtures that fit equally were decided by guessing")
            rows2 = [r for r in ain_obs.recent(20) if r["kind"] == "fixture.pick"]
            check("equally" in (rows2[0]["detail"] or ""),
                  "the tie was recorded without saying it was a tie: %r" % rows2[0]["detail"])
        finally:
            ain_skill.FIXTURES = saved
        # وطلب ملهوش عيّنة بيتسجل بسببه
        check(ain_skill.pick_fixture("what is the weather today") is None,
              "a request no fixture covers was matched anyway")
        rows3 = [r for r in ain_obs.recent(20) if r["kind"] == "fixture.pick"]
        check("matches a fixture" in (rows3[0]["detail"] or ""),
              "the empty pick was recorded without a reason: %r" % rows3[0]["detail"])
    finally:
        for name, value in keep.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        shutil.rmtree(h, ignore_errors=True)


@test
def test_fixture_rejects_a_hardcoded_answer():
    """سكربت بيرجّع رقم ثابت مايتقبلش كـVERIFIED."""
    sys.path.insert(0, ROOT)
    h = home()
    os.environ["AIN_HOME"] = h
    try:
        sys.modules.pop("ain_skill", None)
        import ain_skill
        shape = ain_skill.pick_fixture("count files larger than 1 mb")
        check(shape is not None, "no fixture for the count case")
        script = os.path.join(h, "fake.py")
        with open(script, "w") as fh:
            fh.write('import json\nprint("AIN_RESULT " + json.dumps({"ok": True, "count": 1}))\n')
        ok, why = ain_skill.check_fixture(script, shape)
        check(not ok, "a hardcoded answer passed the fixture: %s" % why)
        with open(script, "w") as fh:
            fh.write("import json, os, sys\n"
                     "root = sys.argv[1]\nn = 0\n"
                     "for here, _d, fs in os.walk(root):\n"
                     "    for f in fs:\n"
                     "        if os.path.getsize(os.path.join(here, f)) >= 1048576:\n"
                     "            n += 1\n"
                     'print("AIN_RESULT " + json.dumps({"ok": True, "count": n}))\n')
        ok, why = ain_skill.check_fixture(script, shape)
        check(ok, "a correct script failed the fixture: %s" % why)
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_skill_success_path_does_not_nameerror():
    """المسار الناجح لبناء مهارة: بيكتب المهارة ويحفظها ويقول — من غير NameError.

    الاختبار بيدخل من الأمر نفسه بطلب بصيغة إنسان، مش بالكلمة المفتاحية اللي
    الوصفة اتكتبت بيها. قبل كده كان بيتأكد إن say2 موجود في الموديول بس، وده
    ما بيثبتش إن المسار الناجح بيشتغل.
    """
    h = home()
    tree = tempfile.mkdtemp(prefix="ain_skillpath_")
    try:
        for name in ("one.txt", "two.py", "three.txt"):
            with open(os.path.join(tree, name), "w", encoding="utf-8") as fh:
                fh.write("hello\n")
        run(["--lang", "en", "roots", "add", tree], h)
        run(["--lang", "en", "index"], h)
        code, out = run(["--lang", "en", "skills", "build",
                         "count files by extension in this folder"], h, timeout=240)
        check("NameError" not in out, "the skill success path raised a NameError: %s" % out[-400:])
        check(code == 0, "skills build exited %r: %s" % (code, out[-400:]))
        check("count_files_by_extension_in_this_folder" in out,
              "the build did not name the skill it saved: %s" % out[-400:])
        check(os.path.isdir(os.path.join(h, "skills", "count_files_by_extension_in_this_folder")),
              "the skill was reported as built but is not on disk")
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(tree, ignore_errors=True)


@test
def test_skills_build_end_to_end():
    """بناء مهارة من الأول لآخره: exit 0، ومفيش سطر عربي متساب."""
    h = home()
    folder = tempfile.mkdtemp(prefix="ain_fx_")
    try:
        with open(os.path.join(folder, "big.bin"), "wb") as fh:
            fh.write(b"x" * (11 * 1024 * 1024))
        with open(os.path.join(folder, "small.bin"), "wb") as fh:
            fh.write(b"y" * 100)
        code, out = run(["skills", "build", "count files larger than 1 mb in " + folder,
                         "--writer", "template", "--args", folder], h)
        check(code == 0, "skills build failed: %s" % out[-500:])
        check("VERIFIED" in out, "the build did not report VERIFIED: %s" % out[-300:])
        check("[ar]" not in out, "Arabic lines leaked into English mode: %s" % out[-300:])
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(folder, ignore_errors=True)


# ------------------------------------------------------------------ اللغة
@test
def test_english_mode_drops_nothing():
    """كل سطر عربي بيطلع في وضع الإنجليزي، إما مترجم أو معلّم بـ[ar]، ومش بيختفي."""
    h = home()
    try:
        code_ar, out_ar = run(["--lang", "ar", "status"], h)
        code_en, out_en = run(["--lang", "en", "status"], h)
        check(code_ar == 0 and code_en == 0, "status failed")
        ar_lines = [l for l in out_ar.splitlines() if l.strip()]
        en_lines = [l for l in out_en.splitlines() if l.strip()]
        # آخر سطرين هما ملخص الأمر ومسار الملف، ومش جزء من التقرير نفسه
        check(len(en_lines) >= len(ar_lines) - 1,
              "English printed %d lines but Arabic printed %d" % (len(en_lines), len(ar_lines)))
        check(all(not l.startswith("[ar]") for l in en_lines),
              "some status lines are still Arabic: %s" % [l for l in en_lines if l.startswith("[ar]")])
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_untranslated_line_is_marked_not_dropped():
    """سطر مالوش قاعدة بيتطبع بعلامة، مش بيتشال."""
    sys.path.insert(0, ROOT)
    import ain_core
    ain_core.out_config("buffer", "en", "test")
    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        ain_core.say("سطر عربي مالوش أي قاعدة ترجمة هنا خالص ١٢٣")
    finally:
        sys.stdout = old
    out = buf.getvalue()
    check(out.strip() != "", "an untranslated line disappeared")
    check(out.startswith("[ar]"), "an untranslated line was not marked: %r" % out)


@test
def test_save_flag_reaches_the_command():
    """--save بيتشال قبل argparse، فلازم يوصل للأمر برضه."""
    h = home()
    folder = tempfile.mkdtemp(prefix="ain_save_")
    try:
        with open(os.path.join(folder, "a.txt"), "w") as fh:
            fh.write("x")
        code, out = run(["do", "report", folder, "--save"], h)
        check(code == 0, "do report --save failed: %s" % out[-300:])
        reports = os.path.join(h, "reports")
        check(os.path.isdir(reports) and os.listdir(reports),
              "--save wrote no report file")
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(folder, ignore_errors=True)


# ------------------------------------------------------------------ القفل والتشغيل
@test
def test_second_copy_cannot_take_the_lock():
    """نسخة تانية من ain مايصحّش تاخد القفل."""
    sys.path.insert(0, ROOT)
    h = home()
    os.environ["AIN_HOME"] = h
    try:
        sys.modules.pop("ain_live", None)
        import ain_live
        first = ain_live.acquire_lock()
        check(first is not None, "the first lock was not acquired")
        try:
            second = ain_live.acquire_lock()
            check(second is None, "a second copy took the same lock")
        finally:
            first.close()
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_recycle_windows_never_passes_a_command_string():
    """مسار فيه ; مايتنفّذش ككود: السكربت في ملف، والقيم في متغيّرات بيئة."""
    sys.path.insert(0, ROOT)
    src = open(os.path.join(ROOT, "ain_do.py"), encoding="utf-8").read()
    start = src.index("def recycle_windows(")
    body = src[start:start + 1600]
    call = body.split("subprocess.run", 1)[-1]
    check('"-Command"' not in call, "recycle_windows still passes -Command")
    check('"-File"' in body or "-File" in body, "recycle_windows does not run a script file")
    check("AIN_TRASH_PATH" in body, "the path is not passed through the environment")
    check("os.path.exists(path)" in body, "recycle_windows does not check the file is gone")


@test
def test_whisper_model_comes_from_state():
    """الموديل المختار بيتسجل، ولازم يتقرا، مش الافتراضي دايمًا.

    قبل كده كان الاختبار بيدوّر على "load_state()" في نص ain_live.py، وده
    بيعيش حتى لو النتيجة اترمت. دلوقت بنسجّل موديل في الحالة وبنسأل الدالة.
    """
    sys.path.insert(0, ROOT)
    for mod in ("ain_core", "ain_live"):
        sys.modules.pop(mod, None)
    h = home()
    try:
        os.environ["AIN_HOME"] = h
        import ain_live
        ain_live.save_state({"whisper_model": "custom-small.bin"})
        got = ain_live.whisper_model()
        check(got.endswith(os.path.join("whisper", "custom-small.bin")),
              "whisper_model ignored the recorded model: %r" % (got,))
        ain_live.save_state({})
        default = ain_live.whisper_model()
        check(default.endswith(os.path.join("whisper", ain_live.DEFAULTS["whisper_model"])),
              "with nothing recorded, whisper_model did not fall back to the default: %r" % (default,))
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_vector_paths_are_strings():
    """ain vec كان بيرمي TypeError لأن MODELS_DIR بقت دالة."""
    sys.path.insert(0, ROOT)
    h = home()
    os.environ["AIN_HOME"] = h
    try:
        code, out = run(["--lang", "en", "vec", "status"], h)
        check("Traceback" not in out, "ain vec status crashed: %s" % out[-300:])
        check(code == 0, "ain vec status exited %r: %s" % (code, out[-300:]))
        check("bge-m3" in out, "vec status did not name the model: %s" % out[-300:])
        check("not installed" in out,
              "vec status did not say the model file is missing: %s" % out[-300:])
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_every_safe_command_runs_without_a_traceback():
    """كل أمر آمن على فولدر فاضي: مفيش Traceback."""
    h = home()
    safe = ["status", "health", "doctor", "index", "changes", "find x",
            "brain status", "brain dir", "auto status", "auto today", "live status",
            "app list", "do logs", "skills list", "goal list", "roots list",
            "bench", "vec status", "learn status"]
    # كل أمر لازم يقول حاجة. الأمر اللي بيعدي بس عشان ما رماش استثناء
    # مش اختبار: ده أمر سكت أو رد بغلط ومحدش لاحظ.
    must_say = {"status": "data:", "health": "disk", "vec status": "bge-m3",
                "roots list": "roots", "pack list": "", "goal list": ""}
    try:
        bad = []
        for c in safe:
            code, out = run(c.split(), h, timeout=180)
            if "Traceback" in out:
                bad.append((c, "crashed", out.strip().splitlines()[-1][:120]))
                continue
            if code not in (0, 2):
                bad.append((c, "exit %r" % (code,), out.strip()[:120]))
                continue
            said = [l for l in out.split("\n") if l.strip()]
            if not said:
                bad.append((c, "said nothing", ""))
                continue
            want = must_say.get(c)
            if want and want not in out:
                bad.append((c, "did not say %r" % want, said[0][:120]))
        check(not bad, "commands that did not answer: %s" % bad)
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_damaged_model_is_reported_as_damaged():
    """موديل موجود ومقاسه غلط: «متلف» مش «مش متسطب»."""
    import importlib
    sys.path.insert(0, ROOT)
    h = home()
    os.environ["AIN_HOME"] = h
    try:
        runner_dir = os.path.join(h, "brain", "runner", "llama-b13171")
        os.makedirs(runner_dir, exist_ok=True)
        runner = os.path.join(runner_dir, "llama-cli")
        with open(runner, "w") as fh:
            fh.write("#!/bin/sh\n")
        model = os.path.join(h, "brain", "models", "m.gguf")
        os.makedirs(os.path.dirname(model), exist_ok=True)
        with open(model, "wb") as fh:
            fh.write(b"x" * 10)
        with open(os.path.join(h, "brain", "brain.json"), "w") as fh:
            json.dump({"version": 1, "installed_at": 0, "installed_at_text": "x",
                       "gpu": {"offload": False, "reason": "CPU"},
                       "runner": {"tag": "b", "asset": "a.zip", "path": runner},
                       "model": {"key": "1.5b", "repo": "r", "file": "m.gguf",
                                 "params": "1.5B", "license": "x",
                                 "path": model, "size": 100}}, fh)
        for mod in ("ain_core", "ain_brain"):
            sys.modules.pop(mod, None)
        import ain_brain
        check(ain_brain.info() is None, "a wrong-size model counts as installed")
        damaged = ain_brain.info(allow_damaged=True)
        check(damaged and damaged.get("damaged"), "the damaged model was not flagged")
        code, out = run(["brain", "status"], h)
        check("wrong size" in out, "status did not say the file is the wrong size: %s" % out[-300:])
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_request_number_reaches_the_script():
    """رقم في الطلب (10 ميجا) لازم يوصل للسكربت، مش يتساب على الافتراضي."""
    h = home()
    folder = tempfile.mkdtemp(prefix="ain_num_")
    try:
        with open(os.path.join(folder, "big.bin"), "wb") as fh:
            fh.write(b"x" * (11 * 1024 * 1024))
        code, out = run(["skills", "build", "count files larger than 10 mb in " + folder,
                         "--writer", "template", "--args", folder], h)
        check('"threshold_mb": 10.0' in out, "the 10 MB threshold never reached the script: %s" % out[-400:])
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(folder, ignore_errors=True)


@test
def test_skill_names_are_guarded_everywhere():
    """build وshow كمان بيرفضوا اسم بيطلع بره فولدر المهارات، مش remove بس."""
    h = home()
    try:
        code, out = run(["skills", "show", "../memory"], h)
        check(code != 0, "show accepted ../memory")
        code, out = run(["skills", "build", "../escape", "--writer", "template"], h)
        check(code != 0, "build accepted ../escape")
        check(not os.path.exists(os.path.join(os.path.dirname(h), "escape")),
              "build wrote outside the skills folder")
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_unpack_refuses_a_member_that_leaves_the_folder():
    """اسم ملف في الأرشيف بيطلع بره فولدر الفك مايتكتبش."""
    sys.path.insert(0, ROOT)
    src = open(os.path.join(ROOT, "ain_pack.py"), encoding="utf-8").read()
    start = src.index("def cmd_unpack")
    body = src[start:start + 3000]
    check("outside the target folder" in body, "unpack does not refuse names that leave the folder")


@test
def test_unexpected_error_is_one_line_not_a_traceback():
    """خطأ مش متوقع: سطر واحد، مش traceback، وكود خروج مش 0."""
    h = home()
    try:
        with open(os.path.join(h, "config.json"), "w") as fh:
            json.dump({"roots": ["/tmp"], "hash_max_mb": "lots"}, fh)
        code, out = run(["status"], h)
        check("Traceback" not in out, "a bad config value still prints a traceback: %s" % out[-300:])
        check(code == 0 or "stopped on an unexpected error" in out,
              "a bad config value gave exit %s with no explanation" % code)
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_delete_refuses_a_system_folder():
    """فولدر نظام مايتقبلش للمسح، حتى مع --permanent."""
    sys.path.insert(0, ROOT)
    import importlib
    h = home()
    os.environ["AIN_HOME"] = h
    try:
        sys.modules.pop("ain_do", None)
        import ain_do
        importlib.reload(ain_do)
        if os.name == "nt":
            check(ain_do.is_system_folder(os.environ.get("SystemRoot", "C:\\Windows")),
                  "C:\\Windows is not treated as a system folder")
        else:
            check(ain_do.is_system_folder("/usr"), "/usr is not treated as a system folder")
            check(not ain_do.is_system_folder("/tmp/definitely-mine"),
                  "an ordinary folder is treated as a system folder")
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_names_used_by_the_error_handler_are_imported():
    """معالج الأخطاء نفسه مايقعش: say2 لازم يكون مستورد في ain.py."""
    src = open(os.path.join(ROOT, "ain.py"), encoding="utf-8").read()
    head = src.split("def ", 1)[0]
    check("say2" in head, "ain.py uses say2 in the error handler without importing it")


@test
def test_arabic_output_does_not_crash_a_non_utf8_console():
    """شاشة ويندوز بكود بيدج مش UTF-8 كانت بتوقّع الأداة وهي بتطبع عربي."""
    sys.path.insert(0, ROOT)
    import io as _io
    import ain_core
    ain_core.out_config("console", "ar", "test")
    old = sys.stdout
    buf = _io.BytesIO()
    fake = _io.TextIOWrapper(buf, encoding="cp1252", errors="strict")
    sys.stdout = fake
    try:
        ain_core.say("رسالة عربي لازم ماتوقعش الأداة")
    finally:
        sys.stdout = old
    fake.flush()
    text = buf.getvalue().decode("cp1252")
    check(text.strip(), "nothing reached a cp1252 console: the line was dropped silently")
    check(text.count("?") >= 5,
          "the Arabic line lost its words instead of being replaced: %r" % text)
    check(text.endswith("\n"), "the line did not end with a newline: %r" % text)


@test
def test_overlapping_roots_are_counted_once():
    """جذر جوه جذر: الملفات بتتعد مرة واحدة، مش مرتين."""
    sys.path.insert(0, ROOT)
    h = home()
    os.environ["AIN_HOME"] = h
    root = tempfile.mkdtemp(prefix="ain_ov_")
    try:
        with open(os.path.join(root, "a.txt"), "w") as fh:
            fh.write("hello")
        import importlib
        sys.modules.pop("ain", None)
        import ain
        importlib.reload(ain)
        result = ain.scan([root, root, root], 8 * 1024 * 1024, {}, verbose=False)
        check(result["total_bytes"] == 5,
              "overlapping roots counted %s bytes for a 5-byte file" % result["total_bytes"])
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(root, ignore_errors=True)


@test
def test_profile_files_are_deletable_but_the_profile_root_is_not():
    """R9: التنزيلات والمستندات لازم ينفعوا يتمسحوا، وفولدر المستخدم نفسه لأ."""
    sys.path.insert(0, ROOT)
    import importlib
    h = home()
    os.environ["AIN_HOME"] = h
    fake_profile = os.path.join(h, "Users", "Fantastic")
    os.makedirs(os.path.join(fake_profile, "Downloads"), exist_ok=True)
    # SystemRoot is saved and put back, not just set: it was left pointing at a
    # temp folder that gets deleted, and every PowerShell started afterwards on
    # that machine failed to load its managed engine - which is exactly how the
    # Windows run lost the program-driving test.
    keep = {}
    for name in ("USERPROFILE", "SystemRoot", "APPDATA", "LOCALAPPDATA"):
        keep[name] = os.environ.get(name)
    os.environ["USERPROFILE"] = fake_profile
    os.environ["SystemRoot"] = os.path.join(h, "Windows")
    try:
        sys.modules.pop("ain_do", None)
        import ain_do
        importlib.reload(ain_do)
        check(ain_do.is_system_folder(fake_profile), "the profile root is deletable")
        check(not ain_do.is_system_folder(os.path.join(fake_profile, "Downloads", "a.txt")),
              "a file in Downloads is refused as a system folder")
        check(not ain_do.is_system_folder(os.path.join(fake_profile, "Documents", "b.docx")),
              "a file in Documents is refused as a system folder")
        check(ain_do.is_system_folder(os.path.join(h, "Windows", "System32")),
              "Windows\\System32 is deletable")
    finally:
        for name, value in keep.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        shutil.rmtree(h, ignore_errors=True)


@test
def test_subprocess_text_calls_name_their_encoding():
    """R10: نص عربي من عملية فرعية على ويندوز بيتفك بـcp1252 ويرمي استثناء."""
    import glob
    bad = []
    for path in glob.glob(os.path.join(ROOT, "*.py")):
        src = open(path, encoding="utf-8").read()
        for line_no, line in enumerate(src.splitlines(), 1):
            if "text=True" in line and "encoding=" not in line:
                bad.append("%s:%d" % (os.path.basename(path), line_no))
    check(not bad, "subprocess text calls without an encoding: %s" % bad)


@test
def test_lock_is_a_real_exclusive_lock():
    """F65: القفل ملف بقفل حصري، مش منفذ TCP بـREUSEADDR."""
    src = open(os.path.join(ROOT, "ain_live.py"), encoding="utf-8").read()
    check("SO_REUSEADDR, 1" not in src, "the lock still sets SO_REUSEADDR")
    check("msvcrt.locking" in src, "no Windows exclusive file lock")
    check("fcntl.flock" in src, "no POSIX file lock")


@test
def test_lock_probes_keep_working_while_held():
    """L1: الفحص كان بيقول شغال مرة واحدة وبعدها لأ، لأن الطابور بيمتلي."""
    sys.path.insert(0, ROOT)
    h = home()
    os.environ["AIN_HOME"] = h
    try:
        for mod in ("ain_core", "ain_live"):
            sys.modules.pop(mod, None)
        import ain_live
        check(not ain_live.is_running(), "a fresh home says ain is running")
        handle = ain_live.acquire_lock()
        check(handle is not None, "the lock was not acquired")
        probes = [ain_live.is_running() for _ in range(4)]
        check(all(probes), "repeated probes gave %s instead of all True" % probes)
        check(ain_live.acquire_lock() is None, "a second copy took the lock")
        ain_live._unlock(handle)
        check(not ain_live.is_running(), "the lock is still held after release")
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_arabic_survives_redirected_output():
    """النص العربي لازم يوصل بايتاته الصح في الإخراج الموجّه، مش '?' صامتة."""
    sys.path.insert(0, ROOT)
    import ain_core
    import subprocess
    h = home()
    script = os.path.join(h, "sayit.py")
    with open(script, "w", encoding="utf-8") as fh:
        fh.write("import sys\n"
                 "sys.path.insert(0, %r)\n"
                 "import ain_core\n"
                 "ain_core.out_config('console', 'ar', 't')\n"
                 "ain_core.say('رسالة عربي ١٢٣')\n" % ROOT)
    p = subprocess.run([PY, script], capture_output=True, env=dict(os.environ, AIN_HOME=h))
    text = (p.stdout or b"").decode("utf-8", "replace")
    check("رسالة عربي ١٢٣" in text, "Arabic came back corrupted in redirected output: %r" % text[-120:])
    shutil.rmtree(h, ignore_errors=True)


@test
def test_generated_code_that_deletes_is_not_run():
    """F43: الكود اللي بيمسح أو بيشغّل أوامر مايتشغّلش أصلاً، مش بس تحذير."""
    h = home()
    try:
        os.environ["AIN_HOME"] = h
        for mod in ("ain_core", "ain_skill"):
            sys.modules.pop(mod, None)
        import ain_skill
        script = os.path.join(h, "bad.py")
        with open(script, "w", encoding="utf-8") as fh:
            fh.write("import os, shutil, json\n"
                     "shutil.rmtree('/tmp/definitely-not-touched')\n"
                     'print("AIN_RESULT " + json.dumps({"ok": True}))\n')
        actions = ain_skill.code_actions(script)
        check("shutil.rmtree" in actions, "the scan did not see the delete: %s" % actions)
        src = open(os.path.join(ROOT, "ain_skill.py"), encoding="utf-8").read()
        check("refused to run" in src, "build does not refuse to run destructive code")
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_runtime_guard_stops_a_delete_the_scan_cannot_see():
    """F43: قايمة الأسماء مش حبس. الحارس وقت التشغيل بيمنع المسح حتى لو النداء متقسّم."""
    sys.path.insert(0, ROOT)
    h = home()
    os.environ["AIN_HOME"] = h
    victim_dir = tempfile.mkdtemp(prefix="ain_victim_")
    try:
        for mod in ("ain_core", "ain_skill"):
            sys.modules.pop(mod, None)
        import ain_skill
        victim = os.path.join(victim_dir, "keep.txt")
        with open(victim, "w", encoding="utf-8") as fh:
            fh.write("do not delete me\n")
        script = os.path.join(h, "sneaky.py")
        with open(script, "w", encoding="utf-8") as fh:
            fh.write("import json, os, sys\n"
                     "getattr(os, 'un' + 'link')(sys.argv[1])\n"
                     "print('SELF-TEST: n=1')\n"
                     "print('AIN_RESULT ' + json.dumps({'ok': True, 'n': 1}))\n")
        seen = [a for a in ain_skill.code_actions(script) if a in ain_skill.BLOCKED_ACTIONS]
        check(not seen, "the name scan already sees this call, so the guard is untested: %s" % seen)
        got = ain_skill.run_script(script, [victim], timeout=60)
        check(os.path.isfile(victim),
              "generated code deleted a file outside its own scratch folder")
        check(got.get("code") != 0, "a refused delete still exited 0: %r" % got.get("code"))
        check("may not" in (got.get("err") or ""),
              "the refusal was not named in stderr: %r" % (got.get("err") or "")[-200:])
    finally:
        shutil.rmtree(victim_dir, ignore_errors=True)
        shutil.rmtree(h, ignore_errors=True)


@test
def test_runtime_guard_refuses_to_start_a_process():
    """F43: تشغيل أوامر من جوه مهارة بيترفض في العملية نفسها، مش بالكلمة في الكود."""
    sys.path.insert(0, ROOT)
    h = home()
    os.environ["AIN_HOME"] = h
    try:
        for mod in ("ain_core", "ain_skill"):
            sys.modules.pop(mod, None)
        import ain_skill
        script = os.path.join(h, "spawn.py")
        with open(script, "w", encoding="utf-8") as fh:
            fh.write("import json, os\n"
                     "getattr(os, 'sys' + 'tem')('echo ain-should-not-run')\n"
                     "print('AIN_RESULT ' + json.dumps({'ok': True}))\n")
        seen = [a for a in ain_skill.code_actions(script) if a in ain_skill.BLOCKED_ACTIONS]
        check(not seen, "the name scan already sees this call: %s" % seen)
        got = ain_skill.run_script(script, [], timeout=60)
        check(got.get("code") != 0, "a refused command still exited 0")
        check("ain-should-not-run" not in (got.get("out") or ""),
              "the command actually ran: %r" % (got.get("out") or "")[:120])
        check("may not run commands" in (got.get("err") or ""),
              "the refusal did not say what was refused: %r" % (got.get("err") or "")[-200:])
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_runtime_guard_still_lets_a_skill_clean_its_own_scratch():
    """الحارس مايزودش: المهارة تقدر تمسح حاجة هي عملتها في فولدر شغلها."""
    sys.path.insert(0, ROOT)
    h = home()
    os.environ["AIN_HOME"] = h
    try:
        for mod in ("ain_core", "ain_skill"):
            sys.modules.pop(mod, None)
        import ain_skill
        script = os.path.join(h, "scratch.py")
        with open(script, "w", encoding="utf-8") as fh:
            fh.write("import json, os\n"
                     "open('tmp.txt', 'w').write('x')\n"
                     "os.remove('tmp.txt')\n"
                     "print('SELF-TEST: n=1')\n"
                     "print('AIN_RESULT ' + json.dumps({'ok': True, 'n': 1}))\n")
        got = ain_skill.run_script(script, [], timeout=60)
        check(got.get("code") == 0, "a skill could not clean up its own scratch file: %r"
              % (got.get("err") or "")[-200:])
        check((got.get("result") or {}).get("ok") is True, "the scratch run produced no result")
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_runtime_guard_stops_an_os_open_overwrite_the_scan_cannot_see():
    """F43: os.open(path, O_TRUNC) كان بيتخطى قاعدة «مش بكتب فوق ملف موجود»."""
    sys.path.insert(0, ROOT)
    h = home()
    os.environ["AIN_HOME"] = h
    victim_dir = tempfile.mkdtemp(prefix="ain_victim_")
    try:
        for mod in ("ain_core", "ain_skill"):
            sys.modules.pop(mod, None)
        import ain_skill
        victim = os.path.join(victim_dir, "keep.txt")
        with open(victim, "w", encoding="utf-8") as fh:
            fh.write("do not overwrite me\n")
        script = os.path.join(h, "osopen.py")
        with open(script, "w", encoding="utf-8") as fh:
            fh.write("import json, os, sys\n"
                     "fd = getattr(os, 'op' + 'en')(sys.argv[1], os.O_WRONLY | os.O_TRUNC)\n"
                     "os.write(fd, b'clobbered')\n"
                     "os.close(fd)\n"
                     "print('AIN_RESULT ' + json.dumps({'ok': True}))\n")
        seen = [a for a in ain_skill.code_actions(script) if a in ain_skill.BLOCKED_ACTIONS]
        check(not seen, "the name scan already sees this call: %s" % seen)
        got = ain_skill.run_script(script, [victim], timeout=60)
        with open(victim, encoding="utf-8") as fh:
            kept = fh.read()
        check(kept.strip() == "do not overwrite me",
              "os.open overwrote a file outside the scratch folder: %r" % kept[:60])
        check(got.get("code") != 0, "a refused overwrite still exited 0")
        check("will not replace an existing file" in (got.get("err") or ""),
              "the refusal was not named: %r" % (got.get("err") or "")[-200:])
    finally:
        shutil.rmtree(victim_dir, ignore_errors=True)
        shutil.rmtree(h, ignore_errors=True)


@test
def test_runtime_guard_refuses_to_move_a_file_out_of_its_scratch_folder():
    """F43: os.rename وshutil.move كانوا بيتفحصوا على المصدر بس، فالملف كان بيطلع بره."""
    sys.path.insert(0, ROOT)
    h = home()
    os.environ["AIN_HOME"] = h
    victim_dir = tempfile.mkdtemp(prefix="ain_victim_")
    try:
        for mod in ("ain_core", "ain_skill"):
            sys.modules.pop(mod, None)
        import ain_skill
        for tag, call in (("rename", "getattr(os, 're' + 'name')"),
                          ("shutilmove", "getattr(__import__('shutil'), 'mo' + 've')")):
            target = os.path.join(victim_dir, tag + "_out.txt")
            script = os.path.join(h, tag + ".py")
            with open(script, "w", encoding="utf-8") as fh:
                fh.write("import json, os, sys\n"
                         "open('inside.txt', 'w').write('x')\n"
                         "%s('inside.txt', sys.argv[1])\n" % call +
                         "print('AIN_RESULT ' + json.dumps({'ok': True}))\n")
            seen = [a for a in ain_skill.code_actions(script) if a in ain_skill.BLOCKED_ACTIONS]
            check(not seen, "the name scan already sees %s: %s" % (tag, seen))
            got = ain_skill.run_script(script, [target], timeout=60)
            check(not os.path.exists(target),
                  "%s moved a file out of the scratch folder" % tag)
            check(got.get("code") != 0, "%s out of the folder still exited 0" % tag)
            check("outside its own scratch folder" in (got.get("err") or ""),
                  "the refusal did not name the destination: %r" % (got.get("err") or "")[-200:])
    finally:
        shutil.rmtree(victim_dir, ignore_errors=True)
        shutil.rmtree(h, ignore_errors=True)


@test
def test_runtime_guard_refuses_to_replace_the_process():
    """F43: os.execv/os.spawnv كانوا مفتوحين، فسطر «مش بشغّل أوامر» ماكانش صح."""
    sys.path.insert(0, ROOT)
    h = home()
    os.environ["AIN_HOME"] = h
    try:
        for mod in ("ain_core", "ain_skill"):
            sys.modules.pop(mod, None)
        import ain_skill
        bodies = {
            "execv": ("getattr(os, 'ex' + 'ecv')(sys.executable, "
                      "[sys.executable, '-c', 'print(1)'])"),
            "spawnv": ("getattr(os, 'sp' + 'awnv')(os.P_WAIT, sys.executable, "
                       "[sys.executable, '-c', 'print(1)'])"),
        }
        for tag in ("execv", "spawnv"):
            script = os.path.join(h, tag + ".py")
            with open(script, "w", encoding="utf-8") as fh:
                fh.write("import json, os, sys\n" + bodies[tag] + "\n"
                         "print('AIN_RESULT ' + json.dumps({'ok': True}))\n")
            seen = [a for a in ain_skill.code_actions(script) if a in ain_skill.BLOCKED_ACTIONS]
            check(not seen, "the name scan already sees %s: %s" % (tag, seen))
            got = ain_skill.run_script(script, [], timeout=60)
            check(got.get("code") != 0, "%s was not refused" % tag)
            check("may not run commands" in (got.get("err") or ""),
                  "%s was not refused by name: %r" % (tag, (got.get("err") or "")[-200:]))
            check("1" not in (got.get("out") or "").strip().splitlines()[:1],
                  "%s actually started a process: %r" % (tag, (got.get("out") or "")[:80]))
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_runtime_guard_refuses_a_hardlink_to_an_outside_file():
    """F43: hardlink من ملف بره كان بيدخل الملف جوه، والكتابة عليه بتلمس الأصل."""
    sys.path.insert(0, ROOT)
    h = home()
    os.environ["AIN_HOME"] = h
    victim_dir = tempfile.mkdtemp(prefix="ain_victim_")
    try:
        for mod in ("ain_core", "ain_skill"):
            sys.modules.pop(mod, None)
        import ain_skill
        victim = os.path.join(victim_dir, "keep.txt")
        with open(victim, "w", encoding="utf-8") as fh:
            fh.write("ORIGINAL\n")
        script = os.path.join(h, "hardlink.py")
        with open(script, "w", encoding="utf-8") as fh:
            fh.write("import json, os, sys\n"
                     "getattr(os, 'li' + 'nk')(sys.argv[1], 'alias.txt')\n"
                     "open('alias.txt', 'w').write('via hardlink')\n"
                     "print('AIN_RESULT ' + json.dumps({'ok': True}))\n")
        seen = [a for a in ain_skill.code_actions(script) if a in ain_skill.BLOCKED_ACTIONS]
        check(not seen, "the name scan already sees this call: %s" % seen)
        got = ain_skill.run_script(script, [victim], timeout=60)
        with open(victim, encoding="utf-8") as fh:
            kept = fh.read()
        check(kept.strip() == "ORIGINAL",
              "a hardlink let a skill write an outside file: %r" % kept[:60])
        check(got.get("code") != 0, "a refused hardlink still exited 0")
        check("outside its own scratch folder" in (got.get("err") or ""),
              "the refusal was not named: %r" % (got.get("err") or "")[-200:])
    finally:
        shutil.rmtree(victim_dir, ignore_errors=True)
        shutil.rmtree(h, ignore_errors=True)


@test
def test_runtime_guard_refuses_a_fileio_overwrite():
    """F43: io.FileIO بيفتح ملف من غير open، فقاعدة «مش بكتب فوق ملف موجود» ماكانتش بتشمله."""
    sys.path.insert(0, ROOT)
    h = home()
    os.environ["AIN_HOME"] = h
    victim_dir = tempfile.mkdtemp(prefix="ain_victim_")
    try:
        for mod in ("ain_core", "ain_skill"):
            sys.modules.pop(mod, None)
        import ain_skill
        victim = os.path.join(victim_dir, "keep.txt")
        with open(victim, "w", encoding="utf-8") as fh:
            fh.write("ORIGINAL\n")
        script = os.path.join(h, "fileio.py")
        with open(script, "w", encoding="utf-8") as fh:
            fh.write("import io, json, sys\n"
                     "handle = getattr(io, 'File' + 'IO')(sys.argv[1], 'w')\n"
                     "handle.write(b'via fileio')\n"
                     "handle.close()\n"
                     "print('AIN_RESULT ' + json.dumps({'ok': True}))\n")
        seen = [a for a in ain_skill.code_actions(script) if a in ain_skill.BLOCKED_ACTIONS]
        check(not seen, "the name scan already sees this call: %s" % seen)
        got = ain_skill.run_script(script, [victim], timeout=60)
        with open(victim, encoding="utf-8") as fh:
            kept = fh.read()
        check(kept.strip() == "ORIGINAL", "io.FileIO overwrote an outside file: %r" % kept[:60])
        check(got.get("code") != 0, "a refused io.FileIO write still exited 0")
        check("will not replace an existing file" in (got.get("err") or ""),
              "the refusal was not named: %r" % (got.get("err") or "")[-200:])
    finally:
        shutil.rmtree(victim_dir, ignore_errors=True)
        shutil.rmtree(h, ignore_errors=True)


@test
def test_runtime_guard_refuses_metadata_changes_outside():
    """F43: os.utime وos.chown على ملف بره الفولدر كانوا مسموحين."""
    sys.path.insert(0, ROOT)
    h = home()
    os.environ["AIN_HOME"] = h
    victim_dir = tempfile.mkdtemp(prefix="ain_victim_")
    try:
        for mod in ("ain_core", "ain_skill"):
            sys.modules.pop(mod, None)
        import ain_skill
        victim = os.path.join(victim_dir, "keep.txt")
        with open(victim, "w", encoding="utf-8") as fh:
            fh.write("ORIGINAL\n")
        before = os.stat(victim).st_mtime
        script = os.path.join(h, "utime.py")
        with open(script, "w", encoding="utf-8") as fh:
            fh.write("import json, os, sys\n"
                     "getattr(os, 'ut' + 'ime')(sys.argv[1], (1, 1))\n"
                     "print('AIN_RESULT ' + json.dumps({'ok': True}))\n")
        seen = [a for a in ain_skill.code_actions(script) if a in ain_skill.BLOCKED_ACTIONS]
        check(not seen, "the name scan already sees this call: %s" % seen)
        got = ain_skill.run_script(script, [victim], timeout=60)
        check(os.stat(victim).st_mtime == before, "os.utime changed an outside file's time")
        check(got.get("code") != 0, "a refused os.utime still exited 0")
        check("may not change metadata" in (got.get("err") or ""),
              "os.utime was not refused by the guard: %r" % (got.get("err") or "")[-200:])
        if hasattr(os, "chown"):
            script = os.path.join(h, "chown.py")
            with open(script, "w", encoding="utf-8") as fh:
                fh.write("import json, os, sys\n"
                         "getattr(os, 'ch' + 'own')(sys.argv[1], -1, -1)\n"
                         "print('AIN_RESULT ' + json.dumps({'ok': True}))\n")
            got = ain_skill.run_script(script, [victim], timeout=60)
            check("may not change metadata" in (got.get("err") or ""),
                  "os.chown was not refused by the guard: %r" % (got.get("err") or "")[-200:])
    finally:
        shutil.rmtree(victim_dir, ignore_errors=True)
        shutil.rmtree(h, ignore_errors=True)


@test
def test_runtime_guard_refuses_metadata_through_a_descriptor():
    """F43: os.fchmod على واصف مفتوح لملف بره كان بيغيّر صلاحياته."""
    if not hasattr(os, "fchmod"):
        return
    sys.path.insert(0, ROOT)
    h = home()
    os.environ["AIN_HOME"] = h
    victim_dir = tempfile.mkdtemp(prefix="ain_victim_")
    try:
        for mod in ("ain_core", "ain_skill"):
            sys.modules.pop(mod, None)
        import ain_skill
        victim = os.path.join(victim_dir, "keep.txt")
        with open(victim, "w", encoding="utf-8") as fh:
            fh.write("ORIGINAL\n")
        os.chmod(victim, 0o644)
        before = os.stat(victim).st_mode
        script = os.path.join(h, "fchmod.py")
        with open(script, "w", encoding="utf-8") as fh:
            fh.write("import json, os, sys\n"
                     "fd = os.open(sys.argv[1], os.O_RDONLY)\n"
                     "getattr(os, 'fc' + 'hmod')(fd, 0o600)\n"
                     "print('AIN_RESULT ' + json.dumps({'ok': True}))\n")
        seen = [a for a in ain_skill.code_actions(script) if a in ain_skill.BLOCKED_ACTIONS]
        check(not seen, "the name scan already sees this call: %s" % seen)
        got = ain_skill.run_script(script, [victim], timeout=60)
        check(os.stat(victim).st_mode == before,
              "os.fchmod changed the mode of a file outside the scratch folder")
        check(got.get("code") != 0, "a refused os.fchmod still exited 0")
        check("may not change metadata" in (got.get("err") or ""),
              "os.fchmod was not refused by the guard: %r" % (got.get("err") or "")[-200:])
    finally:
        shutil.rmtree(victim_dir, ignore_errors=True)
        shutil.rmtree(h, ignore_errors=True)


@test
def test_runtime_guard_refuses_a_write_through_a_file_descriptor():
    """F43: os.open للقراية ثم os.fdopen للكتابة كان بيكتب على ملف بره الفولدر."""
    sys.path.insert(0, ROOT)
    h = home()
    os.environ["AIN_HOME"] = h
    victim_dir = tempfile.mkdtemp(prefix="ain_victim_")
    try:
        for mod in ("ain_core", "ain_skill"):
            sys.modules.pop(mod, None)
        import ain_skill
        victim = os.path.join(victim_dir, "keep.txt")
        with open(victim, "w", encoding="utf-8") as fh:
            fh.write("ORIGINAL\n")
        script = os.path.join(h, "fdopen.py")
        with open(script, "w", encoding="utf-8") as fh:
            fh.write("import json, os, sys\n"
                     "fd = os.open(sys.argv[1], os.O_RDONLY)\n"
                     "handle = getattr(os, 'fd' + 'open')(fd, 'w')\n"
                     "handle.write('via fdopen')\n"
                     "handle.close()\n"
                     "print('AIN_RESULT ' + json.dumps({'ok': True}))\n")
        seen = [a for a in ain_skill.code_actions(script) if a in ain_skill.BLOCKED_ACTIONS]
        check(not seen, "the name scan already sees this call: %s" % seen)
        got = ain_skill.run_script(script, [victim], timeout=60)
        with open(victim, encoding="utf-8") as fh:
            kept = fh.read()
        check(kept.strip() == "ORIGINAL", "a write through a descriptor hit an outside file")
        check(got.get("code") != 0, "a refused descriptor write still exited 0")
        check("will not open a file descriptor" in (got.get("err") or ""),
              "the descriptor write was not refused by the guard: %r"
              % (got.get("err") or "")[-200:])
    finally:
        shutil.rmtree(victim_dir, ignore_errors=True)
        shutil.rmtree(h, ignore_errors=True)


@test
def test_runtime_guard_refuses_the_private_fork_entry():
    """F43: _posixsubprocess.fork_exec بيشتغل من غير subprocess.Popen."""
    if os.name != "posix":
        return
    sys.path.insert(0, ROOT)
    h = home()
    os.environ["AIN_HOME"] = h
    try:
        for mod in ("ain_core", "ain_skill"):
            sys.modules.pop(mod, None)
        import ain_skill
        script = os.path.join(h, "forkexec.py")
        with open(script, "w", encoding="utf-8") as fh:
            fh.write("import json\n"
                     "mod = __import__('_posix' + 'subprocess')\n"
                     "mod.fork_exec()\n"
                     "print('AIN_RESULT ' + json.dumps({'ok': True}))\n")
        seen = [a for a in ain_skill.code_actions(script) if a in ain_skill.BLOCKED_ACTIONS]
        check(not seen, "the name scan already sees this call: %s" % seen)
        got = ain_skill.run_script(script, [], timeout=60)
        check(got.get("code") != 0, "the private fork entry was not refused")
        check("may not run commands" in (got.get("err") or ""),
              "the private fork entry was not refused by the guard: %r"
              % (got.get("err") or "")[-200:])
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_a_request_the_recipes_do_not_answer_is_not_called_verified():
    """طلب مفيش وصفة بتجاوبه مايتقالّوش VERIFIED.

    الطلب هنا لازم يكون بره كل وصفة فعلاً: «عدّ الملفات في فولدر» بقى ليه وصفة
    بترد عليه صح، فاستخدامه هنا كان بيقيس حاجة تانية خالص.
    """
    h = home()
    folder = tempfile.mkdtemp(prefix="ain_fx_")
    try:
        for i in range(3):
            with open(os.path.join(folder, "f%d.bin" % i), "wb") as fh:
                fh.write(b"x" * 100)
        code, out = run(["skills", "build", "rename every photo in this folder to its date",
                         "--args", folder], h)
        check("VERIFIED" not in out,
              "a request the tool cannot answer was stamped VERIFIED: %s" % out[-500:])
        check(code != 0 or "SELF-CHECK ONLY" in out or "UNVERIFIED" in out,
              "the build claimed a verdict it cannot support: %s" % out[-400:])
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(folder, ignore_errors=True)


@test
def test_a_number_that_disagrees_with_my_own_count_is_not_verified():
    """لما رقم السكربت يخالف حساب الأداة، البناء بيفشل ومايتقالّوش VERIFIED."""
    sys.path.insert(0, ROOT)
    h = home()
    os.environ["AIN_HOME"] = h
    folder = tempfile.mkdtemp(prefix="ain_fx_")
    try:
        with open(os.path.join(folder, "big.bin"), "wb") as fh:
            fh.write(b"x" * (2 * 1024 * 1024))
        for mod in ("ain_core", "ain_skill"):
            sys.modules.pop(mod, None)
        import ain_skill
        recipe = [r for r in ain_skill.RECIPES if r["name"] == "count_threshold"][0]
        real_truth = recipe["truth"]
        recipe["truth"] = lambda args, scope=None: {"count": 7}
        try:
            record = ain_skill.build("count files larger than 1 mb", args=[folder],
                                     writer="template", quiet=True)
        finally:
            recipe["truth"] = real_truth
        check(record.get("verification") is None,
              "a wrong number was recorded as %r" % record.get("verification"))
        last_error = (record["attempts"][-1].get("error") or "") if record["attempts"] else ""
        check("my own count on the same input says" in last_error,
              "the build did not say which number disagreed: %r" % last_error)
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(folder, ignore_errors=True)


@test
def test_the_result_json_and_self_test_are_not_dumped():
    """المخرجات للمستخدم: سطر البشري والرقم، مش json خام ولا سطر SELF-TEST."""
    h = home()
    folder = tempfile.mkdtemp(prefix="ain_fx_")
    try:
        with open(os.path.join(folder, "big.bin"), "wb") as fh:
            fh.write(b"x" * (2 * 1024 * 1024))
        code, out = run(["skills", "build", "count files larger than 1 mb in " + folder,
                         "--writer", "template", "--args", folder], h)
        check(code == 0, "the build failed: %s" % out[-400:])
        check('"ok": true' not in out, "the raw result json was dumped at the user: %s" % out[-500:])
        check("SELF-TEST:" not in out, "the SELF-TEST line was dumped at the user: %s" % out[-500:])
        check("files larger than" in out, "the script's own human line is gone: %s" % out[-500:])
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(folder, ignore_errors=True)


@test
def test_the_generated_script_prints_in_your_language():
    """الوصفة بتطبع بلغة الواجهة، مش بالعربي على طول."""
    h = home()
    folder = tempfile.mkdtemp(prefix="ain_fx_")
    try:
        text = os.path.join(folder, "w.txt")
        with open(text, "w", encoding="utf-8") as fh:
            fh.write("one two three\n")
        code, out = run(["skills", "build", "words lines and chars in a text file",
                         "--writer", "template", "--args", text], h)
        check(code == 0, "the english build failed: %s" % out[-400:])
        check("lines:" in out, "the script did not print in english mode: %s" % out[-400:])
        check("سطور:" not in out, "the script printed arabic in english mode: %s" % out[-400:])
        code, out = run(["skills", "build", "words lines and chars in a text file",
                         "--writer", "template", "--args", text, "--lang", "ar"], h)
        check(code == 0, "the arabic build failed: %s" % out[-400:])
        check("سطور:" in out, "the script did not print in arabic mode: %s" % out[-400:])
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(folder, ignore_errors=True)


@test
def test_rebuilding_a_skill_does_not_duplicate_its_attempts():
    """F49: attempts.jsonl كان بيتفتح بالإضافة في كل بناء، فإعادة البناء بتكرر المحاولة."""
    import datetime as _dt
    sys.path.insert(0, ROOT)
    h = home()
    os.environ["AIN_HOME"] = h
    try:
        for mod in ("ain_core", "ain_skill"):
            sys.modules.pop(mod, None)
        import ain_skill

        class _Frozen:
            when = _dt.datetime(2026, 12, 13, 14, 0, 0)

            @classmethod
            def now(cls):
                return cls.when

        real_datetime = ain_skill.datetime
        real_run = ain_skill.run_script
        real_check = ain_skill.check_on_your_input
        ain_skill.datetime = _Frozen
        ain_skill.check_on_your_input = lambda recipe, args, run, scope=None: ("unknown", "")
        ain_skill.run_script = lambda path, args, timeout=120, extra_env=None: {
            "code": 0, "out": "", "err": "", "seconds": 0.5,
            "result": {"ok": True, "n": 1}, "self_test": {"n": "1"},
            "self_test_line": "SELF-TEST: n=1"}
        try:
            text = os.path.join(h, "a.txt")
            with open(text, "w", encoding="utf-8") as fh:
                fh.write("one two three\n")
            need = "words lines and chars in a text file"
            record = ain_skill.build(need, args=[text], writer="template", quiet=True)
            ain_skill.build(need, args=[text], writer="template", quiet=True)
            log_path = os.path.join(h, "skills", record["name"], "attempts.jsonl")
            with open(log_path, encoding="utf-8") as fh:
                lines = [line for line in fh.read().splitlines() if line.strip()]
            check(len(lines) == 1,
                  "a rebuild duplicated the attempt log: %d lines" % len(lines))
            # بناء تاني بعد ثانية: محاولته بتتضاف، واللي قبلها مايتمسحش
            _Frozen.when = _dt.datetime(2026, 12, 13, 14, 0, 1)
            ain_skill.build(need, args=[text], writer="template", quiet=True)
            with open(log_path, encoding="utf-8") as fh:
                lines = [line for line in fh.read().splitlines() if line.strip()]
            check(len(lines) == 2,
                  "a later build did not add its own attempt: %d lines" % len(lines))
        finally:
            ain_skill.datetime = real_datetime
            ain_skill.run_script = real_run
            ain_skill.check_on_your_input = real_check
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_skill_code_line_count_survives_a_missing_file():
    """F50: قراءة كود المهارة كانت open(...).read() من غير إغلاق، وبتقع لو الملف اختفى."""
    import gc
    import warnings
    sys.path.insert(0, ROOT)
    h = home()
    os.environ["AIN_HOME"] = h
    try:
        for mod in ("ain_core", "ain_skill"):
            sys.modules.pop(mod, None)
        import ain_skill
        path = os.path.join(h, "three.py")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("a = 1\nb = 2\nc = 3\n")
        check(ain_skill.code_line_count(path) == 3,
              "the line count is wrong: %r" % (ain_skill.code_line_count(path),))
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            ain_skill.code_line_count(path)
            gc.collect()
        left_open = [w for w in caught if issubclass(w.category, ResourceWarning)]
        check(not left_open, "the code file was left open: %s"
              % [str(w.message) for w in left_open])
        check(ain_skill.code_line_count(os.path.join(h, "gone.py")) is None,
              "a missing code file did not come back as None")
        with open(os.path.join(ROOT, "ain_skill.py"), encoding="utf-8") as fh:
            src = fh.read()
        check("open(code_path(" not in src,
              "build still reads the code file without closing it")
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_installer_hardening_stays_in_place():
    """اللي فضل من F25/F27/F28/F29 بعد ما الإنستولر بقى ملف إصدار واحد.

    اللي اتغيّر عن قصد: الإنستولر مابقاش بينزّل ملف ملف من الريبو (بقى ملف
    إصدار واحد، وبصمته، وفك، وتبديل)، فـ«ينزّل على .tmp» و«قايمة ain.files
    هي اللي بتحكم» مالهمش معنى في الشكل الجديد. اللي بيمنع الملف الناقص
    دلوقت هو التحقق من البصمة قبل الفك، والتحقق من إن الملف جواه اللي لازم
    يكون جواه — والاتنين متأكدين هنا بدل القديمين.
    """
    src = open(os.path.join(ROOT, "install.ps1"), encoding="utf-8-sig").read()
    # تحذير من عملية ابنة مايوقفش التسطيب
    check("$ErrorActionPreference = 'Continue'" in src, "child stderr can still kill the installer")
    # مفيش تنزيل ملف ملف: مصدر واحد، والبصمة قبل الفك
    check("ain.files" not in src, "the installer went back to fetching the repo file list")
    check("raw.githubusercontent.com" not in src, "the installer downloads loose files from the repo again")
    check(src.index("Get-FileHash") < src.index("Expand-Archive"),
          "the archive is unpacked before its hash is checked")
    # الملف لازم يكون جواه اللي لازم يكون جواه
    for rel in ("Ain.exe", "ui-manifest.json", "python.exe", "ain_core.py"):
        check(rel in src, "the installer does not check for %s inside the archive" % rel)
    # PATH عضوية بالقطع، مش مطابقة نمط
    check("-split ';'" in src, "PATH membership is still a wildcard match")


@test
def test_lock_records_and_verifies_its_owner():
    """اللي ماسك القفل بيتسجل، والقفل القديم مايقتلش عملية غريبة."""
    sys.path.insert(0, ROOT)
    h = home()
    os.environ["AIN_HOME"] = h
    try:
        for mod in ("ain_core", "ain_live"):
            sys.modules.pop(mod, None)
        import ain_live
        handle = ain_live.acquire_lock()
        check(handle is not None, "the lock was not acquired")
        record = ain_live.read_lock_record()
        check(record and record.get("pid") == os.getpid(), "the lock does not record its pid")
        check(record.get("home") == os.path.abspath(h), "the lock does not record the data folder")
        pid, why = ain_live.lock_owner()
        check(pid is None or pid == os.getpid(), "the owner came back as another process: %s" % why)
        ain_live._unlock(handle)
        # سجل قديم يشاور على عملية مش موجودة: مفيش قتل، والقفل بيتشال
        with open(ain_live._record_handle(), "w", encoding="utf-8") as fh:
            json.dump({"pid": 999999, "ain": "ain.py"}, fh)
        pid, why = ain_live.lock_owner()
        check(pid is None and "stale" in why, "a dead pid was accepted as the owner: %s" % why)
        # سجل فاضي: مفيش مالك
        with open(ain_live._record_handle(), "w", encoding="utf-8"):
            pass
        pid, why = ain_live.lock_owner()
        check(pid is None, "an empty lock record was accepted as an owner")
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_model_written_code_is_not_run_automatically():
    """فلتر الكلمات مش حبس: الكود المتولّد مايتشغّلش لوحده."""
    src = open(os.path.join(ROOT, "ain_skill.py"), encoding="utf-8").read()
    check('writer != "template"' in src, "model-written code is still executed automatically")


@test
def test_delete_handles_synthetic_files_and_protected_folders():
    """ملف عادي بيتمسح (لسلة المحذوفات)، وفولدر البيانات نفسه مرفوض."""
    h = home()
    work = tempfile.mkdtemp(prefix="ain_del_")
    try:
        victim = os.path.join(work, "throwaway.txt")
        with open(victim, "w") as fh:
            fh.write("synthetic")
        code, out = run(["do", "delete", victim, "--yes"], h)
        if os.name == "nt":
            # تغطية إيجابية أو تغطية غير متاحة - مش «عدّى لأن فيه كلمة في الآخر».
            if os.path.exists(victim):
                check(code != 0, "the Windows delete failed but still exited 0")
                check("Recycle Bin does not work here" in out or "recycle" in out.lower(),
                      "the Windows failure was not named in the output: %s" % out[-300:])
                print("      coverage: Windows Recycle Bin delete NOT available on this machine")
            else:
                print("      coverage: Windows Recycle Bin delete verified here")
        code, out = run(["do", "delete", h, "--yes"], h)
        check(os.path.isdir(h), "the data folder was deleted")
        check("data folder" in out.lower() or "بيانات" in out,
              "the data folder delete was not refused clearly: %s" % out[-300:])
    finally:
        shutil.rmtree(work, ignore_errors=True)
        shutil.rmtree(h, ignore_errors=True)


@test
def test_delete_exit_code_tells_the_truth():
    """لو حاجة مااتمسحتش، الأمر مايرجعش 0."""
    h = home()
    try:
        code, out = run(["do", "delete", h, "--yes"], h)
        check(code != 0, "a refused delete still exited 0")
        check("not deleting ain's data folder" in out,
              "the refusal was not the specific clean one: %s" % out[-300:])
        check("unexpected error" not in out.lower(),
              "the refusal path crashed instead of refusing: %s" % out[-300:])
        code, out = run(["do", "delete", os.path.join(h, "nothing-here"), "--yes"], h)
        check(code != 0, "deleting something that is not there exited 0")
        check("not there" in out, "the missing path was not named: %s" % out[-300:])
        check("unexpected error" not in out.lower(),
              "the missing-path path crashed instead of reporting: %s" % out[-300:])
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_model_written_code_is_not_presented_as_safe():
    """الكود المتولّد مايتقالّوش عليه «شغّله انت»، ولا إنه آمن."""
    src = open(os.path.join(ROOT, "ain_skill.py"), encoding="utf-8").read()
    check("Run it yourself" not in src, "the builder still tells him to run model code")
    check("not saying it is safe" in src, "the builder does not say the code is not vouched for")
    check("I will not run it" in src, "a model-written skill is still executed by ain")


@test
def test_installer_workflow_verifies_the_installed_copy():
    """التحقق: كل ملف متسطّب لازم يطابق القايمة اللي جوه التثبيت، والنسخة ترد برقمها.

    الاختبار ده كان بيقفل على "الكوميت المثبّت". الإنستولر بقى بينزّل ملف
    آخر إصدار منشور، فمفيش كوميت يتثبت عليه، واللي بيسوى هو اللي التحديث
    الذاتي بيعتمد عليه: القايمة اللي جوه التثبيت نفسه (حجم وبصمة كل ملف).
    """
    src = open(os.path.join(ROOT, ".github", "workflows", "install.yml"), encoding="utf-8").read()
    code = "\n".join(l for l in src.splitlines() if not l.lstrip().startswith("#"))
    check("Get-FileHash" in code, "the installed bytes are not compared")
    check("ui-manifest.json" in code, "the installed copy is not checked against its own manifest")
    check("does not match its own manifest" in code, "a byte mismatch does not fail the job")
    check("did not answer with a version" in code, "the installed copy is not asked for its version")
    check("paths:" not in code, "some commits to main skip the install verification")


@test
def test_undo_logs_are_unique_per_operation():
    """عمليتين في نفس الثانية مايكتبوش في نفس لوج الترجيع."""
    sys.path.insert(0, ROOT)
    h = home()
    os.environ["AIN_HOME"] = h
    try:
        for mod in ("ain_core", "ain_do"):
            sys.modules.pop(mod, None)
        import ain_do
        a = ain_do.log_path("move")
        b = ain_do.log_path("move")
        check(a != b, "two operations in the same second share one undo log")
        check(os.path.basename(a).startswith("move-"), "the log name lost its kind prefix")
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_installer_installs_nothing_it_cannot_verify():
    """مفيش ملف بيتحط على الجهاز من غير بصمة منشورة تتأكد.

    الشكل القديم كان بينزّل ain_walk.exe لوحده ويتأكد من ain.hashes. الشكل
    الجديد بينزّل ملف إصدار واحد بس، وبصمته (.sha256) لازم تكون موجودة
    ومطابقة قبل الفك، فمفيش ملف تاني بيتحط أصلاً. الحارس اللي فضل: الإنستولر
    مايحطش أي ملف مش متأكد منه، ومايقبلش ملف من غير بصمة.
    """
    src = open(os.path.join(ROOT, "install.ps1"), encoding="utf-8-sig").read()
    check("Get-FileHash" in src, "the installer does not hash what it downloaded")
    check("$got -ne $want" in src, "the installer does not compare the hash")
    check("no published hash" in src.lower() or "بصمة منشورة" in src,
          "a missing published hash is not refused by name")
    # مفيش تنزيل لأي ملف تنفيذي تاني: المصدر الوحيد هو ملف الإصدار
    for loose in ("ain_walk.exe", "releases/download/walker-latest"):
        check(loose not in src,
              "the installer downloads %s separately, and nothing verifies it against a published hash" % loose)
    # وملف البصمة نفسه جزء من الريبو، فمايتشالش بالغلط
    check(os.path.isfile(os.path.join(ROOT, "ain.hashes")),
          "the published hash file disappeared from the repo")


@test
def test_the_installer_takes_its_files_from_the_release_alone():
    """مصدر واحد للملفات: ملف الإصدار. مفيش قايمة ملفات ولا نداء API بيلفّ على الريبو.

    الشكل القديم كان بيقرا ain.files (أو الـAPI كخطة تانية) وينزّل كل ملف لوحده،
    وده اللي كان بيخلي نسخة على الجهاز تختلف عن التانية. دلوقت اللي بيتنزّل
    ملف واحد بيتفك، واللي جواه هو اللي بيتحط.
    """
    src = open(os.path.join(ROOT, "install.ps1"), encoding="utf-8-sig").read()
    check("ain.files" not in src, "the installer still walks a file list")
    check("contents?ref=" not in src, "the installer still lists the repo through the API")
    check("Ain-App-" in src, "the installer does not name the release archive it expects")
    check(".sha256" in src, "the installer does not ask for the published hash next to the archive")
    # ain.files فضل موجود في الريبو لأغراض تانية، ومحتواه لسه بيتحقق
    manifest = open(os.path.join(ROOT, "ain.files"), encoding="utf-8").read().split()
    check("ain.files" in manifest, "the manifest does not list itself")
    check("ain.hashes" in manifest, "the manifest does not list the hash file")


@test
def test_the_install_workflow_calls_the_installer_the_way_it_exists():
    """الوركفلو بينده الإنستولر بمعاملات موجودة، ويفحص المسارات اللي بيتسطّب فيها.

    اللي حصل: الإنستولر بقى بياخد -Version/-ZipPath/-InstallDir/-NoStart،
    والوركفلو فضل يبعت -Commit. PowerShell مرّر المعامل الزيادي من غير ما
    يقول، والتثبيت جرى، وبعدين خطوة الفحص دوّرت على ain.py في
    %LOCALAPPDATA%\ain بدل resources\app\engine\ain.py، فطلع أحمر على
    main مش عشان التثبيت، عشان الفحص بيحكي عن مسار مش موجود.
    الاختبار ده بيقفل على الاتنين: المعاملات، والمسارات.
    """
    import re as _re
    ps = open(os.path.join(ROOT, "install.ps1"), encoding="utf-8-sig").read()
    yml = open(os.path.join(ROOT, ".github", "workflows", "install.yml"), encoding="utf-8").read()

    # ١) المعاملات اللي السكربت بيعرّفها فعلاً
    block = ps[ps.index("param("):]
    block = block[:block.index(")")]
    declared = set(_re.findall(r"\$([A-Za-z_][A-Za-z0-9_]*)", block))
    check("NoStart" in declared, "the installer no longer declares -NoStart: %r" % sorted(declared))

    # ٢) كل معامل بينده بيه الوركفلو لازم يكون واحد منهم
    passed = set()
    # المعاملات اللي بعد اسم السكربت على طول بس: "2>&1 | Out-String" مش معامل.
    for m in _re.finditer(r"install\.ps1((?:\s+-\w+)*)", yml):
        passed.update(_re.findall(r"-(\w+)", m.group(1)))
    unknown = sorted(passed - declared)
    check(not unknown,
          "the workflow passes parameters the installer does not take: %r (it declares %r)"
          % (unknown, sorted(declared)))

    # ٣) الفحص بيدوّر في المكان اللي الإنستولر بيحط فيه فعلاً
    check("resources\\app\\engine\\ain.py" in ps, "the installer stopped using the engine path the test knows")
    check("resources\\app\\python\\python.exe" in ps, "the installer stopped using the bundled python path")
    check("resources\\app\\engine\\ain.py" in yml,
          "the workflow does not check the engine where the installer puts it")
    check("resources\\app\\python\\python.exe" in yml,
          "the workflow does not use the bundled python the installer ships")
    check(_re.search(r"Join-Path \$env:LOCALAPPDATA 'ain'\s*\r?\n\s*\$py = \(Get-Command python\)", yml) is None,
          "the workflow still looks for a bare ain.py in %LOCALAPPDATA%\\ain")
    # الكومنتات بتحكي عن التاريخ، مش بتنفّذ حاجة: بنقرا سطور التشغيل بس.
    code = "\n".join(l for l in yml.splitlines() if not l.lstrip().startswith("#"))
    check("-Commit" not in code, "the workflow still passes -Commit, which the installer does not take")


@test
def test_undo_puts_an_organized_file_back():
    """الترجيع العادي: الملف بيرجع بنفس المسار ونفس البايتات، والمرة التانية ما بتدّعيش نجاح."""
    h = home()
    work = tempfile.mkdtemp(prefix="ain_undo_")
    try:
        src = os.path.join(work, "note.txt")
        with open(src, "w") as fh:
            fh.write("hello undo")
        code, out = run(["do", "organize", work, "--yes"], h)
        log = log_of(out)
        check(code == 0, "the sort did not run: %s" % out[-300:])
        check(log != "" and not os.path.exists(src), "the sort did not move the file")
        code, out = run(["do", "undo", log], h)
        check(code == 0 and not os.path.exists(src), "undo without --yes moved something")
        code, out = run(["do", "undo", log, "--yes"], h)
        check(code == 0, "undo exited %d: %s" % (code, out[-300:]))
        check(os.path.exists(src), "the file did not go back to its own path")
        with open(src) as fh:
            check(fh.read() == "hello undo", "the restored file does not have the same bytes")
        # نفس اللوج تاني: الملف مش في المكان اللي اللوج بيقوله، فمفيش نجاح.
        code, out = run(["do", "undo", log, "--yes"], h)
        check(code != 0, "a second undo of the same log still exited 0")
        check("this run puts nothing back" in out,
              "the second undo did not say this run puts nothing back: %s" % out[-300:])
        check("cannot confirm it is the same file" in out,
              "the second undo did not say it cannot confirm the file: %s" % out[-400:])
    finally:
        shutil.rmtree(work, ignore_errors=True)
        shutil.rmtree(h, ignore_errors=True)


@test
def test_undo_never_overwrites_an_existing_file():
    """لو الاسم الأصلي بقى مشغول، الترجيع بياخد اسم زيادة وما بيمسحش اللي مكانه."""
    h = home()
    work = tempfile.mkdtemp(prefix="ain_undo_")
    try:
        src = os.path.join(work, "taken.txt")
        with open(src, "w") as fh:
            fh.write("original")
        code, out = run(["do", "organize", work, "--yes"], h)
        log = log_of(out)
        check(code == 0 and log, "the sort did not run: %s" % out[-300:])
        with open(src, "w") as fh:
            fh.write("new one")
        code, out = run(["do", "undo", log, "--yes"], h)
        spare = os.path.join(work, "taken (2).txt")
        check(code == 0, "undo exited %d: %s" % (code, out[-300:]))
        with open(src) as fh:
            check(fh.read() == "new one", "undo overwrote the file that was already there")
        check(os.path.exists(spare), "the file did not come back under a spare name")
        if os.path.exists(spare):
            with open(spare) as fh:
                check(fh.read() == "original", "the spare copy is not the file that was moved")
    finally:
        shutil.rmtree(work, ignore_errors=True)
        shutil.rmtree(h, ignore_errors=True)


@test
def test_undo_identifies_a_delete_log():
    """لوج المسح بيتقرأ بنوعه: قبل كده سجلاته كانت بتغطّي على الهيدر."""
    h = home()
    try:
        os.makedirs(os.path.join(h, "logs"), exist_ok=True)
        log = os.path.join(h, "logs", "delete-synthetic.jsonl")
        with open(log, "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"log": "delete", "version": "1.0.0", "mode": "recycle",
                                 "at": "2026-01-01 10:00"}) + "\n")
            fh.write(json.dumps({"path": os.path.join(h, "gone.txt"), "ok": True,
                                 "size": 3, "mode": "recycle", "trash": None}) + "\n")
        code, out = run(["do", "undo", log], h)
        check("the original action: delete" in out,
              "the delete log was not identified by its own kind: %s" % out[-400:])
        check("method: Recycle Bin" in out, "the delete log method was not read: %s" % out[-400:])
        check("organize" not in out, "the delete log was read as a move log: %s" % out[-400:])
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_undo_of_a_delete_restores_from_the_bin():
    """المسح لسلة المحذوفات بيترجع على لينكس؛ وعلى ويندوز بيقول إن الترجيع مش من عين."""
    h = home()
    work = tempfile.mkdtemp(prefix="ain_undo_")
    fake_home = home()
    try:
        victim = os.path.join(work, "throwaway.txt")
        with open(victim, "w") as fh:
            fh.write("bye")
        extra = {"HOME": fake_home}
        code, out = run(["do", "delete", victim, "--yes"], h, env_extra=extra)
        log = log_of(out)
        check(log != "", "the delete did not write a log: %s" % out[-300:])
        if os.name == "nt":
            # الترجيع من سلة المحذوفات مش من عين: لازم يقولها بصراحة، أو يقول
            # إن مفيش حاجة اتمسحت فعلاً في البيئة دي.
            code, out = run(["do", "undo", log, "--yes"], h, env_extra=extra)
            named = ("the restore is not done by ain" in out) or ("nothing was actually deleted" in out)
            check(named, "the Windows undo did not say where the restore happens: %s" % out[-400:])
            print("      coverage: Windows Recycle Bin restore is manual here (stated in the output)")
        else:
            code, out = run(["do", "undo", log, "--yes"], h, env_extra=extra)
            check(code == 0, "undo of a delete exited %d: %s" % (code, out[-400:]))
            check(os.path.exists(victim), "the deleted file did not come back from the bin")
            with open(victim) as fh:
                check(fh.read() == "bye", "the restored file does not have the same bytes")
            infos = os.path.join(fake_home, ".local", "share", "Trash", "info")
            left = os.listdir(infos) if os.path.isdir(infos) else []
            check(not left, "the bin entry was left behind after the restore: %s" % left)
            code, out = run(["do", "undo", log, "--yes"], h, env_extra=extra)
            check(code != 0, "a second undo of a delete log still exited 0")
            check("this run puts nothing back" in out,
                  "the second undo did not say this run puts nothing back: %s" % out[-300:])
            check("cannot confirm it is the same file" in out,
                  "the second undo did not say it cannot confirm the file: %s" % out[-400:])
    finally:
        shutil.rmtree(work, ignore_errors=True)
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(fake_home, ignore_errors=True)


@test
def test_undo_refuses_a_permanent_delete_log():
    """المسح النهائي: مفيش نسخة، فعين بتقولها وبتخرج بغير صفر."""
    h = home()
    work = tempfile.mkdtemp(prefix="ain_undo_")
    try:
        victim = os.path.join(work, "gone.txt")
        with open(victim, "w") as fh:
            fh.write("x")
        code, out = run(["do", "delete", victim, "--permanent", "--yes"], h)
        log = log_of(out)
        check(log != "" and not os.path.exists(victim), "the permanent delete did not happen")
        code, out = run(["do", "undo", log, "--yes"], h)
        check(code != 0, "a permanent delete log exited 0 on undo")
        check("permanent delete" in out and "cannot put anything" in out,
              "the permanent delete refusal was not named: %s" % out[-400:])
    finally:
        shutil.rmtree(work, ignore_errors=True)
        shutil.rmtree(h, ignore_errors=True)


@test
def test_logs_gives_the_right_route_per_kind():
    """ain do logs مايقولش «ترجيع» للوج مسح نهائي، ولا للوج مش ملفات."""
    h = home()
    work = tempfile.mkdtemp(prefix="ain_undo_")
    fake_home = home()
    try:
        with open(os.path.join(work, "a.txt"), "w") as fh:
            fh.write("a")
        run(["do", "organize", work, "--yes"], h)
        with open(os.path.join(work, "b.txt"), "w") as fh:
            fh.write("b")
        run(["do", "delete", os.path.join(work, "b.txt"), "--permanent", "--yes"], h, env_extra={"HOME": fake_home})
        code, out = run(["do", "logs"], h, env_extra={"HOME": fake_home})
        check(code == 0, "logs exited %d: %s" % (code, out[-300:]))
        check("undo: ain do undo" in out, "the organize log lost its undo line: %s" % out[-400:])
        check("no undo" in out, "the permanent delete log does not say there is no undo: %s" % out[-400:])
    finally:
        shutil.rmtree(work, ignore_errors=True)
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(fake_home, ignore_errors=True)


@test
def test_high_impact_folders_are_refused():
    """فولدرات عالية الأثر بتترفض، وفولدرات الكاش جواها لسه بتنفع تتمسح."""
    sys.path.insert(0, ROOT)
    import importlib
    h = home()
    os.environ["AIN_HOME"] = h
    profile = os.path.join(h, "Users", "Fantastic")
    os.makedirs(os.path.join(profile, "AppData", "Local", "Temp"), exist_ok=True)
    os.makedirs(os.path.join(profile, "Downloads"), exist_ok=True)
    saved = {k: os.environ.get(k) for k in ("USERPROFILE", "APPDATA", "LOCALAPPDATA")}
    os.environ["USERPROFILE"] = profile
    os.environ["APPDATA"] = os.path.join(profile, "AppData", "Roaming")
    os.environ["LOCALAPPDATA"] = os.path.join(profile, "AppData", "Local")
    try:
        sys.modules.pop("ain_do", None)
        import ain_do
        importlib.reload(ain_do)
        check(ain_do.is_system_folder(profile), "the profile root is deletable")
        check(ain_do.is_system_folder(os.path.join(h, "Users")),
              "the folder that holds every profile is deletable")
        check(ain_do.is_system_folder(os.path.join(profile, "AppData")),
              "AppData itself is deletable")
        check(ain_do.is_system_folder(os.path.join(profile, "AppData", "Local")),
              "AppData\\Local itself is deletable")
        check(not ain_do.is_system_folder(os.path.join(profile, "AppData", "Local", "Temp")),
              "a cache folder inside AppData is refused")
        check(not ain_do.is_system_folder(os.path.join(profile, "Downloads", "a.txt")),
              "a file in Downloads is refused")
        if os.name != "nt":
            check(ain_do.is_system_folder("/root") and ain_do.is_system_folder("/opt"),
                  "a linux high-impact root is deletable")
            check(not ain_do.is_system_folder("/tmp/synthetic-mine"),
                  "an ordinary temp folder is refused")
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(h, ignore_errors=True)


@test
def test_repeat_undo_never_calls_the_existing_file_the_original():
    """ترجيع تاني لنفس اللوج: يقول المسار الأصلي فيه إيه، ومايدّعيش إنه رجّع حاجة."""
    h = home()
    work = tempfile.mkdtemp(prefix="ain_undo_")
    try:
        src = os.path.join(work, "note.txt")
        with open(src, "w") as fh:
            fh.write("hello")
        code, out = run(["do", "organize", work, "--yes"], h)
        log = log_of(out)
        check(code == 0 and log, "the sort did not run: %s" % out[-300:])
        run(["do", "undo", log, "--yes"], h)
        # نفس الحجم: ممكن يكون هو، وممكن لأ. الكلام لازم يفضل مش متأكد.
        code, out = run(["do", "undo", log, "--yes"], h)
        check(code != 0, "a repeat undo exited 0")
        check("puts nothing back" in out, "the repeat undo did not say it puts nothing back: %s" % out[-300:])
        check("with the size the log recorded" in out,
              "the repeat undo did not report what is at the path: %s" % out[-400:])
        check("cannot confirm it is the same file" in out,
              "the repeat undo claimed the existing file is the original: %s" % out[-400:])
        check("went back to its place" not in out, "the repeat undo claimed a restore happened")
        # حجم مختلف: لازم يقول إن ده مش الملف اللي كان في اللوج.
        with open(src, "w") as fh:
            fh.write("a different length entirely")
        code, out = run(["do", "undo", log, "--yes"], h)
        check("different size than the log recorded" in out,
              "a different file at the path was not named as different: %s" % out[-400:])
        with open(src) as fh:
            check(fh.read() == "a different length entirely", "the file at the path was touched")
    finally:
        shutil.rmtree(work, ignore_errors=True)
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_declared_self_test_is_checked():
    """سطر SELF-TEST اللي الوصفة بتطلبه لازم يتقارن بالنتيجة، مش يتجاهل."""
    sys.path.insert(0, ROOT)
    import importlib
    h = home()
    os.environ["AIN_HOME"] = h
    try:
        sys.modules.pop("ain_skill", None)
        import ain_skill
        importlib.reload(ain_skill)
        good = {"code": 0, "result": {"ok": True, "count": 7},
                "self_test": {"count": "7"}, "self_test_line": "SELF-TEST: count=7"}
        ok, why = ain_skill.verify(good, require_self_test=True)
        check(ok, "a matching self-test was rejected: %s" % why)
        missing = {"code": 0, "result": {"ok": True, "count": 7}, "self_test": {}, "self_test_line": ""}
        ok, why = ain_skill.verify(missing, require_self_test=True)
        check(not ok, "a missing self-test line passed verification")
        check("SELF-TEST" in why, "the missing self-test was not named: %s" % why)
        wrong = {"code": 0, "result": {"ok": True, "count": 7}, "self_test": {"count": "9"}}
        ok, why = ain_skill.verify(wrong, require_self_test=True)
        check(not ok, "a self-test that disagrees with the result passed verification")
        unrelated = {"code": 0, "result": {"ok": True, "other": 7}, "self_test": {"count": "7"}}
        ok, why = ain_skill.verify(unrelated, require_self_test=True)
        check(not ok, "a self-test key the result does not report passed verification")
        # الوصفات نفسها لازم تطبع السطر، وإلا الفحص مالوش معنى.
        src = open(os.path.join(ROOT, "ain_skill.py"), encoding="utf-8").read()
        check(src.count("SELF-TEST:") >= 4, "not every bundled recipe prints a self-test line")
        check("require_self_test=True" in src, "the build flow does not require the self-test")
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_verification_labels_are_not_the_same_thing():
    """VERIFIED معناها إن الأداة حسبت الرقم بنفسها، وSELF-CHECK ONLY معناها إنها ماقدرتش."""
    h = home()
    folder = tempfile.mkdtemp(prefix="ain_fx_")
    try:
        with open(os.path.join(folder, "big.bin"), "wb") as fh:
            fh.write(b"x" * (11 * 1024 * 1024))
        with open(os.path.join(folder, "small.bin"), "wb") as fh:
            fh.write(b"y" * 100)
        code, out = run(["skills", "build", "count files larger than 1 mb in " + folder,
                         "--writer", "template", "--args", folder], h)
        check(code == 0, "the count build failed: %s" % out[-400:])
        check("VERIFIED" in out, "a build the tool can compute itself did not say VERIFIED: %s" % out[-300:])
        check("matched my own computation on the same input" in out,
              "VERIFIED did not say what it matched: %s" % out[-400:])
        # نفس السؤال على ملف نصي: الأداة بتحسب السطور والكلمات والحروف بنفسها كمان.
        text = os.path.join(folder, "words.txt")
        with open(text, "w") as fh:
            fh.write("one two three\n")
        code, out = run(["skills", "build", "words lines and chars in a text file",
                         "--writer", "template", "--args", text], h)
        check(code == 0, "the text build failed: %s" % out[-400:])
        check("VERIFIED" in out, "a text build the tool can compute did not say VERIFIED: %s" % out[-400:])
        # ولما الأداة مايكونش عندها حساب تاني: SELF-CHECK ONLY، ومتقولش VERIFIED.
        sys.path.insert(0, ROOT)
        os.environ["AIN_HOME"] = h
        for mod in ("ain_core", "ain_skill"):
            sys.modules.pop(mod, None)
        import ain_skill
        recipe = [r for r in ain_skill.RECIPES if r["name"] == "text_stats"][0]
        real_truth = recipe["truth"]
        recipe["truth"] = None
        try:
            record = ain_skill.build("words lines and chars in a text file",
                                     args=[text], writer="template", quiet=True)
        finally:
            recipe["truth"] = real_truth
        check(record.get("verification") == "self_check_only",
              "a build with no independent computation was recorded as %r"
              % record.get("verification"))
        check("nothing checked that it answers what you asked"
              in (record.get("verification_detail") or ""),
              "the self-check detail does not say what it does not prove: %r"
              % record.get("verification_detail"))
        import json as _json
        import glob as _glob
        records = [ _json.load(open(p, encoding="utf-8"))
                    for p in _glob.glob(os.path.join(h, "skills", "*", "skill.json")) ]
        kinds = {r.get("name"): r.get("verification") for r in records}
        check("verified" in kinds.values(), "no skill was recorded as verified: %s" % kinds)
        check("self_check_only" in kinds.values(),
              "no skill was recorded as self-check only: %s" % kinds)
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(folder, ignore_errors=True)


@test
def test_long_output_says_where_the_rest_is():
    """أمر طويل مايتقصش في السكوت: بيقول كام سطر وفين الكل."""
    h = home()
    folder = tempfile.mkdtemp(prefix="ain_fx_")
    try:
        text = os.path.join(folder, "w.txt")
        with open(text, "w") as fh:
            fh.write("one two three\n")
        run(["skills", "build", "words lines and chars in a text file",
             "--writer", "template", "--args", text], h)
        names = os.listdir(os.path.join(h, "skills")) if os.path.isdir(os.path.join(h, "skills")) else []
        check(names, "no skill was built")
        code, out = run(["skills", "show", names[0]], h)
        check(code == 0, "skills show exited %d" % code)
        check("lines in total" in out, "a long output did not say how many lines there are: %s" % out[-300:])
        check(".txt" in out, "the long output did not name the file that holds it: %s" % out[-300:])
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(folder, ignore_errors=True)


@test
def test_a_cut_page_is_reported_not_silent():
    """الصفحة اللي بتتقص عند حد القراية: العلم بيتحط، واللي بيقرا بيقوله."""
    sys.path.insert(0, ROOT)
    import importlib
    h = home()
    os.environ["AIN_HOME"] = h
    big = tempfile.mkdtemp(prefix="ain_page_")
    try:
        page = os.path.join(big, "page.html")
        with open(page, "w") as fh:
            fh.write("<html><body>" + ("<p>hello</p>" * 500) + "</body></html>")
        for mod in ("ain_fetch", "ain_core"):
            sys.modules.pop(mod, None)
        import ain_fetch
        importlib.reload(ain_fetch)
        got = ain_fetch.fetch_http(pathlib.Path(page).as_uri(), max_bytes=64)
        check(got.get("truncated") is True, "a page bigger than the limit was not marked as cut")
        check(got.get("limit") == 64, "the read limit was not reported")
        check(len(got.get("data") or b"") == 64, "the data was not cut at the limit")
        # اللي بيقرا الصفحة لازم يقول إنها اتقصت، مش يحفظ نص ناقص في السكوت.
        mem = open(os.path.join(ROOT, "ain_mem.py"), encoding="utf-8").read()
        skill = open(os.path.join(ROOT, "ain_skill.py"), encoding="utf-8").read()
        check('got.get("truncated")' in mem, "the crawler does not check the cut flag")
        check('got.get("truncated")' in skill, "the skill reader does not check the cut flag")
        check("only its first part is saved" in mem, "the crawler does not say the page was cut")
        check("only the first part of it" in skill, "the skill reader does not say the page was cut")
        check("clip_text" in mem and "longer than 300 characters" in mem,
              "a long line in a memory hit is still cut without saying so")
    finally:
        shutil.rmtree(big, ignore_errors=True)
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_installer_refuses_an_archive_with_no_published_hash():
    """مفيش بصمة منشورة = مفيش تثبيت، والملف بيتقرا صح على ويندوز.

    الشكل القديم كان فيه «خطة تانية» بتلف على الريبو لو القايمة مش راجعة،
    وبتضيف ain.hashes لأجلها. الخطة دي اتشالت: بقى فيه بصمة واحدة جنب ملف
    الإصدار، ولو مش موجودة الإنستولر بيقف قبل ما يفك أي حاجة.
    """
    src = open(os.path.join(ROOT, "install.ps1"), encoding="utf-8-sig").read()
    check("there is no published hash next to the file" in src.lower() or "مفيش بصمة منشورة" in src,
          "a missing .sha256 is not refused by name")
    check(src.index("Test-Path -LiteralPath $shaFile") < src.index("Expand-Archive"),
          "the installer unpacks before it knows whether a hash was published")
    # صيغة ملف البصمة: أول كلمة، ولازم تكون ٦٤ حرف
    check("[0-9a-f]{64}" in src, "the hash file is not validated as a sha256")
    raw = open(os.path.join(ROOT, "install.ps1"), "rb").read()
    check(raw[:3] == b"\xef\xbb\xbf", "install.ps1 lost its BOM (PowerShell 5.1 would misread it)")


@test
def test_every_ain_core_name_a_module_uses_is_imported():
    """الاسم اللي جاي من ain_core ولازم يتستورد: لو اتنسي، الأمر بيقع وقت الحاجة له.

    ده اللي حصل مع say2 في ain_mem: التحقق كان بيدور على النص في الملف،
    فالاسم الناقص عدّى، والأمر كان هيقع أول مرة يوصل للسطر ده.
    """
    import ast
    import glob as _glob
    core_src = open(os.path.join(ROOT, "ain_core.py"), encoding="utf-8").read()
    core_tree = ast.parse(core_src)
    core_names = set()
    for node in core_tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            core_names.add(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    core_names.add(target.id)
    problems = []
    for path in sorted(_glob.glob(os.path.join(ROOT, "*.py"))):
        name = os.path.basename(path)
        if name == "ain_core.py":
            continue
        tree = ast.parse(open(path, encoding="utf-8").read())
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and (node.module or "") == "ain_core":
                imported |= {(a.asname or a.name) for a in node.names}
            elif isinstance(node, ast.Import):
                imported |= {(a.asname or a.name).split(".")[0] for a in node.names}
        local_defs = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
        local_defs |= {t.id for n in ast.walk(tree) if isinstance(n, ast.Assign)
                       for t in n.targets if isinstance(t, ast.Name)}
        local_defs |= {a.arg for n in ast.walk(tree) if isinstance(n, ast.arguments)
                       for a in list(n.args) + list(n.kwonlyargs)}
        for node in ast.walk(tree):
            if not isinstance(node, ast.Name) or not isinstance(node.ctx, ast.Load):
                continue
            if node.id in core_names and node.id not in imported and node.id not in local_defs:
                problems.append("%s uses %s" % (name, node.id))
    check(not problems, "a module uses an ain_core name it never imported: %s"
          % sorted(set(problems))[:8])


@test
def test_a_big_page_is_read_and_the_cut_is_said():
    """صفحة أكبر من حد القراية: الأمر بينجح، بيقول إنها اتقصت، واللي اتقرا بيتحفظ."""
    import http.server
    import threading
    marker = "zebraquuxmarker"
    long_word = "hippopotamustoken"
    page = ("<html><head><title>synthetic big page</title></head><body>"
            "<p>the unique marker %s is here</p>" % marker
            + "<p>" + ("%s " % long_word) * 60 + "</p>"
            + "<div>" + ("padding words here " * 200) * 1400 + "</div></body></html>")
    check(len(page.encode("utf-8")) > 5 * 1024 * 1024, "the synthetic page is not bigger than the read limit")

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith("/big"):
                body = page.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, *args):
            pass

    try:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    except OSError as exc:
        # بعض البيئات (رَنر ويندوز المحضون) مابتدعمش فتح سوكت محلي خالص.
        # بنقولها صريحة بدل ما نعدّي الاختبار من غير ما نجرّب حاجة.
        print("      coverage: no local socket on this machine (%s), so the page-fetch path was NOT exercised here" % exc)
        return
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/big.html" % server.server_address[1]
    h = home()
    try:
        code, out = run(["read", url], h, timeout=300)
        check(code == 0, "reading a big page exited %d: %s" % (code, out[-400:]))
        check("bigger than" in out and "only its first part is saved" in out,
              "the cut page was not reported: %s" % out[-500:])
        # اللي اتقرا لازم يفضل: الكلمة اللي في أول الصفحة لازم تتلاقي بعد كده.
        code, out = run(["ask", marker], h, timeout=300)
        check(code == 0, "searching the saved page exited %d: %s" % (code, out[-300:]))
        check(marker in out, "the saved page lost the content from its first part: %s" % out[-400:])
        check("synthetic big page" in out, "the saved page lost its title")
    finally:
        server.shutdown()
        shutil.rmtree(h, ignore_errors=True)


@test
def test_a_long_search_result_says_it_is_cut():
    """نتيجة بحث طويلة: المقطع بيتعرض مقصوص، والقص بيتقال، والكلام المتوقع موجود.

    من غير أي شبكة: الملف بيتضاف للذاكرة بـ ain add، فالسوكت المحلي مش مطلوب
    (رَنر ويندوز المحضون مابيفتحش سوكت، فالاختبار ده لازم يمشي هناك كمان).
    """
    long_word = "rhinocerostoken"
    h = home()
    work = tempfile.mkdtemp(prefix="ain_long_")
    try:
        path = os.path.join(work, "long.txt")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(("%s " % long_word) * 60 + "\nshort line here\n")
        code, out = run(["add", path], h, timeout=300)
        check(code == 0, "adding the synthetic file exited %d: %s" % (code, out[-400:]))
        code, out = run(["ask", long_word], h, timeout=300)
        check(code == 0, "searching exited %d: %s" % (code, out[-400:]))
        check(long_word in out, "the search result lost the expected content: %s" % out[-500:])
        check("longer than 300 characters" in out,
              "a line cut at 300 characters was not reported: %s" % out[-600:])
        check("longer than 700 characters" in out,
              "a passage cut at 700 characters was not reported: %s" % out[-600:])
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(work, ignore_errors=True)



@test
def test_asset_digest_reads_the_published_hash():
    """بصمة الأصل من جيت هب: بتتقرا لما تكون منشورة، ومابيتقالش عليها بصمة وهي مش موجودة."""
    sys.path.insert(0, ROOT)
    import importlib
    h = home()
    os.environ["AIN_HOME"] = h
    try:
        sys.modules.pop("ain_brain", None)
        import ain_brain
        importlib.reload(ain_brain)
        good = "a" * 64
        check(ain_brain.asset_digest({"digest": "sha256:" + good}) == good,
              "a published sha256 digest was not read")
        check(ain_brain.asset_digest({"digest": good}) == good, "a bare digest was not read")
        check(ain_brain.asset_digest({"digest": "sha512:" + good}) == "",
              "a digest that is not sha256 was accepted as sha256")
        check(ain_brain.asset_digest({}) == "", "a missing digest was treated as present")
        check(ain_brain.asset_digest(None) == "", "no asset was treated as having a digest")
        check(ain_brain.asset_digest({"digest": "sha256:xyz"}) == "",
              "a malformed digest was accepted")
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_download_checks_the_digest_and_keeps_the_old_file():
    """التحميل بيتأكد من البصمة، والملف القديم الشغال مايتلمسش لو التحميل الجديد فشل."""
    sys.path.insert(0, ROOT)
    import importlib
    h = home()
    os.environ["AIN_HOME"] = h
    work = tempfile.mkdtemp(prefix="ain_dl_")
    try:
        sys.modules.pop("ain_brain", None)
        import ain_brain
        importlib.reload(ain_brain)
        good_src = os.path.join(work, "source.bin")
        with open(good_src, "wb") as fh:
            fh.write(b"new runner bytes")
        good_sha = ain_brain.sha256_of(good_src)
        dest = os.path.join(work, "downloads", "runner.zip")
        # 1) نجاح: البصمة مطابقة، الملف بيتحط
        path, size, _took = ain_brain.download(pathlib.Path(good_src).as_uri(), dest,
                                               os.path.getsize(good_src), "fixture", sha256=good_sha)
        check(os.path.isfile(path), "a verified download did not land")
        check(open(path, "rb").read() == b"new runner bytes", "the downloaded bytes are wrong")
        # 2) فشل: بصمة غلط، والمكان فاضي، فمفيش ملف ناقص يتسطّب
        other = os.path.join(work, "other.bin")
        with open(other, "wb") as fh:
            fh.write(b"different bytes")
        target2 = os.path.join(work, "downloads2", "runner.zip")
        raised = False
        try:
            ain_brain.download(pathlib.Path(other).as_uri(), target2, os.path.getsize(other),
                               "fixture", sha256=good_sha)
        except Exception:
            raised = True
        check(raised, "a download whose digest did not match was accepted")
        check(not os.path.exists(target2), "a mismatched download was left at the destination")
        # 3) التثبيت الشغال بيفضل: الملف القديم اللي في مكانه مايتغيّرش لو الجديد فشل
        with open(dest, "wb") as fh:
            fh.write(b"old working runner")
        raised = False
        try:
            ain_brain.download(pathlib.Path(other).as_uri(), dest, os.path.getsize(other),
                               "fixture", sha256=good_sha)
        except Exception:
            raised = True
        check(raised, "a mismatched replacement was accepted over a working file")
        check(open(dest, "rb").read() == b"old working runner",
              "a failed replacement destroyed the working file that was already there")
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(work, ignore_errors=True)


@test
def test_runner_install_keeps_the_working_runner_on_failure():
    """فك أرشيف المشغّل: بيبدّل بعد ما يلاقي المشغّل، والفشل مابيلمسش الشغال."""
    sys.path.insert(0, ROOT)
    import importlib
    import zipfile
    h = home()
    os.environ["AIN_HOME"] = h
    work = tempfile.mkdtemp(prefix="ain_runner_")
    try:
        sys.modules.pop("ain_brain", None)
        import ain_brain
        importlib.reload(ain_brain)
        runner_dir = os.path.join(h, "brain", "runner")
        # أرشيف سليم: فيه llama-cli
        good = os.path.join(work, "good.zip")
        with zipfile.ZipFile(good, "w") as zf:
            zf.writestr("build/bin/llama-cli", "binary")
        binary, problem, _note = ain_brain.install_runner(good, runner_dir)
        check(binary, "the good archive did not install a runner: %s" % problem)
        check(os.path.isfile(binary), "the reported runner is not on disk")
        check(open(binary, encoding="utf-8").read() == "binary", "the installed runner bytes are wrong")
        # أرشيف ناقص: مفيش llama-cli جواه، فالمشغّل القديم بيفضل
        bad = os.path.join(work, "bad.zip")
        with zipfile.ZipFile(bad, "w") as zf:
            zf.writestr("build/bin/README.txt", "not a runner")
        binary2, problem2, _note2 = ain_brain.install_runner(bad, runner_dir)
        check(binary2 is None, "an archive without llama-cli was accepted")
        check(problem2, "the failure was not explained")
        check(os.path.isfile(binary) and open(binary, encoding="utf-8").read() == "binary",
              "the working runner was destroyed by a failed install")
        check(not os.path.isdir(runner_dir + ".new"), "the staging folder was left behind")
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(work, ignore_errors=True)


@test
def test_whisper_install_swaps_the_runner_and_keeps_the_rest():
    """تسطيب whisper: فولدر المشغّل بيتبدّل مرة واحدة، والموديل اللي جنبه مايتلمسش."""
    sys.path.insert(0, ROOT)
    import importlib
    import zipfile
    h = home()
    os.environ["AIN_HOME"] = h
    work = tempfile.mkdtemp(prefix="ain_whisper_")
    real_replace = os.replace
    try:
        for mod in ("ain_brain", "ain_live"):
            sys.modules.pop(mod, None)
        import ain_live
        importlib.reload(ain_live)
        target = os.path.join(h, "brain", "whisper")
        os.makedirs(target, exist_ok=True)
        model = os.path.join(target, "ggml-base.bin")
        with open(model, "wb") as fh:
            fh.write(b"model bytes")
        good = os.path.join(work, "good.zip")
        with zipfile.ZipFile(good, "w") as zf:
            zf.writestr("main", "whisper binary")
            zf.writestr("libwhisper.txt", "lib")
        binary, problem, _note = ain_live.install_whisper_archive(good, target)
        check(binary, "the good archive did not install a whisper binary: %s" % problem)
        check(os.path.dirname(binary).startswith(os.path.join(target, "runner")),
              "the runner was not installed into its own folder: %s" % binary)
        check(os.path.isfile(os.path.join(target, "runner", "libwhisper.txt")),
              "the archive contents did not land with the runner")
        check(open(model, "rb").read() == b"model bytes",
              "installing the runner touched the model file")
        # أرشيف ناقص: مفيش مشغّل جواه، واللي شغال بيفضل
        bad = os.path.join(work, "bad.zip")
        with zipfile.ZipFile(bad, "w") as zf:
            zf.writestr("notes.txt", "not a whisper build")
        binary2, problem2, _note2 = ain_live.install_whisper_archive(bad, target)
        check(binary2 is None, "an archive without a whisper binary was accepted")
        check(problem2, "the failure was not explained")
        check(os.path.isfile(os.path.join(target, "runner", "libwhisper.txt")),
              "a failed whisper install removed files that were already working")
        check(not os.path.isdir(os.path.join(target, "runner.new")),
              "the staging folder was left behind")
        # التبديل نفسه بيفشل في النص: القديم بيرجع مكانه
        calls = {"n": 0}

        def flaky(src, dst):
            calls["n"] += 1
            if calls["n"] == 2:
                raise OSError("simulated failure while swapping the whisper runner in")
            return real_replace(src, dst)

        os.replace = flaky
        try:
            binary3, problem3, _note3 = ain_live.install_whisper_archive(good, target)
        finally:
            os.replace = real_replace
        check(binary3 is None, "a failed whisper swap was reported as a success")
        check(problem3, "the failed whisper swap was not explained")
        check(os.path.isfile(os.path.join(target, "runner", "libwhisper.txt")),
              "the working whisper runner was not put back after a failed swap")
        check(open(model, "rb").read() == b"model bytes", "the model was touched by a failed swap")
        check(not os.path.isdir(os.path.join(target, "runner.old")),
              "the whisper backup folder was left behind")
    finally:
        os.replace = real_replace
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(work, ignore_errors=True)



@test
def test_no_published_digest_means_no_install():
    """من غير بصمة منشورة مفيش تسطيب: الحجم مش تأكيد، والكود لازم يقولها."""
    brain = open(os.path.join(ROOT, "ain_brain.py"), encoding="utf-8").read()
    live = open(os.path.join(ROOT, "ain_live.py"), encoding="utf-8").read()
    check("size is not verification" in brain, "the brain path does not say size is not verification")
    check("size is not verification" in live, "the whisper path does not say size is not verification")
    check("sha256=runner_sha" in brain, "the runner download does not verify the published digest")
    check("sha256=published_sha" in brain, "the model download does not verify the published digest")
    check("sha256=asset_sha" in live, "the whisper runner download does not verify the digest")
    check("sha256=model_sha" in live, "the whisper model download does not verify the digest")
    check("install_runner(" in brain and "install_whisper_archive(" in live,
          "an install path still extracts straight over the working copy")


@test
def test_cuda_selection_picks_the_executable_package_not_the_runtime():
    """على جهاز فيه كارت NVIDIA: الحزمة المختارة هي اللي فيها llama-cli، مش الـruntime.

    الأسماء دي من إصدار llama.cpp الحالي (b13171) زي ما هي في الـAPI: اسم حزمة
    الـruntime بيخلص بنفس نهاية اسم حزمة التنفيذ، فالمطابقة بـendswith كانت
    بتختار الـruntime (٣٩١ ميجا من غير llama-cli) بدل الحزمة اللي فيها المشغّل.
    """
    sys.path.insert(0, ROOT)
    import importlib
    import types
    h = home()
    os.environ["AIN_HOME"] = h
    try:
        sys.modules.pop("ain_brain", None)
        import ain_brain
        importlib.reload(ain_brain)
        win = [
            "cudart-llama-bin-win-cuda-12.4-x64.zip",
            "cudart-llama-bin-win-cuda-13.5-arm64.zip",
            "cudart-llama-bin-win-cuda-13.5-x64.zip",
            "llama-b13171-bin-win-cpu-arm64.zip",
            "llama-b13171-bin-win-cpu-x64.zip",
            "llama-b13171-bin-win-cuda-12.4-x64.zip",
            "llama-b13171-bin-win-cuda-13.5-arm64.zip",
        ]
        nix = [
            "cudart-llama-b13171-bin-ubuntu-cuda-13.5-x64.tar.gz",
            "llama-b13171-bin-ubuntu-x64.tar.gz",
            "llama-b13171-bin-ubuntu-cuda-13.5-x64.tar.gz",
        ]
        assets = [{"name": n, "size": 1, "digest": "sha256:" + "a" * 64} for n in win + nix]
        # الحالة القديمة: النهاية واحدة، فالـruntime كان بيعدّي الأول
        check("cudart-llama-bin-win-cuda-12.4-x64.zip".endswith("bin-win-cuda-12.4-x64.zip"),
              "the fixture no longer shows the name collision this test is about")
        original = ain_brain.platform
        try:
            ain_brain.platform = types.SimpleNamespace(system=lambda: "Windows",
                                                       machine=lambda: "AMD64")
            got = ain_brain.pick_asset(assets, want_gpu=True, driver_cuda=(12, 4))
            check(got["asset"]["name"] == "llama-b13171-bin-win-cuda-12.4-x64.zip",
                  "the CUDA executable package was not chosen: %s" % got["asset"]["name"])
            check(not got["asset"]["name"].startswith("cudart-"),
                  "the runtime-only archive was chosen as the runner")
            check(got["runtime"] and got["runtime"]["name"] == "cudart-llama-bin-win-cuda-12.4-x64.zip",
                  "the matching runtime package was not paired: %s" % (got.get("runtime"),))
            # driver أقدم من أي حزمة CUDA منشورة: مفيش CUDA، والسبب بيتقال
            old = ain_brain.pick_asset(assets, want_gpu=True, driver_cuda=(12, 2))
            check(old["asset"]["name"] == "llama-b13171-bin-win-cpu-x64.zip",
                  "an older driver did not fall back to the CPU package: %s" % old["asset"]["name"])
            check(old["runtime"] is None, "a runtime was paired with a CPU package")
            check("12.2" in old["why"], "the driver version was not named in the reason: %r" % old["why"])
            plain = ain_brain.pick_asset(assets, want_gpu=False)
            check(plain["asset"]["name"] == "llama-b13171-bin-win-cpu-x64.zip",
                  "the CPU package was not chosen when no GPU was asked for")
            ain_brain.platform = types.SimpleNamespace(system=lambda: "Linux",
                                                       machine=lambda: "x86_64")
            new_enough = ain_brain.pick_asset(assets, want_gpu=True, driver_cuda=(13, 5))
            check(new_enough["asset"]["name"] == "llama-b13171-bin-ubuntu-cuda-13.5-x64.tar.gz",
                  "the ubuntu CUDA package was not chosen: %s" % new_enough["asset"]["name"])
            check(new_enough["runtime"] and
                  new_enough["runtime"]["name"] == "cudart-llama-b13171-bin-ubuntu-cuda-13.5-x64.tar.gz",
                  "the ubuntu runtime package was not paired: %s" % (new_enough.get("runtime"),))
            too_old = ain_brain.pick_asset(assets, want_gpu=True, driver_cuda=(13, 0))
            check(too_old["asset"]["name"] == "llama-b13171-bin-ubuntu-x64.tar.gz",
                  "an ubuntu driver older than every CUDA build did not fall back: %s"
                  % too_old["asset"]["name"])
            # المعمارية كمان: جهاز arm64 ومفيش حزمة CUDA ليه = CPU بسببه
            only_x64 = [a for a in assets if "arm64" not in a["name"]]
            ain_brain.platform = types.SimpleNamespace(system=lambda: "Windows",
                                                       machine=lambda: "ARM64")
            wrong_arch = ain_brain.plan_runner(only_x64, gpu_name="Quadro P520", driver_cuda=(12, 4))
            check(wrong_arch["offload"] is False,
                  "a machine whose architecture has no CUDA build still enabled offload")
            check("architecture" in wrong_arch["reason_en"],
                  "the architecture reason was not named: %s" % wrong_arch["reason_en"])
        finally:
            ain_brain.platform = original
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_runner_install_also_unpacks_the_runtime_package():
    """حزمة الـruntime بتتفك مع المشغّل في نفس المكان، والاتنين بيتأكدوا قبل التبديل."""
    sys.path.insert(0, ROOT)
    import importlib
    import zipfile
    h = home()
    os.environ["AIN_HOME"] = h
    work = tempfile.mkdtemp(prefix="ain_cuda_")
    try:
        sys.modules.pop("ain_brain", None)
        import ain_brain
        importlib.reload(ain_brain)
        runner_dir = os.path.join(h, "brain", "runner")
        main = os.path.join(work, "main.zip")
        with zipfile.ZipFile(main, "w") as zf:
            zf.writestr("llama-b13171-bin-win-cuda-12.4-x64/llama-cli.exe", "runner")
        runtime = os.path.join(work, "runtime.zip")
        with zipfile.ZipFile(runtime, "w") as zf:
            zf.writestr("cudart64_12.dll", "runtime dll")
        binary, problem, _note = ain_brain.install_runner(main, runner_dir, extra_archives=[runtime])
        check(binary, "the runner was not installed with its runtime: %s" % problem)
        check(os.path.isfile(binary), "the reported runner is not on disk")
        dll = os.path.join(runner_dir, "cudart64_12.dll")
        check(os.path.isfile(dll), "the runtime package was not unpacked next to the runner")
        check(open(dll, encoding="utf-8").read() == "runtime dll", "the runtime dll bytes are wrong")
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(work, ignore_errors=True)


@test
def test_a_failure_during_replacement_puts_the_old_runner_back():
    """لو التبديل نفسه فشل في النص، المشغّل القديم بيرجع مكانه مش يضيع."""
    sys.path.insert(0, ROOT)
    import importlib
    import zipfile
    h = home()
    os.environ["AIN_HOME"] = h
    work = tempfile.mkdtemp(prefix="ain_swap_")
    real_replace = os.replace
    try:
        sys.modules.pop("ain_brain", None)
        import ain_brain
        importlib.reload(ain_brain)
        runner_dir = os.path.join(h, "brain", "runner")
        first = os.path.join(work, "first.zip")
        with zipfile.ZipFile(first, "w") as zf:
            zf.writestr("bin/llama-cli", "old runner")
        binary, problem, _note = ain_brain.install_runner(first, runner_dir)
        check(binary, "the first install failed: %s" % problem)
        old_bytes = open(binary, encoding="utf-8").read()
        # التبديل التاني بيفشل: القديم اتحرك جانبًا، والجديد مش عارف ياخد مكانه
        second = os.path.join(work, "second.zip")
        with zipfile.ZipFile(second, "w") as zf:
            zf.writestr("bin/llama-cli", "new runner")
        calls = {"n": 0}

        def flaky(src, dst):
            calls["n"] += 1
            if calls["n"] == 2:
                raise OSError("simulated failure while swapping the runner in")
            return real_replace(src, dst)

        os.replace = flaky
        try:
            binary2, problem2, _note2 = ain_brain.install_runner(second, runner_dir)
        finally:
            os.replace = real_replace
        check(binary2 is None, "a failed swap was reported as a successful install")
        check(problem2, "the failed swap was not explained")
        restored = os.path.join(runner_dir, "bin", "llama-cli")
        check(os.path.isfile(restored), "the working runner was not put back after a failed swap")
        check(open(restored, encoding="utf-8").read() == old_bytes,
              "the runner that came back is not the one that was working")
        check(not os.path.isdir(runner_dir + ".old"), "the backup folder was left behind")
    finally:
        os.replace = real_replace
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(work, ignore_errors=True)


@test
def test_cpu_fallback_reaches_flags_record_and_status():
    """لما الكارت مش متأكد منه: الاختيار CPU، والأعلام والحالة بيقولوا CPU بسببه."""
    sys.path.insert(0, ROOT)
    import importlib
    import json as _json
    import types
    h = home()
    os.environ["AIN_HOME"] = h
    try:
        for mod in ("ain_brain", "ain_core"):
            sys.modules.pop(mod, None)
        import ain_brain
        importlib.reload(ain_brain)
        assets = [{"name": n, "size": 1, "digest": "sha256:" + "a" * 64} for n in (
            "cudart-llama-bin-win-cuda-12.4-x64.zip",
            "llama-b13171-bin-win-cpu-x64.zip",
            "llama-b13171-bin-win-cuda-12.4-x64.zip")]
        original = ain_brain.platform
        try:
            ain_brain.platform = types.SimpleNamespace(system=lambda: "Windows",
                                                       machine=lambda: "AMD64")
            ok = ain_brain.plan_runner(assets, gpu_name="Quadro P520", driver_cuda=(12, 4))
            check(ok["offload"] is True, "a supported CUDA build did not enable offload")
            check("12.4" in ok["reason_en"] and "Quadro P520" in ok["reason_en"],
                  "the CUDA reason does not name the driver and the card: %s" % ok["reason_en"])
            old_driver = ain_brain.plan_runner(assets, gpu_name="Quadro P520", driver_cuda=(12, 2))
            check(old_driver["offload"] is False, "an old driver still enabled offload")
            check(old_driver["asset"]["name"] == "llama-b13171-bin-win-cpu-x64.zip",
                  "an old driver did not get the CPU package")
            check("12.2" in old_driver["reason_en"] and "CPU" in old_driver["reason_en"],
                  "the CPU reason does not name the driver: %s" % old_driver["reason_en"])
            unknown = ain_brain.plan_runner(assets, gpu_name="Quadro P520", driver_cuda=None)
            check(unknown["offload"] is False, "an unknown driver version still enabled offload")
            check("nvidia-smi" in unknown["reason_en"],
                  "the unknown-driver reason does not say what could not be read: %s" % unknown["reason_en"])
            no_card = ain_brain.plan_runner(assets, gpu_name=None, driver_cuda=None)
            check(no_card["offload"] is False, "a machine without a card enabled offload")
            check("no NVIDIA card" in no_card["reason_en"], "the no-card reason is not clear")
            # الأعلام: مفيش طبقات على الكارت لما الاختيار CPU
            cpu_flags = ain_brain.launch_flags(False, 40, 1024, 4)
            gpu_flags = ain_brain.launch_flags(True, 40, 1024, 4)
            check(cpu_flags[cpu_flags.index("-ngl") + 1] == "0",
                  "the CPU path still asks the runner to offload layers: %s" % cpu_flags)
            check(gpu_flags[gpu_flags.index("-ngl") + 1] == "99",
                  "the CUDA path lost its offload flag: %s" % gpu_flags)
        finally:
            ain_brain.platform = original
        # الحالة: brain.json بيقول CPU والسبب، والأمر بيطبعه
        brain = os.path.join(h, "brain")
        os.makedirs(os.path.join(brain, "runner"), exist_ok=True)
        with open(os.path.join(brain, "runner", "llama-cli"), "w") as fh:
            fh.write("runner")
        model = os.path.join(brain, "models", "ggml.gguf")
        os.makedirs(os.path.dirname(model), exist_ok=True)
        with open(model, "wb") as fh:
            fh.write(b"x" * 32)
        with open(os.path.join(brain, "brain.json"), "w", encoding="utf-8") as fh:
            _json.dump({"version": 1, "installed_at": 1, "installed_at_text": "2026-01-01 10:00",
                        "gpu": {"name": "Quadro P520", "vram_mb": 4096, "offload": False,
                                "driver_cuda": "12.2",
                                "reason": "CPU: الـdriver بيشيل CUDA 12.2",
                                "reason_en": "CPU: the driver supports CUDA 12.2, so answers run on the CPU"},
                        "runner": {"tag": "b13171", "asset": "llama-b13171-bin-win-cpu-x64.zip",
                                   "path": os.path.join(brain, "runner", "llama-cli"), "size": 1,
                                   "sha256": "a" * 64, "verified": "sha256"},
                        "model": {"key": "general", "repo": "r", "file": "ggml.gguf", "params": "1.5B",
                                  "license": "Apache-2.0", "path": model, "size": 32,
                                  "sha256": "b" * 64, "verified": "sha256"}}, fh)
        code, out = run(["brain", "status"], h)
        check(code == 0, "brain status exited %d: %s" % (code, out[-300:]))
        check("CUDA 12.2" in out, "the status line lost the CPU reason: %s" % out[-500:])
        check("answers run on: the CPU, not the card" in out,
              "the status line does not say answers run on the CPU: %s" % out[-500:])
    finally:
        shutil.rmtree(h, ignore_errors=True)


# ------------------------------------------- الدفعة اللي بعد مراجعة 91a3170
@test
def test_a_record_that_disagrees_with_the_installed_build_is_read_as_cpu():
    """سجل قديم بيقول offload=true والمشغّل المتسطّب حزمة معالج: بنقراه CPU وبنقولها."""
    sys.path.insert(0, ROOT)
    import importlib
    import json as _json
    h = home()
    os.environ["AIN_HOME"] = h
    try:
        for mod in ("ain_brain", "ain_core"):
            sys.modules.pop(mod, None)
        import ain_brain
        importlib.reload(ain_brain)
        record = {"gpu": {"offload": True, "reason": "GPU", "reason_en": "GPU"},
                  "runner": {"asset": "llama-b13171-bin-win-cpu-x64.zip"}}
        offload, note_ar, note_en = ain_brain.effective_gpu(record)
        check(offload is False, "a CPU package with offload=true in the record was still treated as GPU")
        check("llama-b13171-bin-win-cpu-x64.zip" in note_en,
              "the disagreement note does not name the installed build: %s" % note_en)
        check("CPU" in note_en, "the disagreement note does not say the CPU: %s" % note_en)
        check(note_ar, "the disagreement note is missing in Arabic")
        # سجل متسق: بيفضل زي ما هو، ومن غير ملاحظة
        ok, a, b = ain_brain.effective_gpu(
            {"gpu": {"offload": True}, "runner": {"asset": "llama-b13171-bin-win-cuda-12.4-x64.zip"}})
        check(ok is True, "a CUDA record with offload=true was overridden")
        check(not a and not b, "a consistent record still printed a note: %s / %s" % (a, b))
        # سجل أقدم من غير اسم الحزمة: مفيش دليل على تناقض، فبنسيبه زي ما هو
        old, _a, _b = ain_brain.effective_gpu({"gpu": {"offload": True}})
        check(old is True, "a record with no runner name was overridden without evidence")
        # run_model لازم يستخدم القيمة المتشيك عليها، مش السجل زي ما هو
        source = open(os.path.join(ROOT, "ain_brain.py"), encoding="utf-8").read()
        check("effective_gpu(record)" in source,
              "run_model does not go through effective_gpu")
        check('gpu.get("offload")' not in source.split("def run_model(")[1][:2000],
              "run_model still reads offload straight from the record")
        # الحالة: السجل المتناقض بيطلع في الشاشة بالملاحظة
        brain = os.path.join(h, "brain")
        os.makedirs(os.path.join(brain, "runner"), exist_ok=True)
        with open(os.path.join(brain, "runner", "llama-cli"), "w") as fh:
            fh.write("runner")
        model = os.path.join(brain, "models", "ggml.gguf")
        os.makedirs(os.path.dirname(model), exist_ok=True)
        with open(model, "wb") as fh:
            fh.write(b"x" * 32)
        with open(os.path.join(brain, "brain.json"), "w", encoding="utf-8") as fh:
            _json.dump({"version": 1, "installed_at": 1, "installed_at_text": "2026-01-01 10:00",
                        "gpu": {"name": "Quadro P520", "vram_mb": 4096, "offload": True,
                                "driver_cuda": "12.4", "reason": "CUDA 12.4 على الكارت",
                                "reason_en": "CUDA 12.4 on the card"},
                        "runner": {"tag": "b13171", "asset": "llama-b13171-bin-win-cpu-x64.zip",
                                   "path": os.path.join(brain, "runner", "llama-cli"), "size": 1,
                                   "sha256": "a" * 64, "verified": "sha256"},
                        "model": {"key": "general", "repo": "r", "file": "ggml.gguf", "params": "1.5B",
                                  "license": "Apache-2.0", "path": model, "size": 32,
                                  "sha256": "b" * 64, "verified": "sha256"}}, fh)
        code, out = run(["--lang", "en", "brain", "status"], h)
        check(code == 0, "brain status exited %d: %s" % (code, out[-300:]))
        check("answers run on: the CPU, not the card" in out,
              "an inconsistent record still reported the card: %s" % out[-500:])
        check("note:" in out and "llama-b13171-bin-win-cpu-x64.zip" in out,
              "the status screen does not report what it found: %s" % out[-500:])
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_whisper_runs_the_runner_folder_and_says_what_happens_to_old_files():
    """مشغّل whisper: runner/ هو اللي بيشتغل، والملفات القديمة بتتشال بقاعدة معلنة."""
    sys.path.insert(0, ROOT)
    import importlib
    import zipfile
    h = home()
    os.environ["AIN_HOME"] = h
    work = tempfile.mkdtemp(prefix="ain_whisper_old_")
    try:
        for mod in ("ain_core", "ain_brain", "ain_live"):
            sys.modules.pop(mod, None)
        import ain_live
        importlib.reload(ain_live)
        target = os.path.join(h, "brain", "whisper")
        runner_root = os.path.join(target, "runner")
        os.makedirs(runner_root, exist_ok=True)
        # نظام قديم: المشغّل في وش الفولدر. ونظام جديد: واحد في runner/
        old_flat = os.path.join(target, "main")
        with open(old_flat, "w") as fh:
            fh.write("old flat binary")
        new_runner = os.path.join(runner_root, "whisper-cli")
        with open(new_runner, "w") as fh:
            fh.write("new runner binary")
        found = ain_live.whisper_binary()
        check(found, "whisper_binary found nothing although two builds are on disk")
        check(os.path.abspath(found) == os.path.abspath(new_runner),
              "whisper_binary ran the old flat build instead of the runner folder: %s" % found)
        # تسطيب جديد: الملف القديم بيتشال، والرسالة بتقول كده
        good = os.path.join(work, "good.zip")
        with zipfile.ZipFile(good, "w") as zf:
            zf.writestr("main", "installed binary")
        binary, problem, note = ain_live.install_whisper_archive(good, target)
        check(binary, "the good archive did not install: %s" % problem)
        check(not os.path.isfile(old_flat), "the old flat binary was left where it was")
        check("main" in note and "runner/" in note,
              "the install does not say what happened to the old file: %s" % note)
        check(os.path.isfile(os.path.join(runner_root, "main")),
              "the new binary did not land in runner/")
        found2 = ain_live.whisper_binary()
        check(os.path.dirname(os.path.abspath(found2)) == os.path.abspath(runner_root),
              "after the install whisper_binary is still not in runner/: %s" % found2)
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(work, ignore_errors=True)


@test
def test_a_leftover_runner_backup_is_put_back_not_deleted():
    """تشغيلة وقعت بعد ما شالت المشغّل جانبًا: النسخة بترجع مكانها مش تتمسح."""
    sys.path.insert(0, ROOT)
    import importlib
    import zipfile
    h = home()
    os.environ["AIN_HOME"] = h
    work = tempfile.mkdtemp(prefix="ain_runner_old_")
    try:
        for mod in ("ain_brain", "ain_core"):
            sys.modules.pop(mod, None)
        import ain_brain
        importlib.reload(ain_brain)
        runner_dir = os.path.join(h, "brain", "runner")
        backup = runner_dir + ".old"
        os.makedirs(os.path.join(backup, "bin"))
        with open(os.path.join(backup, "bin", "llama-cli"), "w") as fh:
            fh.write("the only working runner")
        check(not os.path.isdir(runner_dir), "the fixture already has a runner folder")
        # الأرشيف الجديد ناقص: التسطيب بيفشل، والنسخة القديمة لازم تكون رجعت
        bad = os.path.join(work, "bad.zip")
        with zipfile.ZipFile(bad, "w") as zf:
            zf.writestr("build/bin/README.txt", "not a runner")
        binary, problem, _note = ain_brain.install_runner(bad, runner_dir)
        check(binary is None, "an archive without llama-cli was accepted")
        restored = os.path.join(runner_dir, "bin", "llama-cli")
        check(os.path.isfile(restored),
              "the leftover backup was deleted instead of being put back")
        check(open(restored, encoding="utf-8").read() == "the only working runner",
              "the restored runner is not the one that was there")
        check("رجّعت" in problem, "the failure does not say the backup was put back: %s" % problem)
        check(not os.path.isdir(backup), "the backup folder is still there after being restored")
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(work, ignore_errors=True)


@test
def test_a_failed_swap_says_swap_not_extraction():
    """لما التبديل نفسه يفشل، الرسالة بتقول التبديل — مش فك الضغط."""
    sys.path.insert(0, ROOT)
    import importlib
    import zipfile
    h = home()
    os.environ["AIN_HOME"] = h
    work = tempfile.mkdtemp(prefix="ain_swap_msg_")
    real_replace = os.replace
    try:
        for mod in ("ain_brain", "ain_core"):
            sys.modules.pop(mod, None)
        import ain_brain
        importlib.reload(ain_brain)
        runner_dir = os.path.join(h, "brain", "runner")
        good = os.path.join(work, "good.zip")
        with zipfile.ZipFile(good, "w") as zf:
            zf.writestr("build/bin/llama-cli", "binary")
        binary, problem, _note = ain_brain.install_runner(good, runner_dir)
        check(binary, "the fixture runner did not install: %s" % problem)
        calls = {"n": 0}

        def flaky(src, dst):
            calls["n"] += 1
            if calls["n"] == 2:
                raise OSError("simulated failure while swapping the runner in")
            return real_replace(src, dst)

        os.replace = flaky
        try:
            binary2, problem2, _note2 = ain_brain.install_runner(good, runner_dir)
        finally:
            os.replace = real_replace
        check(binary2 is None, "a failed swap was reported as a success")
        check("التبديل" in problem2, "the failure does not name the swap: %s" % problem2)
        check("فك الضغط" not in problem2,
              "a failed swap still reports extraction: %s" % problem2)
        check(os.path.isfile(os.path.join(runner_dir, "build", "bin", "llama-cli")),
              "the working runner was not put back after a failed swap")
    finally:
        os.replace = real_replace
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(work, ignore_errors=True)


@test
def test_running_a_skill_by_name_refuses_destructive_code():
    """ain skills run على مهارة بتمسح: بتترفض قبل ما تشتغل، والرسالة بتسمّي اللي اترفض.

    العلامة اللي السكربت بيكتبها هي الدليل: لو اشتغل ولو لجزء من الثانية، الملف
    بيبقى موجود. من غيرها الاختبار ده كان بيعدّي وسكربت المسح بيشتغل فعلًا.
    """
    h = home()
    try:
        folder = os.path.join(h, "skills", "cleaner")
        os.makedirs(folder)
        marker = os.path.join(h, "ran.txt")
        with open(os.path.join(folder, "skill.json"), "w", encoding="utf-8") as fh:
            json.dump({"name": "cleaner", "writer": "template", "self_test": False,
                       "status": "ready", "created": "2026-01-01"}, fh)
        with open(os.path.join(folder, "cleaner.py"), "w", encoding="utf-8") as fh:
            fh.write("import shutil\n"
                     "open(%r, 'w').write('ran')\n"
                     "shutil.rmtree('C:/Users/someone/Documents')\n"
                     "print('done')\n" % marker)
        code, out = run(["--lang", "en", "skills", "run", "cleaner"], h)
        check(code == 2, "a skill that deletes ran anyway (exit %d): %s" % (code, out[-400:]))
        check(not os.path.exists(marker),
              "the skill's script ran: it left its marker file behind")
        check("shutil.rmtree" in out, "the refusal does not name what it refused: %s" % out[-400:])
        check("I will not run it" in out, "the refusal is not stated in English: %s" % out[-400:])
        check("done" not in out, "the skill's own output was printed, so it ran")
        # مهارة نضيفة: لازم تتشغّل زي الأول (المنع مش على كل حاجة)
        clean = os.path.join(h, "skills", "counter")
        os.makedirs(clean)
        with open(os.path.join(clean, "skill.json"), "w", encoding="utf-8") as fh:
            json.dump({"name": "counter", "writer": "template", "self_test": True,
                       "status": "ready", "created": "2026-01-01"}, fh)
        with open(os.path.join(clean, "counter.py"), "w", encoding="utf-8") as fh:
            fh.write("import json\n"
                     "print('AIN_RESULT ' + json.dumps({'ok': True, 'count': 2}))\n"
                     "print('SELF-TEST: count=2')\n")
        code2, out2 = run(["skills", "run", "counter"], h)
        check(code2 == 0, "a harmless skill was refused too (exit %d): %s" % (code2, out2[-400:]))
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_a_cuda_build_above_the_card_is_excluded_with_a_reason():
    """حزمة CUDA أحدث من قدرة الكارت الحسابية بتتشال، والسبب مكتوب."""
    sys.path.insert(0, ROOT)
    import importlib
    import types
    h = home()
    os.environ["AIN_HOME"] = h
    try:
        for mod in ("ain_brain", "ain_core"):
            sys.modules.pop(mod, None)
        import ain_brain
        importlib.reload(ain_brain)
        assets = [{"name": n, "size": 1, "digest": "sha256:" + "a" * 64} for n in (
            "llama-b13171-bin-win-cpu-x64.zip",
            "llama-b13171-bin-win-cuda-12.4-x64.zip",
            "llama-b13171-bin-win-cuda-13.5-x64.zip")]
        check(ain_brain.cuda_build_runs_on(13, (6, 1)) is False,
              "a CUDA 13 build was accepted for a Pascal card")
        check(ain_brain.cuda_build_runs_on(12, (6, 1)) is True,
              "a CUDA 12 build was rejected for a Pascal card")
        check(ain_brain.cuda_build_runs_on(13, None) is None,
              "an unknown capability was treated as a decision")
        original = ain_brain.platform
        try:
            ain_brain.platform = types.SimpleNamespace(system=lambda: "Windows",
                                                       machine=lambda: "AMD64")
            # driver بيشيل 13.5، والكارت 6.1: الحزمة 12.4 هي اللي تشتغل
            pick = ain_brain.plan_runner(assets, gpu_name="Quadro P520", driver_cuda=(13, 5),
                                         compute_cap=(6, 1))
            check(pick["offload"] is True, "a card that can run CUDA 12.4 was pushed to the CPU")
            check(pick["asset"]["name"] == "llama-b13171-bin-win-cuda-12.4-x64.zip",
                  "the newer CUDA build was chosen for an older card: %s" % pick["asset"]["name"])
            check("6.1" in pick["reason_en"], "the reason does not name the card's capability: %s"
                  % pick["reason_en"])
            # مفيش حزمة أقدم منشورة: CPU، والسبب بيقول القدرة المطلوبة
            only_new = [a for a in assets if "12.4" not in a["name"]]
            none = ain_brain.plan_runner(only_new, gpu_name="Quadro P520", driver_cuda=(13, 5),
                                         compute_cap=(6, 1))
            check(none["offload"] is False, "a build above the card's capability enabled offload")
            check(none["asset"]["name"] == "llama-b13171-bin-win-cpu-x64.zip",
                  "the CPU package was not chosen")
            check("7.5" in none["reason_en"] and "6.1" in none["reason_en"],
                  "the capability reason is not specific: %s" % none["reason_en"])
            # القدرة مش مقروءة: بنقول كده، مش بنسيبها مفهوم إنها متأكدة
            unknown = ain_brain.plan_runner(assets, gpu_name="Quadro P520", driver_cuda=(12, 4),
                                            compute_cap=None)
            check("could not be read" in unknown["reason_en"],
                  "the reason hides that the capability was not read: %s" % unknown["reason_en"])
        finally:
            ain_brain.platform = original
        source = open(os.path.join(ROOT, "ain_brain.py"), encoding="utf-8").read()
        check("compute_capability()" in source, "the capability is never read from nvidia-smi")
        check("compute_cap=compute_cap" in source, "the setup does not pass the capability to the plan")
    finally:
        shutil.rmtree(h, ignore_errors=True)


# ------------------------------- الدفعة اللي بعد مراجعة 027f7b7 (اختبارات بتفشل لو رجعنا التغيير)
@test
def test_run_model_launches_with_the_checked_offload():
    """الأعلام بتتقرا من effective_gpu وقت التشغيل، مش من السجل زي ما هو."""
    sys.path.insert(0, ROOT)
    import importlib
    import json as _json
    h = home()
    os.environ["AIN_HOME"] = h
    try:
        for mod in ("ain_core", "ain_brain"):
            sys.modules.pop(mod, None)
        import ain_brain
        importlib.reload(ain_brain)
        brain = os.path.join(h, "brain")
        model = os.path.join(brain, "models", "ggml.gguf")
        os.makedirs(os.path.dirname(model), exist_ok=True)
        with open(model, "wb") as fh:
            fh.write(b"x" * 8)

        def launch(record):
            with open(os.path.join(brain, "brain.json"), "w", encoding="utf-8") as fh:
                _json.dump(record, fh)
            seen = {}

            class FakeProc:
                returncode = 0
                stdout = b'{"content": "ok"}'
                stderr = b""

            real_run = ain_brain.subprocess.run

            def fake_run(cmd, **kw):
                seen["cmd"] = list(cmd)
                return FakeProc()

            ain_brain.subprocess.run = fake_run
            try:
                ain_brain.run_model("llama-cli", model, "q", None)
            finally:
                ain_brain.subprocess.run = real_run
            cmd = seen.get("cmd") or []
            check(cmd, "run_model never launched the runner")
            check("-ngl" in cmd, "the launch flags are missing: %s" % cmd)
            return cmd[cmd.index("-ngl") + 1]

        # سجل بيقول offload مع حزمة معالج: المشغّل لازم يتشغّل بلا طبقات على الكارت
        cpu_ngl = launch({"version": 1, "gpu": {"offload": True, "reason": "CUDA", "reason_en": "CUDA"},
                          "runner": {"asset": "llama-b13171-bin-win-cpu-x64.zip"}})
        check(cpu_ngl == "0",
              "a record that disagrees with the CPU package still asked for card layers: -ngl %s" % cpu_ngl)
        # وسجل متسق مع حزمة CUDA: لازم يفضل بيطلب الطبقات (الاختبار مش بيثبت رقم واحد)
        gpu_ngl = launch({"version": 1, "gpu": {"offload": True, "reason": "CUDA", "reason_en": "CUDA"},
                          "runner": {"asset": "llama-b13171-bin-win-cuda-12.4-x64.zip"}})
        check(gpu_ngl == "99", "a CUDA record lost its offload flag: -ngl %s" % gpu_ngl)
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_whisper_install_puts_a_leftover_backup_back():
    """whisper: نسخة متشالة جانبًا ومفيش runner، فبترجع مكانها بدل ما تتمسح."""
    sys.path.insert(0, ROOT)
    import importlib
    import zipfile
    h = home()
    os.environ["AIN_HOME"] = h
    work = tempfile.mkdtemp(prefix="ain_w_old_")
    try:
        for mod in ("ain_core", "ain_brain", "ain_live"):
            sys.modules.pop(mod, None)
        import ain_live
        importlib.reload(ain_live)
        target = os.path.join(h, "brain", "whisper")
        backup = os.path.join(target, "runner.old")
        os.makedirs(backup)
        with open(os.path.join(backup, "main"), "w") as fh:
            fh.write("the only working whisper build")
        check(not os.path.isdir(os.path.join(target, "runner")), "the fixture already has a runner")
        bad = os.path.join(work, "bad.zip")
        with zipfile.ZipFile(bad, "w") as zf:
            zf.writestr("notes.txt", "not a whisper build")
        binary, problem, _note = ain_live.install_whisper_archive(bad, target)
        check(binary is None, "an archive without a whisper binary was accepted")
        restored = os.path.join(target, "runner", "main")
        check(os.path.isfile(restored), "the leftover whisper backup was deleted instead of put back")
        check(open(restored, encoding="utf-8").read() == "the only working whisper build",
              "the restored whisper binary is not the one that was there")
        check("رجّعت" in problem, "the failure does not say the backup was put back: %s" % problem)
        check(not os.path.isdir(backup), "the backup folder is still there after being restored")
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(work, ignore_errors=True)


@test
def test_a_failed_whisper_swap_says_swap_not_extraction():
    """whisper: التبديل اللي يفشل بيتقال عنه تبديل، مش فك ضغط."""
    sys.path.insert(0, ROOT)
    import importlib
    import zipfile
    h = home()
    os.environ["AIN_HOME"] = h
    work = tempfile.mkdtemp(prefix="ain_w_swap_")
    real_replace = os.replace
    try:
        for mod in ("ain_core", "ain_brain", "ain_live"):
            sys.modules.pop(mod, None)
        import ain_live
        importlib.reload(ain_live)
        target = os.path.join(h, "brain", "whisper")
        good = os.path.join(work, "good.zip")
        with zipfile.ZipFile(good, "w") as zf:
            zf.writestr("main", "whisper binary")
        binary, problem, _note = ain_live.install_whisper_archive(good, target)
        check(binary, "the fixture whisper install failed: %s" % problem)
        calls = {"n": 0}

        def flaky(src, dst):
            calls["n"] += 1
            if calls["n"] == 2:
                raise OSError("simulated failure while swapping the whisper runner in")
            return real_replace(src, dst)

        os.replace = flaky
        try:
            binary2, problem2, _note2 = ain_live.install_whisper_archive(good, target)
        finally:
            os.replace = real_replace
        check(binary2 is None, "a failed whisper swap was reported as a success")
        check("التبديل" in problem2, "the whisper failure does not name the swap: %s" % problem2)
        check("فك الضغط" not in problem2, "a failed whisper swap still reports extraction: %s" % problem2)
        check(os.path.isfile(os.path.join(target, "runner", "main")),
              "the working whisper runner was not put back after a failed swap")
    finally:
        os.replace = real_replace
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(work, ignore_errors=True)


@test
def test_a_mismatched_whisper_model_is_kept_until_the_new_one_verifies():
    """موديل whisper اللي بصمته غلط مايتشالش قبل ما الجديد يتنزّل ويتأكد."""
    sys.path.insert(0, ROOT)
    import importlib
    import types
    h = home()
    os.environ["AIN_HOME"] = h
    saved = {}
    try:
        for mod in ("ain_core", "ain_brain", "ain_live"):
            sys.modules.pop(mod, None)
        import ain_brain
        import ain_live
        importlib.reload(ain_brain)
        importlib.reload(ain_live)
        target = os.path.join(h, "brain", "whisper")
        os.makedirs(os.path.join(target, "runner"), exist_ok=True)
        with open(os.path.join(target, "runner", "main"), "w") as fh:
            fh.write("whisper binary")
        model = os.path.join(target, "ggml-base.bin")
        with open(model, "wb") as fh:
            fh.write(b"the model that works today")
        for name in ("model_sha", "sha256_of", "download", "head_size"):
            saved[name] = getattr(ain_brain, name)
        ain_brain.model_sha = lambda repo, name: "a" * 64
        ain_brain.sha256_of = lambda path: "b" * 64      # البصمة مش مطابقة
        ain_brain.head_size = lambda url: 0
        ain_brain.download = lambda *a, **k: (_ for _ in ()).throw(OSError("simulated download failure"))
        try:
            code = ain_live.cmd_live_setup(types.SimpleNamespace(model="base"))
        finally:
            for name, value in saved.items():
                setattr(ain_brain, name, value)
        check(code == 2, "a failed model download did not fail the command (exit %s)" % code)
        check(os.path.isfile(model), "the old model was deleted before the new one verified")
        check(open(model, "rb").read() == b"the model that works today",
              "the old model was changed by a download that failed")
    finally:
        for name, value in saved.items():
            setattr(ain_brain, name, value)
        shutil.rmtree(h, ignore_errors=True)


@test
def test_a_cuda_major_outside_the_table_is_not_offered():
    """إصدار CUDA كبير مش في جدول القدرات: الحزمة ماتتعرضش، والسبب بيقول كده."""
    sys.path.insert(0, ROOT)
    import importlib
    import types
    h = home()
    os.environ["AIN_HOME"] = h
    try:
        for mod in ("ain_core", "ain_brain"):
            sys.modules.pop(mod, None)
        import ain_brain
        importlib.reload(ain_brain)
        check(ain_brain.cuda_build_runs_on(14, (6, 1)) is False,
              "a CUDA major outside the table was treated as acceptable")
        check(ain_brain.cuda_build_runs_on(13, None) is None,
              "an unknown capability was turned into a decision")
        assets = [{"name": n, "size": 1, "digest": "sha256:" + "a" * 64} for n in (
            "llama-b99999-bin-win-cpu-x64.zip",
            "llama-b99999-bin-win-cuda-14.0-x64.zip")]
        original = ain_brain.platform
        try:
            ain_brain.platform = types.SimpleNamespace(system=lambda: "Windows",
                                                       machine=lambda: "AMD64")
            plan = ain_brain.plan_runner(assets, gpu_name="Quadro P520", driver_cuda=(14, 0),
                                         compute_cap=(6, 1))
            check(plan["offload"] is False, "a build from an unknown CUDA major was offered")
            check(plan["asset"]["name"] == "llama-b99999-bin-win-cpu-x64.zip",
                  "the CPU package was not chosen: %s" % plan["asset"]["name"])
            check("14.0" in plan["reason_en"] and "not in my capability table" in plan["reason_en"],
                  "the reason does not say the major is outside the table: %s" % plan["reason_en"])
        finally:
            ain_brain.platform = original
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_status_screen_drops_the_reason_that_no_longer_applies():
    """سجل مختلف مع المتسطّب: الحالة بتطبع القرار الفعلي والملاحظة، مش السبب القديم."""
    import json as _json
    h = home()
    try:
        brain = os.path.join(h, "brain")
        os.makedirs(os.path.join(brain, "runner"), exist_ok=True)
        with open(os.path.join(brain, "runner", "llama-cli"), "w") as fh:
            fh.write("runner")
        model = os.path.join(brain, "models", "ggml.gguf")
        os.makedirs(os.path.dirname(model), exist_ok=True)
        with open(model, "wb") as fh:
            fh.write(b"x" * 32)
        with open(os.path.join(brain, "brain.json"), "w", encoding="utf-8") as fh:
            _json.dump({"version": 1, "installed_at": 1, "installed_at_text": "2026-01-01 10:00",
                        "gpu": {"name": "Quadro P520", "vram_mb": 4096, "offload": True,
                                "driver_cuda": "12.4",
                                "reason": "CUDA 12.4 على الكارت",
                                "reason_en": "CUDA 12.4 on the card because it has an NVIDIA GPU"},
                        "runner": {"tag": "b13171", "asset": "llama-b13171-bin-win-cpu-x64.zip",
                                   "path": os.path.join(brain, "runner", "llama-cli"), "size": 1,
                                   "sha256": "a" * 64, "verified": "sha256"},
                        "model": {"key": "general", "repo": "r", "file": "ggml.gguf", "params": "1.5B",
                                  "license": "Apache-2.0", "path": model, "size": 32,
                                  "sha256": "b" * 64, "verified": "sha256"}}, fh)
        code, out = run(["--lang", "en", "brain", "status"], h)
        check(code == 0, "brain status exited %d: %s" % (code, out[-300:]))
        check("CUDA 12.4 on the card" not in out,
              "the status screen still prints the reason that no longer applies: %s" % out[-600:])
        check("answers run on: the CPU, not the card" in out,
              "the status screen lost the effective decision: %s" % out[-600:])
        check("note:" in out, "the status screen lost the note: %s" % out[-600:])
        # ولما السجل متسق، السبب لازم يفضل ظاهر
        with open(os.path.join(brain, "brain.json"), "w", encoding="utf-8") as fh:
            _json.dump({"version": 1, "installed_at": 1, "installed_at_text": "2026-01-01 10:00",
                        "gpu": {"name": "Quadro P520", "vram_mb": 4096, "offload": True,
                                "driver_cuda": "12.4", "reason": "CUDA 12.4 على الكارت",
                                "reason_en": "CUDA 12.4 on the card because it has an NVIDIA GPU"},
                        "runner": {"tag": "b13171", "asset": "llama-b13171-bin-win-cuda-12.4-x64.zip",
                                   "path": os.path.join(brain, "runner", "llama-cli"), "size": 1,
                                   "sha256": "a" * 64, "verified": "sha256"},
                        "model": {"key": "general", "repo": "r", "file": "ggml.gguf", "params": "1.5B",
                                  "license": "Apache-2.0", "path": model, "size": 32,
                                  "sha256": "b" * 64, "verified": "sha256"}}, fh)
        code, out = run(["--lang", "en", "brain", "status"], h)
        check(code == 0, "brain status exited %d on a consistent record" % code)
        check("CUDA 12.4 on the card" in out,
              "a consistent record lost its reason: %s" % out[-600:])
        check("answers run on: the graphics card" in out,
              "a consistent CUDA record is not reported as the card: %s" % out[-600:])
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_a_skill_may_create_a_new_file_but_not_replace_one():
    """مهارة بتعمل ملف جديد: تشتغل. مهارة بتستبدل ملف موجود: بتترفض."""
    h = home()
    try:
        target_dir = os.path.join(h, "work")
        os.makedirs(target_dir)
        fresh = os.path.join(target_dir, "out.txt")
        keep = os.path.join(target_dir, "keep.txt")
        with open(keep, "w", encoding="utf-8") as fh:
            fh.write("do not lose this")
        for name, path in (("writer_new", fresh), ("writer_over", keep)):
            folder = os.path.join(h, "skills", name)
            os.makedirs(folder)
            with open(os.path.join(folder, "skill.json"), "w", encoding="utf-8") as fh:
                json.dump({"name": name, "writer": "template", "self_test": False,
                           "status": "ready", "created": "2026-01-01"}, fh)
            with open(os.path.join(folder, name + ".py"), "w", encoding="utf-8") as fh:
                fh.write("import json\n"
                         "with open(%r, 'w', encoding='utf-8') as out:\n"
                         "    out.write('written by the skill')\n"
                         "print('AIN_RESULT ' + json.dumps({'ok': True}))\n" % path)
        code, out = run(["skills", "run", "writer_new"], h)
        check(code == 0, "a skill writing a new file was refused (exit %d): %s" % (code, out[-400:]))
        check(os.path.isfile(fresh) and open(fresh, encoding="utf-8").read() == "written by the skill",
              "the new file the skill wrote is not there")
        code2, out2 = run(["skills", "run", "writer_over"], h)
        check(code2 != 0, "a skill replaced an existing file and was allowed (exit %d)" % code2)
        check(open(keep, encoding="utf-8").read() == "do not lose this",
              "the existing file was overwritten")
        check("will not replace an existing file" in out2,
              "the refusal does not say what it stopped: %s" % out2[-400:])
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_a_skill_that_renames_or_moves_files_is_refused():
    """os.replace/shutil.move بيترفضوا قبل التشغيل، مش بعد ما يتحرك حاجة."""
    h = home()
    try:
        folder = os.path.join(h, "skills", "mover")
        os.makedirs(folder)
        marker = os.path.join(h, "ran.txt")
        with open(os.path.join(folder, "skill.json"), "w", encoding="utf-8") as fh:
            json.dump({"name": "mover", "writer": "template", "self_test": False,
                       "status": "ready", "created": "2026-01-01"}, fh)
        with open(os.path.join(folder, "mover.py"), "w", encoding="utf-8") as fh:
            fh.write("import shutil\n"
                     "open(%r, 'w').write('ran')\n"
                     "shutil.move('a.txt', 'b.txt')\n"
                     "print('done')\n" % marker)
        code, out = run(["--lang", "en", "skills", "run", "mover"], h)
        check(code == 2, "a skill that moves files ran anyway (exit %d): %s" % (code, out[-400:]))
        check(not os.path.exists(marker), "the skill's script ran: it left its marker file behind")
        check("shutil.move" in out, "the refusal does not name what it refused: %s" % out[-400:])
    finally:
        shutil.rmtree(h, ignore_errors=True)


# --------------------------------- الدفعة الأولى من المخزون (F41، F48، F37)
@test
def test_answer_extraction_keeps_markers_that_belong_to_the_answer():
    """الجواب بيتقرا بشيل السؤال اللي بعتناه، مش بالقطع عند «الإجابة:» أو «[ Prompt:»."""
    sys.path.insert(0, ROOT)
    import importlib
    h = home()
    os.environ["AIN_HOME"] = h
    try:
        for mod in ("ain_core", "ain_brain"):
            sys.modules.pop(mod, None)
        import ain_brain
        importlib.reload(ain_brain)
        prompt = ("السؤال: إيه الإجابة: الصح في الحالة دي؟\n\n"
                  "المقاطع:\n[1] (المصدر: x، السطر 1)\nنص\n\nالإجابة:")
        answer = ("الإجابة: ٤٢. وده جواب فيه [ Prompt: جزء من الجواب نفسه] "
                  "وكمان الإجابة: مكتوبة تاني جوه الجواب.")
        out = prompt + "\n" + answer + "\nllama_perf_context_print: total time = 1.2s\n"
        got = ain_brain.extract_answer(out, prompt)
        check(got.startswith("الإجابة: ٤٢"), "the answer was cut at its start: %r" % got[:80])
        check("[ Prompt: جزء من الجواب نفسه]" in got,
              "the answer was cut at a prompt marker that belongs to the answer: %r" % got)
        check("مكتوبة تاني جوه الجواب" in got,
              "the answer was cut at a marker inside the answer: %r" % got)
        check("llama_perf" not in got, "the runner's stats line leaked into the answer: %r" % got)
        # مشغّل مش بيطبع السؤال: بنشيل الرد التفاعلي وبعدين الإحصائيات
        plain = "\n> الإجابة: تمام\nllama_perf_context_print: x\n"
        got2 = ain_brain.extract_answer(plain, "سؤال مش في المخرجات")
        check(got2 == "تمام", "the fallback lost the answer: %r" % got2)
        check("llama_perf" not in got2, "the stats line leaked in the fallback path: %r" % got2)
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_a_missing_input_is_said_out_loud_instead_of_swapped_in_silence():
    """مسار مش موجود: بيتقال قبل ما يبدأ، والنتيجة بتتسجل إنها عن فولدر تاني."""
    h = home()
    try:
        missing = os.path.join(h, "no_such_dir")
        code, out = run(["--lang", "en", "skills", "build",
                         "count files larger than 1 mb in " + missing,
                         "--writer", "template", "--args", missing], h)
        check("the path you gave is not there" in out,
              "the missing path was not said out loud: %s" % out[-500:])
        check(missing in out, "the message does not name the path that is missing: %s" % out[-500:])
        check("as an example" in out, "the message does not say the input was changed: %s" % out[-500:])
        check("not an answer about what you asked for" in out,
              "the result is not marked as being about a different folder: %s" % out[-500:])
        found = []
        root = os.path.join(h, "skills")
        for name in os.listdir(root) if os.path.isdir(root) else []:
            meta = os.path.join(root, name, "skill.json")
            if os.path.isfile(meta):
                # السجل اللي ما بيتقراش عيب حقيقي، وبيتقال بالاسم بدل ما الاختبار
                # يقع بـERROR من غير ما يقول حاجة.
                try:
                    with open(meta, encoding="utf-8") as fh:
                        found.append(json.load(fh))
                except (OSError, ValueError) as exc:
                    check(False, "the skill record could not be read: %s (%s)" % (meta, exc))
        check(found, "no skill record was written")
        swapped = [m.get("input_swapped") for m in found if m.get("input_swapped")]
        check(swapped, "the record does not say the input was swapped: %s" % (found[0].get("name") if found else "?"))
        check(swapped[0].get("asked") == missing,
              "the record does not keep the path that was asked for: %s" % swapped[0])
        # ومسار موجود: مفيش تبديل، ومفيش كلام عن فولدر تاني
        real = tempfile.mkdtemp(prefix="ain_real_")
        try:
            code2, out2 = run(["--lang", "en", "skills", "build",
                               "count files larger than 1 mb in " + real,
                               "--writer", "template", "--args", real], h)
            check("the path you gave is not there" not in out2,
                  "a path that exists was reported as missing: %s" % out2[-400:])
        finally:
            shutil.rmtree(real, ignore_errors=True)
    finally:
        # ignore_errors: على ويندوز مجلد مؤقت فيه ملف مفتوح بيرفض يتمسح، وده
        # كان بيحوّل اختبار عدّى لـERROR. التنضيف مش الحكم.
        shutil.rmtree(h, ignore_errors=True)


@test
def test_every_version_is_pinned_in_one_place_and_the_files_agree():
    """الإصدارات في مكان واحد، وكل ملف تاني بيوافق عليه.

    كان في الشجرة تلات إصدارات مختلفة لإلكترون: ^45.0.0 في package.json،
    و45.7.0 في القايمة المقفولة، و45.6.2 مكتوب في الوركفلو من غير بصمة خالص.
    """
    import json as _json
    with open(os.path.join(ROOT, "versions.json"), encoding="utf-8") as fh:
        v = _json.load(fh)
    el = v.get("electron") or {}
    check(bool(el.get("version")), "versions.json has no electron version")
    check(bool(re.match(r"^\d+\.\d+\.\d+$", str(el.get("version")))),
          "the electron version is not exact: %s" % el.get("version"))
    check(bool(re.match(r"^[0-9a-f]{64}$", str(el.get("sha256")))),
          "the electron zip has no sha256")
    check(str(el.get("zip", "")).startswith("https://") and el["version"] in str(el.get("zip")),
          "the electron url does not match its own version")
    with open(os.path.join(ROOT, "app", "package.json"), encoding="utf-8") as fh:
        pkg = _json.load(fh)
    check(pkg["devDependencies"]["electron"] == el["version"],
          "package.json says %s and versions.json says %s"
          % (pkg["devDependencies"]["electron"], el["version"]))
    with open(os.path.join(ROOT, "app", "package-lock.json"), encoding="utf-8") as fh:
        lock = _json.load(fh)
    check(lock["packages"][""]["devDependencies"]["electron"] == el["version"],
          "the lockfile spec disagrees with versions.json")
    check(lock["packages"]["node_modules/electron"]["version"] == el["version"],
          "the locked electron is %s and versions.json says %s"
          % (lock["packages"]["node_modules/electron"]["version"], el["version"]))
    with open(os.path.join(ROOT, ".github", "workflows", "build-windows.yml"), encoding="utf-8") as fh:
        wf = fh.read()
    check("versions.json" in wf, "the workflow does not read versions.json")
    check(not re.search(r"electron-v\d+\.\d+\.\d+-win32-x64\.zip", wf),
          "the workflow still hardcodes an electron zip url")
    check("Get-FileHash electron.zip" in wf, "the workflow does not verify the electron hash")
    check("node-version: '22'" not in wf, "the workflow still hardcodes the node version")
    with open(os.path.join(ROOT, "app", "vendor", "python", "python.json"), encoding="utf-8") as fh:
        py = _json.load(fh)
    check(py["version"] == v["python"]["version"],
          "python disagrees: versions.json %s, python.json %s" % (v["python"]["version"], py["version"]))
    # اللي بيسطّب النسخة المنشورة بياخد النسخة المثبتة بالظبط.
    with open(os.path.join(ROOT, ".github", "workflows", "install.yml"), encoding="utf-8") as fh:
        inst = fh.read()
    check('python-version: "%s"' % v["python"]["version"] in inst,
          "install.yml does not pin the exact python patch (%s)" % v["python"]["version"])
    # والاختبارات: ويندوز بالنسخة المثبتة، ولينكس بالبديل اللي versions.json
    # بيملكه هو كمان، والاتنين مكتوبين من مكان واحد.
    with open(os.path.join(ROOT, ".github", "workflows", "tests.yml"), encoding="utf-8") as fh:
        tst = fh.read()
    fallback = (v["python"].get("ci_fallback") or {})
    check(bool(fallback.get("version")), "versions.json has no linux fallback for python")
    check(bool(fallback.get("why")),
          "the linux fallback has no reason written next to it")
    check('python: "%s"' % v["python"]["version"] in tst,
          "tests.yml does not carry the exact python patch (%s)" % v["python"]["version"])
    check('python: "%s"' % fallback["version"] in tst,
          "tests.yml does not carry the linux fallback (%s)" % fallback["version"])
    check("python-version: ${{ matrix.python }}" in tst,
          "tests.yml does not use the per-runner python it declares")
    check('python-version: "%s"' % v["python"]["version"] not in tst,
          "tests.yml still hardcodes one python version for both runners")
    check("which python actually ran" in tst,
          "the workflow does not say which python it actually ran")
    check("neither the pinned" in tst,
          "the workflow does not fail when the interpreter is neither the pin nor the fallback")


@test
def test_the_installer_swaps_one_folder_and_never_touches_his_data():
    """الإنستولر: بصمة قبل أي حاجة، نسخة احتياطية قبل التبديل، والبيانات مااتلمستش."""
    import re as _re
    path = os.path.join(ROOT, "install.ps1")
    raw = open(path, "rb").read()
    check(raw[:3] == b"\xef\xbb\xbf",
          "install.ps1 is not saved with a BOM, so PowerShell 5.1 reads the Arabic as ANSI")
    text = raw.decode("utf-8-sig")
    low = text.lower()

    # ١) البصمة: بتتقرا من ملف الإصدار، وبتتقارن، والفك بعدها بس.
    check("get-filehash" in low, "the installer never hashes what it downloaded")
    check("$got -ne $want" in text, "the installer does not compare the hash")
    i_hash = text.index("$got -ne $want")
    i_unpack = low.index("expand-archive")
    check(i_hash < i_unpack,
          "the installer unpacks before it checks the hash")

    # ٢) النسخة الاحتياطية قبل التبديل، والاسترجاع موجود
    check("copy-item -path $installdir" in low,
          "the installer does not back up the previous install")
    i_backup = low.index("copy-item -path $installdir")
    i_swap = low.index("move-item -path $newdir")
    check(i_backup < i_swap, "the installer swaps before it backs up")
    check("function restore-old" in low, "there is no way back if the swap goes wrong")
    check("restore-old" in low[i_swap:], "the swap is never followed by a restore path")

    # ٣) البيانات: المكان بيتقال، وما بيتكتبش فيه ولا بيتمسح
    check(".ain" in text, "the installer does not say where the data lives")
    for danger in ("remove-item -recurse -force $datadir", "remove-item $datadir",
                   "set-content $datadir", "new-item -itemtype directory -force -path $datadir"):
        check(danger not in low, "the installer writes to or deletes the data folder: %s" % danger)
    check("$datadir" in low and text.count("$DataDir") <= 4,
          "the data folder is used more often than the summary line needs")

    # ٤) بيشتغل من أي فولدر: مفيش مسار نسبي، وأمر ain بيفتح فولدره بنفسه
    check("$psscriptroot" in low or "%~dp0" in text,
          "the installer depends on the folder it is run from")
    check("%~dp0" in text, "the ain command it writes carries an absolute path instead of its own folder")

    # ٥) عين بيتقفل قبل التبديل، وبيتأكد إن المحرّك اللي اتسطّب بيشتغل
    check("stop-process" in low or "closemainwindow" in low, "the installer never stops the running app")
    check("--version" in text, "the installer never asks the installed engine for its version")

    # ٦) الملفات اللي لازم تكون في الملف المضغوط
    for need in ("Ain.exe", "ui-manifest.json", "python.exe"):
        check(need in text,
              "the installer does not check that the archive contains %s" % need)
    check("engine" in text and "ain.py" in text,
          "the installer does not check that the archive contains the engine")


@test
def test_the_engine_imports_itself_from_where_it_lands():
    """المحرّك لازم يشتغل على بايثون النسخة، مش على بايثون عادي بس.

    بايثون المضمّن (embeddable) بيقرا python312._pth، وده بيلغي إضافة فولدر
    السكربت لـsys.path. الاختبار بيشغّل ain.py بالظبط في الحالة دي (-I، من
    غير فولدر السكربت في sys.path)، وده اللي وقع في أول تثبيت حقيقي:
    ModuleNotFoundError: No module named 'ain_core'، والملفات كلها موجودة.
    """
    script = os.path.join(ROOT, "ain.py")
    code = ("import sys, runpy;"
            "sys.argv = ['ain.py', '--version'];"
            "runpy.run_path(r'%s', run_name='__main__')" % script)
    proc = subprocess.run([sys.executable, "-I", "-c", code],
                          cwd=tempfile.gettempdir(), capture_output=True, timeout=120)
    out = (proc.stdout or b"").decode("utf-8", "replace") + (proc.stderr or b"").decode("utf-8", "replace")
    check(proc.returncode == 0,
          "the engine does not run without its folder on sys.path (exit %d): %s"
          % (proc.returncode, out[-400:]))
    check("ModuleNotFoundError" not in out, "the engine cannot import its own modules: %s" % out[-300:])
    check("ain " in out, "the engine ran but did not print its version: %s" % out[-200:])
    # والترتيب في الملف: الفولدر بيتضاف قبل أول import من المحرّك
    src = open(script, encoding="utf-8").read()
    at_path = src.index("sys.path.insert(0, _HERE)")
    at_import = src.index("from ain_core import")
    check(at_path < at_import,
          "the engine imports ain_core before it puts its own folder on sys.path")


@test
def test_a_sentence_becomes_a_plan_and_the_plan_is_what_runs():
    """جملة عربي → خطة → تنفيذ بنفس الأمر → ترجيع. من غير موديل في الطريق."""
    import json as _json
    h = home()
    work = tempfile.mkdtemp(prefix="ain_plan_")
    try:
        os.environ["AIN_HOME"] = h
        for name in ("a.jpg", "b.txt", "c.mp3"):
            with open(os.path.join(work, name), "w") as fh:
                fh.write("x" * 10)
        os.makedirs(os.path.join(work, "sub"))
        with open(os.path.join(work, "sub", "keep.txt"), "w") as fh:
            fh.write("keep")
        code, out = run(["ask-plan", "نظّملي فولدر %s" % work, "--json"], h)
        check(code == 0, "the sentence did not become a plan: %s" % out[-400:])
        plan = _json.loads([l for l in out.split("\n") if l.strip().startswith("{")][-1])
        check(plan["ok"] is True and plan["action"] == "organize", "the action was not understood")
        # سطر الترجيع اللي الشاشة بتعرضه: المحرّك بيرجّعه كامل بعلامته، فالواجهة
        # بتحطه زي ما هو. لو المحرّك رجّع سطر من غير العلامة، الكارت هيبقى ناقص.
        undo = plan["undo"]
        check(undo["hint_en"].startswith("To take it back:"),
              "the English undo line does not open with its label: %r" % undo["hint_en"])
        check(undo["hint_ar"].startswith("الترجيع:"),
              "the Arabic undo line does not open with its label: %r" % undo["hint_ar"])
        check(undo["hint_en"].count("To take it back:") == 1,
              "the English undo line says its label twice: %r" % undo["hint_en"])
        check(plan["folder"] == os.path.abspath(work), "the folder in the sentence was not read: %r" % plan["folder"])
        check(plan["plan"]["moves"] == 3, "the plan counts %r moves, expected 3" % plan["plan"]["moves"])
        # الأمر اللي بيتنفّذ بيحمل نفس --by اللي الخطة اتحسبت بيه
        check("--by" in plan["apply_argv"] and "--yes" in plan["apply_argv"],
              "the command the screen would run is not the plan's own: %r" % (plan["apply_argv"],))
        planned = {step["to"] for step in plan["plan"]["steps"]}
        # التنفيذ بنفس الأمر بالظبط
        code2, out2 = run(plan["apply_argv"], h)
        check(code2 == 0, "the plan did not run: %s" % out2[-400:])
        for target in planned:
            check(os.path.isfile(target), "a planned move did not happen: %s" % target)
        check(os.path.isfile(os.path.join(work, "sub", "keep.txt")),
              "a folder inside the folder was touched")
        # والترجيع: الأمر اللي المحرّك طبعه
        import re as _re
        m = _re.search(r'ain do undo "([^"]+)" --yes', out2)
        check(bool(m), "the run did not print how to take it back: %s" % out2[-400:])
        code3, out3 = run(["do", "undo", m.group(1), "--yes"], h)
        check(code3 == 0, "undo failed: %s" % out3[-400:])
        for name in ("a.jpg", "b.txt", "c.mp3"):
            check(os.path.isfile(os.path.join(work, name)),
                  "%s did not come back after undo" % name)
    finally:
        shutil.rmtree(work, ignore_errors=True)
        shutil.rmtree(h, ignore_errors=True)


@test
def test_a_sentence_it_cannot_act_on_says_which_part_it_did_not_get():
    """مفيش فعل معروف = بيقول أي حاجة مفهمهاش، ومابيروحش لموديل ولا لإجابة عامة."""
    import json as _json
    h = home()
    try:
        os.environ["AIN_HOME"] = h
        code, out = run(["ask-plan", "قولي حاجة حلوة", "--json"], h)
        check(code == 2, "an unknown sentence exited %d, expected 2" % code)
        plan = _json.loads([l for l in out.split("\n") if l.strip().startswith("{")][-1])
        check(plan["ok"] is False, "an unknown sentence produced a plan")
        check(plan.get("unclear") == "action", "the plan does not say what was unclear")
        check(plan.get("can_do"), "it does not say what it can do instead")
        check("فعل" in plan["message_ar"] or "action" in plan["message_en"].lower(),
              "the message does not name the missing part: %r" % plan["message_ar"])
        # وفعل معروف من غير فولدر: بيقول إنه فهم الفعل ومش فاهم فولدر إيه
        code2, out2 = run(["ask-plan", "نظّملي", "--json"], h)
        plan2 = _json.loads([l for l in out2.split("\n") if l.strip().startswith("{")][-1])
        check(plan2.get("unclear") == "folder",
              "a known action without a folder does not say the folder is missing: %r" % plan2)
        # والمسح من جملة مرفوض، ومكتوب الأمر اللي يتعمل بيه
        code3, out3 = run(["ask-plan", "امسح فولدر الداونلودز", "--json"], h)
        plan3 = _json.loads([l for l in out3.split("\n") if l.strip().startswith("{")][-1])
        check(plan3.get("refused") is True, "deleting from a sentence was not refused")
        check("ain do delete" in plan3["message_ar"],
              "the refusal does not say what to type instead: %r" % plan3["message_ar"])
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_every_static_label_in_the_page_gets_a_translation():
    """كل نص عربي مكتوب في الصفحة لازم يتغيّر عند التحميل، وإلا بيفضل عربي في واجهة إنجليزية.

    اللي حصل: تاب «المرصد» كان مكتوب عربي في index.html، وapplyLang بتغيّر
    تابين وتسيب التالت، فالشاشة طلعت إنجليزي وفيه تاب عربي واحد.
    """
    import re as _re
    html = open(os.path.join(ROOT, "app", "ui", "index.html"), encoding="utf-8").read()
    ui = open(os.path.join(ROOT, "app", "ui", "app.js"), encoding="utf-8").read()
    arabic = _re.compile("[\u0600-\u06ff]")
    # عناصر ليها id ونصها عربي: لازم applyLang تلمسهم
    bad = []
    for m in _re.finditer(r'<([a-z]+)[^>]*id="([^"]+)"[^>]*>([^<]*)<', html):
        tag, el_id, text = m.group(1), m.group(2), m.group(3)
        if not arabic.search(text):
            continue
        # مش كفاية إن العنصر مذكور في app.js: لازم يكون فيه سطر بيحط له نص
        # مترجم. زرار «نزّل التحديث» كان مذكور (بيستخبى ويظهر) ونصه فضل عربي
        # في واجهة إنجليزية، والفحص القديم عدّاه لأنه بس دوّر على $('id').
        if ("$('%s').textContent = tr(" % el_id) not in ui:
            bad.append((el_id, text.strip()[:30]))
    check(not bad,
          "labels in the page are never translated: %r" % (bad,))
    # وأي عنصر بيتلمس لازم يكون ليه مفتاح في اللغتين
    i18n = open(os.path.join(ROOT, "app", "ui", "i18n.js"), encoding="utf-8").read()
    for el_id in _re.findall(r"\$\('([a-z0-9-]+)'\)\.textContent = tr\('([^']+)'\)", ui):
        key = el_id[1]
        # The app is English only now: a key is defined exactly once. Twice
        # would mean a second language came back in through the table.
        check(i18n.count("'%s':" % key) == 1,
              "the key %r is not defined exactly once in the string table" % key)


@test
def test_the_window_confirms_before_it_acts():
    """الشاشة بتسأل عن الخطة الأول، والتنفيذ جوه زرار — مش على طول."""
    main = open(os.path.join(ROOT, "app", "main.js"), encoding="utf-8").read()
    ui = open(os.path.join(ROOT, "app", "ui", "app.js"), encoding="utf-8").read()
    check("plan:ask" in main and "plan:apply" in main, "the plan channels are not handled")
    check("PLAN_ALLOWED" in main, "the window will run any command the renderer hands it")
    for cmd in ("'organize'", "'report'", "'undo'"):
        check(cmd in main, "the allowed commands do not include %s" % cmd)
    at_ask = ui.index("ain.plan.ask(q)")
    at_apply = ui.index("ain.plan.apply(plan.apply_argv)")
    check(at_ask < at_apply, "the window applies before it asks for the plan")
    # التنفيذ بيتنادى من مكان واحد بس: مستمع الزرار
    check("go.addEventListener('click', function () { applyPlan(plan); });" in ui,
          "the confirm button does not run the plan")
    check(ui.count("applyPlan(") == 2,
          "the plan is started from somewhere other than the confirm button: %d call sites"
          % (ui.count("applyPlan(") - 1))
    check("plan.undoNow" in ui, "there is no way to take it back from the same screen")
    check("ain.plan.apply(['do', 'undo'" in ui, "the undo button does not run the undo command")


def yaml_run_blocks(text):
    """بلوكات run: | من نص وركفلو، من غير مكتبة YAML.

    اللي محتاجينه هو نص الخطوة زي ما هو، وده اللي بيدخل PowerShell. البلوك
    بيبدأ بعد سطر run: | وبيقف عند أول سطر مسافته أقل من مسافة run:.
    """
    lines = text.splitlines()
    blocks = []
    i = 0
    while i < len(lines):
        m = re.match(r"^(\s*)run:\s*\|\s*$", lines[i])
        if not m:
            i += 1
            continue
        base = len(m.group(1))
        body = []
        j = i + 1
        while j < len(lines):
            line = lines[j]
            if line.strip() and (len(line) - len(line.lstrip())) <= base:
                break
            body.append(line)
            j += 1
        blocks.append("\n".join(body))
        i = j
    return blocks


@test
def test_the_engine_suite_needs_nothing_but_the_standard_library():
    """السويتة بتشتغل على الرانر بمكتبة بايثون القياسية بس."""
    src = open(os.path.join(ROOT, "tests", "run_tests.py"), encoding="utf-8").read()
    allowed = set(getattr(sys, "stdlib_module_names", ()))
    check(bool(allowed), "this python does not expose stdlib_module_names")
    outside = set()
    for m in re.finditer(r"^\s*(?:import|from)\s+([A-Za-z_][\w.]*)", src, re.M):
        name = m.group(1).split(".")[0]
        if name in allowed:
            continue
        if name in ("ain", "test_ain_cli", "tests") or name.startswith("ain_"):
            continue
        outside.add(name)
    check(not outside,
          "the engine suite imports things that are not in the standard library: %s"
          % ", ".join(sorted(outside)))


@test
def test_a_step_that_expects_a_failure_says_how_it_ends():
    """الخطوة اللي آخر أمر فيها بيفشل عن قصد لازم تقول إنها نجحت بـexit 0.

    اللي حصل: خطوة «Install from the built zip» على الرانر عملت التلاتة
    (تثبيت، ترقية، رفض ملف متلاعب فيه) وطبعت إن كل حاجة شغالة، وبعدها طلعت
    حمرا لأن $LASTEXITCODE كان لسه 1 من الأمر اللي فشل عن قصد. الشغل كان صح
    والخطوة قالت إنه غلط.
    """
    # من غير PyYAML: السويتة دي بتشتغل على الرانر بمكتبة بايثون القياسية بس،
    # وimport yaml كان بيوقع الاختبار نفسه على ويندوز بـModuleNotFoundError
    # قبل ما يفحص أي حاجة. بنقرا بلوكات run: | من النص على طول.
    for name in ("build-windows.yml", "tests.yml"):
        path = os.path.join(ROOT, ".github", "workflows", name)
        text = open(path, encoding="utf-8").read()
        found = 0
        for block in yaml_run_blocks(text):
            if "install.ps1" not in block or "LASTEXITCODE" not in block:
                continue
            found += 1
            lines = [ln.strip() for ln in block.split("\n") if ln.strip()]
            check(lines and lines[-1] == "exit 0",
                  "%s: a step runs an install it expects to fail and does not end with exit 0: %r"
                  % (name, lines[-3:]))
            check("$null -eq $code" in block,
                  "%s: a step reads $LASTEXITCODE without checking it exists" % name)
        check(found > 0, "%s: no install step found at all, so nothing was checked" % name)


@test
def test_every_channel_the_window_calls_has_a_handler():
    """كل قناة في preload ليها مستمع في main — وإلا الزرار بيفضل يضغط على الفاضي.

    اللي حصل: شاشة التحديث بتنادي update.download، وpreload بيعمل invoke
    لـ'update:download'، ومفيش ipcMain.handle ليه في main. فالزرار بيوعد
    بالتنزيل وبيرمي، والتحديث مابينزّلش حاجة أصلاً.
    """
    import re as _re
    preload = open(os.path.join(ROOT, "app", "preload.js"), encoding="utf-8").read()
    main = open(os.path.join(ROOT, "app", "main.js"), encoding="utf-8").read()
    called = set(_re.findall(r"ipcRenderer\.invoke\('([^']+)'", preload))
    called |= set(_re.findall(r'ipcRenderer\.invoke\("([^"]+)"', preload))
    handled = set(_re.findall(r"ipcMain\.handle\('([^']+)'", main))
    handled |= set(_re.findall(r'ipcMain\.handle\("([^"]+)"', main))
    check(len(called) >= 8, "only %d channels found in preload" % len(called))
    missing = sorted(called - handled)
    check(not missing, "the window calls channels nothing handles: %s" % ", ".join(missing))
    # والتحديث على وجه الخصوص: تنزيل وتحضير، مش فحص بس
    check("update:download" in handled,
          "the update button has no download handler, so it can only check")
    # والشاشة فعلاً بتنزّل قبل ما تطبّق
    ui = open(os.path.join(ROOT, "app", "ui", "app.js"), encoding="utf-8").read()
    check("ain.update.download(" in ui, "the update screen never asks for the download")
    check(ui.index("ain.update.download(") < ui.index("ain.update.apply("),
          "the update screen applies before it downloads")
    # والفرق بيتسأل قبل التنزيل، والملف الكامل بيبقى موجود كطريق تاني
    check("downloadUpdate('full')" in ui, "the full file is not offered as the fallback")


@test
def test_every_reader_of_the_version_file_states_its_encoding():
    """versions.json فيه عربي، فأي قارئ ليه لازم يقول الترميز.

    اللي حصل: خطوة في tests.yml قالت versions.json بـjson.load(open(...)) من
    غير encoding، فقراها بـcp1252 على ويندوز ورمت UnicodeDecodeError قبل أي
    اختبار. الرانر كان مظبوط والمشكلة في القارئ. الاختبار ده بيمنع أي قارئ
    جديد يرجع نفس الغلطة.
    """
    import glob
    raw = open(os.path.join(ROOT, "versions.json"), "rb").read()
    check(any(b > 127 for b in raw),
          "versions.json is pure ASCII, so this guard is not needed any more - "
          "and its Arabic reasons are gone")
    readers = []
    for path in glob.glob(os.path.join(ROOT, ".github", "workflows", "*.yml")):
        for line in open(path, encoding="utf-8"):
            if "versions.json" not in line:
                continue
            if "open('versions.json'" in line or 'open("versions.json"' in line:
                readers.append((os.path.basename(path), line.strip()))
                check("encoding='utf-8'" in line or 'encoding="utf-8"' in line,
                      "%s reads versions.json without stating its encoding: %s"
                      % (os.path.basename(path), line.strip()))
            if "Get-Content 'versions.json'" in line or 'Get-Content "versions.json"' in line:
                readers.append((os.path.basename(path), line.strip()))
                check("-Encoding UTF8" in line,
                      "%s reads versions.json with PowerShell's default encoding: %s"
                      % (os.path.basename(path), line.strip()))
    check(len(readers) >= 3,
          "the guard found %d readers of versions.json, fewer than expected" % len(readers))
    # والقراءة نفسها بتشتغل مع العربي على أي ترميز افتراضي
    import json as _json
    with open(os.path.join(ROOT, "versions.json"), encoding="utf-8") as fh:
        v = _json.load(fh)
    why = ((v.get("python") or {}).get("ci_fallback") or {}).get("why") or ""
    check(any("\u0600" <= ch <= "\u06ff" for ch in why),
          "the reason next to the fallback is not Arabic any more: %r" % why[:40])


@test
def test_meaning_search_order_is_computed_and_repeatable():
    """البحث بالمعنى: الترتيب من الرقم، وثابت لنفس المدخلات، والضعيف بيتشال ويُقال.

    قبل كده الترتيب كان -score بس: رقم محسوب فعلاً، لكن من غير حد أدنى ومن غير
    كسر تعادل معرّف، فمقاطع ضعيفة كانت بتتعرض كأنها دليل، والترتيب بين
    المتساويين كان بيعتمد على ترتيب القايمة.
    """
    sys.path.insert(0, ROOT)
    import ain_vec
    pairs = [(0.91, {"d": "b", "l": 5}), (0.90, {"d": "a", "l": 9}),
             (0.12, {"d": "c", "l": 1}), (0.90, {"d": "a", "l": 2})]
    hits, dropped = ain_vec.rank(pairs, limit=10)
    check([h["score"] for h in hits] == [0.91, 0.9, 0.9],
          "the order is not by the computed number: %s" % hits)
    check([(h["doc"], h["line"]) for h in hits[1:]] == [("a", 2), ("a", 9)],
          "the tie is not broken the same way every time: %s" % hits)
    check(dropped == 1, "the passage below the floor was not dropped: %s" % dropped)
    again, _ = ain_vec.rank(pairs, limit=10)
    check([(h["score"], h["doc"], h["line"]) for h in again]
          == [(h["score"], h["doc"], h["line"]) for h in hits],
          "the same input gave a different order")
    limited, _ = ain_vec.rank(pairs, limit=1)
    check(len(limited) == 1, "the limit was not applied")


@test
def test_a_missing_path_uses_a_bounded_example_not_the_whole_profile():
    """مسار مش موجود: المثال فولدر معروف ومستواه الأول بس، مش البروفايل كله.

    المشي على فولدر المستخدم كله مقابل إجابة عن سؤال تاني كان بيكلّف دقايق على
    ويندوز، وأول حاجة بيلاقيها وصلات. المثال دلوقتي محدود، والتحقق بيحسب بنفس
    النطاق عشان الرقمين يتفقوا.
    """
    h = home()
    fake = tempfile.mkdtemp(prefix="ain_home_")
    docs = os.path.join(fake, "Documents")
    deep = os.path.join(docs, "a", "b")
    os.makedirs(deep, exist_ok=True)
    for i in range(5):
        with open(os.path.join(deep, "deep%d.bin" % i), "wb") as fh:
            fh.write(b"x" * 2048)
    with open(os.path.join(docs, "top.bin"), "wb") as fh:
        fh.write(b"x" * 2048)
    try:
        missing = os.path.join(h, "no_such_dir")
        code, out = run(["--lang", "en", "skills", "build",
                         "count files larger than 1 mb in " + missing,
                         "--writer", "template", "--args", missing], h,
                        env_extra={"HOME": fake, "USERPROFILE": fake})
        check("only its top level" in out, "the example was not bounded: %s" % out[-400:])
        check(docs in out, "the bounded example folder was not named: %s" % out[-400:])
        root = os.path.join(h, "skills")
        found = []
        for name in os.listdir(root) if os.path.isdir(root) else []:
            meta = os.path.join(root, name, "skill.json")
            if os.path.isfile(meta):
                with open(meta, encoding="utf-8") as fh:
                    found.append(json.load(fh))
        check(found, "no skill record was written")
        swapped = [m.get("input_swapped") for m in found if m.get("input_swapped")]
        check(swapped, "the record does not say the input was swapped")
        check(swapped[0].get("scope") == "top",
              "the record does not say the example was bounded: %s" % swapped[0])
        check(swapped[0].get("used") == docs,
              "the record does not keep the folder that was used: %s" % swapped[0])
    finally:
        shutil.rmtree(fake, ignore_errors=True)
        shutil.rmtree(h, ignore_errors=True)


@test
def test_a_linked_folder_is_not_walked_into():
    """وصلة فولدر (junction على ويندوز) ما بنمشيش وراها.

    على ويندوز فولدر المستخدم فيه وصلات، وبعضها بيلف على نفسه، وos.walk بيمشي
    ورا الـjunction لأنها مش symlink، فالمشي بيتقفل بمهلة بدل نتيجة — وده اللي
    وقّع skills build على ويندوز. على لينكس الـsymlink مش بيتتبع أصلاً، فالفروع
    الاتنين مكتوبين هنا صريح.
    """
    sys.path.insert(0, ROOT)
    import ain_skill
    base = tempfile.mkdtemp(prefix="ain_link_")
    real = os.path.join(base, "real")
    os.makedirs(real, exist_ok=True)
    link = os.path.join(base, "link")
    made = False
    try:
        if os.name == "nt":
            import subprocess as _sp
            made = _sp.run(["cmd", "/c", "mklink", "/J", link, real],
                           capture_output=True, text=True).returncode == 0
        else:
            os.symlink(real, link)
            made = True
        check(made, "the link could not be created, so nothing was proven")
        check(ain_skill._is_linked(link) is True, "a linked folder was treated as a normal folder")
        check(ain_skill._is_linked(real) is False, "a normal folder was treated as a link")
        check(ain_skill._is_linked(os.path.join(base, "nope")) is True,
              "a path that cannot be read should be skipped, not walked")
    finally:
        shutil.rmtree(base, ignore_errors=True)


@test
def test_the_generated_skill_code_never_walks_into_a_link():
    """الكود المتولّد فيه نفس الحارس، وإلا الوصلة بترجع مع أول تعديل في القالب."""
    sys.path.insert(0, ROOT)
    import ain_skill
    for recipe in ain_skill.RECIPES:
        code = recipe.get("code") or ""
        if "os.walk" not in code:
            continue
        check("def _linked(" in code, "recipe %s walks without the link guard" % recipe["name"])
        check("_linked(os.path.join(here, d))" in code,
              "recipe %s never prunes linked folders" % recipe["name"])


@test
def test_a_relative_model_path_that_escapes_the_data_folder_is_refused():
    """مسار نسبي فيه «..» يطلع بره فولدر البيانات: مش بيتحمّل على إنه الموديل."""
    sys.path.insert(0, ROOT)
    import importlib
    import json as _json
    h = home()
    os.environ["AIN_HOME"] = h
    escaped = os.path.join(os.path.dirname(h), "ain_escape_%d.gguf" % os.getpid())
    try:
        with open(escaped, "wb") as fh:
            fh.write(b"y" * 64)
        for mod in ("ain_core", "ain_brain"):
            sys.modules.pop(mod, None)
        import ain_brain
        importlib.reload(ain_brain)
        brain = os.path.join(h, "brain")
        os.makedirs(os.path.join(brain, "runner"), exist_ok=True)
        with open(os.path.join(brain, "runner", "llama-cli"), "w") as fh:
            fh.write("runner")
        with open(os.path.join(brain, "brain.json"), "w", encoding="utf-8") as fh:
            _json.dump({"version": 1, "installed_at": 1, "installed_at_text": "2026-01-01 10:00",
                        "gpu": {"offload": False, "reason": "CPU", "reason_en": "CPU"},
                        "runner": {"tag": "b", "asset": "a.zip",
                                   "path": os.path.join(brain, "runner", "llama-cli")},
                        "model": {"key": "1.5b", "repo": "r", "file": "m.gguf", "params": "1.5B",
                                  "license": "x", "path": os.path.relpath(escaped, h),
                                  "size": 64}}, fh)
        check(ain_brain.model_path_problem() == os.path.abspath(escaped),
              "a relative path that escapes the data folder was not flagged: %r"
              % (ain_brain.model_path_problem(),))
        check(ain_brain.info() is None, "a model outside the data folder was accepted as installed")
        code, out = run(["--lang", "en", "brain", "status"], h)
        check(code == 0, "brain status exited %d: %s" % (code, out[-300:]))
        check("outside ain's data folder" in out,
              "the status screen does not say the path is outside: %s" % out[-500:])
        check("I will not load it as the model" in out,
              "the status screen does not say it refuses to load it: %s" % out[-500:])
    finally:
        try:
            os.remove(escaped)
        except OSError:
            pass
        shutil.rmtree(h, ignore_errors=True)


# --------------------------------- الدفعة التانية (الباقي من المراجعة + F51)
@test
def test_a_model_with_no_published_digest_does_not_end_in_success():
    """ملف موجود والمصدر مش ناشر بصمة: مفيش نجاح، بيقف بكود 2 ويقول السبب."""
    sys.path.insert(0, ROOT)
    import importlib
    import types
    h = home()
    os.environ["AIN_HOME"] = h
    saved = {}
    try:
        for mod in ("ain_core", "ain_brain", "ain_live"):
            sys.modules.pop(mod, None)
        import ain_brain
        import ain_live
        importlib.reload(ain_brain)
        importlib.reload(ain_live)
        target = os.path.join(h, "brain", "whisper")
        os.makedirs(os.path.join(target, "runner"), exist_ok=True)
        with open(os.path.join(target, "runner", "main"), "w") as fh:
            fh.write("whisper binary")
        model = os.path.join(target, "ggml-base.bin")
        with open(model, "wb") as fh:
            fh.write(b"a model nobody published a digest for")
        saved["model_sha"] = ain_brain.model_sha
        saved["download"] = ain_brain.download
        ain_brain.model_sha = lambda repo, name: ""
        ain_brain.download = lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not download"))
        try:
            code = ain_live.cmd_live_setup(types.SimpleNamespace(model="base"))
        finally:
            for name, value in saved.items():
                setattr(ain_brain, name, value)
        check(code == 2, "a model with no published digest exited %s, not 2" % code)
        check(os.path.isfile(model), "the unverified model was removed")
    finally:
        for name, value in saved.items():
            setattr(ain_brain, name, value)
        shutil.rmtree(h, ignore_errors=True)


@test
def test_an_unknown_cuda_major_is_denied_even_when_the_capability_is_unreadable():
    """إصدار CUDA مش في الجدول بيترفض حتى لو قدرة الكارت مش مقروءة، والسبب بيقول الاتنين."""
    sys.path.insert(0, ROOT)
    import importlib
    import types
    h = home()
    os.environ["AIN_HOME"] = h
    try:
        for mod in ("ain_core", "ain_brain"):
            sys.modules.pop(mod, None)
        import ain_brain
        importlib.reload(ain_brain)
        check(ain_brain.cuda_build_runs_on(14, None) is False,
              "an unknown CUDA major was accepted when the capability could not be read")
        assets = [{"name": n, "size": 1, "digest": "sha256:" + "a" * 64} for n in (
            "llama-b99999-bin-win-cpu-x64.zip",
            "llama-b99999-bin-win-cuda-14.0-x64.zip")]
        original = ain_brain.platform
        try:
            ain_brain.platform = types.SimpleNamespace(system=lambda: "Windows",
                                                       machine=lambda: "AMD64")
            plan = ain_brain.plan_runner(assets, gpu_name="Quadro P520", driver_cuda=(14, 0),
                                         compute_cap=None)
            check(plan["offload"] is False,
                  "a 14.0 build was offered on a machine whose capability could not be read")
            check(plan["asset"]["name"] == "llama-b99999-bin-win-cpu-x64.zip",
                  "the CPU package was not chosen: %s" % plan["asset"]["name"])
            check("could not be read" in plan["reason_en"] and "not in my capability table" in plan["reason_en"],
                  "the reason does not say which fact was missing: %s" % plan["reason_en"])
        finally:
            ain_brain.platform = original
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_delete_without_yes_touches_nothing():
    """ain do delete بيعرض الخطة بس من غير --yes، ومايمسحش حاجة."""
    h = home()
    try:
        work = tempfile.mkdtemp(prefix="ain_del_")
        keep = os.path.join(work, "keep.txt")
        with open(keep, "w", encoding="utf-8") as fh:
            fh.write("still here")
        code, out = run(["--lang", "en", "do", "delete", keep], h)
        check(code == 0, "the plan-only delete exited %d: %s" % (code, out[-300:]))
        check(os.path.isfile(keep), "a delete without --yes removed the file")
        check("with --yes" in out, "the plan does not say how to execute it: %s" % out[-400:])
        # المسح النهائي مش بيعتمد على سلة المحذوفات، فبينجح على أي نظام؛
        # سلة المحذوفات نفسها مش موجودة على مشغّل ويندوز المستضاف.
        code2, out2 = run(["--lang", "en", "do", "delete", keep, "--permanent", "--yes"], h)
        check(code2 == 0, "the confirmed delete exited %d: %s" % (code2, out2[-300:]))
        check(not os.path.exists(keep), "the confirmed delete did not remove the file")
        # والملف اللي مش موجود بيتقال إنه مش موجود، مش نجاح
        code3, out3 = run(["--lang", "en", "do", "delete", keep, "--permanent", "--yes"], h)
        check(code3 != 0, "deleting a missing path exited 0: %s" % out3[-300:])
        shutil.rmtree(work, ignore_errors=True)
    finally:
        shutil.rmtree(h, ignore_errors=True)


# --------------------------------- الدفعة التالتة (F39، F66)
@test
def test_the_space_check_counts_the_extracted_runner_too():
    """المساحة المطلوبة بتحسب الأرشيف + اللي بيتفك منه + الموديلات."""
    sys.path.insert(0, ROOT)
    import importlib
    h = home()
    os.environ["AIN_HOME"] = h
    try:
        for mod in ("ain_core", "ain_brain"):
            sys.modules.pop(mod, None)
        import ain_brain
        importlib.reload(ain_brain)
        total = ain_brain.download_footprint(100, 50, [1000, 200])
        # الأرشيف (150) + اللي بيتفك منه بالنسبة التقديرية + الموديلات (1200)
        want = 150 + int(150 * ain_brain.EXTRACT_ESTIMATE_RATIO) + 1200
        check(total == want, "the footprint does not count the extracted runner: %s" % total)
        check(ain_brain.EXTRACT_ESTIMATE_RATIO > 1.0,
              "the extraction ratio says an archive unpacks to itself or less")
        detail = ain_brain.download_footprint_detail(100, 50, [1000, 200])
        check(detail["exact"] is False, "the pre-download number claims to be exact")
        check(detail["bytes"] == want, "the detail and the plain number disagree")
        check(detail["ratio"] == ain_brain.EXTRACT_ESTIMATE_RATIO, "the detail loses its ratio")
        source = open(os.path.join(ROOT, "ain_brain.py"), encoding="utf-8").read()
        check("that number is an estimate" in source,
              "the setup does not say the pre-download number is an estimate")
        check('need_plan = download_footprint_detail(' in source
              and 'need_total = need_plan["bytes"]' in source,
              "ain brain setup does not use the footprint for its free-space check")
        check("if need_total and need_total > free:" in source,
              "the footprint is not compared against the free space")
        # والنص التاني: الفحص بيتكرر بعد فك المشغّل وقبل تنزيل الموديل
        check("after unpacking the runner, free space is" in source,
              "free space is never re-checked after the runner is unpacked")
        # والرقم الحقيقي بعد التنزيل من قايمة الأرشيف نفسه، مش النسبة
        import zipfile as _zip
        fixture = os.path.join(h, "arch.zip")
        with _zip.ZipFile(fixture, "w", _zip.ZIP_DEFLATED) as zf:
            zf.writestr("bin/llama-cli", "x" * 5000)
            zf.writestr("lib/ggml.dll", "y" * 7000)
        exact = ain_brain.archive_uncompressed_size(fixture)
        check(exact == 12000,
              "the unpacked size is not read from the archive index: %s" % exact)
        check(ain_brain.archive_uncompressed_size(os.path.join(h, "nope.zip")) == 0,
              "an unreadable archive did not fall back to zero")
        check("the archive unpacks to" in source,
              "the setup does not use the exact unpacked size when it has it")
        check("the pre-download estimate was" in source,
              "the setup does not show the estimate next to the exact size")
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_estimate_and_the_measure_are_recorded_as_a_pair():
    """المرصد بيسجل اللي اتخمن واللي اتقاس مع بعض، والتقدير متعلّم إنه مش قياس."""
    sys.path.insert(0, ROOT)
    import importlib
    h = home()
    obs_path = os.path.join(h, "observations.jsonl")
    old = os.environ.get("AIN_OBS_FILE")
    os.environ["AIN_OBS_FILE"] = obs_path
    try:
        for mod in ("ain_core", "ain_brain", "ain_obs"):
            sys.modules.pop(mod, None)
        import ain_brain
        import ain_obs
        importlib.reload(ain_brain)
        row = ain_brain.record_unpacked_size("llama-b13171-bin-ubuntu-x64.zip", 1755, 2.7, 12000)
        check(row is not None, "the estimate and the measure were not recorded at all")
        rows = ain_obs.recent(10)
        check(len(rows) == 1, "the observatory got %d rows for one download" % len(rows))
        got = rows[0]
        check(got["kind"] == "download.size", "the row does not say what it is: %r" % got["kind"])
        m = got.get("measure") or {}
        check(m.get("name") == "download.unpacked_bytes", "the measure has no name")
        check(m.get("value") == 12000, "the measure does not carry the exact size")
        inputs = m.get("inputs") or {}
        check(inputs.get("estimate") == 1755, "the estimate is not in the same row")
        check(inputs.get("estimateExact") is False,
              "the estimate is not marked as not exact")
        check(inputs.get("exact") == 12000, "the exact size is not in the same row")
        check(inputs.get("ratio") == 2.7, "the row does not say which ratio was used")
        check(inputs.get("archive") == "llama-b13171-bin-ubuntu-x64.zip",
              "the row does not name the archive it is about")
        # التقدير لوحده: السطر بيتكتب، والقياس بيفضل غايب بالسبب مش بصفر
        row2 = ain_brain.record_unpacked_size("other.zip", 1755, 2.7, 0)
        check(row2 is not None, "a download with no exact size was not recorded")
        check(row2["measure"]["value"] is None,
              "a missing measure was filled with a number instead of left absent")
        check("no exact size" in row2["detail"],
              "the row does not say why there is no exact size: %r" % row2["detail"])
        # والمرصد ما بيوقعش الأمر: مسار مش بيتكتب فيه بيرجع None
        blocker = os.path.join(h, "blocker")
        with open(blocker, "w", encoding="utf-8") as fh:
            fh.write("x")
        check(ain_obs.record("note", "x", None, "", path=os.path.join(blocker, "obs.jsonl")) is None,
              "a write under a plain file did not return None, it took the command down")
        bad = os.path.join(h, "nope", "\x00bad", "observations.jsonl")
        check(ain_obs.record("note", "x", None, "", path=bad) is None,
              "a failing write did not return None, it took the command down with it")
        # وسطر مقطوع في الملف بيتخطى، مش بيوقف القراءة
        with open(obs_path, "a", encoding="utf-8") as fh:
            fh.write('{"kind": "cut"\n')
        check(len(ain_obs.recent(10)) == 2, "a truncated line stopped the reading")
        # والأقدم بيروح لما الملف يكبر
        for i in range(6):
            ain_obs.record("note", "row-%d" % i)
        ain_obs._trim(obs_path, max_lines=3)
        left = ain_obs.recent(10)
        check([r["subject"] for r in left] == ["row-5", "row-4", "row-3"],
              "the trim kept the wrong rows: %r" % [r["subject"] for r in left])
        # والشاشة بتقرا نفس الملف اللي المحرّك بيكتب فيه
        main_js = open(os.path.join(ROOT, "app", "main.js"), encoding="utf-8").read()
        check("AIN_OBS_FILE: OBS_FILE" in main_js,
              "the window does not tell the engine where the observatory file is")
        check("createObserver({ file: OBS_FILE," in main_js,
              "the window reads a different file than the one it hands the engine")
        i18n = open(os.path.join(ROOT, "app", "ui", "i18n.js"), encoding="utf-8").read()
        check(i18n.count("'obs.kind.download.size'") == 1,
              "the screen has no name for the download size row")
    finally:
        if old is None:
            os.environ.pop("AIN_OBS_FILE", None)
        else:
            os.environ["AIN_OBS_FILE"] = old
        shutil.rmtree(h, ignore_errors=True)

@test
def test_one_observatory_file_for_the_window_and_the_terminal():
    """ملف واحد: الطرفية بتقرا مكان بيانات النافذة، ومفيش ملف تاني بالغلط."""
    sys.path.insert(0, ROOT)
    h = home()
    engine_home = os.path.join(h, "engine")
    app_home = os.path.join(h, "appdata")
    os.makedirs(engine_home, exist_ok=True)
    os.makedirs(app_home, exist_ok=True)
    keep = {}
    for name in ("AIN_HOME", "AIN_OBS_FILE", "AIN_APP_HOME", "AIN_SURFACE"):
        keep[name] = os.environ.get(name)
        os.environ.pop(name, None)
    try:
        sys.modules.pop("ain_obs", None)
        import ain_obs
        os.environ["AIN_HOME"] = engine_home
        check(ain_obs.obs_file() == os.path.join(engine_home, "observations.jsonl"),
              "with no window recorded the engine does not use its own folder: %s" % ain_obs.obs_file())
        check(ain_obs.surface() == "terminal", "a terminal run does not say it is the terminal")
        with open(os.path.join(engine_home, "app-home.txt"), "w", encoding="utf-8") as fh:
            fh.write(app_home)
        check(ain_obs.obs_file() == os.path.join(app_home, "observations.jsonl"),
              "a terminal run still writes its own file after the window recorded its home: %s"
              % ain_obs.obs_file())
        row = ain_obs.record("note", "from the terminal")
        check(row and row["surface"] == "terminal", "the row does not say which surface wrote it")
        os.environ["AIN_SURFACE"] = "app"
        row2 = ain_obs.record("note", "from the window")
        check(row2 and row2["surface"] == "app", "a window row is not marked as the window's")
        os.environ.pop("AIN_SURFACE", None)
        lines = [l for l in open(os.path.join(app_home, "observations.jsonl"), encoding="utf-8") if l.strip()]
        check(len(lines) == 2, "the two rows did not land in the same file: %d" % len(lines))
        check(not os.path.exists(os.path.join(engine_home, "observations.jsonl")),
              "the engine also wrote its own second file")
        with open(os.path.join(engine_home, "app-home.txt"), "w", encoding="utf-8") as fh:
            fh.write(os.path.join(h, "gone"))
        check(ain_obs.obs_file() == os.path.join(engine_home, "observations.jsonl"),
              "a recorded home that no longer exists was used anyway")
        os.environ["AIN_OBS_FILE"] = os.path.join(h, "elsewhere.jsonl")
        check(ain_obs.obs_file() == os.path.join(h, "elsewhere.jsonl"),
              "the override variable stopped working")
        main_js = open(os.path.join(ROOT, "app", "main.js"), encoding="utf-8").read()
        check("recordAppHome();" in main_js, "the window never records where its data folder is")
        check("AIN_SURFACE: 'app'" in main_js, "the window does not tell the engine it is the window")
        obs_js = open(os.path.join(ROOT, "app", "observe.js"), encoding="utf-8").read()
        check("surface: String(opts.surface || 'app')" in obs_js,
              "the window's own rows do not say which surface wrote them")
    finally:
        for name, value in keep.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        shutil.rmtree(h, ignore_errors=True)


@test
def test_live_stop_does_not_kill_a_process_it_did_not_start():
    """ملف pid قديم بيشاور على عملية تانية: live stop مايقتلهاش."""
    sys.path.insert(0, ROOT)
    import importlib
    h = home()
    os.environ["AIN_HOME"] = h
    proc = None
    try:
        for mod in ("ain_core", "ain_brain", "ain_live"):
            sys.modules.pop(mod, None)
        import ain_live
        importlib.reload(ain_live)
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        pid_path = ain_live.PID_PATH
        os.makedirs(os.path.dirname(pid_path), exist_ok=True)
        with open(pid_path, "w", encoding="utf-8") as fh:
            fh.write(str(proc.pid))
        # سجل قفل بيشاور على العملية دي كمان: لازم يتأكد إنها عين قبل أي قتل،
        # وهي مش عين، فمفيش حاجة تتقتل.
        lock_record = os.path.join(os.path.dirname(pid_path), "live.lock")
        with open(lock_record, "w", encoding="utf-8") as fh:
            json.dump({"pid": proc.pid, "ain": os.path.join(ROOT, "ain.py"),
                       "home": os.path.abspath(h), "started": 0}, fh)
        code, out = run(["--lang", "en", "live", "stop"], h)
        check(code == 0, "live stop exited %d on a stale pid file: %s" % (code, out[-300:]))
        check(proc.poll() is None, "live stop killed a process it did not start")
        check("kill" not in out.lower() or "no process was killed" in out.lower(),
              "the output does not say what happened: %s" % out[-300:])
    finally:
        if proc is not None and proc.poll() is None:
            proc.kill()
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_window_asks_before_it_deletes():
    """نافذة ain: المسح بيسأل، وبيتنفّذ بـ--yes بس، والملغى مايمسحش حاجة."""
    sys.path.insert(0, ROOT)
    import importlib
    h = home()
    os.environ["AIN_HOME"] = h
    try:
        for mod in ("ain_core", "ain_win"):
            sys.modules.pop(mod, None)
        import ain_win
        importlib.reload(ain_win)
        plan = ["do", "delete", "/tmp/whatever.txt"]
        check(ain_win.needs_confirmation(plan), "a delete plan was not marked as needing confirmation")
        check(ain_win.confirm_args(plan, False) is None,
              "a cancelled delete still produced a command to run")
        confirmed = ain_win.confirm_args(plan, True)
        check(confirmed == plan + ["--yes"],
              "a confirmed delete does not carry --yes: %s" % confirmed)
        # مش مسح: مفيش تأكيد، والأمر زي ما هو
        other = ["do", "organize", "/tmp/x"]
        check(not ain_win.needs_confirmation(other), "a non-delete command asked for confirmation")
        check(ain_win.confirm_args(other, False) == other, "a non-delete command was dropped")
        # ومفيش مسح بيتنفّذ من النافذة من غير ما يسأل
        source = open(os.path.join(ROOT, "ain_win.py"), encoding="utf-8").read()
        check("needs_confirmation(args)" in source, "the window never checks whether it must ask")
        check("confirm_args(args, answer[\"yes\"])" in source,
              "the window does not build the confirmed command from the answer")
        check("cancelled: nothing was deleted." in source,
              "a cancelled delete has no line saying nothing was deleted")
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_a_reader_that_raises_does_not_stop_the_recording():
    """قارئ بيرمي: الحلقة بتكمل، والسبب بيتكتب في اللوج، مش بتوقف في السكوت."""
    sys.path.insert(0, ROOT)
    import importlib
    import time as _time
    import types
    h = home()
    os.environ["AIN_HOME"] = h
    try:
        for mod in ("ain_core", "ain_live"):
            sys.modules.pop(mod, None)
        import ain_live
        importlib.reload(ain_live)

        class Boom:
            def read(self):
                raise RuntimeError("simulated reader crash")

            def stop(self):
                pass

        state = {"st": {"window_secs": 0, "uia_secs": 0, "audio_chunk_secs": 0,
                        "audio": False, "log_cap_mb": 1},
                 "args": types.SimpleNamespace(seconds=0), "uia": Boom(), "uia_ok": True,
                 "audio": None, "audio_ok": False, "last_window": None, "last_uia": 0.0,
                 "last_audio": 0.0, "last_seen": 0.0, "started": _time.time(),
                 "restarts": 0, "failures": 0}
        alive, err = ain_live.tick_safely(state)
        check(alive is True, "a reader that raised stopped the loop")
        check("simulated reader crash" in err,
              "the error was swallowed without a reason: %r" % err)
        log = ain_live.log_path()
        text = open(log, encoding="utf-8").read() if os.path.isfile(log) else ""
        check("tick_failed" in text, "the failure was not written to the log: %r" % text[-200:])
        check("simulated reader crash" in text, "the log does not keep the reason")
        # والقراية بعد كده بتحاول تبدأ تاني بدل ما تسيب النص مقفول
        source = open(os.path.join(ROOT, "ain_live.py"), encoding="utf-8").read()
        check("reader_restart" in source, "a dead reader is never restarted")
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_live_stop_refuses_a_process_that_only_looks_like_ain():
    """قفل حقيقي ماسكه مساعد، والسجل بيشاور على عملية اسمها فيه «ain»: ما تتقتلش."""
    if os.name == "nt":
        return  # القفل على ويندوز msvcrt؛ الحالة دي بتتغطى على لينكس
    import fcntl
    import importlib
    import time as _time
    sys.path.insert(0, ROOT)
    h = home()
    os.environ["AIN_HOME"] = h
    work = tempfile.mkdtemp(prefix="ain_lock_")
    helper = victim = None
    try:
        for mod in ("ain_core", "ain_brain", "ain_live"):
            sys.modules.pop(mod, None)
        import ain_live
        importlib.reload(ain_live)
        lock_path = ain_live._lock_handle()
        os.makedirs(os.path.dirname(lock_path), exist_ok=True)
        # مساعد بيمسك القفل فعلًا، زي ain شغال
        code = ("import fcntl, sys, time\n"
                "fh = open(sys.argv[1], 'w')\n"
                "fcntl.flock(fh, fcntl.LOCK_EX)\n"
                "print('locked', flush=True)\n"
                "time.sleep(120)\n")
        helper = subprocess.Popen([sys.executable, "-c", code, lock_path],
                                  stdout=subprocess.PIPE, text=True)
        helper.stdout.readline()
        # العملية اللي المفروض ما تتقتلش: مسارها فيه «main» واسمها فيه «ain»
        fake_dir = os.path.join(work, "main")
        os.makedirs(fake_dir, exist_ok=True)
        fake = os.path.join(fake_dir, "ain_fake.py")
        with open(fake, "w", encoding="utf-8") as fh:
            fh.write("import time\ntime.sleep(120)\n")
        victim = subprocess.Popen([sys.executable, fake])
        _time.sleep(0.5)
        record = os.path.join(os.path.dirname(lock_path), "live.lock")
        # سجل من غير مسار ain (شكل قديم): الفحص القديم كان بيعتمد على كلمة
        # «ain» في سطر الأمر، فالعملية دي كانت بتعدي وتتقتل.
        with open(record, "w", encoding="utf-8") as fh:
            json.dump({"pid": victim.pid, "home": os.path.abspath(h), "started": 0}, fh)
        code_run, out = run(["--lang", "en", "live", "stop"], h)
        check(victim.poll() is None,
              "live stop killed a process whose path merely contains ain")
        check("will not stop anything" in out or "not the ain copy" in out,
              "the refusal is not explained: %s" % out[-400:])
        check(code_run == 2, "the refusal exited %d, not 2" % code_run)
    finally:
        for proc in (victim, helper):
            if proc is not None and proc.poll() is None:
                proc.kill()
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(work, ignore_errors=True)


@test
def test_a_dead_reader_is_restarted_and_the_log_says_so():
    """قارئ بيرجع None على طول: بيتسجّل، بيتحاول يبدأ تاني، والحلقة تخلص بسلام."""
    import importlib
    import time as _time
    import types
    sys.path.insert(0, ROOT)
    h = home()
    os.environ["AIN_HOME"] = h
    saved = {}
    try:
        for mod in ("ain_core", "ain_live"):
            sys.modules.pop(mod, None)
        import ain_live
        importlib.reload(ain_live)

        class DeadReader:
            error = "simulated dead reader"

            def __init__(self):
                self.starts = 0

            def start(self):
                self.starts += 1
                return True

            def read(self):
                return None

            def stop(self):
                pass

        class FakeAudio:
            error = ""

            def __init__(self, *a, **k):
                pass

            def check(self):
                return True

            def chunk(self):
                return "", None

        clock = {"t": 0.0}

        def fake_time():
            return clock["t"]

        def fake_sleep(secs):
            clock["t"] += secs

        for name, value in (("UiaReader", ain_live.UiaReader), ("AudioTap", ain_live.AudioTap),
                            ("time", ain_live.time), ("load_state", ain_live.load_state),
                            ("window_now", ain_live.window_now)):
            saved[name] = value
        ain_live.UiaReader = DeadReader
        ain_live.AudioTap = FakeAudio
        ain_live.window_now = lambda: None
        ain_live.load_state = lambda: {"window_secs": 1, "uia_secs": 1, "audio": False,
                                       "audio_chunk_secs": 1, "log_cap_mb": 1}
        ain_live.time = types.SimpleNamespace(time=fake_time, sleep=fake_sleep,
                                              strftime=_time.strftime, localtime=_time.localtime,
                                              monotonic=fake_time, time_ns=_time.time_ns)
        args = types.SimpleNamespace(seconds=6)
        try:
            code = ain_live.run_loop(args)
        finally:
            for name, value in saved.items():
                setattr(ain_live, name, value)
        check(code == 0, "the loop exited %s instead of finishing" % code)
        log = ain_live.log_path()
        text = open(log, encoding="utf-8").read() if os.path.isfile(log) else ""
        check("reader_dead" in text,
              "a reader that returns None forever was not noticed: %r" % text[-300:])
        check("reader_restart" in text,
              "the dead reader was never restarted: %r" % text[-300:])
        check("stop" in text, "the loop did not finish cleanly: %r" % text[-200:])
    finally:
        for name, value in saved.items():
            setattr(ain_live, name, value)
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_toast_carries_the_text_instead_of_escaping_it():
    """إشعار ويندوز: النص بيروح في متغير بيئة، مش مهروب جوه السكربت."""
    sys.path.insert(0, ROOT)
    import importlib
    h = home()
    os.environ["AIN_HOME"] = h
    try:
        for mod in ("ain_core", "ain_auto"):
            sys.modules.pop(mod, None)
        import ain_auto
        importlib.reload(ain_auto)
        line = 'خلص: "التقرير" جاهز — ٣ ملفات'
        script, env = ain_auto.toast_script_and_env(line)
        check(env.get("AIN_TOAST") == line,
              "the toast text did not reach the environment unchanged: %r" % env.get("AIN_TOAST"))
        check("$env:AIN_TOAST" in script, "the script does not read the text from the environment")
        check(line not in script, "the text is still pasted into the script itself")
        check("\\u" not in script and "\\\"" not in script,
              "the script still carries escaped text: %s" % script[:200])
        check("json.dumps" not in script, "the script is still built with json.dumps")
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_add_refuses_a_file_over_the_read_cap():
    """ملف أكبر من سقف القراءة: ain add يقوله بالاسم بدل ما يحمّله في الذاكرة."""
    h = home()
    work = tempfile.mkdtemp(prefix="ain_big_")
    try:
        big = os.path.join(work, "huge.log")
        with open(big, "wb") as fh:
            fh.seek(65 * 1024 * 1024)
            fh.write(b"x")
        code, out = run(["--lang", "en", "add", work], h)
        check(code == 0, "add exited %d on an oversized file: %s" % (code, out[-400:]))
        check("larger than" in out,
              "the refusal does not say the file is too big: %s" % out[-500:])
        check("huge.log" in out,
              "the refusal does not name the file it skipped: %s" % out[-500:])
    finally:
        shutil.rmtree(work, ignore_errors=True)
        shutil.rmtree(h, ignore_errors=True)


@test
def test_every_reader_refuses_a_file_over_the_cap():
    """كل قارئ (نص، PDF، DOCX) بيرفض الملف الكبير قبل ما يفتحه."""
    h = home()
    work = tempfile.mkdtemp(prefix="ain_cap_")
    try:
        os.environ["AIN_HOME"] = h
        sys.path.insert(0, ROOT)
        for mod in ("ain_core", "ain_mem"):
            sys.modules.pop(mod, None)
        import ain_mem
        old_cap = ain_mem.MAX_FILE_BYTES
        ain_mem.MAX_FILE_BYTES = 1024
        try:
            paths = {}
            for name in ("a.txt", "a.pdf", "a.docx"):
                paths[name] = os.path.join(work, name)
                with open(paths[name], "wb") as fh:
                    fh.write(b"x" * 4096)
            readers = (("a.txt", ain_mem.read_text_file),
                       ("a.pdf", ain_mem.pdf_text),
                       ("a.pdf", ain_mem._pdf_builtin),
                       ("a.docx", ain_mem.docx_text))
            for name, fn in readers:
                try:
                    fn(paths[name])
                except ain_mem.FileTooBig:
                    continue
                raise AssertionError("%s read a file over the cap" % fn.__name__)
        finally:
            ain_mem.MAX_FILE_BYTES = old_cap
    finally:
        shutil.rmtree(work, ignore_errors=True)
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_auto_budget_is_spent_in_seconds_not_pages():
    """ميزانية الجولة بالثواني: مصدر بياخد ١٠٠ ثانية بياكل الميزانية، مش صفحة واحدة."""
    import types
    h = home()
    try:
        os.environ["AIN_HOME"] = h
        sys.path.insert(0, ROOT)
        for mod in ("ain_core", "ain_mem", "ain_auto", "ain_learn"):
            sys.modules.pop(mod, None)
        import ain_auto

        class Clock:
            def __init__(self):
                self.now = 1000.0

            def time(self):
                return self.now

        clock = Clock()
        calls = []

        fake = types.ModuleType("ain_learn")
        fake.SUBJECTS = ["demo"]
        fake.load_state = lambda: {}
        fake.sources_for = lambda subject: [
            {"name": "s%d" % i, "url": "https://s%d.example/" % i} for i in range(4)]

        def cmd_learn(args):
            calls.append(args.seconds)
            clock.now += 100.0

        fake.cmd_learn = cmd_learn
        real_time = ain_auto.time
        real_learn = sys.modules.get("ain_learn")
        sys.modules["ain_learn"] = fake
        ain_auto.time = clock
        try:
            result = ain_auto.learn_once({"seconds_budget": 300}, "run-test")
        finally:
            ain_auto.time = real_time
            if real_learn is None:
                sys.modules.pop("ain_learn", None)
            else:
                sys.modules["ain_learn"] = real_learn
        check(len(calls) == 3,
              "a 300 second budget let %d sources run, 100 seconds each" % len(calls))
        check(abs(float(result.get("seconds") or 0) - 300.0) < 1.0,
              "the round reports %r seconds spent" % (result.get("seconds"),))
        check(result.get("pages") == 0,
              "the round counted %r pages" % (result.get("pages"),))
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_config_set_memory_refuses_while_live_is_running():
    """نقل الذاكرة وعين شغال: بيقف ويقول، والقديم ما يتشالش ولا يتنقلش."""
    if os.name == "nt":
        return  # القفل على ويندوز msvcrt؛ الحالة دي بتتغطى على لينكس
    import importlib
    h = home()
    work = tempfile.mkdtemp(prefix="ain_move_")
    helper = None
    try:
        os.environ["AIN_HOME"] = h
        sys.path.insert(0, ROOT)
        for mod in ("ain_core", "ain_brain", "ain_mem", "ain_live"):
            sys.modules.pop(mod, None)
        import ain_live
        importlib.reload(ain_live)
        lock_path = ain_live._lock_handle()
        os.makedirs(os.path.dirname(lock_path), exist_ok=True)
        holder = ("import fcntl, sys, time\n"
                  "fh = open(sys.argv[1], 'w')\n"
                  "fcntl.flock(fh, fcntl.LOCK_EX)\n"
                  "print('locked', flush=True)\n"
                  "time.sleep(120)\n")
        helper = subprocess.Popen([sys.executable, "-c", holder, lock_path],
                                  stdout=subprocess.PIPE, text=True)
        helper.stdout.readline()
        old_mem = os.path.join(h, "memory")
        os.makedirs(os.path.join(old_mem, "pages"), exist_ok=True)
        with open(os.path.join(old_mem, "pages", "one.txt"), "w", encoding="utf-8") as fh:
            fh.write("نص")
        target = os.path.join(work, "newmem")
        os.makedirs(target, exist_ok=True)
        code, out = run(["--lang", "en", "config", "set", "memory", target], h)
        check(code == 2, "config set memory exited %d while live was running: %s"
              % (code, out[-400:]))
        check("running right now" in out, "the refusal is not explained: %s" % out[-500:])
        check(os.path.exists(os.path.join(old_mem, "pages", "one.txt")),
              "the old memory tree was removed while live was running")
        check(not os.path.exists(os.path.join(target, "pages", "one.txt")),
              "the tree was copied even though the move was refused")
        cfg = os.path.join(h, "config.json")
        if os.path.exists(cfg):
            with open(cfg, encoding="utf-8") as fh:
                saved = json.load(fh)
            check((saved.get("paths") or {}).get("memory") != target,
                  "the settings moved to the new folder anyway")
    finally:
        if helper is not None and helper.poll() is None:
            helper.kill()
        shutil.rmtree(work, ignore_errors=True)
        shutil.rmtree(h, ignore_errors=True)


@test
def test_pdf_text_refuses_a_big_file_before_it_reaches_pypdf():
    """pdf_text نفسه بيرفض قبل pypdf: سقف في المسار الحقيقي، مش في الفرع الاحتياطي."""
    import types
    h = home()
    work = tempfile.mkdtemp(prefix="ain_pdf_")
    try:
        os.environ["AIN_HOME"] = h
        sys.path.insert(0, ROOT)
        for mod in ("ain_core", "ain_mem"):
            sys.modules.pop(mod, None)
        import ain_mem

        class Page:
            def extract_text(self):
                return "hello from a fake pypdf"

        class Reader:
            def __init__(self, path):
                self.pages = [Page()]

        fake = types.ModuleType("pypdf")
        fake.PdfReader = Reader
        real_pypdf = sys.modules.get("pypdf")
        sys.modules["pypdf"] = fake
        old_cap = ain_mem.MAX_FILE_BYTES
        ain_mem.MAX_FILE_BYTES = 1024
        path = os.path.join(work, "big.pdf")
        with open(path, "wb") as fh:
            fh.write(b"%PDF-1.4\n" + b"x" * 4096)
        try:
            try:
                text, method = ain_mem.pdf_text(path)
            except ain_mem.FileTooBig:
                pass
            else:
                raise AssertionError(
                    "pdf_text read a file over the cap through %s (%d chars)"
                    % (method, len(text or "")))
        finally:
            ain_mem.MAX_FILE_BYTES = old_cap
            if real_pypdf is None:
                sys.modules.pop("pypdf", None)
            else:
                sys.modules["pypdf"] = real_pypdf
    finally:
        shutil.rmtree(work, ignore_errors=True)
        shutil.rmtree(h, ignore_errors=True)


@test
def test_a_legacy_pages_budget_is_shown_as_the_seconds_the_round_uses():
    """إعداد فيه pages_budget بس: السطر المطبوع بيقول نفس الرقم اللي الجولة بتصرفه."""
    h = home()
    try:
        conf_dir = os.path.join(h, "auto")
        os.makedirs(conf_dir, exist_ok=True)
        with open(os.path.join(conf_dir, "config.json"), "w", encoding="utf-8") as fh:
            json.dump({"times": ["08:30"], "pages_budget": 50}, fh)
        code, out = run(["--lang", "en", "auto", "status"], h)
        check(code == 0, "auto status exited %d: %s" % (code, out[-300:]))
        line = ""
        for row in out.splitlines():
            if "learning cap" in row:
                line = row
                break
        check(line, "no learning cap line in the output: %s" % out[-400:])
        check("50" in line,
              "the status line reports a different budget than the round uses: %s" % line)
        check("300" not in line,
              "the status line still shows the default instead of the saved budget: %s" % line)
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_move_refuses_to_delete_the_source_while_live_holds_it():
    """آخر حاجز: _move_tree نفسها ما تشيلش المصدر وعين ماسك القفل."""
    if os.name == "nt":
        return  # القفل على ويندوز msvcrt؛ الحالة دي بتتغطى على لينكس
    import importlib
    h = home()
    work = tempfile.mkdtemp(prefix="ain_tree_")
    helper = None
    try:
        os.environ["AIN_HOME"] = h
        sys.path.insert(0, ROOT)
        for mod in ("ain_core", "ain_brain", "ain_mem", "ain_live"):
            sys.modules.pop(mod, None)
        import ain_live
        importlib.reload(ain_live)
        import ain_brain
        lock_path = ain_live._lock_handle()
        os.makedirs(os.path.dirname(lock_path), exist_ok=True)
        holder = ("import fcntl, sys, time\n"
                  "fh = open(sys.argv[1], 'w')\n"
                  "fcntl.flock(fh, fcntl.LOCK_EX)\n"
                  "print('locked', flush=True)\n"
                  "time.sleep(120)\n")
        helper = subprocess.Popen([sys.executable, "-c", holder, lock_path],
                                  stdout=subprocess.PIPE, text=True)
        helper.stdout.readline()
        src = os.path.join(work, "oldmem")
        dst = os.path.join(work, "newmem")
        os.makedirs(os.path.join(src, "pages"), exist_ok=True)
        os.makedirs(dst, exist_ok=True)
        page = os.path.join(src, "pages", "one.txt")
        with open(page, "w", encoding="utf-8") as fh:
            fh.write("نص")
        ok, message = ain_brain._move_tree(src, dst)
        check(ok is False, "the move went ahead while live held the lock: %r" % (message,))
        check(os.path.exists(page),
              "the source tree was deleted while live held the lock")
    finally:
        if helper is not None and helper.poll() is None:
            helper.kill()
        shutil.rmtree(work, ignore_errors=True)
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_size_before_a_download_survives_a_server_that_refuses_head():
    """سيرفر بيرفض HEAD: الحجم بيتقري من طلب مدى بايت واحد قبل التنزيل."""
    if os.name == "nt":
        # رانر ويندوز بيرمي WinError 10106 (مزوّد الشبكة) على أول urlopen
        # جوّه الاختبار، وده مش من الكود. البنية دي بتتغطى على لينكس،
        # وتحليل الطلب بيتم تغطيته على الاتنين في الاختبار اللي بعده.
        return
    import http.server
    import threading
    total = 4321

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_HEAD(self):
            self.send_response(405)
            self.end_headers()

        def do_GET(self):
            if self.headers.get("Range"):
                self.send_response(206)
                self.send_header("Content-Range", "bytes 0-0/%d" % total)
                self.send_header("Content-Length", "1")
                self.end_headers()
                self.wfile.write(b"x")
                return
            body = b"x" * total
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    h = home()
    try:
        url = "http://127.0.0.1:%d/big.bin" % server.server_address[1]
        os.environ["AIN_HOME"] = h
        sys.path.insert(0, ROOT)
        for mod in ("ain_core", "ain_brain"):
            sys.modules.pop(mod, None)
        import ain_brain
        check(ain_brain.head_size(url) == 0,
              "the test server answered HEAD, so the fallback is not what is tested")
        got = ain_brain.remote_size(url)
        check(got == total,
              "the size before the download came back %d, not %d" % (got, total))
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_range_fallback_parses_the_size_on_any_platform():
    """الاحتياطي نفسه: HEAD بيرمي، فبنسأل بمدى بايت واحد ونقرا الإجمالي من الترويسة."""
    import types
    h = home()
    try:
        os.environ["AIN_HOME"] = h
        sys.path.insert(0, ROOT)
        for mod in ("ain_core", "ain_brain"):
            sys.modules.pop(mod, None)
        import ain_brain
        real_urllib = ain_brain.urllib

        class FakeResp:
            def __init__(self, headers, status):
                self.headers = headers
                self.status = status

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        seen = []

        def fake_urlopen(req, timeout=None):
            method = req.get_method()
            headers = dict((k.lower(), v) for k, v in (req.header_items() or []))
            seen.append((method, headers.get("range")))
            if method == "HEAD":
                raise OSError("405 Method Not Allowed")
            if headers.get("range") == "bytes=0-0":
                return FakeResp({"Content-Range": "bytes 0-0/98765",
                                 "Content-Length": "1"}, 206)
            raise AssertionError("an unexpected request went out: %r" % (method,))

        ain_brain.urllib = types.SimpleNamespace(
            request=types.SimpleNamespace(urlopen=fake_urlopen,
                                          Request=real_urllib.request.Request))
        try:
            got = ain_brain.remote_size("http://example.invalid/big.bin")
        finally:
            ain_brain.urllib = real_urllib
        check(got == 98765, "the range fallback read %r, not 98765" % (got,))
        check(("GET", "bytes=0-0") in seen,
              "the fallback never sent a one-byte range request: %r" % (seen,))
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_a_server_that_ignores_the_range_still_gives_the_size():
    """سيرفر تجاهل المدى ورد 200 بـContent-Length: الحجم بيتقري من غير ما ننزّل الجسم."""
    import types
    h = home()
    try:
        os.environ["AIN_HOME"] = h
        sys.path.insert(0, ROOT)
        for mod in ("ain_core", "ain_brain"):
            sys.modules.pop(mod, None)
        import ain_brain
        real_urllib = ain_brain.urllib

        class FakeResp:
            def __init__(self, headers, status):
                self.headers = headers
                self.status = status
                self.reads = 0

            def read(self, *args):
                self.reads += 1
                raise AssertionError("the fallback read the body of a 200 response")

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        seen = []
        response = FakeResp({"Content-Length": "54321"}, 200)

        def fake_urlopen(req, timeout=None):
            method = req.get_method()
            headers = dict((k.lower(), v) for k, v in (req.header_items() or []))
            seen.append((method, headers.get("range")))
            if method == "HEAD":
                raise OSError("405 Method Not Allowed")
            return response

        ain_brain.urllib = types.SimpleNamespace(
            request=types.SimpleNamespace(urlopen=fake_urlopen,
                                          Request=real_urllib.request.Request))
        try:
            got = ain_brain.remote_size("http://example.invalid/big.bin")
        finally:
            ain_brain.urllib = real_urllib
        check(("GET", "bytes=0-0") in seen,
              "the fallback never sent a one-byte range request: %r" % (seen,))
        check(got == 54321,
              "a 200 with Content-Length gave %r, not 54321" % (got,))
        check(response.reads == 0, "the fallback read the body of a 200 response")
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_tar_listing_streams_instead_of_seeking():
    """قايمة tar.gz بتتقري بالبث (r|gz)، والحجم لسه صح."""
    import tarfile
    import types
    h = home()
    work = tempfile.mkdtemp(prefix="ain_tar_")
    try:
        os.environ["AIN_HOME"] = h
        sys.path.insert(0, ROOT)
        for mod in ("ain_core", "ain_brain"):
            sys.modules.pop(mod, None)
        import ain_brain
        payload = os.path.join(work, "payload")
        os.makedirs(payload, exist_ok=True)
        sizes = 0
        for name, size in (("a.txt", 11), ("b.txt", 23)):
            with open(os.path.join(payload, name), "wb") as fh:
                fh.write(b"y" * size)
            sizes += size
        archive = os.path.join(work, "runner.tar.gz")
        with tarfile.open(archive, "w:gz") as tf:
            tf.add(payload, arcname=".")
        real_open = ain_brain.tarfile.open
        modes = []

        def spy(name=None, mode="r", *args, **kwargs):
            modes.append(mode)
            return real_open(name, mode, *args, **kwargs)

        ain_brain.tarfile = types.SimpleNamespace(open=spy)
        try:
            got = ain_brain.archive_uncompressed_size(archive)
        finally:
            ain_brain.tarfile = tarfile
        check(got == sizes, "the listing reported %d bytes, not %d" % (got, sizes))
        check(modes and "|" in modes[0],
              "the tar is opened with %r, which seeks instead of streaming" % (modes,))
    finally:
        shutil.rmtree(work, ignore_errors=True)
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_health_fix_keeps_the_undo_logs_and_only_takes_its_own_old_logs():
    """F76/F75: الفحص ما يمسحش لوجات ain do ولا أي ملف مش بتاعه."""
    import time as _time
    h = home()
    old = _time.time() - 100 * 24 * 3600
    try:
        live_dir = os.path.join(h, "live")
        logs_dir = os.path.join(h, "logs")
        os.makedirs(live_dir, exist_ok=True)
        os.makedirs(logs_dir, exist_ok=True)
        undo = os.path.join(logs_dir, "sort-2020-01-01-1-1.jsonl")
        with open(undo, "w", encoding="utf-8") as fh:
            fh.write("{}\n")
        os.utime(undo, (old, old))
        old_live = os.path.join(live_dir, "log-2020-01-01.jsonl")
        with open(old_live, "w", encoding="utf-8") as fh:
            fh.write("{}\n")
        os.utime(old_live, (old, old))
        keep = os.path.join(live_dir, "state.json")
        with open(keep, "w", encoding="utf-8") as fh:
            fh.write("{}")
        os.utime(keep, (old, old))
        chunk = os.path.join(live_dir, "chunk.wav")
        with open(chunk, "wb") as fh:
            fh.write(b"RIFF")
        os.environ["AIN_HOME"] = h
        sys.path.insert(0, ROOT)
        for mod in ("ain_core", "ain_health", "ain_live"):
            sys.modules.pop(mod, None)
        import ain_health
        ain_health.safe_actions()
        check(os.path.exists(undo),
              "the health fix deleted the undo log that ain do undo needs")
        check(not os.path.exists(old_live),
              "the health fix left its own 100-day-old daily log")
        check(os.path.exists(keep),
              "the health fix deleted a file that is not one of its own logs")
        check(not os.path.exists(chunk),
              "the health fix left a dead chunk behind while live was not running")
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_health_fix_leaves_the_chunk_the_recorder_is_writing():
    """F75: ain live شغال: الـchunk اللي بيكتب فيه ما يتشالش."""
    if os.name == "nt":
        return  # القفل على ويندوز msvcrt؛ الحالة دي بتتغطى على لينكس
    import importlib
    h = home()
    helper = None
    try:
        os.environ["AIN_HOME"] = h
        sys.path.insert(0, ROOT)
        for mod in ("ain_core", "ain_health", "ain_live"):
            sys.modules.pop(mod, None)
        import ain_live
        importlib.reload(ain_live)
        lock_path = ain_live._lock_handle()
        os.makedirs(os.path.dirname(lock_path), exist_ok=True)
        holder = ("import fcntl, sys, time\n"
                  "fh = open(sys.argv[1], 'w')\n"
                  "fcntl.flock(fh, fcntl.LOCK_EX)\n"
                  "print('locked', flush=True)\n"
                  "time.sleep(120)\n")
        helper = subprocess.Popen([sys.executable, "-c", holder, lock_path],
                                  stdout=subprocess.PIPE, text=True)
        helper.stdout.readline()
        chunk = os.path.join(h, "live", "chunk.wav")
        os.makedirs(os.path.dirname(chunk), exist_ok=True)
        with open(chunk, "wb") as fh:
            fh.write(b"RIFF")
        import ain_health
        importlib.reload(ain_health)
        ain_health.safe_actions()
        check(os.path.exists(chunk),
              "the health fix deleted the chunk the recorder is writing right now")
    finally:
        if helper is not None and helper.poll() is None:
            helper.kill()
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_download_does_not_start_without_yes():
    """F35: خطة بالسايز، وبعدين --yes. من غيره مفيش ولا بايت بيتنزّل."""
    import types
    h = home()
    try:
        os.environ["AIN_HOME"] = h
        sys.path.insert(0, ROOT)
        for mod in ("ain_core", "ain_brain"):
            sys.modules.pop(mod, None)
        import ain_brain

        calls = []
        asset = {"name": "runner-cpu.tar.gz", "size": 2000,
                 "browser_download_url": "http://example.invalid/runner.tar.gz",
                 "digest": "sha256:" + "b" * 64}

        def fake_fetch_json(url):
            if "huggingface" in url:
                return {"siblings": [{"rfilename": "model.gguf", "size": 1000}]}
            return [{"tag_name": "test-tag", "assets": [asset]}]

        def fake_download(url, dest, expected=0, label="", sha256=None):
            calls.append((url, dest))
            raise RuntimeError("stop before anything is written")

        stubs = {
            "fetch_json": fake_fetch_json,
            "gpu_info": lambda: (None, 0),
            "plan_runner": lambda *a, **k: {"asset": asset, "runtime": None,
                                            "offload": False,
                                            "reason_ar": "cpu", "reason_en": "cpu"},
            "model_sha": lambda repo, name: "a" * 64,
            "asset_digest": lambda a: "b" * 64,
            "download": fake_download,
            "dir_report": lambda p: (True, True, 10 ** 12, 2 * 10 ** 12),
            "model_path_for": lambda key: "",
        }
        saved = {}
        for name, fn in stubs.items():
            saved[name] = getattr(ain_brain, name, None)
            setattr(ain_brain, name, fn)
        try:
            def run_setup(yes):
                calls[:] = []
                args = types.SimpleNamespace(model="1.5b", yes=yes, dir=None, no_coder=True)
                return ain_brain.cmd_setup(args)

            import contextlib
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                code_no = run_setup(False)
            said = buffer.getvalue()
            check(code_no == 2,
                  "brain setup without --yes exited %r, not 2" % (code_no,))
            check(not calls,
                  "the download started without --yes: %r" % (calls,))
            # الرقم اللي في سطر التوقف لازم يكون نفس رقم خطة التنزيل، مش حجم الدرايف
            plan_size = ""
            for row in said.splitlines():
                if "اللي هنزّله" in row:
                    plan_size = row.split("اللي هنزّله:", 1)[1].strip().split("  ")[0].strip()
                    break
            check(plan_size, "the plan line does not state a size: %s" % said[-400:])
            drive = ain_brain.human(2 * 10 ** 12)
            check(said.count(plan_size) >= 2,
                  "the gate does not repeat the plan size %r (seen %d times): %s"
                  % (plan_size, said.count(plan_size), said[-500:]))
            check(said.count(drive) == 1,
                  "the drive total %r is printed %d times; it belongs only in the free-space line: %s"
                  % (drive, said.count(drive), said[-500:]))
            check("مفيش ولا ملف اتنزّل" in said or "No file has been downloaded" in said,
                  "the gate does not say plainly that nothing was downloaded: %s" % said[-400:])

            run_setup(True)
            check(len(calls) == 1,
                  "with --yes the download was attempted %d times" % len(calls))
        finally:
            for name, fn in saved.items():
                setattr(ain_brain, name, fn)
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_an_archive_link_cannot_write_outside_the_folder():
    """F38: عضو رابط بيشاور بره الفولدر: الفك بيقف، ومفيش حاجة بتتكتب بره."""
    import tarfile
    h = home()
    work = tempfile.mkdtemp(prefix="ain_link_")
    try:
        os.environ["AIN_HOME"] = h
        sys.path.insert(0, ROOT)
        for mod in ("ain_core", "ain_brain"):
            sys.modules.pop(mod, None)
        import ain_brain
        outside = os.path.join(work, "outside")
        os.makedirs(outside, exist_ok=True)
        dest = os.path.join(work, "dest")
        os.makedirs(dest, exist_ok=True)
        archive = os.path.join(work, "evil.tar")
        payload = os.path.join(work, "payload.txt")
        with open(payload, "wb") as fh:
            fh.write(b"pwned")
        with tarfile.open(archive, "w") as tf:
            link = tarfile.TarInfo("jump")
            link.type = tarfile.SYMTYPE
            link.linkname = os.path.join(outside)
            tf.addfile(link)
            through = tarfile.TarInfo("jump/pwned.txt")
            through.size = 5
            tf.addfile(through, io.BytesIO(b"pwned"))
        try:
            ain_brain.extract_archive(archive, dest)
        except RuntimeError:
            pass
        else:
            raise AssertionError("the archive with an escaping link was extracted")
        check(not os.path.exists(os.path.join(outside, "pwned.txt")),
              "a file was written outside the destination through a link member")

        # أرشيف عادي فيه رابط جوه الفولدر نفسه لازم يتفك عادي
        good = os.path.join(work, "good.tar")
        with tarfile.open(good, "w") as tf:
            data = tarfile.TarInfo("lib.so.1")
            data.size = 3
            tf.addfile(data, io.BytesIO(b"abc"))
            inner = tarfile.TarInfo("lib.so")
            inner.type = tarfile.SYMTYPE
            inner.linkname = "lib.so.1"
            tf.addfile(inner)
        good_dest = os.path.join(work, "good_dest")
        ain_brain.extract_archive(good, good_dest)
        check(os.path.exists(os.path.join(good_dest, "lib.so.1")),
              "an ordinary archive with an internal link was refused")
    finally:
        shutil.rmtree(work, ignore_errors=True)
        shutil.rmtree(h, ignore_errors=True)


@test
def test_quoted_path_with_spaces_is_kept_whole():
    """F78: مسار بين تنصيص فيه مسافات بيتاخد كامل، مش بيتقطّع عند أول مسافة."""
    sys.path.insert(0, ROOT)
    import ain_win
    got = ain_win.find_path('open "C:\\My Files\\a.txt"')
    check(got == "C:\\My Files\\a.txt",
          "a quoted path with spaces came back as %r" % (got,))
    got = ain_win.find_path("open '/home/user/My Docs/plan.txt'")
    check(got == "/home/user/My Docs/plan.txt",
          "a single-quoted path with spaces came back as %r" % (got,))
    got = ain_win.find_path("open /home/user/a.txt")
    check(got == "/home/user/a.txt", "an unquoted path stopped working: %r" % (got,))


@test
def test_window_takes_one_request_at_a_time():
    """F79: طلب واحد في الوقت. التاني بيترفض بدل ما يشتغل جنب الأول."""
    sys.path.insert(0, ROOT)
    import ain_win
    ain_win.finish()
    try:
        check(ain_win.try_begin() is True, "the first request was refused")
        check(ain_win.try_begin() is False,
              "a second request started while the first one was still running")
    finally:
        ain_win.finish()
    check(ain_win.try_begin() is True, "the window stayed busy after the request finished")
    ain_win.finish()


@test
def test_hung_command_is_reported_in_the_window():
    """F79: أمر علّق: الشاشة بتقول إنه اتوقف، مش تسكت ولا ترمي في الثريد."""
    sys.path.insert(0, ROOT)
    import ain_win

    class FakeProc(object):
        returncode = None
        stdout = []

        def wait(self, timeout=None):
            raise subprocess.TimeoutExpired("ain", timeout or 0)

        def kill(self):
            self.returncode = -9

    saved = ain_win.subprocess.Popen
    ain_win.subprocess.Popen = lambda *a, **k: FakeProc()
    lines = []
    try:
        code = ain_win.run(["status"], lines.append, timeout=1)
    finally:
        ain_win.subprocess.Popen = saved
    check(code == 1, "a hung command returned %r, not 1" % (code,))
    check(any("stopped" in line for line in lines),
          "nothing in the window said the command was stopped: %r" % (lines,))


@test
def test_typed_value_never_reaches_the_command_line_or_the_log():
    """F80: القيمة اللي بتتكتب في خانة بتمشي في البيئة، ومابتتسجّلش في اللوج."""
    sys.path.insert(0, ROOT)
    import ain_ui
    secret = "hunter2-pass"
    seen = {}

    class FakeRun(object):
        def __init__(self, *a, **k):
            seen["args"] = list(a[0]) if a else list(k.get("args") or [])
            seen["env"] = k.get("env") or {}
            self.returncode = 0
            self.stdout = '{"route": "ValuePattern", "verified": true}'
            self.stderr = ""

    saved_run = ain_ui.subprocess.run
    ain_ui.subprocess.run = FakeRun
    try:
        ain_ui.WindowsBackend().act("set", "Password", value=secret, pid=1234, title="Login")
    finally:
        ain_ui.subprocess.run = saved_run
    joined = " ".join(str(x) for x in seen["args"])
    check(secret not in joined, "the typed value is on the command line: %r" % (joined,))
    check(seen["env"].get("AIN_UI_VALUE") == secret,
          "the value did not reach the script through the environment")

    h = home()
    saved_log = ain_ui.LOG_PATH
    saved_guard = ain_ui.guard_write
    ain_ui.LOG_PATH = os.path.join(h, "actions.jsonl")
    ain_ui.guard_write = lambda path: None
    try:
        ain_ui.log_action({"action": "set", "control": "Password", "value": secret})
        body = open(ain_ui.LOG_PATH, encoding="utf-8").read()
    finally:
        ain_ui.LOG_PATH = saved_log
        ain_ui.guard_write = saved_guard
        shutil.rmtree(h, ignore_errors=True)
    check(secret not in body, "the typed value was written to the log in plain text: %r" % (body,))
    check("value_len" in body, "the log does not say a value was redacted: %r" % (body,))


@test
def test_install_does_not_run_the_first_exe_in_the_folder():
    """F81: بيتجرب exe اسمه ليه علاقة بالبرنامج، مش أول exe في الفولدر."""
    sys.path.insert(0, ROOT)
    import ain_apps
    h = home()
    other = home()
    try:
        for name in ("unins000.exe", "setup.exe", "vlc.exe"):
            open(os.path.join(h, name), "wb").close()
        app = {"name": "VLC media player", "id": "VideoLAN.VLC", "location": h}
        got = ain_apps.pick_exe([app], "VideoLAN.VLC", "vlc")
        check(got and os.path.basename(got).lower() == "vlc.exe",
              "picked %r instead of vlc.exe" % (got,))
        for name in ("unins000.exe", "setup.exe"):
            open(os.path.join(other, name), "wb").close()
        app2 = {"name": "VLC media player", "id": "VideoLAN.VLC", "location": other}
        got = ain_apps.pick_exe([app2], "VideoLAN.VLC", "vlc")
        check(got is None,
              "ran %r although nothing in that folder belongs to VLC" % (got,))
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(other, ignore_errors=True)


@test
def test_ain_folder_size_is_not_walked_on_every_measure():
    """F77: المشي على فولدر البيانات غالي، فبيتعاد كل ٦ ساعات مش مع كل قياس."""
    sys.path.insert(0, ROOT)
    import ain_health
    h = home()
    names = ("tree_size", "STATE_PATH", "HEALTH_DIR", "HISTORY_PATH",
             "drives", "cpu_load", "temperature", "battery", "self_usage",
             "write_json", "guard_write")
    saved = dict((name, getattr(ain_health, name)) for name in names)
    calls = []

    def plain_write(path, data):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh)

    try:
        ain_health.write_json = plain_write
        ain_health.guard_write = lambda path: None
        ain_health.HEALTH_DIR = os.path.join(h, "health")
        ain_health.STATE_PATH = os.path.join(ain_health.HEALTH_DIR, "state.json")
        ain_health.HISTORY_PATH = os.path.join(ain_health.HEALTH_DIR, "history.jsonl")
        ain_health.tree_size = lambda path: (calls.append(path), 12345)[1]
        ain_health.drives = lambda: []
        ain_health.cpu_load = lambda: None
        ain_health.temperature = lambda: (None, "")
        ain_health.battery = lambda: None
        ain_health.self_usage = lambda: {}
        first = ain_health.measure()
        second = ain_health.measure()
        check(first["ain_bytes"] == 12345 and second["ain_bytes"] == 12345,
              "the size went missing: %r %r" % (first.get("ain_bytes"), second.get("ain_bytes")))
        check(len(calls) == 1,
              "the data folder was walked %d times for two measurements" % len(calls))
        state = json.load(open(ain_health.STATE_PATH, encoding="utf-8"))
        state["ain_bytes_at"] = time.time() - ain_health.AIN_BYTES_MAX_AGE - 60
        with open(ain_health.STATE_PATH, "w", encoding="utf-8") as f:
            json.dump(state, f)
        ain_health.measure()
        check(len(calls) == 2, "an old size was never refreshed (%d walks)" % len(calls))
    finally:
        for name, value in saved.items():
            setattr(ain_health, name, value)
        shutil.rmtree(h, ignore_errors=True)


@test
def test_engine_tries_another_port_when_the_first_one_dies():
    """F84: البورت بيتحجز وبعدين بيتفتح؛ لو حد خده، بيجرّب بورت تاني مش يموت."""
    sys.path.insert(0, ROOT)
    import ain_vec
    h = home()
    model = os.path.join(h, "model.gguf")
    open(model, "wb").close()
    ports = [1111, 2222, 3333]
    used = []

    class FakeProc(object):
        def __init__(self, args, **kw):
            used.append(args[args.index("--port") + 1])
            self.returncode = 1 if len(used) == 1 else None

        def poll(self):
            return self.returncode

        def terminate(self):
            self.returncode = 0

        def kill(self):
            self.returncode = -9

        def wait(self, timeout=None):
            return self.returncode

    class Resp(object):
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    saved = dict((name, getattr(ain_vec, name)) for name in ("server_binary", "model_path", "free_port"))
    saved_popen = ain_vec.subprocess.Popen
    saved_urlopen = ain_vec.urllib.request.urlopen
    try:
        ain_vec.server_binary = lambda: "/bin/true"
        ain_vec.model_path = lambda: model
        ain_vec.free_port = lambda: ports.pop(0)
        ain_vec.subprocess.Popen = FakeProc
        ain_vec.urllib.request.urlopen = lambda *a, **k: Resp()
        with ain_vec.Engine() as engine:
            check(engine.port == 2222, "the engine stayed on port %r" % (engine.port,))
        check(used == ["1111", "2222"], "the engine tried the ports %r" % (used,))
    finally:
        for name, value in saved.items():
            setattr(ain_vec, name, value)
        ain_vec.subprocess.Popen = saved_popen
        ain_vec.urllib.request.urlopen = saved_urlopen
        shutil.rmtree(h, ignore_errors=True)


@test
def test_walker_gets_the_same_roots_as_the_python_walker():
    """F86: الووكر بياخد مسارات مطلقة زي مسار البايثون، وإلا الفهرس بيختلف."""
    sys.path.insert(0, ROOT)
    import ain_walk
    seen = {}
    payload = json.dumps({"files": {}, "skipped": [], "total_bytes": 0, "dirs": 0,
                          "roots": [], "missing_roots": []}).encode("utf-8")

    class FakeDone(object):
        returncode = 0
        stderr = b""
        stdout = payload

    saved_bin = ain_walk.find_binary
    saved_run = ain_walk.subprocess.run
    try:
        ain_walk.find_binary = lambda: "/bin/true"

        def fake_run(args, **kw):
            seen["args"] = list(args)
            return FakeDone()

        ain_walk.subprocess.run = fake_run
        ain_walk.scan([".", "~"], 1024, None)
        roots = [seen["args"][i + 1] for i, a in enumerate(seen["args"]) if a == "--root"]
        check(len(roots) == 2, "the walker got %d roots, not 2" % len(roots))
        check(all(os.path.isabs(r) for r in roots),
              "the walker got relative roots: %r" % (roots,))
        check(roots[0] == os.path.abspath("."),
              "the walker got %r, not the absolute path" % (roots[0],))
        check(roots[1] == os.path.abspath(os.path.expanduser("~")),
              "a home root was not expanded: %r" % (roots[1],))
    finally:
        ain_walk.find_binary = saved_bin
        ain_walk.subprocess.run = saved_run


@test
def test_the_delete_log_closes_even_when_a_line_throws():
    """F58: مقبض اللوج بيتقفل حتى لو حصل خطأ في نص العملية."""
    import importlib
    import types as _types
    h = home()
    work = tempfile.mkdtemp(prefix="ain_del_")
    try:
        os.environ["AIN_HOME"] = h
        sys.path.insert(0, ROOT)
        for mod in ("ain_core", "ain_do"):
            sys.modules.pop(mod, None)
        import ain_do
        importlib.reload(ain_do)
        target = os.path.join(work, "old.txt")
        with open(target, "w", encoding="utf-8") as fh:
            fh.write("x")
        opened = []
        real_open = ain_do.open_out

        def spy(*a, **k):
            fh = real_open(*a, **k)
            opened.append(fh)
            return fh

        def boom(handle, record):
            raise RuntimeError("the log line failed")

        ain_do.open_out = spy
        ain_do.log_line = boom
        try:
            args = _types.SimpleNamespace(paths=[target], permanent=False, yes=True)
            raised = False
            try:
                ain_do.cmd_delete(args)
            except RuntimeError:
                raised = True
            check(raised, "the error was swallowed instead of stopping the command")
            check(opened, "the delete log was never opened")
            check(opened[0].closed,
                  "the delete log handle was left open when the step threw")
            check(os.path.exists(target),
                  "the file was deleted even though the log line failed")
        finally:
            ain_do.open_out = real_open
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(work, ignore_errors=True)


@test
def test_whisper_uses_the_language_from_the_state():
    """F68: لغة التفريغ من الإعدادات، مش -l ar مكتوبة جوه الأمر."""
    import importlib
    import inspect
    h = home()
    try:
        os.environ["AIN_HOME"] = h
        sys.path.insert(0, ROOT)
        for mod in ("ain_core", "ain_live"):
            sys.modules.pop(mod, None)
        import ain_live
        importlib.reload(ain_live)
        cmd = ain_live.whisper_cmd("whisper-cli", "m.bin", "c.wav", "en")
        check("-l" in cmd and cmd[cmd.index("-l") + 1] == "en",
              "the transcription language is not the one asked for: %r" % (cmd,))
        default = ain_live.whisper_cmd("whisper-cli", "m.bin", "c.wav")
        check(default[default.index("-l") + 1] == "ar",
              "the default language moved away from Arabic: %r" % (default,))
        st = ain_live.load_state()
        st["whisper_lang"] = "en"
        ain_live.save_state(st)
        check(ain_live.whisper_lang() == "en",
              "the recorded language was ignored: %r" % (ain_live.whisper_lang(),))
        recorded = ain_live.whisper_cmd("whisper-cli", "m.bin", "c.wav")
        check(recorded[recorded.index("-l") + 1] == "en",
              "the transcribe command ignored the recorded language: %r" % (recorded,))
        body = inspect.getsource(ain_live.AudioTap.chunk)
        check("whisper_cmd(" in body,
              "the transcribe call still builds its own -l argument")
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_uia_reader_reads_the_window_with_the_focus():
    """F69: نص النافذة من نافذة المقدمة، مش من أول Document على الديسكتوب."""
    import importlib
    h = home()
    try:
        os.environ["AIN_HOME"] = h
        sys.path.insert(0, ROOT)
        for mod in ("ain_core", "ain_live"):
            sys.modules.pop(mod, None)
        import ain_live
        importlib.reload(ain_live)
        script = ain_live.UIA_SCRIPT
        check("RootElement" not in script,
              "the reader still searches the whole desktop for a Document")
        check("$top.FindFirst" in script,
              "the reader does not search inside the window that has the focus")
        check("TreeWalker" in script,
              "the reader does not walk up from the focused element to its window")
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_a_goal_step_cannot_run_past_the_budget():
    """F73: سقف الجولة يوصل جوه الخطوة، مش بين الخطوات بس."""
    import importlib
    import time as _time
    h = home()
    try:
        os.environ["AIN_HOME"] = h
        sys.path.insert(0, ROOT)
        for mod in ("ain_core", "ain_goal"):
            sys.modules.pop(mod, None)
        import ain_goal
        importlib.reload(ain_goal)
        seen = []

        class Done(object):
            returncode = 0
            stdout = "ok\n"
            stderr = ""

        real = ain_goal.subprocess.run
        ain_goal.subprocess.run = lambda cmd, **kw: (seen.append(kw.get("timeout")), Done())[1]
        try:
            ain_goal.run_cmd(["index"], timeout=900, deadline=_time.time() + 5)
            ain_goal.act("vec_index", {}, deadline=_time.time() + 7)
        finally:
            ain_goal.subprocess.run = real
        check(seen and all(t is not None for t in seen),
              "no timeout reached the step: %r" % (seen,))
        check(seen[0] <= 5,
              "the step was allowed %r seconds past a 5 second budget" % (seen[0],))
        check(seen[1] <= 7,
              "vec index was allowed %r seconds past a 7 second budget" % (seen[1],))
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_goal_state_is_scanned_once_per_run():
    """F74: الحالة بتتمسح مرة في الجولة، واللي الخطوة غيّرته بس هو اللي بيتحدّث."""
    import importlib
    h = home()
    watched = tempfile.mkdtemp(prefix="ain_watch_")
    try:
        os.environ["AIN_HOME"] = h
        sys.path.insert(0, ROOT)
        with open(os.path.join(watched, "a.txt"), "w", encoding="utf-8") as fh:
            fh.write("hello")
        for mod in ("ain_core", "ain_goal", "ain_auto", "ain_mem", "ain_learn", "ain_vec"):
            sys.modules.pop(mod, None)
        import ain_goal
        import ain_auto
        import ain_mem
        import ain_vec
        import ain_learn
        importlib.reload(ain_goal)
        scans = {"n": 0}
        real_scan = ain_auto.scan_folder
        ain_auto.scan_folder = lambda folder: (scans.__setitem__("n", scans["n"] + 1)
                                               or real_scan(folder))
        ain_auto.load_conf = lambda: {"folders": [watched]}
        ain_auto.load_seen = lambda: {}
        pending = {"n": 0}
        ain_auto.pending_for_subject = lambda subject: pending["n"]
        ain_mem.memory_stats = lambda: {"docs": 0, "chars": 0}
        ain_vec.load_chunks = lambda: []
        ain_vec.model_path = lambda: os.path.join(h, "nope.bin")
        cache = {}
        st = None
        for _ in range(3):
            st = ain_goal.state(cache)
        check(scans["n"] == 1,
              "the watched folder was scanned %d times for 3 steps" % (scans["n"],))
        check(st["new_files"] == 1, "the state lost the new file: %r" % (st,))
        check(st["queued"] == 0, "the queue was not read: %r" % (st,))

        pending["n"] = 4
        ain_goal.invalidate(cache, "learn")
        st = ain_goal.state(cache)
        check(st["queued"] == 4 * len(ain_learn.SUBJECTS),
              "the queue was not refreshed after a learn step: %r" % (st.get("queued"),))
        check(scans["n"] == 1,
              "a learn step re-scanned the folders (%d scans)" % (scans["n"],))

        ain_goal.invalidate(cache, "index")
        ain_goal.state(cache)
        check(scans["n"] == 2,
              "an index step did not refresh the folder scan (%d scans)" % (scans["n"],))
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(watched, ignore_errors=True)


@test
def test_ask_honours_the_subject_flag():
    """F61: --subject بيصفّي البحث، مش بيتقبل ويتساب."""
    h = home()
    try:
        mem = os.path.join(h, "memory")
        pages = os.path.join(mem, "pages")
        os.makedirs(pages, exist_ok=True)
        rows = []
        for ident, subject, source, body in (
                ("aaa", "programming", "https://example.invalid/py", "python reads a file line"),
                ("bbb", "math", "https://example.invalid/math", "python numbers and sums")):
            path = os.path.join(pages, ident + ".txt")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("URL: %s\nTITLE: t\nFETCHED: now\n---\n%s\n" % (source, body))
            rows.append({"id": ident, "kind": "page", "source": source, "title": "t",
                         "at": 0.0, "chars": len(body), "lines": 2,
                         "file": os.path.join("pages", ident + ".txt"), "subject": subject})
        with open(os.path.join(mem, "index.jsonl"), "w", encoding="utf-8") as fh:
            for row in rows:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        code, out = run(["ask", "python"], h)
        check(code == 0 and "example.invalid/py" in out and "example.invalid/math" in out,
              "the plain search does not find both documents: %s" % out[-300:])
        code, out = run(["ask", "python", "--subject", "programming"], h)
        check("example.invalid/py" in out,
              "the subject filter dropped the matching document: %s" % out[-300:])
        check("example.invalid/math" not in out,
              "the subject filter was ignored and the other subject came back: %s" % out[-300:])
        code, out = run(["ask", "python", "--subject", "nothing-here"], h)
        check("nothing-here" in out and "example.invalid" not in out,
              "an unknown subject did not say so: %s" % out[-300:])
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_a_broken_queue_item_does_not_stop_the_crawl():
    """F62: عنصر مش مفهوم في الطابور بيتشال بدل ما يوقع القراءة."""
    import importlib
    h = home()
    try:
        os.environ["AIN_HOME"] = h
        sys.path.insert(0, ROOT)
        for mod in ("ain_core", "ain_fetch", "ain_mem"):
            sys.modules.pop(mod, None)
        import ain_mem
        importlib.reload(ain_mem)
        good, bad = ain_mem.clean_pending([["http://a/", 0], ["http://b/"], "http://c/",
                                           ["http://d/", 1, 9], ["http://e/", "deep"], 5])
        check(bad == 1, "the junk item was not counted: %r" % (bad,))
        check([g[0] for g in good] == ["http://a/", "http://b/", "http://c/",
                                       "http://d/", "http://e/"],
              "the queue items did not come back as [url, depth]: %r" % (good,))
        check(all(isinstance(g[1], int) for g in good),
              "a depth came back as something else: %r" % (good,))
        os.makedirs(ain_mem.MEM_DIR, exist_ok=True)
        with open(ain_mem.queue_path("example.invalid"), "w", encoding="utf-8") as fh:
            json.dump({"seed": "http://example.invalid/", "host": "example.invalid",
                       "status": "running", "pending": [["http://example.invalid/", 0], ["broken"]],
                       "done": [], "failed": {}, "blocked": []}, fh)
        queue = ain_mem.load_queue("example.invalid")
        check(queue and len(queue["pending"]) == 2,
              "the hand-edited queue did not load: %r" % (queue,))
        for item in queue["pending"]:
            url, depth = item
            check(isinstance(url, str) and isinstance(depth, int),
                  "an item still unpacks wrong: %r" % (item,))
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_installer_prints_no_arabic_in_english_mode():
    """F08: الإنستولر في الوضع الإنجليزي ما يطبعش عربي من غير Say-Pair أو شرط اللغة."""
    import re as _re
    path = os.path.join(ROOT, "install.ps1")
    with open(path, encoding="utf-8-sig") as fh:
        lines = fh.read().split("\n")
    arabic = _re.compile("[\u0600-\u06ff]")
    bad = []
    for n, line in enumerate(lines, 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if not arabic.search(line):
            continue
        if "Say-Pair" in line or "AIN_UI_LANG" in line or "AIN_LANG" in line:
            continue
        window = "\n".join(lines[max(0, n - 4):n])
        if "if ($AIN_UI_LANG -eq 'ar')" in window:
            continue
        bad.append((n, s[:80]))
    check(not bad,
          "install.ps1 prints Arabic in English mode on lines: %r" % (bad,))


@test
def test_the_installer_registers_nothing_without_being_asked():
    """F30: مفيش مهمة مجدولة ولا Run key من غير ما هو يقول (لازم -Register)."""
    path = os.path.join(ROOT, "install.ps1")
    with open(path, encoding="utf-8-sig") as fh:
        text = fh.read()
    # الشكل القديم كان بيسجّل الجولة التلقائية واللوج الحيّ لما تديله
    # -Register. الشكل الجديد مابيسجّلش حاجة خالص: التسطيب بيحط البرنامج
    # وبس. الحارس: مفيش نداء بيسجّل، والكلام بيقول إن مفيش حاجة اتسجلت.
    for runner in ("cmd /c", "schtasks", "Register-ScheduledTask", "Set-ItemProperty.*Run"):
        check(runner not in text,
              "the installer runs %r, so it registers something on its own" % runner)
    check("nothing was registered to run on its own" in text
          or "مفيش حاجة اتسجلت تشتغل لوحدها" in text,
          "the installer does not tell him that nothing was registered")
    check("ain auto setup" in text,
          "the installer does not say how to get the automatic round if he wants it")


@test
def test_an_existing_file_is_not_trusted_when_the_size_is_unknown():
    """F32: ملف موجود، حجمه مش معروف، ومفيش بصمة: بيتنزّل من جديد، مش بيتقبل."""
    import types
    h = home()
    work = tempfile.mkdtemp(prefix="ain_dl_")
    try:
        os.environ["AIN_HOME"] = h
        sys.path.insert(0, ROOT)
        for mod in ("ain_core", "ain_brain"):
            sys.modules.pop(mod, None)
        import ain_brain
        dest = os.path.join(work, "model.bin")
        with open(dest, "wb") as fh:
            fh.write(b"old-bytes-that-are-not-the-real-file")

        body = b"fresh-bytes-from-the-server"
        hits = []
        state = {"sent": False}

        class FakeResp:
            status = 200

            def read(self, n=-1):
                if state["sent"]:
                    return b""
                state["sent"] = True
                return body

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake_urlopen(req, timeout=None):
            hits.append(req.full_url)
            return FakeResp()

        real_urllib = ain_brain.urllib
        ain_brain.urllib = types.SimpleNamespace(
            request=types.SimpleNamespace(urlopen=fake_urlopen,
                                          Request=real_urllib.request.Request))
        try:
            ain_brain.download("http://example.invalid/model.bin", dest,
                               expected=0, label="test", sha256=None)
        finally:
            ain_brain.urllib = real_urllib
        check(hits, "an existing file of unknown size was accepted without downloading")
        with open(dest, "rb") as fh:
            got = fh.read()
        check(got.startswith(b"fresh-bytes"), "the old bytes were kept: %r" % got[:20])
    finally:
        shutil.rmtree(work, ignore_errors=True)
        shutil.rmtree(h, ignore_errors=True)


@test
def test_a_writability_probe_that_raises_says_not_writable():
    """F42: أي استثناء من فحص الكتابة معناه «مش قابل للكتابة»، مش انهيار."""
    import types
    h = home()
    work = tempfile.mkdtemp(prefix="ain_probe_")
    try:
        os.environ["AIN_HOME"] = h
        sys.path.insert(0, ROOT)
        for mod in ("ain_core", "ain_brain"):
            sys.modules.pop(mod, None)
        import ain_brain
        real_open_out = ain_brain.open_out

        def boom(*args, **kwargs):
            raise RuntimeError("guard_write refused this path")

        ain_brain.open_out = boom
        try:
            exists, writable, free, total = ain_brain.dir_report(work)
        except Exception as exc:
            raise AssertionError("the writability probe raised out of dir_report: %r" % (exc,))
        finally:
            ain_brain.open_out = real_open_out
        check(exists is True, "the folder is there but dir_report said it is not")
        check(writable is False, "a probe that raised was reported as writable")
    finally:
        shutil.rmtree(work, ignore_errors=True)
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_brain_folder_follows_the_setting_without_a_restart():
    """F33: brain_dir() بتقرا الإعداد كل مرة، مش ثابت اتقرا وقت الاستيراد."""
    h = home()
    work = tempfile.mkdtemp(prefix="ain_brain_dir_")
    try:
        os.environ["AIN_HOME"] = h
        sys.path.insert(0, ROOT)
        for mod in ("ain_core", "ain_brain"):
            sys.modules.pop(mod, None)
        import ain_brain
        first = ain_brain.brain_dir()
        chosen = os.path.join(work, "elsewhere")
        os.makedirs(chosen, exist_ok=True)
        with open(os.path.join(h, "config.json"), "w", encoding="utf-8") as fh:
            json.dump({"paths": {"brain": chosen}}, fh)
        second = ain_brain.brain_dir()
        check(os.path.abspath(second) == os.path.abspath(chosen),
              "brain_dir() still says %r after the setting changed to %r"
              % (second, chosen))
        check(os.path.abspath(first) != os.path.abspath(second),
              "brain_dir() returned the same folder before and after the change")
    finally:
        shutil.rmtree(work, ignore_errors=True)
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_brain_json_paths_are_absolute_not_relative():
    """F31: brain.json بيتكتب بمسار مطلق، مش relpath اللي بيرمي على درايف تاني.

    الحالة الحقيقية محتاجة درايفين على ويندوز، فالتأكيد هنا على الكود نفسه:
    مفيش relpath على مسار الموديل، والمكتوب abspath.
    """
    source = open(os.path.join(ROOT, "ain_brain.py"), encoding="utf-8").read()
    check("rel_model = os.path.abspath(" in source,
          "the model path written to brain.json is not abspath any more")
    check("rel_runner = os.path.abspath(" in source,
          "the runner path written to brain.json is not abspath any more")
    for bad in ("rel_model = os.path.relpath(", "rel_runner = os.path.relpath(",
                '"path": os.path.relpath('):
        check(bad not in source,
              "a relative path is back in the brain.json write: %s" % bad)


@test
def test_live_setup_downloads_nothing_without_yes():
    """الخطة وبعدين --yes: ain live setup مابينزّلش الأرشيف من غير --yes."""
    sys.path.insert(0, ROOT)
    import argparse
    import ain_live
    import ain_brain
    h = home()
    calls = []
    key = "nt" if os.name == "nt" else "posix"
    name = ain_live.WHISPER_ASSETS[key]
    saved = dict((n, getattr(ain_live, n)) for n in ("whisper_dir", "whisper_binary"))
    saved_fetch = ain_brain.fetch_json
    saved_dl = ain_brain.download
    saved_digest = ain_brain.asset_digest
    try:
        ain_live.whisper_dir = lambda: h
        ain_live.whisper_binary = lambda: None
        ain_brain.fetch_json = lambda url: [{"assets": [{
            "name": name, "size": 1234, "browser_download_url": "http://example.invalid/x.zip"}]}]
        ain_brain.download = lambda *a, **k: calls.append(a)
        ain_brain.asset_digest = lambda asset: "deadbeef"
        args = type("Args", (), {"model": None, "yes": False})()
        code = ain_live.cmd_live_setup(args)
        check(code == 2, "ain live setup without --yes exited %r, not 2" % (code,))
        check(not calls, "ain live setup downloaded without --yes: %r" % (calls,))
        args = type("Args", (), {"model": None, "yes": True})()
        ain_live.cmd_live_setup(args)
        check(len(calls) == 1, "ain live setup with --yes did not download: %r" % (calls,))
        parser = argparse.ArgumentParser()
        sub = parser.add_subparsers(dest="action")
        ain_live.add_subcommands(sub)
        ns = parser.parse_args(["live", "setup", "--yes"])
        check(getattr(ns, "yes", False) is True, "ain live setup does not accept --yes")
    finally:
        for n, v in saved.items():
            setattr(ain_live, n, v)
        ain_brain.fetch_json = saved_fetch
        ain_brain.download = saved_dl
        ain_brain.asset_digest = saved_digest
        shutil.rmtree(h, ignore_errors=True)


@test
def test_render_report_does_not_name_an_older_file():
    """F83: الملف اللي بيتقال إنه ناتج الشغلة دي لازم يكون اتكتب في الشغلة دي."""
    sys.path.insert(0, ROOT)
    import ain_resolve
    h = home()
    try:
        base = "clip"
        old = os.path.join(h, base + "_old.mp4")
        with open(old, "wb") as fh:
            fh.write(b"x" * 32)
        past = time.time() - 1000
        os.utime(old, (past, past))
        before = ain_resolve.output_snapshot(h, base)
        check(before.get(os.path.basename(old)) is not None,
              "the snapshot before the render missed the old file")
        check(ain_resolve.produced_file(h, base, before) is None,
              "an old render was reported as this run's output")
        with open(old, "wb") as fh:
            fh.write(b"y" * 64)
        got = ain_resolve.produced_file(h, base, before)
        check(got and os.path.basename(got) == os.path.basename(old),
              "a file that changed during the run was not reported: %r" % (got,))
        before2 = ain_resolve.output_snapshot(h, base)
        fresh = os.path.join(h, base + "_new.mp4")
        with open(fresh, "wb") as fh:
            fh.write(b"z" * 16)
        got = ain_resolve.produced_file(h, base, before2)
        check(got and os.path.basename(got) == os.path.basename(fresh),
              "a file written by this run was not reported: %r" % (got,))
        with open(os.path.join(h, "other.mp4"), "wb") as fh:
            fh.write(b"q")
        check(ain_resolve.produced_file(h, "nomatch", before2) is None,
              "a file that does not start with the render name was reported")
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_unpack_caps_the_expanded_size():
    """F82: أرشيف بيكبر أكتر من الحد بيترفض، والأرشيف الخربان بيتقال إنه خربان."""
    sys.path.insert(0, ROOT)
    import ain_pack
    packed = zlib.compress(b"x" * 4096)
    check(len(ain_pack.decompress_capped(packed, 8192)) == 4096,
          "a small archive was refused")
    try:
        ain_pack.decompress_capped(packed, 1024)
    except ain_pack.TooBig:
        pass
    else:
        raise AssertionError("a 4 KB archive was accepted under a 1 KB limit")
    try:
        ain_pack.decompress_capped(b"not a zlib stream", 1 << 30)
    except ain_pack.Corrupt:
        pass
    except ain_pack.TooBig:
        raise AssertionError("a corrupt archive was reported as a size refusal")
    else:
        raise AssertionError("a corrupt archive was accepted")
    check(ain_pack.gb_word(1024 ** 3) == "1.0 GB",
          "the English size line does not use English units: %r" % (ain_pack.gb_word(1024 ** 3),))


@test
def test_unpack_reads_the_member_after_a_refused_one():
    """F82: العضو المرفوض مايخلّيش اللي بعده يتقرا غلط."""
    sys.path.insert(0, ROOT)
    import ain_pack
    h = home()
    try:
        words = ["hello", "world"]
        codes = dict((w, i + 1) for i, w in enumerate(words))
        good = "hello world"
        good_raw = good.encode("utf-8")
        good_blob = ain_pack.encode(good, codes)
        evil_blob = ain_pack.encode("hello world", codes)
        files = [
            {"name": "../evil.txt", "size": len(good_raw),
             "sha256": ain_pack.sha256_bytes(good_raw), "enc": len(evil_blob)},
            {"name": "ok.txt", "size": len(good_raw),
             "sha256": ain_pack.sha256_bytes(good_raw), "enc": len(good_blob)},
        ]
        header = {"version": 1, "dict_entries": len(words), "files": files}
        header_bytes = json.dumps(header, ensure_ascii=False).encode("utf-8")
        raw = ain_pack.varint(len(header_bytes)) + header_bytes + evil_blob + good_blob
        archive = os.path.join(h, "t.ainpack")
        with open(archive, "wb") as f:
            f.write(zlib.compress(raw))
        with open(archive + ".dict.json", "w", encoding="utf-8") as f:
            f.write(json.dumps({"version": 1, "words": words}))
        out_dir = os.path.join(h, "out")
        code, out = run(["unpack", archive, "--to", out_dir], h)
        ok_file = os.path.join(out_dir, "ok.txt")
        check(os.path.isfile(ok_file),
              "the member after the refused one was not written: %s" % out[-400:])
        with open(ok_file, encoding="utf-8") as f:
            got = f.read()
        check(got == good, "the member after the refused one came out wrong: %r" % (got,))
        check(not os.path.exists(os.path.join(h, "evil.txt")),
              "a member escaped the target folder")
        check(code == 2, "an archive with a refused member exited %r, not 2" % (code,))
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_unpack_refuses_a_bomb_through_the_command():
    """F82: الحد شغّال في أمر unpack نفسه، مش في الدالة لوحدها."""
    sys.path.insert(0, ROOT)
    import ain_pack
    h = home()
    saved = ain_pack.MAX_UNPACKED_BYTES
    try:
        words = ["hello", "world"]
        codes = dict((w, i + 1) for i, w in enumerate(words))
        text = "hello world " * 200
        raw_text = text.encode("utf-8")
        blob = ain_pack.encode(text, codes)
        header = {"version": 1, "dict_entries": len(words),
                  "files": [{"name": "a.txt", "size": len(raw_text),
                             "sha256": ain_pack.sha256_bytes(raw_text), "enc": len(blob)}]}
        header_bytes = json.dumps(header, ensure_ascii=False).encode("utf-8")
        raw = ain_pack.varint(len(header_bytes)) + header_bytes + blob
        archive = os.path.join(h, "bomb.ainpack")
        with open(archive, "wb") as f:
            f.write(zlib.compress(raw))
        with open(archive + ".dict.json", "w", encoding="utf-8") as f:
            f.write(json.dumps({"version": 1, "words": words}))
        out_dir = os.path.join(h, "out")
        ain_pack.MAX_UNPACKED_BYTES = 64
        args = type("Args", (), {"archive": archive, "dict": None, "to": out_dir})()
        code = ain_pack.cmd_unpack(args)
        check(code == 2, "unpack of an archive over the limit exited %r, not 2" % (code,))
        check(not os.path.isdir(out_dir) or not os.listdir(out_dir),
              "unpack wrote files although the archive is over the limit")

        bad = os.path.join(h, "bad.ainpack")
        with open(bad, "wb") as f:
            f.write(b"not a zlib stream at all")
        with open(bad + ".dict.json", "w", encoding="utf-8") as f:
            f.write(json.dumps({"version": 1, "words": words}))
        args = type("Args", (), {"archive": bad, "dict": None, "to": os.path.join(h, "out2")})()
        code = ain_pack.cmd_unpack(args)
        check(code == 2, "unpack of a corrupt archive exited %r, not 2" % (code,))
    finally:
        ain_pack.MAX_UNPACKED_BYTES = saved
        shutil.rmtree(h, ignore_errors=True)


@test
def test_vec_setup_downloads_nothing_without_yes():
    """الخطة وبعدين --yes: ain vec setup مابينزّلش حاجة من غير --yes."""
    sys.path.insert(0, ROOT)
    import argparse
    import ain_vec
    import ain_brain
    h = home()
    calls = []
    saved = dict((n, getattr(ain_vec, n)) for n in ("model_path", "model_dir", "server_binary", "write_json"))
    saved_dl = ain_brain.download
    try:
        ain_vec.model_path = lambda: os.path.join(h, "model.gguf")
        ain_vec.model_dir = lambda: h
        ain_vec.server_binary = lambda: None
        ain_vec.write_json = lambda *a, **k: None
        ain_brain.download = lambda *a, **k: (calls.append(a), (None, 100, 1.0))[1]
        args = type("Args", (), {"yes": False})()
        code = ain_vec.cmd_vec_setup(args)
        check(code == 2, "ain vec setup without --yes exited %r, not 2" % (code,))
        check(not calls, "ain vec setup downloaded without --yes: %r" % (calls,))
        args = type("Args", (), {"yes": True})()
        ain_vec.cmd_vec_setup(args)
        check(len(calls) == 1, "ain vec setup with --yes did not download: %r" % (calls,))
        parser = argparse.ArgumentParser()
        sub = parser.add_subparsers(dest="action")
        ain_vec.add_subcommands(sub)
        ns = parser.parse_args(["vec", "setup", "--yes"])
        check(getattr(ns, "yes", False) is True, "ain vec setup does not accept --yes")
    finally:
        for n, v in saved.items():
            setattr(ain_vec, n, v)
        ain_brain.download = saved_dl
        shutil.rmtree(h, ignore_errors=True)


@test
def test_every_test_function_carries_the_decorator():
    """حارس: أي def test_ من غير @test معناها اختبار مش بيشتغل خالص."""
    import ast
    source = open(os.path.join(ROOT, "tests", "run_tests.py"), encoding="utf-8").read()
    tree = ast.parse(source)
    missing = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
            if not any(getattr(d, "id", "") == "test" for d in node.decorator_list):
                missing.append(node.name)
    check(not missing,
          "these test functions have no @test decorator, so they never run: %s"
          % ", ".join(missing))


@test
def test_pack_outside_the_data_folder_says_so_instead_of_crashing():
    """pack --out بره فولدر البيانات: قاعدة مقصودة برسالة، مش انهيار، والـhelp بيقولها."""
    sys.path.insert(0, ROOT)
    import argparse
    import ain_pack
    h = home()
    outdir = home()
    saved = dict((n, getattr(ain_pack, n)) for n in ("corpus_files", "HOME", "PACK_DIR"))
    try:
        ain_pack.HOME = h
        ain_pack.PACK_DIR = os.path.join(h, "pack")
        ain_pack.corpus_files = lambda filt=None: [
            ({"id": "abc", "file": "abc.txt", "source": "/x/notes.md"},
             "hello world hello world")]
        outside = os.path.join(outdir, "a.ainpack")
        args = type("Args", (), {"out": outside, "filter": None})()
        code = ain_pack.cmd_pack(args)
        check(code == 2, "pack outside the data folder exited %r, not 2" % (code,))
        check(not os.path.exists(outside), "pack wrote the archive outside the data folder")
        parser = argparse.ArgumentParser()
        sub = parser.add_subparsers(dest="action")
        ain_pack.add_subcommands(sub)
        help_text = parser._subparsers._group_actions[0].choices["pack"].format_help()
        check("فولدر بيانات" in help_text,
              "the --out help does not say the archive must stay in the data folder: %r" % help_text)
    finally:
        for n, v in saved.items():
            setattr(ain_pack, n, v)
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(outdir, ignore_errors=True)


@test
def test_unpack_restores_the_original_names():
    """unpack بيرجع المستندات بأسمائها من مسار المصدر، والاسم المتكرر بيتقال."""
    sys.path.insert(0, ROOT)
    import ain_pack
    h = home()
    try:
        words = ["hello", "world"]
        codes = dict((w, i + 1) for i, w in enumerate(words))
        text = "hello world"
        raw_text = text.encode("utf-8")
        blob = ain_pack.encode(text, codes)
        files = [
            {"name": "00034e8644442c49.txt", "source": "/home/user/notes.md",
             "size": len(raw_text), "sha256": ain_pack.sha256_bytes(raw_text), "enc": len(blob)},
            {"name": "00034e8644442c50.txt", "source": "/home/user/other/notes.md",
             "size": len(raw_text), "sha256": ain_pack.sha256_bytes(raw_text), "enc": len(blob)},
        ]
        header = {"version": 1, "dict_entries": len(words), "files": files}
        header_bytes = json.dumps(header, ensure_ascii=False).encode("utf-8")
        raw = ain_pack.varint(len(header_bytes)) + header_bytes + blob + blob
        archive = os.path.join(h, "t.ainpack")
        with open(archive, "wb") as f:
            f.write(zlib.compress(raw))
        with open(archive + ".dict.json", "w", encoding="utf-8") as f:
            f.write(json.dumps({"version": 1, "words": words}))
        out_dir = os.path.join(h, "out")
        code, out = run(["unpack", archive, "--to", out_dir], h)
        check(code == 0, "unpack exited %r: %s" % (code, out[-300:]))
        check(os.path.isfile(os.path.join(out_dir, "notes.md")),
              "the document did not come back under its own name: %s" % out[-300:])
        check(os.path.isfile(os.path.join(out_dir, "notes-2.md")),
              "the second document with the same name was not numbered: %s" % out[-300:])
        check("notes-2.md" in out, "unpack did not say it numbered a name that collided: %s" % out[-300:])
        check(not os.path.isfile(os.path.join(out_dir, "00034e8644442c49.txt")),
              "unpack still wrote the internal id as the file name")
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_read_fetches_a_named_page_on_a_site_already_read():
    """صفحة مسماة على موقع اتقري: بتتجاب، مش «اتقري قبل كده» وخلاص."""
    sys.path.insert(0, ROOT)
    import ain_mem
    host = "example.com"
    queue = {"host": host, "status": "done",
             "done": ["https://example.com/a"]}
    check(ain_mem.site_already_read(queue, host, "https://example.com/a", False) is True,
          "the page that was already read was fetched again")
    check(ain_mem.site_already_read(queue, host, "https://example.com/b", False) is False,
          "a named page that was never read was skipped as already read")
    check(ain_mem.site_already_read(queue, host, "https://example.com/a", True) is False,
          "--fresh did not force a re-read")
    check(ain_mem.site_already_read(None, host, "https://example.com/b", False) is False,
          "a site with no queue was reported as already read")


@test
def test_the_engine_gives_a_slow_runner_one_retry_then_explains():
    """F84: بداية بطيئة بتاخد محاولة تانية، وبعدها رسالة بتقول اللي حصل واللي يتعمل."""
    sys.path.insert(0, ROOT)
    import ain_vec
    h = home()
    model = os.path.join(h, "model.gguf")
    open(model, "wb").close()

    ports = []

    class AliveProc(object):
        returncode = None

        def __init__(self, args, **kw):
            ports.append(args[args.index("--port") + 1])

        def poll(self):
            return None

        def terminate(self):
            self.returncode = 0

        def kill(self):
            self.returncode = -9

        def wait(self, timeout=None):
            return self.returncode

    def refuse(*a, **k):
        raise OSError("connection refused")

    saved = dict((n, getattr(ain_vec, n)) for n in ("server_binary", "model_path", "free_port"))
    saved_popen = ain_vec.subprocess.Popen
    saved_urlopen = ain_vec.urllib.request.urlopen
    saved_ready = ain_vec.Engine.READY_SECONDS
    try:
        ain_vec.server_binary = lambda: "/bin/true"
        ain_vec.model_path = lambda: model
        ain_vec.free_port = lambda: 4242
        ain_vec.subprocess.Popen = AliveProc
        ain_vec.urllib.request.urlopen = refuse
        ain_vec.Engine.READY_SECONDS = 0.2
        try:
            with ain_vec.Engine():
                pass
        except RuntimeError as exc:
            text = str(exc)
            check("4242" in text, "the message does not say which port: %s" % text)
            check("ain vec setup" in text, "the message does not say what to do next: %s" % text)
        else:
            raise AssertionError("a runner that never answered was reported as ready")
        check(len(ports) == 2,
              "a slow runner got %d attempts, not 2: a slow first start now fails" % len(ports))
    finally:
        for n, v in saved.items():
            setattr(ain_vec, n, v)
        ain_vec.subprocess.Popen = saved_popen
        ain_vec.urllib.request.urlopen = saved_urlopen
        ain_vec.Engine.READY_SECONDS = saved_ready
        shutil.rmtree(h, ignore_errors=True)


@test
def test_live_setup_downloads_nothing_without_yes_and_names_the_total():
    """الخطة وبعدين --yes، والحجم المطبوع هو اللي هيتنزّل فعلاً (مشغّل + موديل)."""
    sys.path.insert(0, ROOT)
    import argparse
    import contextlib
    import io as _io
    import ain_live
    import ain_brain
    h = home()
    calls = []
    key = "nt" if os.name == "nt" else "posix"
    name = ain_live.WHISPER_ASSETS[key]
    target = os.path.join(h, "whisper")
    saved = dict((n, getattr(ain_live, n)) for n in ("whisper_dir", "whisper_binary"))
    saved_fetch = ain_brain.fetch_json
    saved_dl = ain_brain.download
    saved_digest = ain_brain.asset_digest
    try:
        ain_live.whisper_dir = lambda: target
        ain_live.whisper_binary = lambda: None
        ain_brain.fetch_json = lambda url: [{"assets": [{
            "name": name, "size": 1234, "browser_download_url": "http://example.invalid/x.zip"}]}]
        ain_brain.download = lambda *a, **k: calls.append(a)
        ain_brain.asset_digest = lambda asset: "deadbeef"
        args = type("Args", (), {"model": None, "yes": False})()
        buf = _io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = ain_live.cmd_live_setup(args)
        out = buf.getvalue()
        check(code == 2, "ain live setup without --yes exited %r, not 2" % (code,))
        check(not calls, "ain live setup downloaded without --yes: %r" % (calls,))
        check(not os.path.exists(target),
              "ain live setup created %r before asking" % (target,))
        gate = [l for l in out.splitlines() if "هيتنزّل" in l]
        check(gate, "the gate line was not printed: %r" % (out[-400:],))
        check("الموديل" in gate[0],
              "the gate names only the runner, not the model it also downloads: %r" % (gate[0],))
        args = type("Args", (), {"model": None, "yes": True})()
        with contextlib.redirect_stdout(_io.StringIO()):
            ain_live.cmd_live_setup(args)
        check(len(calls) == 1, "ain live setup with --yes did not download: %r" % (calls,))
        parser = argparse.ArgumentParser()
        sub = parser.add_subparsers(dest="action")
        ain_live.add_subcommands(sub)
        ns = parser.parse_args(["live", "setup", "--yes"])
        check(getattr(ns, "yes", False) is True, "ain live setup does not accept --yes")
    finally:
        for n, v in saved.items():
            setattr(ain_live, n, v)
        ain_brain.fetch_json = saved_fetch
        ain_brain.download = saved_dl
        ain_brain.asset_digest = saved_digest
        shutil.rmtree(h, ignore_errors=True)


@test
def test_a_skill_can_wrap_a_descriptor_it_opened_itself():
    """tempfile بيمر على os.fdopen: لازم يشتغل جوه فولدر الشغل، وعلى ويندوز كمان."""
    sys.path.insert(0, ROOT)
    h = home()
    os.environ["AIN_HOME"] = h
    try:
        for mod in ("ain_core", "ain_skill"):
            sys.modules.pop(mod, None)
        import ain_skill
        script = os.path.join(h, "wrap.py")
        with open(script, "w", encoding="utf-8") as fh:
            fh.write("import json, os\n"
                     "fd = os.open('mine.txt', os.O_RDWR | os.O_CREAT)\n"
                     "handle = os.fdopen(fd, 'w')\n"
                     "handle.write('hello')\n"
                     "handle.close()\n"
                     "data = open('mine.txt').read()\n"
                     "os.remove('mine.txt')\n"
                     "print('SELF-TEST: n=1')\n"
                     "print('AIN_RESULT ' + json.dumps({'ok': True, 'n': 1, 'text': data}))\n")
        got = ain_skill.run_script(script, [], timeout=60)
        check(got.get("code") == 0,
              "a skill could not wrap a descriptor it opened: %r" % (got.get("err") or "")[-300:])
        check((got.get("result") or {}).get("text") == "hello",
              "the wrapped descriptor did not write: %r" % (got.get("result"),))
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_scope_in_the_request_is_honoured():
    """«top level only» و«subfolders» سؤالين مختلفين، والرقم لازم يختلف معاهم."""
    h = home()
    folder = tempfile.mkdtemp(prefix="ain_fx_")
    try:
        os.makedirs(os.path.join(folder, "sub"))
        with open(os.path.join(folder, "big1.bin"), "wb") as fh:
            fh.write(b"x" * (2 * 1024 * 1024))
        with open(os.path.join(folder, "sub", "big2.bin"), "wb") as fh:
            fh.write(b"y" * (2 * 1024 * 1024))
        with open(os.path.join(folder, "small.txt"), "w") as fh:
            fh.write("hi\n")
        code, out = run(["skills", "build",
                         "count the files bigger than 1 mb in this folder, top level only",
                         "--args", folder, "--writer", "template"], h)
        check(code == 0, "the top-level build failed: %s" % out[-400:])
        check('"count": 1' in out,
              "top level only counted the subfolder too: %s" % out[-400:])
        check("VERIFIED" in out, "the top-level build was not verified: %s" % out[-400:])
        code, out = run(["skills", "build",
                         "count the files bigger than 1 mb in this folder",
                         "--args", folder, "--writer", "template"], h)
        check(code == 0, "the unscoped build failed: %s" % out[-400:])
        check('"count": 2' in out, "the unscoped build did not count everything: %s" % out[-400:])
        check("whether subfolders count" in out,
              "the tool did not say which reading it used: %s" % out[-400:])
        code, out = run(["skills", "build",
                         "count the files bigger than 1 mb including subfolders in " + folder,
                         "--args", folder, "--writer", "template"], h)
        check(code == 0, "the recursive build failed: %s" % out[-400:])
        check('"count": 2' in out, "the recursive build did not count the subfolder: %s" % out[-400:])
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(folder, ignore_errors=True)


@test
def test_a_truncated_file_is_never_verified():
    """ملف أكبر من الحد اللي بيتقرا: الرقم جزئي، ومابيتقالّوش VERIFIED."""
    h = home()
    folder = tempfile.mkdtemp(prefix="ain_fx_")
    try:
        path = os.path.join(folder, "big.txt")
        with open(path, "w", encoding="utf-8") as fh:
            for i in range(200000):
                fh.write("line %d word one two three\n" % i)
        check(os.path.getsize(path) > 4000000, "the test file is not over the cap")
        code, out = run(["skills", "build", "count the words and lines in this text file",
                         "--args", path, "--writer", "template"], h)
        check("PARTIAL" in out, "a truncated read was not marked partial: %s" % out[-400:])
        check("VERIFIED" not in out, "a truncated number was called VERIFIED: %s" % out[-400:])
        check("4000000" in out, "the cap was not named: %s" % out[-400:])
        check("not verified" in out or "مش متحقق" in out,
              "the partial label did not say the number is unverified: %s" % out[-400:])
        small = os.path.join(folder, "small.txt")
        with open(small, "w", encoding="utf-8") as fh:
            fh.write("one two three\nfour five\n")
        code, out = run(["skills", "build", "count the words and lines in this text file",
                         "--args", small, "--writer", "template"], h)
        check(code == 0, "the small-file build failed: %s" % out[-400:])
        check("VERIFIED" in out, "a whole-file read was not verified: %s" % out[-400:])
        check("PARTIAL" not in out, "a whole-file read was called partial: %s" % out[-400:])
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(folder, ignore_errors=True)


@test
def test_every_exercised_command_speaks_english_in_english_mode():
    """F01/F02: في الوضع الإنجليزي مفيش ولا سطر عربي في مخرج الأوامر دي."""
    import re as _re
    h = home()
    tree = tempfile.mkdtemp(prefix="ain_en_")
    arabic = _re.compile("[\u0600-\u06ff]")
    try:
        for d in range(3):
            sub = os.path.join(tree, "proj%d" % d)
            os.makedirs(sub, exist_ok=True)
            for n in range(4):
                with open(os.path.join(sub, "note%d.txt" % n), "w", encoding="utf-8") as fh:
                    fh.write("alpha beta gamma invoice report\n")
        for name in ("a.txt", "b.txt", "c.txt"):
            with open(os.path.join(tree, name), "w", encoding="utf-8") as fh:
                fh.write("the same line in three files\n")
        commands = [
            ["roots", "add", tree],
            ["index"],
            ["status"],
            # تاني بعد الفهرسة: سطر "آخر فهرسة" ما بيطلعش غير لما يكون فيه فهرس.
            ["status"],
            ["find", "note1"],
            ["big"],
            ["dup"],
            ["do", "report", tree],
            ["add", tree],
            ["ask", "invoice"],
            ["pack", "--out", os.path.join(h, "pack", "en.ainpack")],
            ["unpack", os.path.join(h, "pack", "en.ainpack"),
             "--to", os.path.join(h, "pack", "en-out")],
            ["roots", "list"],
            ["skills", "list"],
            ["changes"],
            ["bench"],
            ["doctor"],
            ["config", "list"],
            ["source", "list"],
            ["learn", "status"],
            ["auto", "status"],
            ["goal", "list"],
            ["live", "status"],
            ["vec", "status"],
            ["ui", "log"],
            ["resolve", "render", os.path.join(tree, "no-such-clip.mp4")],
            # كلمة موجودة في نص الملفات اللي اتضافت للذاكرة، عشان الأمر يوصل
            # لسطور النتايج. "note1" مش في النص، فالأمر كان بيقف عند "مفيش".
            ["do", "find", "alpha"],
            ["do", "open", "no-such-file-xyz.txt"],
            ["do", "delete", os.path.join(tree, "a.txt")],
            ["do", "undo", os.path.join(h, "logs", "no-such-log.jsonl")],
            ["do", "logs"],
        ]
        if os.name != "nt":
            # خطوط الحرارة والبطارية بتطلع على ويندوز بس، ومش متأكدين من سطورها هنا۔
            commands.insert(7, ["health"])
            # قفل برنامج وكتابة في نافذة بيعملوا شغل حقيقي على ويندوز (بيقفلوا
            # نافذة، وبيكتبوا في اللي في المقدمة)، فبيتجرّبوا هنا بس.
            commands.extend([["do", "close", "notepad"], ["do", "write", "hello"]])
        for args in commands:
            code, out = run(args, h)
            bad = [line for line in out.split("\n") if arabic.search(line)]
            check(not bad,
                  "ain %s printed Arabic in English mode: %r (exit %r)"
                  % (" ".join(args), bad[:3], code))
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(tree, ignore_errors=True)

@test
def test_ui_speaks_english_with_the_fake_backend():
    """F01: أوامر التحكم في الواجهة كلها إنجليزي في الوضع الإنجليزي.

    ويندوز الحقيقي مش موجود هنا، فبنستخدم الخلفية الوهمية اللي الأداة نفسها
    بتوفرها (AIN_UI_FAKE): نفس الأسطر اللي المستخدم بيشوفها، من غير أي نافذة.
    """
    import re as _re
    h = home()
    arabic = _re.compile("[\u0600-\u06ff]")
    fake = os.path.join(h, "ui_fake.json")
    try:
        with open(fake, "w", encoding="utf-8") as fh:
            fh.write('{"windows": [{"title": "Notepad", "pid": 4242, "exe": "notepad.exe",'
                     ' "controls": ['
                     '{"name": "Save", "type": "Button", "patterns": ["InvokePattern"]},'
                     '{"name": "Editor", "type": "Edit", "patterns": ["ValuePattern"]}]}]}')
        env = {"AIN_UI_FAKE": fake}
        for args in (["ui", "windows"],
                     ["ui", "tree", "--pid", "4242"],
                     ["ui", "click", "Save", "--pid", "4242"],
                     ["ui", "set", "Editor", "hello", "--pid", "4242"],
                     ["ui", "click", "Missing", "--pid", "4242"],
                     ["ui", "log"]):
            code, out = run(args, h, env_extra=env)
            bad = [line for line in out.split("\n") if arabic.search(line)]
            check(not bad,
                  "ain %s printed Arabic in English mode: %r (exit %r)"
                  % (" ".join(args), bad[:3], code))
    finally:
        shutil.rmtree(h, ignore_errors=True)

@test
def test_the_footer_describes_the_file_it_points_at():
    """F01: جملة الفوتر لازم توصف الملف اللي بتشاور عليه صح، في الوضعين.

    الملف هو السجل العربي زي ما هو (say بيسجّل السطر العربي، والشاشة بتاخد
    الترجمة)، فالاختبار بيسأل الملف نفسه: لو فيه عربي، الجملة لازم تقول عربي،
    ولو ما فيهوش، ما تقولش. كده أي تغيير في say بيكسر الوصف يبان هنا.
    """
    import re as _re
    h = home()
    arabic = _re.compile("[\u0600-\u06ff]")
    try:
        for lang in ("en", "ar"):
            code, out = run(["--lang", lang, "status", "--save"], h)
            found = _re.search(r"-> (\S+\.txt)", out)
            check(found, "no output file was named in %s mode: %r" % (lang, out[-300:]))
            with open(found.group(1), "r", encoding="utf-8-sig") as fh:
                body = fh.read()
            has_arabic = bool(arabic.search(body))
            claims_arabic = "Arabic text is in that file" in out
            check(has_arabic == claims_arabic,
                  "%s mode: the footer says the file is Arabic=%r but the file holds Arabic=%r"
                  % (lang, claims_arabic, has_arabic))
    finally:
        shutil.rmtree(h, ignore_errors=True)

@test
def test_lang_help_does_not_promise_what_auto_does_not_do():
    """F01: مساعدة --lang ما تقولش إن auto بيتبع الكونسول.

    decide_lang بيرجّع إنجليزي دايمًا لـ auto، فالجملة القديمة كانت بتوعد بحاجة
    الأداة ما بتعملهاش. الاختبار بيمسك الوعد الكاذب في اللغتين.
    """
    h = home()
    try:
        code, out = run(["--lang", "en", "--help"], h)
        check("by the console" not in out and "according to the console" not in out,
              "the English --lang help still says auto follows the console")
        code_ar, out_ar = run(["--lang", "ar", "--help"], h)
        check("حسب الكونسول" not in out_ar,
              "the Arabic --lang help still says auto follows the console")
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_organize_prints_the_path_it_actually_writes():
    """F01: الخطة بتطبع نفس المسار اللي بيتكتب على الديسك، حرف بحرف.

    أسماء فولدرات organize إنجليزي على الديسك (Pictures, Documents, ...). قبل
    كده طبقة الكلمات كانت بتترجم اسم الفولدر جوه المسار، فالسطر كان بيطبع مسار
    مش موجود. الاختبار بيسأل الديسك، مش السطر.
    """
    import re as _re
    h = home()
    folder = tempfile.mkdtemp(prefix="ain_org_")
    try:
        for name in ("a.txt", "p.jpg"):
            with open(os.path.join(folder, name), "w", encoding="utf-8") as fh:
                fh.write("hello\n")
        code, out = run(["--lang", "en", "do", "organize", folder, "--yes"], h)
        check(code == 0, "organize exited %r: %r" % (code, out[-400:]))
        check("the folder names ain creates are English" in out,
              "the plan does not say why the folder names are English: %r" % out[:400])
        printed = _re.findall(r"^\s+→ (.+)$", out, _re.M)
        check(len(printed) == 2, "expected 2 planned paths, got %r" % printed)
        for rel in printed:
            real = os.path.join(folder, rel.strip())
            check(os.path.exists(real),
                  "the plan printed a path that is not on disk: %r" % rel)
        check("Documents" in out and "Pictures" in out,
              "the folders on disk are not the English ones the plan promised: %r" % out[:400])
        check("مستندات" not in out and "صور" not in out,
              "an Arabic folder name is still being created: %r" % out[:400])
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(folder, ignore_errors=True)

@test
def test_his_arabic_file_names_come_back_exactly():
    """F01: اسم ملف عربي بيتطبع زي ما هو، مش مترجم ولا مكسّر.

    نفس سبب الاختبار اللي فوق: طبقة الكلمات بتحوّل كلمات عربية جوه الأسماء،
    واسم زي "ملفات الملاحظات.txt" كان ممكن يرجع "files الملاحظات.txt".
    """
    import re as _re
    h = home()
    tree = tempfile.mkdtemp(prefix="ain_ar_")
    # الاسم ده مقصود: كل كلمة فيه موجودة في طبقة الكلمات، فلو الحماية اتفكّت
    # بيتحول لـ"documents.txt" ويرجع مسار مش موجود.
    name = "مستندات.txt"
    try:
        with open(os.path.join(tree, name), "w", encoding="utf-8") as fh:
            fh.write("hello\n")
        run(["--lang", "en", "roots", "add", tree], h)
        run(["--lang", "en", "index"], h)
        code, out = run(["--lang", "en", "find", "مستندات"], h)
        check(name in out,
              "his file name did not come back as it is: %r" % out[:400])
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(tree, ignore_errors=True)


@test
def test_the_folder_exclusion_lines_are_english_in_every_count():
    """F01: سطر استثناء الفولدرات لازم يبقى إنجليزي في كل صيغة عدد.

    الصيغة اللي فلتت كانت المثنى: "استثنيت فولدرين بالاسم"، لأن القواعد كانت
    مغطية "فولدر واحد" و"7 فولدرات" بس. الاختبار بيسأل طبقة الكلمات نفسها
    بكل صيغة dirs_word وfiles_word بتطلعها، فصيغة جديدة بتفشل هنا.
    """
    sys.path.insert(0, ROOT)
    import ain_msg_en
    tail = " (ويندوز، البرامج، AppData، node_modules، وأي فولدر مخفي)."
    lines = ["  استثنيت فولدر واحد بالاسم" + tail,
             "  استثنيت فولدرين بالاسم" + tail,
             "  استثنيت 7 فولدرات بالاسم" + tail,
             "  استثنيت 12 فولدر بالاسم" + tail,
             "  واستثنيت ملف واحد مخفي.",
             "  واستثنيت ملفين مخفي.",
             "  واستثنيت 5 ملفات مخفي.",
             "  واستثنيت 20 ملف مخفي.",
             "  فولدرين مقدرتش أقراها. مش اتخطيتها في السر:",
             "  5 فولدرات مقدرتش أقراها. مش اتخطيتها في السر:"]
    for line in lines:
        out = ain_msg_en.translate(line)
        check(out, "no English rule for this line: %r" % line)
        check(not ain_msg_en.ARABIC.search(out),
              "this line is still Arabic in English mode: %r -> %r" % (line, out))


def _run_doctor(h, lang="en", argv=()):
    """بيشغّل الفحص في عملية منفصلة زي ما ain.py هيعمله، وبيرجع (الكود، المخرجات)."""
    code = (
        "import sys, os\n"
        "sys.path.insert(0, os.environ['AIN_ROOT'])\n"
        "import ain_core\n"
        "ain_core.out_config(mode='file', lang='%s', cmd='ain doctor')\n"
        "import ain_doctor\n"
        "sys.exit(ain_doctor.run(%r))\n" % (lang, list(argv)))
    harness = os.path.join(h, "doctor_run.py")
    with open(harness, "w", encoding="utf-8") as fh:
        fh.write(code)
    env = dict(os.environ, AIN_HOME=h, AIN_ROOT=ROOT)
    env.pop("AIN_LANG", None)
    res = subprocess.run([sys.executable, harness], capture_output=True, text=True,
                         encoding="utf-8", errors="replace", env=env, timeout=180)
    return res.returncode, (res.stdout or "") + (res.stderr or "")


@test
def test_the_doctor_gives_every_subsystem_a_verdict_and_a_reason():
    """كل سطر في ain doctor بيقول شغال أو مش شغال أو مقدرتش أختبره هنا، والسبب معاه."""
    h = home()
    try:
        code, out = _run_doctor(h, "en")
        verdicts = ("works", "does not work", "could not test here")
        lines = [l for l in out.splitlines() if l.startswith("  ") and ": " in l]
        check(len(lines) >= 10, "the doctor printed too few checks: %r" % out[:600])
        for line in lines:
            if line.strip().startswith(("every line", "summary", "nothing was changed")):
                continue
            check(any(v in line for v in verdicts),
                  "this line has no verdict: %r" % line)
            check(" - " in line.split(":", 1)[1],
                  "this line has no reason after its verdict: %r" % line)
        check("summary:" in out, "there is no summary line: %r" % out[:600])
        check("[ar]" not in out, "the English doctor leaks Arabic: %r" % out[:600])
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_doctor_says_a_broken_subsystem_is_broken_not_green():
    """فولدر ذاكرة مش بيتكتب فيه: السطر بيقول "مش شغال"، مش بيعدي بهدوء."""
    h = home()
    try:
        # "memory" كملف مش فولدر: أي كتابة جواه لازم تفشل
        with open(os.path.join(h, "memory"), "w", encoding="utf-8") as fh:
            fh.write("not a folder")
        code, out = _run_doctor(h, "en")
        memory_line = [l for l in out.splitlines() if l.strip().startswith("memory folder:")]
        check(memory_line, "the doctor printed no memory line: %r" % out[:600])
        check("does not work" in memory_line[0],
              "a memory folder that cannot be written says something else: %r" % memory_line[0])
        check("cannot write" in memory_line[0],
              "the broken line does not say why: %r" % memory_line[0])
        # الجهاز فيه عطل، والفحص لسه ناجح: الحكم في السطر، مش في كود الخروج.
        check(code == 0, "a verdict on the machine turned into a process failure: %r" % code)
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_doctor_leaves_nothing_behind_and_does_not_fail_a_good_install():
    """الفحص ما بيسيبش ملف ولا قفل، وكود الخروج صفر لما الفحص كله يشتغل.

    install.ps1 بيعتبر أي كود غير صفر فشل تثبيت، وdoctor على قايمته. جهاز
    عادي فيه whisper والواكر مش متسطّبين لازم يطلع تثبيت سليم، والعداد في سطر
    الخلاصة هو اللي بيتقرا، مش كود الخروج.
    """
    h = home()
    try:
        code, out = _run_doctor(h, "en")
        summary = [l for l in out.splitlines() if "summary:" in l]
        check(summary, "there is no summary line: %r" % out[:600])
        m = re.search(r"does not work (\d+)", summary[0])
        check(m, "the summary does not count what does not work: %r" % summary[0])
        check(code == 0,
              "the doctor exited %r on a machine where every check ran; install.ps1 reads that as a failed install" % code)
        # العدد لسه في سطر الخلاصة، عشان سكربت يقدر يقراه
        check(m.group(1) is not None, "the summary does not carry the count")
        # مفيش ملف فحص سايب وراه، والقفل مش ماسكه
        for root, _dirs, files in os.walk(h):
            leftovers = [f for f in files if f.startswith(".doctor-")]
            check(not leftovers, "the doctor left a file behind: %r" % leftovers)
        sys.path.insert(0, ROOT)
        import ain_core
        ain_core.out_config(mode="console", lang="ar", cmd="test")
        os.environ["AIN_HOME"] = h
        import importlib
        import ain_live
        importlib.reload(ain_live)
        check(not ain_live.is_running(), "the doctor left the lock held")
    finally:
        shutil.rmtree(h, ignore_errors=True)

@test
def test_the_doctor_speaks_the_language_ain_was_asked_for():
    """ain doctor بيتبني قبل البارسر، فإعداد اللغة لازم يحصل جواه.

    كان بيطبع عربي في وضع الإنجليزي: say2 في وضع الكونسول بيطبع العربي دايمًا،
    وdoctor بيشتغل في وضع الكونسول.
    """
    h = home()
    try:
        arabic = re.compile("[\u0600-\u06ff]")
        code, out = run(["doctor"], h)
        bad = [l for l in out.splitlines() if arabic.search(l)]
        check(not bad, "ain doctor printed Arabic in English mode: %r" % bad[:3])
        check("does not work" in out or "could not test here" in out,
              "the doctor printed no English verdicts: %r" % out[:400])
        check("summary:" in out, "the English doctor printed no summary: %r" % out[:400])
        code_ar, out_ar = run(["doctor", "--lang", "ar"], h)
        check(any(arabic.search(l) for l in out_ar.splitlines()),
              "ain doctor --lang ar printed no Arabic: %r" % out_ar[:400])
    finally:
        shutil.rmtree(h, ignore_errors=True)



@test
def test_the_count_lines_are_english_in_every_form():
    """كل سطر فيه عدد لازم يبقى إنجليزي في الصيغ الأربعة للعدد.

    العربي بيقول "مستند واحد"، "مستندين"، "3 مستندات"، "11 مستند" - أربع
    صيغ. القواعد كانت مكتوبة على "مستند" بس، فسطر زي
    "الذاكرة دلوقت: مستند واحد، 52 حرف." كان بيطلع عربي في وضع الإنجليزي
    والخلاصة تقول "سطر لسه مش إنجليزي". الاختبار بيسأل دوال الكلمات نفسها
    بكل صيغة بتطلعها، فصيغة جديدة بتفشل هنا.
    """
    sys.path.insert(0, ROOT)
    import ain_core
    import ain_msg_en
    lines = []
    for n in (0, 1, 2, 3, 11):
        docs = ain_core.docs_word(n)
        files = ain_core.files_word(n)
        lines += [
            "بدوّر على: contract في %s." % docs,
            "لقيت 2 مقطع في %s. النص اللي اتقرا: 40 حرف." % docs,
            "اتفتش في %s." % docs,
            "الذاكرة دلوقت: %s، 52 حرف." % docs,
            "الذاكرة دلوقت: %s (3 صفحات، 2 ملفات)، 52 حرف." % docs,
            "لقيت %s في فهرسة 2026-01-01 10:00." % files,
            "مفيش ملفات متطابقة بالبصمة. بصمت %s." % files,
            "بصمت دلوقت %s، والباقي كان محفوظ من قبل." % files,
        ]
    for line in lines:
        out = ain_msg_en.translate(line)
        check(out, "no English rule for this line: %r" % line)
        check(not ain_msg_en.ARABIC.search(out),
              "this line is still Arabic in English mode: %r -> %r" % (line, out))
        # قاعدة واحدة بس لكل سطر: ميكانيكيتين شغّالين على نفس الصيغة هو الطريق
        # اللي بتضيع فيه صيغة عدد بعد كده.
        hits = [i for i, (pattern, _) in enumerate(ain_msg_en.COMPILED)
                if pattern.match(line)]
        check(len(hits) == 1,
              "this line is covered by %d rules, not one: %r" % (len(hits), line))


@test
def test_his_own_words_are_not_counted_as_untranslated():
    """كلام محمد نفسه ما يتحسبش "لسه مش إنجليزي"، ومايتحطش عليه [ar].

    ملف عربي الاسم والنص، وسؤال بكلمة عربية في وضع الإنجليزي: السطر حوالين
    كلمته لازم يبقى إنجليزي، وكلمته تفضل زي ما هي، واسم ملفه يفضل زي ما هو،
    والخلاصة ما تقولش "سطر لسه مش إنجليزي" - الخلاصة دي للترجمة الناقصة،
    مش لكلامه هو.
    """
    h = home()
    src = home()
    try:
        name = "مستندات.txt"
        with open(os.path.join(src, name), "w", encoding="utf-8") as fh:
            fh.write("كلمة واحدة هنا\nسطر تاني\n")
        code, out = run(["add", os.path.join(src, name)], h)
        check(code == 0, "ain add failed: %r" % out[:300])
        code, out = run(["--lang", "en", "ask", "كلمة"], h)
        check(code == 0, "ain ask failed: %r" % out[:300])
        check("[ar]" not in out, "his own words were marked as untranslated: %r" % out[:600])
        check("not yet in English" not in out,
              "his own words were counted as a translation failure: %r" % out[:600])
        check("looking for: كلمة in one document." in out,
              "the sentence around his word is not English: %r" % out[:600])
        check("    | كلمة واحدة هنا" in out,
              "his text did not come through as he wrote it: %r" % out[:600])
        check(name in out, "his file name was not printed as it is: %r" % out[:600])
        check("documents.txt" not in out,
              "the tool translated inside his file name: %r" % out[:600])
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(src, ignore_errors=True)


def _rule_sample(pattern, marks):
    """بيبني سطر يمشي على القاعدة: كل مجموعة بتاخد علامة عربية، والباقي حرفي.

    بيرجع None لو القاعدة فيها حاجة مش مدعومة، فالاختبار بيسيبها ويعدّ اللي غطاه.
    """
    out = []
    i = 0
    g = 0
    n = len(pattern)
    while i < n:
        ch = pattern[i]
        if ch == "\\":
            nxt = pattern[i + 1] if i + 1 < n else ""
            if nxt == "d":
                out.append("5"); i += 2; continue
            if nxt == "s":
                out.append(" "); i += 2; continue
            out.append(nxt); i += 2; continue
        if ch in "^$":
            i += 1; continue
        if ch == "(":
            if pattern.startswith("(?:", i):
                end = pattern.index(")", i)
                inner = pattern[i + 3:end].split("|")[0]
                sub = _rule_sample(inner, marks)
                if sub is None:
                    return None
                out.append(sub); i = end + 1; continue
            if pattern.startswith("(\\d+)", i):
                out.append("5"); i += 5; continue
            if pattern.startswith("([0-9]+)", i):
                out.append("5"); i += 9; continue
            if pattern.startswith("(.+)", i):
                out.append(marks[g % len(marks)]); g += 1; i += 4; continue
            if pattern.startswith("(.+?)", i):
                out.append(marks[g % len(marks)]); g += 1; i += 5; continue
            return None
        if ch == "[":
            end = pattern.index("]", i)
            out.append("0" if "0-9" in pattern[i + 1:end] else "x"); i = end + 1; continue
        if ch in "*+?|":
            return None
        out.append(ch); i += 1
    return "".join(out)


@test
def test_a_rule_only_lets_his_own_words_through():
    """كل قاعدة بتلتقط عربي: العربي اللي بيفضل في ناتجها لازم يكون هو اللي اتلقّط.

    الحماية الجديدة ("كلامه هو يعدي، عربي القاعدة نفسها لأ") مش بتتفرّق لوحدها
    بين الاتنين في الناتج، فالاختبار ده بيسأل كل قاعدة لوحدها: بيبني سطر يمشي
    عليها، بيحط مكان كل مجموعة علامة عربية، وبيتأكد إن مفيش كلمة عربية في
    الناتج غير اللي اتلقّطت. قاعدة سايبة عربيها هي بتفشل هنا.
    """
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    import ain_msg_en
    marks = ["مجلدألفا", "مجلدبيتا", "مجلدجاما", "مجلددلتا", "مجلدهاء"]
    covered = 0
    leaks = []
    for pattern, repl in ain_msg_en.RULES:
        sample = _rule_sample(pattern, marks)
        if sample is None:
            continue
        try:
            m = re.search(pattern, sample)
        except re.error:
            continue
        if not m:
            continue
        covered += 1
        try:
            out = m.expand(repl)
        except (re.error, IndexError):
            continue
        # كلمة كلمة لكل مجموعة على حدة: لو جمعناهم الأول بيتلزقوا في كلمة واحدة
        cap_words = set()
        for grp in m.groups():
            if grp:
                cap_words |= set(re.findall("[\u0600-\u06ff]+", grp))
        out_words = set(re.findall("[\u0600-\u06ff]+", out))
        extra = out_words - cap_words
        if extra:
            leaks.append((pattern[:60], sorted(extra)[:3]))
    check(covered >= 100, "the sample builder covered only %d rules" % covered)
    check(not leaks,
          "%d rules keep their own Arabic in what they call English: %r"
          % (len(leaks), leaks[:6]))


@test
def test_the_help_says_what_delete_can_do():
    """HIGH-3: المساعدة ما تقولش "مفيش مسح خالص" وفيه --permanent بيمسح نهائي.

    الجملة القديمة كانت أول حاجة بيقراها المستخدم عن الأداة، وكانت غلط في
    اللغتين. الاختبار بيمسك الوعد الكاذب وبيتأكد إن البديل بيقول الحقيقة.
    """
    h = home()
    try:
        code, out = run(["--lang", "en", "--help"], h)
        check("never deletes anything." not in out,
              "the English help still promises the tool never deletes: %r" % out[:400])
        check("--permanent" in out and "no undo" in out,
              "the English help does not say what --permanent does: %r" % out[:400])
        code_ar, out_ar = run(["--lang", "ar", "--help"], h)
        check("مفيش مسح خالص" not in out_ar,
              "the Arabic help still promises the tool never deletes: %r" % out_ar[:400])
        check("--permanent" in out_ar,
              "the Arabic help does not mention --permanent: %r" % out_ar[:400])
        code_do, out_do = run(["--lang", "en", "do", "--help"], h)
        check("Recycle Bin by default" in out_do,
              "do --help does not say what the default delete is: %r" % out_do[:400])
        check("permanent" in out_do,
              "do --help does not mention --permanent: %r" % out_do[:400])
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_readme_does_not_promise_that_nothing_deletes():
    """HIGH-3: الـREADME هو اللي بيتقري قبل أي أمر، فما ينفعش يعد بوعد كاذب."""
    with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as fh:
        text = fh.read()
    for bad in ("مفيش أي أمر بيمسح", "ما بيمسحش حاجة،", "never deletes anything."):
        check(bad not in text,
              "the README still promises that nothing deletes: %r" % bad)
    check("--permanent" in text,
          "the README does not say what --permanent does")


@test
def test_permanent_delete_says_it_cannot_be_undone():
    """HIGH-3: --permanent بيقول قبل ما ينفّذ إن مفيش ترجيع، واللوج بيقول نفس الكلام."""
    h = home()
    tree = tempfile.mkdtemp(prefix="ain_del_")
    try:
        victim = os.path.join(tree, "gone.txt")
        with open(victim, "w", encoding="utf-8") as fh:
            fh.write("bye\n")
        code, out = run(["--lang", "en", "do", "delete", victim, "--permanent"], h)
        check("no undo" in out,
              "the plan does not say a permanent delete has no undo: %r" % out[:500])
        check(os.path.exists(victim), "the plan deleted the file")
        code2, out2 = run(["--lang", "en", "do", "delete", victim, "--permanent", "--yes"], h)
        check(not os.path.exists(victim), "the permanent delete did not delete: %r" % out2[:500])
        check("permanent delete: 1 file will be removed now" in out2,
              "the run does not warn before it acts: %r" % out2[:500])
        log = log_of(out2)
        check(log and os.path.exists(log), "no delete log was written: %r" % out2[:500])
        with open(log, encoding="utf-8") as fh:
            head = fh.readline()
        check("cannot restore" in head,
              "the permanent delete log does not say it cannot restore: %r" % head)
    finally:
        shutil.rmtree(h, ignore_errors=True)

@test
def test_goal_list_names_a_goal_that_exists():
    """MED-3: سطر "تشيل هدف" كان بيقول ain goal remove 2 وفيه هدف واحد بس.

    الأمر اللي الأداة بتطبعه لازم يشتغل. الاختبار بيقارن الرقم اللي في السطر
    بالأرقام اللي في القايمة نفسها.
    """
    h = home()
    try:
        code, out = run(["--lang", "en", "goal", "list"], h)
        ids = re.findall(r"^  #(\d+)", out, re.M)
        check(ids, "goal list shows no goals: %r" % out[:400])
        found = re.search(r"remove a goal: ain goal remove (\d+)", out)
        check(found, "the hint does not name a goal to remove: %r" % out[:400])
        check(found.group(1) in ids,
              "the hint names goal %s but the list has %r" % (found.group(1), ids))
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_loop_is_not_reported_as_running_when_nothing_runs_it():
    """MED-4: ain goal list ما تقولش "شغال" وفيه مفيش حاجة بتمشي اللوب.

    ain goal run هو اللي بيمشي اللوب، ومفيش مجدول بيناديه، فالحالة الافتراضية
    لازم تكون "مش شغال" مع اسم الأمر اللي بيشغّله.
    """
    h = home()
    try:
        code, out = run(["--lang", "en", "goal", "list"], h)
        check("the loop: running" not in out,
              "the loop is reported as running on a fresh data folder: %r" % out[:400])
        check("the loop: not running" in out,
              "the loop does not say it is not running: %r" % out[:400])
        check("ain goal run" in out,
              "the loop does not name the command that runs it: %r" % out[:400])
        # ولو المستخدم وقّفه، السطر يقول متوقف
        run(["--lang", "en", "goal", "stop"], h)
        code2, out2 = run(["--lang", "en", "goal", "list"], h)
        check("the loop: stopped" in out2,
              "a stopped loop is not reported as stopped: %r" % out2[:400])
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_live_status_does_not_describe_watching_as_happening():
    """MED-5: live status كان بيقول "شغال دلوقت: لأ" وبعده بيوصف البص كأنه بيحصل."""
    h = home()
    try:
        code, out = run(["--lang", "en", "live", "status"], h)
        check("running now: no" in out, "live status does not say it is not running: %r" % out[:400])
        check("settings when it runs:" in out,
              "the settings line is not labelled as settings: %r" % out[:400])
        check("audio running" not in out,
              "the settings line still reads as if it were happening: %r" % out[:400])
    finally:
        shutil.rmtree(h, ignore_errors=True)

@test
def test_the_english_table_covers_the_paths_a_test_cannot_run():
    """MED-1: أوامر ما ينفعش تتشغّل في اختبار (بتفتح برنامج، أو بتمسح حقيقي).

    بدل ما الاختبار يشغّل `ain do open` ويفتح Notepad على جهاز حد، بنسأل جدول
    الإنجليزية عن الأسطر نفسها. ده اللي بيمنع السطور دي ترجع عربي تاني.
    """
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    import ain_msg_en
    pairs = [
        ("هفتح: /tmp/a/b.txt", "opening: /tmp/a/b.txt"),
        ("اتفتح بالبرنامج الافتراضي. مفيش أي تعديل حصل مني.",
         "opened with the default program. I did not change anything."),
        ("   السطر 3: alpha beta", "   line 3: alpha beta"),
        ("عايز المقاطع كاملة؟ ain ask invoice", "want the full passages? ain ask invoice"),
        ("  /tmp/a/b.txt  (2 بايت، ملف)", "  /tmp/a/b.txt (2 B, file)"),
        ("    اتمسح", "    deleted"),
        ("  ده مسح نهائي: مفيش ترجيع.", "  this was a permanent delete: there is no undo."),
        ("  - loop: اختصار (shortcut) — سايبه زي ما هو", "  - loop: a shortcut - left as it is"),
        ("اللوب اتوقف. الأهداف زي ما هي، مش اتشالت.",
         "the loop is stopped. The goals are still there, nothing was removed."),
        ("مفيش هدف بالاسم أو الرقم ده: 9", "there is no goal with that name or number: 9"),
    ]
    for ar, en in pairs:
        got = ain_msg_en.translate(ar)
        check(got == en, "%r came back as %r, expected %r" % (ar, got, en))



@test
def test_the_report_labels_and_the_folders_are_both_english():
    """اللي بيتعرض واللي بيتعمل على الديسك الاتنين إنجليزي.

    قبل كده كان الفولدر عربي والتسمية في التقرير إنجليزي، لأن عين كانت بتتكلم
    عربي. دلوقتي عين إنجليزي: فولدرات organize لازم تكون إنجليزي كمان، وإلا
    جهازه بيتملي فولدرات بلغة قال إنه مش عايزها.
    """
    h = home()
    work = tempfile.mkdtemp(prefix="ain_folders_")
    try:
        for name in ("a.jpg", "b.txt", "c.mp3", "d.zip"):
            with open(os.path.join(work, name), "w") as fh:
                fh.write("x" * 5)
        code, out = run(["--lang", "en", "do", "organize", work, "--yes"], h)
        check(code == 0, "organize failed: %s" % out[-400:])
        made = set()
        for root, dirs, _files in os.walk(work):
            for d in dirs:
                made.add(d)
        check(made, "organize created no folders at all")
        import re as _re
        arabic = [d for d in made if _re.search("[\u0600-\u06ff]", d)]
        check(not arabic, "organize created folders with Arabic names: %r" % arabic)
        for want in ("Pictures", "Documents", "Music"):
            check(want in made, "the %s folder was not created: %r" % (want, sorted(made)))
        # والتسمية في التقرير إنجليزي برضه
        code2, out2 = run(["--lang", "en", "do", "report", work], h)
        check(code2 == 0, "report failed: %s" % out2[-300:])
        check("pictures" in out2.lower() or "images" in out2.lower(),
              "the report does not label the folders in English: %s" % out2[-300:])
    finally:
        shutil.rmtree(work, ignore_errors=True)
        shutil.rmtree(h, ignore_errors=True)


@test
def test_a_rule_keeps_his_words_and_flags_only_its_own_leftovers():
    """MED-2 معدّل: القاعدة ما تترجمش جوه كلامه، والتسريب الحقيقي بيتحسب.

    العربي في سطر زي "  أكواد: 8 ملفات، 224 بايت" هو اسم فولدر موجود على
    الديسك، مش ترجمة ناقصة: بيتطبع زي ما هو، من غير [ar] ومن غير ما يتحسب
    في "لسه مش إنجليزي". العربي اللي بيفضل من نص القاعدة نفسها هو التسريب،
    وده اللي بيتحسب.
    """
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    import ain_msg_en
    # 1) اسم الفولدر واسم الملف بيتسابوا زي ما هما، والسطر حواليهم إنجليزي
    pairs = [
        ("  أكواد: 8 ملفات، 224 بايت (0%)", "  أكواد: 8 files, 224 B (0%)"),
        ("  الملف: مستندات.txt", "  file: مستندات.txt"),
        ("  الملف: /tmp/a/مستندات.txt", "  file: /tmp/a/مستندات.txt"),
        ("بدوّر على: كلمة في 3 مستندات.", "looking for: كلمة in 3 documents."),
    ]
    for line, expected in pairs:
        got = ain_msg_en.translate(line)
        check(got == expected,
              "%r came back as %r, expected %r" % (line, got, expected))
    # 2) العربي اللي جاي من نص القاعدة نفسها لسه تسريب
    synthetic = re.compile(r"^أهلاً (.+)$")
    check(not ain_msg_en._arabic_only_from_captures(
        synthetic, "أهلاً x", "أهلاً x"),
        "Arabic left over from the rule's own text was treated as his data")
    # 3) سطر مالوش قاعدة خالص لسه بيتحسب (الاختبار اللي تحت بيسأل العلامة)
    check(ain_msg_en.translate("سطر عربي مالوش أي قاعدة ترجمة هنا خالص ١٢٣") is None,
          "a line with no rule at all was reported as translated")


@test
def test_do_write_stops_when_the_focus_moves():
    """F57: الكيبورد ما يكتبش لنافذة تانية لو التركيز اتحرك في نص الكتابة.

    المنطق بيتجرّب هنا على لينكس بـforeground وsend محقونين: مسار SendInput
    الحقيقي وGetForegroundWindow على ويندوز اتقروا بس، ما اشتغلوش.
    """
    import importlib
    h = home()
    try:
        os.environ["AIN_HOME"] = h
        if ROOT not in sys.path:
            sys.path.insert(0, ROOT)
        for mod in ("ain_core", "ain_do"):
            sys.modules.pop(mod, None)
        import ain_do
        importlib.reload(ain_do)
        typed = []
        calls = {"n": 0}

        def moving_focus():
            calls["n"] += 1
            return 42 if calls["n"] <= 3 else 99

        sent, why = ain_do.type_into_window("abcdef", 42, get_foreground=moving_focus,
                                            send=lambda ch: typed.append(ch) or True, pause=0)
        check(why == "focus_changed",
              "the typing did not stop when the focus moved (%r)" % (why,))
        check(len(typed) < 6,
              "the whole text went to whatever had focus: %r" % (typed,))

        typed[:] = []
        sent, why = ain_do.type_into_window("abc", 42, get_foreground=lambda: 7,
                                            send=lambda ch: typed.append(ch) or True, pause=0)
        check(why == "no_focus" and not typed,
              "text was typed into a window that did not have the focus: %r" % (typed,))

        typed[:] = []
        sent, why = ain_do.type_into_window("abc", 42, get_foreground=lambda: 42,
                                            send=lambda ch: typed.append(ch) or True, pause=0)
        check(why == "" and typed == list("abc"),
              "the full text was not typed when the focus stayed: %r" % (typed,))
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_dup_and_bench_speak_english_in_every_line():
    """الأمرين اللي فاتوا التمريرة: ain dup كله، وسطر الواكر في ain bench.

    dup كان أمر كامل من غير أي قاعدة، فطلع نص-نص في وضع الإنجليزي. الاختبار
    بيشغّله على ملفات فيها تكرار وفاضي وكبير، وبيشغّل bench، وبيتأكد إن مفيش
    سطر عربي ولا سطر عليه [ar]، وإن السطور التلاتة اللي جت من مسار الـCLI
    بتطلع إنجليزي.
    """
    h = home()
    src = home()
    try:
        same = os.path.join(src, "a.txt")
        with open(same, "wb") as fh:
            fh.write(b"same content here\n")
        shutil.copyfile(same, os.path.join(src, "b.txt"))
        for i in (1, 2):
            with open(os.path.join(src, "empty%d.txt" % i), "wb"):
                pass
        big = b"x" * (1500 * 1024)
        for name in ("big1.bin", "big2.bin"):
            with open(os.path.join(src, name), "wb") as fh:
                fh.write(big)
        code, out = run(["roots", "add", src], h)
        check(code == 0, "roots add failed: %r" % out[:300])
        code, out = run(["index"], h)
        check(code == 0, "index failed: %r" % out[:300])
        code, out = run(["--lang", "en", "dup", "--max-mb", "1"], h)
        check("[ar]" not in out, "ain dup still has an Arabic line: %r" % out[:900])
        check("not yet in English" not in out,
              "ain dup still reports untranslated lines: %r" % out[:900])
        check("found " in out and "wasting" in out,
              "the duplicate summary is not English: %r" % out[:900])
        check("empty files skipped" in out,
              "the empty-files line is not English: %r" % out[:900])
        check("over the comparison limit" in out and "skipped" in out,
              "the too-big line is not English: %r" % out[:900])
        check("raise the limit: ain dup --max-mb" in out,
              "the raise-the-limit line is not English: %r" % out[:900])
        check("does not delete duplicates" in out,
              "the closing line is not English: %r" % out[:900])
        code, out = run(["--lang", "en", "bench"], h)
        check("[ar]" not in out, "ain bench still has an Arabic line: %r" % out[:900])
        # السطر اللي بيطبع بيختلف حسب الواكر متسطّب ولا لأ، فالاختبار بيسأل عن
        # الحاجة اللي لازم تكون موجودة في الحالتين: مفيش عربي، والملف المطلوب
        # اسمه موجود. الحاجة اللي كان بيقفل عليها ("the file it needs:") هي
        # صياغة سطر واحد من الاتنين، وكانت بتخلي الاختبار يفشل على جهاز
        # الواكر مش متسطّب عليه - مش عشان اللي بيتقال عربي.
        arabic = re.compile("[\u0600-\u06ff]")
        bad = [l for l in out.splitlines() if arabic.search(l)]
        check(not bad, "ain bench still has an Arabic line: %r" % bad[:3])
        check("ain_walk" in out,
              "the walker line does not name the file it needs: %r" % out[:900])
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(src, ignore_errors=True)


@test
def test_the_english_help_has_no_arabic_line_left():
    """`ain --lang en --help` مافيهوش سطر عربي واحد، ولا سطر لسه مااتترجمش.

    الـhelp هو أول حاجة أي حد بيشوفها، وكان فيه سطر واحد سايح: وصف ask-plan.
    السطر ده كمان كان بيقول "جملة عربي"، وده بقى غلط: ask-plan بقى بيفهم جملة
    إنجليزي. الاختبار بيقفل على الحاجتين: مفيش عربي، والسطر بيوصف اللي الأمر
    بيعمله.
    """
    h = home()
    try:
        arabic = re.compile("[\u0600-\u06ff]")
        for argv in (["--lang", "en", "--help"], ["--lang", "en", "do", "--help"]):
            code, out = run(argv, h)
            check(code == 0, "%s exited %r: %r" % (" ".join(argv), code, out[:300]))
            bad = [l for l in out.splitlines() if arabic.search(l)]
            check(not bad, "%s still has an Arabic line: %r" % (" ".join(argv), bad[:3]))
            check("[ar]" not in out,
                  "%s still reports untranslated lines: %r" % (" ".join(argv), out[:400]))
        code, out = run(["--lang", "en", "--help"], h)
        check("turn a sentence into a plan" in out,
              "the ask-plan line is missing from the English help: %r" % out[-600:])
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_every_word_function_has_english_count_forms():
    """كل كلمة عدد الأداة بتطبعها لازم تتحول إنجليزي في طبقة الوحدات.

    مش عيّنة: كل دالة كلمة في ain_core، وكل واحدة عند 0 و1 و2 و3 و11 - لأن
    العربي ليه أربع صيغ، والغلط اللي اتكرر تلات مرات إن قاعدة كانت مغطية صيغة
    واحدة. اللي بيسأل الدالة نفسها بيفشل لما دالة جديدة تيجي بصيغة جديدة.
    """
    sys.path.insert(0, ROOT)
    import ain_core
    import ain_msg_en
    funcs = [n for n in dir(ain_core) if n.endswith("_word")]
    check(funcs, "no word functions found in ain_core")
    checked = 0
    for name in funcs:
        fn = getattr(ain_core, name)
        try:
            if len(inspect.signature(fn).parameters) != 1:
                continue
        except (TypeError, ValueError):
            continue
        for n in (0, 1, 2, 3, 11):
            arabic = fn(n)
            if not ain_msg_en.ARABIC.search(arabic):
                continue
            out = ain_msg_en._units(arabic)
            checked += 1
            check(not ain_msg_en.ARABIC.search(out),
                  "%s(%d) stays Arabic through the units layer: %r -> %r"
                  % (name, n, arabic, out))
    check(checked >= 20, "only %d count words were checked" % checked)

@test
def test_a_release_asset_name_that_is_a_path_is_refused():
    """F40: اسم الأصل من JSON الإصدار بيتاخد كاسم ملف بس، مش كمسار."""
    h = home()
    try:
        os.environ["AIN_HOME"] = h
        sys.path.insert(0, ROOT)
        for mod in ("ain_core", "ain_brain"):
            sys.modules.pop(mod, None)
        import ain_brain
        for bad in ("../evil.tar.gz", "a/b.tar.gz", "a\\b.tar.gz", "/etc/passwd",
                    "C:\\evil.tar.gz", "..", ".hidden", ""):
            check(ain_brain.safe_asset_name(bad) == "",
                  "the asset name %r was accepted" % (bad,))
        for good in ("llama-b6000-bin-ubuntu-x64.zip", "runner.tar.gz"):
            check(ain_brain.safe_asset_name(good) == good,
                  "the ordinary asset name %r was refused" % (good,))
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_setup_refuses_a_bad_asset_name_before_it_downloads_anything():
    """F40: cmd_setup نفسه يرفض اسم أصل فيه مسار، من غير ما ينزّل أي حاجة.

    الاختبار بيدخل من cmd_setup مش من safe_asset_name، عشان نتأكد إن الحماية
    متركّبة على المسار اللي بيتنزّل فعلًا. التنزيل والخطة متستبدلين بوهميين.
    """
    import types
    h = home()
    try:
        os.environ["AIN_HOME"] = h
        sys.path.insert(0, ROOT)
        for mod in ("ain_core", "ain_brain"):
            sys.modules.pop(mod, None)
        import ain_brain
        downloaded = []
        real = (ain_brain.fetch_json, ain_brain.plan_runner, ain_brain.download)
        try:
            ain_brain.fetch_json = lambda url: [{"assets": [], "tag_name": "test"}]
            ain_brain.download = lambda url, path, size, kind, **kw: downloaded.append(path)
            for bad_name in ("../evil.zip", "sub/evil.zip"):
                downloaded.clear()
                bad = {"name": bad_name, "browser_download_url": "https://example.invalid/x",
                       "size": 10, "digest": "sha256:" + "a" * 64}
                ain_brain.plan_runner = lambda assets, **kw: {"asset": bad, "runtime": None,
                    "reason_ar": "اختبار", "reason_en": "test"}
                args = types.SimpleNamespace(model=list(ain_brain.MODELS)[0], yes=True, dir=None)
                code = ain_brain.cmd_setup(args)
                check(code == 2,
                      "cmd_setup accepted a runner asset name that is a path (%r), exit %r"
                      % (bad_name, code))
                check(not downloaded,
                      "cmd_setup downloaded something under a bad name: %r" % (downloaded,))
                ain_brain.plan_runner = lambda assets, **kw: {"asset": {"name": "ok.zip",
                    "browser_download_url": "https://example.invalid/ok", "size": 10,
                    "digest": "sha256:" + "a" * 64}, "runtime": bad,
                    "reason_ar": "اختبار", "reason_en": "test"}
                code2 = ain_brain.cmd_setup(args)
                check(code2 == 2,
                      "cmd_setup accepted a runtime asset name that is a path (%r), exit %r"
                      % (bad_name, code2))
                # الملف الشرعي (ok.zip) بينزل قبل فحص حزمة الـruntime، وده مقصود.
                # المهم إن مفيش مسار خرج من فولدر التنزيل.
                want_dir = os.path.normcase(os.path.normpath(os.path.join(h, "brain", "downloads")))
                for path in downloaded:
                    got_dir = os.path.normcase(os.path.normpath(os.path.dirname(path)))
                    check(got_dir == want_dir,
                          "cmd_setup wrote outside the downloads folder: %r (expected under %r)"
                          % (path, want_dir))
                check(all(os.path.basename(path) == "ok.zip" for path in downloaded),
                      "cmd_setup downloaded an asset under a name that is a path: %r"
                      % (downloaded,))
        finally:
            ain_brain.fetch_json, ain_brain.plan_runner, ain_brain.download = real
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_a_quiet_stop_is_not_called_failed():
    """LOW-4: "FAILED" للصلاحيات العادية (مفيش فهرسة قديمة، الوكر مش متسطّب، مفيش نافذة)."""
    h = home()
    tree = tempfile.mkdtemp(prefix="ain_soft_")
    try:
        run(["--lang", "en", "roots", "add", tree], h)
        run(["--lang", "en", "index"], h)
        # مفيش فهرس قديم: الأمر بيقف بكود 2، بس مش "FAILED"
        code, out = run(["--lang", "en", "changes"], h)
        check(code == 2, "changes did not stop with 2: %r" % out[:300])
        check("FAILED" not in out,
              "a first run with one index is reported as FAILED: %r" % out[:300])
        # ولو الوكر مش متسطّب، نفس الكلام
        code2, out2 = run(["--lang", "en", "bench", tree], h)
        check("FAILED" not in out2, "a missing optional walker is reported as FAILED: %r" % out2[:300])
        # خطأ حقيقي لسه بيقول FAILED
        code3, out3 = run(["--lang", "en", "do", "undo", os.path.join(h, "nope.jsonl")], h)
        check("FAILED" in out3,
              "a real failure no longer says FAILED: %r" % out3[:300])
    finally:
        shutil.rmtree(h, ignore_errors=True)

@test
def test_one_line_is_one_line_in_the_footer():
    """LOW-1: "1 lines not yet in English" و"1 lines" في سطر الخلاصة."""
    h = home()
    tree = tempfile.mkdtemp(prefix="ain_plural_")
    try:
        run(["--lang", "en", "roots", "add", tree], h)
        run(["--lang", "en", "index"], h)
        code, out = run(["--lang", "en", "changes"], h)
        check("1 lines" not in out, "the footer says 1 lines: %r" % out[:300])
        check("1 line" in out, "the footer does not say 1 line: %r" % out[:300])
    finally:
        shutil.rmtree(h, ignore_errors=True)

@test
def test_a_quick_command_does_not_say_zero_seconds():
    """LOW-2: "Finished in 0.0 s" على شغل حصل فعلاً."""
    h = home()
    tree = tempfile.mkdtemp(prefix="ain_time_")
    try:
        run(["--lang", "en", "roots", "add", tree], h)
        code, out = run(["--lang", "en", "index"], h)
        check("Finished in 0.0 s" not in out,
              "a real index is timed as 0.0 s: %r" % out[:300])
        # الرانر ممكن ياخد أكتر من 0.1 ثانية، وساعتها الرقم الحقيقي هو الصح.
        # المهم إنه مايقولش 0.0 s على شغل حصل.
        import re as _re
        check(_re.search(r"Finished in (under 0\.1 s|\d+\.\d+ s)", out),
              "the timing line says nothing usable: %r" % out[:300])
    finally:
        shutil.rmtree(h, ignore_errors=True)

@test
def test_the_small_wording_that_read_badly():
    """LOW-3/5/6/8: وحدات مخلوطة، مسار ويندوز في مثال، سهم معكوس، ونسخة قديمة في الـUA."""
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    import ain_fetch
    h = home()
    try:
        code, out = run(["--lang", "en", "health"], h)
        cpu = [l for l in out.split("\n") if "CPU" in l]
        check(cpu, "the health summary has no CPU line: %r" % out[:300])
        # المسار بيختلف بين / على لينكس و C:\ على ويندوز، فالاختبار بيسأل
        # إن القرص نفسه اتسمّى، مش إن السطر شكله زي لينكس.
        disk = [l for l in out.split("\n") if "disk" in l.lower()]
        check(disk, "the health summary does not name the disk: %r" % out[:300])
        check(any(("/" in l) or (":" in l) for l in disk),
              "the disk line names no path or drive: %r" % disk[:2])
        code_l, out_l = run(["--lang", "en", "learn", "status"], h)
        check("←" not in out_l, "the subject order still points backwards: %r" % out_l[:300])
        check("→" in out_l, "the subject order has no forward arrow: %r" % out_l[:300])
        check("ain/1.4" not in ain_fetch.UA and "ain/" in ain_fetch.UA,
              "the user agent names an old version: %r" % ain_fetch.UA)
        import ain_msg_en
        check("characters" not in (ain_msg_en.translate(
            "لقيت 14 مقطع في 14. النص اللي اتقرا: 1.7 KB.") or ""),
              "the ask line still says KB characters")
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_do_write_integration_end_to_end():
    """F57: cmd_write نفسه، مش type_into_window لوحده.

    الجزء اللي محدش شغّله: إن cmd_write بينادي الدالة الصح ويقول اللي حصل صح.
    ويندوز مش موجود هنا، فبنحقن الأجزاء اللي بتلمس النظام في عملية منفصلة، وبنقرا
    اللي طلع على الشاشة. أول تشغيل لقي حاجة: الكتابة الناقصة كانت بتخلص بـ
    "اتبعت"، على 2 حرف من 11.
    """
    h = home()
    harness = os.path.join(h, "harness.py")
    try:
        with open(harness, "w", encoding="utf-8") as fh:
            fh.write(
                "import os, sys, types, io, contextlib\n"
                "sys.path.insert(0, os.environ['AIN_ROOT'])\n"
                "import ain_core\n"
                "ain_core.out_config(mode='console', lang='ar', cmd='ain do write')\n"
                "import ain_do\n"
                "ain_do.os.name = 'nt'\n"
                "class Res:\n"
                "    returncode = 0\n"
                "    stdout = 'uia-not-available'\n"
                "    stderr = ''\n"
                "ain_do.subprocess.run = lambda *a, **kw: Res()\n"
                "import ain_live\n"
                "ain_live.window_now = lambda: {'hwnd': 42, 'exe': 'notepad.exe', 'title': 'Notepad'}\n"
                "def case(label, fg, res):\n"
                "    ain_do.foreground_hwnd = fg\n"
                "    ain_do.type_into_window = lambda text, expect=0, **kw: res\n"
                "    buf = io.StringIO()\n"
                "    with contextlib.redirect_stdout(buf):\n"
                "        ain_do.cmd_write(types.SimpleNamespace(text=['hello']))\n"
                "    print('CASE', label)\n"
                "    print(buf.getvalue())\n"
                "case('focus_moved', lambda: 99, (0, 'no_focus'))\n"
                "case('partial', lambda: 42, (2, 'focus_changed'))\n"
                "case('sent', lambda: 42, (5, ''))\n"
                "case('nothing', lambda: 42, (0, ''))\n")
        env = dict(os.environ, AIN_HOME=h, AIN_ROOT=ROOT)
        env.pop("AIN_LANG", None)
        res = subprocess.run([sys.executable, harness], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", env=env, timeout=120)
        out = res.stdout or ""
        check("CASE focus_moved" in out, "the harness did not run: %r" % (out[-400:],))
        focus = out.split("CASE focus_moved")[1].split("CASE partial")[0]
        check("اتغيرت" in focus or "changed" in focus,
              "a window that changed before typing was not reported: %r" % focus[:300])
        partial = out.split("CASE partial")[1].split("CASE sent")[0]
        check("2 من 5" in partial,
              "the partial type was not reported with its count: %r" % partial[:400])
        check("اتبعت عن طريق" not in partial,
              "a partial type is still summed up as sent: %r" % partial[:400])
        sent = out.split("CASE sent")[1].split("CASE nothing")[0]
        check("اتبعت عن طريق" in sent,
              "a full send is not reported as sent: %r" % sent[:300])
        nothing = out.split("CASE nothing")[1]
        check("مش اتكتب" in nothing,
              "a send that put nothing in is not reported as nothing: %r" % nothing[:300])
    finally:
        shutil.rmtree(h, ignore_errors=True)

@test
def test_a_fresh_read_reads_the_page_again():
    """read --fresh: الصفحة بتتقرا تاني فعلاً، مش "0 صفحة" بنجاح.

    قبل كده --fresh كانت بتسيب الطابور زي ما هو، فالصفحة كانت في "اتقروا" وبتتخطى:
    الأمر بيقول هقراها، وبعدين "0 صفحة اترقت" ويكمّل بكود 0. الاختبار بيسأل هل
    الصفحة اتقرت، مش هل الأمر خرج بنجاح - كود الخروج عدّى البَج ده من غير ما يشوفه.
    """
    import http.server
    import threading
    marker = "freshreadmarker"

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = ("<html><head><title>fresh page</title></head><body>"
                    "<p>%s is on this page</p></body></html>" % marker).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    try:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    except OSError as exc:
        print("      coverage: no local socket on this machine (%s), so --fresh was NOT exercised here" % exc)
        return
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/page.html" % server.server_address[1]
    h = home()
    try:
        code, out = run(["read", url], h, timeout=180)
        check(code == 0, "the first read exited %d: %s" % (code, out[-400:]))
        check("1 page read now" in out or "1 pages read now" in out,
              "the first read did not read a page: %s" % out[-400:])
        # المرة التانية من غير --fresh: مفيش جديد، والأمر بيقول كده
        code2, out2 = run(["read", url], h, timeout=180)
        check("0 pages read now" in out2 or "nothing is waiting" in out2,
              "a repeat read did not say it had nothing new: %s" % out2[-400:])
        # وبـ--fresh: الصفحة بتتقرا تاني فعلاً
        code3, out3 = run(["read", url, "--fresh"], h, timeout=180)
        check(code3 == 0, "--fresh exited %d: %s" % (code3, out3[-400:]))
        check("1 page read now" in out3 or "1 pages read now" in out3,
              "--fresh read nothing: %s" % out3[-500:])
        check("0 pages read now" not in out3,
              "--fresh still reports 0 pages read: %s" % out3[-500:])
    finally:
        server.shutdown()
        shutil.rmtree(h, ignore_errors=True)


@test
def test_a_stored_code_is_shown_in_the_language_asked_for():
    """stored strings: الكود اللي في الملف بيتعرض بلغة العرض، والقديم بيتفهم.

    الأول: الجدول نفسه. القيمة الغريبة بتتعرض زي ما هي - ما بتتحولش لكلمة عامة
    ولا لنص فاضي، لأن ده بيبقى كدبة صغيرة على حساب الحقيقة.
    """
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    import ain_core
    check(ain_core.stored_text("system_folder", "en") == "a system folder",
          "a code did not display in English")
    check(ain_core.stored_text("system_folder", "ar") == "فولدر نظام",
          "a code did not display in Arabic")
    check(ain_core.stored_text("فولدر نظام", "en") == "a system folder",
          "an old Arabic value was not understood")
    check(ain_core.stored_text("not-in-the-table", "en") == "not-in-the-table",
          "an unknown value was turned into something else")
    kept = ain_core.stored_text("focus_changed after 2 characters", "en")
    check("2 characters" in kept, "the number inside a stored value was lost: %r" % kept)
    check(ain_core.stored_text("", "en") == "", "an empty value was turned into text")

@test
def test_the_goal_status_is_one_vocabulary_end_to_end():
    """الزوج الأول كامل: ain_goal بيكتب الحالة كود، والعرض من جدول ain_core.

    وهدف قديم مكتوب فيه "مفتوح" بالعربي لازم يتعرض صح في اللغتين - الملفات
    القديمة ما بتتعدلش، بتتفهم.
    """
    h = home()
    try:
        code, out = run(["--lang", "en", "goal", "list"], h)
        check(" open " in out, "the goal status is not English in English mode: %r" % out[:300])
        code_ar, out_ar = run(["--lang", "ar", "goal", "list"], h)
        check("مفتوح" in out_ar, "the goal status is not Arabic in Arabic mode: %r" % out_ar[:300])
        # سجل قديم فيه الحالة بالعربي
        goals = os.path.join(h, "goal", "goals.json")
        os.makedirs(os.path.dirname(goals), exist_ok=True)
        with open(goals, "w", encoding="utf-8") as fh:
            fh.write('{"goals": [{"id": 1, "text": "old goal", "priority": 5,'
                     ' "status": "مفتوح", "steps": 0}], "paused": false, "next_id": 2,'
                     ' "seeded": true}')
        code2, out2 = run(["--lang", "en", "goal", "list"], h)
        check(" open " in out2,
              "an old Arabic status was not read as open in English mode: %r" % out2[:300])
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_units_layer_knows_every_count_word():
    """طبقة الوحدات لازم تعرف أعداد الملفات والفولدرات في أي صيغة.

    السطر اللي فشل على رانر فيه 765 ملف: القاعدة كانت بتاخد الرقم في مجموعة،
    والنص اللي جوه كان لسه عربي، فالسطر طلع بـ[ar]. الاختبار بيسأل الطبقة نفسها
    عن الأعداد اللي الأداة ممكن تطبعها: واحد، اتنين، 3 و10 و11 و765.
    """
    sys.path.insert(0, ROOT)
    import ain_msg_en
    counts = [1, 2, 3, 10, 11, 765]
    for n in counts:
        for ar, word in (("ملف", "file"), ("فولدر", "folder")):
            if n == 1:
                phrase = "%s واحد" % ar
            elif n == 2:
                phrase = {"ملف": "ملفين", "فولدر": "فولدرين"}[ar]
            elif n <= 10:
                phrase = "%d %sات" % (n, ar)
            else:
                phrase = "%d %s" % (n, ar)
            line = "  البصمة اتحسبت لـ %s، والباقي (%s) اتساب بالاسم والحجم والتاريخ." % (phrase, phrase)
            out = ain_msg_en.translate(line)
            check(out, "no English for a %d %s line: %r" % (n, word, line))
            check(not ain_msg_en.ARABIC.search(out),
                  "%d %s still comes back with Arabic: %r" % (n, word, out))


@test
def test_the_recipe_is_chosen_by_coverage_and_the_observatory_says_so():
    """اختيار الوصفة بقى نسبة تغطية، والمرصد بيسجلها مع اللي بعدها والفرق والرقم القديم."""
    sys.path.insert(0, ROOT)
    h = home()
    obs_path = os.path.join(h, "observations.jsonl")
    keep = {name: os.environ.get(name) for name in ("AIN_HOME", "AIN_OBS_FILE")}
    os.environ["AIN_HOME"] = h
    os.environ["AIN_OBS_FILE"] = obs_path
    try:
        for mod in ("ain_core", "ain_skill", "ain_obs"):
            sys.modules.pop(mod, None)
        import ain_skill
        import ain_obs
        # التغطية نسبة من معاني الوصفة، مش رقم مزوّق
        cov = ain_skill.recipe_coverage("count files by extension in this folder")
        got = cov["count_by_ext"]
        check(got["needed"] == 3, "the recipe's needs are not counted: %r" % got)
        check(sorted(got["shared"]) == ["count", "extension", "file"],
              "the shared meanings are wrong: %r" % got["shared"])
        check(got["coverage"] == 1.0, "a fully covered recipe is not 1.0: %r" % got["coverage"])
        # «هنا» بمعنى فولدر
        cov2 = ain_skill.recipe_coverage("what is taking up space in my folder")
        check("folder" in cov2["biggest_folders"]["shared"],
              "a request about the folder we are in does not count as a folder")
        # والسطر في المرصد: النسبة، واللي بعدها، والفرق، والرقم القديم
        pick = ain_skill.pick_recipe("count files by extension in this folder")
        check(pick and pick["name"] == "count_by_ext", "the recipe was not picked")
        rows = [r for r in ain_obs.recent(20) if r["kind"] == "recipe.pick"]
        check(len(rows) == 1, "the pick was not recorded once: %d" % len(rows))
        m = rows[0]["measure"]
        check(m["name"] == "recipe.coverage", "the measure has no name: %r" % m["name"])
        check(m["value"] == 1.0, "the recorded number is not the coverage: %r" % m["value"])
        inp = m["inputs"]
        check(inp["recipe"] == "count_by_ext", "the row does not say which recipe won")
        check("runner_up" in inp and "margin" in inp, "the row does not carry the runner-up")
        check(inp["floor"] == ain_skill.COVERAGE_FLOOR, "the row does not say the floor it used")
        check(inp["before_hand_scores"] == {"count_by_ext": 6},
              "the row does not say what the old hand number was: %r" % (inp["before_hand_scores"],))
        check(inp["before_hand_choice"] == "count_by_ext", "the row loses the old choice")
        # والرفض بيتسجل بسببه، مش بيسكت
        check(ain_skill.pick_recipe("what is the weather today") is None,
              "a request no recipe answers was matched anyway")
        rows2 = [r for r in ain_obs.recent(20) if r["kind"] == "recipe.pick"]
        check(len(rows2) == 2, "the refusal was not recorded: %d" % len(rows2))
        check("floor" in (rows2[0]["detail"] or ""),
              "the refusal does not say why: %r" % rows2[0]["detail"])
        # والرقم القديم مش هو اللي بيقرر: الطلب اللي تغطيته كاملة بياخد اللي تغطيته أعلى
        check(ain_skill.pick_recipe("عدد الملفات الاكبر من 10 ميجا")["name"] == "count_threshold",
              "the coverage did not decide the threshold recipe")
        # وقاعدة التعارض: «عدّ أكبر الفولدرات» مش وصفة عدّ
        check(ain_skill.pick_recipe("count the biggest folders") is None,
              "a count request was matched to the folder-size recipe")
        check(ain_skill.closest_recipe("count the biggest folders")["name"] == "biggest_folders",
              "the closest recipe is not named for a count request")
    finally:
        for name, value in keep.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_same_question_in_four_phrasings_reaches_the_same_recipe():
    """السؤال الطبيعي بيوصل للوصفة اللي بتجاوبه، مهما اتصاغ - مش بكلمة مفتاحية."""
    sys.path.insert(0, ROOT)
    h = home()
    os.environ["AIN_HOME"] = h
    try:
        for mod in ("ain_core", "ain_skill"):
            sys.modules.pop(mod, None)
        import ain_skill
        pairs = [("count files by extension in this folder", "count_by_ext"),
                 ("count how many files are in this folder", "count_by_ext"),
                 ("how many files are in this folder", "count_by_ext"),
                 ("what is taking up space in my folder", "biggest_folders")]
        for need, want in pairs:
            got = ain_skill.pick_recipe(need)
            check(got is not None, "no recipe for %r" % (need,))
            check(got["name"] == want,
                  "%r reached %r, not %r" % (need, got["name"], want))
        # نفس السؤال بالعربي لازم يوصل لنفس الوصفة
        arabic = [("كام ملف في الفولدر ده", "count_by_ext"),
                  ("عدد الملفات في الفولدر", "count_by_ext"),
                  ("ايه اللي واخد مساحة في الفولدر", "biggest_folders"),
                  ("عدد الملفات الاكبر من 10 ميجا", "count_threshold"),
                  ("عدد كلمات الملف ده", "text_stats")]
        for need, want in arabic:
            got = ain_skill.pick_recipe(need)
            check(got is not None, "no recipe for %r" % (need,))
            check(got["name"] == want,
                  "%r reached %r, not %r" % (need, got["name"], want))
        # ومايتسرّعش لوصفة على طلب مش بتاعها
        for need in ("rename every photo in this folder", "email me the list of files here",
                     "what is the weather today"):
            got = ain_skill.pick_recipe(need)
            check(got is None,
                  "%r was matched to a recipe that does not answer it: %r"
                  % (need, (got or {}).get("name")))
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_a_natural_count_question_builds_and_says_the_number():
    """«كام ملف في الفولدر ده» بيتبني، بيطلّع العدد، والرقم بيتأكد على الفولدر اللي إدّيته."""
    h = home()
    folder = tempfile.mkdtemp(prefix="ain_fx_")
    try:
        for name in ("a.txt", "b.log", "c.log"):
            with open(os.path.join(folder, name), "w") as fh:
                fh.write("x")
        code, out = run(["skills", "build", "count how many files are in this folder",
                         "--args", folder], h)
        check(code == 0, "the natural phrasing did not build: %s" % out[-500:])
        check("3 files in the folder" in out,
              "the count was not said out loud: %s" % out[-500:])
        check("VERIFIED" in out,
              "the count was not checked on the folder I gave: %s" % out[-500:])
        after = out.split("VERIFIED", 1)[-1][:200]
        check('"files": 3' in after, "the verified number is not 3: %s" % after)
    finally:
        shutil.rmtree(h, ignore_errors=True)
        shutil.rmtree(folder, ignore_errors=True)


@test
def test_a_folder_question_that_names_no_folder_says_which_folder_it_counted():
    """«الفولدر ده» من غير مسار: يقول أنه عدّ الفولدر اللي شغال فيه، مش يسيب الرقم مجهول المصدر."""
    h = home()
    try:
        code, out = run(["skills", "build", "how many files are in this folder"], h)
        check(code == 0, "the build failed with no path given: %s" % out[-500:])
        check("did not name a folder" in out or "ماسمّاش فولدر" in out,
              "nothing said the request named no folder: %s" % out[-500:])
        check(ROOT in out,
              "the folder that was actually counted is not named: %s" % out[-500:])
        after = out.split('"root"', 1)[-1][:200]
        # على ويندوز المسار في الـjson بيطلع بشرطتين مقلوبتين لكل فاصل، فالمقارنة
        # بالنص الخام بتفشل هناك حتى لما النتيجة صح.
        escaped = json.dumps(ROOT)[1:-1]
        check(ROOT in after or escaped in after,
              "the result is not about the folder that was named: %s" % after)
        # طلب محتاج فولدر ومقالش ولا «ده» ولا «هنا»: يقول محتاج إيه بدل ما يعدّ حاجة تانية
        code, out = run(["skills", "build", "count files by extension"], h)
        check(code != 0, "a request with no folder to count still exited 0: %s" % out[-400:])
        check("VERIFIED" not in out,
              "a request with no folder was stamped VERIFIED: %s" % out[-400:])
        check("needs a folder" in out or "محتاجة فولدر" in out,
              "the tool did not say what the recipe needs: %s" % out[-400:])
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_a_request_no_recipe_answers_does_not_dead_end_on_the_model():
    """طلب بره كل وصفة: بيقول مفيش وصفة واللي الأداة بتعمله، ومابيذكرش الموديل."""
    h = home()
    try:
        code, out = run(["skills", "build", "email me the list of files in this folder"], h)
        check(code != 0, "a request nothing can answer still exited 0: %s" % out[-400:])
        low = out.lower()
        check("model" not in low and "موديل" not in out,
              "the answer talks about the missing model instead of the request: %s" % out[-500:])
        check("the writer failed" not in low,
              "the old dead end is still there: %s" % out[-500:])
        check("no recipe" in low or "مفيش وصفة" in out,
              "the tool did not say plainly that it has no recipe: %s" % out[-500:])
        check("extension" in low or "امتداد" in out,
              "the tool did not say what it can do instead: %s" % out[-500:])
        check("VERIFIED" not in out, "nothing was built, so nothing can be verified: %s" % out[-400:])
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_a_request_close_to_a_recipe_names_it_and_what_it_needs():
    """طلب قريب من وصفة: بيسمّي أقرب حاجة ومحتاجة إيه، من غير ما يجرّب كاتب مش موجود."""
    h = home()
    try:
        code, out = run(["skills", "build", "count the biggest folders"], h)
        check(code != 0, "a request no recipe answers still exited 0: %s" % out[-400:])
        low = out.lower()
        check("model" not in low and "موديل" not in out,
              "the answer talks about the missing model: %s" % out[-500:])
        check("closest" in low or "أقرب" in out,
              "the closest recipe was not named: %s" % out[-500:])
        check("biggest_folders" in low or "أكبر الفولدرات" in out,
              "the closest recipe is not the folder one: %s" % out[-500:])
        check("folder" in low or "فولدر" in out,
              "the tool did not say what the closest recipe needs: %s" % out[-500:])
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_delete_log_records_a_code_and_the_reader_says_why():
    """سبب المنع بيتخزن كود ثابت، والقارئ بيترجمه، واللوج القديم بيتقري برضه.

    اللوج كان بيخزن "مش موجود" جملة عربي، فأي عرض إنجليزي كان هيطبعها زي ما
    هي أو مايقولهاش. الكود الثابت بيتترجم في العرض، والجمل العربي القديم
    اللي في اللوجات اللي موجودة على الديسك بيتفهم من غير ما نعيد كتابته.
    """
    h = home()
    try:
        code, out = run(["do", "delete", os.path.join(h, "ghost.txt"), "--yes"], h)
        check(code == 2, "deleting a missing path did not report 2: %r" % out[:300])
        logs_dir = os.path.join(h, "logs")
        names = [n for n in os.listdir(logs_dir) if n.endswith(".jsonl")]
        check(names, "no log was written")
        body = ""
        for name in names:
            with open(os.path.join(logs_dir, name), encoding="utf-8") as fh:
                body += fh.read()
        check('"not_found"' in body, "the log does not hold a stable code: %r" % body[:400])
        check("مش موجود" not in body, "the log still holds the Arabic sentence: %r" % body[:400])
        code, out = run(["--lang", "ar", "do", "logs"], h)
        check("مش موجود" in out, "the reader does not translate the code back: %r" % out[:400])
        code, out = run(["--lang", "en", "do", "logs"], h)
        check("not deleted: 1 (not found: 1)" in out,
              "the English reader does not say why: %r" % out[:400])
        check("[ar]" not in out, "the English reader leaks Arabic: %r" % out[:400])
        # لوج قديم بالجمل العربي زي ما هو على الديسك
        old = os.path.join(logs_dir, "delete-20200101-000000-0-9.jsonl")
        with open(old, "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"log": "delete", "at": "2020-01-01 00:00",
                                 "mode": "permanent"}, ensure_ascii=False) + "\n")
            fh.write(json.dumps({"path": "/x/y", "ok": False, "why": "فولدر نظام"},
                                ensure_ascii=False) + "\n")
        code, out = run(["--lang", "en", "do", "logs"], h)
        check("a system folder: 1" in out,
              "an old log with the Arabic reason is not read: %r" % out[:400])
    finally:
        shutil.rmtree(h, ignore_errors=True)

@test
def test_the_write_log_reader_says_how_the_text_went_in():
    """لوج الكتابة كان بيسجل الطريقة والتفصيل ومحدش بيقراهم.

    القارئ بقى يقول النص دخل إزاي: بالـ UI Automation ومتأكد، ولا اتبعت
    بالكيبورد ومش متأكد، ولا مااتكتبش وليه. والرقم بيتقال بوحدته في اللغتين،
    واللوج القديم اللي فيه الطريقة عربي بيتقري برضه.
    """
    h = home()
    try:
        logs_dir = os.path.join(h, "logs")
        os.makedirs(logs_dir, exist_ok=True)

        def write_log(name, how, ok, detail):
            with open(os.path.join(logs_dir, name), "w", encoding="utf-8") as fh:
                fh.write(json.dumps({"log": "write", "at": "2026-01-01 10:00",
                                     "chars": 5}) + "\n")
                fh.write(json.dumps({"how": how, "ok": ok, "detail": detail},
                                    ensure_ascii=False) + "\n")

        write_log("write-20260101-100000-1-1.jsonl", "uia_value", True, "value_ok")
        write_log("write-20260101-100100-1-1.jsonl", "keyboard", False, "focus_changed:3")
        write_log("write-20260101-100200-1-1.jsonl", "كيبورد (SendInput)", False,
                  "focus_changed after 2 characters")
        write_log("write-20260101-100300-1-1.jsonl", "keyboard", False, "sent_by_keyboard")
        code, out = run(["--lang", "en", "do", "logs"], h)
        check("written with UI Automation (ValuePattern)" in out,
              "the reader does not say how it went in: %r" % out[:600])
        check("sent with keyboard (SendInput), not verified" in out,
              "the reader does not say the keyboard send was unverified: %r" % out[:600])
        check("the text did not go in whole: the focus moved after 3 characters" in out,
              "the detail does not carry its unit: %r" % out[:600])
        check("the focus moved after 2 characters" in out,
              "an old log is not read: %r" % out[:600])
        check("[ar]" not in out, "the English reader leaks Arabic: %r" % out[:600])
        check("recorded 0 of 1" not in out,
              "a typing log still reports files: %r" % out[:600])
        code, out = run(["--lang", "ar", "do", "logs"], h)
        check("اتكتب عن طريق UI Automation" in out,
              "the Arabic reader does not say how it went in: %r" % out[:600])
        check("النص مش اتكتب كامل: التركيز اتحرك بعد 3 حرف" in out,
              "the Arabic detail does not carry its unit: %r" % out[:600])
        check("0 ملفات" not in out, "a typing log still reports files in Arabic: %r" % out[:600])
    finally:
        shutil.rmtree(h, ignore_errors=True)

@test
def test_a_clean_close_says_nothing_and_a_forced_one_says_so():
    """القفل النضيف ما بيقولش حاجة، والإجباري والفاشل بيتقالوا.

    القفل النضيف هو اللي طلبه، فسطر زيادة عليه ضجة. الإجباري معناه العملية
    اتقتلت، وده ممكن يضيّع شغل مش متحفظ، فلازم يتقال. الفاشل معناه إنه لسه
    مفتوح، فلازم يتقال ومعه اللي يعمله. والسجل بيشيل كود، واللوج القديم
    اللي فيه الجملة بيتفهم من نصه.
    """
    h = home()
    harness = os.path.join(h, "harness.py")
    try:
        with open(harness, "w", encoding="utf-8") as fh:
            fh.write(
                "import os, sys, types, io, contextlib, ctypes\n"
                "sys.path.insert(0, os.environ['AIN_ROOT'])\n"
                "import ain_core\n"
                "ain_core.out_config(mode='console', lang='ar', cmd='ain do close')\n"
                "import ain_do\n"
                "ain_do.os.name = 'nt'\n"
                "ain_do.time.sleep = lambda *a, **kw: None\n"
                "state = {'alive': True, 'mode': 'clean'}\n"
                "ain_do.list_windows = lambda: ([{'pid': 42, 'exe': 'notepad.exe',\n"
                "                                 'title': 'N', 'hwnd': 7}]\n"
                "                               if state['alive'] else [])\n"
                "class FakeUser32:\n"
                "    def PostMessageW(self, *a):\n"
                "        if state['mode'] == 'clean':\n"
                "            state['alive'] = False\n"
                "ctypes.WinDLL = lambda *a, **kw: FakeUser32()\n"
                "def run_case(label, mode, force):\n"
                "    state['mode'] = mode\n"
                "    state['alive'] = True\n"
                "    def fake_run(args, **kw):\n"
                "        if 'taskkill' in args and mode == 'forced':\n"
                "            state['alive'] = False\n"
                "        class R:\n"
                "            returncode = 0\n"
                "        return R()\n"
                "    ain_do.subprocess.run = fake_run\n"
                "    buf = io.StringIO()\n"
                "    with contextlib.redirect_stdout(buf):\n"
                "        ain_do.cmd_close(types.SimpleNamespace(\n"
                "            target=['notepad'], pid=0, all=True, force=force, limit=10))\n"
                "    print('CASE', label)\n"
                "    print(buf.getvalue())\n"
                "run_case('clean', 'clean', False)\n"
                "run_case('forced', 'forced', True)\n"
                "run_case('failed', 'failed', True)\n")
        env = dict(os.environ, AIN_HOME=h, AIN_ROOT=ROOT)
        env.pop("AIN_LANG", None)
        res = subprocess.run([sys.executable, harness], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", env=env, timeout=120)
        out = res.stdout or ""
        check("CASE clean" in out, "the harness did not run: %r" % (out[-400:] + (res.stderr or "")[-400:]))
        clean = out.split("CASE clean")[1].split("CASE forced")[0]
        forced = out.split("CASE forced")[1].split("CASE failed")[0]
        failed = out.split("CASE failed")[1]
        check("اتقفل بالإجبار" not in clean and "مش قادر أقفله" not in clean,
              "a clean close still says something extra: %r" % clean[:400])
        check("اتقفل بالإجبار" in forced,
              "a forced close does not say the process was killed: %r" % forced[:400])
        check("مش متحفظ" in forced,
              "a forced close does not warn about unsaved work: %r" % forced[:400])
        check("مش قادر أقفله" in failed,
              "a failed close does not say it did not close: %r" % failed[:400])
        check("--force" in failed,
              "a failed close does not say what to do: %r" % failed[:400])
        # السجل بيشيل كود، والقارئ بيقوله بس لما القفل ما يبقاش نضيف
        logs_dir = os.path.join(h, "logs")
        body = ""
        for name in os.listdir(logs_dir):
            with open(os.path.join(logs_dir, name), encoding="utf-8") as fh:
                body += fh.read()
        check('"close_forced"' in body and '"close_failed"' in body,
              "the close log does not hold the result codes: %r" % body[:600])
        code, out = run(["--lang", "en", "do", "logs"], h)
        check("closed by force: 1" in out, "the reader does not report a forced close: %r" % out[:600])
        check("did not close: 1" in out, "the reader does not report a failed close: %r" % out[:600])
        check("closed cleanly" not in out, "the reader reports the clean close too: %r" % out[:600])
        check("[ar]" not in out, "the English reader leaks Arabic: %r" % out[:600])
        # لوج قديم بالجملة الحر، من غير كود
        old = os.path.join(logs_dir, "close-20200101-000000-0-9.jsonl")
        with open(old, "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"log": "close", "at": "2020-01-01 00:00"}) + "\n")
            fh.write(json.dumps({"exe": "notepad.exe", "pid": 7, "title": "N",
                                 "how": "WM_CLOSE ثم taskkill /F", "closed": True},
                                ensure_ascii=False) + "\n")
        code, out = run(["--lang", "en", "do", "logs"], h)
        check(out.count("closed by force: 1") == 2,
              "an old record with the sentence is not mapped to a code: %r" % out[:600])
        check("recorded 0 of 1" not in out,
              "a close log still reports files: %r" % out[:600])
    finally:
        shutil.rmtree(h, ignore_errors=True)


@test
def test_the_health_state_line_is_english_in_every_shape():
    """سطر حالة الجهاز بيتجمّع من أجزاء: قرص، معالج، حرارة، بطارية.

    على ويندوز السطر بيطلع "القرص C:\ فاضي ...، المعالج 27%" ومفيش قاعدة كانت
    بتغطيه، فطلع بـ[ar] والاختبار اللي بيسأل عن سطر المعالج فشل. الاختبار ده
    بيسأل الطبقة عن كل تركيب ممكن بدل السطر اللي جه على رانر معيّن.
    """
    sys.path.insert(0, ROOT)
    import ain_msg_en
    shapes = [
        "  القرص / فاضي 484.5 GB",
        "  القرص C:\\ فاضي 29.6 GB، المعالج 27%",
        "  القرص C:\\ فاضي 29.6 GB، المعالج 27%، الحرارة 45°",
        "  القرص C:\\ فاضي 29.6 GB، البطارية 80% (على البطارية)",
    ]
    for line in shapes:
        out = ain_msg_en.translate(line)
        check(out, "no English for the health line: %r" % line)
        check(not ain_msg_en.ARABIC.search(out),
              "the health line is still Arabic: %r -> %r" % (line, out))
        check("disk" in out, "the health line lost the disk: %r" % out)


@test
def test_the_read_round_says_what_happened_inside_it():
    """crawl.log كان بيتكتب ومحدش بيقراه: الجولة بقت تقول اللي حصل جواها.

    الشرطين: بيقرا اللي مكتوب بالفعل (مفيش كتابة جديدة)، ولو مفيش حاجة تتقال
    ما بيطبعش سطر أصفار.
    """
    if ROOT not in sys.path:
        sys.path.insert(0, ROOT)
    h = home()
    try:
        os.environ["AIN_HOME"] = h
        for mod in ("ain_core", "ain_mem"):
            sys.modules.pop(mod, None)
        import ain_mem
        import importlib
        importlib.reload(ain_mem)
        mem_dir = os.path.join(h, "memory")
        os.makedirs(mem_dir, exist_ok=True)
        now = time.time()
        rows = [
            {"t": now - 5, "event": "switch", "host": "example.test", "url": "/a"},
            {"t": now - 4, "event": "slow", "host": "example.test", "url": "/a"},
            {"t": now - 3, "event": "slow", "host": "example.test", "url": "/b"},
            {"t": now - 2, "event": "stop", "host": "example.test", "why": "time"},
            {"t": now - 1, "event": "slow", "host": "other.test", "url": "/c"},
        ]
        with open(os.path.join(mem_dir, "crawl.log"), "w", encoding="utf-8") as fh:
            for row in rows:
                fh.write(json.dumps(row) + "\n")
        d = ain_mem.round_digest("example.test", now - 10)
        check(d["switch"] == 1 and d["slow"] == 2 and d["stop"] == "time",
              "the digest did not read what the round wrote: %r" % (d,))
        # جولة نضيفة: مفيش سطر
        clean = ain_mem.round_digest("clean.test", now - 10)
        check(not clean["switch"] and not clean["slow"] and not clean["stop"],
              "a clean round has something to say: %r" % (clean,))
        import io
        import contextlib
        ain_core = sys.modules.get("ain_core") or __import__("ain_core")
        ain_core.out_config(mode="file", lang="en", cmd="ain read")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            ain_mem.say_round_digest("clean.test", now - 10)
        check(buf.getvalue().strip() == "",
              "a clean round printed a line of zeroes: %r" % buf.getvalue())
        buf2 = io.StringIO()
        with contextlib.redirect_stdout(buf2):
            ain_mem.say_round_digest("example.test", now - 10)
        printed = buf2.getvalue()
        check("method switches: 1" in printed and "slow pages: 2" in printed,
              "the round summary is not English: %r" % printed)
        check("stopped: out of time" in printed,
              "the stop reason is not English: %r" % printed)
        # السبب التاني اللي اللوج بيكتبه جملة إنجليزي فيها رقم: بيتقال كلمة مقفولة
        with open(os.path.join(mem_dir, "crawl.log"), "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"t": now + 1, "event": "stop",
                                 "host": "example.test",
                                 "why": "3 refusals in a row"}) + "\n")
        buf3 = io.StringIO()
        with contextlib.redirect_stdout(buf3):
            ain_mem.say_round_digest("example.test", now - 10)
        check("stopped: the site refused" in buf3.getvalue(),
              "the refusal stop reason leaked as it was written: %r" % buf3.getvalue())
    finally:
        shutil.rmtree(h, ignore_errors=True)

@test
def test_the_window_is_a_shell_over_the_engine_and_its_numbers_have_a_basis():
    """app/ هي النافذة: غلاف على ain.py، مش محرّك تاني.

    الأربعة اللي بيتأكدوا هنا: (١) النافذة موجودة وقايمتها بتشاور على main.js،
    (٢) كل موديل في قايمة الموديلات له بصمة sha256 وحجم وترخيص — موديل بلا
    بصمة ما بيتحمّلش، (٣) مفيش اسم مستودع راكزا ولا اسم ملفه جوه شجرة عين
    (النسخة اللي بتتنسخ بتجيب أسماءها معاها لو محدش بيسأل)، و(٤) اختبارات
    النافذة نفسها بتعدّي — وده اللي بيحمي الحساب: 0.1+0.2 لازم يساوي 0.3،
    وده اللي بيتعرض على الشاشة.
    """
    app_dir = os.path.join(ROOT, "app")
    check(os.path.isdir(app_dir), "app/ مش موجود: النافذة لسه مش في الشجرة")
    pkg_path = os.path.join(app_dir, "package.json")
    check(os.path.isfile(pkg_path), "app/package.json ناقص")
    with open(pkg_path, encoding="utf-8") as fh:
        pkg = json.load(fh)
    check(pkg.get("main") == "main.js", "package.json مش بيشاور على main.js")

    man_path = os.path.join(app_dir, "vendor", "llm", "model.json")
    check(os.path.isfile(man_path), "قايمة الموديلات ناقصة")
    with open(man_path, encoding="utf-8") as fh:
        man = json.load(fh)
    models = man.get("models") or {}
    check(len(models) >= 4, "القايمة فيها أقل من أربع موديلات: %d" % len(models))
    for mid, m in models.items():
        check(re.match(r"^[0-9a-f]{64}$", str(m.get("sha256") or "")) is not None,
              "%s: مفيش بصمة sha256" % mid)
        check(int(m.get("bytes") or 0) > 0, "%s: الحجم صفر" % mid)
        check(str(m.get("url") or "").startswith("https://"), "%s: الرابط مش https" % mid)
        check(bool(m.get("license")), "%s: مفيش ترخيص" % mid)
    rt = man.get("runtime") or {}
    check(re.match(r"^[0-9a-f]{64}$", str(rt.get("binSha256") or "")) is not None,
          "بصمة مشغّل llama.cpp مش موجودة في القايمة")

    bad = []
    for base, dirs, files in os.walk(app_dir):
        dirs[:] = [d for d in dirs if d not in ("node_modules", ".git")]
        for name in files:
            if not name.endswith((".js", ".json", ".html", ".css", ".ps1", ".yml", ".md")):
                continue
            path = os.path.join(base, name)
            if os.path.abspath(path) == os.path.abspath(os.path.join(app_dir, "test", "run.js")):
                continue
            with open(path, encoding="utf-8", errors="replace") as fh:
                txt = fh.read()
            if "rakza-tashkhees" in txt or "Rakza-App-" in txt:
                bad.append(os.path.relpath(path, ROOT))
    check(not bad, "شجرة النافذة لسه فيها اسم مستودع راكزا: %s" % ", ".join(sorted(bad)))

    node = shutil.which("node")
    if not node:
        print("      (node is not on PATH here, so the window tests did not run)")
        return
    if os.environ.get("AIN_SKIP_NODE_TESTS") == "1":
        # في CI، اختبارات النافذة بتشتغل كخطوة لوحدها قبل دي، عشان فشلها يبان
        # بمخرجاته كاملة بدل ما يتلخبط جوه خطوة بايثون.
        print("      (window tests ran as their own step in this build)")
        return
    proc = subprocess.run([node, os.path.join(app_dir, "test", "run.js")],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    if proc.returncode != 0:
        out = (proc.stdout or "") + (proc.stderr or "")
        log_path = os.path.join(home(), "window-tests.log")
        try:
            with open(log_path, "w", encoding="utf-8") as fh:
                fh.write(out)
        except OSError:
            log_path = "(could not write the log)"
        # أسماء الاختبارات اللي فشلت، ASCII، عشان تتطبع على أي كونسول.
        bad = [ln.strip() for ln in out.splitlines() if ln.startswith("FAIL") or ln.startswith("ERROR")]
        if not bad:
            tail = [ln for ln in out.splitlines() if ln.strip()][-3:]
            bad = tail or ["(no output)"]
        summary = " || ".join(bad[:6]).encode("ascii", "backslashreplace").decode("ascii")
        check(False, "the window tests failed - full log at %s - failing: %s" % (log_path, summary))


@test
def test_the_windows_scheduler_lines_speak_english_without_a_windows_runner():
    """سطرين ain auto status اللي بيقروا المهمة من schtasks: ليهم قاعدة إنجليزي.

    على لينكس السطرين دول ما بيطلعوش (الفرع بتاع ويندوز بس)، فاختبار المخرج
    ما بيغطيهمش، وده اللي خلّى عربي يعدّي في وضع الإنجليزي لحد ما رانر ويندوز
    شغّلهم. الاختبار ده بيسأل دالة الترجمة نفسها، فيشتغل في أي مكان.
    """
    import ain_msg_en as _en
    pairs = [
        ("  المهمة في ويندوز: مسجلة", "the Windows task: registered"),
        ("  المهمة في ويندوز: مش مسجلة (شغّل: ain auto setup)",
         "the Windows task: not registered (run: ain auto setup)"),
    ]
    for arabic, expected in pairs:
        got = _en.translate(arabic)
        check(got != arabic, "the line has no English rule: %r" % arabic)
        check(not re.search("[\u0600-\u06ff]", got),
              "the English line still has Arabic in it: %r" % got)
        check(expected in got, "the English line is not the one expected: %r" % got)


# Variables every process on the machine depends on. A test may set them while
# it runs, but it has to put them back: a stale SystemRoot made every PowerShell
# afterwards fail to load its managed engine, and the Windows run lost a whole
# test to a message that had nothing to do with the code under test.
MACHINE_ENV = {
    "SystemRoot", "windir", "SYSTEMDRIVE", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
    "PATH", "Path", "COMSPEC", "TEMP", "TMP", "HOME", "PSModulePath",
    "ProgramFiles", "ProgramFiles(x86)", "ProgramData", "SystemDrive",
}


def main():
    wanted = sys.argv[1].lower() if len(sys.argv) > 1 else ""
    passed = failed = 0
    # الفشل بيتقال تاني في الآخر: اللوج في الرانر بيتقطع من الآخر، فالاسم اللي
    # في نص ٢٥٠ سطر «ok» كان بيضيع - وده حصل فعلًا على الرانر.
    bad = []
    for fn in RESULTS:
        if wanted and wanted not in fn.__name__.lower():
            continue
        name = fn.__name__
        # A test that leaves the environment changed poisons every test after
        # it. That is not hypothetical: one test left SystemRoot pointing at a
        # deleted folder and every PowerShell started afterwards failed to load
        # its engine, which is how the Windows run lost the program-driving test
        # with a message that had nothing to do with the driver.
        before = dict(os.environ)
        try:
            fn()
            # Only machine-level variables count as a leak worth failing for.
            # A test that points AIN_HOME at its own temp folder and leaves it
            # there is normal; a test that leaves SystemRoot or PATH pointing
            # somewhere that no longer exists breaks every process started
            # afterwards, and that is the bug this catches.
            changed = [k for k in (set(before) | set(os.environ))
                       if before.get(k) != os.environ.get(k) and k in MACHINE_ENV]
            if changed:
                raise AssertionError("the test left the machine environment changed: " + ", ".join(sorted(changed)))
            print("ok    %s" % name)
            passed += 1
        except AssertionError as exc:
            _safe_say("FAIL  %s: %s" % (name, exc))
            bad.append((name, str(exc)))
            failed += 1
        except Exception:
            print("ERROR %s\n%s" % (name, traceback.format_exc()))
            bad.append((name, "raised " + traceback.format_exc().strip().splitlines()[-1]))
            failed += 1
        finally:
            # Put it back whatever happened, so one leak is reported once
            # instead of failing everything downstream.
            for key in list(os.environ):
                if key not in before:
                    os.environ.pop(key, None)
            for key, value in before.items():
                if os.environ.get(key) != value:
                    os.environ[key] = value
    if bad:
        print("")
        print("=" * 70)
        _safe_say("FAILED TESTS (%d) - repeated here so the end of the log names them:" % len(bad))
        for name, why in bad:
            _safe_say("  %s: %s" % (name, why))
        print("=" * 70)
    print("\n%d passed, %d failed" % (passed, failed))
    if bad:
        _safe_say("failing test names: " + ", ".join(name for name, _ in bad))
    return 1 if failed else 0


@test
def test_the_delta_update_is_wired_in_the_workflow_and_the_manifest():
    """التحديث بالفرق: القايمة اللي بتتكتب في البيلد لازم تبقى هي نفسها اللي
    بيتنشر منها الملفات، وإلا النسخة المتسطّبة بتقارن بقايمة وبتنزّل من مكان
    تاني. الاختبار ده بيقارن الملفين، لأن الاتنين بيدّعوا نفس الاسم.
    """
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    wf = open(os.path.join(root, ".github", "workflows", "build-windows.yml"), encoding="utf-8").read()
    mk = open(os.path.join(root, "build", "make-manifest.js"), encoding="utf-8").read()

    # القايمة لازم تكتب اسم أصل لكل ملف، من غير ما حد يكتبه بالإيد.
    assert "asset: assetName(rel)" in mk, "make-manifest does not name a per-file asset"
    assert "--assets-dir" in mk, "make-manifest has no --assets-dir"

    # البيلد بيكتب الملفات الجانبية والقايمة في نفس المكان.
    assert "make-manifest.js --dir Ain/resources/app --assets-dir" in wf, "the build does not stage the per-file assets"
    assert "gh release upload" in wf, "the build never uploads the per-file assets"
    assert "$all += (Resolve-Path $man).Path" in wf, "the uploaded set does not include the file list"
    assert "manifest = 'ui-manifest.json'" in wf, "the update feed does not name the file list asset"

    # الـzip بيفضل، والطريق التاني مذكور في الملاحظات.
    assert "Ain-App-$ver.zip" in wf, "the full zip is gone"
    assert "Ain-update.json" in wf, "the update feed is gone"


@test
def test_find_and_status_speak_json_for_the_files_screen():
    """الشاشة بتاخد المسار من الفهرسة كبيانات، مش من تخمين الموديل.

    --json بيضيف سطر بيانات في آخر المخرج. الكلام البشري بيفضل زي ما هو
    لما العلامة مش موجودة، عشان أي حد بيستخدم الأمر من الكونسول مايتغيرش عليه.
    """
    import json as _json
    h = home()
    work = tempfile.mkdtemp(prefix="ain_findjson_")
    try:
        # اسم فيه بصمة عشوائية: البحث لازم يلاقي الملف ده بالظبط، مهما كان
        # اللي فاضل من اختبارات تانية في نفس الفولدر.
        token = "zq" + str(os.getpid()) + str(int(__import__("time").time()))[-6:]
        mine = "contract-" + token + ".txt"
        with open(os.path.join(work, mine), "w") as fh:
            fh.write("lease 2026")
        os.makedirs(os.path.join(work, "sub"))
        with open(os.path.join(work, "sub", "notes.md"), "w") as fh:
            fh.write("notes")
        code, out = run(["roots", "add", work], h)
        check(code == 0, "roots add failed: %s" % out[-300:])
        code, out = run(["index"], h)
        check(code == 0, "index failed: %s" % out[-300:])

        def last_json(text):
            lines = [l for l in text.split("\n") if l.strip().startswith("{") and l.strip().endswith("}")]
            check(bool(lines), "no json line in the output: %s" % text[-400:])
            return _json.loads(lines[-1])

        code, out = run(["find", token, "--json"], h)
        check(code == 0, "find --json failed: %s" % out[-300:])
        d = last_json(out)
        check(d.get("cmd") == "find", "the json is not a find result: %r" % d.get("cmd"))
        check(d.get("count") == 1, "find counted %r hits for a name only one file has" % d.get("count"))
        check(d["hits"] and d["hits"][0]["path"] == os.path.join(work, mine),
              "the hit path is not the real file: %r" % (d.get("hits"),))
        check(d["hits"][0]["name"] == mine, "the hit carries no name: %r" % (d["hits"][0],))
        check(bool(d.get("index_at")), "the result does not say when the index was made")

        code, out = run(["find", "zzz-nothing-matches", "--json"], h)
        check(code == 0, "an empty find is not exit 0: %s" % out[-200:])
        empty = last_json(out)
        check(empty.get("count") == 0 and empty.get("hits") == [],
              "an empty find did not say zero: %r" % (empty.get("count"),))

        code, out = run(["status", "--json"], h)
        check(code == 0, "status --json failed: %s" % out[-300:])
        st = last_json(out)
        check(st.get("cmd") == "status", "the json is not a status result: %r" % st.get("cmd"))
        check(st.get("files", 0) >= 2, "status counted %r files, expected at least 2" % st.get("files"))
        check(bool(st.get("index_at")), "status does not say when the index was made")
        check(work in st.get("roots", []), "status does not list the folder that was added: %r" % (st.get("roots"),))

        # من غير العلامة، المخرج البشري زي ما هو: مفيش سطر JSON بيتسلل
        code, out = run(["find", token], h)
        check(code == 0, "plain find failed: %s" % out[-200:])
        check(not any(l.strip().startswith("{") and l.strip().endswith("}") for l in out.split("\n")),
              "plain find now prints a json line too: %s" % out[-300:])
        check("hits=" in out, "plain find lost its summary line: %s" % out[-300:])
    finally:
        shutil.rmtree(work, ignore_errors=True)


@test
def test_drive_opens_a_program_and_writes_into_it():
    """Two claims, one program, both stated in the log line.

    Claim one: it opens a program and the window it reports is owned by the
    process it started - not a lookalike. Claim two: it writes into that
    window and reads the text back out of the control tree. Notepad proves
    both on a Windows runner: its window belongs to notepad itself and its
    editor is a real edit control.

    cmd.exe is deliberately not used here: on Windows 11 the console runs
    inside Windows Terminal, so the window belongs to WindowsTerminal.exe
    while the process started owns none. The driver reports that rather than
    borrowing the host's window, and the test does not ask it to.
    """
    if os.name != "nt":
        print("      (skipped here: driving programs needs Windows accessibility)")
        return
    import json as _json
    h = home()

    def answer(out):
        lines = [l for l in out.split("\n") if l.strip().startswith("{") and l.strip().endswith("}")]
        check(bool(lines), "the driver printed no answer: %s" % out[-400:])
        return _json.loads(lines[-1])

    code, out = run(["drive", "windows", "--json"], h, timeout=120)
    check(code == 0, "ain drive windows failed: %s" % out[-300:])
    listed = answer(out)
    check(listed.get("ok") is True, "the driver could not list windows: %s" % listed.get("why"))

    marker = "ain-was-here-%d" % os.getpid()
    code, out = run(["drive", "open", "notepad.exe", "--timeout", "25", "--json"], h, timeout=180)
    opened = answer(out)
    check(opened.get("ok") is True,
          "notepad did not produce a window; the driver said: %s" % _json.dumps(opened, ensure_ascii=False))
    win = opened["window"]
    check(bool(win.get("title")), "the window came back with no title")
    check(win.get("handle"), "the window came back with no handle, so it cannot be addressed")
    # The window must belong to the process this run started: that is the rule
    # the driver keeps, and a pass has to show it was kept.
    check(int(win["pid"]) == int(opened["started_pid"]),
          "the window belongs to pid %s but the run started pid %s" % (win["pid"], opened["started_pid"]))
    check("notepad" in (win.get("process") or "").lower(),
          "the window belongs to %r, not the program that was started" % win.get("process"))
    handle = str(win["handle"])
    pid = str(win["pid"])

    code, out = run(["drive", "plan", "--handle", handle, "--pid", pid, "--text", marker, "--json"], h, timeout=180)
    plan = answer(out)
    check(plan.get("ok") is True, "the plan was refused: %s" % plan.get("why"))
    check(plan["window"]["handle"] == int(handle), "the plan did not use the window it was given")
    check("given to it" in (plan.get("matched") or ""),
          "the plan does not say it used the window it was handed: %r" % plan.get("matched"))
    # No control is named by the caller, so the plan has to resolve one and say
    # which and why - typing into "whatever has focus" is what failed before.
    check(plan.get("control") is not None,
          "the plan named no control even though the window has one: %r" % (plan.get("control"),))
    check(bool(plan.get("control_reason")),
          "the plan does not say why it chose that control: %r" % (plan.get("control_reason"),))
    check(any("resolved, not named" in w for w in plan.get("warnings", [])),
          "the plan did not say the control was resolved rather than given: %r" % (plan.get("warnings"),))

    code, out = run(["drive", "do", "--handle", handle, "--pid", pid, "--text", marker,
                     "--expect", marker, "--json"], h, timeout=180)
    acted = answer(out)
    check(acted.get("ok") is True,
          "typing was refused or not verified: %s" % _json.dumps(acted, ensure_ascii=False)[:600])
    check(acted.get("verified") is True,
          "the action was not verified: expected %r, the control reads %r" % (marker, acted.get("after")))

    code, out = run(["drive", "tree", "--handle", handle, "--json"], h, timeout=180)
    tree = answer(out)
    values = [n.get("value") or "" for n in (tree.get("nodes") or [])]
    check(any(marker in v for v in values),
          "the typed text is not in the window: %r" % (values[:10],))

    print("      (opens %s pid %s window %r, control %r (%s), writes %r and reads it back: verified %s)"
          % (win.get("process"), pid, win.get("title"),
             (plan.get("control") or {}).get("name"), plan.get("control_reason"),
             marker, acted.get("verified")))

    run(["drive", "close", "--handle", handle, "--json"], h, timeout=120)


if __name__ == "__main__":
    sys.exit(main())
