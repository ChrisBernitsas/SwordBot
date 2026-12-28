"""Compare frozen V3 with its expanded transplant on paired simulator rollouts."""

from random import Random

import torch

from learning.bedwars_space import OBSERVATION_SIZE, decode
from learning.bedwars_train import History, LOADOUT, WEIGHTS, frozen_weights, transplant
from learning.curriculum_env import Features, HEADS, controls
from learning.engagement_benchmark import rival_for
from learning.pilot_env import scenario
from physics.duel import TargetingYaw


def make_case(seed):
    scheduler, seeds, _ = scenario(seed, bool(seed % 2), 75, TargetingYaw.BODY, half_separation=(3.5, 5.),
                                   yaw_offset=60, loadouts=(LOADOUT, LOADOUT), role_rtt_caps=(35, 150))
    rival = rival_for(("Max", "Fixed", "OpeningCrit")[seed % 3], seeds[1])
    return scheduler, getattr(rival, "act", rival)


@torch.no_grad()
def compare_bout(seed, legacy, expanded, rng):
    legacy_sim, legacy_rival = make_case(seed)
    expanded_sim, expanded_rival = make_case(seed)
    legacy_features, expanded_features = Features(), History()
    older = (0.,) * 7
    decisions = 0
    max_logits = max_value = 0.
    while legacy_sim.duel.outcome is None:
        left, right = legacy_sim.step_inputs(), expanded_sim.step_inputs()
        left_action = right_action = None
        while True:
            try:
                player_tick = left.send(left_action)
            except StopIteration as first:
                try:
                    right.send(right_action)
                except StopIteration as second:
                    assert first.value == second.value
                else:
                    raise AssertionError("expanded clock advanced past the reference")
                break
            assert player_tick == right.send(right_action)
            player, _ = player_tick
            obs, expanded_obs = legacy_sim.observe(player), expanded_sim.observe(player)
            assert obs == expanded_obs
            if player != seed % 2:
                left_action, right_action = legacy_rival(obs), expanded_rival(expanded_obs)
                continue
            original = legacy_features.encode(obs)
            extended = expanded_features.encode(expanded_obs)
            values = (*original, *older, 0.)
            older = original[-7:]
            assert values == (*extended[:30], *extended[OBSERVATION_SIZE:])
            logits, value, _ = legacy(torch.tensor(values), None)
            expanded_logits, expanded_value, _ = expanded(torch.tensor(extended), None)
            comparable = expanded_logits[:sum(HEADS)]
            torch.testing.assert_close(logits, comparable)
            torch.testing.assert_close(value, expanded_value)
            max_logits = max(max_logits, (logits - comparable).abs().max().item())
            max_value = max(max_value, abs((value - expanded_value).item()))
            heads = logits.split(HEADS)
            assert [head.argmax().item() for head in heads] == [head.argmax().item() for head in comparable.split(HEADS)]
            if seed % 2:
                choices = tuple(min(len(h) - 1, int(torch.searchsorted(h.softmax(-1).cumsum(-1), rng.random())))
                                for h in heads)
            else:
                choices = tuple(h.argmax().item() for h in heads)
            left_action, right_action = controls(obs, choices), decode(expanded_obs, (*choices, 0, 0))
            legacy_features.last_action = choices
            expanded_features.record((*choices, 0, 0))
            decisions += 1
    return decisions, max_logits, max_value


def main():
    torch.set_num_threads(1)
    checkpoint = torch.load(frozen_weights("v3", WEIGHTS), weights_only=True, map_location="cpu")
    legacy, expanded = transplant(checkpoint)
    rng = Random(71981)
    num, logits, value = zip(*(compare_bout(seed, legacy, expanded, rng) for seed in range(71981, 72005)))
    print(f"24 paired bouts, {sum(num)} matching decisions, maximum logit error {max(logits):.8g}, "
          f"maximum value error {max(value):.8g}")


if __name__ == "__main__":
    main()
