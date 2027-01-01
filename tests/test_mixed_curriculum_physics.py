from collections import Counter
from dataclasses import replace
from math import hypot
from random import Random
import unittest

from learning.bedwars_mixed import (
    ARMOR_CROSS, HISTORICAL, REWARD_GAMMA, RTT_RANGES, evaluation_jobs,
    training_jobs, transition_reward,
)
from learning.curriculum_env import reward_delta
from learning.pilot_env import scenario
from learning.scripted_population import HOLDOUT_STYLES, TRAIN_STYLES, SparringOpponent, SparringStyle
from physics.damage import Weapon
from physics.duel import AttackIntent, Duel, DuelAction, DuelConfig, EndReason, Outcome, TargetingYaw
from physics.fixed_rule import FixedRuleOpponent, has_pick
from physics.scheduler import DuelScheduler, SprintAction, Stage, SwordUse
from physics.scripted import ScriptedOpponent
from test_duel_physics import player


def duel_at(gap, *, yaw=0, sprinting=False):
    first = player(0, yaw=yaw, weapon=Weapon.IRON_SWORD)
    if sprinting:
        first = replace(first, movement=replace(first.movement, sprint_ticks=500))
    second = player(gap, yaw=180, weapon=Weapon.IRON_SWORD)
    return DuelScheduler(Duel(first, second, config=DuelConfig(targeting_yaw=TargetingYaw.BODY)))


def generated(frame, player_id):
    return [e.packet.payload for e in frame.packets if e.stage is Stage.GENERATED
            and e.packet.to_server and e.packet.player == player_id]


class OpponentTests(unittest.TestCase):
    def test_legacy_w_release_works_when_the_pick_and_latch_agree(self):
        sim = duel_at(2, sprinting=True)
        legacy = ScriptedOpponent("Max")
        frame = sim.step_observed(lambda p, t, obs: legacy.act(obs) if p == 0 else DuelAction())
        self.assertEqual(generated(frame, 0)[1:3], [AttackIntent(0, 1), SprintAction(False)])
        self.assertTrue(frame.server.attacks[0].damage.sprint_bonus)

    def test_legacy_releases_w_on_stale_head_pick_but_new_body_prefilter_does_not(self):
        sim = duel_at(2, yaw=90, sprinting=True)
        sim.duel._clients[0] = replace(sim.duel.clients[0], head_yaw=0)
        obs = sim.observe(0)
        legacy = ScriptedOpponent("Max").act(obs)
        self.assertEqual(legacy.attack_presses, 1)
        self.assertFalse(legacy.movement.forward)
        frame = sim.step(lambda p, t: legacy if p == 0 else DuelAction())
        self.assertNotIn(AttackIntent(0, 1), generated(frame, 0))
        self.assertIn(SprintAction(False), generated(frame, 0))
        fresh = SparringOpponent(SparringStyle(yaw_limit=60, sprint_reset=1), seed=5).act(obs)
        self.assertEqual(fresh.attack_presses, 0)
        self.assertTrue(fresh.movement.forward)

    def test_fixed_geometry_tap_and_medium_w_tap_can_disagree(self):
        obs = duel_at(2).observe(0)
        obs = replace(obs, opponent=replace(obs.opponent, hurt_time=10))
        action = FixedRuleOpponent(force_forward=False).act(obs)
        self.assertEqual(action.attack_presses, 1)
        self.assertTrue(action.movement.forward)

    def test_new_reset_emits_stop_then_start_after_two_decisions(self):
        sim = duel_at(2, sprinting=True)
        control = SparringOpponent(SparringStyle(sprint_reset=2, tap_interval=10), 4)
        frames = [sim.step_observed(lambda p, t, obs: control.act(obs) if p == 0 else DuelAction())
                  for _ in range(3)]
        self.assertEqual(generated(frames[0], 0)[1:3], [AttackIntent(0, 1), SprintAction(False)])
        self.assertTrue(frames[0].server.attacks[0].damage.sprint_bonus)
        self.assertNotIn(SprintAction(True), generated(frames[1], 0))
        self.assertIn(SprintAction(True), generated(frames[2], 0))

    def test_limited_turn_reaction_and_seeded_aim_noise(self):
        obs = duel_at(6).observe(0)
        moved = replace(obs, opponent=replace(obs.opponent, feet=(6., 4., 0.)))
        control = SparringOpponent(SparringStyle(reaction_ticks=2, yaw_limit=15), 42)
        self.assertEqual(control.act(obs).yaw, 0)
        self.assertEqual(control.act(moved).yaw, 0)
        self.assertEqual(control.act(moved).yaw, 0)
        self.assertEqual(control.act(moved).yaw, -15)
        noisy = SparringStyle(aim_noise=.5)
        first, same, different = (SparringOpponent(noisy, seed) for seed in (2, 2, 4))
        self.assertEqual(first.act(obs), same.act(obs))
        self.assertNotEqual(SparringOpponent(noisy, 2).act(obs), different.act(obs))

    def test_spacing_backs_walks_and_alternates_strafe(self):
        control = SparringOpponent(SparringStyle(spacing=(2., 3.), strafe_ticks=2), 42)
        old = control.act(duel_at(1.6).observe(0)).movement
        now = control.act(duel_at(2.5).observe(0)).movement
        far = control.act(duel_at(5.).observe(0)).movement
        self.assertTrue(old.back)
        self.assertFalse(now.forward or now.back)
        self.assertNotEqual(old.left, now.left)
        self.assertTrue(far.forward)

    def test_block_after_accepted_hit_starts_use_and_reduces_real_damage(self):
        control = SparringOpponent(SparringStyle(block_ticks=2, tap_interval=10), 1)
        sim = duel_at(2)
        frames = [sim.step_observed(lambda p, t, obs: control.act(obs) if p == 0
                                    else DuelAction(attack_presses=int(t == 0))) for _ in range(3)]
        wires = generated(frames[0], 0)
        self.assertLess(wires.index(AttackIntent(0, 1)), wires.index(SwordUse(True)))
        incoming = next(a.damage for a in frames[0].server.attacks if a.intent.target == 0)
        self.assertEqual(incoming.applied_damage, 4.)
        # The accepted opening sword hit schedules S2F. The local sword use
        # is already gone when the scripted hold ends, so there is no C07.
        self.assertNotIn(SwordUse(False), generated(frames[2], 0))
        self.assertFalse(sim.duel.clients[0].blocking)
        self.assertTrue(sim.duel.server[0].damage.blocking)

    def test_critical_opener_sprint_jump_and_hurt_jump_occur(self):
        control = SparringOpponent(SparringStyle(critical_opening=5.4), 1)
        sim = duel_at(5.)
        frames = [sim.step_observed(lambda p, t, obs: control.act(obs) if p == 0 else DuelAction()) for _ in range(18)]
        hits = [a.damage for f in frames for a in f.server.attacks if a.intent.attacker == 0 and a.damage.accepted]
        self.assertTrue(hits and hits[0].critical_eligible)
        sim = duel_at(8.)
        runner = SparringOpponent(SparringStyle(sprint_jump_range=5), 1)
        sim.step_observed(lambda p, t, obs: runner.act(obs) if p == 0 else DuelAction())
        state = sim.duel.clients[0].movement
        self.assertTrue(state.sprinting and state.jump_ticks == 10 and state.velocity[2] > .1)

        sim = duel_at(2.)
        resetter = SparringOpponent(SparringStyle(jump_reset=True, tap_interval=20), 1)
        sim.step(lambda p, t: DuelAction(attack_presses=int(p == 1)))
        sim.step_observed(lambda p, t, obs: resetter.act(obs) if p == 0 else DuelAction())
        self.assertEqual(sim.duel.clients[0].movement.jump_ticks, 10)

    def test_retreat_turns_away_and_increases_real_gap(self):
        sim = duel_at(2.)
        control = SparringOpponent(SparringStyle(yaw_limit=90, retreat_ticks=9), 4)
        sim.step_observed(lambda p, t, obs: control.act(obs) if p == 0 else DuelAction())
        start = sim.duel.clients[0].movement.position[2]
        for _ in range(7):
            frame = sim.step_observed(lambda p, t, obs: control.act(obs) if p == 0 else DuelAction())
            self.assertNotIn(AttackIntent(0, 1), generated(frame, 0))
        self.assertLess(sim.duel.clients[0].movement.position[2], start - .5)

    def test_each_configured_population_style_activates_its_mechanics(self):
        for name, style in {**TRAIN_STYLES, **HOLDOUT_STYLES}.items():
            counts = Counter()
            for seed, gap in enumerate((1.9, 2.65, 5., 8.)):
                sim = duel_at(gap, sprinting=gap < 3.)
                bot = SparringOpponent(style, seed)
                decisions = {}

                def act(player_id, tick, obs):
                    if player_id == 1:
                        tap = tick % 7 == 0 and has_pick(obs, 180, 0)
                        return DuelAction(yaw=180, pitch=0, attack_presses=int(tap))
                    action = bot.act(obs)
                    decisions[tick] = obs, action, bot.tick < bot.retreat_until and not action.attack_presses
                    return action

                for _ in range(75):
                    if sim.duel.outcome is not None:
                        break
                    frame = sim.step_observed(act)
                    for row in frame.clients:
                        if row.player != 0:
                            continue
                        obs, action, retreat = decisions[row.tick]
                        x, _, z = obs.own.movement.position
                        tx, _, tz = obs.opponent.feet
                        takeoff = row.state.movement.jump_ticks == 10
                        counts.update(left=action.movement.left, right=action.movement.right, retreat=retreat,
                                      hurt_jump=takeoff and obs.own.hurt_time >= 8,
                                      far_jump=takeoff and row.state.movement.sprinting
                                      and hypot(tx - x, tz - z) > style.sprint_jump_range)
                    wires = generated(frame, 0)
                    counts.update(stop=wires.count(SprintAction(False)), start=wires.count(SprintAction(True)),
                                  block=wires.count(SwordUse(True)), release=wires.count(SwordUse(False)),
                                  critical=sum(hit.intent.attacker == 0 and hit.damage.accepted
                                               and hit.damage.critical_eligible for hit in frame.server.attacks))
            if style.spacing is not None:
                obs = duel_at(1.5).observe(0)
                obs = replace(obs, own=replace(obs.own, blocking=True))
                self.assertTrue(SparringOpponent(style, 0).act(obs).movement.back, name)
            for enabled, events in ((style.sprint_jump_range, ("far_jump",)), (style.strafe_ticks, ("left", "right")),
                                    (style.jump_reset, ("hurt_jump",)), (style.sprint_reset, ("stop", "start")),
                                    (style.retreat_ticks, ("retreat",)), (style.block_ticks, ("block", "release")),
                                    (style.critical_opening, ("critical",))):
                if enabled:
                    self.assertTrue(all(counts[event] > 0 for event in events), (name, counts))


class MixedDesignTests(unittest.TestCase):
    def test_terminal_objective_and_optional_potential_do_not_reward_delay_or_damage_volume(self):
        loss, tie, victory = Outcome(EndReason.DEATH, 1), Outcome(EndReason.TIMEOUT, None), Outcome(EndReason.DEATH, 0)

        def total(outcome, margins, scale):
            transitions = zip(margins, margins[1:], strict=False)
            return sum(REWARD_GAMMA ** i * transition_reward(
                outcome if i == len(margins) - 2 else None, 0, before, after, 40., scale=scale)
                for i, (before, after) in enumerate(transitions))

        self.assertGreater(.995**359 * reward_delta(0, 0, tie, 0, 20.),
                           .995**99 * reward_delta(0, 20, loss, 0, 0.))
        for scale in (0., .08):
            self.assertAlmostEqual(total(loss, [0, 3, -2, -20], scale), -1.)
            self.assertAlmostEqual(total(loss, [0] * 359 + [-20], scale), -1.)
            self.assertAlmostEqual(total(tie, [0, 18, 5, 15], scale), -1.)
            self.assertAlmostEqual(total(victory, [0, -18, 2, 20], scale), 1.)

    def test_equipment_independence_and_crossed_holdout(self):
        jobs = list(training_jobs(Random(13), 6_000))
        counts = Counter(j.stratum for j in jobs)
        self.assertTrue(800 <= counts["historical"] <= 1_000)
        self.assertTrue(1_100 <= counts["rehearsal"] <= 1_300)
        for stratum, count in counts.items():
            for role in (0, 1):
                self.assertAlmostEqual(sum(j.armor[role] == "diamond" for j in jobs if j.stratum == stratum) / count,
                                       .35, delta=.035)
        self.assertEqual(set(HISTORICAL), {j.rival for j in jobs if j.stratum == "historical"})
        heldout = [x for x in evaluation_jobs() if x.stratum == "heldout"]
        self.assertTrue({j.seed for j in jobs}.isdisjoint(j.seed for j in evaluation_jobs()))
        self.assertTrue({j.seed for j in evaluation_jobs(final=False)}.isdisjoint(j.seed for j in heldout))
        cells = Counter((j.rival, j.band, j.armor, j.rtt, j.side) for j in heldout)
        self.assertEqual(len(cells), 4 * 3 * len(ARMOR_CROSS) * len(RTT_RANGES) * 2)
        self.assertEqual(set(cells.values()), {2})
        anchors = [x for x in evaluation_jobs() if x.stratum == "anchor"]
        self.assertEqual(len(anchors), 384)
        self.assertTrue(all(all(k.weapon is Weapon.DIAMOND_SWORD for k in j.loadouts()) for j in anchors))

    def test_realized_asymmetric_latency_and_equipment_follow_roles_under_mirroring(self):
        job = next(j for j in evaluation_jobs() if j.armor == ("mixed", "diamond"))
        config = dict(loadouts=job.loadouts(), role_rtt_ranges=((10, 20), (105, 125)))
        first, _, rtt = scenario(job.seed, False, 0, TargetingYaw.BODY, **config)
        second, _, mirrored_rtt = scenario(job.seed, True, 0, TargetingYaw.BODY, **config)
        self.assertEqual(rtt, mirrored_rtt)
        self.assertTrue(10 <= rtt[0] <= 20 and 105 <= rtt[1] <= 125)
        self.assertEqual(first.duel.clients, tuple(reversed(second.duel.clients)))
