#!/usr/bin/env python3
"""Summarises the knockback and explosion values in recordings. Usage: python3 knockback.py FOLDER_OR_FILES"""
import gzip
import glob, json, math, os, statistics, sys


def load(path):
    rows = []
    opener = gzip.open if os.fspath(path).endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as f:
        for line in f:
            try:
                rows.append(json.loads(line))
            except ValueError:
                pass  # a half-written last line
    return rows


def samples(rows):
    """Yields (group, horizontal, vertical) for every velocity change the server gave the recording player."""
    me, last = None, None
    for r in rows:
        if r["type"] == "start":
            me = r["me"]
        elif r["type"] == "tick":
            last = r
        elif r["type"] in ("velocity", "explosion") and last:
            if r["type"] == "velocity" and r["id"] != me:
                continue
            x, y, z = r["v"]
            if r["type"] == "explosion":
                group = "explosion"
            else:
                mine = last["me"]
                near = min(last["others"], key=lambda o: math.dist(o["pos"], mine["pos"]), default=None)
                group = "hit: me %s, attacker %s" % (
                    "on ground" if mine["ground"] else "in air",
                    "unknown" if near is None else "sprinting" if near["sprinting"] else "not sprinting")
            yield group, math.hypot(x, z), y


def main(args):
    files = []
    for a in args:
        if os.path.isdir(a):
            files.extend(glob.glob(os.path.join(a, "*.jsonl")))
            files.extend(glob.glob(os.path.join(a, "*.jsonl.gz")))
        else:
            files.append(a)
    groups = {}
    for path in files:
        rows = load(path)
        server = next((r["server"] for r in rows if r["type"] == "start"), "?")
        for group, h, v in samples(rows):
            groups.setdefault((server, group), []).append((h, v))
    if not groups:
        print("No knockback found in %d file(s)." % len(files))
    for (server, group), values in sorted(groups.items()):
        h, v = zip(*values)
        print("%s | %s | n=%d | horizontal median %.4f (%.4f to %.4f) | vertical median %.4f (%.4f to %.4f)"
              % (server, group, len(values), statistics.median(h), min(h), max(h),
                 statistics.median(v), min(v), max(v)))


if __name__ == "__main__":
    main(sys.argv[1:] or ["."])
