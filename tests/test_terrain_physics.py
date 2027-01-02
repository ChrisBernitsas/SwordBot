from dataclasses import replace
from pathlib import Path
from random import Random
from shutil import which
from tempfile import TemporaryDirectory
import unittest

from learning.bedwars_terrain_curriculum import wide_ledge
from physics._math import float32
from physics.damage import (HitKind, MeleeAttacker, PlayerDamageState, Weapon,
                            resolve_fall_landing, resolve_melee_attempt)
from physics.duel import AttackIntent, Duel, DuelAction, DuelConfig, EndReason, PlayerSetup, TargetingYaw
from physics.geometry import player_bounds
from physics.movement import ClientMovement, MovementInput, step_movement
from physics.native_event_wave import Command, Deadline, EventWave, NativeEnd, PacketKind, WaveInputs, WaveStage, Fixture, build
from physics.targeting import ClientTarget, ClientView, PickKind, pick_player
from physics.terrain import BlockVolume, Platform, Terrain, bridge_arena, elongated_platform
from physics.terrain_observation import floor_patch, multiscale_support
from test_native_combat_physics import reference, packet_native

MS = 1_000_000


def spawn(x, y, z, *, velocity=(0., -.0784, 0.), ground=True, yaw=0., weapon=Weapon.EMPTY_HAND):
    return PlayerSetup(ClientMovement((x, y, z), velocity, ground), yaw=yaw, weapon=weapon)


class TerrainReferenceTest(unittest.TestCase):
    def test_grounding_sides_and_gap(self):
        terrain = Terrain(4, (Platform(0, 0, 2, 2), Platform(3, 0, 5, 2)))
        touch = terrain.move((1., 5., 1.), (0., -1., 0.))
        self.assertEqual(touch.position[1], 4.)
        self.assertFalse(touch.clipped_y)
        self.assertTrue(terrain.move(touch.position, (0., -.1, 0.)).clipped_y)
        self.assertEqual(terrain.move((2.5, 4., 1.), (0., -.4, 0.)).position[1], 3.6)
        side = terrain.move((2.5, 3.4, 1.), (.8, -.1, 0.))
        self.assertTrue(side.clipped_x)
        self.assertAlmostEqual(side.position[0], 3. - player_bounds((0., 0., 0.)).maximum[0])
        # Y is resolved before X, so walking outward can leave the edge on a grounded tick.
        edge = terrain.move((1.9, 4., 1.), (.5, -.08, 0.))
        self.assertTrue(edge.clipped_y)
        self.assertFalse(terrain.move(edge.position, (0., -.08, 0.)).clipped_y)
        # A rising jumper from the hole can clear the side and land on the platform.
        rising = terrain.move((2.5, 3.85, 1.), (1., .42, 0.))
        self.assertFalse(rising.clipped_x)
        self.assertTrue(terrain.move(rising.position, (0., -.5, 0.)).clipped_y)

    def test_sneak_edge_diagonal_and_airborne(self):
        terrain = Terrain(4, (Platform(0, 0, 1, 1),))
        for dx, dz in ((.8, 0.), (0., .8), (.8, .8)):
            start = ClientMovement((.9, 4., .9), (dx, -.08, dz), True)
            guarded = step_movement(start, MovementInput(sneak=True), terrain, yaw=0)
            self.assertLess(guarded.position[0], 1.3)
            self.assertLess(guarded.position[2], 1.3)
            friction = float32(float32(.6) * float32(.91))
            self.assertEqual((guarded.velocity[0], guarded.velocity[2]), (dx * friction, dz * friction))
            self.assertFalse(guarded.horizontal_collision)
            airborne = step_movement(replace(start, on_ground=False), MovementInput(sneak=True), terrain, yaw=0)
            self.assertEqual((airborne.position[0], airborne.position[2]), (.9+dx, .9+dz))
        # A concave corner has independent X and Z support but no diagonal support.
        l_shape = Terrain(4, (Platform(0, 0, 1, 2), Platform(1, 0, 2, 1)))
        pos = l_shape.move((.9, 4., .9), (.8, -.08, .8), edge_sneak=True).position
        self.assertTrue(min(pos[0], pos[2]) < 1.3)

    def test_pick_block_on_platform_and_server_visibility(self):
        terrain = Terrain(4, (Platform(0, 0, 4, 5),))
        facing = ClientView((1.5, 4., .5), 0., 45.)
        self.assertEqual(pick_player(facing, None, solid_cell=terrain.solid_cell).kind, PickKind.BLOCK)
        above_hole = replace(facing, feet=(6.5, 4., .5))
        self.assertEqual(pick_player(above_hole, None, solid_cell=terrain.solid_cell).kind, PickKind.MISS)
        # A stale C02 within 6 blocks but out of visible range across the solid layer.
        a = spawn(1.5, 4., .5)
        b = spawn(1.5, .5, .5, ground=False)
        duel = Duel(a, b, config=DuelConfig(terrain=terrain))
        self.assertFalse(duel._resolve_attack(AttackIntent(0, 1)).admitted)
        self.assertEqual(pick_player(facing, ClientTarget(1, player_bounds(b.movement.position)),
                                     solid_cell=terrain.solid_cell).kind, PickKind.BLOCK)

    def test_natural_termination_void_and_administrative_limit(self):
        arena = bridge_arena(void_y=-1.)
        safe = spawn(.5, 4., -2.)
        falling = spawn(2., -.95, 2.5, velocity=(0., -.08, 0.), ground=False)
        duel = Duel(safe, falling, config=DuelConfig(terrain=arena, max_ticks=None))
        result = duel.step()
        self.assertEqual(result.outcome.reason, EndReason.VOID)
        self.assertEqual(result.outcome.winner, 0)
        self.assertEqual(duel.clients[1].health, 0.)
        natural = Duel(safe, spawn(.5, 4., 10.5), config=DuelConfig(terrain=arena, max_ticks=None))
        for _ in range(310):
            self.assertIsNone(natural.step().outcome)
        cap = Duel(*natural_setups(), config=DuelConfig(max_ticks=1, administrative_limit=True))
        capped = cap.step().outcome
        self.assertTrue(capped.truncated)
        self.assertIsNone(capped.winner)
        self.assertEqual([p.damage.health for p in cap.server], [20., 20.])
        falling_too = replace(falling, movement=replace(falling.movement, position=(4., -.95, 2.5)))
        tie = Duel(falling, falling_too, config=DuelConfig(terrain=arena, max_ticks=1, administrative_limit=True))
        self.assertEqual(tie.step().outcome.reason, EndReason.VOID)  # Natural resolution wins a simultaneous cap.
        self.assertIsNone(tie.outcome.winner)

    def test_fall_threshold_overrides_and_enchantments(self):
        full = PlayerDamageState(armor_points=20, blocking=True)
        self.assertEqual(resolve_fall_landing(full, 3.).kind, HitKind.REJECTED)
        self.assertEqual(resolve_fall_landing(full, 3.000001).target.health, 19.)
        self.assertEqual(resolve_fall_landing(full, 4.).target.health, 19.)
        self.assertEqual(resolve_fall_landing(full, 4.01).target.health, 18.)
        resisted = replace(full, hurt_resistant_time=11, last_damage=2., hurt_time=4)
        self.assertEqual(resolve_fall_landing(resisted, 5.).target, resisted)
        override = resolve_fall_landing(resisted, 5.5)
        self.assertEqual((override.kind, override.applied_damage, override.target.hurt_time),
                         (HitKind.ADDITIONAL, 1., 4))
        self.assertEqual(resolve_fall_landing(replace(resisted, hurt_resistant_time=10), 5.).target.hurt_time, 10)
        self.assertTrue(resolve_fall_landing(replace(full, health=1.), 4.).target.dead)
        protected = replace(full, protection_epf=20)
        self.assertEqual(resolve_fall_landing(protected, 8., protection_draw=lambda _: 0).applied_damage, 3.)
        self.assertEqual(resolve_fall_landing(protected, 8., protection_draw=lambda n: n-1).applied_damage, 1.)
        critical = resolve_melee_attempt(MeleeAttacker(Weapon.DIAMOND_SWORD, on_ground=False,
                                                       fall_distance=.2, sharpness=1), protected,
                                         protection_draw=lambda _: 0)
        self.assertEqual(critical.incoming_damage, 13.25)
        self.assertAlmostEqual(critical.applied_damage, .855, places=6)

    def test_tile_observations_distinguish_unknown_and_hole(self):
        arena = bridge_arena()
        patch = floor_patch(arena, (.25, 4., 3.75), 1, loaded=lambda x, z: x >= 0)
        self.assertEqual(patch.values[:4], (.25, .75, 0., 1.))
        self.assertEqual(patch.values[4:10], (0., 0., 1., 1., 1., 0.))


def natural_setups():
    return spawn(.5, 4., -2.), spawn(.5, 4., 10.5)


@unittest.skipUnless(which("c++"), "native terrain requires a C++ compiler")
class NativeTerrainTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.library = build(Path(directory.name) / "terrain.so")

    def compare(self, arena, players, frames, ticks, *, first=0, seed=0, deadline=Deadline.TRUNCATE, expected_health=None):
        deadlines = tuple(50 * MS * i for i in range(1, ticks+1))
        native_frames = tuple(tuple((t, tuple(map(Command.combat, actions))) for t, actions in lane) for lane in frames)
        fixture = Fixture.fight(players, native_frames, deadlines, world=arena, seed=seed, end=deadline,
                                targeting=TargetingYaw.BODY, first_player=first, outbound=(5*MS, 33*MS),
                                inbound=(28*MS, 8*MS))
        ref, events, hits = reference(fixture, players, seed, frames)
        with EventWave(self.library, WaveInputs([fixture])) as wave:
            wave.advance(ticks, trace=True)
            log = wave.trace()
            outcomes, damage = wave.combat_states()
            end = wave.end_reasons()[0]
            count = wave.ticks()[0]
            state = wave.states()[0]

        expected = ref.duel.outcome
        self.assertEqual(end.name, expected.reason.name)
        self.assertEqual(outcomes[0], expected.winner if expected.winner is not None else
                         -3 if expected.truncated else -4)
        self.assertEqual(count, ref.duel._tick)
        self.assertEqual([d.health for d in damage], [p.damage.health for p in ref.duel.server])
        if expected_health is not None:
            self.assertEqual(tuple(d.health for d in damage), expected_health)
        for actual, python in zip(state.server, ref.duel.server, strict=True):
            self.assertEqual((actual.grounded, actual.sprinting, actual.sneaking),
                             (python.on_ground, python.sprinting, python.sneaking))
            for a, b in zip((*actual.feet, *actual.velocity, actual.fall),
                            (*python.feet, *python.velocity, python.fall_distance), strict=True):
                self.assertAlmostEqual(a, b, places=10)
        generated = [(r.time, WaveStage(r.stage), r.sequence, r.packet.player, packet_native(r.packet))
                     for r in log if r.stage <= WaveStage.APPLIED]
        for a, b in zip(generated, events, strict=True):
            self.assertEqual(a[:4], b[:4])
            if a[4][0] == PacketKind.MOVEMENT and a[4][2] is not None:
                self.assertEqual(a[4][:2] + a[4][3:], b[4][:2] + b[4][3:])
                for x, y in zip(a[4][2], b[4][2], strict=True):
                    self.assertAlmostEqual(x, y, places=10)
            else:
                self.assertEqual(a[4], b[4])
        native_hits = [(r.time, r.packet.player, bool(r.packet.grounded), r.packet.flag,
                        bool(r.packet.has_position), bool(r.packet.has_look), *r.packet.feet)
                       for r in log if r.stage == WaveStage.HIT_RESULT]
        self.assertEqual(native_hits, hits)
        return expected, hits

    def test_elevated_platform_fall_plane(self):
        for rotated in (False,True):
            arena, feet = elongated_platform(edge_margins=(.55,5.5), reflected=True, rotated=rotated)
            footprint = arena.platforms[0]
            self.assertEqual((footprint.x_max-footprint.x_min, footprint.z_max-footprint.z_min),
                             (60,12) if rotated else (12,60))
            self.assertTrue(all(arena.move(p,(0.,-.08,0.)).clipped_y for p in feet))
            x,y,z = feet[0]
            # Already airborne beyond the side edge. Finish by crossing the
            # short arena cutoff, high above Minecraft's ordinary void plane.
            outside = (x,y-1.9,7.) if rotated else (7.,y-1.9,z)
            players = spawn(*feet[1]), spawn(*outside,velocity=(0.,-.2,0.),ground=False)
            frames = tuple(tuple((i*50*MS+(p+1)*MS,(DuelAction(yaw=0.,pitch=0.),)) for i in range(8)) for p in (0,1))
            end, _ = self.compare(arena,players,frames,8)
            self.assertEqual((end.reason,end.winner),(EndReason.VOID,0))

    def test_upward_knockback_can_carry_both_stances_off_edge(self):
        arena = Terrain(4, (Platform(0, 0, 5, 5),), void_y=-3.)
        players = spawn(2.55, 4., 2.5, yaw=-90.), spawn(4.75, 4., 2.5, yaw=90.)
        for sneak in (False, True):
            frames = tuple(tuple((i*50*MS + (p+1)*MS, (DuelAction(
                MovementInput(sneak=bool(p and sneak)), yaw=(-90., 90.)[p], pitch=0.,
                attack_presses=int(p == 0 and i == 0)),)) for i in range(36)) for p in (0, 1))
            end, hits = self.compare(arena, players, frames, 35)
            self.assertTrue(any(hit[3] == 2 for hit in hits))
            self.assertEqual(end.reason, EndReason.VOID)

    def test_seeded_terrain_combat(self):
        ends = set()
        for seed in range(32):
            with self.subTest(seed=seed):
                rng = Random(seed)
                arena = bridge_arena(width=1+seed%3, length=6, void_y=-1.)
                players = tuple(spawn(.5+rng.uniform(-.28, .28), 4., 1.5+2.*p,
                                      yaw=180.*p, weapon=(Weapon.IRON_SWORD if seed%2 else Weapon.EMPTY_HAND))
                                for p in (0, 1))
                frames = tuple(tuple(((i*47+11*p)*MS, tuple(DuelAction(
                    MovementInput(forward=rng.random()<.7, left=rng.random()<.25, right=rng.random()<.25,
                                  jump=rng.random()<.2, sprint=rng.random()<.6, sneak=rng.random()<.3),
                    yaw=180.*p+rng.choice((0., 0., 5., -10., 55.)), pitch=rng.choice((0., 20., 50.)),
                    attack_presses=rng.randrange(4), block=rng.random()<.12)
                    for _ in range((0 if i%9 == 3 else 2 if i%8 == 2 else 1))))
                    for i in range(35)) for p in (0, 1))
                end, _ = self.compare(arena, players, frames, 30, first=seed%2, seed=seed)
                ends.add(end.reason)
        self.assertIn(EndReason.VOID, ends)

    def test_wide_ledge_combat_from_both_seats(self):
        for index in range(3):
            arena, feet = wide_ledge(index)
            players = tuple(spawn(*p,yaw=180.*i,weapon=Weapon.DIAMOND_SWORD)
                            for i,p in enumerate(feet))
            frames = tuple(tuple(((i*50+p)*MS,(DuelAction(
                MovementInput(forward=i<53,sprint=i<53 and i%4!=0,jump=i%12==5),
                yaw=180.*p,pitch=0.,attack_presses=int(i%3==0)),)) for i in range(70))
                           for p in (0,1))
            self.compare(arena,players,frames,65,first=index%2,seed=index)

    def test_elevated_landing_wall_bump_and_held_target_occlusion(self):
        terrain = Terrain(4, (Platform(-4,-4,6,6),), blocks=(
            BlockVolume((0,4,0),(1,8,2)), BlockVolume((2,4,0),(5,5,2))))
        players = (spawn(-1.6,4.,.5,yaw=-90.,weapon=Weapon.IRON_SWORD),
                   spawn(2.5,5.5,.5,ground=False,yaw=90.,weapon=Weapon.IRON_SWORD))
        frames = tuple(tuple((i*50*MS+(p+1)*MS, (DuelAction(
            MovementInput(forward=p==0), yaw=players[p].yaw, pitch=0., attack_presses=1),))
            for i in range(25)) for p in (0,1))
        _, hits = self.compare(terrain,players,frames,25)
        self.assertEqual(hits,[])
        with self.assertRaises(ValueError):
            BlockVolume((0,0,0),(2,0,2))
        self.assertFalse(terrain.admits_spawn((.5,4.,.5)))
        self.assertTrue(terrain.admits_spawn((2.5,5.,.5)))
        self.assertEqual(terrain.move((2.5,5.5,.5),(0.,-.75,0.)).position[1],5.)

    def test_irregular_room_and_bridge_transition(self):
        from diagnostics.terrain_lab import X, Z, arena as live_arena
        from learning.bedwars_terrain_curriculum import irregular

        world, feet = irregular()
        translated = live_arena("irregular")
        self.assertEqual(len(world.solids), len(translated.solids))
        for local, live in zip(world.solids, translated.solids, strict=True):
            for a, b in ((local.minimum, live.minimum), (local.maximum, live.maximum)):
                self.assertEqual(b, (a[0]+X, a[1], a[2]+Z))
        players = (spawn(*feet[0]), spawn(*feet[1],yaw=180.))
        frames = tuple(tuple((i*50*MS+(p+1)*MS, (DuelAction(
            MovementInput(forward=p==0, sneak=p==0 and i>=30),
            yaw=players[p].yaw, pitch=0.),))
            for i in range(49)) for p in (0,1))
        end, hits = self.compare(world,players,frames,48)
        self.assertEqual(end.reason, EndReason.TRUNCATED)
        self.assertFalse(hits)

    def test_native_fall_damage_and_protected_follow_up(self):
        arena = Terrain(4, (Platform(-5, -5, 5, 5),))
        player = replace(spawn(.5, 11., .5, ground=False, weapon=Weapon.DIAMOND_SWORD),
                         damage=PlayerDamageState(protection_epf=20), sharpness=1)
        rival = replace(spawn(.5, 4., 2.9, yaw=180., weapon=Weapon.WOOD_SWORD),
                        damage=PlayerDamageState(armor_points=20, protection_epf=20))
        waiting = DuelAction(yaw=180., pitch=0.)
        frames = tuple(tuple((i*50*MS+(p+1)*MS, (waiting if p else DuelAction(
            yaw=0., pitch=6., attack_presses=int(i >= 16)),))
                             for i in range(27)) for p in (0, 1))
        end, hits = self.compare(arena, (player, rival), frames, 26)
        self.assertEqual(end.reason, EndReason.TRUNCATED)
        self.assertTrue(any(hit[3] == 2 and hit[6] in (9.25, 13.25) for hit in hits))
        self.compare(arena, (replace(player, damage=PlayerDamageState(armor_points=20)), rival),
                     tuple(tuple((t, (waiting,)) for t, _ in lane) for lane in frames), 26,
                     expected_health=(16.,20.))

    def test_native_same_tick_double_void_precedes_cap(self):
        arena = bridge_arena(void_y=-1.)
        players = tuple(spawn(x, -.95, 2.5, velocity=(0., -.08, 0.), ground=False)
                        for x in (2., 4.))
        action = DuelAction(yaw=0., pitch=0.)
        frames = (((MS, (action,)),), ((2*MS, (action,)),))
        end, _ = self.compare(arena, players, frames, 1)
        self.assertEqual(end.reason, EndReason.VOID)
        self.assertIsNone(end.winner)

    def test_native_open_window_and_terrain_rows(self):
        arena = bridge_arena()
        a, b = natural_setups()
        command = Command.combat(DuelAction(yaw=0., pitch=0.))
        fixture = Fixture.fight((a, b), (((0, (command,)),), ((0, (command,)),)), (0, 50*MS),
                                world=arena, end=Deadline.OPEN)
        with EventWave(self.library, WaveInputs((fixture,))) as wave:
            n, requests = wave.ready(1)
            self.assertEqual(n, 1)
            try:
                rows = wave.floor_patches(2)
            except ModuleNotFoundError:
                rows = None
            if rows is not None:
                own = tuple(requests[0].local.position)
                remote = tuple(requests[0].remote.feet)
                self.assertEqual(rows[0].tolist(), list(floor_patch(arena, own, 2).values))
                self.assertEqual(wave.multiscale()[0].tolist(), list(multiscale_support(arena, own, remote)))
            wave.submit((Command * 1)(command))
            n, _ = wave.ready(1)
            self.assertEqual(n, 1)
            wave.submit((Command * 1)(command))
            n, _ = wave.ready(2)
            self.assertEqual(n, 0)
            self.assertEqual(wave.ticks()[0], 2)
            self.assertEqual(wave.end_reasons(), (NativeEnd.RUNNING,))
            self.assertEqual(wave.combat_states()[0][0], -2)
