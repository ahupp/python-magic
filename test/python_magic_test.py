import ctypes
from dataclasses import dataclass
from enum import Enum
import os
import os.path
import shutil
import sys
import tempfile
import unittest
from typing import List, Optional
from unittest.mock import patch

try:
    from concurrent.futures import ThreadPoolExecutor
    HAS_CONCURRENT_FUTURES = True
except ImportError:  # python 2.7
    HAS_CONCURRENT_FUTURES = False

# for output which reports a local time
os.environ["TZ"] = "GMT"

if os.environ.get("LC_ALL", "") != "en_US.UTF-8":
    # this ensure we're in a utf-8 default filesystem encoding which is
    # necessary for some tests
    raise Exception("must run `export LC_ALL=en_US.UTF-8` before running test suite")

import magic


@dataclass
class TestFile:
    file_name: str
    mime_results: List[str]
    text_results: List[str]
    no_check_elf_results: Optional[List[str]]
    buf_equals_file: bool = True


# magic_descriptor is broken (?) in centos 7, so don't run those tests
SKIP_FROM_DESCRIPTOR = bool(os.environ.get("SKIP_FROM_DESCRIPTOR"))


COMMON_PLAIN = [{}]
NO_SOFT = [{"check_soft": False}]
COMMON_MIME = [{"mime": True}]

CASES = {
    b"magic._pyc_": [
        (
            COMMON_MIME,
            [
                "application/octet-stream",
                "text/x-bytecode.python",
                "application/x-bytecode.python",
            ],
        ),
        (COMMON_PLAIN, ["python 2.4 byte-compiled"]),
        (NO_SOFT, ["data"]),
    ],
    b"test.pdf": [
        (COMMON_MIME, ["application/pdf"]),
        (
            COMMON_PLAIN,
            [
                "PDF document, version 1.2",
                "PDF document, version 1.2, 2 pages",
                "PDF document, version 1.2, 2 page(s)",
            ],
        ),
        (NO_SOFT, ["ASCII text"]),
    ],
    b"test.gz": [
        (COMMON_MIME, ["application/gzip", "application/x-gzip"]),
        (
            COMMON_PLAIN,
            [
                'gzip compressed data, was "test", from Unix, last modified: Sun Jun 29 01:32:52 2008',
                'gzip compressed data, was "test", last modified: Sun Jun 29 01:32:52 2008, from Unix',
                'gzip compressed data, was "test", last modified: Sun Jun 29 01:32:52 2008, from Unix, original size 15',
                'gzip compressed data, was "test", last modified: Sun Jun 29 01:32:52 2008, from Unix, original size modulo 2^32 15',
                'gzip compressed data, was "test", last modified: Sun Jun 29 01:32:52 2008, from Unix, truncated',
            ],
        ),
        (
            [{"extension": True}],
            [
                # some versions return '' for the extensions of a gz file,
                # including w/ the command line.  Who knows...
                "gz/tgz/tpz/zabw/svgz/adz/kmy/xcfgz",
                "gz/tgz/tpz/zabw/svgz",
                "",
                "???",
            ],
        ),
        (NO_SOFT, ["data"]),
    ],
    b"test.snappy.parquet": [
        (COMMON_MIME, ["application/octet-stream", "application/vnd.apache.parquet"]),
        (COMMON_PLAIN, ["data", "Apache Parquet", "Apache Parquet file", "Par archive data"]),
        (NO_SOFT, ["data"]),
    ],
    b"test.json": [
        (COMMON_MIME, ["application/json"]),
        (COMMON_PLAIN, ["JSON text data"]),
        (
            [{"mime": True, "check_json": False}],
            [
                "text/plain",
            ],
        ),
        (NO_SOFT, ["JSON text data"]),
    ],
    b"elf-NetBSD-x86_64-echo": [
        # TODO: soft, no elf
        (
            COMMON_PLAIN,
            [
                "ELF 64-bit LSB shared object, x86-64, version 1 (SYSV)",
                "ELF 64-bit LSB pie executable, x86-64, version 1 (SYSV), dynamically linked, interpreter /libexec/ld.elf_so, for NetBSD 8.0, not stripped",
            ],
        ),
        (
            COMMON_MIME,
            [
                "application/x-pie-executable",
                "application/x-sharedlib",
            ],
        ),
        (
            [{"check_elf": False}],
            [
                "ELF 64-bit LSB shared object, x86-64, version 1 (SYSV)",
            ],
        ),
        # TODO: sometimes
        #  "ELF 64-bit LSB pie executable, x86-64, version 1 (SYSV), dynamically linked, interpreter /libexec/ld.elf_so, for NetBSD 8.0, not stripped",
        (NO_SOFT, ["data"]),
    ],
    b"text.txt": [
        (COMMON_MIME, ["text/plain"]),
        (COMMON_PLAIN, ["ASCII text"]),
        (
            [{"mime_encoding": True}],
            [
                "us-ascii",
            ],
        ),
        (NO_SOFT, ["ASCII text"]),
    ],
    b"text-iso8859-1.txt": [
        (
            [{"mime_encoding": True}],
            [
                "iso-8859-1",
            ],
        ),
    ],
    b"\xce\xbb": [
        (COMMON_MIME, ["text/plain"]),
    ],
    b"name_use.jpg": [
        ([{"extension": True}], ["jpeg/jpg/jpe/jfif"]),
    ],
    b"keep-going.jpg": [
        (COMMON_MIME, ["image/jpeg"]),
        (
            [{"mime": True, "keep_going": True}],
            [
                "image/jpeg\\012- application/octet-stream",
            ],
        ),
    ],
    b"../../magic/loader.py": [
        (
            COMMON_MIME,
            [
                "text/x-python",
                "text/x-script.python",
            ],
        )
    ],
}


class MagicTest(unittest.TestCase):
    TESTDATA_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "testdata"))

    def test_unsupported_extension_fails_before_opening_libmagic(self):
        with patch.object(magic, "magic_open") as mock_open, patch.object(
            magic, "magic_load"
        ) as mock_load, patch.object(magic, "_has_version", False):
            with self.assertRaises(NotImplementedError):
                magic.Magic(extension=True)
        mock_open.assert_not_called()
        mock_load.assert_not_called()

    def test_version(self):
        try:
            self.assertTrue(magic.version() > 0)
        except NotImplementedError:
            pass


    def test_compat_params_use_size_t(self):
        # libmagic reads and writes setparam/getparam values as a size_t,
        # so the compat module must not truncate them to 32 bits.
        # On 32-bit platforms size_t itself is 32 bits wide, so use a value that fits.
        value = 2**33 if sys.maxsize > 2**32 else 2**31
        m = magic.compat.open(magic.compat.MAGIC_NONE)
        self.assertEqual(0, m.setparam(magic.compat.PARAM_BYTES_MAX, value))
        self.assertEqual(value, m.getparam(magic.compat.PARAM_BYTES_MAX))

    def test_fs_encoding(self):
        self.assertEqual("utf-8", sys.getfilesystemencoding().lower())

    def test_from_file_str_and_bytes(self):
        filename = os.path.join(self.TESTDATA_DIR, "test.pdf")

        self.assertEqual("application/pdf", magic.from_file(filename, mime=True))
        self.assertEqual(
            "application/pdf", magic.from_file(filename.encode("utf-8"), mime=True)
        )

    def test_all_cases(self):
        # TODO:
        # * MAGIC_EXTENSION not supported
        # * keep_going not supported
        # * buffer checks
        dest = os.path.join(MagicTest.TESTDATA_DIR, b"\xce\xbb".decode("utf-8"))
        shutil.copyfile(os.path.join(MagicTest.TESTDATA_DIR, "lambda"), dest)
        os.environ["TZ"] = "UTC"
        try:
            for filename, cases in CASES.items():
                if sys.platform == "win32" and filename == b"\xce\xbb":
                    # libmagic opens paths with the narrow (ANSI codepage) api on Windows
                    continue
                filename = os.path.join(self.TESTDATA_DIR.encode("utf-8"), filename)
                print("test case ", filename, file=sys.stderr)
                for flag_variants, outputs in cases:
                    for flags in flag_variants:
                        print("flags", flags, file=sys.stderr)
                        m = magic.Magic(**flags)
                        with open(filename) as f:
                            self.assertIn(m.from_descriptor(f.fileno()), outputs)

                        self.assertIn(m.from_file(filename), outputs)

                        fname_str = filename.decode("utf-8")
                        self.assertIn(m.from_file(fname_str), outputs)

                        with open(filename, "rb") as f:
                            buf_result = m.from_buffer(f.read(1024))
                            self.assertIn(buf_result, outputs)
        finally:
            del os.environ["TZ"]
            os.unlink(dest)

    def test_unicode_result_nonraw(self):
        m = magic.Magic(raw=False)
        src = os.path.join(MagicTest.TESTDATA_DIR, "pgpunicode")
        result = m.from_file(src)
        # NOTE: This check is added as otherwise some magic files don't identify the test case as a PGP key.
        if "PGP" in result:
            assert r"PGP\011Secret Sub-key -" == result
        else:
            raise unittest.SkipTest("Magic file doesn't return expected type.")

    def test_unicode_result_raw(self):
        m = magic.Magic(raw=True)
        src = os.path.join(MagicTest.TESTDATA_DIR, "pgpunicode")
        result = m.from_file(src)
        if "PGP" in result:
            assert b"PGP\tSecret Sub-key -" == result.encode("utf-8")
        else:
            raise unittest.SkipTest("Magic file doesn't return expected type.")

    def test_errors(self):
        m = magic.Magic()
        self.assertRaises(IOError, m.from_file, "nonexistent")
        self.assertRaises(magic.MagicException, magic.Magic, magic_file="nonexistent")
        os.environ["MAGIC"] = "nonexistent"
        try:
            self.assertRaises(magic.MagicException, magic.Magic)
        finally:
            del os.environ["MAGIC"]

    def test_rethrow(self):
        old = magic.magic_buffer
        try:

            def t(x, y):
                raise magic.MagicException("passthrough")

            magic.magic_buffer = t

            with self.assertRaises(magic.MagicException):
                magic.from_buffer("hello", True)
        finally:
            magic.magic_buffer = old

    def test_from_buffer_str_subclass(self):
        # str subclasses (e.g. markupsafe.Markup, Django's SafeString) must be
        # encoded like plain str, not handed to ctypes as a wchar_t buffer.
        class StrSubclass(str):
            pass

        m = magic.Magic(mime=True)
        script = "#!/bin/sh\necho hello\n"
        self.assertEqual(
            m.from_buffer(StrSubclass(script)), m.from_buffer(script)
        )
        self.assertNotEqual(
            m.from_buffer(StrSubclass(script)), "application/octet-stream"
        )

    def test_from_buffer_bytes_like(self):
        m = magic.Magic(mime=True)
        with open(os.path.join(self.TESTDATA_DIR, "test.pdf"), "rb") as f:
            data = f.read()
        self.assertEqual(m.from_buffer(bytearray(data)), "application/pdf")
        self.assertEqual(m.from_buffer(memoryview(data)), "application/pdf")
        self.assertEqual(magic.from_buffer(bytearray(data), mime=True), "application/pdf")

    def test_from_buffer_borrows_writable_storage(self):
        data = bytearray(b"skip%PDF-1.2")
        address = ctypes.addressof(ctypes.c_char.from_buffer(data))
        calls = []

        def capture(cookie, buf, size):
            calls.append((ctypes.addressof(buf), size))
            return b"application/pdf"

        with patch.object(magic, "_magic_buffer", capture):
            magic.from_buffer(data)
            # The cast changes the element count while preserving the byte count.
            magic.from_buffer(memoryview(data)[4:].cast("I"))
        self.assertEqual(calls, [(address, 12), (address + 4, 8)])
        data.append(0)  # The binding must release its export after the call.

    def test_from_buffer_reuses_full_bytes_view(self):
        data = b"%PDF-1.2"
        with patch.object(magic, "_magic_buffer", return_value=b"PDF") as call:
            magic.from_buffer(memoryview(data))
            self.assertIs(call.call_args[0][1], data)

    def test_from_buffer_view_contents(self):
        data = b"%PDF-1.2"
        for view in (
            memoryview(b"prefix" + data)[6:],
            memoryview(bytearray(data[::-1]))[::-1],
            memoryview(bytearray(data)).cast("B", (2, 4)),
            memoryview(bytearray()),
        ):
            with self.subTest(view=view):
                self.assertEqual(
                    magic.from_buffer(view), magic.from_buffer(view.tobytes())
                )

    def test_getparam(self):
        m = magic.Magic(mime=True)
        try:
            m.setparam(magic.MAGIC_PARAM_INDIR_MAX, 1)
            self.assertEqual(m.getparam(magic.MAGIC_PARAM_INDIR_MAX), 1)
        except NotImplementedError:
            pass

    def test_from_buffer_hls_mp4(self):
        # HLS MP4 video, only recognised in recent versions of libmagic (and broken in 5.47 ref #362)
        buf = b"\x00\x00\x00\x1cftypiso5\x00\x00\x00\x01isomiso5hlsf\x00\x00"
        self.assertEqual("video/mp4", magic.from_buffer(buf, mime=True))

    def test_name_count(self):
        m = magic.Magic()
        with open(os.path.join(self.TESTDATA_DIR, "name_use.jpg"), "rb") as f:
            m.from_buffer(f.read())

    def test_name_max_is_only_raised(self):
        # libmagic 5.46 and later default to more than 64, older ones to less
        for default, expected in ((30, [64]), (64, []), (150, [])):
            with self.subTest(default=default):
                with patch.object(magic, "magic_getparam", return_value=default):
                    with patch.object(magic, "magic_setparam") as setparam:
                        magic.Magic()
                self.assertEqual(
                    [call[0][2] for call in setparam.call_args_list], expected
                )

    def test_pathlike(self):
        if sys.version_info < (3, 6):
            return
        from pathlib import Path

        path = Path(self.TESTDATA_DIR, "test.pdf")
        m = magic.Magic(mime=True)
        self.assertEqual("application/pdf", m.from_file(path))

    @unittest.skipIf(sys.platform == "win32", "libmagic has no symlink support on Windows")
    def test_symlink(self):
        # TODO: 3.0
        if not hasattr(tempfile, "TemporaryDirectory"):
            return

        with tempfile.TemporaryDirectory() as tmp:
            tmp_link = os.path.join(tmp, "test_link")
            tmp_broken = os.path.join(tmp, "nonexistent")

            os.symlink(
                os.path.join(self.TESTDATA_DIR, "test.pdf"),
                tmp_link,
            )

            os.symlink("/nonexistent", tmp_broken)

            m = magic.Magic()
            m_follow = magic.Magic(follow_symlinks=True)
            self.assertTrue(m.from_file(tmp_link).startswith("symbolic link to "))
            self.assertTrue(m_follow.from_file(tmp_link).startswith("PDF document"))

            self.assertTrue(
                m.from_file(tmp_broken).startswith(
                    "broken symbolic link to /nonexistent"
                )
            )

            self.assertRaises(IOError, m_follow.from_file, tmp_broken)

    @unittest.skipIf(not HAS_CONCURRENT_FUTURES, "concurrent.futures not available in Python 2.7")
    def test_thread_safety(self):
        """Test that concurrent from_file calls don't crash (would SEGV without global lock)"""
        filename = os.path.join(self.TESTDATA_DIR, "test.pdf")

        m = magic.Magic(mime=True)

        def check_file(_):
            result = m.from_file(filename)
            self.assertEqual(result, "application/pdf")
            return result

        with ThreadPoolExecutor(100) as executor:
            results = list(executor.map(check_file, range(100)))

        # All calls should complete successfully
        self.assertEqual(len(results), 100)
        self.assertTrue(all(r == "application/pdf" for r in results))


if __name__ == "__main__":
    unittest.main()
