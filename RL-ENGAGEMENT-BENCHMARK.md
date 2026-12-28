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

The development checks moved the jump cue earlier because the initial opponent usually finished its jump attempt after the learner had made contact. The final jump rule was then frozen for the held-out run. The four development result streams reproduced byte-for-byte in a second process. The held-out run is preserved in `out/engagement-heldout-v1/`.

## Held-out results

Cells are policy wins. The suite used 24 duels per new style at each of the close and long distances, 48 at 7–10 blocks, and 32 per retention style.

| Policy | Retreat close / 7–10 / long | OpeningCrit close / 7–10 / long | Grounded close / 7–10 / long | Max / Fixed / Counterstep |
|---|---:|---:|---:|---:|
| v3 greedy | 24 / 48 / 24 | 10 / 10 / 10 | 2 / 12 / 6 | 30 / 24 / 32 |
| v3 sampled | 22 / 42 / 19 | 9 / 20 / 13 | 11 / 23 / 8 | 31 / 22 / 30 |
| v4 greedy | 24 / 46 / 22 | 22 / 14 / 10 | 8 / 18 / 12 | 30 / 24 / 32 |
| v4 sampled | 20 / 34 / 20 | 14 / 17 / 4 | 12 / 23 / 6 | 29 / 24 / 29 |

At 7–10 blocks the critical opponent landed the first accepted hit as a critical in 26, 27, 16 and 22 of 48 duels in table order. The grounded opponent had zero such openers. Across the 192 matched scenarios, the policy won 36 cases against OpeningCrit that it lost against Grounded, and lost 51 that it won against Grounded. Both approaches exposed weaknesses. In the hardest range, 12–16 blocks, sampled v4 won just 4/24 against OpeningCrit and 6/24 against Grounded. Close-range evaluation against Max, Fixed, and Counterstep still shows strong trading. The retreating style's eventual return and inability to attack from outside reach give all four policies opportunities to win by trading.

### Pursuit and re-entry at 7–10 blocks

| Policy | Retreat wins | Timeouts | Inward movement on flee ticks | Individual gap closure | Re-entry aim recovery | Re-entry HP dealt / received per window | Median packet horizontal dealt / received |
|---|---:|---:|---:|---:|---:|---:|---:|
| v3 greedy | 48/48 | 0 | 88.1% | 1.7% | 340/340 | 1.57 / 1.59 | .881 / .874 |
| v3 sampled | 42/48 | 6 | 69.0% | 1.4% | 406/406 | 1.57 / 1.59 | .882 / .877 |
| v4 greedy | 46/48 | 2 | 81.1% | 1.7% | 26/332 | 1.57 / 1.59 | .890 / .878 |
| v4 sampled | 34/48 | 14 | 67.7% | 1.0% | 38/379 | 1.50 / 1.60 | .886 / .882 |

Inward movement exceeds 0.05 projected blocks/tick. Individual gap closure exceeds 0.02 blocks/tick. There were **zero sustained closures in 2,139 five-tick windows** at 7–10 blocks. Both players can sprint at comparable speeds on this flat arena. The data show failed closure against this exit behavior, and win rate substantially overstates pursuit. The median completed return to range was 11–12 server ticks after the opponent turned back. Re-entry aim recovery uses the three-decision aim band before return to range, and includes attempted returns that never reached that range. Its low v4 rate coexists with near-even short trades. The median packet vertical component was 0.461 blocks/tick in both directions for all four arms. This measurement does not estimate post-hit displacement or identify a special knockback technique.

### Aim, range and starting state

These metrics pool the three new styles at 7–10 blocks.

| Policy | Median decisions until opening aim recovery | Level, ≥6-block aim pitched at least 15° up | Out-of-range taps | Taps producing an attack packet |
|---|---:|---:|---:|---:|
| v3 greedy | 3 | 0/2,376 | 37% | 58% |
| v3 sampled | 3 | 0/3,334 | 43% | 47% |
| v4 greedy | 13 | 960/2,190 (44%) | 30% | 62% |
| v4 sampled | 19 | 2,520/3,517 (72%) | 39% | 49% |

All arms eventually reached the opening aim criterion in all 144 primary-band duels. The v4 upward behavior reproduced offline. It delayed geometric aim recovery even where eventual trading won. For v4 greedy, median aim recovery was 3, 17 and 16 decisions at ±15°, ±60° and ±110° facing envelopes. Sampled v4 needed about 19 decisions in all three, so the briefest facing offsets alone did not resolve the problem. Its wins were 19/36 from still starts, 19/36 with both moving in, 14/36 when offset while the rival moved away, and 22/36 with only the learner moving inward. These are descriptive slices over different seeds with other settings varied. They do not isolate a causal momentum or facing effect.

## Next training configuration

Start a **bounded** comparison from v3 in sampled mode. It had better sampled wide-range results and fast aim recovery. Keep v4 greedy as a frozen close-range control and v4 sampled as the pitch regression case. Retain the feed-forward encoder, recent executed actions and independent per-tick heads. Use 50% starts at 7–10 blocks, 30% at 2.6–6, and 20% at 12–16, with mirrored positions, independent yaw and momentum, and independently drawn lower-weighted latency up to 150 ms. Keep the existing reward for the first comparison so that the effect of scenario coverage is measurable.

Give the policy comparably frequent practice against the grounded and critical approaches, varied retreat timing and exit speed, and established close-range opponents. Include retreat variants that stay out longer or turn across the learner's path, and scenarios where closure is physically available. Keep Counterstep and new critical/retreat variants held out. Score improvement over v3 sampled on aim recovery, avoidable out-of-range taps, re-entry damage, and pursuit in the catchable subset. Track both evaluation modes and require close-range Max/Fixed retention before increasing budget. Leave sword blocking for the separate input-timing milestone.

The full regression suite passed, as did the four targeted opponent and scenario tests. No model weights were updated.
