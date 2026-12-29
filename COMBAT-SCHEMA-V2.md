# Flat Bedwars combat schema v2

`flat-bedwars-v2` is an opt-in offline specification. The existing V3, V4 and Bedwars-v1 definitions still load and execute with their previous feature order, turns, sampling and input semantics. Neither the deployed bot policy nor the production training entry points select v2 automatically.

## Actions

| Head | Choices and execution |
|---|---|
| Yaw | 29 signed mouse-count bins at 0.15°/count, from −1200 to +1200. Keeps every old bin and adds near-center steps at 0.15°, 0.30° and 0.60°, and wider turns up to ±180° per decision. Angles use the same float32 conversion as v1. |
| Pitch | 25 signed mouse-count bins at the same scale, from −600 to +600 (±90° per decision). The result is clamped at the Minecraft vertical limits −90° and +90°. |
| Travel and strafe | Two independent three-way heads: neutral/forward/back and neutral/right/left. Allows diagonals. Opposite keys on one axis are represented by neutral. |
| Jump, sprint, sneak | Three independent binary heads. Sprint requests existing client semantics, including sprint persistence after releasing the sprint binding while moving forward. Sneaking and sword use still affect speed and sprint eligibility. |
| Attack | Queued physical-style down count 0 through the configured maximum, 1–3. No attack-button hold or sub-tick aim change. All queued taps use the same tick pick. A configurable rolling budget masks excess counts before sampling. |
| Right button | Release, keep held, press and hold, press and release. Independent of attack. The item-use and click-dispatch rules decide which presses generate packets. |

The diagnostic default has a **30-click rolling second** and **three-click tick limit**. The budget is per player, using monotonic client time and the half-open interval `(now−1 s, now]`. Catch-up ticks at one timestamp share the same rolling balance. Each issued down consumes capacity even if it hits air, is drained while using an item or is later rejected by the server. The action mask always includes zero. The adapter rejects invalid actions instead of clipping a sampled action and misreporting its likelihood. The policy receives cap, remaining clicks, refilling time and whether the rolling limit is active. Lower budgets such as 10, 15 and 20 are configurable. The documented training configuration is still one tap per client tick. The training gate rejects v2 burst settings until sustained native cadence is validated.

The independent controls operate on the scoped flat-floor body-yaw setup for Lunar/OneClient evaluations. Stock head-yaw remains available in the reference. The schema has no hotbar selector, tool hold, key double-tap, per-click mouse delta, game-target override or actions for unmodeled items. A one-axis sign is sufficient for scoped directional movement. Legacy feature widths and output bins are unchanged. The new schema does not include a dedicated sprint reset, W-tap, jump reset or attack technique action.

## Observations

The runtime manifest specifies the exact feature order, sizes, categories and units. Save it with any new checkpoint and require a manifest match on load. A malformed or edited manifest fails validation.

```sh
python3 -B -m learning.combat_space
python3 -B -m learning.combat_space --attacks 1 --cps 20 --history 10
```

The current frame has **117** features. Histories add **33** features per stored decision, yielding widths of **117, 447, 777 and 1,437** for zero, 10, 20 and 40 decisions. These correspond to immediate-only and nominal 0.5/1/2 seconds at 20 Hz. Catch-up and stalls make a decision count different from wall time, so each history slot includes a validity bit and its actual age. Order is newest first, padded with zeros.

| Family | Contents and units |
|---|---|
| Geometry | Uncapped horizontal range /4, local left/forward displacement /4 and height /2. Relative bearing and opponent body/head yaw use sin/cos, with a head-yaw validity bit. Local and visible remote pitch /90, and pitch error to an eye-height-clamped target point /90. Absolute world coordinates are omitted for translation invariance on an unbounded floor. |
| Motion and flags | Own applied velocity in aim-local axes (blocks/tick), opponent visible interpolated displacement since the previous decision in those axes (blocks/sample), validity bit, and ground, sprint, sneak and block flags for both players. Remote pose update receipt age/validity are separate. The opponent displacement includes tracking quantization and interpolation. It is not server motion. |
| Local combat | Own applied HP /20, own and visible remote hurt animation /10, own jump cooldown /10 and ability to initiate a grounded jump on the next pressed tick. Own accumulated local fall distance with validity, attack miss counter /10 and use retry /4. An airborne initialization has unknown local fall distance until landing. |
| Incoming cues | S0B type-0 applications since the previous decision, swing active and animation frame /6, time since last application, and validity. Own applied health decrease since last decision /20, S12 count, last decoded S12 X/Y/Z in world axes (blocks/tick), age and validity. Multiple receipts within a decision aggregate counters and store the latest vector. They do not reveal a future hit, a server damage timer or the source of velocity. |
| Equipment and latency | Visible held-item category, four armor-slot categories and armor-known flag for each player. Armor stays fixed during a duel in the current simulator. Optional local and remote client-public RTT estimates in seconds plus validity. Offline scenario transport never enters these fields directly. Unknown values are encoded with a zero value and false validity. |
| History | Previously sampled relative pose and aim, local and opponent posture, visible swing and damage cues, latest S12, local fall and both hurt indicators, plus the actual submitted movement, turn, jump, sprint, sneak, tap count and use intent. A submitted click is distinct from a wire send or accepted hit. |

Legacy horizontal range and each planar component clipped at eight blocks. That gave exact straight-ahead aliases on level controlled poses. V2 applies linear scaling without a distance ceiling, retains signed geometry and motion, and keeps pitch clamping only at action execution. Counters receive unit scaling instead of a generic `[-2, 2]` clamp. Angular sin/cos is periodic by design. Event aggregation within one decision discards per-packet trajectories other than the most recent impulse. Explicit S12 timestamps remain available in the trace. Client-applied own health loss is observable at its own update, with possible batching by health packets. Opponent HP, resistance, effective server weapon attribute, untouched transport RTT, in-flight packets, future world state and archived labels do not appear in actor inputs.

## Mapped mechanics and archived evidence

The primary implementation reference is the local MCP stable-22 Minecraft 1.8.9 Forge/Loom bytecode, inspected using `javap -p -c`. The independent flat-ground movement, damage, targeting and use implementations remain the reference. The optional client-feedback lane adds packet-driven signals and S0B delivery.

| Question | Verified result and scope |
|---|---|
| Jump reset | `NetHandlerPlayClient.handleEntityVelocity` queues to the client thread and sets all three motion components after decoding /8000. `EntityLivingBase.onLivingUpdate` advances jump cooldown, checks ground and jump input, calls jump, then integrates travel. On a grounded eligible tick, jump replaces vertical motion and keeps the assigned horizontal velocity subject to sprint-jump impulse and travel/friction. An airborne player cannot turn the same receipt into a grounded jump. Whether it reduces net displacement depends on the initial velocity, ground, timing and movement. |
| Swing | `handleAnimation(C0A)` calls server `swingItem` before processing any subsequent C02. The server sends S0B type 0 when the animation restarts. With a six-tick unmodified duration the restart condition includes idle, at least halfway, and the negative start frame. Same-tick repeated C0As can therefore send repeated S0Bs while the frame is still −1. The server player advances its arm via living update during each qualifying C03 handler. The remote client restarts on an applied S0B only if its own animation gate admits it and progresses at the remote living update. Report incoming event count separately from animation progress. |
| Criticals and overrides | The melee path checks server falling airborne state, ladder/water/blindness/riding exclusions, and a living victim. Sprint can coexist with the scoped critical. A stronger hit in the upper resistance window adds the damage difference and does not refresh ordinary hurt/knockback. Sprint-only server impulse and fresh S12 sending are distinct. The mapped damage fixtures and authoritative weapon-switch/critical trace controls remain applicable. |
| Sprint persistence | A locally predicted entity attack can slow and clear local sprint before the server resolves damage. A rejected attempt can retain authoritative sprint. Holding forward plus sprint can restart locally before movement reporting; a new edge is sent only when its reported bit changes. Releasing the sprint binding alone is not an unconditional sprint-off state. |
| Multiple attacks | The mapped click loop drains queued presses against a cached pick. An on-target triple in a deterministic scheduled test generated three attacks, with one fresh damage result and two rejections. The archived native pair sweep validated aimed and off-target same/consecutive-tick dispatch. A miss may suppress remaining clicks via the counter. On-wire attack, admission and accepted damage each require separate counting. |
| Block-hit | From idle, same-tick attack dispatch precedes use. The already-using branch drains clicks even on the release tick. Archived use refresh discrepancies from selected-stack changes remain open. The schema exposes current use and retry signals and does not grant extra hits or block effectiveness. |

Across the three managed capture sessions, the clients logged **1,935** own velocity receipts. **1,784** were before the following complete tick START. There were **528** receipts where that condition coincided with a grounded preceding END and jump held at the following END. All 528 of those following END samples were rising and airborne. This corroborates temporal overlap and takeoff, rather than proving the key was pressed in direct response to receipt or that knockback distance was reduced. The simulator additionally asserts applied S12 motion in the pre-movement decision and the grounded jump result after movement.

Archived recordings contain no S0B receive marker. The sampled rising edges of visible opponent swing appeared up to 100 ms before **65 / 1,935** own S12 receipts, with an intervening client END on **47**. Of **777** near-range visible swing rises, **64** were followed by an own S12 within 100 ms. Continuous animations and restarts between snapshots are missed. These values estimate the usefulness of the archived END-level cue only. Neither an attacker's C0A nor an opponent swing flag implies an accepted hit. The lab build now records incoming S0B type 0 and sampled swing progress. The passive instrumentation sends no packets or inputs. A future live v2 adapter still needs to verify the jump cooldown signal and latency estimate providers against the installed clients.

The bounded live triple run built and installed the same lab JAR in both profiles, used the Quartz-permitted Terminal session, and started a server bound to `127.0.0.1:25565`. It stopped before recording inputs because both clients logged in as the same player and disconnected each other. The attempt and clean server trace are under `recordings/click-burst.1lqg9fyk/`. It supplies no triple or S0B evidence. The live gate remains pending distinct account selection.

With Lunar on the main account and OneClient on the alt, leave both at their 1.8.9 menus. Run `python3 -B -m diagnostics.integration --experiment click-triple --repeats 2 --max-attempts 2`. The first trial set checks six/12/24/55 ms intervals with on-target and off-target positioning. The analyzer requires real same-tick triples on both target conditions, flags missing input, and preserves split-tick trials. Run `python3 -B -m diagnostics.combat_signal_audit --lab recordings/click-burst.<run>` to compare first S0B, S12 and intervening victim START markers. After those results, use a separate stationary iron-sword session with the target grounded: alternate no jump, jump already held, and a timed jump after receipt. The recorder can establish ordering and displacement and cannot guarantee a human pressed within one tick of receipt. Validate sustained 30 CPS in a separate native-input sample before enabling it for training.

Useful existing sources are the [targeting and cadence report](DUEL-FIDELITY-RESULTS.md), [block-hit control](BLOCK-HIT-RESULTS.md), [combat re-entry results](HUMAN-REENTRY-BENCHMARK.md), [timing captures](DUEL-TIMING-RESULTS.md) and [mapped physics documentation](physics/README.md).

## Checkpoint migration and league use

The compatibility adapter samples through the original controller using its own history and RNG. It remaps only the chosen action indices. The untranslated V3/V4 use head is idle, preserving its original behavior. Compatibility uses the old one-tap/no-external-budget contract. Frozen V3, V4 and B-73907 matched **320 decisions each** in greedy and sampled checks.

The independent v2 actor can initialize from scratch or attach a verified independent feed-forward prior. The prior receives the exact original feature lane. A zero-initialized v2 residual preserves old logits on sign-matched bins. New logits remain masked at parity initialization and can be unlocked with low prior mass. Once controls are unlocked, the legacy history lane projects new turns to their nearest old bins and additional clicks to a single press. This projection is only for the prior. The v2 history sees the submitted controls. Conditional and recurrent priors keep their frozen execution adapter. The trainable expansion currently supports feed-forward independent priors.

Across **24** mirrored B-73907 bouts per arm on the same feedback schedule, v1 and every migrated v2 history variant matched selected actions, duel ticks, authoritative end states and outcomes. Rollout-versus-learner joint log-probability error was at most **5.73e−6** in the smoke run. With S0B transport enabled versus the old environment, trajectories diverged in 10/24 of these bouts and the winner in 2/24. S0B has its own delay RNG, so existing packet delay draws stay fixed. It still shares connection FIFO and can delay a following packet. Keep the feedback transport option matched between arms. Existing environments default to the old schedule.

The offline opponent API exposes `HumanReentry` and `FourRuleOpponent` separately. FourRule retains its original priority, using only visible own hurt, visible opponent hurt and client distance to choose an overlay on the frozen B-73907 policy. Its action history uses the resulting controls. Fixed, Max, existing scripted populations, P4 and historical checkpoints retain their identities. This phase does not change population distributions, reward or retained checkpoint weights.

## Acceleration and throughput

The C++ event-wave library exports a batched v2 spatial projection over reusable double rows. Its input is client-relative pose, client motion, previous-to-current visible opponent displacement and client-visible angles. It has no access to the authoritative array. On 4,096 generated rows it matched the Python outputs exactly at float32 actor precision, with maximum double error about 3.6e−15. The same actor-precision equality held for **22,987** archived V3/V4 pose rows. The resident width-64 and width-4,096 rates were about **59M and 60M spatial rows/s** in the final run. A Python pack/copy adapter reached about 0.9M and 0.7M rows/s at those widths versus 2.0M and 1.7M for the Python projection alone on that run. The kernel needs resident producer/consumer buffers to help.

The existing event-wave regression still matches **25,308** projected stages across 32 synthetic arenas, and **1,327** recorded movement decisions (377 passive and 950 active comparisons across two replay modes). This does not establish full native duel parity. Targeting retains its existing differential-tested native kernel. Tracker scheduling, observation histories, item use and melee remain in the Python reference. The next native stage should wire delayed client tracking into native per-arena state, feed the spatial prefix and ring history directly from resident arrays, then integrate the targeting kernel at the input frontier. Port melee only with separate tests for rejections, weapon attributes, overrides, sprint-only motion and wire velocity. Run complete same-seed combat outcome and recorded-handler differentials before choosing native rollout for training.

The bounded benchmark below measured serial inference, actual duel rollout, tensor preparation and one four-minibatch clipped PPO smoke update. It used matching terminal returns and a zero-value GAE diagnostic to isolate interface cost. It ran alongside some build/launcher work and establishes an order-of-magnitude comparison, not a stable production throughput estimate. No weights were saved. Improvement per unit of compute has not been measured for this schema.

| Actor input | Width | Collection | PPO and tensor preparation | End-to-end server ticks/s |
|---|---:|---:|---:|---:|
| Reference v1, feedback enabled | 99 | 1.35 s | 0.028 s | 2,107 |
| V2 with no prior frames | 117 | 1.68 s | 0.057 s | 1,673 |
| V2 with 10 prior decisions | 447 | 1.84 s | 0.105 s | 1,493 |
| V2 with 20 prior decisions | 777 | 1.88 s | 0.163 s | 1,419 |
| V2 with 40 prior decisions | 1,437 | 2.03 s | 0.271 s | 1,263 |

V2 uses the additional legacy prior lane in this timing run. One-pass tensor construction and direct packed batching are preferable to processing each historical frame as a new Python observation. The references for high-throughput PPO remain the measured multiprocessing and event-wave benchmarks. Kernel rates are not training rates.

For the next bounded experiment, use one tap per tick, 10 prior decisions and matched sampled PPO with terminal-only reward, the corrected PPO and privileged critic from previous work. Compare the frozen v1 baseline, a v2 warm start and an independently initialized v2 learner. First ablate history length and swing cue on identical transport. Rank improvements in pursuit/re-entry, missed turns, archived head-to-head strength and close retention per simulator tick and per wall-clock minute. Keep the wider yaw and pitch bins available without prescribing their use. Keep multi-tap disabled until the native gate is met. Preserve the sealed final holdout. Add current-policy self-play and specialist opponents in a later matched comparison rather than changing curriculum in this schema study.

## Reproduce

From the rollout worktree with the authorized local installation and preserved artifacts:

```sh
python3 -B -m diagnostics.combat_signal_audit ../SwordBot/recordings/managed-{max-fixed,v3-v4} recordings/managed-p4
../SwordBot/out/rl-venv/bin/python -B -m learning.combat_schema_benchmark --library out/combat-schema-v2/event-wave.dylib --fights 24 --capture ../SwordBot/recordings/managed-v3-v4
python3 -B -m physics.event_wave_benchmark --library "$PWD/out/combat-schema-v2/event-wave.dylib" --recordings ../SwordBot/recordings --widths 1 64 512 --repeat 1
PATH="../SwordBot/out/rl-venv/bin:$PATH" bash test.sh
```
