import unittest

from diagnostics.combat_analysis import attacks, classify, combos, match_sends


class CombatAnalysisTests(unittest.TestCase):
    def test_two_handlers_keep_fresh_override_and_wire_distinct(self):
        rows = []
        for resistance, incoming, accepted in ((0, 8, True), (19, 12, True), (19, 8, False)):
            state = dict(id=2, resistance=resistance, max_resistance=20, last_damage=8)
            rows.extend([
                dict(type="attack_begin", player=1, target=2),
                dict(type="damage_begin", attacker=1, player=2, incoming=incoming, states=[state]),
                dict(type="damage_end", attacker=1, player=2, accepted=accepted),
            ])
            if resistance == 0:
                rows.append(dict(type="velocity_send", player=2, target=2))
            rows.append(dict(type="attack_end", player=1, target=2))
        hits = list(attacks(rows))
        self.assertEqual([classify(b, e) for _, b, e, _, _ in hits], ["fresh", "override", "rejected"])
        self.assertEqual([len(w) for _, _, _, w, _ in hits], [1, 0, 0])
        with self.assertRaisesRegex(ValueError, "incomplete"):
            list(attacks(rows[:-1]))

    def test_ambiguous_send_remains_unpaired(self):
        handlers = [dict(ms=10), dict(ms=500)]
        sends = [dict(ms=8, seq=0), dict(ms=9, seq=1), dict(ms=497, seq=2)]
        match_sends(handlers, sends)
        self.assertNotIn("client_seq", handlers[0])
        self.assertEqual(handlers[1]["client_seq"], 2)

    def test_combo_cutoff_and_counter(self):
        events = [dict(actor=side, tick=tick) for side, tick in
                  (("human", 1), ("human", 11), ("bot", 15), ("bot", 31))]
        self.assertEqual([(r["hits"], r["end"]) for r in combos(events, 15)],
                         [(2, "counter_hit"), (1, "gap"), (1, "round_end")])
