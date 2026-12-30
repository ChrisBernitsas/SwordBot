# Native V2 PPO collection

The sustained V2 runner supports opt-in native training collection through `--rollout-backend native --native-library out/wave-ppo.so`. Python is the default and continues to run the gates and evaluation in either mode. No ongoing run needs to be restarted. The collector was introduced with ABI 5. On the [Stage 1 terrain branch](TERRAIN-STAGE1.md), rebuild for ABI 6.

A wave advances each arena to its next causal decision boundary. C++ encodes V2 observations, the rolling click mask and the legacy feature lane used by the privileged critic and migrated actor. Opponent health and the critic's time feature are emitted through a separate buffer used only in PPO. The actor is given applied client state and retains the previous unknown-RTT semantics even when transport delay is configured. The training wave groups V2 inference by immutable model, so the learner and current-policy self-play can share a batch while archived V2 lineages use their own batches. Archived V1 opponents retain their original encoders and per-duel sampling. Recurrent archives carry separate hidden state per duel. Scripted opponents, including the composite FourRule controller, still run in Python and receive client-visible state.

Commands and categorical actions are submitted together in one call per frontier. PPO observation rows and critic inputs are retained as tensors. Decisions retain their original joint log-probabilities, trajectory order and terminal-only reward. Clock schedules are generated once per fresh arena, and native transport jitter uses the same independent seeded streams as Python. Self-play weights stay fixed until collection returns. The native wave runs in the learner process. `--width` caps active arenas and `--fights` controls the PPO cohort size. The existing Python worker pool handles evaluation. Native collection requires a CPU V2 actor with the shared action schema and the existing unenchanted flat-ground duel.

## Correctness

- The combat differential suite exercises 96 seeded command-driven duels and compares packet order, damage, motion, wire knockback and outcomes. The existing 512-arena correctness fixture checks batch shape and routing.
- A 32-duel sampled PPO comparison covers both slots, asymmetric jitter, current-policy self-play, recurrent conditional historical play and scripted rivals. It checks every actor feature and mask, chosen action, logged joint likelihood, privileged input, reward and terminal row, then runs both through the same PPO update and compares actor and critic parameters. A separate greedy check compares width one with a wider group.
- The managed Max/Fixed trace contains four damage calls when the round manager had disabled PvP. Three otherwise classified as fresh hits. These occurred after the end markers for rounds 21 and 27, at sequences 89466, 107588 and 107622. The ungated damage model predicts 1.6, 2.4 and 1.6 HP respectively. In the installed 1.8.9 server, `lf.a(ow,float)` can reject player damage through the PvP check before delegating to superclass damage. `DuelRounds.finish` clears the same server flag before emitting the end marker. The archive replay can now apply this observed phase. All 1,608 damage attempts then match acceptance, resistance and S12 presence, with all 506 S12 vectors exact and maximum health error below 0.000001 HP. Active arena rules stay the same. The trace reports round transitions, while the installed bytecode and the round manager source establish the gate.
- Recorded-boundary replay remains distinct from free-running differential tests. The earlier block-use interruptions and projectile-only jump evidence retain their previous limitations. [Native combat replay](NATIVE-RESIDENT-COMBAT.md)

## Benchmark

Run these from the native worktree after sustained training finishes.

```bash
PY=../SwordBot/out/rl-venv/bin/python
"$PY" -B -c 'from physics.native_event_wave import build; build("out/wave-ppo.so")'
"$PY" -B -m learning.native_ppo_benchmark --library out/wave-ppo.so \
  --backends python native --widths 32 128 512 1024 --repeats 3 \
  | tee out/native-ppo-benchmark.jsonl
"$PY" -B -m learning.native_ppo_benchmark --library out/wave-ppo.so \
  --backends native --widths 2048 --repeats 3 \
  | tee out/native-ppo-benchmark-2048.jsonl
```

Each width/backend runs in a new process with matched weights, opponent mix and per-duel seeds. It reports setup, reference scheduling or native advancement, inference by V2 and archived V1, collection wall time, PPO wall time, process peak RSS at the end of each phase, server ticks/s and learner decisions/s. RSS includes the Python/PyTorch baseline and is a cumulative high-water mark within each process. The synthetic default checks throughput without models on disk. Optionally supply a sustained V2 checkpoint or a raw actor state via `--actor` and a frozen V1 `policy_snapshot` via `--historical` for a more representative fight-length distribution. This measures single-process width scaling. Compare its end-to-end result against the existing multi-worker runner before changing deployment defaults. Width also determines fights per update in this harness, so per-width scores are throughput measurements and do not compare learning quality.

[The completed benchmark](SUSTAINED-V2-RESULTS.md#native-collector) covers isolated widths 32–2,048 and matched 96-fight late-league updates against the production eight-worker Python path. The native backend matched all 480 sampled bout outcomes and achieved 1.65× median warmed end-to-end throughput at the production cohort size.

## Archive check

```bash
"$PY" -B -m physics.native_combat_replay out/wave-ppo.so \
  ../SwordBot/recordings/managed-max-fixed \
  --managed-pvp ../SwordBot/recordings/managed-max-fixed
```

The [resident fragment collector](NATIVE-FRAGMENT-PPO.md) adds opt-in auto-reset arenas, per-role caps, fixed-length bootstrapped fragments and historical snapshot caching and rotation. The complete-fight path above remains the fallback.
