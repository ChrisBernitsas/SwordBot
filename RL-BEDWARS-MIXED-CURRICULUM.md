# Staged mixed-opponent Bedwars curriculum

This is the offline specification and implementation review after the [eight-worker overnight run](RL-BEDWARS-OVERNIGHT-MP-RESULTS.md). Frozen V3 remains the close-trading reference. `checkpoint-008254.pt` at 36,061,824 ticks is the separate approach specialist. The historical opponent loader verifies their full SHA-256 digests before use. No checkpoint was promoted, retrained or overwritten.

## Stage 1. Scenario and reward audit

Replaying the scenario RNG through all 761,178 archived duels reproduced the final saved RNG state exactly. The old sampler generated 45,782 mixed-gear close starts, 418,488 approaches, 114,209 long starts and 182,699 rehearsals. Every rehearsal used full diamond, diamond swords and 20 HP on both players, with close starts and Max or Fixed only. Every other scenario used leather helmets and chestplates plus randomized leggings and boots, swords and HP.

- Full diamond occurred in 24.0% of all bouts, 80.0% of all physical close starts and 0% of approaches or long starts.
- 91,254 of 173,191 Max bouts and 91,445 of 174,008 Fixed bouts used the special rehearsal kit. None of the five other styles used it.
- Full diamond therefore identified a whole training recipe, including short distance, full health and opponent family. The prior armor-feature intervention recovered 42/48 greedy wins from 0/48 with unchanged physical equipment. Together these results justify removing equipment as a rehearsal label. They do not identify which training variable caused PPO to choose stalling.

### Candidate objective

For the archived reward, a failure has undiscounted return `−1 − 0.015 × starting own HP + 0.015 × damage dealt`. The unspent HP charge makes waiting for a timeout comparable to losing on that undiscounted metric. PPO applied `gamma=0.995` per learner decision. With 20 starting HP, zero damage dealt, and damage taken only at death, a loss on decision 100 scores **−0.791**, while a loss or untouched timeout on decision 360 scores **−0.215**. Holding the ending fixed and delaying it changes the ranking. Earlier damage and exact client decision counts affect the numbers in real rollouts.

The new default candidate is `gamma=1` and terminal `+1` for a win, `−1` for loss or timeout, with zero ordinary reward. Every failure trajectory has the same true return regardless of its duration or chip damage. This removes the incentive to delay a loss and avoids an extra penalty that would make losing immediately preferable to timing out. It leaves fighting valuable when it increases the chance of a win. An optional comparison adds the difference of a small HP-margin potential, scaled by 0.08 of combined starting HP, with zero potential at the start and end. Its increments telescope away at gamma 1. Individual exchanges do not change an episode's objective. The implementation exports `REWARD_GAMMA`; any future mixed PPO launcher must use it. The archived launcher retains its original objective.

Deterministic tests cover fast and delayed losses, low- and high-damage timeouts, and wins for both candidates. The collection smoke checks the episode total and sum of per-decision rewards. Approximate values, GAE, finite sampling and entropy regularization can still create practical biases. Their effects need a controlled learning comparison after review.

## Stage 2. Population and historical rehearsal

The archived Max W-release does work from a real sprint latch when the client pick agrees. In a scheduled control it emitted C02 before sprint-stop C0B and the server hit retained its sprint bonus. Under body-yaw targeting a stale aligned head yaw can also make legacy Max request a click and release forward on a current-body miss. That control emitted the sprint stop without an attack packet. Legacy Fixed keeps forward by default. With its forward override disabled, geometry-based taps can still diverge from the internal Medium trigger that controls the W release. The tests reproduce both cases independently. Legacy Python/Java controllers and benchmark definitions stay available as frozen references.

The new offline `SparringStyle` separates reaction delay for steering, seed-driven aim noise, turn caps and quantization, attack cadence, visible hurt threshold, movement, sprint, timed forward release, lateral cadence, spacing, jump reset, critical opener, distant sprint jumping, retreat/re-entry and sword use. Its W release is tied to its own body-yaw-filtered tap request. The scheduler and server still decide whether that tap reaches or damages a player. A release lasts the configured number of decisions before forward can restart. The block controller attacks before starting use, maintains the hold for a bounded interval, and releases on a separate dispatch from the next attack. It consumes only each opponent's delayed client view. Reaction delay affects aiming and movement. The current visible hitbox still decides the tap prefilter.

| Training style | Distinct behavior |
|---|---|
| Rush | Delayed noisy pursuit with sprint jumps at range |
| Reset | Timed forward releases, alternating strafe and hurt-triggered jump resets |
| Critical | Descending opening attacks, strafe and slower tap cadence |
| Reentry | Short trade, disengagement and renewed approach |
| Spacing | Backs up below the band, moves in above it, strafes and resets sprint |
| BlockTrade | Attacks into a timed sword hold and reacts to a new hurt edge |

The three held-out compositions are ResetSpacing, CriticalReentry and JumpBlockRush. Controlled tests exercised each named style across four starting gaps. They verified actual sprint stop/start packets, sprinting takeoffs, landed criticals, hurt-time takeoffs, retreat, and use/release where configured. Separate tests checked backing and lateral changes, reaction delay and aim noise, attack-before-use and an incoming iron hit reduced from 7 to 4 HP. This is offline mechanical and activation evidence.

### Episode mixture

- **65% new scripts**, evenly sampled across the six training styles.
- **15% historical opponents**, evenly split between frozen sampled V3 and the approach specialist. The legacy model has its seven original actions. The specialist uses its nine practiced actions. Both are observation-only and seeded per duel.
- **20% dedicated close rehearsal**, alternating legacy Max and Fixed in expectation. Armor, swords, HP and latency use the same independent draws as the other strata. This preserves the close-range objective without giving rehearsal a kit signature.

Outside dedicated rehearsal, distance weights are 15% close, 70% 7–10 blocks and 15% 12–16 blocks. Each role independently draws a mixed kit or full diamond with 65%/35% probability. The mixed kit uses one of 16 leather-top combinations. Swords are independently wood, stone, iron or diamond, and actual starting health is independently sampled from 12–20 HP. The scenario keeps geometry, client clocks, role latency and opponent randomness reproducible. A 20,000-job dry sample gave 64.96% scripted, 14.97% historical and 20.08% rehearsal. Full-diamond frequency was 34.6–36.3% across roles and strata.

The documented mix is consumable by the existing serial and process-pool collection paths. A six-fight test loaded the hash-verified reference models, exercised both historical opponents plus four scripted variants, and compared trajectories and rewards exactly across one and two rollout workers. No PPO update was run. Existing simulator damage, inventory and packet mechanics are unchanged. Enchantments remain disabled.

## Stage 3. Evaluation design and selective retention

The final evaluation holds out Counterstep and the three novel scripted compositions on disjoint seeds. For each style and inference mode it uses two mirrored seed pairs in every cell of **3 ranges × 4 ordered armor-role pairs × 4 latency regimes**, for 192 duels per style. Latency is drawn from actual role-specific RTT ranges in milliseconds. The regimes cover both-low 0–25, 0–30 versus 80–130, the reverse, and 55–100 versus 95–150. The mirror swaps player seat while keeping each role's kit, health and clock. Each final suite also includes 128 conventional full-diamond/diamond-sword/20-HP anchors per legacy Max, Fixed and Counterstep, for **1,152 duels per inference mode**. An independent development bank uses familiar opponents. Individual crossed cells start with four duels and are diagnostic. Use larger pooled paired intervals for promotion, and expand any suspect subgroup before claiming a precise effect.

Report wins, timeouts, HP margin, first engagement, and sustained retreat closure separately by range, armor pair and latency. Also track realized block time, forward input, valid attacks and combo interruptions. Keep the final seed bank out of model selection and teacher filtering. Use anchored greedy and sampled noninferiority to V3 plus approach improvement on new combinations before any promotion.

The [bounded matched reward study](RL-BEDWARS-REWARD-STUDY.md) completed the reward comparison and proposes the first league pilot. The staged retention plan remains:

1. Compare terminal-only against terminal plus the small potential on matched short budgets and fresh training seeds. Evaluate V3 and the specialist separately at initialization. Use sampled retention, timeout-by-armor and approach metrics early, before the scale where the archived run collapsed.
2. If retention still drifts, try a low-weight, decaying KL loss on **successful context-specific teacher decisions** from a separate training/rehearsal bank. Use V3 in close trades and the specialist on approach and critical-pressure prefixes. Filter for successful engagements and exclude stalled, blind-spam or unproductive blocking windows. The teacher sees the same client state and input history as the student. Outcomes may select training examples and are never included in policy observations.
3. For V3, regularize only shared action heads. Leave sneak and use free. For the specialist, add a new-head retention term only if that behavior independently earns a benefit in its intended context. Schedule the coefficient from development retention and compare with a no-distillation control. Successful policy variation outside the sampled rehearsal windows remains unconstrained by the teacher.

No long-run launcher was wired to this experimental mixture. The changes establish the job generator, observation-only opponents, reward candidate, paired suite and deterministic collection path before running a learning comparison.

## Reproduce the audit

```sh
cd "$HOME/Desktop/Bedwars AI/SwordBot-rollout-mp"
../SwordBot/out/rl-venv/bin/python -B -m learning.bedwars_mixed_audit \
  out/bedwars-overnight-mp-v1 --smoke-workers 2
python3 -B -m unittest discover -s tests -p 'test_mixed_curriculum_physics.py'
```

The audit reads the existing run and references. It produces a small trajectory parity check and no training or replacement weights.
