"""Independent arena assignments and a bounded cache for resident league inference."""

from collections import OrderedDict
from dataclasses import replace
from random import Random

import torch

from learning.native_pool import ArenaAssignment
from learning.nextgen_rollout import Game
from learning.sustained_v2 import scenario_job, training_job
from physics.combat_rules import VANILLA


def cap_range(arm, fraction):
    if arm == "fixed":
        return 30, 30
    if arm == "random":
        return 4, 30
    if arm == "curriculum":
        # Identical lower bound. Expand to 30 over the first 60% of the tick budget.
        return 4, 10 + int(20 * min(1., max(0., fraction) / .60))
    raise ValueError(f"unknown cadence arm {arm}")


class ActiveArchive:
    """Rotate without replacement; in-flight bouts keep their assigned module."""

    def __init__(self, files, spec, seed, size=4, capacity=12):
        if not 0 < size <= capacity:
            raise ValueError("archive cache must fit an entire rotation")
        self.files, self.spec, self.size, self.capacity = files, spec, size, capacity
        self.rng = Random(seed)
        self.active = ()
        self.unseen = []
        self.cache = OrderedDict()
        self.loads = 0

    def rotate(self):
        chosen = []
        target = min(self.size, len(self.files))
        while len(chosen) < target:
            if not self.unseen:
                self.unseen = sorted(self.files)
                self.rng.shuffle(self.unseen)
            # At a cycle boundary, keep duplicates eligible for the next rotation.
            for i, label in enumerate(self.unseen):
                if label not in chosen:
                    chosen.append(self.unseen.pop(i))
                    break
            else:
                self.rng.shuffle(self.unseen)
                blocked = set(self.unseen)
                self.unseen.extend(label for label in sorted(self.files) if label not in blocked)
        self.active = tuple(chosen)
        return self.active

    def model(self, label):
        if label in self.cache:
            self.cache.move_to_end(label)
        else:
            # A cached actor carries no per-duel state. Legacy/recurrent snapshots
            # use the fixed reference path with their own isolated decision state.
            path = self.files[label]
            with path.open("rb") as source:
                saved = torch.load(source, map_location="cpu", weights_only=True)
            if "terrain" in saved:
                self.cache[label] = hydrate_weights(saved,self.spec).requires_grad_(False)
            else:
                with torch.random.fork_rng(devices=[]):
                    self.cache[label] = hydrate_actor_state(saved, self.spec).requires_grad_(False)
            self.loads += 1
            if len(self.cache) > self.capacity:
                self.cache.popitem(last=False)
        return self.cache[label]


def mixed_league_job(seed, seat, active, *, p4_weight=1, rehearsal=10):
    rng = Random(seed ^ 0xC21626)
    group = rng.choices(("current","archive","specialist","script","rehearsal"),(65-rehearsal,20,5,10,rehearsal))[0]
    if group == "current":
        rival = rng.choice(("self","peer"))
    elif group == "archive":
        rival = rng.choice(active) if active and rng.random() < .75 else rng.choice(
            ("B-73907","FrozenV3","FrozenV4","FrozenApproach"))
    elif group == "specialist":
        rival = rng.choice(("ReentryCycle","ReentryCycleEarly","ReentryPressure","ReentrySelective"))
    elif group == "rehearsal":
        rival = rng.choice(("Max","Fixed","peer"))
    else:
        rivals = ("Easy","Medium","Hard","Max","Fixed","P4","FourRule","HumanReentryLive")
        rival = rng.choice(rivals if p4_weight == 1 else (*rivals, *("P4",)*(p4_weight-1)))
    job = scenario_job(seed,seat,rival,rng=Random(seed))
    return replace(job, stratum=group, band="close" if group=="rehearsal" else job.band)


CPS_BANDS = ((1, 3, 5), (4, 7, 20), (8, 11, 25), (12, 19, 30), (20, 29, 15), (30, 30, 5))


def weighted_cap(rng, profile="legacy"):
    if profile == "wide":
        low, high, _ = rng.choices(CPS_BANDS, [weight for _, _, weight in CPS_BANDS])[0]
        return rng.randint(low, high)
    if profile != "legacy":
        raise ValueError(f"unknown mixed CPS profile {profile}")
    group = rng.choices((30, 12, 4), (50, 30, 20))[0]
    return 30 if group == 30 else rng.randint(group, 29 if group == 12 else 11)


class PoolLeague:
    def __init__(self, actor, frozen, archive, *, width, seed, stage=3, peer=None, arm="fixed", world_for=None, shard=0, shards=1, mixed=False, combat_rules=VANILLA, configure=None, cps_profile=None):
        self.actor, self.frozen, self.archive = actor, frozen, archive
        self.width, self.seed, self.stage, self.peer, self.arm = width, seed, stage, peer, arm
        if not 0 <= shard < shards:
            raise ValueError("invalid arena shard index")
        self.world_for, self.shard, self.shards = world_for, shard, shards
        self.fraction = 0.
        self.cps_profile = cps_profile
        self.mixed, self.combat_rules, self.configure = mixed, combat_rules, configure

    def __call__(self, slot, number):
        seat_slot = slot * self.shards + self.shard
        ordinal = number * self.width * self.shards + seat_slot
        # This stream never consumes action, packet, curriculum or process RNG.
        seed = (1 << 61) + Random((self.seed << 64) + ordinal).getrandbits(52)
        seat = (seat_slot + number) % 2
        if self.mixed:
            job = mixed_league_job(seed,seat,self.archive.active,
                                   p4_weight=getattr(self.configure,"p4_script_weight",1),
                                   rehearsal=getattr(self.configure,"rehearsal",10))
        else:
            job = training_job(seed,seat,self.stage,"peer" if self.peer is not None else None,self.archive.active)
        if job.rival == "self":
            rival = self.actor
        elif job.rival == "peer":
            rival = self.peer
        elif job.rival in self.archive.files:
            rival = self.archive.model(job.rival)
        else:
            rival = None
        # Settle the condition at reset. Use separate streams for both player
        # roles so capped actions never change scenario or opponent selection.
        low, high = cap_range(self.arm, self.fraction)
        caps = [30, 30]
        caps[job.side] = Random(seed ^ 0x61C94D2C).randint(low, high)
        if self.mixed:
            caps = [weighted_cap(Random(seed ^ salt), self.cps_profile or "legacy") for salt in (0x61C94D2C,0x857225AB)]
        elif job.rival == "self":
            caps[1-job.side] = Random(seed ^ 0x857225AB).randint(low, high)
        settings = {}
        if self.world_for is not None:
            terrain, spawns = self.world_for(job)
            settings = dict(terrain=terrain, terrain_spawns=spawns)
        if self.configure is not None:
            job, options = self.configure(job)
            settings.update(options)
        guard_scripts = settings.pop("guard_scripts",True)
        game = Game(job,self.actor,self.frozen,other=rival,training=True,measure=False,combat_rules=self.combat_rules,**settings)
        if self.cps_profile is not None:
            game.record_caps = True
        if hasattr(self.configure,"course"):
            game.terrain_course = self.configure.course(job)
        terrain = settings.get("terrain")
        if guard_scripts and terrain is not None and game.rival is not None and game.historical is None:
            from learning.terrain_arena import guard_edges

            game.rival = guard_edges(terrain,game.rival)
        return ArenaAssignment(game, tuple(caps), cap_reference=self.cps_profile is not None)


def load_actor(path, prototype):
    state = torch.load(path, map_location="cpu", weights_only=True)
    actor = hydrate_weights(state, prototype)
    return state, actor


def hydrate_weights(state, prototype):
    from learning.combat_space import CombatSpec

    spec = CombatSpec.from_manifest(state["schema"])
    if prototype is not None and spec != prototype:
        raise ValueError("checkpoint and learner combat schemas differ")
    with torch.random.fork_rng(devices=[]):
        return hydrate_actor_state(state["actor"], spec, state.get("terrain"))


def hydrate_actor_state(weights, spec, terrain=None):
    from learning.nextgen_rollout import Actor

    actor = Actor("D", None, spec=spec, allow_multi_tap=True)
    if terrain is not None:
        from learning.terrain_actor import TerrainActor

        from physics.terrain_observation import MULTISCALE_SCHEMA

        actor = TerrainActor(actor, terrain["radius"], multiscale=terrain["schema"] == MULTISCALE_SCHEMA)
        if actor.terrain_manifest() != terrain:
            raise ValueError("unsupported terrain checkpoint observation schema")
    actor.load_state_dict(weights)
    return actor.eval()
