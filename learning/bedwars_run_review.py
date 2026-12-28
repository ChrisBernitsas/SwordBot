"""Read-only Bedwars run export and bounded behavioral replay."""

import argparse
from collections import Counter
from copy import copy
import csv
from dataclasses import replace
import gzip
import hashlib
import json
from math import hypot
from pathlib import Path
from random import Random

import torch

from learning.action_study import FeedForward, SIZE
from learning.bedwars_rollout import DuelMatch, ExpandedCollector, ReferenceCollector
from learning.bedwars_space import ACTION_NAMES, History
from learning.bedwars_train import FINAL, FEATURES, SIZES, WEIGHTS, evaluation_jobs, frozen_weights, progress_score
from learning.curriculum_env import HEADS, bearing
from physics.damage import HitKind, Weapon, mitigate_melee_damage
from physics.duel import AttackIntent
from physics.equipment import BEDWARS_ARMOR
from physics.scheduler import ArmSwing, SprintAction, SwordUse


def write_csv(path, rows):
    with path.open("x", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def export_curves(run, output):
    updates, selections, points = [], {}, []
    for line in (run / "progress.jsonl").open():
        event = json.loads(line)
        match event["event"]:
            case "update":
                row = {k: v for k, v in event.items() if not isinstance(v, (dict, list))}
                for group in ("ppo", "rollout_profile"):
                    row.update({f"{group}_{k}": v for k, v in event[group].items()})
                row.update({f"{name}_{i}": v for name in ACTION_NAMES
                            for i, v in enumerate(event["actions"][name])})
                updates.append(row)
            case "selection":
                selections[event["update"]] = event
            case "evaluation":
                points.append(event)
    write_csv(output / "updates.csv", updates)
    selected = json.loads((run / "result.json").read_text())["selected_update"]
    for row in points:
        label = row["label"]
        update = (selected if label == "final-selected" else
                  int(label.split("-")[1]) if label.startswith("checkpoint-") else 0)
        row.update(evaluated_update=update, evaluated_ticks=updates[update - 1]["ticks"] if update else 0)
    write_csv(output / "evaluation.csv", points)
    rows = []
    for path in [run / "dev-v3.json", *sorted(run.glob("checkpoint-*.json"))]:
        source = json.loads(path.read_text())
        update = int(path.stem.split("-")[1]) if path.stem.startswith("checkpoint-") else 0
        rows.append(dict(checkpoint=path.stem, update=update, ticks=updates[update-1]["ticks"] if update else 0,
                         score=progress_score(source), selected=selections.get(update, {}).get("selected"),
                         stale=selections.get(update, {}).get("stale")))
    write_csv(output / "development.csv", rows)


def inventory(run, output):
    with (output / "run-sha256.txt").open("x") as stream:
        for path in sorted(run.iterdir()):
            if path.is_file():
                with path.open("rb") as source:
                    digest = hashlib.file_digest(source, "sha256").hexdigest()
                print(f"{digest}  {path.name}", file=stream)


class TracedMatch(DuelMatch):
    def __init__(self, job):
        super().__init__(job)
        self.inputs, self.attacks, self.probes = [], [], []
        duel = self.scheduler.duel
        initial = [duel.server[p] for p in (self.player, 1 - self.player)]
        self.kit = [(x.weapon.value, x.damage.armor_points) for x in initial]
        self.initial_gap = hypot(initial[1].feet[0] - initial[0].feet[0], initial[1].feet[2] - initial[0].feet[2])
        rival = getattr(self.rival, "__self__", None)
        generate = self.scheduler._generate_client
        attack = duel._resolve_attack

        def trace_input(player, action, now):
            if player != self.player:
                return generate(player, action, now)
            obs = self.scheduler.observe(player)
            before = obs.own
            _, _, _, gap, yaw_error, pitch_error = bearing(obs)
            first = len(self.scheduler._events)
            generate(player, action, now)
            after = duel.clients[player]
            events = self.scheduler._events[first:]
            payloads = [e.packet.payload for e in events]
            move = action.movement
            dt = self.ticks + 1
            right = action.right_click
            self.inputs.append(dict(t=dt, ms=now / 1e6, gap=gap, yaw=yaw_error, pitch=pitch_error,
                rival_phase=getattr(rival, "phase", None),
                forward=int(move.forward) - int(move.back), strafe=int(move.right) - int(move.left),
                jump=move.jump, jump_ready=before.movement.on_ground and before.movement.jump_ticks <= 1,
                takeoff=after.movement.jump_ticks == 10 and before.movement.on_ground,
                sprint_key=move.sprint, sprint_before=before.movement.sprinting, sprint_after=after.movement.sprinting,
                sprint_wire=[p.active for p in payloads if isinstance(p, SprintAction)], sneak=move.sneak,
                right=None if right is None else [right.presses, right.held],
                use_before=before.blocking, use_after=after.blocking,
                use_wire=[p.active for p in payloads if isinstance(p, SwordUse)],
                hurt=before.hurt_time, tap=action.attack_presses,
                swing=any(isinstance(p, ArmSwing) for p in payloads),
                request=any(isinstance(p, AttackIntent) for p in payloads),
                own_health=before.health, own=before.movement.position, other=obs.opponent.feet))

        def trace_attack(intent):
            target = duel.server[intent.target]
            source = duel.server[intent.attacker]
            event = attack(intent)
            result = event.damage
            unblocked = None
            if result.accepted and target.damage.blocking:
                raw = result.incoming_damage
                if result.kind is HitKind.ADDITIONAL:
                    raw -= target.damage.last_damage
                unblocked = min(target.damage.health, mitigate_melee_damage(
                    raw, blocking=False, armor_points=target.damage.armor_points))
            loss = target.damage.health - result.target.health
            gap = hypot(source.feet[0] - target.feet[0], source.feet[2] - target.feet[2])
            self.attacks.append(dict(t=self.ticks + 1, own=intent.attacker == self.player,
                admitted=event.admitted, accepted=result.accepted, critical=result.critical_eligible,
                bonus=result.sprint_bonus, blocking=target.damage.blocking, kind=result.kind.value,
                loss=loss, prevented=None if unblocked is None else unblocked - loss,
                gap=gap, velocity=None if event.velocity is None else event.velocity.wire))
            return event

        self.scheduler._generate_client = trace_input
        duel._resolve_attack = trace_attack


def collector_for(expanded):
    base = ExpandedCollector if expanded else ReferenceCollector

    class Replay(base):
        def __init__(self, policy, sampled, suppress, probes, mask_armor=False):
            super().__init__(policy, None, lambda: None, False, sampled=sampled)
            self.suppress = suppress
            self.probe_context = probes
            self.mask_armor = mask_armor

        def make_match(self, job):
            match = TracedMatch(job)
            if expanded:
                match.features = History()
                match.actions = [Counter() for _ in SIZES]
            match.eval_random = Random(match.sample_seed + 537)
            match.eval_extra = Random(match.sample_seed + 1213)
            return match

        def decide(self, heads, observations, hidden, updated, active):
            if not self.sampled:
                return super().decide(heads, observations, hidden, updated, active)
            probabilities = [h.softmax(-1).cumsum(-1) for h in heads]
            uniforms = torch.tensor([[m.eval_random.random() for m, _ in active] for _ in HEADS])
            if expanded:
                uniforms = torch.cat((uniforms, torch.tensor([[m.eval_extra.random() for m, _ in active]
                                                              for _ in heads[len(HEADS):]])))
            picks = torch.stack([torch.searchsorted(p.contiguous(), u[:, None].contiguous()).flatten()
                                 .clamp_max(p.shape[1] - 1) for p, u in zip(probabilities, uniforms)], dim=1)
            return picks.tolist(), [0.] * len(active), [None] * len(active)

        def execute(self, match, observation, picked):
            if self.suppress is not None:
                picked[self.suppress] = 0
            return super().execute(match, observation, picked)

        def encode(self, match, obs):
            if self.mask_armor:
                armor = BEDWARS_ARMOR[-1]
                obs = replace(obs, own=replace(obs.own, armor=armor), opponent=replace(obs.opponent, armor=armor))
            if not self.probe_context or len(match.inputs) % 10:
                return super().encode(match, obs)
            original = match.features

            def encode_alternative(observation):
                encoder = copy(original)
                encoder.base = copy(original.base)
                return encoder.encode(observation)

            alternatives = (
                (replace(obs, own=replace(obs.own, health=6)), replace(obs, own=replace(obs.own, health=18))),
                (replace(obs, own=replace(obs.own, armor=BEDWARS_ARMOR[0], weapon=Weapon.WOOD_SWORD)),
                 replace(obs, own=replace(obs.own, armor=BEDWARS_ARMOR[-1], weapon=Weapon.DIAMOND_SWORD))),
                (replace(obs, opponent=replace(obs.opponent, armor=BEDWARS_ARMOR[0], weapon=Weapon.WOOD_SWORD)),
                 replace(obs, opponent=replace(obs.opponent, armor=BEDWARS_ARMOR[-1], weapon=Weapon.DIAMOND_SWORD))),
            )
            if match.band == "approach":
                match.probes.extend(tuple(map(encode_alternative, pair)) for pair in alternatives)
            return super().encode(match, obs)

    return Replay


@torch.no_grad()
def summarize_probes(model, matches):
    probes = [pair for match in matches for pair in match.probes]
    logits, _, _ = model(torch.tensor(probes), None)
    grouped = [(part.softmax(-1)[:, 0] - part.softmax(-1)[:, 1]).abs().sum(-1) / 2
               for part in logits.split(SIZES, dim=-1)]
    return {kind: {name: metric[i::3].mean().item() for name, metric in zip(ACTION_NAMES, grouped)}
            for i, kind in enumerate(("own_health", "own_kit", "opponent_kit"))}


def load_policy(path, expanded):
    checkpoint = torch.load(path, weights_only=True, map_location="cpu")
    heads = SIZES if expanded else HEADS
    model = FeedForward(heads, temperatures=checkpoint["temperatures"], input_features=FEATURES if expanded else SIZE)
    model.load_state_dict(checkpoint["policy"])
    return model.eval()


def replay(run, output):
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    saved = {name: {(r["mode"], r["seed"], r["side"], r["style"]): r
                    for r in json.loads((run / f"final-{name}.json").read_text())} for name in ("v3", "selected")}
    jobs = representative_jobs()
    v3 = frozen_weights("v3", WEIGHTS)
    cases = [("v3", v3, None), ("initial", run / "initial.pt", None),
             ("selected", run / "selected.pt", None), ("latest", run / "latest.pt", None),
             ("no-sneak", run / "selected.pt", 7), ("no-block", run / "selected.pt", 8)]
    probe_results, alignment = {}, Counter()
    with gzip.open(output / "fight-replays.jsonl.gz", "xt") as stream:
        for name, checkpoint, suppress in cases:
            expanded = name != "v3"
            model = load_policy(checkpoint, expanded)
            for mode in ("greedy", "sampled"):
                if (suppress is not None or name == "initial") and mode == "greedy":
                    continue
                print(f"Replaying {name}/{mode}, {len(jobs)} fights", flush=True)
                collector = collector_for(expanded)(model, mode == "sampled", suppress,
                                                  name == "selected" and mode == "sampled")
                matches = collector.collect(jobs)
                if name == "selected" and mode == "sampled":
                    probe_results = summarize_probes(model, matches)
                for match in matches:
                    row = dict(**match.result(), policy=name, mode=mode, kit=match.kit, initial_gap=match.initial_gap)
                    if name in saved:
                        ref = saved[name][mode, row["seed"], row["side"], row["style"]]
                        alignment[f"{name}/{mode}/checked"] += 1
                        alignment[f"{name}/{mode}/exact"] += all(row[k] == ref[k]
                            for k in ("ticks", "dealt", "received", "win", "timeout", "taps", "requests", "hits"))
                    row.update(inputs=match.inputs, attacks=match.attacks)
                    stream.write(json.dumps(row, separators=(",", ":")) + "\n")
    (output / "replay-checks.json").write_text(json.dumps(dict(alignment=alignment, probes=probe_results), indent=2) + "\n")
    replay_without_diamond_observation(run, output)
    replay_retreat_phases(run, output)


def representative_jobs():
    indices = (1, 10, 19, 28, 37, 46, 55, 63)
    return [job for job in evaluation_jobs(True) if (job[0] - FINAL) % 1000 in indices]


def replay_without_diamond_observation(run, output):
    """Alter armor features only, while retaining the actual full-diamond damage rules."""
    model = load_policy(run / "latest.pt", True)
    jobs = [job for job in representative_jobs() if job[3] == "rehearsal"]
    with (output / "late-armor-probe.json").open("x") as stream:
        rows = []
        for sampled in (False, True):
            collector = collector_for(True)(model, sampled, None, False, mask_armor=True)
            for match in collector.collect(jobs):
                rows.append(dict(**match.result(), mode="sampled" if sampled else "greedy",
                                 inputs=len(match.inputs), block_ticks=sum(x["use_before"] for x in match.inputs),
                                 forward_ticks=sum(x["forward"] == 1 for x in match.inputs)))
        json.dump(rows, stream, indent=2)


def replay_retreat_phases(run, output):
    jobs = [job for job in representative_jobs() if job[2] == "HeldoutRetreat"]
    rows = []
    for name, path in (("v3", frozen_weights("v3", WEIGHTS)), ("selected", run / "selected.pt")):
        expanded = name == "selected"
        model = load_policy(path, expanded)
        for sampled in (False, True):
            collector = collector_for(expanded)(model, sampled, None, False)
            for match in collector.collect(jobs):
                windows = []
                pursuing = []
                for prev, new in zip(match.inputs, match.inputs[1:]):
                    if prev["rival_phase"] != "retreat" or new["rival_phase"] != "retreat" or prev["gap"] < 4:
                        pursuing.clear()
                        continue
                    dx, dz = prev["other"][0] - prev["own"][0], prev["other"][2] - prev["own"][2]
                    away = ((new["other"][0] - prev["other"][0]) * dx +
                            (new["other"][2] - prev["other"][2]) * dz) / prev["gap"]
                    if away <= .025:
                        pursuing.clear()
                        continue
                    pursuing.append(prev["gap"] - new["gap"])
                    if len(pursuing) == 5:
                        windows.append(sum(pursuing))
                        pursuing.clear()
                rows.append(dict(**match.result(), policy=name, mode="sampled" if sampled else "greedy",
                                 away_windows=len(windows), gaps_closed=sum(delta >= .15 for delta in windows),
                                 window_net_gap=windows))
    with (output / "retreat-phases.json").open("x") as stream:
        json.dump(rows, stream, indent=2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("output", type=Path, help="new directory outside the run directory")
    args = parser.parse_args()
    if args.output.resolve().is_relative_to(args.run.resolve()):
        parser.error("keep review artifacts outside the original run")
    args.output.mkdir()
    inventory(args.run, args.output)
    export_curves(args.run, args.output)
    replay(args.run, args.output)


if __name__ == "__main__":
    main()
