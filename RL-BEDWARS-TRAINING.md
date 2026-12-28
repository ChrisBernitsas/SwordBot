# Offline flat-ground Bedwars PPO

`learning.bedwars_train` starts a detached CPU worker. This experiment uses unenchanted equipment, body-yaw targeting and one left tap per client tick. The scheduler can count more taps, but long burst rates remain unvalidated. No live launcher or multiplayer controls are involved.

The runner uses independent per-tick yaw, pitch, forward/back, strafe, jump, sprint, attack, sneak and right-button heads. The right-button head chooses release, hold, press+hold, or tap. Observation features use the applied client state, tracker-visible opponent equipment and two recent action records. The legacy observation prefix and history preserve V3's feature semantics. Opponent HP, true coordinates, RTT, and authoritative item-use state are excluded from inference. The server provides damage and the terminal reward to PPO.

Sword, armor and start HP are sampled independently per role on expanded starts. The sword set is wood, stone, iron and diamond. Armor is leather head and chest with independent leather, chain, iron or diamond legs and boots. HP is uniform over 12–20. Distance bands are 2.6–6, 7–10 and 12–16 blocks with weights 30%, 55% and 15%. About 24% of training bouts rehearse close-range Max/Fixed in full diamond at 20 HP. Both player seats are used. Role RTT caps are independently applied from 80/80, 50/150 and 120/60 ms configurations. One-way split, jitter and client phase also vary. Training covers Easy, Medium, Grounded, OpeningCrit, Max, Fixed and CatchableRetreat. Counterstep stays in the final suite.

V3's encoder, seven old logits, output temperatures and value transfer directly. The newly added input columns start at zero. Greedy sneak and use start idle. Sampled training can explore all new actions with low initial probabilities. The frozen V3/V4 SHA-256 checks run at startup. A 24-bout comparison of transplanted and original V3 on identical choices with the two added controls idle found identical simulator ticks, packets and outcomes across 1,310 decisions. Maximum original-head logit and value differences were 1.91e-6 and 1.94e-7. This does not imply equality when the added actions are sampled, or after updates.

```sh
PYTHONPATH=. out/rl-venv/bin/python -B tests/bedwars_transfer_parity.py
```

## Continuation and promotion

The worker saves an initial checkpoint, the latest completed update, a development-selected checkpoint and periodic snapshots. Development and final seeds are disjoint from training, the comparison, and the archive audit. Mirrored seats share geometry and random streams. Sampled evaluation draws the original seven heads from the same per-match stream across models and uses a separate stream for sneak and right-click. Models can still experience different trajectories.

The eight-hour cap includes evaluation. Development scoring runs about every 15 minutes, using 70% approach and 30% full-diamond retention performance. Each score uses wins, timeouts and HP margin. The worker keeps the highest development-scoring candidate and continues through interim regressions. It stops after six evaluations without a 0.015 gain over the continuation watermark. The full per-match data and development retention flags remain available for diagnosis. No intermediate flag blocks training or promotes a checkpoint. The final eight minutes are reserved for evaluation. STOP takes effect at collection boundaries and leaves the most recent completed update intact.

Final promotion uses 128 duels per opponent and inference mode, consisting of 64 mirrored pairs. It uses a fresh seed bank and replaces the training retreat variant with HeldoutRetreat. The selected checkpoint is fixed before seeing that bank. It needs a lower 95% paired seed-bootstrap bound above 0.015 for aggregate approach improvement in both modes. Win-rate lower bounds for individual approach styles and Max, Fixed and Counterstep retention must stay within 12.5 percentage points of frozen V3. On the retention suite, timeout-rate upper bounds must stay within 12.5 percentage points and HP-margin lower bounds within 3 HP. These are per-metric intervals. Only a passing candidate receives a separate `promoted.pt`. The runner never writes to the original checkpoint or evaluation directories.

Optional `--historical` replaces about 15% of training opponents with a seeded mix of frozen sampled V3/V4. Their decisions use only each opponent's own client view and recent inputs. They retain their original seven actions. They add learned pressure styles without reducing the rest of the scripted roster to V3 derivatives. Their final independent-seed matchups are reported separately and excluded from the scripted promotion gates. Their common close-trading and pursuit biases make them unsuitable as the only opposition.

## First smoke result

`out/bedwars-smoke-v1` completed 251 finite PPO updates and 1,103,374 server ticks in 373.0 wall seconds, including held-out evaluation. Median update throughput was 3,207 ticks/s. PPO's median fraction outside the clipping window was 0.053%, with median approximate KL 0.00050. All expanded actions were sampled, with sneak on 3.08% of decisions and right-button actions other than release on 5.20%. No trained checkpoint qualified for promotion. At update 66 the development score was 0.716 versus V3's 0.714, short of the 0.015 margin. At updates 131 and 196 the checkpoints also failed greedy Max and Fixed retention.

Each held-out approach cell below covers 36 bouts across three opponent styles. Each close-range retention cell covers 12 bouts. The suite had zero timeouts.

| Policy and mode | Approach wins | Mean HP dealt / received | C02 per requested tap | Max | Fixed | Counterstep |
|---|---:|---:|---:|---:|---:|---:|
| V3 greedy | 28/36 | 14.77 / 10.98 | 40.7% | 10/12 | 4/12 | 12/12 |
| V3 sampled | 27/36 | 14.97 / 11.53 | 35.5% | 11/12 | 7/12 | 12/12 |
| V4 greedy | 28/36 | 15.33 / 11.39 | 40.6% | 12/12 | 6/12 | 12/12 |
| V4 sampled | 27/36 | 14.23 / 12.14 | 33.6% | 12/12 | 7/12 | 11/12 |
| Transferred initialization, sampled | 25/36 | 15.12 / 12.13 | 28.6% | 9/12 | 5/12 | 10/12 |
| Last PPO update, greedy | 28/36 | 15.17 / 11.02 | 46.6% | 10/12 | 8/12 | 10/12 |
| Last PPO update, sampled | 28/36 | 14.58 / 11.86 | 31.5% | 10/12 | 11/12 | 11/12 |

The transferred initialization's greedy results were identical to frozen V3. Its sampled results missed all three retention checks, while the last PPO update missed greedy Counterstep retention. These are small holdout cells. The latest update's stronger Fixed scores are promising and insufficient for a promotion. The original shared gate failed. This ruled out promotion under that check and left the learning signal unresolved. The continuation and promotion checks now use separate criteria.

## Matched comparison and archive audit

The current profile starts with 4.7% sampled sneak and 7.2% right-button exploration. Its expected full-diamond rehearsal share is 24%. The gentler bundle starts at 1.1% sneak and 1.8% right-button exploration, and increases rehearsal to 36%. It retains 50% approach starts at 7–10 blocks. This is a comparison of bundles and cannot isolate the effect of rehearsal from exploration. Both arms start with V3's preserved original weights, use the same PPO settings and seed, and train to about 96,000 ticks. The screening suite uses 24 duels per matchup and mode, sufficient for a directional continuation check. It is excluded from final promotion. The screening criterion requires a 0.015 improvement over the arm's own expanded initialization and a trained composite within 0.05 of frozen V3. This permits individual matchup regressions.

```sh
out/rl-venv/bin/python -B -m learning.bedwars_train start --compare --output out/bedwars-comparison-v2
out/rl-venv/bin/python -B -m learning.bedwars_train start --audit --historical --output out/bedwars-archive-audit-v2
```

### Comparison result

| Profile | PPO ticks | Composite before → after | Greedy approach wins before → after | Sampled approach wins before → after | Sampled Fixed wins before → after |
|---|---:|---:|---:|---:|---:|
| Current | 97,104 | 0.699 → 0.743 | 48/72 → 50/72 | 36/72 → 44/72 | 18/24 → 16/24 |
| Gentle plus more rehearsal | 97,792 | 0.759 → 0.736 | 48/72 → 44/72 | 42/72 → 42/72 | 20/24 → 16/24 |
| Frozen V3 | 0 | 0.787 | 48/72 | 46/72 | 20/24 |

Both arms ran 22 finite PPO updates. Median update throughput was 3,181 and 3,052 simulator ticks/s respectively. The gentler configuration reduced initial sampled disruption and showed weaker improvement over this budget. The current configuration passed the continuation screen with a +0.0435 composite gain and a −0.0440 gap to frozen V3. Sampled approach damage margin improved from +0.65 to +1.90 HP. These are results from one training seed and a small screening bank. They support an eight-hour investigation of the current profile and do not qualify either model for promotion.

### Archive result

The read-only audit evaluated the original smoke's last checkpoint and frozen V3/V4 on a separate seed bank with 128 duels per matchup and inference mode. Sampled win counts are below. Intervals are paired seed-bootstrap differences between the archived checkpoint and frozen V3.

| Matchup | V3 sampled | Original smoke latest sampled | Win-rate difference and 95% interval |
|---|---:|---:|---:|
| Fixed | 88/128 | 88/128 | 0.0 pp [−15.6, +15.6] |
| Counterstep | 124/128 | 118/128 | −4.7 pp [−12.5, +3.1] |
| Max | 114/128 | 106/128 | −6.3 pp [−17.2, +4.7] |

Greedy Counterstep was 128/128 for the original smoke checkpoint and 126/128 for V3. The larger suite did not reproduce the small-cell Fixed gain or the greedy Counterstep drop. On expanded approach, the original checkpoint's score difference was +0.038 greedy and −0.054 sampled, with both intervals crossing zero. The larger audit supports preserving the candidate for research and leaves promotion unearned.

The frozen opponents exposed different behavior from the scripted suite. V4 greedy timed out 28/128 times against frozen sampled V3 and 6/128 against frozen sampled V4, with zero timeouts in either sampled matchup. This supports evaluating and optionally training against historical policies as a minority of the mix. The two checkpoint styles share training ancestry, and the scripted mixture is the controlled starting point for the first overnight run. A reduced-budget integration check exercised historical sparring, checkpoint selection, stagnation stopping, and final reporting.

## Terminal commands

From the SwordBot root. The detached worker starts from frozen V3 and uses a fresh output directory. The command below uses the scripted mixture tested in the comparison. Add `--historical` to activate the optional frozen sparring mixture as a separate experiment.

```sh
# Launch
out/rl-venv/bin/python -B -m learning.bedwars_train start --profile current --output out/bedwars-overnight-v2

# Check status and progress
out/rl-venv/bin/python -B -m learning.bedwars_train status --output out/bedwars-overnight-v2
out/rl-venv/bin/python -B -m learning.bedwars_train progress --output out/bedwars-overnight-v2
tail -f out/bedwars-overnight-v2/progress.jsonl

# Request a graceful stop
out/rl-venv/bin/python -B -m learning.bedwars_train stop --output out/bedwars-overnight-v2
```
