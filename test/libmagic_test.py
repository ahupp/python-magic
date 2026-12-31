# coding: utf-8

import gzip
import unittest
import os
import magic
import os.path
import shutil
import sys
import tempfile

# magic_descriptor is broken (?) in centos 7, so don't run those tests
SKIP_FROM_DESCRIPTOR = bool(os.environ.get("SKIP_FROM_DESCRIPTOR"))

TESTDATA_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "testdata"))


class MagicTestCase(unittest.TestCase):
    filename = os.path.join(TESTDATA_DIR, "test.pdf")
    expected_mime_type = "application/pdf"
    expected_encoding = "us-ascii"
    expected_name = (
        "PDF document, version 1.2",
        "PDF document, version 1.2, 2 pages",
        "PDF document, version 1.2, 2 page(s)",
    )

    def assert_result(self, result):
        self.assertEqual(result.mime_type, self.expected_mime_type)
        self.assertEqual(result.encoding, self.expected_encoding)
        self.assertIn(result.name, self.expected_name)

    def test_compat_non_utf8_description(self):
        # A gzip header that stores a Latin-1 file name.
        header = b"\x1f\x8b\x08\x08\x00\x00\x00\x00\x00\x03r\xe9sum\xe9.txt\x00"
        m = magic.open(magic.MAGIC_RAW)
        m.load()
        try:
            description = m.buffer(header + gzip.compress(b"hi")[10:])
        finally:
            m.close()
        self.assertIn("gzip compressed data", description)

    @unittest.skipUnless(sys.version_info[0] >= 3, "requires Python 3 str")
    def test_compat_escapes_invalid_utf8_bytes(self):
        from unittest.mock import patch
        from magic import compat

        handle = magic.open(magic.MAGIC_RAW)
        self.addCleanup(handle.close)
        with patch.object(compat, "_buffer", return_value=b"caf\xc3\xa9-\xe9.txt"):
            self.assertEqual(handle.buffer(b"data"), r"café-\xe9.txt")

    def test_detect_from_filename(self):
        result = magic.detect_from_filename(self.filename)
        self.assert_result(result)

    @unittest.skipUnless(sys.version_info[0] >= 3, "requires TemporaryDirectory")
    def test_from_file_non_ascii_filename(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, u"caf\xe9.pdf")
            shutil.copyfile(self.filename, path)
            self.assertEqual(magic.from_file(path, mime=True), self.expected_mime_type)
            self.assert_result(magic.detect_from_filename(path))

    def test_coerce_filename(self):
        class Text(type(u"")):
            def encode(self, *args):
                raise AssertionError("use the built-in encoder")

        encoding = "mbcs" if sys.platform == "win32" else "utf-8"
        filename = u"caf\xe9".encode(encoding)
        self.assertIsNone(magic.coerce_filename(None))
        self.assertIs(magic.coerce_filename(filename), filename)
        self.assertEqual(magic.coerce_filename(Text(u"caf\xe9")), filename)
        for invalid in (3, bytearray(filename)):
            with self.assertRaises(TypeError):
                magic.coerce_filename(invalid)

    @unittest.skipUnless(hasattr(os, "fspath"), "requires the path protocol")
    def test_compat_accepts_pathlike_filenames(self):
        class CustomPath(os.PathLike):
            def __init__(self, path):
                self.path = path

            def __fspath__(self):
                return self.path

        handle = magic.open(magic.MAGIC_MIME_TYPE)
        try:
            self.assertEqual(handle.load(), 0)
            for path in (self.filename, os.fsencode(self.filename)):
                with self.subTest(path=path):
                    self.assertEqual(
                        handle.file(CustomPath(path)), self.expected_mime_type
                    )
                    self.assert_result(magic.detect_from_filename(CustomPath(path)))
            with self.assertRaises(TypeError):
                handle.load(CustomPath(None))
        finally:
            handle.close()

    @unittest.skipUnless(sys.platform == "linux", "requires arbitrary filename bytes")
    def test_detect_from_filename_surrogateescape(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(os.fsencode(tmp), b"report-\xff.pdf")
            shutil.copyfile(self.filename, path)
            self.assert_result(magic.detect_from_filename(os.fsdecode(path)))

    def test_detect_from_fobj(self):
        if SKIP_FROM_DESCRIPTOR:
            self.skipTest("magic_descriptor is broken in this version of libmagic")

        with open(self.filename) as fobj:
            result = magic.detect_from_fobj(fobj)
        self.assert_result(result)

    @unittest.skipUnless(sys.version_info[0] >= 3, "requires Python 3 str")
    def test_detect_from_content_text(self):
        class Text(str):
            pass

        for text in ("plain text\n", Text("café")):
            self.assertEqual(
                magic.detect_from_content(text),
                magic.detect_from_content(text.encode("utf-8")),
            )

    def test_detect_from_content(self):
        with open(self.filename, "rb") as fobj:
            result = magic.detect_from_content(fobj.read(4096))
        self.assert_result(result)

    @unittest.skipUnless(hasattr(sys, "unraisablehook"), "requires sys.unraisablehook")
    def test_detect_load_failure_cleans_up(self):
        unraisable = []
        old_hook = sys.unraisablehook
        old_magic = os.environ.get("MAGIC")
        sys.unraisablehook = unraisable.append
        os.environ["MAGIC"] = os.path.join(TESTDATA_DIR, "missing.mgc")
        try:
            with self.assertRaises(magic.compat.error):
                magic.compat.MagicDetect()
        finally:
            sys.unraisablehook = old_hook
            if old_magic is None:
                del os.environ["MAGIC"]
            else:
                os.environ["MAGIC"] = old_magic
        self.assertEqual(unraisable, [])

    def test_detect_from_content_bytes_like(self):
        with open(self.filename, "rb") as fobj:
            data = fobj.read(4096)
        self.assert_result(magic.detect_from_content(bytearray(data)))
        self.assert_result(magic.detect_from_content(memoryview(data)))

    @unittest.skipUnless(sys.version_info[0] >= 3, "requires Python 3 buffer support")
    def test_compat_borrows_writable_buffer(self):
        import ctypes
        from unittest.mock import patch
        from magic import compat

        with open(self.filename, "rb") as fobj:
            data = bytearray(fobj.read(4096))
        address = ctypes.addressof(ctypes.c_char.from_buffer(data))
        native_buffer = compat._buffer
        calls = []

        def capture(cookie, buf, size):
            calls.append((ctypes.addressof(buf), size))
            return native_buffer(cookie, buf, size)

        with patch.object(compat, "_buffer", capture):
            self.assert_result(magic.detect_from_content(data))
            handle = magic.open(magic.MAGIC_MIME_TYPE)
            try:
                handle.load()
                self.assertEqual(
                    handle.buffer(memoryview(data)), self.expected_mime_type
                )
            finally:
                handle.close()
        self.assertEqual(calls, [(address, len(data))] * 3)


if __name__ == "__main__":
    unittest.main()
