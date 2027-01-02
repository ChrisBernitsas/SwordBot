"""Fresh matched development panels for the completed multiscale overnight run."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from itertools import product
import json
from multiprocessing import get_context
from pathlib import Path

import torch

from learning import combat_stage0_review as review
from learning.combat_stage1_review import edge
from learning.bedwars_terrain_curriculum import contested_spawns
from learning.terrain_edge_comparison import EdgePressureGame, cps_fight
from physics.duel import VelocityUpdate
from physics.scheduler import Stage
from learning.sustained_resume import digest
from physics.terrain_observation import ANCHOR_WIDTH, DIRECTIONS, FAR_STEPS, NEAR_STEPS

COURSES = ("flat", "elongated", "wide-bridge", "wide-ledge", "edge")
RIVALS = ("A-low245", "B-low245", "P4", "HumanReentryLive")
CUTS = {"A-low245": 0, "B-low245": 0, "A-611": 611, "B-611": 611,
        "A-1379": 1379, "A-2147": 2147, "A-2915": 2915, "A-3683": 3683}
SEEDS = {"screen": 224_511_800, "confirm": 226_971_400, "ablate": 228_453_700}
STRIDE = 3 * (1 + len(NEAR_STEPS) + len(FAR_STEPS))


def columns(group):
    indices = []
    for anchor in (0, ANCHOR_WIDTH):
        if group == "opponent" and anchor:
            indices.extend(range(anchor, anchor + ANCHOR_WIDTH))
        if group == "medium":
            indices.extend(range(anchor + 1, anchor + 4))
        for ray in range(len(DIRECTIONS)):
            start = anchor + 4 + STRIDE * ray
            boundary = start + 3 * (1 + len(NEAR_STEPS))
            if group == "medium":
                indices.extend(range(start, boundary))
            if group == "far":
                indices.extend(range(boundary, start + STRIDE))
    return indices


def ablate(weights, group):
    state = dict(weights["actor"])
    if group in ("local", "all-support"):
        branch = "residual" if group == "local" else "multiscale"
        for key in (f"{branch}.2.weight", f"{branch}.2.bias"):
            state[key] = torch.zeros_like(state[key])
    else:
        key = "multiscale.0.weight"
        state[key] = state[key].clone()
        state[key][:, columns(group)] = 0
    return dict(weights, actor=state)


def varied_edge_spawns(world, index, seat):
    spawns, axis, sign = contested_spawns(world, index, seat)
    bounds = world.platforms[0]
    boundary = ((bounds.x_min, bounds.x_max), (bounds.z_min, bounds.z_max))[axis][sign > 0]
    coordinate = 2 * axis
    margin = (.55, 1.1, 1.8, 2.7, 3.5, 4.5)[(index * 5 + index // 6) % 6]
    offset = boundary - sign * margin - spawns[seat][coordinate]
    adjusted = tuple(tuple(value + (offset if k == coordinate else 0.)
                           for k, value in enumerate(pos)) for pos in spawns)
    return adjusted, axis, sign


class ExchangeGame(EdgePressureGame):
    """Use simulator ground truth for metrics only, never for policy inputs."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.impulses = []
        self.pre_impulse_edge_ticks = 0
        self.pre_impulse_ticks = 0
        self.inward_before_impulse = 0.
        if self.outward is not None:
            axis, self.sign = self.outward
            self.coordinate = 2 * axis
            p = self.scheduler.duel._world.platforms[0]
            self.boundary = ((p.x_min, p.x_max), (p.z_min, p.z_max))[axis][self.sign > 0]
            self.start_margin = self.margin()

    def margin(self):
        return self.sign * (self.boundary - self.pos[0][self.coordinate])

    def measure_frame(self, frame):
        if self.outward is None:
            super().measure_frame(frame)
            return
        prior = self.margin()
        super().measure_frame(frame)
        margin = self.margin()
        movement = self.scheduler.duel.clients[self.player].movement
        for event in frame.packets:
            packet = event.packet
            if (event.stage is Stage.APPLIED and packet.player == self.player
                    and isinstance(packet.payload, VelocityUpdate)):
                signed = self.sign * packet.payload.wire[self.coordinate] / 8000
                if signed > .02:
                    self.impulses.append(dict(tick=self.ticks, margin_before_step=prior,
                                              outward_velocity=signed, minimum_margin=margin))
        if not self.impulses and not self.stats["incoming_hits"]:
            self.pre_impulse_ticks += 1
            self.pre_impulse_edge_ticks += margin < 1.5
            self.inward_before_impulse += margin - prior
        for impulse in self.impulses[-16:]:
            age = self.ticks - impulse["tick"]
            if 0 < age <= 15:
                impulse["minimum_margin"] = min(impulse["minimum_margin"], margin)
                if movement.on_ground and margin > 0:
                    impulse.setdefault("land_tick", age)
            if age == 10:
                impulse["margin_at_10"] = margin

    def result(self):
        result = super().result()
        if self.outward is not None:
            result.row["edge_trace"] = dict(start_margin=self.start_margin, impulses=self.impulses,
                                            pre_hit_edge_ticks=self.pre_impulse_edge_ticks,
                                            pre_hit_ticks=self.pre_impulse_ticks,
                                            pre_hit_inward=self.inward_before_impulse)
        return result


def confirm_fight(task):
    return cps_fight(task, game_type=ExchangeGame, edge_spawns=varied_edge_spawns)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase", choices=SEEDS)
    p.add_argument("run", type=Path)
    p.add_argument("originals", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--labels", nargs="+", choices=CUTS)
    p.add_argument("--pairs", type=int, default=12)
    p.add_argument("--index-start", type=int, default=144)
    p.add_argument("--workers", type=int, default=6)
    args = p.parse_args()
    if args.pairs < 1 or args.workers < 1 or args.index_start < 0 or (args.phase != "screen" and not args.labels):
        p.error("use positive worker and pair counts, and select labels for follow-up panels")
    source, out = args.run.resolve(), args.output.resolve()
    original = args.originals.resolve()
    finished = review.read_rows(source / "progress.jsonl")[-1]
    if finished["kind"] != "finished":
        p.error("the training run has not finished")
    cfg = json.loads((source / "config.json").read_text())
    labels = list(args.labels or CUTS)
    out.mkdir()
    models = {}
    provenance = {}
    for label in dict.fromkeys((*RIVALS[:2], *labels)):
        cut = CUTS[label]
        path = ((original / "archive" / "round-00245.pt") if not cut else
                (source / "archive" / f"round-{cut:05d}.pt"))
        bundle = torch.load(path, weights_only=True, map_location="cpu")
        if bundle["iteration"] != (cut or 245):
            raise ValueError(f"unexpected iteration in {path}")
        weights = bundle["lineages"]["AB".index(label[0])]
        weights = {k: weights[k] for k in ("actor", "schema", "terrain", "ticks")}
        model = out / f"{label}.pt"
        torch.save(weights, model)
        models[label] = str(model)
        provenance[label] = dict(source=str(path), sha256=digest(path), export_sha256=digest(model),
                                 ticks=weights["ticks"])
        if args.phase == "ablate" and label in labels:
            for group in ("local", "medium", "far", "opponent", "all-support"):
                variant = f"{label}-no-{group}"
                model = out / f"{variant}.pt"
                torch.save(ablate(weights, group), model)
                models[variant] = str(model)
    seed = SEEDS[args.phase]
    if args.phase == "ablate":
        labels = [name for name in models if any(name == label or name.startswith(f"{label}-no-")
                                                for label in labels)]
    caps = (6, 12, 30) if args.phase != "ablate" else (12,)
    tasks = [(label, rival, course, (cap, cap), args.index_start + i, min(6, args.pairs - i), seed)
             for label, rival, course, cap, i in product(labels, RIVALS, COURSES, caps, range(0, args.pairs, 6))
             if label != rival and (args.phase != "ablate" or rival in ("P4", "HumanReentryLive"))]
    (out / "plan.json").write_text(json.dumps(dict(seed=seed, index_start=args.index_start, phase=args.phase, labels=labels,
        rivals=RIVALS, courses=COURSES, caps=caps, pairs=args.pairs, mode="sampled",
        duel_tasks=len(tasks), provenance=provenance), indent=2) + "\n")
    expected = sum(2 * task[-2] for task in tasks)
    with ProcessPoolExecutor(args.workers, mp_context=get_context("spawn"), initializer=review.initialize,
                             initargs=(models, cfg["artifact_root"], cfg["combat_profiles"]["vanilla"])) as pool:
        jobs = ((confirm_fight if args.phase == "confirm" else cps_fight, tasks, "duels"),)
        if args.phase == "ablate":
            probes = list(product((*labels, "idle", "inward"), range(144, 216), (0, 1),
                                  (seed + 1000,), (True,), (False, True)))
            jobs += ((edge, probes, "edge"),)
        for callback, work, name in jobs:
            count = 0
            with (out / f"{name}.jsonl").open("x", buffering=1) as stream:
                for result in pool.map(callback, work, chunksize=4 if name == "edge" else 1):
                    for row in result if name == "duels" else (result,):
                        print(json.dumps(row), file=stream)
                        count += 1
            if count != (expected if name == "duels" else len(work)):
                raise RuntimeError(f"incomplete {name} panel")
            print(f"{name}: {count} rows", flush=True)


if __name__ == "__main__":
    main()
