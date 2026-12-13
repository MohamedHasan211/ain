#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""اختبارات ain.py نفسه: العد، والمسارات، والتقدّم، وأوامر big و dup.

بتتسجل من tests/run_tests.py، وبتاخد منه test/check/run/home عشان تفضل نفس
الطريقة. الملف لوحده عشان ain.py بيتغير من مسار شغل مستقل عن باقي الملفات.
"""
import io
import os
import re
import shutil
import sys
import tempfile
from contextlib import redirect_stdout

ARABIC = re.compile(r"[\u0600-\u06ff]")


def register(test, check, run, home):
    ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def import_ain(h, lang="ar", mode=None):
        """بيحمّل ain و ain_core على فولدر بيانات فاضي وبلغة محددة."""
        if ROOT not in sys.path:
            sys.path.insert(0, ROOT)
        for mod in ("ain", "ain_core"):
            sys.modules.pop(mod, None)
        os.environ["AIN_HOME"] = h
        import ain_core
        import ain
        if mode is None:
            mode = "console" if lang == "ar" else "buffer"
        ain_core.out_config(mode, lang, "test")
        return ain_core, ain

    def cleanup(h, old_home):
        for mod in ("ain", "ain_core"):
            sys.modules.pop(mod, None)
        if old_home is None:
            os.environ.pop("AIN_HOME", None)
        else:
            os.environ["AIN_HOME"] = old_home
        shutil.rmtree(h, ignore_errors=True)

    def try_symlink(target, link):
        """رابط فولدر. لو الجهاز مايقدرش (ويندوز من غير صلاحية)، بنقول ونكمل."""
        try:
            os.symlink(target, link, target_is_directory=True)
            return True
        except (OSError, NotImplementedError, AttributeError):
            return False

    # ------------------------------------------------------------ F89 (Windows)
    @test
    def test_the_keyboard_struct_is_the_size_win32_expects():
        """F89: INPUT لازم يكون 40 بايت على x64 و28 على 32 بت، وإلا SendInput يرفضه."""
        import ctypes
        h = home()
        old_home = os.environ.get("AIN_HOME")
        try:
            ain_core, ain = import_ain(h, "ar")
            sys.path.insert(0, ROOT)
            import ain_do
            size = ctypes.sizeof(ain_do.INPUT)
            check(size == ain_do.input_struct_size(),
                  "INPUT is %d bytes, Win32 expects %d" % (size, ain_do.input_struct_size()))
            check(size in (40, 28), "INPUT came out %d bytes" % size)
            check(ctypes.sizeof(ain_do.MOUSEINPUT) <= size,
                  "MOUSEINPUT does not fit in the union")
            fields = [f[0] for f in ain_do.INPUT._U._fields_]
            check({"mi", "ki", "hi"} <= set(fields),
                  "the union is missing a member: %r" % (fields,))
        finally:
            cleanup(h, old_home)

    @test
    def test_a_typed_character_is_sent_as_a_keyboard_input():
        """F89: الحرف بيتبعت كـINPUT(type=1)، و0 من SendInput معناها فشل."""
        h = home()
        old_home = os.environ.get("AIN_HOME")
        try:
            ain_core, ain = import_ain(h, "ar")
            sys.path.insert(0, ROOT)
            import ain_do
            sent = []

            def ok(inp):
                sent.append(inp)
                return 1

            check(ain_do.send_unicode_char("a", send=ok) is True,
                  "a character that was sent came back as failure")
            check(len(sent) == 2, "a character was sent %d times, not twice" % len(sent))
            for inp in sent:
                check(inp.type == 1, "the input type is %r, not a keyboard event" % (inp.type,))
                check(inp.ki.wScan == ord("a"), "the character did not ride in wScan")
            check(ain_do.send_unicode_char("a", send=lambda inp: 0) is False,
                  "a refused character came back as success")
        finally:
            cleanup(h, old_home)

    @test
    def test_the_written_text_goes_through_the_environment():
        """F89: ain do write: النص في البيئة، ومفيش حاجة بعد -Command."""
        h = home()
        old_home = os.environ.get("AIN_HOME")
        try:
            ain_core, ain = import_ain(h, "ar")
            sys.path.insert(0, ROOT)
            import ain_do
            args, env = ain_do.write_ps_call("hello world")
            check(env.get("AIN_WRITE_TEXT") == "hello world",
                  "the text is not in the environment: %r" % (env.get("AIN_WRITE_TEXT"),))
            check(args[-1] == ain_do.WRITE_PS,
                  "something is appended after -Command: %r" % (args[-1],))
            check("-Text" not in args, "the text is still passed after -Command")
            check("$env:AIN_WRITE_TEXT" in ain_do.WRITE_PS,
                  "the script does not read the environment")
            check(not re.search(r"(?m)^\s*param\(", ain_do.WRITE_PS),
                  "the script still declares a param block, which never binds this way")
        finally:
            cleanup(h, old_home)

    @test
    def test_the_ui_dump_gets_mode_and_pid_through_the_environment():
        """F89: ain ui: الوضع والـpid في البيئة، والسكربت بيقراهم منها."""
        h = home()
        old_home = os.environ.get("AIN_HOME")
        try:
            ain_core, ain = import_ain(h, "ar")
            sys.path.insert(0, ROOT)
            import ain_ui
            seen = {}

            class Done(object):
                returncode = 0
                stdout = '{"windows": []}'
                stderr = ""

            real_run = ain_ui.subprocess.run

            def fake_run(args, **kw):
                seen["args"] = list(args)
                seen["env"] = dict(kw.get("env") or {})
                return Done()

            ain_ui.subprocess.run = fake_run
            try:
                data = ain_ui.WindowsBackend()._run("windows", pid=7)
            finally:
                ain_ui.subprocess.run = real_run
            check(data == {"windows": []}, "the reply was not read: %r" % (data,))
            check(seen["args"][-1] == ain_ui.UIA_DUMP,
                  "something is appended after -Command: %r" % (seen["args"][-1],))
            check("-Mode" not in seen["args"] and "-Pid" not in seen["args"],
                  "the values are still passed after -Command")
            check(seen["env"].get("AIN_UI_MODE") == "windows",
                  "the mode is not in the environment: %r" % (seen["env"].get("AIN_UI_MODE"),))
            check(seen["env"].get("AIN_UI_PID") == "7",
                  "the pid is not in the environment: %r" % (seen["env"].get("AIN_UI_PID"),))
            check("$env:AIN_UI_MODE" in ain_ui.UIA_DUMP,
                  "the script does not read the mode from the environment")
            check(not re.search(r"(?m)^\s*param\(", ain_ui.UIA_DUMP),
                  "the script still declares a param block, which never binds this way")
        finally:
            cleanup(h, old_home)

    @test
    def test_the_recorder_gets_the_path_and_seconds_through_the_environment():
        """F89: ain live: مسار الـWAV والمدة في البيئة، مش بعد -Command."""
        h = home()
        old_home = os.environ.get("AIN_HOME")
        try:
            ain_core, ain = import_ain(h, "ar")
            sys.path.insert(0, ROOT)
            import ain_live
            args, env = ain_live.record_call("/tmp/chunk.wav", 12)
            check(env.get("AIN_REC_OUT") == "/tmp/chunk.wav",
                  "the path is not in the environment: %r" % (env.get("AIN_REC_OUT"),))
            check(env.get("AIN_REC_SECONDS") == "12",
                  "the seconds are not in the environment: %r" % (env.get("AIN_REC_SECONDS"),))
            check(args[-1] == ain_live.RECORD_SCRIPT,
                  "something is appended after -Command: %r" % (args[-1],))
            check("-Out" not in args and "-Seconds" not in args,
                  "the values are still passed after -Command")
            check("$env:AIN_REC_OUT" in ain_live.RECORD_SCRIPT,
                  "the script does not read the path from the environment")
            check(not re.search(r"(?m)^\s*param\(", ain_live.RECORD_SCRIPT),
                  "the script still declares a param block, which never binds this way")
        finally:
            cleanup(h, old_home)

    # ------------------------------------------------------------ F06
    @test
    def test_the_progress_line_speaks_the_interface_language():
        """F06: سطر التقدّم بيطلع بلغة الواجهة، مش عربي خام على الشاشة."""
        h = home()
        old_home = os.environ.get("AIN_HOME")
        try:
            ain_core, ain = import_ain(h, "en")
            buf = io.StringIO()
            with redirect_stdout(buf):
                ain.progress("  ... جارٍ العد: ٣ ملفات", "  ... counting: 3 files")
            out = buf.getvalue()
            check("counting: 3 files" in out,
                  "the progress line did not come out in English: %r" % out)
            check(not ARABIC.search(out),
                  "the progress line printed Arabic in English mode: %r" % out)
            ain_core.out_config("console", "ar", "test")
            buf = io.StringIO()
            with redirect_stdout(buf):
                ain.progress("  ... جارٍ العد: ٣ ملفات", "  ... counting: 3 files")
            out = buf.getvalue()
            check("جارٍ العد" in out,
                  "the Arabic progress line disappeared: %r" % out)
            check("counting" not in out,
                  "the English line was printed in Arabic mode too: %r" % out)
        finally:
            cleanup(h, old_home)

    # ------------------------------------------------------------ F07
    @test
    def test_the_first_run_prompt_follows_the_language():
        """F07: سؤال المسارات بيتكتب بلغة الواجهة (كان عربي في كل اللغات)."""
        h = home()
        old_home = os.environ.get("AIN_HOME")
        real_stdin = sys.stdin
        try:
            ain_core, ain = import_ain(h, "en")
            buf = io.StringIO()
            try:
                sys.stdin = io.StringIO('D:\\\n')
                with redirect_stdout(buf):
                    chosen = ain.ask_roots_first_run("/home/x")
            finally:
                sys.stdin = real_stdin
            out = buf.getvalue()
            check("Paths:" in out, "the first-run prompt is not in English: %r" % out)
            check(out.rstrip().endswith("Paths:"),
                  "the prompt itself is not the last thing on screen: %r" % out)
            check(chosen == ["D:\\"], "the answer was not read back: %r" % (chosen,))

            ain_core.out_config("console", "ar", "test")
            buf = io.StringIO()
            try:
                sys.stdin = io.StringIO("\n")
                with redirect_stdout(buf):
                    chosen = ain.ask_roots_first_run("/home/x")
            finally:
                sys.stdin = real_stdin
            out = buf.getvalue()
            check("المسارات:" in out, "the Arabic prompt disappeared: %r" % out)
            check("Paths:" not in out, "the English prompt showed in Arabic mode: %r" % out)
            check(out.rstrip().endswith("المسارات:"),
                  "the Arabic prompt is not the last thing on screen: %r" % out)
            check(chosen == ["/home/x"], "the default root was not used: %r" % (chosen,))
        finally:
            sys.stdin = real_stdin
            cleanup(h, old_home)

    # ------------------------------------------------------------ F17
    @test
    def test_a_linked_folder_is_never_walked_into():
        """F17: فولدر رابط مايتمشيش وراه، وبيتقال إنه اتخطى."""
        h = home()
        old_home = os.environ.get("AIN_HOME")
        root = tempfile.mkdtemp(prefix="ain_link_")
        try:
            os.makedirs(os.path.join(root, "sub"))
            for name in ("a.txt", os.path.join("sub", "b.txt")):
                with open(os.path.join(root, name), "wb") as fh:
                    fh.write(b"x" * 10)
            link = os.path.join(root, "sub", "loop")
            if not try_symlink(root, link):
                print("    (this box cannot create links: the link case was not exercised)")
                return
            ain_core, ain = import_ain(h, "ar")
            result = ain.scan([root], 0, {}, verbose=False)
            check(len(result["files"]) == 2,
                  "the walker counted %d files, not 2: %r"
                  % (len(result["files"]), sorted(result["files"])))
            check(result["total_bytes"] == 20,
                  "the size was counted more than once: %d" % result["total_bytes"])
            skipped = {path: reason for path, reason in result["skipped"]}
            check(any(path.rstrip("\\/").endswith("loop") for path in skipped),
                  "the linked folder was dropped without saying so: %r"
                  % (result["skipped"],))
        finally:
            cleanup(h, old_home)
            shutil.rmtree(root, ignore_errors=True)

    @test
    def test_a_windows_junction_is_recognised_before_it_is_followed():
        """F17: أي reparse point (junction) بيتعرف عليه قبل ما نمشي وراه."""
        h = home()
        old_home = os.environ.get("AIN_HOME")
        try:
            ain_core, ain = import_ain(h, "ar")

            class Entry(object):
                path = "C:\\x\\link"

                def is_dir(self, follow_symlinks=False):
                    return True

            class Junction(object):
                st_file_attributes = 0x400

            class PlainDir(object):
                st_file_attributes = 0

            check(ain.is_link_dir(Entry(), Junction()) is True,
                  "a junction was not recognised as a link")
            check(ain.is_link_dir(Entry(), PlainDir()) is False,
                  "an ordinary folder was treated as a link")
        finally:
            cleanup(h, old_home)

    # ------------------------------------------------------------ F18
    @test
    def test_overlapping_roots_through_a_link_are_counted_once():
        """F18: مسار جوه مسار تاني مايتعدش مرتين، والحجم مايتضاعفش."""
        h = home()
        old_home = os.environ.get("AIN_HOME")
        root = tempfile.mkdtemp(prefix="ain_over_")
        holder = tempfile.mkdtemp(prefix="ain_alias_")
        try:
            for name in ("one.bin", "two.bin"):
                with open(os.path.join(root, name), "wb") as fh:
                    fh.write(b"y" * 100)
            alias = os.path.join(holder, "root-link")
            if not try_symlink(root, alias):
                print("    (this box cannot create links: the overlapping-root case was not exercised)")
                return
            ain_core, ain = import_ain(h, "ar")
            result = ain.scan([root, alias], 0, {}, verbose=False)
            check(len(result["files"]) == 2,
                  "the same files were counted again through the second root: %r"
                  % sorted(result["files"]))
            check(result["total_bytes"] == 200,
                  "the total size was doubled: %d" % result["total_bytes"])
            check(result.get("overlap_roots") == [alias],
                  "the overlapping root was not reported: %r"
                  % (result.get("overlap_roots"),))
        finally:
            cleanup(h, old_home)
            shutil.rmtree(root, ignore_errors=True)
            shutil.rmtree(holder, ignore_errors=True)

    # ------------------------------------------------------------ F19
    @test
    def test_a_scan_error_without_a_reason_keeps_the_error_text():
        """F19: خطأ من غير strerror مايطبعش None في سبب التخطي."""
        h = home()
        old_home = os.environ.get("AIN_HOME")
        root = tempfile.mkdtemp(prefix="ain_err_")
        try:
            ain_core, ain = import_ain(h, "ar")
            real_scandir = os.scandir

            def fake_scandir(path):
                raise OSError("boom without a strerror")

            os.scandir = fake_scandir
            try:
                result = ain.scan([root], 0, {}, verbose=False)
            finally:
                os.scandir = real_scandir
            check(result["skipped"], "the failed folder was not recorded: %r" % (result,))
            reason = result["skipped"][0][1]
            check("None" not in reason, "the reason says None: %r" % reason)
            check("boom without a strerror" in reason,
                  "the reason lost the error text: %r" % reason)
        finally:
            cleanup(h, old_home)
            shutil.rmtree(root, ignore_errors=True)

    # ------------------------------------------------------------ F20
    @test
    def test_big_refuses_a_count_below_one():
        """F20: ain big -n 0 و -n -1 بيقولوا إن الرقم غلط، مش يطبعوا قايمة ناقصة."""
        h = home()
        root = tempfile.mkdtemp(prefix="ain_big_")
        try:
            for i in range(3):
                with open(os.path.join(root, "f%d.bin" % i), "wb") as fh:
                    fh.write(b"z" * (10 * (i + 1)))
            code, out = run(["index", root], h)
            check(code == 0, "index failed: %s" % out[-400:])
            for bad in ("0", "-1"):
                code, out = run(["big", "-n", bad], h)
                check(code == 2,
                      "ain big -n %s exited %r, not 2: %s" % (bad, code, out[-300:]))
                check(bad in out,
                      "the refusal does not name the number it refused: %s" % out[-300:])
            code, out = run(["big", "-n", "2"], h)
            check(code == 0, "ain big -n 2 failed: %s" % out[-300:])
            check("f2.bin" in out and "f1.bin" in out,
                  "the two biggest files are not in the answer: %s" % out[-300:])
            check("f0.bin" not in out,
                  "-n 2 printed a third file: %s" % out[-300:])
        finally:
            shutil.rmtree(h, ignore_errors=True)
            shutil.rmtree(root, ignore_errors=True)

    # ------------------------------------------------------------ F21
    @test
    def test_dup_skips_empty_files_and_files_over_the_limit():
        """F21: ain dup مايبصمش الفاضي، وبيتخطى الأكبر من الحد ويقول بالأسماء."""
        h = home()
        root = tempfile.mkdtemp(prefix="ain_dup_")
        try:
            small = b"same small content" * 100
            for name in ("a.txt", "b.txt"):
                with open(os.path.join(root, name), "wb") as fh:
                    fh.write(small)
            for name in ("empty1.txt", "empty2.txt"):
                with open(os.path.join(root, name), "wb"):
                    pass
            big = b"B" * (2 * 1024 * 1024)
            for name in ("big1.bin", "big2.bin"):
                with open(os.path.join(root, name), "wb") as fh:
                    fh.write(big)
            code, out = run(["index", root], h)
            check(code == 0, "index failed: %s" % out[-400:])
            # --lang ar: الاختبار ده عن تخطي الفاضي والكبير، مش عن الترجمة.
            # من غيره بيتعلق بأنهي سطور اتترجمت النهاردة.
            code, out = run(["dup", "--max-mb", "1", "--lang", "ar"], h)
            check(code == 0, "ain dup --max-mb 1 exited %r: %s" % (code, out[-500:]))
            check("a.txt" in out and "b.txt" in out,
                  "the identical small pair was not reported: %s" % out[-500:])
            check("empty1.txt" not in out,
                  "an empty file was hashed and reported: %s" % out[-500:])
            check("صفر بايت" in out,
                  "the run does not say it left the empty files out: %s" % out[-500:])
            marker = "أكبر من حد المقارنة"
            check(marker in out,
                  "the run does not say it skipped the big files: %s" % out[-500:])
            head = out.split(marker)[0]
            check("big1.bin" not in head,
                  "the big pair was reported as duplicates: %s" % head[-400:])
            tail = out.split(marker)[1]
            check("big1.bin" in tail and "big2.bin" in tail,
                  "the skipped big files are not named: %s" % tail[:400])
            code, out = run(["dup", "--max-mb", "0", "--lang", "ar"], h)
            check(code == 2,
                  "ain dup --max-mb 0 exited %r, not 2: %s" % (code, out[-300:]))
        finally:
            shutil.rmtree(h, ignore_errors=True)
            shutil.rmtree(root, ignore_errors=True)

    # ------------------------------------------------------------ ain.files
    @test
    def test_the_manifest_lists_every_module_the_installed_copy_needs():
        """ain.files هي قايمة التسطيب: أي موديول ain.py بيستورده لازم يبقى فيها. لو واحد
        ناقص، التسطيب بينجح والملف مش موجود، والميزة بترجع لنسخة قديمة من غير ما حد ياخد باله."""
        import ast
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        present = set(f for f in os.listdir(root) if f.endswith(".py"))
        local = set(f[:-3] for f in present)

        def needs(name):
            tree = ast.parse(io.open(os.path.join(root, name + ".py"), encoding="utf-8").read())
            found = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        found.add(alias.name.split(".")[0])
                elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
                    found.add(node.module.split(".")[0])
            return found

        # اللي النسخة المتسطّبة محتاجاه فعلًا: ain.py وكل حاجة بيوصلها بالاستيراد.
        seen, todo = set(), ["ain"]
        while todo:
            name = todo.pop()
            if name in seen:
                continue
            seen.add(name)
            if name + ".py" not in present:
                continue
            for dep in needs(name):
                if dep in local and dep not in seen:
                    todo.append(dep)

        manifest = [line.strip() for line in
                    io.open(os.path.join(root, "ain.files"), encoding="utf-8")
                    if line.strip()]
        missing = [name + ".py" for name in sorted(seen) if name + ".py" not in manifest]
        check(not missing,
              "ain.files does not list %s: an installed copy would not have it, and nothing "
              "else fails - the install succeeds and the feature falls back"
              % ", ".join(missing))
        gone = [entry for entry in manifest
                if entry.endswith(".py") and not os.path.isfile(os.path.join(root, entry))]
        check(not gone, "ain.files lists %s, which is not in the repo" % ", ".join(gone))

    @test
    def test_the_documented_install_line_is_the_one_that_survives_a_bom():
        """السطر اللي في README وفي هيدر install.ps1 لازم يكون الشكل اللي مايتكسرش:
        المحتوى بيرجع وعلامة BOM في أوله، و irm | iex بينفّذ أول سطر كأنه أمر."""
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        readme = io.open(os.path.join(root, "README.md"), encoding="utf-8").read()
        header = io.open(os.path.join(root, "install.ps1"), encoding="utf-8-sig").read()
        for name, text in (("README.md", readme), ("install.ps1", header)):
            check("powershell -NoProfile -ExecutionPolicy Bypass -File" in text,
                  "%s does not show the install line that works: the file downloaded and run "
                  "with -File, so its BOM and its param block are read like any script" % name)
            check("install.ps1 | iex" not in text,
                  "%s still shows irm | iex, which failed on a real Windows machine: the "
                  "response starts with a BOM, so the first line runs as a command and param "
                  "is no longer the first statement" % name)

    # ------------------------------------------------------------ القفل والنافذة
    @test
    def test_the_lock_recognises_its_own_process_when_the_path_has_a_space():
        """القفل بيقارن مسار العملية بمسار السجل. مسار فيه مسافة كان بيتقطع نصين،
        فالقفل كان بيقول "مش نسخة عين" على أي جهاز اسم المستخدم فيه مسافة."""
        h = home()
        old_home = os.environ.get("AIN_HOME")
        try:
            import_ain(h)
            import ain_live
            recorded = "C:\\Users\\Mohammed Hassan\\AppData\\Local\\ain\\ain.py"
            cmdline = ('"C:\\Python312\\python.exe" "' + recorded + '" doctor')
            words = ain_live._cmdline_args(cmdline)
            check(recorded in [ain_live._unquote(w) for w in words],
                  "the command line was split inside the quoted path: %r" % (words,))
            check(ain_live._is_the_recorded_ain(cmdline, recorded),
                  "the lock did not recognise its own copy when the path has a space")
            check(not ain_live._is_the_recorded_ain('"C:\\other\\main.py" doctor', recorded),
                  "a different program was taken for the recorded ain copy")
        finally:
            cleanup(h, old_home)

    @test
    def test_the_doctor_takes_a_countdown_for_the_checks_that_need_a_second():
        """الفحص اللي محتاج إنك تحط نافذة في المقدمة لازم يعدّ تنازلي، وإلا نصيحته مش ممكنة."""
        h = home()
        old_home = os.environ.get("AIN_HOME")
        try:
            code, out = run(["doctor", "--lang", "en", "--typing-after", "0",
                             "--mic-after", "0"], h)
            check(code == 0, "ain doctor exited %r: %s" % (code, out[-400:]))
            verdicts = [line for line in out.splitlines()
                        if ": works - " in line or ": does not work - " in line
                        or ": could not test here - " in line]
            check(len(verdicts) >= 11,
                  "the doctor printed %d verdicts: %s" % (len(verdicts), out[-500:]))
            check("typing into a field" in out,
                  "the typing check is gone from the doctor: %s" % out[-400:])
        finally:
            cleanup(h, old_home)

    @test
    def test_a_console_that_cannot_show_arabic_gets_english_not_question_marks():
        """كونسول cp850 بيطبع العربي علامات استفهام. السطر لازم يطلع إنجليزي بدلها."""
        import subprocess
        h = home()
        old_home = os.environ.get("AIN_HOME")
        try:
            harness = os.path.join(h, "say_cp850.py")
            with open(harness, "w", encoding="utf-8") as fh:
                fh.write("import sys\n"
                         "sys.path.insert(0, %r)\n"
                         "import ain_core\n"
                         "ain_core.out_config(mode='console', lang='ar', cmd='test')\n"
                         "ain_core.say2('نص عربي على كونسول قديم', 'english line')\n" % ROOT)
            env = dict(os.environ)
            env["AIN_HOME"] = h
            env["AIN_CONSOLE_CODEPAGE"] = "850"
            res = subprocess.run([sys.executable, harness], capture_output=True, text=True,
                                 encoding="utf-8", errors="replace", env=env)
            out = (res.stdout or "") + (res.stderr or "")
            check("english line" in out,
                  "the console did not get the English line: %r" % out[:300])
            check("?" not in out,
                  "the line came out as question marks instead of English: %r" % out[:300])
        finally:
            cleanup(h, old_home)

    @test
    def test_typing_ends_with_the_typing_footer_not_the_file_moving_one():
        """الفوتر اللي بيطلع بعد الكتابة لازم يوصف الكتابة، مش نقل الملفات.

        cmd_write بيمسك ويندوز، فبنشغّله في عملية منفصلة والأجزاء اللي بتلمس النظام
        متحقونة، زي ما بيتعمل في اختبار الكتابة التاني.
        """
        import subprocess
        h = home()
        old_home = os.environ.get("AIN_HOME")
        try:
            harness = os.path.join(h, "write_footer.py")
            with open(harness, "w", encoding="utf-8") as fh:
                fh.write("import os, sys, types, io, contextlib\n"
                         "sys.path.insert(0, %r)\n"
                         "import ain_core\n"
                         "ain_core.out_config(mode='console', lang='en', cmd='ain do write')\n"
                         "import ain_do\n"
                         "ain_do.os.name = 'nt'\n"
                         "class Res:\n"
                         "    returncode = 0\n"
                         "    stdout = 'value-ok'\n"
                         "    stderr = ''\n"
                         "ain_do.subprocess.run = lambda *a, **kw: Res()\n"
                         "import ain_live\n"
                         "ain_live.window_now = lambda: {'hwnd': 42, 'exe': 'notepad.exe', 'title': 'Notepad'}\n"
                         "ain_do.foreground_hwnd = lambda: 42\n"
                         "ain_do.type_into_window = lambda text, expect=0, **kw: (5, '')\n"
                         "buf = io.StringIO()\n"
                         "with contextlib.redirect_stdout(buf):\n"
                         "    ain_do.cmd_write(types.SimpleNamespace(text=['hello'], after=0))\n"
                         "sys.stdout.write(buf.getvalue())\n" % ROOT)
            env = dict(os.environ)
            env["AIN_HOME"] = h
            env.pop("AIN_LANG", None)
            res = subprocess.run([sys.executable, harness], capture_output=True, text=True,
                                 encoding="utf-8", errors="replace", env=env)
            out = (res.stdout or "") + (res.stderr or "")
            check(out.strip(), "the write harness printed nothing")
            check("بتحرّك ملفات" not in out,
                  "a typing run ended with the file-move footer: %s" % out[-400:])
            check("بتكتب" in out,
                  "a typing run did not end with the typing footer: %s" % out[-400:])
        finally:
            cleanup(h, old_home)
