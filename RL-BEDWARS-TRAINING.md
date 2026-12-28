# Offline flat-ground Bedwars PPO

`learning.bedwars_train` starts a detached CPU worker. This experiment uses unenchanted equipment, body-yaw targeting and one left tap per client tick. The scheduler can count more taps, but long burst rates remain unvalidated. No live launcher or multiplayer controls are involved.

The runner uses independent per-tick yaw, pitch, forward/back, strafe, jump, sprint, attack, sneak and right-button heads. The right-button head chooses release, hold, press+hold, or tap. Observation features use the applied client state, tracker-visible opponent equipment and two recent action records. The legacy observation prefix and history preserve V3's feature semantics. Opponent HP, true coordinates, RTT, and authoritative item-use state are excluded from inference. The server provides damage and the terminal reward to PPO.

Sword, armor and start HP are sampled independently per role on expanded starts. The sword set is wood, stone, iron and diamond. Armor is leather head and chest with independent leather, chain, iron or diamond legs and boots. HP is uniform over 12–20. Distance bands are 2.6–6, 7–10 and 12–16 blocks with weights 30%, 55% and 15%. About 24% of training bouts rehearse close-range Max/Fixed in full diamond at 20 HP. Both player seats are used. Role RTT caps are independently applied from 80/80, 50/150 and 120/60 ms configurations. One-way split, jitter and client phase also vary. Training covers Easy, Medium, Grounded, OpeningCrit, Max, Fixed and CatchableRetreat. Counterstep stays in the final suite.

V3's encoder, seven old logits, output temperatures and value transfer directly. The newly added input columns start at zero. Greedy sneak and use start idle. Sampled training can explore all new actions with low initial probabilities. The frozen V3/V4 SHA-256 checks run at startup. A 24-bout comparison of transplanted and original V3 on identical choices with the two added controls idle found identical simulator ticks, packets and outcomes across 1,310 decisions. Maximum original-head logit and value differences were 1.91e-6 and 1.94e-7. This does not imply equality when the added actions are sampled, or after updates.

```sh
PYTHONPATH=. out/rl-venv/bin/python -B tests/bedwars_transfer_parity.py
```

## Selection and limits

The worker saves initial, latest, selected and periodic checkpoints using atomic rename, plus progress JSONL and evaluation JSON. Development conditions are fixed and distinct from train seeds. Promotion requires improvement of at least 0.015 on the development approach score and retention of Max and Fixed in both inference modes. Retention checks compare win and timeout rates within 12.5 percentage points and mean HP margin within 3 HP of V3. If no candidate qualifies, the transferred initialization remains selected. Final seeds are evaluated after selection, against frozen V3/V4, latest and selected. They add Counterstep, jumping critical openers and catchable retreats and never drive promotion.

The smoke has a 450-second wall limit including evaluation. The long mode has an eight-hour wall limit including final evaluation, evaluates about every 15 minutes and stops after six development checks without qualifying improvement. It does not automatically restart or overwrite a used output directory. STOP is cooperative at collection boundaries. The latest completed optimizer update is already checkpointed. `status` reads the worker lock and durable status. A stale running status with no held lock reports interruption. The only enabled mechanics are those in [BEDWARS-ACTIONS.md](BEDWARS-ACTIONS.md), with the [block-hit limitation](BLOCK-HIT-RESULTS.md#brief-block-interruptions).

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

The transferred initialization's greedy results were identical to frozen V3. Its sampled results missed all three retention checks, while the last PPO update missed greedy Counterstep retention. These are small holdout cells. The latest update's stronger Fixed scores are promising and insufficient for a promotion. **The overnight gate failed.** The next bounded experiment should compare gentler new-head exploration with a short retention warm-up, score earlier checkpoints, and use new independent evaluation seeds. Keep all controls independently selectable.

## Terminal commands

Run from the SwordBot root. The long-run launch command is recorded for when a smoke result passes. On the current artifacts it exits with an error before starting a worker or creating the overnight output directory.

```sh
# Launch is gated on the smoke result
out/rl-venv/bin/python -B -m learning.bedwars_train start --output out/bedwars-overnight-v1

# Check whether training is running or finished
out/rl-venv/bin/python -B -m learning.bedwars_train status --output out/bedwars-overnight-v1

# Read recent evaluation or follow progress
out/rl-venv/bin/python -B -m learning.bedwars_train progress --output out/bedwars-overnight-v1
tail -f out/bedwars-overnight-v1/progress.jsonl

# Stop gracefully
out/rl-venv/bin/python -B -m learning.bedwars_train stop --output out/bedwars-overnight-v1
```

Use `out/bedwars-smoke-v1` with the same status and progress commands to inspect the completed smoke.
