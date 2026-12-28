# Evolving Bedwars league

## Existing cross-play

These are the prior pilot’s mirrored results. Each policy played ten rivals, 72 duels per rival and inference mode. Score is wins plus half of timeouts divided by 720. The half credit is for comparison and matchmaking. PPO scores a timeout as a loss. The raw ordered matrix with wins, losses and timeouts is in `out/bedwars-league-equipment-v1/crossplay.csv`. The companion `crossplay.md` prints every pair in both modes.

| Policy | Sampled score | Greedy score |
| --- | ---: | ---: |
| B-73907 | **54.4%** | 49.7% |
| FrozenApproach | 53.6% | 53.1% |
| E-73907 | 53.5% | 49.9% |
| FrozenV4 | 52.6% | **56.0%** |
| E-71069 | 50.8% | 51.9% |
| PriorB-63377 | 50.6% | 49.9% |
| A-71069 | 48.8% | 46.4% |
| A-73907 | 48.6% | 47.5% |
| FrozenV3 | 48.1% | 48.9% |
| B-71069 | 45.0% | 48.5% |
| PriorB-61011 | 44.0% | 48.3% |

- **Generalists.** B-73907 went 8–1–1 by sampled matchup, counting one tie in matchup score. FrozenApproach had the second-highest average in both modes. FrozenV4 led greedy, with 78 timeouts in 720 greedy bouts and 18 sampled. Frozen V3 remains the close-range scripted reference, with 93.1% sampled close-anchor wins in the prior panel versus 88.5% for the two B endpoints pooled.
- **Specialists.** FrozenApproach beat sampled B-73907 44–28. E-73907 beat PriorB-61011 44–28 and both A endpoints 42–30 and 44–28 in sampled play. Its targeted equipment arm lost ground on the severe-deficit scripted panel. All snapshots remain available for matchup-specific checks.
- **Non-transitive matchups.** Greedy E-73907 beat PriorB-61011 40–32, PriorB-61011 beat FrozenApproach 38–32–2, and FrozenApproach beat E-73907 40–30–2. The sampled matrix also had **B-71069 over FrozenV3 (38–34), FrozenV3 over A-71069 (40–32), and A-71069 over B-71069 (38–34)**. Individual margins are small and depend on the matchup panel and inference mode.

The proposed initial learner is B-73907 for its observed sampled matrix performance. The earlier B endpoint at seed 71069 had 45.0% sampled cross-play score, so the choice is specific to the checkpoint. These development results do not establish a generalization gain or qualify a checkpoint for promotion.

## Exact run configuration

- **Budget.** One run with seed 85703, up to 3,600 wall-clock seconds including initial and final evaluation, eight spawn workers, and 48 complete duels per PPO update. The safety ceiling is 20,000 updates. Both learner seats receive 24 duels per update. The same V3-expanded policy architecture and B-73907 weights and temperatures are used with a fresh Adam optimizer. The simulator uses independent client controls and client-visible observations, body-yaw targeting, a maximum of one attack tap per decision and unenchanted kits.
- **Objective.** Terminal-only reward, undiscounted returns (gamma 1), +1 for winning, −1 for losing or timing out. PPO uses learning rate 0.00003, GAE 0.95, clip 0.2, entropy coefficient 0.004 and three epochs.
- **Mixture.** 35% scripted, 25% sampled current-policy self-play, 20% sampled historical and 20% close-range rehearsal against Max/Fixed. The current opponent shares the frozen pre-update weights for all collection jobs in that update. The scripted pool is Easy, Medium, Hard, Max, Fixed, Rush, Reset, Critical, Reentry, Spacing and BlockTrade. Outside rehearsal, distance draws are 15% at 2.6–6 blocks, 70% at 7–10, and 15% at 12–16. The regular kit, health, yaw and asymmetric latency draws remain in place.
- **Historical selection.** The 11 previous matrix policies are SHA-256-verified and permanently pinned. B-73907 is omitted from the initial historical draw while it is the exact current snapshot. Ratings start from the sampled matrix. Every 300 updates, fresh mirrored, crossed development sparring with 24 bouts per rival refreshes the Beta(8,8)-smoothed scores. Half the probability mass is uniform. The other half is proportional to `4p(1-p)`. New snapshots enter at refreshes from the four most recent 100-update checkpoints, excluding the exact current policy. Up to two older milestones, for sampled close and crossed development gains of at least two points, also stay eligible. Retiring a policy from active sampling leaves its checkpoint in the local immutable archive.
- **Evaluation and stopping.** Every 100 updates, save and archive a checkpoint. Evaluate at update zero and every 300 updates using the fixed 864-bout development panel in each inference mode. The panel has 288 full-diamond close anchors and 576 crossed kit, distance and latency cases against scripts. For stagnation, give sampled close-anchor and crossed-script win rates equal weight. A two-percentage-point gain over the last accepted score resets the counter. Stop after five stale evaluations at or beyond update 1,500. The endpoint runs the development panel again if needed and plays 72 new mirrored bouts per mode against each of frozen V3, V4, FrozenApproach and B-73907. Matchmaking uses separate seeds. The final promotion holdout stays sealed.
- **Selective retention.** Distillation defaults to off. To compare it later, `--distill .03` adds a small KL term only to state samples from won close-range rehearsal bouts and only to legacy heads where V3 assigned at least 80% probability to one action. The teacher reads the same client-state features and legacy recent-action history. Sneak and right-click logits receive no direct teacher gradient. PPO still updates every action head and the shared encoder. There is no action mask or promotion requirement.

### Calibrated equipment challenges

The following caps use the earlier sampled development results for the same 16 assignments per policy in each cap cell. The scripts retain their normal range of difficulty. A seeded one-in-six draw within each of these four scripted styles replaces only equipment, using a uniformly drawn severity up to the cap. All other bouts retain ordinary independent kits, so incidental large deficits can still occur. This targets roughly 2.1% of all training duels and leaves close rehearsal intact.

| Script | Planned cap | Frozen V3 at cap | B-73907 at cap |
| --- | --- | ---: | ---: |
| Easy | Severe | 12/16 | 8/16 |
| Medium | Severe | 8/16 | 6/16 |
| Max | Moderate | 10/16 | 10/16 |
| Fixed | Mild | 6/16 | 8/16 |

Under a severe deficit, both references were 0/16 against both Max and Fixed. These small samples establish that the selected cap cells have observed wins. Expect rates to shift with initial health, spacing and latency. Mild is a 1–3 armor-point deficit with matched swords, moderate is 4–6 with matched swords, and severe is at least seven fewer armor points plus a weaker sword.

## Standalone launch

Run this from Terminal after approving the sustained experiment. The output name is timestamped to preserve earlier runs.

```sh
cd "$HOME/Desktop/Bedwars AI/SwordBot-rollout-mp"
run="out/bedwars-evolving-league-$(date +%Y%m%d-%H%M%S)"
nohup ../SwordBot/out/rl-venv/bin/python -B -m learning.bedwars_evolving_league \
  --output "$run" --seed 85703 --seconds 3600 --distill 0 \
  > "$run.log" 2>&1 < /dev/null &
pid=$!
printf 'PID %s\nRun %s\n' "$pid" "$run"
```

Use the printed run path in a fresh shell if needed. Check progress with `tail -f "$run.log"`. The local `progress.jsonl` stream records checkpoint digests, ratings, development scores and the final reason for stopping. `training.jsonl` and `evaluation.jsonl` retain per-duel outcomes and behavior counters. For a graceful stop, run `touch "$run/STOP"` once the output directory exists. The process finishes the current update and attempts endpoint evaluation within its remaining wall budget. Check for the `done` event and its `evaluation_complete` flag. No full run has been started.

## Verification

`PATH="../SwordBot/out/rl-venv/bin:$PATH" bash test.sh` passed all 184 discovered tests plus the Java and recorder checks. The new regressions verify fixed rollout shares, mirrored development banks, snapshot replacement across worker counts and the selective distillation gradient. A shortened two-update, eight-worker run exercised distillation, two rating refreshes, archival, the entry of a new historical checkpoint and endpoint evaluation. The full-size development and direct panels were also checked end to end without training. The short checks are pipeline evidence. They cannot measure the benefit of evolving opponents or distillation.
