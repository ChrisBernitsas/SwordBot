import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import unittest

from learning.league_archive import archive_checkpoint, historical_weights, matrix_results, sample_historical


class LeagueArchiveTests(unittest.TestCase):
    def test_archive_is_content_addressed_and_detects_corruption(self):
        with TemporaryDirectory() as temp:
            base = Path(temp)
            source, archive = base / "checkpoint.pt", base / "archive"
            source.write_bytes(b"checkpoint")
            entry = archive_checkpoint(archive, source, label="B-1", update=50)
            self.assertEqual(archive_checkpoint(archive, source, label="B-1", update=50), entry)
            self.assertEqual(json.loads((archive / f"{entry['sha256']}.json").read_text()), entry)
            target = archive / entry["file"]
            self.assertEqual(target.read_bytes(), source.read_bytes())
            target.write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                archive_checkpoint(archive, source, label="B-1", update=50)

    def test_weights_favor_competitive_rivals_and_keep_a_floor(self):
        rivals = ("even", "easy", "hard", "unrated")
        records = {"even": (80, 80, 0), "easy": (150, 10, 0), "hard": (10, 150, 0)}
        weights = historical_weights(rivals, records)
        self.assertAlmostEqual(sum(weights.values()), 1.)
        self.assertGreater(weights["even"], weights["easy"])
        self.assertEqual(weights["even"], weights["unrated"])
        self.assertAlmostEqual(weights["easy"], weights["hard"])
        self.assertGreater(weights["hard"], .5 / len(rivals))
        self.assertEqual(sample_historical(Random(39), rivals, records),
                         sample_historical(Random(39), rivals, records))

    def test_matrix_orientation_preserves_timeouts(self):
        def row(a, b, won, timeout, mode="sampled"):
            return dict(policy=a, rival_policy=b, win=won, timeout=timeout, mode=mode)

        outcomes = [row("A", "B", True, False), row("B", "A", False, False),
                    row("B", "A", True, False), row("B", "A", False, True),
                    row("A", "B", False, False, "greedy"), row("A", None, True, False)]
        self.assertEqual(matrix_results(outcomes, "A", ("B", "C")), {"B": (2, 1, 1), "C": (0, 0, 0)})
