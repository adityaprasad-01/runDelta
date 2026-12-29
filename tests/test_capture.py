import hashlib
import io
import unittest

from rundelta.capture import PREVIEW, capture


class CaptureTest(unittest.TestCase):
    def test_preview_boundary(self):
        for size, truncated in (
            (PREVIEW - 1, False),
            (PREVIEW, False),
            (PREVIEW + 1, True),
        ):
            with self.subTest(size=size):
                data = b"x" * size
                result = capture(io.BytesIO(data))

                self.assertEqual(result["size"], size)
                self.assertEqual(result["text"], "x" * min(size, PREVIEW))
                self.assertEqual(result["truncated"], truncated)
                self.assertEqual(result["digest"], hashlib.sha256(data).hexdigest())

    def test_digest_includes_bytes_beyond_identical_previews(self):
        first = b"a" * PREVIEW + b"first tail"
        second = b"a" * PREVIEW + b"second tail"

        first_result = capture(io.BytesIO(first))
        second_result = capture(io.BytesIO(second))

        self.assertEqual(first_result["text"], second_result["text"])
        self.assertNotEqual(first_result["digest"], second_result["digest"])

    def test_mirror_receives_the_complete_stream(self):
        data = b"payload" * (PREVIEW // 7 + 100)
        mirror = io.BytesIO()

        result = capture(io.BytesIO(data), mirror)

        self.assertEqual(mirror.getvalue(), data)
        self.assertEqual(result["size"], len(data))
        self.assertTrue(result["truncated"])


if __name__ == "__main__":
    unittest.main()
