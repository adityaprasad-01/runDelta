import io
import unittest

from rundelta.capture import capture
from rundelta.compare import describe


class CompareTest(unittest.TestCase):
    def test_inline_diff_display_limit(self):
        before = capture(io.BytesIO(b"old\n"))
        diff_prefix = "--- before\n+++ after\n@@ -1 +1 @@\n-old\n+"
        limit = 16_384
        for length in (100, limit, limit + 1):
            with self.subTest(length=length):
                replacement = "x" * (length - len(diff_prefix))
                after = capture(io.BytesIO(replacement.encode() + b"\n"))
                summary, diff = describe("stdout", before, after).split("\n", 1)
                self.assertEqual(diff, (diff_prefix + replacement)[:limit])
                self.assertEqual("inline diff truncated" in summary, length > limit)
                self.assertNotIn("first 32 KiB shown", summary)

    def test_other_diff_limits_have_separate_notices(self):
        before = capture(io.BytesIO(b"old\n"))
        truncated = capture(io.BytesIO(b"old\n" + b"x" * 32_768))
        capture_note = describe("stdout", None, truncated).split("\n", 1)[0]
        self.assertIn("first 32 KiB shown", capture_note)
        self.assertIn("inline diff truncated", capture_note)

        many_lines = capture(io.BytesIO(b"x\n" * 5000))
        line_note = describe("stdout", before, many_lines)
        self.assertIn("too many lines for inline diff", line_note)
        self.assertNotIn("inline diff truncated", line_note)
