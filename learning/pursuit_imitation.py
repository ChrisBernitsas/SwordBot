"""Client-only demonstrations. Human turns and key alignment are approximate."""

import json
from pathlib import Path

from diagnostics.combat_analysis import windows
from diagnostics.trained_policy import reference_observation, snapshot
from learning.curriculum_env import Features, PITCH, YAW, bearing

HUMAN = Path("recordings/managed-v3-v4/lunar.jsonl")


def quantize(delta, bins):
    index = min(range(len(bins)), key=lambda i: abs(delta - .15 * bins[i]))
    return index, max(0., .25 * (1 - abs(delta - .15 * bins[index]) / .6))


def human_examples(path=HUMAN):
    """Partition complete rounds before extracting confidence-weighted labels."""
    rows = [json.loads(line) for line in path.open()]
    groups = {"supplement": [], "validation": []}
    rounds = {"supplement": set(), "validation": set()}
    for (_, rid), marks in windows(rows, nested=True).items():
        if rid <= 11:
            continue
        group = "validation" if rid >= 43 else "supplement"
        start, stop = (marks[k] for k in ("round_start", "round_end"))
        target = start["round"]["bot_entity"]
        active = rows[start["seq"] + 1:stop["seq"]]
        view = {r["tick"]: r.get("aim", {}) for r in active if r["type"] == "tick_start"}
        features = Features()
        older = (0.,) * 7
        ticks = [r for r in active if r["type"] == "tick"]
        for a, b in zip(ticks, ticks[1:]):
            obs = next((p for p in a["others"] if p["id"] == target), None)
            if obs is None or a["tick"] + 1 != b["tick"]:
                features = Features()
                older = (0.,) * 7
                continue
            current = reference_observation(snapshot(a["me"], a["motion"], a["health"], obs))
            base = features.encode(current)
            encoded = (*base, *older, 0.)
            older = base[-7:]
            yaw, wy = quantize((b["me"]["yaw"] - a["me"]["yaw"] + 180) % 360 - 180, YAW)
            pitch, wp = quantize(b["me"]["pitch"] - a["me"]["pitch"], PITCH)
            keys = b["keys"]
            longitudinal = 1 if keys["w"] else 2 if keys["s"] else 0
            lateral = 1 if keys["d"] else 2 if keys["a"] else 0
            action = (yaw, pitch, longitudinal, lateral, int(keys["jump"]), int(keys["sprint"]), int(keys["attack"]))
            features.last_action = action
            aim = view.get(b["tick"], {})
            if (not aim.get("focus") or aim.get("gui") or not 4 <= bearing(current)[3] <= 8
                    or not any(p["id"] == target and p["pickable"] for p in aim.get("players", []))
                    or any(not r["me"]["ground"] or r["me"]["hurt"] or
                           r["me"]["blocking"] or r["keys"]["use"] for r in (a, b))):
                continue
            ww = .25 if (a["keys"]["w"], a["keys"]["s"]) == (keys["w"], keys["s"]) and not (
                keys["w"] and keys["s"]) else 0.
            ws = .25 if (a["keys"]["a"], a["keys"]["d"]) == (keys["a"], keys["d"]) and not (
                keys["a"] and keys["d"]) else 0.
            if wy or wp or ww or ws:
                groups[group].append((encoded, action, (wy, wp, ww, ws, 0., 0., 0.)))
                rounds[group].add(rid)
    return groups, {k: sorted(v) for k, v in rounds.items()}
