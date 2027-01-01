"""Replay walking and passive knockback controls on a recorded terrain layout."""

from argparse import ArgumentParser
from math import dist, sqrt
from pathlib import Path
import json

from physics.duel import Duel, DuelAction, DuelConfig, PlayerSetup
from physics.movement import ClientMovement, MovementInput, apply_velocity_packet, step_movement
from physics.native_combat_replay import Probes, compare_damage
from physics.native_event_wave import Command, Deadline, EventWave, Fixture, WaveInputs
from physics.terrain import BlockVolume, Platform, Terrain
from physics.validate_duel import index_client, read_trace

TICK_NS = 50_000_000


def review(lunar, observer, server, world, library, anchor, last):
    first = lunar[anchor][0]
    start = ClientMovement(tuple(first["me"]["pos"]), tuple(first["motion"]), first["me"]["ground"])
    peer = min(observer.values(), key=lambda entry: abs(entry[0]["ms"] - first["ms"]))[0]
    rows = [lunar[tick][0] for tick in range(anchor + 1, last + 1)]
    if not (start.on_ground and peer["me"]["ground"]) or any(
        row["me"]["sprinting"] or row["using_item"] or row["health"] != first["health"]
        for row in rows
    ):
        raise ValueError("expected a grounded start and an unassisted walk through the comparison window")
    stationary = ClientMovement(tuple(peer["me"]["pos"]), tuple(peer["motion"]), True)
    setups = (PlayerSetup(start, yaw=first["me"]["yaw"]), PlayerSetup(stationary, yaw=peer["me"]["yaw"]))
    actions = [
        MovementInput(*(row["keys"][key] for key in ("w", "s", "a", "d", "jump", "sprint", "sneak")))
        for row in rows
    ]
    deadlines = tuple(TICK_NS * (i + 1) for i in range(len(rows)))
    inputs = tuple(DuelAction(action, row["me"]["yaw"], row["me"]["pitch"])
                   for row, action in zip(rows, actions, strict=True))
    frames = (
        tuple((t - 2, (Command.combat(action),)) for t, action in zip(deadlines, inputs, strict=True)),
        tuple((t - 1, (Command.input(MovementInput(), peer["me"]["yaw"]),)) for t in deadlines),
    )
    fixture = Fixture.fight(setups, frames, deadlines, world=world, end=Deadline.OPEN)
    metrics = {key: [] for key in ("position", "velocity", "ground", "cpp_position", "cpp_velocity",
                                  "cpp_ground", "backend_position", "backend_velocity")}
    duel = Duel(*setups, config=DuelConfig(terrain=world, max_ticks=None))
    with EventWave(library, WaveInputs([fixture])) as wave:
        for row, action in zip(rows, inputs, strict=True):
            duel.step(action)
            predicted = duel.clients[0].movement
            wave.advance(1)
            native = wave.states()[0].local[0].movement()
            for name, state in (("", predicted), ("cpp_", native)):
                metrics[name + "position"].append(dist(row["me"]["pos"], state.position))
                metrics[name + "velocity"].append(dist(row["motion"], state.velocity))
                metrics[name + "ground"].append(row["me"]["ground"] != state.on_ground)
            metrics["backend_position"].append(dist(predicted.position, native.position))
            metrics["backend_velocity"].append(dist(predicted.velocity, native.velocity))
        outcome = wave.end_reasons()[0].name
    crossing = next((row["tick"] for row in rows if row["me"]["pos"][1] < world.void_y), None)
    loss = [
        (row["tick"], row["ms"], row["health"], next(s["pos"][1] for s in row["states"] if s["id"] == row["player"]))
        for row in server if row["type"] == "health_send" and row["player"] == first["me"]["id"]
        and row["ms"] >= first["ms"] and row["health"] < first["health"]
    ]
    server_moves = [
        (row["tick"], row["ms"], state)
        for row in server if row["type"] == "move_end" and row["player"] == first["me"]["id"]
        and first["ms"] - 100 <= row["ms"] <= rows[-1]["ms"] + 100
        for state in row["states"] if state["id"] == row["player"]
    ]
    first_below = next(((tick, ms, state["pos"]) for tick, ms, state in server_moves
                        if state["pos"][1] < world.void_y), None)
    return {
        "client_ticks": [anchor + 1, last],
        "forward_ticks": sum(action.forward for action in actions),
        "sneak_ticks": sum(action.sneak for action in actions),
        "maximum_live_x": max(row["me"]["pos"][0] for row in rows),
        "maximum_server_x_before_cutoff": max(state["pos"][0] for _, _, state in server_moves
                                              if state["pos"][1] >= world.void_y),
        "first_airborne_client_tick": next((r["tick"] for r in rows if not r["me"]["ground"]), None),
        "client_crossing_tick": crossing,
        "client_final": rows[-1]["me"]["pos"],
        "python_final": predicted.position,
        "native_final": native.position,
        "python_end": duel.outcome.reason.name if duel.outcome else "RUNNING",
        "native_end": outcome,
        "server_first_below": first_below,
        "server_hp_after_crossing": loss if first_below else [],
        "errors": {key: sum(samples) if key.endswith("ground") else {
            "rms": sqrt(sum(x*x for x in samples)/len(samples)), "max": max(samples)
        } for key, samples in metrics.items()},
    }


def review_impulse(ticks, world, library, impact, end, peer):
    """Score passive movement from packet receipt through landing or first void crossing."""
    previous = ticks[impact - 1][0]
    raw, = ticks[impact][2]
    initial = ClientMovement(tuple(previous["me"]["pos"]), tuple(previous["motion"]), previous["me"]["ground"])
    predicted = apply_velocity_packet(initial, raw)
    yaw = previous["me"]["yaw"]
    stop = next((i for i in range(impact, end + 1) if ticks[i][0]["me"]["pos"][1] < world.void_y), end)
    rows = [ticks[i][0] for i in range(impact, stop + 1)]
    if any(any(r["keys"][key] for key in ("w", "a", "s", "d", "jump", "sprint", "sneak"))
           or r["using_item"] for r in rows) or any(ticks[i][2] for i in range(impact + 1, stop + 1)):
        raise ValueError("expected one impulse and passive receiver movement")
    controls = MovementInput()
    deadlines = tuple(TICK_NS * (i + 1) for i in range(len(rows)))
    lane = tuple((t - 1, (Command.input(controls, yaw),)) for t in deadlines)
    # The second lane remains idle. Impulse motion is isolated from attack admission.
    observer = PlayerSetup(ClientMovement(tuple(peer["me"]["pos"]), tuple(peer["motion"]), peer["me"]["ground"]))
    fixture = Fixture.fight((PlayerSetup(initial, yaw=yaw), observer), (lane, ()), deadlines,
                            world=world, end=Deadline.OPEN, impulses=((0, raw, 0),))
    position, velocity, native_position, native_velocity = [], [], [], []
    grounded_mismatches = 0
    with EventWave(library, WaveInputs([fixture])) as wave:
        for row in rows:
            predicted = step_movement(predicted, controls, world, yaw=yaw)
            wave.advance(1)
            native = wave.states()[0].local[0].movement()
            position.append(dist(predicted.position, row["me"]["pos"]))
            velocity.append(dist(predicted.velocity, row["motion"]))
            native_position.append(dist(native.position, predicted.position))
            native_velocity.append(dist(native.velocity, predicted.velocity))
            grounded_mismatches += not (row["me"]["ground"] == predicted.on_ground == native.on_ground)
        outcome = wave.end_reasons()[0].name
    return dict(client_ticks=[impact, stop], raw=raw, actual_final=rows[-1]["me"]["pos"],
                python_final=predicted.position, native_final=native.position, native_end=outcome,
                position_rms=sqrt(sum(x*x for x in position)/len(position)), position_max=max(position),
                velocity_max=max(velocity), backend_position_max=max(native_position),
                backend_velocity_max=max(native_velocity), grounded_mismatches=grounded_mismatches)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--window", nargs=2, type=int, action="append", default=[],
                        metavar=("SETTLED_TICK", "LAST_TICK"))
    parser.add_argument("--impulse", nargs=3, action="append", default=[],
                        metavar=("CLIENT", "RECEIPT_TICK", "LAST_TICK"))
    args = parser.parse_args()
    if not (args.window or args.impulse):
        parser.error("provide at least one walking window or impulse receipt")
    world = json.loads((args.capture / "layout.json").read_text())
    world["platforms"] = tuple(Platform(**p) for p in world["platforms"])
    world["blocks"] = tuple(BlockVolume(**b) for b in world["blocks"])
    world = Terrain(**world)
    server = read_trace(args.capture / "server.jsonl", 1, "shutdown")
    clients = [read_trace(args.capture / name, 2, "manual") for name in ("lunar.jsonl", "oneclient.jsonl")]
    if len({rows[0]["me"] for rows in clients}) != 2:
        parser.error("expected distinct client entity IDs")
    indexed = [index_client(rows) for rows in clients]
    result = {"records": [len(rows) for rows in [*clients, server]], "trials": [
        review(*indexed, server, world, args.library, anchor, last) for anchor, last in args.window
    ]}
    if args.impulse:
        result["server_damage"] = compare_damage(server, Probes(args.library))
        result["impulses"] = []
        for label, impact, stop in args.impulse:
            if label not in ("lunar", "oneclient"):
                parser.error("impulse client must be lunar or oneclient")
            lane = int(label == "oneclient")
            ticks, peers = indexed[lane], indexed[1 - lane]
            impact, stop = int(impact), int(stop)
            ms = ticks[impact - 1][0]["ms"]
            peer = min(peers.values(), key=lambda entry: abs(entry[0]["ms"] - ms))[0]
            result["impulses"].append(dict(client=label, **review_impulse(ticks, world, args.library, impact, stop, peer)))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
