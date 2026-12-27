import unittest

from learning.action_space import Travel


class TravelTests(unittest.TestCase):
    def test_all_planar_controls_available_for_one_tick(self):
        travel = Travel()
        for planar in range(9):
            self.assertEqual(travel.apply(planar * 2), divmod(planar, 3))
            self.assertEqual(travel.remaining, 0)

    def test_three_tick_command_expires_and_allows_one_tick_w_release(self):
        travel = Travel()
        self.assertEqual(travel.apply(7), (1, 0))
        self.assertEqual(travel.apply(0), (1, 0))
        self.assertEqual(travel.apply(0), (1, 0))
        self.assertEqual(travel.apply(0), (0, 0))
        self.assertEqual(travel.apply(6), (1, 0))
