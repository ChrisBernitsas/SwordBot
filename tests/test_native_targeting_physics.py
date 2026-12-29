import math
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from physics._math import float32
from physics.geometry import Bounds, player_bounds
from physics.native_targeting import NativeTargeting, Query, Result, build
from physics.targeting import ClientTarget, ClientView, PickKind, pick_player
from physics.targeting_benchmark import cases


@unittest.skipUnless(shutil.which("c++"), "native prototype requires a C++ compiler")
class NativeTargetingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = TemporaryDirectory()
        cls.addClassCleanup(cls.directory.cleanup)
        cls.native = NativeTargeting(build(Path(cls.directory.name) / "targeting.so"))

    def differential(self, samples):
        queries = (Query * len(samples))(*(Query.from_view(*sample) for sample in samples))
        results = (Result * len(samples))()
        self.native.run(queries, results)
        for result, (view, target, floor) in zip(results, samples, strict=True):
            expected = pick_player(view, target, floor_height=floor)
            self.assertEqual(result.mouse_over(target), expected)
            self.assertEqual(self.native.pick(view, target, floor_height=floor), expected)
        return [result.mouse_over(sample[1]).kind for result, sample in zip(results, samples, strict=True)]

    def test_seeded_batch(self):
        counts = set(self.differential(tuple(cases(4096, 8901))))
        self.assertEqual(counts, set(PickKind))

    def test_closed_reach_and_lateral_faces(self):
        view = ClientView((0., 4., 0.), 0., 0.)
        lateral = float32(.1)
        reach = 3. + lateral
        boxes = [Bounds((-1., 4., z), (1., 6., z + .6))
                 for z in (reach, math.nextafter(reach, math.inf))]
        straight = ClientView(view.feet, -180., 0.)
        sideways = [Bounds((x, 4., -2.6), (x + .6, 6., -2.))
                    for x in (lateral, math.nextafter(lateral, math.inf))]
        samples = [(camera, ClientTarget(i, box), 4)
                   for i, (camera, box) in enumerate(zip((view, view, straight, straight), boxes + sideways))]
        self.assertEqual(self.differential(samples),
                         [PickKind.ENTITY, PickKind.MISS, PickKind.ENTITY, PickKind.MISS])

    def test_overlap_floor_and_non_pickable(self):
        view = ClientView((0., 4., 0.), 0., 0.)
        down = ClientView(view.feet, 0., 90.)
        overlap = ClientTarget(4, player_bounds(view.feet))
        passive = ClientTarget(5, overlap.bounds, pickable=False)
        self.assertEqual(self.differential([(view, overlap, 4), (view, passive, 4),
                                            (down, None, 4), (down, None, None)]),
                         [PickKind.ENTITY, PickKind.MISS, PickKind.BLOCK, PickKind.MISS])
        with self.assertRaises(ValueError):
            self.native.run((Query * 1)(), (Result * 0)())
