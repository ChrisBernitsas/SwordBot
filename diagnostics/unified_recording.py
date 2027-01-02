"""Audit a completed SwordBot recording and optionally query observed terrain."""
import argparse
import base64
from collections import Counter
import gzip
import json
from pathlib import Path
import struct


def read_rows(path):
    path = Path(path)
    opener = gzip.open if path.name.endswith((".gz", ".gz.partial")) else open
    with opener(path, "rt", encoding="utf-8") as stream:
        for line in stream:
            yield json.loads(line)


def section_data(row):
    if row["coverage_blocks"] != 4096:
        raise ValueError("incorrect section coverage")
    if row["state_encoding"] == "uniform_u16_v1":
        value = int(row["state_data"])
        if not 0 <= value <= 65535:
            raise ValueError("incorrect uniform state")
        return value
    if row["state_encoding"] != "u16le_base64_v1" or row["state_layout"] != "local_y_z_x":
        raise ValueError("unknown terrain encoding")
    data = base64.b64decode(row["state_data"], validate=True)
    if len(data) != 8192:
        raise ValueError("incorrect dense section size")
    return data


def audit(path, block=None, at=None):
    counts = Counter()
    pending = {}
    complete = set()
    directions = Counter()
    value = None
    stamp = -1
    end = None
    scope = None
    for index, row in enumerate(read_rows(path)):
        kind = row["type"]
        if row["seq"] != index or row["elapsed_ns"] < stamp or end is not None:
            raise ValueError(f"invalid event order at seq {index}")
        if index == 0:
            if kind != "start" or row.get("schema") != 3:
                raise ValueError("expected a unified schema-3 recording")
            scope = row["scope"]
        stamp = row["elapsed_ns"]
        counts[kind] += 1
        key = None
        interested = False
        if kind.startswith("chunk_snapshot_"):
            key = (row["dimension"], row["chunk_x"], row["chunk_z"], row["load_generation"])
            interested = (block is not None and (at is None or index <= at)
                          and key[1:3] == (block[0] >> 4, block[2] >> 4))
        if kind == "chunk_snapshot_scheduled":
            if key in pending or key in complete:
                raise ValueError(f"duplicate chunk generation at seq {index}")
            pending[key] = set()
            if interested:
                value = None
        elif kind == "chunk_snapshot_section_captured":
            section = row["section_index"]
            if key not in pending or section in pending[key] or not 0 <= section < 16:
                raise ValueError(f"invalid chunk section at seq {index}")
            pending[key].add(section)
            data = section_data(row)
            if interested and section == block[1] >> 4:
                offset = ((block[1] & 15) << 8) | ((block[2] & 15) << 4) | (block[0] & 15)
                value = struct.unpack_from("<H", data, offset * 2)[0] if isinstance(data, bytes) else data
        elif kind == "chunk_snapshot_completed":
            if pending.pop(key, None) != set(range(16)) or row["captured_sections"] != 16:
                raise ValueError(f"incomplete chunk labeled complete at seq {index}")
            complete.add(key)
        elif kind == "chunk_snapshot_unloaded":
            pending.pop(key, None)
            complete.discard(key)
            if interested:
                value = None
        elif kind == "chunk_snapshot_block_reconciled" and interested:
            if block == (row["x"], row["y"], row["z"]):
                value = row["runtime_state_id"]
        elif kind == "packet_observed":
            directions[row["direction"]] += 1
        elif kind == "end":
            end = row["reason"]
    if end is None:
        raise ValueError("recording has no end event")
    return {
        "scope": scope, "end": end, "event_counts": dict(counts),
        "packet_directions": dict(directions), "chunks_complete_at_close": len(complete),
        "chunks_pending_at_close": len(pending), "capture_has_gaps": bool(
            counts["capture_gap"] or counts["capture_error"] or end in ("start_error", "write_error")),
        **({"block": block, "at_seq": at, "runtime_state_id": value} if block is not None else {}),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recording", type=Path)
    parser.add_argument("--block", nargs=3, type=int, metavar=("X", "Y", "Z"))
    parser.add_argument("--at", type=int, help="inclusive sequence cutoff for the block query")
    args = parser.parse_args()
    result = audit(args.recording, tuple(args.block) if args.block is not None else None, args.at)
    print(json.dumps(result, indent=2))
    return int(result["capture_has_gaps"])


if __name__ == "__main__":
    raise SystemExit(main())
