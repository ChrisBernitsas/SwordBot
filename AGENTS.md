# SwordBot: Minecraft 1.8.9 combat research

The original planning and build session is preserved in [swordbot-handoff.md](swordbot-handoff.md).

## 1. Goal
- SwordBot is the general combat intelligence research component of Bedwars AI. Flat-ground 1.8.9 sword duels are the first curriculum stage.
- Later combat covers varied equipment, enchantments, health, terrain, bridges, void awareness, block interactions, bows, knockback sticks, fireballs, pearls, TNT, potions, mobs, consumables, and combinations of these mechanics.
- Design for interruptible and composable skills, partial observability, temporal memory, and context-dependent tactical objectives. Use key/mouse-style controls and information available to the player.
- Keep SwordBot and Bedwars Bot in separate repositories. Bedwars Bot owns general telemetry, world belief, and strategic decision-making. See the [combat roadmap](COMBAT-ROADMAP.md).

## 2. How the user likes to work
Step by step, wants to understand why before building, short plain answers, uses the tools they already have.

## 3. Current progress and Git workflow

| Milestone | State |
|---|---|
| Local scripted bot and recorder | Scripted bot runs only in singleplayer or on localhost. Recorder 0.2 builds against Forge and has live localhost validation. |
| Knockback | Validated isolated normal and sprint punches with the recorder and checked the physics against mapped Java. See [KNOCKBACK-EXPERIMENT.md](KNOCKBACK-EXPERIMENT.md) for remaining live horizontal discrepancies. |
| Flat-ground movement | Validated against mapped Java and replayed all 21 recorded post-hit trajectories. Active inputs have deterministic coverage. |
| Melee damage and hurt resistance | Validated against 2,304 mapped Java cases through commit `0bde92a`. Live traces confirm stronger overrides and several rejection cases. Exact boundary timing remains pending. |
| Hit detection and attack admission | Deterministic Survival targeting, click timing, and server admission checked against mapped Java. See [physics/README.md](physics/README.md#client-targeting-and-server-attack-admission). |
| Player collision | Server push scans validated against 2,799 mapped Java cases. The normal-punch reanalysis finds plausible collision contributions, with exact hit-time motion still unobserved. See [physics/README.md](physics/README.md#player-to-player-collision). |
| Integrated duel | Deterministic zero-latency flat-ground duel with separate client and server state. Integrated interactions have regression coverage. Live-confirmed corrections separate effective attack damage, sprint-only server motion and ordered movement handlers. The default free-running schedule remains idealized. See [physics/README.md](physics/README.md#deterministic-flat-ground-duel). |
| Causal scheduling | Independent client and server clocks, packet stage logging, per-connection FIFO and delay hooks have deterministic coverage. The scheduler separates explicit sword release from the held key and sends final S06 health when a queued movement report follows lethal damage. The timing follow-up still shows 569 movement/attack order mismatches over 814 scored ticks. |
| Simulated latency | Per-player directional delays and FIFO jitter, independent phases, frame task draining and client catch-up are implemented. Deterministic timing and combat cases pass. Aggregate comparison against both localhost captures and remaining timing differences are in [DUEL-LATENCY-RESULTS.md](DUEL-LATENCY-RESULTS.md). Live injected delay remains pending. |
| Localhost duel validation | The [timing follow-up](DUEL-TIMING-RESULTS.md) confirms both clients’ markers, all 24 damage handlers, and 11,264 movement-handler motion comparisons. Lunar retained block across two false held-use spans. Observed packet ordering is checked separately from prediction. Opposed simultaneous attacks remain pending. |
| Benchmark and reference opponents | Four observation-only simulator opponents match the Java decision and mouse-turn fixture. [DUEL-BENCHMARK.md](DUEL-BENCHMARK.md) records worker scaling, profiling, outcome metrics and the compiled-batch recommendation. |
| Combat schema v2 | [Versioned combat controls and observations](COMBAT-SCHEMA-V2.md) add wider mouse bins, a rolling click budget, optional client feedback and longer history. Frozen adapter and native spatial-row parity pass. The [localhost follow-up](COMBAT-LIVE-V2-RESULTS.md) verifies native triples, paced input and the grounded S12 jump boundary. Multi-tap training remains opt-in and gated. |
| Next-generation learning pilot | The [matched four-arm study](RL-NEXTGEN-PILOT.md) found preserved greedy strength with migrated V2, weaker sampled retention and no fresh-policy transfer. See the [melee jump-reset plan](MELEE-JUMP-RESET-PLAN.md) for the pending localhost mechanics follow-up. |
| Sustained V2 roadmap | The standalone [competence-gated league runner](RL-SUSTAINED-V2.md) prepares two independently initialized learners with the validated offline click envelope. Both fresh learners completed nearly 40M ticks each and exceeded 50% against the four fixed archives in both inference modes on the run panel. [Results](SUSTAINED-V2-RESULTS.md) include a fresh crossed evaluation and a measured 1.65× production PPO speedup with the native collector. [Managed rounds](SETUP.md#sustained-v2-rounds) support both selected snapshots. The [continuation workflow](RL-SUSTAINED-V2.md#continuation) restores both lineages from an atomic bundle or imports the original run after it exits. Frozen references and the promotion bank stay separate. |
| Human re-entry benchmark | [Recorded disengagement reconstruction](HUMAN-REENTRY-BENCHMARK.md) covers all three managed captures and keeps a separate observation-only offline opponent. The wider yaw sweep confirms a motor-fidelity gap without consistent strength gains. The reference simulator and frozen policies stay intact. |
| Client fidelity | Live captures confirm rejected sprint attack motion, packet-driven opponent position, head yaw and ground transitions. Both tested clients pick with body yaw during flicks. The scheduled simulator offers a shared body-yaw option with stock head yaw as the default. All eight settled live reach and lateral controls matched mapped picks and wire outcomes. The autonomous localhost suite validated movement, stationary targeting, combat, and same-tick and consecutive-tick native click pairs. Native input delivery can require a bounded retry. See [DUEL-FIDELITY-RESULTS.md](DUEL-FIDELITY-RESULTS.md). |
| Flat-ground Bedwars actions | The [first expansion stage](BEDWARS-ACTIONS.md) adds sneak, right-button press/hold/release, an opt-in cadence head, and seeded per-player unenchanted armor and HP. The [localhost control](BLOCK-HIT-RESULTS.md) verifies block-hit click dispatch and isolates short post-hit use interruptions whose inventory cause remains unobserved. The [offline expanded PPO runner](RL-BEDWARS-TRAINING.md) transfers V3 into the independent control space. Enchantments remain disabled. Frozen V3/V4 and pursuit checkpoints remain available. |
| Rollout multiprocessing | [Phase 1](RL-ROLLOUT-MULTIPROCESSING.md) adds opt-in seeded per-duel streams and parallel full-cohort collection for Bedwars PPO. Deterministic worker-count and optimizer parity checks pass. Throughput benchmarking remains pending. |
| Mixed curriculum | The [staged design](RL-BEDWARS-MIXED-CURRICULUM.md) separates armor from rehearsal, adds verified scripted styles and two frozen historical opponents, and defines an undiscounted terminal objective and crossed holdout. One- and two-worker collection passed parity. The [matched reward study](RL-BEDWARS-REWARD-STUDY.md) found no consistent gain from damage potential and identified sampled close-range retention loss. Terminal-only is the proposed first league baseline. |
| League pilot | The [first matched terminal-reward pilot](RL-BEDWARS-LEAGUE-PILOT.md) compares scripted training with 25% frozen-within-rollout current-policy self-play. Self-play improved sampled close retention and direct candidate matchups. Severe equipment disadvantage and novel-opponent transfer remain priorities for the next bounded comparison. The promotion bank remains sealed. |
| Equipment league pilot | The [fresh-seed comparison](RL-BEDWARS-LEAGUE-EQUIPMENT.md) replicated a smaller sampled retention gain from 25% self-play. Targeted Max/Fixed rehearsal produced zero severe-deficit training wins. The local historical archive and tested cross-play weight sampler are ready for the next bounded comparison. |
| Training | The first bounded [offline flat-ground PPO pilot](RL-PROOF-OF-LEARNING.md#pilot-results) completed 359,386 training ticks across three seeds. No greedy checkpoint improved on scripted Medium. The [diagnostic suite](RL-PILOT-DIAGNOSTICS.md) confirmed learning through passive combat and failed the scripted Easy gate. The bounded [PPO curriculum](RL-CURRICULUM.md) adds independent action heads, a staged Easy gate and a fixed-rule sparring benchmark. The [curriculum diagnosis](RL-CURRICULUM-DIAGNOSIS.md) records the Retaliation sampling plateau and the next bounded comparison. The [action and memory study](RL-ACTION-STUDY.md) favors short-budget feed-forward control with recent actions and independent inputs. The [detached feed-forward runner](RL-FEEDFORWARD-TRAINING.md) compares per-head movement and jump temperatures and allows bounded continuation only after fresh Retaliation, Easy and retention gates. |
| Evolving league | The [60-minute offline configuration](RL-BEDWARS-EVOLVING-LEAGUE.md) activates weighted historical sampling, immutable archives, and calibrated kit challenges. Frozen references stay pinned. Optional selective V3 distillation is off by default. The sustained run awaits authorization and the promotion holdout remains sealed. |
| League PPO audit | The [completed league audit](RL-BEDWARS-PPO-AUDIT.md) reproduced rollout probability and reward calculations, found unequal final minibatch weighting and critic support violations, and measured large cumulative aiming drift. The proposed bounded comparison awaits authorization. |
| PPO critic comparison | The [matched two-seed comparison](RL-BEDWARS-CRITIC-COMPARISON.md) corrected feed-forward minibatch balance and evaluated an isolated privileged critic and selective B-73907 retention. The critic improved outcome prediction and retention lowered policy drift. Frozen B-73907 still leads sampled evaluation. The promotion holdout remains sealed. |
| PPO actor learning rate | The [matched configuration-D comparison](RL-BEDWARS-ACTOR-RATE.md) tested full, half and quarter actor rates with the same critic and league. Quarter retained sampled skill best and had a small direct edge on two seeds. Competitive improvement remains uncertain and the promotion holdout remains sealed. |
| League coordination evaluation | The [fresh reciprocal evaluation and frozen action probes](RL-BEDWARS-COORDINATION.md) retain quarter-rate D and frozen B-73907. Direct play is near parity, and reducing action switching or increasing modal co-selection did not improve wins. A matched conditional-head and recurrent architecture comparison awaits authorization. |
| League architecture pilot | The [matched two-seed 2×2 pilot](RL-BEDWARS-ARCHITECTURE-PILOT.md) verifies autoregressive likelihoods and recurrent PPO with balanced decision batches. The feed-forward conditional actor leads scripted sampled results. The GRU conditional actor leads greedy direct results. Neither improved sampled direct strength over the frozen initializer, and the promotion holdout remains sealed. |
| A/B architecture replication | The [three-seed replication](RL-BEDWARS-AB-REPLICATION.md) found no sampled competitive gain from autoregressive heads against archived learned opponents. Further architecture tuning stops here. The next proposed comparisons target longer policy credit and independently initialized self-play learners. The final promotion holdout stays sealed. |
| Actor credit assignment | The [three-seed matched comparison](RL-BEDWARS-CREDIT-ASSIGNMENT.md) held critic targets fixed while testing .95, .99 and Monte Carlo actor credit. Longer-horizon estimators raised raw variance. The .95 control led sampled archived cross-play, and the proposed next test introduces an independently initialized actor lineage. The promotion holdout stays sealed. |
| Frozen batch-size probe and exploiter | The [frozen B-73907 probe and standalone workflow](RL-BEDWARS-EXPLOITER.md) compare 48, 512 and 4,096-fight actor gradients. The planned offline 48-versus-4,096 exploiter uses equal simulator-tick budgets and no retention. Tiny exact-budget smokes passed. The completed 32M-tick comparison found no decisive breakthrough. The promotion holdout remains sealed. |
| Simulator acceleration | The [first native benchmark](SIMULATOR-ACCELERATION.md) archives the exploiter results and reports a differential-tested C++ flat-floor picker, ~28% faster scripted simulation and no established end-to-end PPO speedup. Python remains authoritative. |
| Native event-wave prototype | The [movement shard](NATIVE-EVENT-WAVE.md) keeps per-arena client and server motion and packet queues resident across batched input requests. Projected synthetic events and recorded movement match Python. Historical batching and packed IPC remain opt-in. Full native combat and production integration are pending. |
| Resident tracking and targeting | The opt-in [native tracker frontier](NATIVE-RESIDENT-TRACKING.md) matches Python packet stages, receiver motion and cache-pick results, including the archived tracker receipts. It exposes a dense V2 spatial prefix. Full observation and melee acceleration remain pending. |
| Stage 1 terrain | [Static platforms, bridges and void combat](TERRAIN-STAGE1.md) have Python and native parity coverage. Local edge trials are prepared. Administrative truncation and partial feed-forward PPO credit are opt-in for future collectors. |
| Native combat and V2 batches | The opt-in [resident combat wave](NATIVE-RESIDENT-COMBAT.md) adds damage, knockback, client feedback and the full V2 decision tensor with rolling click masks. It matches Python in seeded duels and archived recorded-boundary probes. See the [optional native PPO collector](NATIVE-PPO-COLLECTION.md) for trajectory and optimizer parity, the managed-round PvP explanation and the deferred width benchmark. Python remains the default. |

The [completed resident league review](RESIDENT-LEAGUE-REVIEW.md) verifies both 60M-decision budgets, selects A223/B223 on fresh evaluations, and analyzes the 72-round live follow-up and client-side rejected-attack slowdown. The [first live terrain trial](TERRAIN-EDGE-RESULTS.md) now confirms the bridge-edge movement.

The [resident league follow-up](REENTRY-RESIDENT-NEXT.md) records the 2,728-bout re-entry search, native performance, cutoff and voxel parity, and the next flat-ground launch plan. The player-driven terrain gate remains pending.

The [specialist, terrain and throughput results](NATIVE-TERRAIN-SPECIALISTS.md) validate optional resident static terrain and parallel rollout shards. The new re-entry presets remain offline benchmark opponents outside the current league defaults.

The [Round 19 video audit](COMBAT-INTEGRITY-ROUND19.md) independently reproduces the approach in stock Java and isolates a stale authoritative sword-use interval. The loopback recorder now captures hotbar stack corrections. Keep the new default of 10 CPS and the shared HUD editor separate from policy behavior.

Use the private [ChrisBernitsas/SwordBot](https://github.com/ChrisBernitsas/SwordBot) repository as `origin`. Preserve its independent history and check the branch and worktree before editing. Use focused phase or feature branches and pull requests for changes that need review, as in Bedwars Bot. Keep `main` as the validated baseline.

Run `bash test.sh` and the relevant targeted checks before committing. At meaningful milestones, commit independently tested components with their tests and documentation, push the validated branch, and verify the remote ref matches the local commit. Record the distinction between automated tests, mapped Java comparisons, and live evidence. Keep credentials, game account files, raw recordings, JARs, server worlds, generated dependencies and build output local. Keep [RESEARCH.md](RESEARCH.md) incremental and record verification status.

The [sword-use audit](COMBAT-INTEGRITY-SWORD-USE.md) validates stock sword wear, hotbar correction and silent use clearing. Python and native event waves model these updates. Rebuild the native wave for ABI 11. Physical stock-client confirmation remains pending.

The [CompMC terrain checkpoint comparison](COMPMC-TERRAIN-CHECKPOINTS.md) documents the private-duel model catalog, matched offline cross-play and corrected 30M continuation report. Keep the exact-target and manual-arming guards in place.

The [long-start checkpoint and terrain audit](CHECKPOINT-BEHAVIOR-AND-TERRAIN.md) records matched 6–20-block approaches, sprint reset evidence, an elongated course with Python/native cutoff parity, recorder interoperability and the next multiscale observation plan.

The [opt-in multiscale terrain upgrade](MULTISCALE-TERRAIN.md) preserves the radius-two grid, adds client-visible near and far support around both players, and migrates A-low245/B-low245 with neutral initial logits. The matched working pilot and independently gated overnight launcher are separate from the original radius-two launcher.

The [multiscale overnight review](MULTISCALE-OVERNIGHT-REVIEW.md) compares the Low245 references, early cuts and endpoints on fresh matched banks. The original radius-two grid drives the clearest safety benefit. The appended inputs change decisions, but the ablations show little consistent competitive benefit on the tested courses. Use the measured bridge gains and the contested-edge recovery limits to plan the next bounded pilot.

The [unified passive recorder](UNIFIED-PASSIVE-RECORDER.md) adds opt-in compressed client terrain, entity, inventory, protocol and policy evidence. Keep CompMC recording scoped to confirmed authorized private duels. Use the localhost fixture and provenance rules before interpreting captures.

The [matched multiscale contested pilot](MULTISCALE-CONTESTED-PILOT.md) compares 12M-decision continuations from A-2147 and B-611. It keeps the redirection diagnostic outside the training population and carries the unified passive recorder into the multiscale private-duel build.

## 4. Environment
- The current benchmark host reports Mac16,1, Apple M4 (4 performance and 6 efficiency cores), 24 GiB, macOS, arm64. The original handoff described an M4 Pro.
- Java: Zulu 8 (x86_64, 1.8.0_502), an Oracle arm64 1.8 browser-plugin JRE (server.sh currently picks this one and
  works), Zulu 17 (used to run Gradle). Git 2.50.
- Project folder on the Mac: `~/Desktop/Bedwars AI/SwordBot`.
- Bot client: OneClient, profile "1.8.9 Fabric" (Ornithe), alt account. User's client: Lunar, main account.
- Build: the `lineargraph/Forge1.8.9Template` repo (architectury loom), cloned into `template/` by build.sh.
  Mod id/jar name default to `examplemod`; our classes use `@Mod` ids `swordbot` and `combatrecorder`.
- OneClient loads the Forge jar through Polyfrost's `ForgeCompat` mod (github.com/Polyfrost/ForgeCompat), which remaps
  SRG names and supports the tick event, key event and keybind registration. It skips blacklisted mods.
  It does not implement all of Forge, so check ForgeCompat before using a new Forge API.
- With both games closed, `python3 -B -m diagnostics.click_burst deploy --launch` builds and installs the localhost lab recorder to the established 1.8.9 profiles. It keeps backups, verifies both copies, starts OneClient through its official CLI, and requests the Lunar launcher.
- `python3 -B -m diagnostics.integration` manages the full localhost lifecycle, including Lunar’s loopback play link. Select repeated `--experiment` flags to run movement, targeting, combat and click-burst plans within one session. The native input helper checks OneClient’s foreground PID and loopback socket before posting.
- For managed human-vs-bot testing, use the [localhost round manager](SETUP.md#managed-rounds-from-lunar) with the two explicit account roles. The standard duel diagnostics remain passive without this opt-in. Use the [trained v3/v4 workflow](SETUP.md#trained-v3-and-v4-rounds) to bundle the local checkpoints and select greedy or sampled play from Lunar. The [57-round human evaluation](MANAGED-RL-COMBAT-RESULTS.md) confirms live inference parity and identifies repetitive left strafe, ineffective closure during retreats, and v4 upward aim. The [offline engagement benchmark](RL-ENGAGEMENT-BENCHMARK.md) freezes both checkpoint hashes and measures those behaviors against retreating, critical-opening and grounded-opening opponents. The [bounded engagement PPO runbook](RL-ENGAGEMENT-TRAINING.md) records its sampled continuation and blind retention gates. The [pursuit and rehearsal diagnostics](RL-PURSUIT-DIAGNOSTICS.md) test direct closure, voluntary return, and early close-range retention. The [pursuit learning comparison](RL-PURSUIT-LEARNING.md) measures imitation and sampled PPO on calibrated catchable tasks and held-out transfer.
- The optional [PracticeHacker P4](PRACTICE-HACKER.md) adapter is available for offline evaluation and managed loopback rounds via `/round start 8 p4`. Keep it out of the exploiter training population.
- The official Mojang launcher failed to update and the Forge installer link errored; that route was dropped.

## 5. Files
- `src/BotBrain.java`: decision logic, no Minecraft imports, unit-testable
- `src/SwordBot.java`: Forge glue (reads state, presses keys, turns)
- `src/Recorder.java`: passive per-tick and packet logger (JSON lines)
- `knockback.py`: knockback/explosion summary from recordings
- `physics/`: reference combat components, duel and scheduler, replay validators, simulation-only scripted opponents and benchmark. See [technical notes](physics/README.md).
- `RESEARCH.md`: source registry and experimental verification status
- `diagnostics/` and [DUEL-VALIDATION.md](DUEL-VALIDATION.md): localhost capture and replay workflow
- `build.sh`, `server.sh`, `test.sh`, `tests/`, `SETUP.md`

## 6. Scripted bot behaviour
| Level | Reaction delay (opponent position) | Max turn deg/tick (yaw/pitch) | Aim noise (blocks) | W-tap | Strafe | Jump reset |
|---|---|---|---|---|---|---|
| Easy | 4 ticks | 12/8 | 0.25 | no | no | no |
| Medium | 2 | 25/15 | 0.12 | yes | yes | no |
| Hard | 1 | 40/25 | 0.05 | yes | yes | yes |
| Max | 0 | 60/40 | 0 | yes | yes | yes |

- Aims at body centre (height clamped to own eye level), turns in mouse-sensitivity steps.
- Clicks only if the ray hits the hitbox (+0.1 border) within 3.0, target hurtTime <= 1, at least 2 ticks apart.
  One tap per click (`KeyBinding.onTick`), button never held.
- The tick pick uses `rotationYawHead` and current pitch before draining clicks. A body turn can precede the next head-yaw update.
- W-tap: releases W for the tick of the hit. Jump reset: jumps when own hurtTime == maxHurtTime and on ground.
- Strafe: random direction every 6-17 ticks within 5 blocks.
- Sets `pauseOnLostFocus=false` while on; auto-respawns; runs only on singleplayer/localhost/127.0.0.1.

**Known gaps:** no spacing, hit selecting, block-hit, counter-strafe or adaptation; no edge awareness (will walk into
the void); click rule ignores ping; reaction delay applies only to opponent position, not to hurt timers.

## 7. 1.8.9 mechanics that matter
- Equal or weaker damage is rejected during the first ten resistance ticks. Stronger damage can apply the difference without refreshing the window. An accepted sprint override can still apply sprint-only knockback.
- Miss penalty: a miss sets a 10-tick counter, but it **resets on any tick where attack isn't held**
  (`sendClickBlockToController(false)`). The user noticed this in game; an earlier claim of a flat 10-tick lockout
  was wrong.
- Local sprint attack prediction and the authoritative damage handler clear sprint independently. An immediate local restart can leave the last reported sprint bit unchanged (see [fidelity audit](DUEL-FIDELITY-RESULTS.md)).
- Jump reset reduces knockback taken. Crits work while sprinting. Sword block reduces damage.
- Knockback is applied by the server; movement is client-side; hits are aimed using the delayed view of the opponent.
- KB redirection should emerge if knockback and air movement are simulated correctly.

## 8. Plan for the trained bot
### Simulator (most important)
1. Complete controlled localhost validation of the damage boundaries and active movement cases as needed. Pause for the user before collecting live recordings.
2. Replay controlled exchanges through the integrated duel and compare event order and motion against localhost server diagnostics. Include close passes, block/release timing, and hits before and after movement reports.
3. Compare the packet and application phases under controlled injected delay after agreeing on a live experiment with the user. Resolve focus attribution and capture receive-to-handler timing as needed. Extend to a block grid and add equipment and terrain cases when the curriculum reaches them.
4. Follow the [roadmap](COMBAT-ROADMAP.md) for the small Python proof of learning, installed-game reference environment, acceleration and population curriculum, each after authorization.

### Ping
The simulator supports per-player outbound and inbound delays with a nominal transport RTT of 0–150 ms and independently seeded jitter. The current observation API exposes the applied local state and opponent view. Estimated ping and recent-action features belong to later policy work.
For live tests, write a small TCP delay proxy between a client and the local server (not written yet; SwordBot
accepts `localhost:<port>`).

### Policy
- Use the [initial experiment specification](RL-PROOF-OF-LEARNING.md) for the first flat-ground run. The items below describe the longer-term policy design.
- Observations: relative position/velocity, both yaws/pitches, ground/sprint/swing state, health, hurt timer, ping,
  recent own actions.
- Actions at 20 Hz: W/S, A/D, jump, sprint, attack, block, mouse yaw/pitch. Keep the turn-speed cap and mouse steps.
- The frozen feed-forward V3/V4 policies use seven independent control heads. The experimental flat-ground
  Bedwars schema adds independent sneak and right-button controls with its own observation width and policy version.
- Techniques aren't named or hard-coded; let training decide when W-tap, hit select etc. pay off.

### Training
PPO self-play; league of current self, past snapshots, scripted bots (including aggressive ones) and exploiters.
Reward mainly winning, small early damage-difference shaping that fades. Time limit with timeout bad for both, and
watch round length and hits/minute, to prevent both sides learning to wait forever.

### Later options
Short lookahead search; imitation opponents from recorded human fights.

### Evaluation
Elo against frozen versions in sim, then 100+ live rounds against strong players at equal ping; if sim wins don't
transfer, fix the simulator first.

### Why not just speed up a real server
~99B steps (prior art) is ~157 years at 20 tps for one duel; even 1000x total speedup is ~57 days. The upstream default vectorized benchmark extrapolates to about 11 hours of simulation alone. SwordBot’s collection-only estimates use [local measurements](DUEL-BENCHMARK.md).
231k params is ~1 MB and trains on the laptop; 57.2M (~230 MB) would want a real GPU.

## 9. Bedwars extension (later)
Adds nearby-block grid, inventory, hotbar/place/break/use actions, block collision, explosions, tool speeds,
potions/gapples, shop and generators; high-level policy choosing goals over skill policies (sword, bridging, bed
breaking, fireball). Difficulty: single skills doable; full 1v1 very hard; full teams vs top players is
research-lab scale. Top-bridge sword bot first, then blocks.

## 10. Hypixel
- The user relayed this message from Hypixel (not independently verified):
  > "You are free to build your Bedwars bot on hypixel.net with scripts or however you would like. Our anticheat
  > won't distinguish it from other accounts so if it isn't within our anticheat bounds it may get banned and that's
  > up to you. Feel free to develop it on our server as it's a neat project."
- Public rules say to avoid automated macros and treat unlisted mods as disallowed
  (support.hypixel.net/hc/en-us/articles/6472550754962). Keep a copy of the permission.
- Plan: use only `recorder-only.jar` there, on the alt, in `/duel`s between the user's own accounts, to measure
  knockback (standing, sprint hits, airborne). Bedwars values may differ from Duels; fireball values need Bedwars.
  Replay Mod (on the allowed list) is an alternative source of received knockback.
- Design decision in this session: the control bot stays localhost-only; the Hypixel build has no control code.

## 11. Recorder format
JSON lines. `start` (own entity id, server), `tick` (ping, keys, own state, motion, health, fall distance, others
within 16 blocks), and packet events `velocity`, `explosion`, `hurt`, `attack`, `action` (sprint/sneak changes).
No player names are stored. It can't see the opponent's key presses; crits and damage must be inferred.

Recorder 0.2 uses a per-session ordered queue with sequence numbers and monotonic timestamps. The packet tap reads
packet fields on the network thread, and the client tick path snapshots world state. The attacker sprint grouping
in `knockback.py` uses the nearest player's last observed flag. Treat it as an inference. Keep controlled run
labels separate from inferred attacker inputs. Velocity can have other causes, and the recorder omits exact server
hit-time state, potions and enchantments. Recent captures include held item IDs and armor points. The loopback recorder adds tick starts, attack/use input callbacks, movement and slot sends, use/release and S06 receipts. The fidelity build also adds C0A sends and S14, S18 and S19 head tracking receipts. Its event queue and base capture schema are shared with existing recordings.

## 12. Prior art
- github.com/robbiebusinessacc/rl-mc-pvp-bot: 1.8 sword bot, NumPy sim (2.44M env-steps/s, position RMSE 0.007
  blocks), 231k-param GRU policy, ~99B steps on one M4 Max, reads screen. No published human win rates.
- github.com/zeyadhost/TenetOne: NumPy batches and shared-memory worker shards, 1.8.9 golden traces, whole-tick latency, PPO league, 150 ms motor delay and a reported 57.2M-parameter policy. Source details and licensing status are in the research registry.
- github.com/AngelFireLA/MinecraftRL: tick-synchronised Forge 1.8.9 RL environment.
Check licences before reusing code.

## 13. Background that started this
The user shared a transcript of a YouTube video (youtube.com/watch?v=eza59HY3kI0) about an AI sword bot on a newer
(1.9+ style) version that beat strong players, trained in simulation, adapting over a few minutes, with about 150 ms
reaction time. Claims are the video's own. Its cooldown-based crit timing doesn't apply to 1.8.
A friend of the user raised: how to handle different ping ranges, how to simulate Hypixel physics, and whether
self-play could stall (both sides waiting). Sections 8 and 10 answer these.

This is not Mineflayer: the bot is a mod inside a real game client.

## 14. Sustained V2 managed evaluation

[The V2 live report](SUSTAINED-V2-LIVE-RESULTS.md) records 39 active human-vs-policy rounds,
separate preliminary controls, the independent opponent panel, capped-CPS comparisons and the
first alternate human-reentry controller. Use [SETUP.md](SETUP.md#sustained-v2-rounds) for
localhost-only in-game latency, equipment and chat telemetry commands. The frozen lineages,
continuation launcher, and final promotion holdout stay local. The extracted independent suite is
evaluation-only for reserved profiles.

The [overnight native review](SUSTAINED-V2-OVERNIGHT.md) covers both independently initialized
lineages through 162M ticks, fresh reciprocal evaluation, cadence and latency interventions,
a non-reentering pursuit test, and short causal comparisons with recorded human inputs.
Use [the overnight managed-round commands](SETUP.md#overnight-v2-rounds) for A162 and B162,
with B120 as a greedy comparison. The [terminal dashboard](RL-SUSTAINED-V2.md#overnight-run-review-and-progress-dashboard)
reads saved progress without changing the running trainer. Keep all checkpoints and the
promotion holdout separate from working evaluation.

Managed localhost rounds can install selected checkpoints and start the server using
`--server-only` while the user launches the clients. Rounds default to 20 CPS, diamond-wood
with permanent leather and Aqua Affinity I, and open-ended fights with combat chat enabled. See the
[chat, rolling CPS and latency controls](SETUP.md#combat-chat-and-cps) for matched comparisons.

The [162M live and CPS review](SUSTAINED-V2-LIVE-162-RESULTS.md) covers the 116 started
rounds, matched 4–30 CPS interventions, the observation-only timed re-entry specialist,
and proposed cadence and native-collector experiments. Keep the specialist distinct
from older re-entry opponents and the existing training population.

The [resident fragment PPO milestone](NATIVE-FRAGMENT-PPO.md) validates per-role
rolling CPS, automatic native resets, bootstrap cuts and full PPO throughput.
Use the complete-fight collectors as fallbacks. The matched fixed/random/staged
CPS study is prepared for review and has not run. Keep the promotion holdout sealed.

The [post-A223/B223 diagnostics](COMBAT-PHYSICS-DIAGNOSTICS.md) add optional
per-arena melee parameters and pinned loopback server controls while retaining
vanilla defaults. They distinguish the published Duels delay change from the
unverified knockback profile, quantify local sprint-attack damping and action
interventions, and propose an interception-focused league and parallel terrain
milestone. Keep public-server research passive and the promotion panel sealed.


The [independent sprint metadata and combat controls](SPRINT-METADATA-VALIDATION.md)
verify own-player S1C/S20 on the pinned localhost runtime, add delayed application
to both simulators (native ABI 9), and record the fresh intervention panel, manual
terrain and native-client controls, and A223/B223 continuation commands. Vanilla
remains the reference; the reported knockback profile is experimental.

The [experimental combat league runbook](EXPERIMENTAL-COMBAT-LEAGUE.md) prepares
a timed two-lineage A223/B223 continuation with dual-physics evaluation. The
added ten-tick profile is experimental and vanilla remains the reference. The
separate CompMC private-duel artifact is scoped to the user-confirmed KDK0
gameplay permission. CompMC recording requires separate permission. Standard
localhost builds and the sealed promotion holdout stay separate.

The [four-checkpoint CompMC review](COMPMC-FOUR-CHECKPOINT-REVIEW.md) bundles the
original V2A/V2B and A223/B223 actors, verifies Java inference at all supported CPS
caps, and compares the two localhost capture cohorts by condition. CompMC
activation remains scoped to confirmed private Top Fight duels against KDK0.

The [post-overnight terrain plan](BEDWARS-TERRAIN-NEXT.md) prepares a fresh
dual-profile checkpoint evaluation, mapped solid-block fall damage and opt-in
Sharpness/Protection kits. The next curriculum preserves flat rehearsal, adds
longer bounded fights and introduces platforms, bridges and ledges through
administrative truncation and client-visible terrain observations. Validate the
new localhost controls and sharded terrain continuation before sustained training.

The [completed experimental overnight review](HYPIXEL-OVERNIGHT-REVIEW.md)
selects A-q2 and B-final for localhost comparisons with A223/B223. The phase
includes actual pinned-vanilla fall and enchantment controls, sharded terrain
rollout and optimizer-restore parity, and bounded end-to-end benchmarks.
Use the staged launch in dry-run mode until the live terrain controls and the
next training run are separately approved.

The [combat integrity review](COMBAT-INTEGRITY-REVIEW.md) pairs 19 A-q2 localhost
rounds with authoritative movement reports. Fast blocked travel matches retained
momentum and vanilla item-use slowdown. The loopback OneClient F7 HUD separates
requested inputs, native axes, blocking/sprint flags and emitted swing CPS.

The [input integrity follow-up](COMBAT-INPUT-INTEGRITY.md) verifies blocked
and sneaking travel against both simulators, audits the installed PolySprint
sprint-key override, and records the overnight CPS distribution. Disable
PolySprint on the bot profile for reference comparisons. F7 toggles the
localhost keystrokes HUD and Shift+F7 shows applied axes and input diagnostics.


The [PolySprint-off integrity follow-up](COMBAT-INTEGRITY-POLYSPRINT-OFF.md) preserves
26 additional fights, reconciles late Netty writes, and reconstructs the final sprint-jump
and blocked travel. Managed loopback HUDs expose inputs and authoritative round stats.
Keep PolySprint disabled on OneClient for repeatable reference tests.

The [combat integrity milestone](COMBAT-NEXT-MILESTONE.md) adds the unified settings menu, six authorized private-duel checkpoints and opt-in sword-wear and blocking synchronization rules. The next resident league starts from full A-q2 and B-final bundles and uses ABI 12. Keep stock blocking available for diagnostics. Complete the live bridge and edge controls before increasing the terrain share. The staged launcher defaults to a dry run.

The [live bridge-edge validation](TERRAIN-EDGE-RESULTS.md) confirms grounded edge
sneak and the unassisted void trajectory in Python and C++. Vanilla took 41
server ticks to die after crossing the model's immediate void cutoff. Use the
linked exact remaining knockback, bridge-crossing and fall controls. F12 holds
SwordBot settings and HUDs. F8 toggles standalone or private control, and J
remains the independent recorder binding.

The [Stage 0 combat pilot](COMBAT-STAGE0-PILOT.md) completed 30,001,152
additional decisions per lineage after the live bridge follow-up. Bounded-court
performance improved, while flat retention and sampled action efficiency were
mixed. Assess fixed retention and platform recovery before any Stage 1 run or
checkpoint promotion. The final promotion holdout remains sealed.

The [wide-platform Stage 1 pilot](COMBAT-STAGE1-PILOT.md) completed 12,042,240
additional decisions per lineage from the admitted Stage 0 update-576
bundle. Keep A-q2 and B-final frozen. The endpoints pass the sampled
wide-platform recovery targets, but A fails fresh original-reference
low-CPS retention. Hold narrow bridges and the major overnight run for
the next fixed retention and contested-edge review.

The [staged terrain overnight plan](COMBAT-TERRAIN-OVERNIGHT.md) selects
A Stage 1 endpoint 245 and frozen B-final from a fresh sampled checkpoint
comparison. Wide-platform repeated recovery still gates bridges. Use the
documented preview and wait for explicit approval before launching.

The [terrain overnight review](COMBAT-TERRAIN-OVERNIGHT-RESULTS.md) covers
475,938,816 additional decisions per lineage and selects A-9683 and B-5062.
The next matched comparison separates exposure from edge-start placement
and permits independent progression. Keep the promotion holdout sealed.

The [matched terrain pilot](COMBAT-TERRAIN-PILOT.md) completed all three
arms and selected both contested endpoints at iteration 245. Two
development banks support independent Stage 2 progression for B and
retaining the current wide-platform and wide-bridge mix for A. The
[completed matched CPS comparison](COMBAT-TERRAIN-CPS.md) holds the
terrain mix fixed across both arms and evaluates 31,872 fresh bouts.
Lower-CPS training improves click efficiency and B's bridge results.
Overall flat strength remains close to baseline. Keep A on platforms
and wide bridges, and permit limited ledge exposure independently for B
in the next approved run. The promotion holdout remains sealed.

The [30M-decision continuation launcher](COMBAT-TERRAIN-CPS-CONTINUATION.md)
restores the lower-CPS endpoints with A on Stage 1 and B independently on
Stage 2 wide ledges. It keeps the longer P4 bouts and writes periodic
checkpoints, lightweight timing samples, and an independent final review.

The [CompMC private-duel menu](COMBAT-NEXT-MILESTONE.md#authorized-compmc-private-duels)
keeps KDK0 as the default and supports selecting another administrator-approved
opponent in F12. F8 remains manual and the guard requires server confirmation
of that exact private-duel opponent.

The [elongated-terrain overnight runbook](ELONGATED-TERRAIN-OVERNIGHT.md) prepares a 30M-decision pilot from both Low245 bundles, independent advancement and stagnation gates, and an eight-hour cap. Keep the radius-two schema for this run and the promotion holdout sealed.
