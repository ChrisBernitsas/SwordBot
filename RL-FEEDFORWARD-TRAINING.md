# Feed-forward PPO continuation

The runner starts from the two independent MLP checkpoints selected in the [action study](RL-ACTION-STUDY.md). Each seed gets the same initial weights, fresh Adam state, and scenario stream in both arms. The policy retains two recent executed actions and seven independent controls each client tick. The sharpened arm uses temperatures of 0.55 for forward and strafe, 0.70 for jump, and 1.0 for yaw, pitch, sprint and attack. The baseline uses 1.0 throughout. Sampling, PPO's log probabilities and entropy, and sampled evaluation all use the same scaled logits. Every control remains selectable. The study tests travel and jump sharpening together.

Each of the four arms gets two 65,000-server-tick phases plus the last six-duel cohort. The first phase mixes Passive, Limited and Retaliation. The second and any continuation use 10% Passive, 10% Limited, 20% Retaliation and 60% Easy in expectation. These are independent scenario draws. Body-yaw targeting, one tap per client tick, independent clocks and directional latency, randomized mirrored starting conditions, and observation isolation reuse the existing offline duel environment. The nominal RTT ceiling is 75 ms.

The initial comparison is capped at 10 wall-clock minutes. Expect a few minutes on the benchmark host. Development evaluations use 48 games per style and mode from fixed mirrored seeds. The runner considers the initial and both trained snapshots and selects one development passer by the weaker-mode win, timeout and damage score averaged across Limited, Retaliation and Easy. Qualification uses fresh seeds and requires both greedy and sampled results to meet the existing Retaliation (65% wins, at most 20% timeouts) and Easy (55%, at most 20%) gates, as well as the original Passive and Limited retention gates. Qualification uses 48 games per mode for Retaliation, 96 for Easy and 32 for each retention style. Each arm’s best development snapshot also plays 32 Counterstep games per mode on separate seeds, including when the gates fail. Qualification reports another 32 Counterstep games per mode. It has no role in training, selection or promotion. The launch stops if the chosen candidate fails qualification.

Continuation restores the qualifying weights, optimizer and sampler, then uses a fresh training seed stream. It runs for at most three more wall-clock hours including evaluation. It saves the last completed PPO update and keeps named checkpoints and paired evaluations approximately every three minutes. It stops after seven development checks without a passing model making a 2.5-point gain in the weaker-mode score. It preserves the best passing development model and evaluates it on another unseen mirrored suite at normal completion, with 90 seconds reserved near the time cap. A stop request closes the job after the current optimizer update or aborts in-progress collection or evaluation at a safe boundary. The latest completed optimizer checkpoint remains available. The simulator and opponent limitations from the prior study still apply. Results from this single gate-selected continuation are exploratory.

## Terminal commands

Run from the SwordBot repository. The commands use the existing local Torch environment and the selected checkpoints under `out/action-study-v1/`.

```sh
out/rl-venv/bin/python -B -m learning.feedforward_train start
out/rl-venv/bin/python -B -m learning.feedforward_train status
out/rl-venv/bin/python -B -m learning.feedforward_train progress
cat out/feedforward-v1/status.json
out/rl-venv/bin/python -B -m learning.feedforward_train stop
```

The launcher detaches from Terminal and uses a per-directory process lock. Closing Terminal leaves the worker running. `status` reports the lock, phase and final reason. `finished` includes a gate failure or exhausted budget. `stopped`, `failed` and `interrupted` identify other endings. The run directory is never reused after completion. Use `--output out/feedforward-v2` consistently on all commands for a fresh comparison. The CLI starts a new comparison for a new directory. Checkpoints preserve optimizer and RNG state for the automatic handoff.

Use `tail -n 20 out/feedforward-v1/progress.jsonl` for full progress metrics, or `tail -n 30 out/feedforward-v1/console.log` for exceptions. The run directory also holds the manifest with commit and source checkpoint hashes, raw mirrored evaluations, per-arm snapshots, and continuation checkpoints if qualified. These files stay in ignored local storage. To exercise the process without qualifying for continuation, add `--smoke --output out/feedforward-smoke-example` to `start`.
