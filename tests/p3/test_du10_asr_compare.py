import unittest
from scripts.du10_asr_compare import coverage, normalize


class SpeechComparisonTests(unittest.TestCase):
    def test_math_is_retained(self):
        self.assertEqual(normalize("P(i), 312!"), "pi312")

    def test_unmatched_edges(self):
        self.assertEqual(coverage(["before", "xy12345z", "after"], "before12345after", [1]),
                         dict(matched=5, total=8, missing_start=2, missing_end=1))

    def test_empty_decode(self):
        self.assertEqual(coverage(["one", "two"], "", [0,1]),
                         dict(matched=0, total=6, missing_start=6, missing_end=6))

    def test_full_span(self):
        self.assertEqual(coverage(["ab","cd","ef"], "abcdef", [1,2])["matched"], 4)


class WindowTests(unittest.TestCase):
    def test_choose_long_pause_and_keep_full_timeline(self):
        from scripts.du10_asr_compare import split_windows
        self.assertEqual(split_windows([(0, 24), (24, 29)], [(6, 8), (7, 11)], 10),
                         [(0, 9), (9, 19), (19, 24), (24, 29)])

    def test_invalid_window(self):
        from scripts.du10_asr_compare import split_windows
        with self.assertRaises(ValueError):
            split_windows([(0, 24)], [], 0)
