# Offline PPO pilot diagnosis

PPO learned timing, planar aiming, spacing, and passive combat in isolated
Minecraft simulator tasks. It failed the scripted Easy gate. The original
Medium pilot also remains a no-go for scaling.

## Why the Medium pilot failed

On the same observation stream, the initial probabilities for Medium's default
attack, travel, and jump choices were .670, .575, and .670. All three checkpoints
shifted probability into other actions, but the default remained the argmax
for all three heads at every scored decision on the fixed and free-running
audit paths. Greedy evaluation therefore executed the same controller even
though the weights and sampled behavior moved.

| Checkpoint | Default attack / travel / jump probability on common path | Sampled entropy (nats) | Sampled tap / forward / backward / jump per decision | Wins / losses / timeouts | Mean terminal reward |
|---|---|---:|---|---|---:|
| Initial | .670 / .575 / .670 | 2.876 | .182 / .707 / .138 / .174 | 2 / 36 / 10 | −.729 |
| 204 | .536 / .417 / .564 | 3.298 | .269 / .563 / .190 / .274 | 0 / 20 / 28 | −.475 |
| 519 | .645 / .563 / .579 | 3.039 | .189 / .683 / .141 / .221 | 6 / 20 / 22 | −.338 |
| 871 | .560 / .431 / .435 | 3.363 | .278 / .601 / .188 / .361 | 0 / 28 / 20 | −.625 |

The table uses 24 new mirrored scenario pairs for sampled performance and six
pairs for the common-path probability comparison. Greedy ran separately on the
24 pairs and finished 26–22 for every checkpoint, including initialization.
Under sampling, all three trained policies improved terminal utility relative
to the initial sampler, primarily by replacing losses with timeouts. A timeout
costs −0.1 while a loss costs −1. Sampled damage dealt was 14.47 HP initially
and 10.80, 14.27, and 11.67 HP after training. The taper removed the damage
reward late in the pilot. Those measurements explain why a better return can
coexist with unchanged greedy play and inconsistent win gains. The audit did
not independently vary the entropy coefficient, default bias, or timeout
reward.

The original runs saved weights and evaluation results. They did not save
gradient traces, so the optimizer comparison reproduces the original first
four updates and runs one fresh-Adam diagnostic update on a copy of each final
checkpoint. The checkpoint probes use zero damage shaping, as at the end of the
pilot, and never overwrite its weights.

| Diagnostic | First four updates, means by rollout | Final checkpoint probes, means by rollout |
|---|---:|---:|
| Raw advantage mean | −.093 to −.032 | .004 to .026 |
| Raw advantage standard deviation | .100 to .198 | .072 to .131 |
| Total gradient norm before clipping | .083 to .117 | .087 to .155 |
| Actor output weight gradient norm after global gradient clipping | .045 to .058 | .066 to .136 |
| PPO ratios outside the .2 band / actually clipped surrogate samples | 0% / 0% | 0% / 0% |
| Approximate KL | below .00002 | .000080 to .000407 |
| Parameter movement per rollout, L2 | .070 to .125 | .054 to .095 |

First-rollout terminal, dealt and received reward sums were −6.00, +1.203, and
−1.787 across six duels. The three later initial-rollout terminal sums were
−2.10, −2.20, and −2.40. Their damage components remained positive for damage
dealt and larger in magnitude for damage received. Final probes had terminal
sums of −2.40, −1.30 and +0.70 across their respective rollouts, with zero
diagnostic damage shaping. PPO produced finite advantages and working actor
gradients. The measurements provide no sign that ratio clipping blocked
updates.

## Action wiring and expressivity

The scheduler regression forces tap, skip, forward, reverse, and jump through
the normal client callback. Tap produced an admitted, accepted server attack,
skip sent no attack, forward and reverse changed Z in opposite directions, and
jump raised the player's feet. The residual controller still delegates mouse,
strafe and sprint to Medium. Its default travel and click-timing branches
inherit Medium's internal click plan, which can release forward or reset the
reference click timer even if the learned attack branch skips that tap.
Forcing a learned action reaches the intended channel. The default branches
still couple learned behavior to reference actions that may never execute.

Twelve fixed controllers using the identical residual action options were
ranked on 12 separate calibration pairs. The selected rule uses client-visible
body-yaw geometry to tap, holds forward and permits jump reset. It then won
78 of 80 held-out duels versus Medium. The all-default scripted baseline won
28 of 80 on the same cases, a paired gain of 62.5 points with a 95% bootstrap
interval of 45.0 to 77.5 points. The rule uses observable geometry and
demonstrates expressivity of the action options. It does not establish that
the pilot network can recover the rule from its existing features or reward.

## Learning sanity tests

The task configuration fixed the absolute thresholds, minimum gains and
episode horizons before training. Each task used 96 distinct held-out seeds
with uniform random actions, a control-specific script, and the initial
network in both greedy and sampled modes. Checkpoint decisions used different
development seeds. The first five tasks started with random weights. Easy
started from the learned passive-duel checkpoint. All tasks used the same
body-yaw scheduler and recurrent PPO core at zero transport delay. The
diagnostic curricula use short scenarios and denser rewards. They model
planar yaw, forward/reverse and one tap, with pitch, sprint, strafe and jump
fixed during these tasks.

| Task and success criterion | Gate and gain over random | Uniform random | Scripted | Initial greedy / sampled | Trained greedy / sampled |
|---|---:|---:|---:|---:|---:|
| Aligned stationary target, first accepted hit in exactly one tap within 19 ticks | 90%, +45 pt | 0.0% | 100.0% | 0.0% / 0.0% | **100.0%** / 60.4% |
| Stationary aim, accepted hit in at most three taps within 26 ticks | 85%, +40 pt | 11.5% | 100.0% | 0.0% / 18.8% | **97.9% / 91.7%** |
| Moving aim, accepted hit in at most three taps within 30 ticks | 75%, +35 pt | 4.2% | 100.0% | 0.0% / 13.5% | **88.5%** / 70.8% |
| Distance control, settle within .25 blocks of 2.6 blocks with forward speed at most .11 blocks/tick for seven of the last ten ticks | 75%, +45 pt | 4.2% | 100.0% | 6.2% / 11.5% | **99.0%** / 38.5% |
| Passive duel, win within 100 ticks | 75%, +40 pt | 0.0% | 100.0% | 0.0% / 0.0% | **99.0% / 100.0%** |
| Easy duel, win within 100 ticks | 55%, +40 pt | 1.0% | 54.2% | 0.0% / 0.0% | 6.2% / 6.2% |

Bold outcomes passed both criteria. The timing task varied pre-existing
hurt resistance and exposed only client-visible hurt animation to the
policy. All 96 greedy episodes hit with a single press. The sampled timing
policy averaged 1.49 taps. The passive greedy policy averaged 82.9 ticks
to termination versus 24.4 for the script. Its 99% win rate is a learning
check, with a substantial efficiency gap. On Easy, the trained greedy
policy dealt 4.13 HP and received 19.08 HP on average. The scripted
controller dealt 17.83 and received 17.25. Winning against passive targets
does not establish that the controller can handle incoming knockback or
fight an active opponent consistently.

## Throughput and next architecture

The completed sanity suite trained on 312,667 server ticks. Profiled training
took 76.2 seconds, approximately 4,100 server ticks per second on one CPU
thread. The initial runner attempt stopped on a duplicated progress field
after about six seconds. The corrected suite took about two minutes including
evaluation and optimizer diagnostics. The additional final-checkpoint probes
took about two seconds. Total training stayed well under ten minutes.

| Profiled section | Seconds | Share of profiled training |
|---|---:|---:|
| Simulator and opponent step | 48.02 | 63.0% |
| Client observation construction and feature encoding | 1.09 | 1.4% |
| Policy inference, sampling and action adaptation | 21.28 | 27.9% |
| PPO rollout packing and updates | 5.85 | 7.7% |
| Evaluation, timed separately | 38.19 | — |

The next training architecture should use direct observation-only action
heads with no virtual scripted-click state. Retain separate aim, movement
and tap heads and seed them with component practice or a verified
observation-only scripted prior. Introduce retaliating opponents in stages
between stationary passive and fully active Easy. To test loss avoidance,
keep an explicit damage differential signal during promotion and predeclare
a timeout penalty and win-rate gate. Evaluate greedy and sampled policies
on the same held-out pairs. Keep the measured Easy gate open before moving
to Medium again.

For throughput, interleave independently seeded duels and batch policy
inference across active client decisions. Use CPU workers for the simulator
and independent evaluation episodes if rollout throughput becomes limiting.
Preserve a duel's causal ordering and per-player recurrent state. PPO
optimization and feature packing are already small shares of the training
time. This profile supports trying rollout batching before any compiled
rewrite.

## Reproduction

From the same Python 3.12 and PyTorch 2.9.1 environment used by the pilot:

```sh
out/rl-venv/bin/python -B -m learning.pilot_audit
out/rl-venv/bin/python -B -m learning.sanity out/rl-sanity-rerun
out/rl-venv/bin/python -B -m learning.pilot_audit --late-updates
```

Use a fresh sanity output directory. Local evidence for this run is in
`out/rl-pilot-audit.jsonl`, `out/rl-pilot-audit-late.jsonl`, and
`out/rl-sanity-final/` with per-seed case outcomes and weights. The tests
used simulator observations only. The existing timing and opponent-tracking
limits still apply to extrapolation outside these simpler tasks. See
[simulator fidelity results](DUEL-FIDELITY-RESULTS.md).
