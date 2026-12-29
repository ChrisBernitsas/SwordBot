"""Compare the resident receiver with mapped Python on recorded packet receipts."""

import argparse
import ctypes as c
from itertools import chain
from math import dist
from pathlib import Path

from physics.damage import PlayerDamageState, Weapon
from physics.duel import ServerState
from physics.native_event_wave import Frame, Packet, PacketKind, RemoteView, Vec
from physics.observation_validation import receive_replay
from physics.validate_duel import read_trace


def recorded_packet(row):
    kind = row["type"]
    if kind == "track_head":
        return Packet(yaw=row["yaw"], kind=PacketKind.TRACK_HEAD)
    absolute = kind == "track_absolute"
    look = row.get("look")
    return Packet(Vec(*row["position" if absolute else "delta"]), *(look or (0, 0)), PacketKind.TRACK_POSE,
                  0, row["ground"], absolute, look is not None)


def recorded_receiver(library, path):
    client = read_trace(path, 2, "manual")
    first = next(row for row in client if row["type"] == "tick")
    initial, = first["others"]
    seed = ServerState(tuple(initial["pos"]), (0., 0., 0.), initial["ground"], initial["yaw"], initial["pitch"],
                       initial["sprinting"], 0., Weapon.EMPTY_HAND, PlayerDamageState(), 1.,
                       head_yaw=initial["headYaw"])
    reference = list(receive_replay(client, seed, initial))
    captured_ticks = [row["tick"] for row in client if row["type"] == "tick" and row["tick"] != 0]
    if captured_ticks != [row["tick"] for row, *_ in reference]:
        raise ValueError("replay needs a continuously visible opponent")
    frames, offsets = [], 0
    for _, _, _, _, packets, start in reference:
        frames.append(Frame(start["elapsed_ns"], offsets, len(packets)))
        offsets += len(packets)
    packets = list(chain.from_iterable(map(recorded_packet, row[4]) for row in reference))
    anchor = RemoteView(Vec(*initial["pos"]), initial["yaw"], initial["pitch"], initial["headYaw"],
                        -1, initial["ground"], initial["sprinting"], False)
    rows = (RemoteView * len(frames))()
    lib = c.CDLL(str(Path(library).resolve()))
    replay = lib.swordbot_replay_remote
    replay.argtypes = (c.POINTER(RemoteView), c.POINTER(Packet), c.POINTER(Frame), c.c_size_t,
                       c.POINTER(RemoteView))
    replay.restype = None
    replay(c.byref(anchor), (Packet * len(packets))(*packets), (Frame * len(frames))(*frames), len(frames), rows)
    worst_live = 0.
    for native, (tick, observed, py, *_) in zip(rows, reference, strict=True):
        if ((tuple(native.feet), native.yaw, native.pitch, native.head, bool(native.grounded)) !=
                (py.feet, py.yaw, py.pitch, py.head_yaw, py.on_ground)):
            raise AssertionError(f"native and Python receiver differ at recorded tick {tick['tick']}")
        worst_live = max(worst_live, dist(native.feet, observed["pos"]))
    return dict(ticks=len(rows), packets=len(packets), max_live_position_error=worst_live)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("library", type=Path)
    parser.add_argument("receivers", nargs="+", type=Path)
    args = parser.parse_args()
    for path in args.receivers:
        print(path.name, recorded_receiver(args.library, path))


if __name__ == "__main__":
    main()
