"""Frozen v3/v4 engagement benchmark, with new observation-only sparring opponents."""

import argparse
from collections import Counter
import hashlib
import json
from math import hypot
from pathlib import Path
import shutil
from statistics import mean, median
import subprocess

from learning.curriculum_env import Match, bearing, controls, opponent_for
from learning.engagement_opponents import OpeningOpponent, RetreatOpponent
from learning.pilot_env import scenario
from physics.duel import TargetingYaw
from physics.fixed_rule import FixedRuleOpponent, has_pick
from physics.knockback import decode_velocity_packet

HASHES = {
    "v3": "09f28f49101925eb727addad15b3ef32d081036d9f52c27199d93cf011632d7a",
    "v4": "bfd24fc964cb158e1637cb8e25014c4432bbfeb2c72c7e56615ccbb6bbe739c2",
}
DISTANCES = {"close": ((2.6, 6.), 12), "approach": ((7., 10.), 24), "long": ((12., 16.), 12)}
MOTION = {
    "still": ((0., 0.), (0., 0.)),
    "both_in": ((.16, 0.), (.16, 0.)),
    "offset_exit": ((0., .12), (-.16, 0.)),
    "learner_in": ((.16, 0.), (0., 0.)),
}
YAW = (15, 60, 110)
STYLES = ("Retreat", "OpeningCrit", "Grounded")
RETENTION = ("Max", "Fixed", "Counterstep")
SEED_BASE = {"dev": 141_000_000, "heldout": 142_000_000}


def jobs(split):
    """Pair opponent styles and learner seats on the same scenarios."""
    base = SEED_BASE[split]
    for band_index, (band, (distance, pairs)) in enumerate(DISTANCES.items()):
        for i in range(pairs if split == "heldout" else 4):
            motion = tuple(MOTION)[i % len(MOTION)]
            yaw = YAW[(i // len(MOTION)) % len(YAW)]
            max_rtt = 75 if (i + i // len(MOTION)) % 2 == 0 else 150
            for side in (0, 1):
                for style in STYLES:
                    yield base + band_index * 1000 + i, side, style, band, distance, yaw, motion, max_rtt
    for i in range(16 if split == "heldout" else 4):
        for side in (0, 1):
            for style in RETENTION:
                yield base + 5000 + i, side, style, "retention", (2.6, 6.), 40, "still", 75


def frozen_weights(version, weights):
    frozen = weights / f"{version}.pt"
    original = Path("out") / f"harder-{version}/best.pt"
    chosen = frozen if frozen.exists() else original
    if hashlib.sha256(chosen.read_bytes()).hexdigest() != HASHES[version]:
        raise ValueError(f"{chosen} differs from the frozen {version} baseline")
    if not frozen.exists():
        shutil.copyfile(original, frozen)
    return frozen


def rival_for(style, seed):
    if style == "HumanReentry":
        from learning.human_reentry import HumanReentry

        return HumanReentry(seed)
    if style == "Retreat":
        return RetreatOpponent(seed)
    if style in ("CatchableRetreat", "HeldoutRetreat"):
        from random import Random

        timing = Random(seed ^ 0x1386)
        low, high = (10, 16) if style == "CatchableRetreat" else (6, 9)
        return RetreatOpponent(seed, walk_ticks=timing.randint(low, high))
    if style in ("OpeningCrit", "Grounded"):
        return OpeningOpponent(seed, jump=style == "OpeningCrit")
    if style == "Fixed":
        return FixedRuleOpponent(seed=seed)
    return opponent_for(style, seed)


def gap_projection(previous, current):
    """Horizontal gap and each side's contribution along the previous line of centers."""
    (ax, _, az), (bx, _, bz) = previous
    (cx, _, cz), (dx, _, dz) = current
    gap = hypot(dx - cx, dz - cz)
    x, z = bx - ax, bz - az
    inv = 1 / hypot(x, z) if x or z else 0.
    return gap, ((cx - ax) * x + (cz - az) * z) * inv, ((bx - dx) * x + (bz - dz) * z) * inv


class Trial(Match):
    def __init__(self, job, *, measured=True):
        seed, slot, style, band, distance, yaw, motion, max_rtt = job
        scheduler, seeds, rtt = scenario(seed, bool(slot), max_rtt, TargetingYaw.BODY,
                                         half_separation=tuple(d / 2 for d in distance),
                                         yaw_offset=yaw, approach_motion=MOTION[motion])
        self.opponent = rival_for(style, seeds[1])
        super().__init__(scheduler, slot, getattr(self.opponent, "act", self.opponent), seed)
        self.measured = measured
        self.spec = dict(style=style, band=band, yaw_envelope=yaw, momentum=motion,
                         rtt_cap=max_rtt, rtt=rtt)
        if not measured:
            return
        self.pos = tuple(scheduler.duel.server[i].feet for i in (slot, 1 - slot))
        self.spec["starting_gap"] = gap_projection(self.pos, self.pos)[0]
        self.metrics = Counter()
        self.aim_run = 0
        self.aim_ticks = 0
        self.reentry_aim = []
        self.pursuit_run = 0
        self.pursuit_start = None
        self.reentry_start = None
        self.reentry_delays = []
        self.window = None
        self.phase = None
        self.first_hit = self.first_rival_hit = None
        self.engagement_hits = []
        self.opening_hits = []

    def sample(self, obs, choices):
        _, dy, _, gap, yaw_error, pitch_error = bearing(obs)
        action = controls(obs, choices)
        yaw_error = (yaw_error - (action.yaw - obs.own.yaw) + 180) % 360 - 180
        pitch_error -= action.pitch - obs.own.pitch
        aligned = abs(yaw_error) <= 15 and abs(pitch_error) <= 8
        self.aim_run = self.aim_run + 1 if aligned else 0
        self.aim_ticks += 1
        if self.aim_run == 3:
            if "first_aim" not in self.metrics:
                self.metrics["first_aim"] = self.aim_ticks
            if self.reentry_start is not None and not self.reentry_aim[-1]:
                self.reentry_aim[-1] = self.aim_ticks - self.reentry_aim_start
        far = gap >= 6
        level = abs(dy) < .2
        tap = action.attack_presses
        self.metrics.update(far=far, far_taps=far and tap, far_forward=far and action.movement.forward,
                            far_level=far and level, far_up=far and level and action.pitch <= -15,
                            out_of_range=tap and gap > 3.6, no_pick=tap and not has_pick(obs, action.yaw, action.pitch),
                            near=gap <= 3.4, left=choices[3] == 2, right=choices[3] == 1,
                            jump=action.movement.jump)

    def finish_tick(self, frame, shaping):
        super().finish_tick(frame, shaping)
        if not self.measured:
            return
        current = tuple(self.scheduler.duel.server[i].feet for i in (self.player, 1 - self.player))
        gap, us, them = gap_projection(self.pos, current)
        old_gap = gap_projection(self.pos, self.pos)[0]
        self.pos = current
        phase = getattr(self.opponent, "phase", None)
        if phase == "retreat" and old_gap >= 4 and them < -.05:
            self.metrics.update(flee_ticks=1, learner_inward=us > .05, gap_closed=old_gap - gap > .02)
            if self.pursuit_run == 0:
                self.pursuit_start = old_gap
            self.pursuit_run += 1
            if self.pursuit_run == 5:
                self.metrics.update(flee_windows=1, closed_windows=self.pursuit_start - gap >= .15)
                self.pursuit_run = 0
        else:
            self.pursuit_run = 0

        if phase == "reentry" and self.phase != "reentry":
            self.reentry_start = self.ticks
            self.reentry_aim_start = self.aim_ticks
            self.reentry_aim.append(None)
            self.aim_run = 0
        if self.reentry_start is not None and gap <= 3.4 and phase != "retreat":
            self.reentry_delays.append(self.ticks - self.reentry_start)
            self.reentry_start = None
            self.window = self.ticks
        elif phase == "retreat":
            self.reentry_start = None
        self.phase = phase

        for event in frame.server.attacks:
            if not event.damage.accepted:
                continue
            own = event.intent.attacker == self.player
            hit = dict(tick=self.ticks, learner=own, damage=event.damage.applied_damage,
                       critical=event.damage.critical_eligible,
                       wire=decode_velocity_packet(event.velocity.wire) if event.velocity is not None else None)
            if self.first_hit is None:
                self.first_hit = hit
            if not own and self.first_rival_hit is None:
                self.first_rival_hit = hit
            if self.ticks < self.first_hit["tick"] + 10:
                self.opening_hits.append(hit)
            if self.window is not None and self.window <= self.ticks < self.window + 10:
                self.engagement_hits.append(hit)

    def result(self):
        result = dict(**super().result(), **self.spec)
        if not self.measured:
            return result
        return dict(**result, metrics=self.metrics, first_hit=self.first_hit, first_rival_hit=self.first_rival_hit,
                    reentry_delays=self.reentry_delays, reentry_aim=self.reentry_aim, reentry_hits=self.engagement_hits,
                    opening_hits=self.opening_hits)


def aggregate(rows):
    stats = sum((Counter(r["metrics"]) for r in rows), Counter())
    stats.pop("first_aim", None)
    opening = [r["first_hit"] for r in rows if r["first_hit"]]
    rival_opening = [r["first_rival_hit"] for r in rows if r["first_rival_hit"]]
    aim = [r["metrics"]["first_aim"] for r in rows if "first_aim" in r["metrics"]]
    reentry = [hit for r in rows for hit in r["reentry_hits"]]
    delays = [x for r in rows for x in r["reentry_delays"]]
    aim_returns = [x for r in rows for x in r["reentry_aim"]]
    wire = {}
    for own, label in ((True, "dealt"), (False, "received")):
        events = [hit for hit in reentry if hit["learner"] == own]
        packets = [hit["wire"] for hit in events if hit["wire"] is not None]
        wire[label] = dict(damage=sum(h["damage"] for h in events), hits=len(events), packets=len(packets),
                           horizontal=median(hypot(v[0], v[2]) for v in packets) if packets else None,
                           vertical=median(v[1] for v in packets) if packets else None)
    return dict(n=len(rows), wins=sum(r["win"] for r in rows), timeouts=sum(r["timeout"] for r in rows),
                dealt=mean(r["dealt"] for r in rows), received=mean(r["received"] for r in rows),
                taps=sum(r["taps"] for r in rows), attacks=sum(r["requests"] for r in rows),
                hits=sum(r["hits"] for r in rows), first_aim=median(aim) if aim else None,
                aim_recovered=len(aim), first_learner=sum(h["learner"] for h in opening),
                first_opponent_crit=sum(not h["learner"] and h["critical"] for h in opening),
                rival_first_hit_crit=sum(h["critical"] for h in rival_opening),
                reentries=len(delays), median_reentry=median(delays) if delays else None,
                reentry_aim_recovered=sum(x is not None for x in aim_returns),
                reentry_aim_attempts=len(aim_returns), reentry=wire, **stats)


def run(output, split):
    import torch
    from learning.action_study import FeedForward, StudyCollector
    from learning.curriculum_env import HEADS

    class EvaluationCollector(StudyCollector):
        make_match = staticmethod(Trial)

        def execute(self, match, observation, picked):
            action = super().execute(match, observation, picked)
            match.sample(observation, action)
            return action

    weights = Path("out/engagement-baselines")
    weights.mkdir(exist_ok=True)
    paths = {version: frozen_weights(version, weights) for version in HASHES}
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    torch.manual_seed(0)
    output.mkdir()
    manifest = dict(commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                    torch=torch.__version__, split=split, sha256=HASHES, seed_base=SEED_BASE[split],
                    distances=DISTANCES, momentum=MOTION, yaw_envelopes=YAW, styles=(*STYLES, *RETENTION))
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    for version, path in paths.items():
        checkpoint = torch.load(path, weights_only=True, map_location="cpu")
        model = FeedForward(HEADS, temperatures=checkpoint["temperatures"])
        model.load_state_dict(checkpoint["policy"])
        model.eval()
        for mode in ("greedy", "sampled"):
            arm = f"{version}-{mode}"
            collector = EvaluationCollector(model, torch.Generator().manual_seed(SEED_BASE[split] + 71),
                                             lambda: None, False, sampled=mode == "sampled")
            rows = [trial.result() for trial in collector.collect(jobs(split))]
            with (output / f"{arm}.jsonl").open("w") as file:
                for row in sorted(rows, key=lambda r: (r["seed"], r["style"], r["side"])):
                    file.write(json.dumps(row) + "\n")
            cells = {}
            for style in (*STYLES, *RETENTION):
                for band in (*DISTANCES, "retention"):
                    cell = [r for r in rows if r["style"] == style and r["band"] == band]
                    if cell:
                        cells[f"{style}/{band}"] = aggregate(cell)
            (output / f"{arm}-summary.json").write_text(json.dumps(cells, indent=2) + "\n")
            print(f"{arm}: {len(rows)} complete", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--split", choices=tuple(SEED_BASE), default="heldout")
    args = parser.parse_args()
    if not args.output.resolve().is_relative_to(Path("out").resolve()) or args.output.exists():
        parser.error("choose a fresh directory under out/")
    run(args.output, args.split)


if __name__ == "__main__":
    main()
