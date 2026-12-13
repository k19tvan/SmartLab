import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from src.recordings import clips


class ArchiveTests(unittest.TestCase):
    def test_old_72_hour_clip_is_kept_under_seven_day_policy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            now = 1800000000000
            age = 72 * 3600 * 1000
            path = root / f"{now-age-30000}-{now-age}.mp4"
            path.touch()
            clips(root, now, prune=True)
            self.assertTrue(path.exists())
            with patch("src.recordings.RETENTION_MS", age):
                clips(root, now, prune=True)
            self.assertFalse(path.exists())

    def test_retention_only_removes_expired_recordings(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            now = 1800000000000
            cutoff = now - 604800000  # Exactly seven days before the simulated check.
            expired = root / f"{cutoff-30000}-{cutoff}.mp4"
            kept = root / f"{cutoff}-{cutoff+30000}.mp4"
            unrelated = root / "other.mp4"
            for path in [expired, kept, unrelated]:
                path.touch()
            self.assertEqual(clips(root, now), [(cutoff, cutoff+30000)])
            self.assertTrue(expired.exists())
            clips(root, now, prune=True)
            self.assertFalse(expired.exists())
            self.assertTrue(kept.exists() and unrelated.exists())
