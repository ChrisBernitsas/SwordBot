# Bounded flat-ground PPO curriculum

## Fixed rule

The 78/80 result used Medium's two-client-tick observation history, aim noise, capped and quantized turns, sprint key, and randomized strafe. It replaced three choices.

1. After computing the turn, tap if the body-yaw/pitch ray picks the opponent in the current applied client view. Use the Survival picker over the flat floor and the normal scheduler click path. Tap at most once per client tick. The controller ignores the visible opponent hurt animation and has no tap cooldown beyond the client tick.
2. Hold forward throughout the bout, including taps.
3. Hold jump when the local player is grounded and its displayed hurt timer is at least 8.

The original mirror-paired test reproduced 78/80 wins, 39/40 in each seat. All 5,896 taps generated normal attack requests. The server admitted 5,854 and accepted damage on 1,026. The controller sees applied client snapshots and its own state. It cannot read the server hitbox, future packets, authoritative hurt resistance or attack results. The server independently applies admission, hurt resistance and knockback.

Fresh mirrored ablations against Medium, on 48 matches per row and column:

| Tap rule | Medium movement | Add jump | Hold W | Hold W and jump |
|---|---:|---:|---:|---:|
| Medium | 28 | 30 | 6 | 12 |
| Geometry and visible hurt ≤1 | 38 | 38 | 32 | 38 |
| Geometry each tick | 48 | 46 | 46 | 46 |

The visible-hurt row also drops Medium's two-tick cooldown and switches to post-turn body aim. The comparison between the last two rows isolates the visible-hurt filter. Clicking while the animation is active can catch the first eligible server tick despite observation and transport delays. The same tap can also trigger local sprint prediction on a rejected attack. The ablation shows their joint combat effect and does not isolate the contribution of local sprint prediction. Holding W alone disrupts the W-tap strategy and hurt-gated attack cadence in this matchup. Neither holding W nor jump reset was necessary for the large improvement.

Fresh layout/style tests used 24 pairs per row. Each pair swaps seats, carrying geometry, clock phases, link delays and random streams with each logical player.

| Opponent and scenario | Wins / 48 | Seat wins |
|---|---:|---:|
| Easy, RTT 0–75 ms | 48 | 24 / 24 |
| Medium, RTT 0–75 ms | 46 | 23 / 23 |
| Hard, RTT 0–75 ms | 46 | 23 / 23 |
| Max, RTT 0–75 ms | 40 | 20 / 20 |
| Present-pose counter, with visible-hurt gating and sprint pursuit | 46 | 23 / 23 |
| Same fixed rule with an independent aim seed | 28 | 14 / 14 |
| Medium, zero transport latency | 48 | 24 / 24 |
| Medium, RTT 0–150 ms | 48 | 24 / 24 |
| Medium, 1.1–3 block opening separation, ±45° aim | 48 | 24 / 24 |
| Medium, 5.6–8 block opening separation, ±80° aim | 44 | 22 / 22 |
| Medium, stock head-yaw picker for both sides | 40 | 20 / 20 |

A separate cadence sweep against Medium held every other part of the rule fixed. Minimum intervals of 1, 2, 3, 5 and 8 client ticks yielded 48, 44, 40, 32 and 18 wins out of 48, respectively. Across the first three cadences the totals were close at 602, 588 and 602 damage events, while damage received rose from 13.03 to 14.63 to 16.23 HP. The click rate changes the fight even when the total number of hits dealt stays similar.

The cross-style results support using the rule as a strong flat-ground sparring benchmark. Its aim and pursuit can provide imitation examples, but cloning all its actions would reward high click volume and inherit Medium's randomized lateral motion. In the reproduction, only 17.4% of taps dealt damage. Use the rule to benchmark learnt timing and as a candidate for selective imitation after checking whether the intended input cadence is feasible. The current run uses an aim-only bootstrap from synthetic visible poses, with no fixed-rule attack, movement or jump labels.

Each scheduled tick can pick using post-turn angles before draining an attack tap. The high, perfectly synchronized tap cadence and the replay-measured opponent position errors may amplify the advantage. Real input arrival, cache timing and target interpolation can break the 5,896-for-5,896 targeting result. There is no live win-rate evidence or public-server claim. The built local bot JAR adds **Fixed rule** after Max in the N-key cycle. Its Java rule uses current client entity fields, an analytic ray prefilter and the ordinary game click queue. Game picking still decides the attack. Exact flat-floor picker and cache parity between the simulator and the real client, client launch and human comparison remain unverified. See [local setup](SETUP.md).

Reproduce with:

```sh
python3 -B -m learning.fixed_rule_audit > out/rl-fixed-rule-audit.jsonl
```

## Learning protocol

- Flat ground, full unenchanted diamond armor and diamond sword, 20 HP, 360 server ticks, body-yaw targeting, and at most one attack tap per client tick. Training randomizes approach at 2.6–6 blocks, initial yaw offsets of ±40°, slot assignment, independent clocks, directional transport and per-link jitter with nominal RTT 0–75 ms. No blocking or item switching in this run.
- A 32-unit MLP/GRU consumes 30 features from the applied local/opponent observation and previous decoded action. The seven independent heads select mouse yaw and pitch counts, longitudinal and lateral keys, jump, sprint and tap. Mouse steps are 0.15°, capped at ±27° yaw and ±10.8° pitch per input. There is no scripted fallback, attack mask, hidden click clock, authoritative observation or evaluator seed in the policy. The bootstrap pretrains only mouse labels from stationary synthetic client poses with varied aim errors. PPO controls all heads afterward.
- Use undiscounted episodic returns. Award +1 for a win and −1 for a loss or timeout. Award 0.30 per full enemy health bar depleted and subtract 0.30 per own health bar lost, incrementally. On any failure, charge the remaining own health at settlement. Thus with the same damage dealt, losing and timing out have identical total return, regardless of when and how much own damage occurred. Premature death forfeits chances to deal damage or win. Training also uses changes in a bounded aim/spacing potential from client observations. The potential returns to zero on every terminal transition, so it cannot be farmed by stalling or circling. Evaluation logs the task reward without this potential.
- Train against Passive, Limited (stationary, slow shots), Retaliation (pursuit and faster taps), then the original scripted Easy. Reserve 20% of bouts for uniform rehearsal of previously passed stages. Review retention during promotion and on the held-out suite. Counterstep, with spacing and lateral motion, is held out.
- Dev gates require both greedy and sampled policies to meet the win floor and timeout ceiling on 48 games per mode and stage, with repeated seed pairs and swapped seats.

| Stage | Win floor | Timeout ceiling |
|---|---:|---:|
| Passive | 90% | 10% |
| Limited | 75% | 15% |
| Retaliation | 65% | 20% |
| Easy | 55% | 20% |

The final Easy gate also requires the same thresholds on 96 distinct games per mode. Report the other final behaviors and high-latency Easy on 32 games per mode each. The runner never trains against Medium. There is one model seed, so a pass warrants replication before scaling. A failure with seven development checks without a 2.5-point improvement in the weaker-mode score stops the run. The score combines wins, timeouts and damage margin. A budget stop before stagnation leaves the learning curve available to distinguish continued progress from plateau.

## Execution and throughput

The batch collector suspends independent duels only at the existing client input boundary, then runs one inference over their ready observations. Each duel resumes its own causal schedule and physics unchanged. Greedy batches of 1 and 12 produced identical match records on 32 mirrored Easy matches. In one Apple M4 comparison, batch 12 reduced inference from 0.47 s to 0.07 s and increased total throughput from about 3,456 to 4,551 server ticks/s. A short training smoke update collected and optimized about 4,104 ticks/s. In that update the simulator used 78% of wall time, inference used 8%, PPO 7%, and feature generation plus action decoding 7%. These are short benchmarks. If a later run needs more throughput, profile real updates before adding independent simulator workers.

The process uses one CPU inference thread, reserves up to 100 seconds for final evaluation, and limits total run time to 30 minutes including evaluation. Run a short pipeline smoke check with:

```sh
out/rl-venv/bin/python -B -m learning.curriculum out/rl-curriculum-smoke-new --seconds 60 --smoke
```

Launch a fresh detached run from the repository:

```sh
nohup out/rl-venv/bin/python -B -m learning.curriculum out/rl-curriculum-v1 --seconds 1800 > out/rl-curriculum-v1.log 2>&1 < /dev/null &
```

Check progress with `tail -n 10 out/rl-curriculum-v1/progress.jsonl`. The run stores a manifest, update and evaluation curves, checkpoints at regular development checks, per-stage best checkpoints, the last update, and the selected checkpoint with its original tick count. It retains raw paired held-out results locally. The `complete` record shows why the run stopped and whether Easy cleared both gates. `progress.jsonl` records greedy and sampled wins, timeouts, damage, targeting, executed action distributions, phase timings and PPO diagnostics. Evaluate the completed run before changing the curriculum or increasing compute.

The [completed-run diagnosis](RL-CURRICULUM-DIAGNOSIS.md) reports checkpoint progression, action ablations, throughput and the client-sprint-prediction experiment.
