import tempfile
import unittest
from pathlib import Path

from src.recordings import clips, RETENTION_MS


class ArchiveTests(unittest.TestCase):
    def test_retention_only_removes_expired_recordings(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cutoff = 1800000000000
            expired = root / f"{cutoff-30000}-{cutoff}.mp4"
            kept = root / f"{cutoff}-{cutoff+30000}.mp4"
            unrelated = root / "other.mp4"
            for path in [expired, kept, unrelated]:
                path.touch()
            self.assertEqual(clips(root, cutoff + RETENTION_MS), [(cutoff, cutoff+30000)])
            self.assertTrue(expired.exists())
            clips(root, cutoff + RETENTION_MS, prune=True)
            self.assertFalse(expired.exists())
            self.assertTrue(kept.exists() and unrelated.exists())
