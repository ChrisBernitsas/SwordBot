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
