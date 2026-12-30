# Sustained V2 results

Run `out/sustained-v2-20261229-152403` in the multiprocessing worktree finished at its tick ceiling. Lineages **164113** and **168307** reached **39,999,783** and **39,999,733** server ticks (7,792 and 7,759 PPO updates), respectively. Combined throughput was **6,235 ticks/s** over **3 h 33 m 50 s**, or **6,659 ticks/s** during collection and optimization. Both ran the same schema, 0.5 s of history, up to three presses per client tick, a rolling cap of 30 CPS, and an independently initialized actor. All checkpoints remain in the source run. The independent evaluation below used fresh review seeds and kept the final promotion holdout sealed.

## Saved learning curves

Each cell is sampled / greedy **raw win percentage**. Archive is the equal-weight mean against B-73907, V3, V4 and the approach specialist on the 96-duel-per-opponent reciprocal panel. Crossed has 192 duels and close retention has 288. The [complete evaluated series](#reproduce) includes all 530 evaluation rows, opponent-level outcomes, foundation gates, timeouts and behavioral counts. B-73907 scored 54.2% / 63.5% on crossed and 86.1% / 89.6% on close retention at startup.

| Million ticks per lineage | 164113 crossed | 164113 close | 164113 archive | 168307 crossed | 168307 close | 168307 archive |
|---:|---:|---:|---:|---:|---:|---:|
| 0 | 0.0/0.0 | 0.0/0.0 | 0.0/0.0 | 0.0/0.0 | 0.0/0.0 | 0.0/0.0 |
| 3 | 41.7/30.2 | 7.6/13.2 | 24.5/27.9 | 32.3/36.5 | 14.6/4.2 | 24.2/16.7 |
| 6 | 54.2/61.5 | 54.2/76.4 | 39.6/43.8 | 45.8/56.2 | 25.7/52.8 | 37.8/44.8 |
| 9 | 52.1/64.6 | 55.6/82.6 | 44.3/45.8 | 54.2/59.4 | 52.1/78.5 | 48.2/44.8 |
| 12 | 53.1/59.4 | 66.7/91.7 | 44.3/46.1 | 52.1/61.5 | 52.1/81.9 | 45.1/47.7 |
| 15 | 53.1/55.2 | 63.2/84.0 | 47.1/46.4 | 56.2/59.4 | 63.2/89.6 | 49.0/52.3 |
| 18 | 58.3/60.4 | 70.8/91.0 | 49.2/54.2 | 53.1/58.3 | 70.1/87.5 | 46.4/52.9 |
| 21 | 57.3/64.6 | 80.6/88.2 | 48.7/57.3 | 57.3/59.4 | 75.0/91.0 | 49.5/56.2 |
| 24 | 58.3/60.4 | 77.1/91.7 | 49.5/56.2 | 63.5/63.5 | 79.2/94.4 | 52.9/55.5 |
| 27 | 60.4/63.5 | 75.7/91.7 | 54.4/58.1 | 61.5/62.5 | 77.8/93.8 | 51.6/59.4 |
| 30 | 59.4/67.7 | 82.6/97.2 | 54.4/53.4 | 62.5/66.7 | 87.5/96.5 | 56.5/65.9 |
| 33 | 54.2/66.7 | 77.1/91.0 | 51.3/56.2 | 60.4/65.6 | 86.8/95.8 | 57.0/62.5 |
| 36 | 61.5/68.8 | 92.4/96.5 | 56.8/60.2 | 55.2/64.6 | 86.8/94.4 | 59.9/66.1 |
| 39 | 63.5/67.7 | 90.3/98.6 | 58.1/62.0 | 59.4/65.6 | 93.8/97.2 | 56.0/61.7 |
| 40 | 62.5/65.6 | 93.8/95.8 | 58.1/60.4 | 60.4/63.5 | 93.8/97.9 | 56.0/64.6 |

Both passed the passive gate near 1M, Retaliation near 3M and Easy near 4M. At 3M, the two sampled learners already won 75–78% of the Easy foundation panel and only 8–15% of close retention. At 24M, both were around parity on the archived average in sampled play. The biggest late gain was sampled close retention, from 77–79% at 24M to 94% at the finish. Crossed scores fluctuated from 24M onward. The gains through the endpoint justify a continuation check, with checkpoint selection across the full curve. Both final snapshots exceeded 50% in both modes against each of the four fixed archives on the run panel. The final peer matchup was roughly even (44–54% sampled and 49–51% greedy per side); the pair directions use separate streams for the two policies.

From initialization through the finish, sampled crossed gains were 1.56 and 1.51 percentage points per million lineage ticks, or about 17.6 and 17.0 per shared wall-clock hour. From 24M through 40M those gains slowed to +4.2 and −3.1 points on crossed while sampled close retention gained +16.7 and +14.6 points. This is why the crossed score alone makes the second lineage look flat.

### Behavioral progression

| Sampled crossed panel | 164113 at 3M → 40M | 168307 at 3M → 40M |
|---|---:|---:|
| Median first contact, ticks | 16 → 16.5 | 16 → 15.5 |
| Mean successful re-entry delay, ticks | 18.2 → 17.2 | 18.3 → 16.3 |
| Gap closed on opponent retreat ticks | 10.0% → 15.6% | 8.0% → 15.7% |
| Requested taps matching a geometric pick | 19.3% → 35.5% | 15.7% → 34.1% |
| Taps with visible horizontal gap above 3.6 blocks | 61.3% → 54.3% | 65.3% → 49.2% |
| Requested taps per client-second | 27.7 → 26.6 | 28.2 → 27.1 |
| Active block at the decision | 0.6% → 15.6% | 3.0% → 9.1% |
| Sneak requested | 4.9% → 2.8% | 0.8% → 4.0% |
| Strafe left / right | 24.3% / 6.7% → 5.5% / 18.7% | 72.2% / 1.3% → 11.3% / 8.0% |
| Critical share of accepted hits | 24.8% → 34.2% | 19.8% → 38.6% |
| Mean damage margin per fight | −0.66 → +4.00 HP | −2.10 → +3.88 HP |
| Timeouts | 4.2% → 0.0% | 8.3% → 0.0% |

Acquisition improved early. At random initialization, sampled first contact took a median 25.5–28 ticks among contacts, 92% of taps were far, geometric picks were below 0.13% and roughly half the panel timed out. At 39–40M the actors maintained short contact times and landed more hits while still spending about half their taps out of range. Wide turns above 27° were below 0.04% of final sampled decisions on this panel. This panel does not require frequent full reversals, and the tuned re-entry losses provide a stronger test. Both actors still strafe asymmetrically in some cells. The reduction in 168307's left bias is real on this panel.

Blocking became more common in both lineages. These are observed block states. Establishing deliberate block-hits would require event windows pairing attack, use and release. Critical eligibility comes from accepted server hits and can follow knockback-induced falling. Final jump presses were about 1–2% of decisions, and only five and one observed takeoffs were counted over the two sampled panel endpoints, respectively. None of those were inside the 150 ms post-velocity window. Sprint starts within 200 ms of a sent attack fell from 18–20% per sent attack to about 7%. These counters do not provide evidence of reliable sprint-jumping, melee jump resets or deliberate W-taps. See the packet-state definitions in [nextgen_rollout.py](learning/nextgen_rollout.py).

## Fresh matchup evaluation

8,640 duels: five policies × two modes × nine opponents × 96 bouts. Each matchup uses 48 independent seeds, each run in both seats, crossing three distance bands, four armor assignments and four asymmetric RTT distributions. Weapons and starting HP are independently drawn within the existing rules. Learned rivals use the same inference mode as the candidate. The tuned Spacer uses its frozen thresholds and the separately benchmarked 65° turn envelope. Scripted Spacing and HumanReentry are separate opponents. Each cell is **sampled / greedy wins out of 96**. A timeout is not a win.

| Rival | Frozen B-73907 | 164113 39M | 164113 final | 168307 36M | 168307 final |
|---|---:|---:|---:|---:|---:|
| B-73907 | 48/50 | 56/60 | 58/64 | 60/64 | 56/64 |
| V3 | 62/52 | 54/62 | 58/54 | 60/62 | 56/64 |
| V4 | 46/46 | 58/58 | 52/60 | 58/60 | 58/56 |
| Approach specialist | 44/50 | 58/56 | 54/62 | 56/58 | 52/58 |
| Max | 64/70 | 66/76 | 68/78 | 64/68 | 68/80 |
| Fixed | 60/56 | 56/60 | 54/60 | 58/66 | 58/70 |
| Spacing | 58/56 | 60/68 | 58/68 | 62/62 | 62/70 |
| HumanReentry | 32/56 | 74/80 | 54/62 | 64/72 | 66/70 |
| Tuned Spacer | 32/30 | 50/60 | 40/48 | 38/50 | 44/48 |
| **Overall raw win %** | **51.6/53.9** | **61.6/67.1** | **57.4/64.4** | **60.2/65.0** | **60.2/67.1** |
| Timeout % | 3.5/6.0 | 1.2/1.2 | 2.1/2.8 | 3.5/1.4 | 2.5/2.8 |

Relative to B-73907 on this suite, 164113 39M gained **8.8 sampled score points** (paired scenario-bootstrap 95% interval 4.7–13.0), and 168307 final gained **8.1** (3.7–12.7). Score gives half a point to timeouts here and is distinct from training return. The intervals cluster both seats and the opponent panel by scenario seed. Single opponent counts remain small enough that a few mirrored seeds can change ranks. These are review comparisons after checkpoint selection on the earlier panels.

**Localhost selection:** `v2a` = 164113 at 39,002,826 ticks, for stronger re-entry and the best sampled aggregate. `v2b` = 168307 at 39,999,733 ticks, for the highest greedy score including timeouts and strongest greedy Max/Fixed pair. Keep 168307 at 36M as a useful archived alternative. Sampled Fixed and V3 are individual matchups where the older B baseline still leads these selections. Both fresh learners do substantially better than B on re-entry overall, but Tuned Spacer remains their toughest style. For v2a/v2b, sampled raw wins were 66.7%/71.5% at close starts, 59.0%/53.5% at 7–10 blocks and 59.0%/55.6% at 12–16 blocks. The picks won 9.3%/12.0% of severe armor-deficit duels versus 99.1%/100% with an armor advantage. When their own nominal RTT exceeded the opponent's by at least 40 ms, both won about 48–49% sampled. These strata mix weapons, HP, distance and opponents and do not isolate causation.

## Native collector

Full collect-and-update width sweep on the Mac using the 164113 final actor and its critic. The width probe mixes self-play, an initialized V1 archive, and scripts (one complete PPO cohort at each width). Values are server ticks per elapsed second including the PPO update. Peak RSS is per isolated native process. This wide sweep is an indicative single-pass scaling measurement, overlapping some offline review work. Width also changes rollout size.

| Arena width | Single-process Python end to end | Native collection only | Native end to end | Native setup / advance / inference / PPO (s) | Native peak RSS |
|---:|---:|---:|---:|---:|---:|
| 32 | 2,449 | 10,793 | 9,180 | 0.12 / 0.02 / 0.22 / 0.08 | 315 MiB |
| 128 | 2,512 | 17,431 | 14,166 | 0.34 / 0.04 / 0.42 / 0.25 | 487 MiB |
| 512 | 2,045 | 17,725 | 14,185 | 1.64 / 0.23 / 1.31 / 1.09 | 1,225 MiB |
| 1,024 | 1,450 | 18,306 | 14,514 | 3.13 / 0.44 / 2.34 / 2.22 | 2,154 MiB |
| 2,048 | 1,238 | 14,584 | 11,247 | 7.24 / 1.20 / 5.60 / 6.26 | 3,298 MiB |

The deployment comparison specifically used **96 fights per update** and the completed run's late-league distribution, full snapshots, peer, and on-disk historical policies. Five new cohorts ran from identical immutable model and Adam state in each backend. With the first repetition excluded for warm-up, median full PPO throughput was **5,262 ticks/s** for Python (eight workers, width 12 per task) versus **8,659 ticks/s** for native (width 96), **1.65×**. Native's median 1.07 s collection included ~0.32 s setup, ~0.41 s V2 inference, ~0.16 s historical V1 inference, and ~0.03 s resident event advancement. Median optimizer time was 0.48 s Python / 0.14 s native. Do not compare shared-process peak RSS from this second benchmark to the width table. Pool-worker RSS is not included there.

The full regression suite passed 259 tests. The client and diagnostic server JARs built successfully, and both configured latency listeners reached the local 1.8.9 server in a headless smoke test. All 480 production-comparison bouts matched winner, timeout, and duration. Maximum post-update actor parameter difference was 2.98e−8, critic difference zero. Maximum native rollout-versus-learner log-probability error was 2.87e−6. The managed Max/Fixed combat replay matched all 1,608 recorded attempts and 506 S12 velocity packets with zero acceptance or wire-vector discrepancies. This is observed-state replay alongside a separate free-running differential suite.

**Recommendation:** Use native width 96 and keep the 96-fight optimizer cohort, both original lineages, historical archives and the existing Python evaluation. Budget **another 30M ticks per lineage** (70M total each), **3 shared hours** maximum, and inspect the first +9–12M per lineage before committing larger compute. At 7–8k aggregate ticks/s with periodic evaluation, 60M additional ticks take about 2.1–2.4 hours. Early on, compare native continuation at matched tick intervals against the fixed archived panel and a new re-entry probe. Keep latency and kit crossed. The wide sweep has diminishing returns above 128 arenas and regresses at 2,048. Optimize setup and grouped historical inference before changing PPO batch size. Higher simulator-only rates do not predict end-to-end performance.

## Reproduce

Run from `SwordBot-native-tracker`. Set up the same frozen reference symlinks as the [continuation runbook](RL-SUSTAINED-V2.md#continuation). The benchmark updates temporary optimizer state in memory. The original run remains read-only.

```bash
PY=../SwordBot/out/rl-venv/bin/python
S=../SwordBot-rollout-mp/out/sustained-v2-20261229-152403
"$PY" -B -m learning.sustained_curves "$S" > out/sustained-complete-curves.csv
"$PY" -B -m learning.sustained_review out/sustained-independent-review.jsonl \
  "$S/v2-164113-039002826.pt" "$S/v2-164113-039999783.pt" \
  "$S/v2-168307-036000567.pt" "$S/v2-168307-039999733.pt"
"$PY" -B -m learning.native_ppo_benchmark --library out/wave-ppo.so \
  --backends python native --widths 32 128 512 1024 2048 \
  --actor "$S/v2-164113-039999783.pt"
"$PY" -B -m learning.sustained_native_benchmark "$S" out/wave-ppo.so --repeats 5
```

Existing local outputs are `out/sustained-complete-curves.csv`, `out/sustained-independent-final.jsonl`, `out/sustained-native-benchmark.jsonl`, `out/sustained-production-matched.jsonl` and `out/sustained-native-replay.log`.

Proposed continuation command for later authorization. It resumes both **final** snapshots and the full historical archive, regardless of which checkpoint was prepared for human play. Each +1M checkpoint and the existing independent evaluation cadence carry forward.

```bash
RUN="out/sustained-v2-native-$(date +%Y%m%d-%H%M%S)"
nohup caffeinate -i "$PY" -u -B -m learning.sustained_v2 \
  --resume-from "$S" --output "$RUN" --ticks 70000000 --seconds 10800 \
  --rollout-backend native --native-library out/wave-ppo.so --width 96 \
  --allow-backend-change > "$RUN.log" 2>&1 < /dev/null &
printf 'Run directory: %s\n' "$RUN"
```

Follow `tail -f "$RUN.log"` and request a checkpointed stop with `touch "$RUN/STOP"`. See [managed localhost play](SETUP.md#sustained-v2-rounds) for the prepared human evaluation.
