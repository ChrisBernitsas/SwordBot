# Sustained V2 overnight review

V2A and V2B improved in sampled play. V2B at 162M is the strongest sampled candidate on the fresh aggregate and the frozen archive. V2B at 120M led the full greedy scripted panel, while V2A at 162M led greedy cross-play against the frozen archive. Use A162 and B162 for the first managed comparison. Keep B120 as a greedy alternate. The final promotion holdout is still sealed.

## Run and evaluation

The native run stopped cleanly on its eight-hour segment limit. V2A saved at 162,261,606 ticks and 19,557 updates. V2B saved at 162,254,994 ticks and 19,692 updates. The final continuation bundle matched those counters and its 316 archive hashes verified. The overnight segment added 240.51M ticks at 8,351 ticks/s aggregate wall-clock throughput, including evaluation and saves. The median update processed 8,873 ticks/s across collection and PPO, and the largest rollout/learner likelihood difference was 9.54e−6. Collection and PPO occupied 6h 40m and 50m, respectively. All source models, logs and captures remained in place.

The fresh bank used 12 scenario seeds, each with both controller placements, the same initial poses across policies, 20 HP, independent sword and armor draws, crossed starting ranges, independent client clocks and asymmetric transport. Each fight used the Python reference, body-yaw targeting, a 30-second administrative limit and the checkpoints' original 30-CPS configuration except in the separate CPS intervention. Each checkpoint faced 11 repository opponents and all 30 independently supplied Claude profiles in each mode. The repository panel included Max, Fixed, P4, FourRule, Tuned Spacer, both HumanReentry variants, Counterstep, AirReentry and HeldoutRetreat. The 12-by-12 learned matrix contains the eight milestones and frozen B-73907, V3, V4 and the approach specialist. Each unordered pair was played once in both seats per seed, with the reciprocal row reporting the same fights from the other side. Both learned sides used the same named inference mode, with independent random draws. There was no separate draw result in this simulator. Score = (wins + half of timeouts) / fights.

The main evaluation contains 23,184 fights, including its cap sweep. An additional 2,448 challenger fights and 2,048 latency intervention fights use the same reference. The nominal 40M checkpoint is the completed original run for each lineage. The actual filenames, paths and SHA-256 digests are in the evaluation manifests.

## Learning curves and checkpoint selection

Fresh external and fixed archive scores, with both modes kept separate. External cells have 984 fights per mode. Archive cells have 96 per mode.

| Milestone | A external sampled / greedy | B external sampled / greedy | A archive sampled / greedy | B archive sampled / greedy |
|---|---:|---:|---:|---:|
| 40M | 61.6 / 66.4% | 60.4 / 65.3% | 53.1 / 55.2% | 53.1 / 57.3% |
| 80M | 62.3 / 65.2% | 63.8 / 65.4% | 54.2 / 56.8% | 54.2 / 53.6% |
| 120M | 63.6 / 65.6% | 65.1 / 67.1% | 56.2 / 53.1% | 56.2 / 59.9% |
| 162M | 65.7 / 64.8% | 66.2 / 66.8% | 55.2 / 60.4% | 58.3 / 57.3% |

| 162M external | Wins | Losses | Timeouts | Score | Claude-only score |
|---|---:|---:|---:|---:|---:|
| A sampled | 646 | 337 | 1 | 65.7% | 64.4% |
| A greedy | 637 | 345 | 2 | 64.8% | 64.0% |
| B sampled | 651 | 333 | 0 | 66.2% | 65.1% |
| B greedy | 657 | 327 | 0 | 66.8% | 65.8% |
| B-73907 sampled | 485 | 498 | 1 | 49.3% | 47.9% |
| B-73907 greedy | 548 | 431 | 5 | 55.9% | 54.3% |

The sampled changes from 40M to 162M were +4.1 percentage points for A and +5.8 for B. Descriptive intervals obtained by resampling the 12 entire scenario seeds were +0.7 to +7.7 and +2.3 to +9.7 points. They describe variability across geometry and equipment on this fixed panel. A greedy changed −1.5 points and B greedy +1.5, with both intervals crossing zero.

The periodic retention bank progressed from roughly 94–98% at 40M to 97–99% near 162M. Mean sampled/greedy score across the four permanent archives in the periodic bank moved from 59.5% to 67.9% for A and from 60.5% to 64.5% for B. On that bank A156 reached 67.7% and B144 peaked at 66.8%. The repeated evaluation bank guided challenger selection, and the independent subset was scored separately. On that 18-opponent subset, B144 greedy scored 69.2%, narrowly above B120 at 68.5% and B162 at 65.7%. B144 greedy then lost 10–14 to B120, split 12–12 with B162 and lost 11–13 to A162. A156 and A162 split 12–12 sampled, with A162 winning the greedy cell 12–11 with one timeout. Keep the local challengers available. Neither intermediate displaces the default pair across modes.

Directly, B162 beat A162 14–10 sampled, and A162 won 13–11 greedy. A162 sampled beat A40 13–11, while B162 sampled and greedy both split 12–12 with B40. The large external changes therefore coexist with small direct gains over the opening checkpoints under these 24-fight cells. A162 greedy beat B-73907 and V3 16–8 each. B162 sampled beat B-73907 14–10 and V3 16–8. Both final actors had at least a split score in each frozen-archive cell. B120 greedy led B-73907 17–7.

### Periodic development scores

Each cell shows crossed-panel sampled / greedy, using the nearest periodic evaluation. These repeated development scores use a separate bank from the fresh comparisons above. The local CSV has every complete and partial evaluation, raw outcome counts and cumulative wall time.

| Approx. ticks per lineage | A crossed | B crossed |
|---|---:|---:|
| 0M | 24.5 / 36.5% | 23.4 / 48.4% |
| 6M | 54.2 / 62.0% | 46.9 / 56.2% |
| 15M | 53.1 / 55.7% | 56.8 / 59.4% |
| 30M | 59.4 / 67.7% | 62.5 / 66.7% |
| 40M | 62.5 / 65.6% | 60.4 / 63.5% |
| 60M | 68.8 / 67.7% | 61.5 / 68.8% |
| 81M | 62.5 / 66.7% | 64.6 / 72.4% |
| 99M | 68.2 / 67.7% | 69.3 / 68.8% |
| 120M | 72.9 / 70.8% | 68.8 / 77.1% |
| 141M | 67.7 / 69.8% | 64.6 / 70.8% |
| 159M | 67.7 / 71.9% | 68.8 / 72.9% |
| 162M periodic | 70.8 / 66.7% | 69.8 / 65.6% |

## Behavioral progression

Counts and rates below are from 984 fresh external fights for each policy and mode. An accepted hit requires a successful server damage handler. Overrides are accepted attacks without fresh base knockback. A candidate jump reset means a takeoff at the first scored movement tick after an applied velocity packet. Sprint restarts are observable off/on reports within 200 ms. These timings cannot establish intent, W-tap inputs, or the displacement caused by a particular reset.

| Policy | Requested CPS | Presses >3.6 blocks | Accepted per press | Accepted crits | Accepted overrides | Accepted hits received while blocking | Jump after velocity | Sprint stop→start per server attack |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A40 sampled | 26.8 | 57.5% | 4.4% | 23.6% | 13.3% | 6.2% | 0/4,495 | 14.0% |
| A162 sampled | 25.4 | 53.1% | 5.1% | 36.1% | 19.4% | 8.4% | 99/4,456 | 8.2% |
| A40 greedy | 21.4 | 53.9% | 6.1% | 23.3% | 13.1% | 5.3% | 0/4,223 | 9.2% |
| A162 greedy | 21.3 | 51.4% | 6.6% | 40.3% | 21.8% | 10.0% | 60/4,379 | 6.1% |
| B40 sampled | 26.7 | 53.1% | 4.6% | 29.4% | 16.0% | 4.4% | 0/4,499 | 10.2% |
| B162 sampled | 27.9 | 56.1% | 4.4% | 31.3% | 16.7% | 9.0% | 2/4,608 | 10.0% |
| B40 greedy | 22.0 | 50.1% | 6.2% | 34.2% | 18.7% | 5.3% | 0/4,198 | 5.4% |
| B162 greedy | 26.5 | 52.0% | 5.3% | 32.7% | 17.8% | 7.0% | 0/4,322 | 5.2% |

For A, fewer sprint-bonus hits and fewer closely paired sprint transitions coexisted with more criticals, overrides and timely takeoffs. B's sprint-bonus share rose slightly in both modes without a corresponding rise in stop→start reports. Neither shows evidence of more frequent deliberate sprint resetting. Both spent less time blocking overall and used the sword less while far away, while more accepted incoming hits landed into active block. A useful block timing signal is present. The data do not isolate the effect of individual blocks on wins.

At ≥6 blocks A reduced upward aim at or above 20° from 41.1 to 22.7% sampled and from 43.2 to 8.1% greedy. B increased it from 7.7 to 14.0% sampled and from 3.6 to 12.5% greedy. Far use fell from 19.6 to 4.8% in sampled A and from 12.2 to 4.2% in sampled B. Far sneak fell from 6.1 to 3.8% and 6.2 to 3.4%. B improved far yaw alignment within 15° from 64.3 to 77.4% sampled and 64.3 to 89.1% greedy. A's corresponding alignment declined from 89.5 to 73.1% and 93.0 to 86.8%. Lateral input became less common in both, with substantially less bias in B. Both still often press attack beyond reach. A's efficiency gains occurred at comparable or lower CPS. B's sampled gains occurred alongside higher cadence and lower accepted hits per press.

### Pursuit, spacing and re-entry

Median first contact on the external panel moved from 15 to 13.5 ticks for sampled A and from 14 to 13 for sampled B. About 97–98% of recorded excursions returned to the 3.4-block band in every milestone. Re-entry delay stayed about 19 server ticks. On intervals starting at least four blocks apart with the opponent moving away, these late actors reduced the gap by >0.02 blocks on only 17–19% of ticks, broadly similar to 40M. In the same external fights, B162 sampled produced 239 sprint takeoffs at gaps ≥6 and 79 on measured fleeing intervals. A162 sampled produced 23 and 14. The greedy actors produced at most one far sprint takeoff each. A learned some combat-time jumping and B sampled learned sprint-jump actions in context. The external evidence leaves sustained interception unresolved.

A fresh 76-tick pursuit bank used a non-reentering escape controller. The direct sprint control achieved a valid visible pick in 64/64 catchable walk, turn, strafe and slowing scenarios, and 0/16 continuous-sprint controls. A sampled rose from 44/64 at 40M to 64/64 at 162M, with median recovery among successes changing from 31.5 to 32 ticks. B sampled rose from 56/64 at 40M to 64/64 at 162M and improved from 40 to 28 ticks. The direct controller's median was 23.5. All learned checkpoints went 0/16 on continuous sprint in both modes, with zero sprint takeoffs in the dedicated escape probe. A visible pick uses delayed opponent state. The actual server positions were within ideal geometric reach in only 20/64 A162 sampled and 12/64 B162 sampled cases, versus 4/64 direct. This measures chasing through the client and server systems, without implying the target was within three blocks of authoritative position at the attack.

Against HumanReentryLive the A/B final sampled policies won 17/24 and 18/24, compared with 17/24 apiece at 40M. The final greedy policies won 15/24 and 18/24. Tuned Spacer and FourRule remained more competitive in several cells. The script did not reproduce the frequency of successful opening criticals from the human trace, which limits its value as a substitute for that test.

The recorded-input fork reused 91 archived turn-and-run windows. At an anchor 150 ms before peak separation, both players were initialized once using available local and server snapshots. It then ran actual recorded human input deltas open loop against each policy's own causal decisions for up to 24 ticks. There were no later position injections. Clock phase, direct versus approximated 40 ms links and initial visible history could only be approximated. The original live-model control was rerun with the same approximations and fresh policy draws, which is essential to interpreting the results.

| Opponent in fork | Human first | Bot first | No hit | Human first with crit | Human net HP dealt |
|---|---:|---:|---:|---:|---:|
| Historical live trace, matched windows | 29 | 51 | 11 | — | +0.89 |
| Old policies in simulator | 9 | 66 | 16 | 9 | −0.13 |
| A162 sampled | 36 | 32 | 23 | 34 | +0.44 |
| A162 greedy | 65 | 3 | 23 | 61 | +0.98 |
| B162 sampled | 10 | 68 | 13 | 9 | −0.33 |
| B162 greedy | 1 | 83 | 7 | 1 | −0.64 |

The old-policy control underproduced the human's first hits and damage advantage by about 1 HP per window. The late checkpoints' relative results therefore provide a specific live hypothesis. A162 greedy repeatedly exposed a descending human hit in the forks. B162 was much better in the same initialized positions, but these open-loop tests cannot establish how it handles a human who adapts to its movement. They also cannot establish a melee jump-reset displacement benefit.

### Conditions and cadence

On the main sampled panel, A's score at 7–10 blocks increased from 57.9 to 65.4% and B's from 58.2 to 66.5%. At 12–16 blocks those changes were 64.0 to 69.2% and 60.7 to 67.7%. Close starts were 62.8 to 62.5% for A and 62.2 to 64.3% for B. In the moderate armor deficit group A increased from 32.5 to 53.7% and B from 27.6 to 48.8%. At seven or more armor points behind, final sampled scores were only 6.5 and 6.1%. Sword differences and matchup difficulty are also represented in these groups.

The latency intervention fixed geometry and equipment while changing both links. These are sampled half-credit scores over 64 mirrored fights per cell. The paired suites used B-73907, HumanReentryLive, Tuned Spacer and FourRule.

| Policy | 0 / 0 ms RTT | 40 / 40 ms RTT | 0 / 100 ms RTT | 100 / 0 ms RTT |
|---|---:|---:|---:|---:|
| A40 | 59.4% | 54.7% | 57.0% | 53.9% |
| A162 | 54.7% | 71.1% | 74.2% | 63.3% |
| B40 | 57.8% | 63.3% | 59.4% | 60.9% |
| B162 | 63.3% | 67.2% | 68.8% | 64.1% |

B improved across this sampled intervention. A improved with added delay and regressed on direct links in this matchup set. B162 greedy gained at equal 40 ms (78.1% vs B40 68.0%), while A162 greedy scored 60.2% at 0/0 against A40's 76.6%. These are exposure-dependent patterns across eight scenario seeds and four rivals. The lower apparent scores of the advantaged-RTT group in the main bank combine conditions with differing equipment and geometry. Use this controlled intervention when interpreting delay effects.

The 12/20/30 sweep changed only the subject's rolling budget, related observations and legal mask. The three-press per-tick cap stayed fixed. Each pooled cell contains 384 fights, across two lineages, two modes, six opponents and eight mirrored scenarios.

| Checkpoints | 12 CPS W/L/T · score | 20 CPS W/L/T · score | 30 CPS W/L/T · score |
|---|---:|---:|---:|
| 40M | 142/238/4 · 37.5% | 203/178/3 · 53.3% | 244/137/3 · 63.9% |
| 162M | 179/190/15 · 48.6% | 235/137/12 · 62.8% | 255/120/9 · 67.6% |

The late policies retained a meaningful cadence advantage, but both pooled lineages gained substantially at the lower caps too. At 20 CPS the final pair nearly matched the 40M pair at 30 CPS. This tests a budget intervention on policies trained at 30 CPS and leaves the opponent's budget unchanged.

## Reproduce and test live

The [managed round commands](SETUP.md#overnight-v2-rounds) select the reviewed weights and preserve normal recorder operation. The Java fixture matched all 737 exported decisions for A162, B162 and B120, with zero encoded feature drift and maximum logit error 1.91e−6. The two default actors were bundled and the local JAR passed its ZIP integrity check. This establishes fixture and export parity. The new checkpoints have no live fights yet.

Run from the native tracker worktree. The external archive remains local and unmodified. The reserved profiles were scored only.

```zsh
PY=../SwordBot/out/rl-venv/bin/python
RUN=out/sustained-v2-native-overnight-20261230-b
BASE=../SwordBot-rollout-mp/out/sustained-v2-20261229-152403
SUITE=out/v2-live-review/pvp_eval
REVIEW=out/v2-overnight-evaluation-repeat
"$PY" -B -m learning.sustained_overnight "$RUN" "$BASE" "$SUITE" "$REVIEW"
"$PY" -B -m learning.sustained_pursuit_audit "$REVIEW/models.json" "$REVIEW/pursuit.jsonl"
"$PY" -B -m learning.sustained_reentry_forks out/v2-live-review/live-excursions.jsonl \
  "$REVIEW/models.json" "$BASE/v2-164113-039002826.pt" "$REVIEW/recorded-reentry.jsonl"
"$PY" -B -m learning.sustained_overnight "$RUN" "$BASE" "$SUITE" "${REVIEW}-latency" --latency-audit
"$PY" -B -m learning.sustained_overnight "$RUN" "$BASE" "$SUITE" "${REVIEW}-challengers" \
  --challenger "A156=$RUN/v2-164113-156000775.pt" --challenger "B144=$RUN/v2-168307-144010019.pt"
"$PY" -B -m learning.sustained_overnight_report "$RUN" "$REVIEW"
python3 -B -m learning.sustained_progress "$RUN"
```

The original local results are in `out/v2-overnight-evaluation`, `out/v2-overnight-challengers` and `out/v2-overnight-latency`. The main folder contains raw fight rows, per-opponent and stratified JSON, CSV curves, both reciprocal matrices and the source model manifest. Those artifacts stay local.

Use the same unenchanted kit and latency for each actor first at 8 and 12 blocks. Alternate A162 and B162 in both modes and record deliberately repeated turn-away, descending re-entry, sword use and backsteps after the opening. Run a short repeat at close range as a trade control. This tests the strongest model-dependent result in the forks and leaves training for a separate decision.

## Sampled reciprocal cross-play

Cells show W/L/T from the row policy's perspective. Every other cell has 24 fights.

| Policy | A40 | A80 | A120 | A162 | B40 | B80 | B120 | B162 | B-73907 | FrozenV3 | FrozenV4 | FrozenApproach |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A40 | — | 12/12/0 | 12/12/0 | 11/13/0 | 12/12/0 | 10/14/0 | 11/13/0 | 11/13/0 | 12/12/0 | 12/12/0 | 14/10/0 | 13/11/0 |
| A80 | 12/12/0 | — | 12/12/0 | 12/12/0 | 12/12/0 | 13/11/0 | 12/12/0 | 11/13/0 | 13/11/0 | 14/10/0 | 13/11/0 | 12/12/0 |
| A120 | 12/12/0 | 12/12/0 | — | 13/11/0 | 13/11/0 | 12/12/0 | 13/10/1 | 11/13/0 | 13/11/0 | 14/10/0 | 14/10/0 | 13/11/0 |
| A162 | 13/11/0 | 12/12/0 | 11/13/0 | — | 13/11/0 | 11/13/0 | 11/12/1 | 10/14/0 | 12/12/0 | 12/12/0 | 15/9/0 | 14/10/0 |
| B40 | 12/12/0 | 12/12/0 | 11/13/0 | 11/13/0 | — | 12/12/0 | 11/13/0 | 12/12/0 | 14/10/0 | 12/12/0 | 13/11/0 | 12/12/0 |
| B80 | 14/10/0 | 11/13/0 | 12/12/0 | 13/11/0 | 12/12/0 | — | 11/13/0 | 11/13/0 | 12/12/0 | 13/11/0 | 12/12/0 | 15/9/0 |
| B120 | 13/11/0 | 12/12/0 | 10/13/1 | 12/11/1 | 13/11/0 | 13/11/0 | — | 11/12/1 | 14/10/0 | 13/11/0 | 13/11/0 | 14/10/0 |
| B162 | 13/11/0 | 13/11/0 | 13/11/0 | 14/10/0 | 12/12/0 | 13/11/0 | 12/11/1 | — | 14/10/0 | 16/8/0 | 12/12/0 | 14/10/0 |
| B-73907 | 12/12/0 | 11/13/0 | 11/13/0 | 12/12/0 | 10/14/0 | 12/12/0 | 10/14/0 | 10/14/0 | — | 12/12/0 | 12/12/0 | 12/12/0 |
| FrozenV3 | 12/12/0 | 10/14/0 | 10/14/0 | 12/12/0 | 12/12/0 | 11/13/0 | 11/13/0 | 8/16/0 | 12/12/0 | — | 13/11/0 | 12/12/0 |
| FrozenV4 | 10/14/0 | 11/13/0 | 10/14/0 | 9/15/0 | 11/13/0 | 12/12/0 | 11/13/0 | 12/12/0 | 12/12/0 | 11/13/0 | — | 12/12/0 |
| FrozenApproach | 11/13/0 | 12/12/0 | 11/13/0 | 10/14/0 | 12/12/0 | 9/15/0 | 10/14/0 | 10/14/0 | 12/12/0 | 12/12/0 | 12/12/0 | — |

## Greedy reciprocal cross-play

Cells show W/L/T from the row policy's perspective. Every other cell has 24 fights.

| Policy | A40 | A80 | A120 | A162 | B40 | B80 | B120 | B162 | B-73907 | FrozenV3 | FrozenV4 | FrozenApproach |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A40 | — | 12/12/0 | 12/12/0 | 12/12/0 | 12/12/0 | 12/12/0 | 12/12/0 | 11/13/0 | 14/10/0 | 13/11/0 | 12/12/0 | 13/9/2 |
| A80 | 12/12/0 | — | 9/15/0 | 12/12/0 | 12/12/0 | 10/14/0 | 9/14/1 | 11/13/0 | 15/9/0 | 14/10/0 | 13/11/0 | 12/11/1 |
| A120 | 12/12/0 | 15/9/0 | — | 12/12/0 | 12/12/0 | 11/13/0 | 13/11/0 | 9/15/0 | 13/11/0 | 13/11/0 | 13/11/0 | 12/12/0 |
| A162 | 12/12/0 | 12/12/0 | 12/12/0 | — | 13/11/0 | 15/9/0 | 13/11/0 | 13/11/0 | 16/8/0 | 16/8/0 | 14/10/0 | 12/12/0 |
| B40 | 12/12/0 | 12/12/0 | 12/12/0 | 11/13/0 | — | 12/12/0 | 12/12/0 | 12/12/0 | 14/10/0 | 16/8/0 | 13/11/0 | 12/12/0 |
| B80 | 12/12/0 | 14/10/0 | 13/11/0 | 9/15/0 | 12/12/0 | — | 11/13/0 | 11/13/0 | 13/11/0 | 12/12/0 | 12/12/0 | 14/9/1 |
| B120 | 12/12/0 | 14/9/1 | 11/13/0 | 11/13/0 | 12/12/0 | 13/11/0 | — | 11/13/0 | 17/7/0 | 15/9/0 | 12/11/1 | 13/11/0 |
| B162 | 13/11/0 | 13/11/0 | 15/9/0 | 11/13/0 | 12/12/0 | 13/11/0 | 13/11/0 | — | 15/9/0 | 14/10/0 | 13/11/0 | 13/11/0 |
| B-73907 | 10/14/0 | 9/15/0 | 11/13/0 | 8/16/0 | 10/14/0 | 11/13/0 | 7/17/0 | 9/15/0 | — | 12/12/0 | 10/11/3 | 12/12/0 |
| FrozenV3 | 11/13/0 | 10/14/0 | 11/13/0 | 8/16/0 | 8/16/0 | 12/12/0 | 9/15/0 | 10/14/0 | 12/12/0 | — | 11/12/1 | 12/12/0 |
| FrozenV4 | 12/12/0 | 11/13/0 | 11/13/0 | 10/14/0 | 11/13/0 | 12/12/0 | 11/12/1 | 11/13/0 | 11/10/3 | 12/11/1 | — | 12/12/0 |
| FrozenApproach | 9/13/2 | 11/12/1 | 12/12/0 | 12/12/0 | 12/12/0 | 9/14/1 | 11/13/0 | 11/13/0 | 12/12/0 | 12/12/0 | 12/12/0 | — |
