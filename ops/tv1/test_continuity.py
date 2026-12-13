import unittest
from unittest.mock import patch

from ops.tv1 import continuity


class ContinuityTests(unittest.TestCase):
    def test_unrelated_imports_do_not_mask_gaps(self):
        before = dict(core="core", recorder="recorder", release="v1", sample=100,
                      samples=10, clip=[10, 20])
        after = dict(before, release="v2", sample=103, samples=13, clip=[20, 30])
        rows = {"rows": [{"ts": 100}]}
        with patch.object(continuity, "check_clip"), patch.object(continuity, "read") as read:
            # 3 seconds in the 4-second interval, plus one older imported row.
            read.side_effect = [rows, {"points": [1], "summary": {"recorded_seconds": 3}}]
            with self.assertRaises(AssertionError):
                continuity.compare(before, after, False)
            # Complete interval plus unrelated imports should pass.
            read.side_effect = [rows, {"points": [1], "summary": {"recorded_seconds": 4}}]
            continuity.compare(before, dict(after, samples=50), False)
