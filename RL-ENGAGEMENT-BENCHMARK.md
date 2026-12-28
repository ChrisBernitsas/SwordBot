# Frozen v3/v4 engagement benchmark

This offline suite follows the [managed live evaluation](MANAGED-RL-COMBAT-RESULTS.md). The two selected checkpoints are copied byte-for-byte into `out/engagement-baselines/` and checked against pinned SHA-256 hashes before inference. The weights, action history, action bins, temperatures, body-yaw targeting, and single tap limit match the live policies. Each run writes the precise seed range and checkpoint hashes alongside the raw per-duel rows and cell summaries.

## Protocol

- Test both greedy and sampled v3 and v4. The evaluation uses new development and held-out seed sets. Each scenario is paired across opponent styles and both player slots. Each physical role keeps its own geometry, nominal RTT, directional transport and clock when the slots swap.
- The primary band is **7–10 blocks** with 24 mirrored pairs per style. Keep **2.6–6** and **12–16** blocks with 12 pairs each. Cycle independent starting facing offsets through ±15°, ±60° and ±110°. Cycle four controlled, grounded momentum conditions: still, both moving inward at 0.16 blocks/tick, learner moving sideways at 0.12 while the opponent moves away at 0.16, and learner alone moving inward at 0.16. Randomize independent links under nominal ceilings of 75 or 150 ms; the actual RTTs are recorded.
- **Retreat** trades briefly, turns and sprints out on a seeded lateral exit, then selects when to re-enter based on distance, visible pace and an upper retreat duration. **OpeningCrit** attempts a single opening jump and waits for a descending pick before its first tap, with a grounded fallback after landing. **Grounded** uses the same approach aim and general attack rules and taps at the first pick. The jump and its deliberate tap delay are one combined opponent behavior. Neither new style changes the physics or sees the learner's hidden state.
- **Max, Fixed and Counterstep** remain close-range controls on 16 mirrored pairs each, with the old starting band, zero initial horizontal motion, ±40° facing and at most 75 ms nominal RTT. Every duel uses the same diamond kit and 360-server-tick limit.
- The opening-aim metric is the decision count to the third consecutive post-turn aim within 15° yaw and 8° pitch of the visible reference bearing. It measures tracking, while the real client picker and attack packets measure targeting. Out-of-range taps use a conservative visible horizontal gap greater than 3.6 blocks. A separate no-pick counter includes aim misses.
- Pursuit is scored on server ticks during a retreat when the last gap is at least four blocks and opponent outward motion exceeds 0.05 blocks/tick along the prior line of centers. Nonoverlapping blocks of five consecutive qualifying ticks score closure at 0.15 blocks or more. Re-entry is tagged on the first server tick with a gap of at most 3.4 blocks after the opponent switches to re-entry. Re-entry damage and packet knockback cover that tick and the following nine ticks. Packet velocity measures the transmitted impulse, independently of the resulting displacement.
- The development split exercises the controllers and metrics with four pairs per cell. The held-out split comprises 1,536 duels. This is a frozen-policy diagnostic, with no optimization or mechanics changes.

```sh
out/rl-venv/bin/python -B -m learning.engagement_benchmark out/engagement-dev --split dev
out/rl-venv/bin/python -B -m learning.engagement_benchmark out/engagement-heldout
```
