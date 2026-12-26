import random
import unittest

from physics.duel import AttackIntent, Duel, DuelAction, OpponentView, VelocityUpdate
from physics.damage import Weapon
from physics.scheduler import DuelScheduler, HurtUpdate, PlayerMovementPacket, Stage
from physics.tracking import RemoteFlags
from physics.timing import ClientFrameClock, LinkTiming, MS_NS, TickClock, client_frames
from test_duel_physics import PUNCH, player


def clock(phase, period=50, **kwargs):
    return TickClock(phase * MS_NS, period * MS_NS, **kwargs)


def link(outbound, inbound, jitter=0):
    return LinkTiming(outbound * MS_NS, inbound * MS_NS, jitter * MS_NS, jitter * MS_NS)


def idle(player_id, tick):
    return DuelAction()


class TimingTests(unittest.TestCase):
    def test_client_frame_accumulates_debt_and_caps_catchup(self):
        frames = client_frames(ClientFrameClock(clock(3, 14, intervals_ns=(120 * MS_NS, 600 * MS_NS))),
                               random.Random(4))
        self.assertEqual([next(frames) for _ in range(4)], [(3 * MS_NS, 1), (123 * MS_NS, 2),
                                                          (723 * MS_NS, 10), (737 * MS_NS, 0)])
        scheduler = DuelScheduler(Duel(player(0), player(2)), server_clock=clock(0),
                                  client_clocks=(ClientFrameClock(clock(3, intervals_ns=(120 * MS_NS,))),
                                                 clock(15)))
        results = [scheduler.step(idle) for _ in range(4)]
        self.assertEqual([sum(r.player == 0 for r in f.server.reports) for f in results], [0, 1, 0, 2])
        self.assertEqual([(t.tick, t.time_ns) for t in results[-1].clients if t.player == 0],
                         [(1, 123 * MS_NS), (2, 123 * MS_NS)])

    def test_directional_transport_queue_and_client_application(self):
        duel = Duel(player(0), player(2, yaw=180))
        scheduler = DuelScheduler(
            duel, client_clocks=(clock(3), ClientFrameClock(clock(4, 10))),
            links=(link(12, 35), link(2, 23)),
        )

        def action(p, t, observation):
            if p == 1 and t == 1:
                self.assertEqual(observation.own.movement.velocity[2], 0)
            return PUNCH if p == 0 and t == 0 else idle(p, t)

        frames = [scheduler.step_observed(action) for _ in range(3)]
        events = [event for frame in frames for event in frame.packets]
        hits = [(e.stage, e.time_ns // MS_NS) for e in events if isinstance(e.packet.payload, AttackIntent)]
        wire = [(e.stage, e.time_ns // MS_NS) for e in events if isinstance(e.packet.payload, VelocityUpdate)]
        self.assertEqual(hits, [(Stage.GENERATED, 3), (Stage.DELIVERED, 15), (Stage.PROCESSED, 50)])
        self.assertEqual(wire, [(Stage.GENERATED, 50), (Stage.DELIVERED, 73), (Stage.APPLIED, 74)])
        self.assertEqual(duel.server[1].damage.health, 19)
        self.assertEqual(duel.clients[1].movement.position[2], 2)
        self.assertGreater(duel.clients[1].movement.velocity[2], 0)
        scheduler.step_observed(action)
        self.assertGreater(duel.clients[1].movement.position[2], 2)

    def test_delayed_opponent_state_is_applied_before_controller(self):
        duel = Duel(player(0), player(2, yaw=180, weapon=Weapon.IRON_SWORD))
        scheduler = DuelScheduler(duel, links=(link(0, 90), link(0, 0)))
        seen = []

        def action(p, tick, view):
            if not p:
                seen.append(view.opponent.blocking)
            return DuelAction(block=p == 1)

        frames = [scheduler.step_observed(action) for _ in range(4)]
        self.assertTrue(duel.server[1].damage.blocking)
        self.assertEqual(seen, [False, False, False, True])
        self.assertEqual([(e.stage, e.time_ns // MS_NS) for frame in frames for e in frame.packets
                          if isinstance(e.packet.payload, RemoteFlags) and e.packet.player == 0],
                         [(Stage.GENERATED, 0), (Stage.DELIVERED, 90), (Stage.APPLIED, 100)])

    def test_jitter_reproducible_and_fifo_by_direction(self):
        def run(seed, other):
            scheduler = DuelScheduler(
                Duel(player(0), player(2)),
                client_clocks=(ClientFrameClock(clock(0, 17, jitter_ns=2 * MS_NS), 90 * MS_NS, .08),
                               ClientFrameClock(clock(23, 60, jitter_ns=3 * MS_NS))),
                server_clock=clock(0, jitter_ns=4 * MS_NS),
                links=(link(40, 25, 40), link(12, 28, other)), timing_seed=seed,
            )
            return [scheduler.step(idle) for _ in range(70)]

        frames = run(5, 20)
        self.assertEqual(frames, run(5, 20))
        self.assertNotEqual(frames, run(6, 20))
        self.assertTrue(all(46 * MS_NS <= right.time_ns - left.time_ns <= 54 * MS_NS
                            for left, right in zip(frames, frames[1:])))

        def outgoing(samples):
            return [e for f in samples for e in f.packets
                    if e.packet.player == 0 and e.packet.to_server and isinstance(e.packet.payload, PlayerMovementPacket)]

        events = outgoing(frames)
        self.assertEqual([e.sampled_delay_ns for e in events if e.stage is Stage.GENERATED],
                         [e.sampled_delay_ns for e in outgoing(run(5, 9)) if e.stage is Stage.GENERATED])
        generated = {e.sequence: e for e in events if e.stage is Stage.GENERATED}
        delivered = [e for e in events if e.stage is Stage.DELIVERED]
        self.assertEqual([e.sequence for e in delivered], sorted(e.sequence for e in delivered))
        self.assertTrue(any(e.time_ns > generated[e.sequence].time_ns + generated[e.sequence].sampled_delay_ns
                            for e in delivered))

    def test_inbound_fifo_holds_velocity_behind_hurt_packet(self):
        scheduler = DuelScheduler(Duel(player(0), player(2, yaw=180)),
                                  links=(link(0, 0), link(0, 25, 25)), timing_seed=1)
        first = scheduler.step(lambda p, t: PUNCH if p == 0 else idle(p, t))
        second = scheduler.step(idle)
        generated = [e for e in first.packets if e.stage is Stage.GENERATED
                     and isinstance(e.packet.payload, (HurtUpdate, VelocityUpdate))]
        hurt, velocity = generated
        self.assertLess(velocity.sampled_delay_ns, hurt.sampled_delay_ns)
        delivered = [e for e in second.packets if e.stage is Stage.DELIVERED
                     and isinstance(e.packet.payload, (HurtUpdate, VelocityUpdate))]
        self.assertEqual([e.sequence for e in delivered], [hurt.sequence, velocity.sequence])
        self.assertEqual([e.time_ns for e in delivered], [hurt.sampled_delay_ns, hurt.sampled_delay_ns])

    def test_same_rtt_opposite_splits_change_lethal_winner(self):
        def run(first_link):
            scheduler = DuelScheduler(Duel(player(0, health=1), player(2, yaw=180, health=1)),
                                      client_clocks=(clock(0), clock(1)), links=(first_link, link(0, 0)))
            while scheduler.duel.outcome is None:
                scheduler.step(lambda p, t: PUNCH if t == 0 else idle(p, t))
            return scheduler.duel.outcome.winner

        self.assertEqual(run(link(0, 150)), 0)
        self.assertEqual(run(link(150, 0)), 1)

    def test_same_rtt_opposite_splits_change_block_admission(self):
        def hit(second_link):
            duel = Duel(player(0, weapon=Weapon.IRON_SWORD), player(2, yaw=180, weapon=Weapon.IRON_SWORD))
            scheduler = DuelScheduler(duel, client_clocks=(clock(20), clock(5)),
                                      links=(link(0, 0), second_link))

            def action(p, tick):
                return DuelAction(block=True) if p else (PUNCH if tick == 0 else idle(p, tick))

            scheduler.step(action)
            return scheduler.step(action).server.attacks[0].damage.applied_damage

        self.assertEqual(hit(link(0, 60)), 4)
        self.assertEqual(hit(link(60, 0)), 7)

    def test_invalid_timing_settings(self):
        for settings in ((151, 0), (0, -1)):
            with self.assertRaises(ValueError):
                link(*settings)
        with self.assertRaises(ValueError):
            clock(0, 50, jitter_ns=50 * MS_NS)
        with self.assertRaises(ValueError):
            ClientFrameClock(stall_probability=1.1)
        with self.assertRaises(ValueError):
            DuelScheduler(Duel(player(0), player(2)), links=(link(0, 0), link(0, 0)),
                          delay_ns=lambda p, t: 0)


if __name__ == "__main__":
    unittest.main()
