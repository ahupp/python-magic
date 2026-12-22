# coding: utf-8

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

    def test_detect_from_filename(self):
        result = magic.detect_from_filename(self.filename)
        self.assert_result(result)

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

    def test_detect_load_failure_cleans_up(self):
        unraisable = []
        old_hook = sys.unraisablehook
        old_magic = os.environ.get("MAGIC")
        sys.unraisablehook = unraisable.append
        os.environ["MAGIC"] = "nonexistent"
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


if __name__ == "__main__":
    unittest.main()
