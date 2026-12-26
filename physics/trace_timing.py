"""Packet and tick correspondence for loopback diagnostics."""

from collections import Counter, defaultdict
from statistics import median


CLIENT_OUT = {
    "move_send": "move", "attack": "attack", "slot_send": "slot",
    "use_send": "use", "release_send": "release", "action": "action",
}
CLIENT_IN = {"health_receive": "health", "hurt": "hurt", "velocity": "velocity"}
FIELDS = {
    "move": ("ground", "reported_pos", "yaw", "pitch"),
    "attack": ("target",), "slot": ("slot",), "action": ("action",),
    "health": ("health",), "hurt": ("target",), "velocity": ("target", "raw"),
}


def signature(kind, row):
    fields = []
    for key in FIELDS.get(kind, ()):
        value = row.get(key, row.get("id") if key == "target" else None)
        fields.append(tuple(value) if isinstance(value, list) else value)
    return kind, *fields


def packet_alignment(client, server):
    """Return the unique contiguous client segment in the server packet stream, if present."""
    if not client or len(client) > len(server):
        return None
    counts = Counter(server)
    anchor = min(range(len(client)), key=lambda index: counts[client[index]])
    candidates = (
        index - anchor for index, payload in enumerate(server)
        if payload == client[anchor] and 0 <= index - anchor <= len(server) - len(client)
    )
    matches = [offset for offset in candidates if server[offset:offset + len(client)] == client]
    return matches[0] if len(matches) == 1 else None


def packet_pairs(client, server, *, outbound):
    """Pair one connection and direction by payload and FIFO, independent of clocks."""
    names = CLIENT_OUT if outbound else CLIENT_IN
    suffix = "_begin" if outbound else "_send"
    player = client[0]["me"]
    client_packets = [(signature(names[row["type"]], row), row) for row in client if row["type"] in names]
    server_types = {kind + suffix: kind for kind in names.values()}
    server_packets = [
        (signature(server_types[row["type"]], row), row) for row in server
        if row.get("player") == player and row["type"] in server_types
    ]
    offset = packet_alignment([key for key, _ in client_packets], [key for key, _ in server_packets])
    if offset is None:
        return None
    return tuple((key[0], client_row, server_row) for (key, client_row), (_, server_row)
                 in zip(client_packets, server_packets[offset:]))


def timing_details(label, client, server):
    starts = {row["tick"]: row["seq"] for row in client if row["type"] == "tick_start"}
    ends = {row["tick"]: row["seq"] for row in client if row["type"] == "tick"}
    complete = starts.keys() & ends.keys()
    bad = sum(not ends.get(tick - 1, -1) < starts[tick] < ends[tick] for tick in complete)
    yield (f"{label} tick pairs: {len(complete)} complete, {len(ends.keys() - starts.keys())} END-only, "
           f"{len(starts.keys() - ends.keys())} START-only, {bad} complete pairs out of order")
    inputs = Counter((row["binding"], row["down"]) for row in client if row["type"] == "input")
    yield f"{label} input edges (binding, down): {dict(sorted(inputs.items()))}"
    optional = Counter(row["type"] for row in client if row["type"] in
                       ("swing_send", "track_relative", "track_absolute", "track_head"))
    if optional:
        yield f"{label} loopback tracker and swing rows: {dict(sorted(optional.items()))}"
    for outbound in (True, False):
        pairs = packet_pairs(client, server, outbound=outbound)
        direction = "tap→handler" if outbound else "send→tap"
        if pairs is None:
            yield f"{label} {direction}: no unique contiguous payload alignment"
            continue
        gaps = defaultdict(list)
        for kind, local, remote in pairs:
            gaps[kind].append((remote["ms"] - local["ms"]) * (1 if outbound else -1))
        for kind, values in sorted(gaps.items()):
            yield (f"{label} {kind} {direction} wall ms: n={len(values)} "
                   f"min={min(values)} median={median(values):g} max={max(values)}")
