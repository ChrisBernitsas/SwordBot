import gzip
import json
from pathlib import Path
import tempfile
import unittest

from diagnostics.unified_recording import audit


class UnifiedRecordingTest(unittest.TestCase):
    def test_negative_coordinates_boundary_and_explicit_unknown(self):
        chunk = {"chunk_x": -2, "chunk_z": -1, "dimension": 0, "load_generation": 1}
        rows = [
            {"type": "start", "schema": 3, "scope": "local"},
            dict(chunk, type="chunk_snapshot_scheduled"),
        ]
        for i in range(16):
            rows.append(dict(chunk, type="chunk_snapshot_section_captured", section_index=i,
                             coverage_blocks=4096, state_encoding="uniform_u16_v1",
                             state_data=str(16 * i)))
        rows.extend([
            dict(chunk, type="chunk_snapshot_completed", captured_sections=16),
            dict(chunk, type="chunk_snapshot_block_reconciled", x=-17, y=31, z=-1, runtime_state_id=912),
            dict(chunk, type="chunk_snapshot_unloaded"),
            {"type": "end", "reason": "manual"},
        ])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "capture.jsonl.gz"
            with gzip.open(path, "wt", encoding="utf-8") as stream:
                for index, row in enumerate(rows):
                    stream.write(json.dumps(dict(row, seq=index, elapsed_ns=index)) + "\n")
            block = (-17, 31, -1)
            self.assertIsNone(audit(path, block, 2)["runtime_state_id"])
            self.assertEqual(audit(path, block, 3)["runtime_state_id"], 16)
            self.assertEqual(audit(path, block, 19)["runtime_state_id"], 912)
            self.assertIsNone(audit(path, block)["runtime_state_id"])
            path.write_bytes(path.read_bytes()[:-5])
            with self.assertRaises(EOFError):
                audit(path)


if __name__ == "__main__":
    unittest.main()
