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

    @test
    def test_a_deliberate_failure_proves_the_ci_runs_this_file():
        """حارس مؤقت: بيتشال بعد ما نتأكد إن الـCI بيشغّل الملف ده فعلاً."""
        check(False, "deliberate failure: the CI must go red on this")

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
            code, out = run(["dup", "--max-mb", "1"], h)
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
            code, out = run(["dup", "--max-mb", "0"], h)
            check(code == 2,
                  "ain dup --max-mb 0 exited %r, not 2: %s" % (code, out[-300:]))
        finally:
            shutil.rmtree(h, ignore_errors=True)
            shutil.rmtree(root, ignore_errors=True)
