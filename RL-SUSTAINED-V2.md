# Sustained V2 learning and league runbook

The original two-lineage run is complete. See [Sustained V2 results](SUSTAINED-V2-RESULTS.md) for the learning curves, native backend benchmark, managed checkpoints and proposed continuation budget.

## What the previous experiments established

| Evidence | What it supports for the next run |
|---|---|
| The [first pilot](RL-PROOF-OF-LEARNING.md), [isolated learning tests](RL-PILOT-DIAGNOSTICS.md), [greedy/sampled diagnosis](RL-CURRICULUM-DIAGNOSIS.md) and [action study](RL-ACTION-STUDY.md) | The pipeline can learn component tasks. Sampled control and transfer to stronger opponents are harder than greedy execution. Use sampled competence gates and retain greedy results for diagnosis. |
| [Human rounds](MANAGED-RL-COMBAT-RESULTS.md), [engagement](RL-ENGAGEMENT-BENCHMARK.md), [pursuit diagnostics](RL-PURSUIT-DIAGNOSTICS.md) and [imitation/pursuit comparison](RL-PURSUIT-LEARNING.md) | Close-range ability coexisted with poor pursuit, turn recovery and repetitive strafing. Targeted pursuit and rehearsal were informative, but the next run should train and evaluate whole duels. |
| [Expanded overnight run](RL-BEDWARS-OVERNIGHT-MP-RESULTS.md) | The 73.8M-tick V1 continuation demonstrated sustained throughput. Its 36.1M checkpoint improved approaches but failed sampled retention, and the endpoint degraded further. Save checkpoints throughout and keep a separate close panel. |
| [Mixed reward](RL-BEDWARS-REWARD-STUDY.md), [league pilot](RL-BEDWARS-LEAGUE-PILOT.md), [equipment replication](RL-BEDWARS-LEAGUE-EQUIPMENT.md) and [evolving league audit](RL-BEDWARS-PPO-AUDIT.md) | Damage potential showed no consistent gain; current-policy self-play gave a more promising retention signal. Equipment disadvantage, timeouts and eventual regression still need explicit measurement. |
| [Critic and optimizer comparison](RL-BEDWARS-CRITIC-COMPARISON.md), [actor-rate study](RL-BEDWARS-ACTOR-RATE.md), [gameplay coordination](RL-BEDWARS-COORDINATION.md), [architecture replication](RL-BEDWARS-AB-REPLICATION.md) and [credit assignment](RL-BEDWARS-CREDIT-ASSIGNMENT.md) | Keep balanced PPO batches, the separate critic, and actor GAE .95. Lower actor rates and retention preserved a mature initialization. Autoregression, recurrence and longer credit horizons did not establish a replicated competitive edge. Fresh actors use their own learning rate and have no permanent KL anchor. |
| [Exploiter comparison](SIMULATOR-ACCELERATION.md#completed-exploiter-comparison) | At 8M ticks per seed, 48- and 4,096-fight batches scored 50.1% and 51.3% sampled against archived opponents, versus B-73907's 50.1%. Treat larger rollouts as a statistical and throughput choice rather than an established source of competitive improvement. |
| [Matched V2 study](RL-NEXTGEN-PILOT.md) | Crossed sampled wins were 55.2% for frozen B-73907, 53.1% for continued V1, 46.4% for migrated V2, and 0% for fresh V2. Migrated V2 retained greedy performance at 66.7% versus 65.6% for B-73907. A fresh learner got just 220k ticks per seed and graduated by elapsed budget while still failing to land hits. This supports redesigning the foundation and allocating sustained compute. |

## What transfers from prior art

| Project | Training scale and reported throughput | Method and relevant lesson |
|---|---|---|
| AlphaStar, final Nature experiment | 44 days of league training, 32 TPUv3 devices per training agent, 16,000 concurrent matches per agent, and a 512-sequence learner batch. About 50k agent steps/s per learner was reported. | Supervised initialization, recurrent policies, off-policy V-trace-based RL, prioritized fictitious self-play and separate exploiter roles. Adopt fixed evaluation, historical diversity and eventual specialists. Use imitation as an optional way to accelerate the foundation. [Nature author manuscript and methods](https://storage.googleapis.com/deepmind-media/research/alphastar/AlphaStar_unformatted.pdf) |
| OpenAI Five | Approximately 2M frames per two seconds, with about 0.98–3.15M samples in full-run optimization batches and around ten months of continual training. | Distributed recurrent PPO, separately batched inference, approximately 80% latest-policy and 20% past-policy play, and fixed evaluation references. Protect training continuity, save snapshots and measure stable progress against fixed opponents. [Paper and appendices](https://cdn.openai.com/dota-2.pdf) |
| `rl-mc-pvp-bot` | 99.3B environment steps over 23,675 updates, 4,194,304 environment steps per update. The authors report 296,159 env-steps/s across training and 2.44M/s for the simulation-only benchmark. | Self-play PPO, a small GRU, NumPy state arrays, 32,768 parallel arenas × 128 rollout ticks in the main trainer. Batch persistent simulator state and policy calls. Its physics, timing, observation and camera-assist setup differ from SwordBot's. [Controller and training logs](https://github.com/robbiebusinessacc/rl-mc-pvp-bot/blob/f9182eac4f2402c7ddbbaa9c237e18939f060f6d/docs/04-controller.md) |
| SwordBot, this run | Two fresh lineages with ceilings of 40M server ticks each and eight hours shared. 96 complete duels per PPO update, at most 28,800 server ticks, with a separate learner decision count. Prior active fresh V2 was about 7.5k server ticks/s. Budget at 4–6k aggregate wall-clock ticks/s after allowing for evaluation and two-policy play until this run measures it. | Synchronous PPO and worker snapshots on the authoritative Python simulator. Two independent actors are scheduled by least training ticks, consuming one shared CPU pool. |

A game frame, an agent decision, and a server tick across one duel are different units. Keep simulator-only throughput, collection throughput, full PPO throughput, and learning per elapsed hour in separate columns. At a planning rate of 4–6k aggregate ticks/s, 80M ticks takes about 3.7–5.6 hours. If throughput or evaluations are slower, the eight-hour cap will save the reached checkpoints. The 40M ceiling per lineage is about 182× the 220k-tick pilot. It is an initial sustained test, not a prediction that the learner will beat B-73907.

## Curriculum

All stages use 0.5 s of versioned client-side history, body-yaw targeting, independent move/strafe, sprint, jump, sneak, right-button and expanded yaw/pitch controls. The offline run explicitly enables 0–3 presses and masks choices against the observed 30 CPS budget on each decision. Vary `--attacks 1|2|3` and `--cps` for later comparisons. The [live evidence](COMBAT-LIVE-V2-RESULTS.md) covers native triple dispatch and paced bursts. Sustained on-target PvP and sub-tick press spacing still have limited live coverage. The learner issues a count within one modeled client tick. Unenchanted equipment only. Actor inputs come from applied client state. The privileged critic remains separate.

| Stage | Training population | Advancement |
|---|---|---|
| Contact | 88% stationary passive, 12% limited retaliation. Low-health unarmored target, 2.36–2.9 blocks, modest initial aim offset. One accepted sword hit can end the duel. | At least 70% wins and at most 25% timeouts against Passive. |
| Retaliation | 15% contact rehearsal, 38% Limited, 37% Retaliation, 10% Easy. Some near and approach starts, lower target health, varied aim and latency. | At least 60% wins and at most 25% timeouts against favorable-HP Retaliation, with both close and approach starts. |
| Sparring | 10% Limited, 20% Retaliation, 35% Easy, 15% Medium, 5% Hard, 15% current self-play. Full mixed health and unenchanted equipment. | At least 50% wins and at most 25% timeouts against Easy. |
| League | 35% current self/other competent V2 lineages, 35% historical league and frozen references, 20% diverse scripts, 10% close rehearsal. Scripts include Easy through Max, Fixed, human-reentry, P4 and FourRule. | Keep training through the configured budget. Review fixed-panel and direct results before allocating more compute. |

Each gate requires two consecutive passes on disjoint 64-duel sampled banks at least 500k ticks apart. Failing a gate retains the current curriculum and preserves checkpoints. There is no elapsed-tick promotion or noisy early-stagnation cutoff. Until a peer qualifies its share falls to self-play. Historical sampling has a permanent half-share of B-73907, V3, V4 and the approach specialist when V2 archives exist, and otherwise draws entirely from permanent references. For the evolving half, all archived competent V2 checkpoints can be sampled. Current, peer and historical policies stay frozen for each collection wave. With a larger archive and adequate reciprocal samples, the next league can use existing [payoff-weighted sampling](learning/league_archive.py) and keep a uniform floor for specialists.

Use terminal reward +1 for a win and −1 for either loss or timeout. Preserve corrected balanced PPO, three epochs, GAE .95, undiscounted return, 1e-4 actor LR and 3e-5 critic LR. The fresh actor uses gentle trainable initialization biases for small camera turns, fewer clicks, and neutral jump/sneak/use. It has neither a legacy actor nor a scripted override. Optionally compare a separate one-time imitation initialization later using simulated demonstrations of target acquisition and clean approaches from multiple styles. Human traces should provide confidence-weighted examples only where inputs are observed or tightly bounded. Set aside independent human validation rounds and stop the imitation loss when PPO starts.

## Evaluation and acceleration

Gate banks, the fixed 192-fight crossed panel, and the final promotion bank are separate. The crossed panel includes novel combinations and crosses distance, armor, directional latency, geometry and seats. Evaluate B-73907 at startup on the same crossed and close panels. Each learner is scored at initialization, every 3M ticks, and at the tick-limited endpoint. Close retention has 96 bouts each against Max, Fixed and Counterstep per inference mode. Direct competition uses 96 reciprocal bouts per reference and mode, plus referenceable peer snapshots from the other lineage. Preserve each round and report sampled and greedy win, half-timeout competitive score, actual reward and timeout separately. Use grouping by distance, armor deficit, RTT and opponent. Compare win-point change per million ticks and per wall hour against each learner's tick-zero fixed-panel scores. Head-to-head against a changing peer is reported as a matchup between two identified checkpoints. Close retention and generalization inform subsequent checkpoint choice. They do not terminate training or open the sealed promotion holdout.

The behavioral scores cover contact, first accepted hit, alignment at distance, attempted attack counts, near/far taps, re-entry, inward movement against retreat, range distribution, jumps, velocity-adjacent takeoffs, sprint transitions, criticals and block state. A targetability check is an analytic pick proxy; damage acceptance comes from the simulator. Sprint restart and jump-near-velocity counts are timing proxies for techniques. Directional crouch, movement, and other policy actions remain available throughout. See the [future melee jump-reset plan](MELEE-JUMP-RESET-PLAN.md) for distinguishing actual melee displacement from projectile evidence.

Keep the Python scheduler authoritative for this run. The [picker](SIMULATOR-ACCELERATION.md#prior-art-and-implemented-scope) improved a script-only workload by 28% but 8,711→8,855 ticks/s in full PPO was within run variation. The [resident movement wave](NATIVE-EVENT-WAVE.md) reached 1.48M interactive ticks/s at width 128 before offline input pack, while batch-only gains and packed IPC varied with width. Neither establishes full-combat training throughput. This runner records collection time, PPO time, batch width and learner decision counts, and batches both current and peer V2 decisions within each cohort. Use those logs to choose the next native slice. If collection remains dominant, keep a native 128–512-arena shard alive through tracker, targeting, melee and feature batches, with reusable boundary buffers. Adoption requires recorded packet-replay and seeded combat outcome parity, followed by multiple warmed end-to-end runs at the same scenarios, policy/update settings and decision/tick budgets. Compare learning per tick and per hour before moving the authoritative training path.

## Standalone commands

Run from the multiprocessing worktree. Choose a new run name each time. The eight-hour budget is shared across both learners and includes evaluations. A stop request completes at most the current training update or evaluation wave and writes atomic final checkpoints. A budget ceiling leaves up to 299 ticks per lineage unused instead of shortening a duel. Logs report cap exit and the actual ticks trained. Checkpoints include actor, critic, optimizer and scenario stream state. This command starts new learners. See [Continuation](#continuation) to resume a run into a new output directory.

```zsh
cd "$HOME/Desktop/Bedwars AI/SwordBot-rollout-mp"
PY="../SwordBot/out/rl-venv/bin/python"
RUN="out/sustained-v2-$(date +%Y%m%d-%H%M%S)"
nohup caffeinate -i "$PY" -u -B -m learning.sustained_v2 \
  --output "$RUN" --ticks 40000000 --seconds 28800 \
  --seeds 164113 168307 --workers 8 --fights 96 --width 12 \
  --attacks 3 --cps 30 --checkpoint-every 1000000 \
  --gate-every 500000 --eval-every 3000000 \
  > "$RUN.log" 2>&1 < /dev/null &
printf 'Run directory: %s\n' "$RUN"
```

Use the printed path to restore `RUN` in a new shell. The process ID is written after the inputs are verified.

```zsh
ps -p "$(cat "$RUN/pid")" -o pid=,etime=,command=
tail -F "$RUN.log"
jq -c 'select(.kind == "evaluation") | {lineage,ticks,bank,mode,wall_seconds,win:.result.win,score:.result.score,timeouts:.result.timeouts,win_points_per_million_ticks,win_points_per_wall_hour}' "$RUN/progress.jsonl"
jq -c 'select(.kind == "finished")' "$RUN/progress.jsonl"
touch "$RUN/STOP"
```

Each run writes its exact schema, configuration and reference hashes into `config.json`. Raw evaluation rows, progress, historical policies and every scheduled checkpoint remain under the run directory. The runner has no Minecraft runtime or network dependency.

## Preflight results

- Two-worker end-to-end smoke finished on its tick ceiling, saving at 1,658 and 1,723 ticks. It exercised checkpoint creation, the evaluation banks and a contact-to-retaliation transition using deliberately tiny gate samples. These duel counts test wiring.
- A separate STOP smoke exited cleanly after a training update and saved the completed 286-tick state.
- One eight-worker league-shaped preflight collected 96 fights and 24,288 server ticks, including current, peer, historical and specialist opponents. Collection took 3.18 s and PPO took 1.07 s (5.71k ticks/s combined after worker warmup). Rollout-to-learner joint log-probability error was 3.81e-6 across 24,180 decisions. Both minibatch bounds were 930. This single update is a throughput check. The run's long-run speed and competitive strength still need measurement.

## Continuation

The native worktree runner writes `continuation.pt` at startup, after scheduled checkpoint updates, and at graceful exit. The bundle commits both learners together, including model and Adam states, scenario RNG and global CPU RNG, curriculum and gate cursors, evaluation baselines, update counters, historical opponent order and archive hashes. It records the byte lengths of both flushed logs. After abrupt exit the latest bundle may precede the end of the logs. A continuation copies the committed prefixes into a new run and repeats later uncommitted work as needed. It leaves the original logs and every model file in place. Scheduled checkpoints are governed by the existing `--checkpoint-every` interval.

The currently running original version has no bundle. After that process has exited normally, the new runner imports its final pair of checkpoints from the `finished` event, checks the per-lineage counters against the progress log and reconstructs curriculum and evaluation cursors. The original rollout/scenario and PPO shuffle RNG streams are saved directly or derived from the saved seeds and update counters. The old format did not store global Torch or Python RNG state. Its training uses explicit rollout, scenario and optimizer generators. This importer supports the original sustained runner at `4ca2056` and refuses ambiguous legacy crash recovery. A stopped run with a clean `finished` record qualifies. Completed evaluation banks are preserved and reused. The importer refuses a live source PID and never writes into the source directory.

### Continue the original run after benchmark review

Run from the separate native worktree. Choose the total server-tick ceiling and the additional wall-clock budget after reviewing the original results. The numbers below are an example that adds headroom beyond the original 40M-per-lineage ceiling. With no overrides, continuation inherits the existing profile and limits. Leave the fight count unchanged when selecting an arena width. A width above the inherited fight count cannot increase training batch size.

```zsh
cd "$HOME/Desktop/Bedwars AI/SwordBot-native-tracker"
PY=../SwordBot/out/rl-venv/bin/python
SOURCE=../SwordBot-rollout-mp/out/sustained-v2-20261229-152403
jq -c 'select(.kind == "finished")' "$SOURCE/progress.jsonl"

for name in engagement-baselines bedwars-overnight-mp-v1 bedwars-league-pilot-v2 \
            bedwars-league-equipment-v1 critic-probe-independent-v1; do
  [[ -e "out/$name" ]] || ln -s "../../SwordBot-rollout-mp/out/$name" "out/$name"
done

"$PY" -B -c 'from physics.native_event_wave import build; build("out/wave-ppo.so")'
RUN="out/sustained-v2-resume-$(date +%Y%m%d-%H%M%S)"
nohup caffeinate -i "$PY" -u -B -m learning.sustained_v2 \
  --resume-from "$SOURCE" --output "$RUN" --ticks 50000000 --seconds 14400 \
  --rollout-backend native --native-library out/wave-ppo.so \
  --allow-backend-change > "$RUN.log" 2>&1 < /dev/null &
printf 'Continuation directory: %s\n' "$RUN"
```

To continue the original run on Python, omit the last three collector options and keep the log redirection. To switch back from a native source, specify `--rollout-backend python --allow-backend-change`. Add `--width N` only after matched parity and throughput review. Different training batch widths can change floating-point inference and eventually sampled action choices. The original evaluation width is carried forward. The importer checks the full observation/action schema, reward and optimizer settings, frozen snapshots and critic initializer hashes, and the recorded PyTorch version when available. Changing a backend, width, or native binary requires explicit acknowledgement. Previous timing and learning history follow the run, and `--seconds` starts a fresh wall-clock budget. Use the same monitoring commands above with the new `RUN`. In copied progress logs, use the last `started` or `resumed` event to identify the current invocation before interpreting a `finished` event.

### Continuation verification

A small deterministic two-lineage test executed real PPO updates and both collectors. Splitting at 15 updates reproduced uninterrupted Python weights, Adam state, scenario streams, counters, archive labels and evaluation coverage exactly. Switching the continuation to native reproduced the training scenario stream and outcomes and matched final weights and optimizer tensors within an absolute tolerance of 0.000005. Small synthetic evaluator rows forced gates, evaluation and archive transitions within the test budget. The test also checks live-PID rejection, uncommitted log-tail recovery, source immutability, incompatible options, and reconstruction of a legacy gate transition logged after a checkpoint. The original active run's configuration and frozen hashes were verified read-only. Its final snapshots were left for post-run import.

### Decision after the first live evaluation

See [Sustained V2 live results](SUSTAINED-V2-LIVE-RESULTS.md). The staged native run remains a
matched continuation from the immutable final checkpoints. Use a 70M total tick cap per lineage,
96 complete bouts per update and native width 96. Keep the original 30 CPS/three-press schema for
this continuation. Compare 8/12/20/30 CPS on fixed evaluation banks separately. A subsequent,
explicit curriculum revision can allocate a minority of the existing scripted share to held-in
re-entry, blocker and spacer challenges. The independent suite's reserved combinations and final
promotion holdout stay outside checkpoint selection and training.

### Overnight run review and progress dashboard

The native eight-hour segment and fresh evaluations are documented in the
[overnight review](SUSTAINED-V2-OVERNIGHT.md). Show cumulative and segment time, both
lineages' ticks, throughput, recent training outcomes and the latest completed test results.

```zsh
cd "$HOME/Desktop/Bedwars AI/SwordBot-native-tracker"
python3 -B -m learning.sustained_progress out/sustained-v2-native-overnight-20261230-b
```

For an active run, substitute its directory and add `--watch 10` to refresh every ten
seconds. Ctrl-C exits the reader. Copied finish markers from earlier segments are replaced
in the display when a later resume is logged.

## Next league and native collection design

The [162M live and cadence review](SUSTAINED-V2-LIVE-162-RESULTS.md) measures which
fight improvements survive capped click budgets and gives the design for a matched
fixed-cap, random-cap and staged-cap experiment. Start there before changing the
continuation configuration.

Use independent lineages with predominantly current and historical self-play after
foundation gates. Keep an immutable reference floor and an evaluation-only bank.
League snapshots and specialist exploiters should compete for places based on reciprocal
results, with a sampling floor to preserve strategically different opponents.

The next throughput increment is per-arena or per-role combat schema parameters,
automatic native resets with indexed seeds, then fixed-length rollout fragments. The
native V2 encoder currently takes one CPS limit per wave. First validate mixed
limits against Python in the same batch. Separate arena width from PPO decision count,
maintain per-arena packet/observation history across fragment boundaries, and bootstrap
the critic at administrative or collection cuts. Keep genuine terminal loss handling
separate. Freeze acting weights during collection and explicitly handle the transition
to a new snapshot on continuing arenas. Never label a rollout break a defeat.

Measure warmed widths 96, 128, 256, 512 and 1024 and compare collection, inference,
PPO, resets and RSS at matched data volume. Batch historical inference by snapshot,
retaining independently seeded opponent assignments even when grouping decisions.
Use rotating cohorts of snapshots to avoid sparse historical inference batches.
Count reciprocal competitive improvement per million server ticks and per wall-hour
before adopting a faster collector. The upstream array/reset architecture is useful
without assuming its reported steps/s transfer to packet-causal SwordBot.

Keep terrain and goalless/waiting behavior as separate holdouts while validating
platforms, bridges, missing floor, edge sneak, knockback and voids against the Python
reference and later owned-localhost traces. Progress from flat-ground rehearsal to
terrain duels, then block placement after inventory, held-item and block update parity.
All existing validated combat actions and client-visible observation rules still apply.
