# Bounded locomotion and memory study

The study crosses independent per-tick movement and joint planar movement with a 32-unit GRU and a two-layer 72/64-unit feed-forward network. All four arms see the same client-visible features and the same two previous executed actions. The comparison adds no authoritative inputs.

The joint head selects any combination of forward/neutral/back and left/neutral/right with a duration of one or three client ticks. The deterministic held ticks contribute no planar likelihood or entropy to PPO. Jump, sprint, yaw, pitch and at most one attack tap remain independent decisions every tick. A one-tick movement choice can release forward and immediately press it again. Picking three ticks commits only the planar keys, so a release cannot preempt an already selected hold. There are no mandatory jump resets, sprint changes, W-taps, hit-selection conditions, or attack masks.

## Protocol set before training

- Seeds 174 and 519 for each of the four arms. Each run uses three 65,000-server-tick phases, rounded up to completed six-duel cohorts. Separate seed streams per phase give comparable scenario prefixes. Match lengths can change how many scenarios are seen.
- Fixed shared opponent mixes step from Passive/Limited to Limited/Retaliation with rehearsal. The abbreviated schedule gives every arm Retaliation exposure even if it has not cleared the production curriculum gates. Easy and Counterstep are evaluation-only. Max and Fixed remain distinct, external opponent styles for a future stage.
- Identical aim-only bootstrap, reward, PPO hyperparameters, one-tap limit, body-yaw targeting and 0–75 ms nominal RTT. Full bouts terminate naturally or at 360 server ticks. No new live experiments.
- Frozen dev seeds, eight mirrored pairs per style and mode at each phase. Select the checkpoint with the best mean weaker-mode score over Limited, Retaliation and Easy. The score combines wins, a timeout penalty and damage margin. Counterstep plays no role in selection.
- Held-out evaluation uses 16 mirrored pairs per style and mode on new seeds. Retaliation requires both modes at ≥65% wins and ≤20% timeouts, and Easy requires both modes at ≥55% wins and ≤20% timeouts. A promising longer-run candidate should improve sampled outcomes without sacrificing both greedy performance and prior skills across the two seeds.
- Total planned work is about 1.56 million training server ticks. Four one-thread workers run concurrently. Each run has a 540-second wall cap including evaluations. Expected wall time on this host is roughly four to eight minutes. A bounded comparison can rank candidates but cannot establish asymptotic performance.

## Results

All eight runs completed **1,588,851 training server ticks** in two waves of four workers, roughly 3.7 minutes wall time including evaluation. Per-run collection and PPO throughput was 3,597–3,850 ticks/s while sharing the machine. Final training totals ranged from 197,376 to 199,310 ticks. Each held-out cell below pools 32 games per model seed, with 64 games per configuration and mode.

| Network and planar control | Passive G/S | Limited G/S | Retaliation G/S | Easy G/S | Counterstep G/S |
|---|---:|---:|---:|---:|---:|
| GRU, independent | 0 / 11 | 0 / 0 | 0 / 0 | 30 / 5 | 0 / 0 |
| GRU, joint 1/3-tick | 32 / 20 | 32 / 3 | 4 / 0 | 30 / 3 | 0 / 0 |
| MLP, independent | 64 / 60 | 64 / 42 | 48 / 7 | 60 / 22 | 48 / 5 |
| MLP, joint 1/3-tick | 64 / 38 | 64 / 9 | 48 / 0 | 64 / 13 | 34 / 0 |

G/S = greedy and sampled wins. Only the seed-519 independent MLP reached both Passive and Limited held-out gates. No checkpoint reached the dual-mode Retaliation or Easy gate. The selected independent MLP's two seeds won 22 and 26 greedy Retaliation bouts and 0 and 7 sampled bouts. Its Counterstep results were 22 and 26 greedy wins and 0 and 5 sampled wins. The tested joint MLP tied it on greedy Retaliation but lost 14/64 greedy Counterstep wins. The paired scenario bootstrap puts that Counterstep change at −21.9 points, with an interval of −40.6 to −3.1 points conditional on these two training seeds.

| Variant and seed | Phase 1 Retaliation G/S | Phase 2 G/S | Phase 3 G/S | Selected phase |
|---|---:|---:|---:|---:|
| GRU independent 174 | 0 / 0 | 0 / 0 | 0 / 0 | 1 |
| GRU independent 519 | 0 / 0 | 0 / 0 | 0 / 0 | 3 |
| GRU joint 174 | 4 / 0 | 10 / 0 | 0 / 0 | 3 |
| GRU joint 519 | 0 / 0 | 0 / 0 | 0 / 0 | 1 |
| MLP independent 174 | 0 / 0 | 6 / 0 | 16 / 0 | 3 |
| MLP independent 519 | 2 / 0 | 4 / 1 | 12 / 1 | 3 |
| MLP joint 174 | 0 / 0 | 14 / 0 | 12 / 0 | 3 |
| MLP joint 519 | 0 / 0 | 10 / 0 | 0 / 0 | 2 |

Development cells use 16 games per seed and mode. The selected phase follows the preregistered three-opponent score, so the best Retaliation-only tally need not be the selected phase. The independent MLP's greedy trajectory was still improving at the last phase. Sampled progress was modest and concentrated in seed 519. The joint MLP showed an earlier greedy peak and later regression in one seed. The MLP advantage applies to these widths, initialization, synthetic aim warm start and short budgets. The models had 8,541–10,145 parameters, so the comparison matches experience and optimizer settings while model size varies slightly. The study changes factorization and commitment together and cannot attribute the joint control result to either one alone.

## Movement probe

The per-update and evaluation logs measure groundedness, near-range decisions, forward release edges, grounded jump requests, jumps near visible hurt, selected commitment duration, executed action histograms, and tap conversion. These are policy outputs and observations. They do not identify deliberate W-taps or successful sprint resets. Against Retaliation, sampled independent MLPs pressed forward on 69% and 71% of inputs compared with almost every greedy input. Sampled jump rates were 29% and 45%. The joint MLPs chose three-tick movement on about 48% of sampled travel decisions, but held forward only about 56% of sampled inputs.

Frozen MLP checkpoints then played 8 fresh mirrored pairs per seed and condition. The probe made learned travel or jump decisions modal while keeping the other heads sampled, with no extra learning.

| Movement variant | Opponent | Fully sampled | Modal jump only | Modal travel only | Modal travel and jump |
|---|---|---:|---:|---:|---:|
| Independent | Retaliation | 2/32 | 1/32 | 15/32 | 27/32 |
| Independent | Counterstep | 1/32 | 0/32 | 16/32 | 27/32 |
| Joint | Retaliation | 0/32 | 0/32 | 5/32 | 16/32 |
| Joint | Counterstep | 0/32 | 0/32 | 12/32 | 14/32 |

For the independent MLP against Retaliation, forcing only the learned travel/jump modes raised average damage dealt from 9.8 to 19.5 HP and tap conversion from 7.3% to 28.1%, with aim, sprint and attack still sampled. This points to coordinated movement as the next training target. Modal overrides were diagnostic interventions. They were not used in training or in the official sampled rates.

## Candidate for a longer run

Carry forward the **feed-forward network with two executed-action frames and independent per-tick controls**. Keep the current PPO reward, batched collection, and responsive aim, tap, sprint and jump heads. Keep the tested joint 1/3-tick variant as an ablation. Start the next short run from trained MLP weights and compare a narrower sampling distribution for travel and jump with the current sampling rule. Train and evaluate the same stochastic policy, including its exact log likelihood in PPO. A short distillation warm start from the model's own greedy decisions is another option. The targets would come from a learned model, so no technique needs to be prescribed.

Keep Passive, Limited, Retaliation and Easy, with Counterstep unseen during training. Add Max and Fixed as separate opponents only after the gates. Use multiple training seeds and fresh mirrored evaluation seeds. A multi-hour run should start only after the revised sampled policy clears Retaliation and Easy while retaining prior skills. The current results identify a candidate and a targeted change. They do not justify allocating that budget to the existing checkpoint.

Checkpoints, learning curves, manifests and paired match rows are under `out/action-study-v1/`. The long run should support restart from an optimizer checkpoint and preserve a fixed evaluation schedule.

```sh
out/rl-venv/bin/python -B -m learning.action_study out/study-example \
  --network mlp --movement independent --seed 174
python3 -B -m learning.action_study_report out/action-study-v1
out/rl-venv/bin/python -B -m learning.action_study_probe out/action-study-v1
```

The regression suite passed all 121 Python tests plus the Java and knockback checks. The refactored collector also exactly reproduced the 32 greedy and 32 sampled legacy Retaliation match records from the previous curriculum.
