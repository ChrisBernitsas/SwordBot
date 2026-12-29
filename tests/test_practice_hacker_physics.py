import os
import subprocess
import unittest
from dataclasses import replace

from physics.damage import Weapon
from physics.duel import Duel, DuelConfig, TargetingYaw
from physics.movement import FlatGround, step_movement
from physics.practice_hacker import PracticeHacker
from test_duel_physics import player


def view(z=2.4, *, x=0, y=0, yaw=0, pitch=15, hurt=0, ground=True):
    duel = Duel(player(0), player(z, yaw=180))
    original = duel.observe(0)
    own = replace(original.own, yaw=yaw, pitch=pitch,
                  movement=replace(original.own.movement, on_ground=ground))
    return replace(original, own=own, opponent=replace(original.opponent, feet=(x, y + 4, z), hurt_time=hurt))


class PracticeHackerTests(unittest.TestCase):
    def test_spacing_and_pre_turn_click_cooldown(self):
        p4 = PracticeHacker(421)
        far = p4.act(view(4))
        self.assertTrue(far.movement.forward and far.movement.sprint)
        self.assertFalse(far.attack_presses or far.movement.left or far.movement.right)
        near = p4.act(view(1.5))
        self.assertTrue(near.movement.back and (near.movement.left ^ near.movement.right))
        self.assertFalse(near.movement.sprint)
        self.assertEqual(p4.act(view(yaw=18)).attack_presses, 0)
        self.assertEqual(p4.act(view()).attack_presses, 1)
        self.assertEqual(p4.act(view()).attack_presses, 0)
        self.assertEqual(p4.act(view()).attack_presses, 1)
        self.assertEqual(p4.act(view(hurt=10)).attack_presses, 0)

    def test_hurt_rise_releases_w_then_restarts_sprint(self):
        p4 = PracticeHacker(421)
        approach = view(4)
        state = step_movement(approach.own.movement, p4.act(approach).movement, FlatGround(4), yaw=0)
        self.assertTrue(state.sprinting)
        inside = p4.act(view(2.95)).movement
        self.assertTrue(inside.forward)
        self.assertFalse(inside.sprint)
        state = step_movement(state, inside, FlatGround(4), yaw=0)
        self.assertTrue(state.sprinting)  # A released sprint key does not cancel existing sprint.
        release = p4.act(view(2.95, hurt=10)).movement
        self.assertFalse(release.forward or release.back or release.sprint)
        state = step_movement(state, release, FlatGround(4), yaw=0)
        self.assertFalse(state.sprinting)
        resume = p4.act(view(2.95, hurt=9)).movement
        self.assertTrue(resume.forward and resume.sprint)
        self.assertTrue(step_movement(state, resume, FlatGround(4), yaw=0).sprinting)
        later = p4.act(view(2.95, hurt=8)).movement
        self.assertTrue(later.forward)
        self.assertFalse(later.sprint)

    def test_click_applies_damage_in_existing_duel(self):
        duel = Duel(player(0, weapon=Weapon.DIAMOND_SWORD), player(2.4, yaw=180),
                    config=DuelConfig(targeting_yaw=TargetingYaw.BODY))
        p4 = PracticeHacker(421)
        for _ in range(8):
            outcome = duel.step(p4.act(duel.observe(0)))
            if outcome.attacks and outcome.attacks[0].damage.accepted:
                break
        else:
            self.fail("P4 failed to land an unopposed hit")
        self.assertLess(duel.server[1].damage.health, 20)

    @unittest.skipUnless(os.environ.get("SWORDBOT_JAVA_TEST_CLASSES"), "Run bash test.sh for Java parity")
    def test_java_timeline_parity(self):
        frames = [(0, 0, 4, 0, 0, 0, 1), (0, 0, 1.6, 0, 20, 0, 1),
                  (0, 0, 2.4, 90, 15, 0, 1), (0, 0, 2.4, 0, 15, 0, 1),
                  (.1, -.25, 2.95, 0, 15, 10, 0), (.1, -.25, 2.95, 0, 15, 9, 0)]
        frames += [(i % 7 / 10, .5 if i % 9 == 0 else 0, 2.5, i % 17 - 8, 15,
                    max(0, 10 - i % 37) if i < 150 else 0, int(i % 11 > 2)) for i in range(250)]
        result = subprocess.run(["java", "-cp", os.environ["SWORDBOT_JAVA_TEST_CLASSES"],
                                 "com.example.PracticeHackerFixture"],
                                input="\n".join(" ".join(map(str, row)) for row in frames),
                                text=True, capture_output=True, check=True)
        p4 = PracticeHacker(421)
        for frame, line in zip(frames, result.stdout.splitlines(), strict=True):
            x, y, z, yaw, pitch, hurt, ground = frame
            a = p4.act(view(z, x=x, y=y, yaw=yaw, pitch=pitch, hurt=hurt, ground=bool(ground)))
            m = a.movement
            jy, jp, *keys = line.split()
            self.assertAlmostEqual(a.yaw, float(jy), places=5)
            self.assertAlmostEqual(a.pitch, float(jp), places=5)
            self.assertEqual((m.forward, m.back, m.left, m.right, m.jump, m.sprint, bool(a.attack_presses)),
                             tuple(key == "true" for key in keys), frame)
