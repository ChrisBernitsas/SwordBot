# Pursuit and early retention diagnostics

Frozen v3 remains the baseline. This milestone uses the earlier engagement seeds for a direct-pursuit reference and a paired return ablation. A separate micro-probe compares rehearsal frequency and early checkpoints. It does not repeat the 20-minute continuation.

## Protocol

- The direct controller reads its own applied position, rotation and the visible opponent. It chooses the nearest existing mouse-count bins, pushes forward and sprints when facing within 55° after that turn, and taps only when its post-turn Survival ray picks the opponent. It does not jump or strafe. This is an offline reference controller. It is not a constraint on any learned policy.
- Reuse the original training-style `CatchableRetreat` development cases and final `HeldoutRetreat` and full-speed `Retreat` cases. At 7–10 blocks compare the same scenarios with and without voluntary re-entry. A waiting ablation drops travel and tapping during the scripted retreat phase, then uses the same fighting controller on return. That phase label belongs to the experiment; the direct reference and frozen v3 policies do not see it. The stay-away rival keeps fleeing until the round cap after the first retreat. The temporary walking period and all movement mechanics are identical until the normal return would begin.
- Sustained closure still means at least 0.15 blocks over five consecutive qualifying server ticks, with prior gap at least four blocks and the opponent moving away more than 0.05 blocks/tick. Also count first contacts back within 3.4 blocks before voluntary return. Accepted attacks with the rival in the retreat phase can occur at the beginning of the exit, before the measured gap has reached four blocks.
- The micro-probe uses two seeds per arm, frozen v3 weights, the original reward and sampled PPO, independent discrete heads, and equal checkpoints near 50,000 and 100,000 server ticks per arm/seed. The 15% and 27% arms differ only in the probability of rehearsal within the close-distance band (50% and 90%, respectively). Retention uses Max and Fixed on development seeds in both greedy and sampled modes. Prefer eligible development checkpoints, then the preexisting engagement score. If both points fail, evaluate the stronger point for diagnosis and report the failure. Counterstep and the alternate retreat only appear on new blind seeds. The micro-probe caps total runtime at seven minutes and does not continue training automatically.

```sh
python3 -B -m learning.pursuit_probe out/pursuit-measurements
out/rl-venv/bin/python -B -m learning.rehearsal_probe out/rehearsal-measurements
```
