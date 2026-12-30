# Resident arena pools and fragment PPO

The opt-in collector in `learning.native_pool` reached **21.0k server ticks/s through collection and PPO at 512 arenas** on Mac16,1. The previous complete-fight native collector reached 9.73k/s in the local reference measurement. Neither path uses evaluation or promotion seeds for training. The original complete-fight native and Python collectors remain available.

The [static terrain and parallel shard follow-up](NATIVE-TERRAIN-SPECIALISTS.md) extends the optional collector and provides current benchmarks. The results below describe the initial resident milestone.

## Architecture

The upstream trainer uses 32,768 persistent NumPy arenas and 128 synchronous rollout steps per update. It resets completed fights within the arena batch, preserves hidden state for surviving fights, bootstraps once at the fragment boundary, and gates the number of simultaneously active historical policies. Its reported 296k env-steps/s is for a different physics, observation, and update workload. SwordBot retains two independent client clocks, a server clock, bidirectional FIFO packet delivery, tracker state, client input timing, and its own PPO and critic. [Upstream collector](https://github.com/robbiebusinessacc/rl-mc-pvp-bot/blob/f9182eac4f2402c7ddbbaa9c237e18939f060f6d/pvpbot/train/run.py#L64-L119) · [Upstream league](https://github.com/robbiebusinessacc/rl-mc-pvp-bot/blob/f9182eac4f2402c7ddbbaa9c237e18939f060f6d/pvpbot/train/league.py#L195-L235)

- A resident C++ slot owns clocks, packets, damage, applied observations, histories, and each role's click budget. On death or the existing scored fight timeout, the collector installs a compact seed recipe in that slot and reuses its native containers. The scheduler generates clock tapes using the equivalent Python MT19937 state and jitter draw semantics. Resetting one slot leaves other slots and their random streams alone.
- A fragment contains exactly `width × length` learner decisions. The two players can make different numbers of decisions per server tick. The collector advances to each next learner decision, then parks it before applying or sampling an action. Its visible and privileged rows bootstrap a live cut. Damage outcomes keep their original terminal reward, including −1 for a scored timeout. A terminal masks both the next value and the GAE trace. The collector counts crossed server ticks separately from decisions.
- Policy weights stay fixed during a collection. A continuing fight can see the new current-policy weights in the next fragment. Pending packets and applied observations carry over unchanged. The archived policy assigned to a fight stays assigned until reset. The learner's inputs still exclude privileged critic features and true transport parameters.
- Native observations, routes, masks, and action submissions cross the boundary in batches. The collector packs learner data directly into rectangular tensor storage and does not construct one Python decision object per V2 step. The native sampler uses independent seeded per-role draws, masked categorical heads, and stores joint likelihood. The Torch categorical path is available for differential checks. Scripted and frozen V1 opponents still use their original Python decision path.
- Four eligible historical snapshots rotate every 16 updates in the proposed experiment. All eligible archives enter the shuffled rotation and remain on disk. Only newly reset fights draw from the new active set, so older assignments can briefly overlap a rotation. Hydrated models use a bounded 12-entry LRU cache and are shared across fights. Permanent V1 references are loaded once and stay eligible separately. A current peer is an in-memory model.
- The native slot separates world initialization, scheduler state, and the policy tensor boundary. The current adapter accepts the validated flat-floor/body-yaw clock family. Terrain, block updates, inventory and explicit administrative truncation need new world/state adapters and separate parity tests. The existing scored fight timeout keeps its current semantics. Model, critic and Adam checkpoints keep the sustained V2 format. A fragment checkpoint does not serialize in-flight arenas or their pending packets. Exact mid-fight session resume remains open. The existing sustained runner still supports its full continuation workflow.

## Correctness and recordings

The fragment tests compare sampled choices, observation histories, masks, rewards, and likelihoods against uninterrupted Python fights through automatic resets and arbitrary fragment cuts. Both seats, unequal click limits and asymmetric timing are exercised. Continuation uses exactly the saved bootstrap row as the next decision input. The existing complete-fight differential suite compares packet order, movement, damage, knockback, and outcome parity independently. Packed complete-episode inputs reproduce the existing PPO actor, critic and Adam update. Partial fragments use a different credit horizon by design.

Archive replay uses recorded boundaries and keeps its original purpose. It reproduced combat acceptance, resistance, velocity-packet presence and every measured wire vector, including 506 managed Max/Fixed vectors. Tracker replay matched the reference across 9,313 receiver ticks and 556 receipts. The full regression suite passed 265 tests. The managed replay needs its recorded PvP gate. The prior block-use/inventory discrepancy is still present, and projectile jump windows do not establish melee displacement effects. The promotion holdout was not opened.

## Bounded performance

Apple M4 Mac16,1, 24 GiB, PyTorch 2.9.1, one CPU Torch thread except where indicated. Three disposable updates per cell from the saved 162M weights and optimizers. Full collection plus PPO is timed. Cold arena setup, evaluation, model writes and process startup are excluded. RSS is the peak for the whole process, including PyTorch; widths ran in separate processes. The production-style four-snapshot subset and fixed mixed late-league opponents were used. Complete fights and fragments differ in batch size and fight horizon, so the first row is a throughput reference, not a controlled comparison of learning.

| Backend / arenas | Decisions per fragment | Median ticks/s | Collection s | PPO s | Peak RSS MiB |
|---|---:|---:|---:|---:|---:|
| Complete native / 128, 96 fights | variable | 9,729 | 1.036 | 0.160 | 757 |
| Resident / 32 | 2,048 | 14,742 | 0.115 | 0.026 | 542 |
| Resident / 128 | 8,192 | 17,720 | 0.368 | 0.102 | 599 |
| Resident / 512 | 32,768 | 20,968 | 1.202 | 0.397 | 816 |
| Resident / 1,024 | 65,536 | 19,420 | 2.557 | 0.848 | 1,120 |
| Resident / 2,048 | 131,072 | 21,250 | 4.749 | 1.566 | 1,689 |

At 128 arenas, native categorical sampling increased median throughput from 11.85k to 15.84k with the same clock-tape setup. Generating the tapes in C++ increased it again to 17.72k. At 512, native clock setup raised 17.68k to 20.97k, and median reset time fell from roughly 0.4 s to 0.095 s/update. The cold 512-arena allocation and initialization took 0.172 s. Increasing Torch threads to two or four at width 512 gave 20.40k and 20.45k. The best individual update reached 21.50k. Maximum joint likelihood residual across the resident width cells was 0.00000382.

At width 512, median phase times were approximately 0.469 s for V1 historical inference and decoding, 0.259 s for routing and scripted actions, 0.112 s for V2 inference and sampling, 0.053 s for preparing random draws, 0.118 s for trajectory packing, 0.095 s for resets, and 0.098 s for native scheduling, physics and feature encoding. PPO took 0.397 s, including approximately 0.218 s forward/loss, 0.113 s backward/clipping, 0.021 s Adam, and 0.045 s preparation. Phase medians are calculated separately. Cold model/archive loading is part of initialization when it occurs during collection. No worker IPC is used by the resident benchmark.

### CPU and Apple MPS inference

The isolated inference test includes transfer to/from the inference device, CPU categorical sampling and likelihood calculation. Forward-only timing uses device-resident inputs and a synchronization at the end of the repeated loop. Each tested action comparison matched on the sampled input probe. Largest MPS joint likelihood difference was 0.00000573. Training and rollout inference stay on CPU.

| Batch | CPU forward ms | MPS forward ms | CPU complete ms | MPS complete ms |
|---:|---:|---:|---:|---:|
| 32 | 0.066 | 0.274 | 0.179 | 2.243 |
| 128 | 0.122 | 0.275 | 0.296 | 2.374 |
| 512 | 0.303 | 0.350 | 0.742 | 2.726 |
| 1,024 | 0.546 | 0.425 | 1.343 | 2.904 |
| 2,048 | 1.028 | 0.512 | 2.508 | 4.120 |
| 4,096 | 2.085 | 0.670 | 5.613 | 5.944 |

Moving physics alone cannot reach 50k. The next measured opportunities are native legacy observation encoding and dispatch, fewer Python calls for small V1 sampling groups, and parallel independent native shards feeding a shared learner batch. Preserve original archived-policy semantics when moving legacy work. Profile an equivalent fused likelihood/entropy loss and packed minibatch input path before changing PPO update counts. A GPU path would need to keep policy logits, sampling, and rollout data resident or remove the per-frontier synchronization. There is no end-to-end evidence yet for 50k or 100–300k.

### Reproduce

```bash
cd "$HOME/Desktop/Bedwars AI/SwordBot-native-tracker"
PY=../SwordBot/out/rl-venv/bin/python
RUN=out/sustained-v2-native-overnight-20261230-b
"$PY" -B -c 'from physics.native_event_wave import build; build("out/wave-pool.so")'
for width in 32 128 512 1024 2048; do
  "$PY" -B -m learning.native_pool_benchmark "$RUN" --backend pool --width "$width" --length 64
done
"$PY" -B -m learning.native_pool_benchmark "$RUN" --backend complete --width 128
for width in 32 128 512 1024 2048 4096; do
  "$PY" -B -m learning.native_pool_benchmark "$RUN" --backend inference --width "$width" --repeats 36
done
```

Use the existing training environment with PyTorch and NumPy (the local environment uses NumPy 2.6). The recorded benchmark files are local under `out/native-fragment-benchmark/`.

## Prepared CPS comparison

This is a working evaluation of learning and transfer. It does not promote checkpoints. Fixed uses 30 CPS. Random uses independently seeded uniform integer caps from 4 to 30. Curriculum starts uniform at 4–10 and linearly increases the upper bound to 30 over 60% of the planned updates. Caps apply to the learner and independently to its current-policy self-play partner. Frozen archives, the other lineage's frozen anchor, and scripts retain their original settings. Every trained V2 actor still observes the actual remaining rolling budget, and 0–3 presses are legal subject to that budget.

A162 and B162 each initialize all three arms with their matched actor, critic and Adam. The launch uses 128 arenas × 96 decisions × 428 updates, or **5,259,264 learner decisions per arm and lineage**. The duration limit is a ceiling, with actual server ticks and decisions reported separately. Use the same seed within each lineage across all arms. Indexed per-slot episode seeds control scenarios and sides. Even with matched seeds, different episode durations change how far each arm advances through a slot's scenario stream. In-flight weights, replay and conditions persist across PPO cuts.

The working evaluation uses fresh mirrored scenario seeds, Max, Fixed, FourRule, live-derived HumanReentry, B-73907 and the fixed peer. It scores sampled and greedy play separately, all eight caps at baseline and endpoint, and a subset every 128 updates. It logs wins, losses, timeouts, damage/click, accepted hits/click and behavior rows with kit, RTT and distance. This early diagnostic uses eight pairs per cell by default. A follow-up comparison needs a larger independent bank before interpreting small effects or promoting a checkpoint.

After review, use the following commands in Terminal. The script defaults to plan-only. The optional `--execute` flag is the authorization step, and was not used for this experiment.

```bash
for lineage in A B; do
  seed=37621
  if [ "$lineage" = B ]; then seed=37657; fi
  for arm in fixed random curriculum; do
    "$PY" -B -m learning.cps_training --source "$RUN" \
      --output "out/v2-cps-${lineage}-${arm}" --lineage "$lineage" --arm "$arm" --seed "$seed"
  done
done
```

Once authorized, add `--execute` to the same command. Run the arms sequentially for interpretable throughput; every arm creates a fresh output directory. Monitor one arm with `tail -f out/v2-cps-A-fixed/progress.jsonl`. To stop it cleanly, use `touch out/v2-cps-A-fixed/STOP`. An in-progress update or evaluation cell can finish before shutdown. `evaluation.jsonl` retains individual matches. Check `reached_matched_budget` on the final progress row before comparing endpoint learning.
