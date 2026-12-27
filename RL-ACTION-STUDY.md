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
