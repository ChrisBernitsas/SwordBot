# Human disengagement and re-entry

The recordings support two exits: turn away and sprint, or backpedal while tracking the opponent. Both can lead into a sprint jump and descending critical. Sword use often follows the first attack rather than preceding it. A controller with those branches reproduced favorable exchanges against the learned opponents in short offline forks. It failed to preserve the favorable exchanges in the later P4/Max/Fixed session, and the tuned Spacer remains stronger overall in fresh fights. Greater yaw authority reproduces the recorded turns more closely. The matched sweep found no consistent increase in wins.

## Full recording inventory

| Session | Scored rounds | Server excursions | Sustained ≥10 ticks | Turn and run / backpedal / mixed / no away key among sustained |
|---|---:|---:|---:|---:|
| Max/Fixed | 27 | 160 | 141 | 1 / 1 / 1 / 138 |
| V3/V4 R1–11, toggle sprint off | 11 | 27 | 19 | 1 / 0 / 0 / 18 |
| V3/V4 R12–57, toggle sprint on | 46 | 213 | 187 | 54 / 30 / 2 / 101 |
| Later P4/Max/Fixed | 21 | 164 | 148 | 5 / 22 / 4 / 117 |

The analyzer retains all **564** server excursions, including brief ones, and all **105** scored rounds. Five client-visible spans end without a measured return. A server excursion starts on crossing 4 blocks after reaching 3.4 and ends on returning to 3.4. All server excursions had a return. Client-visible distance is indexed separately and has 28 spans that do not overlap a server excursion. The index also lists 46 runs of two or more consecutive outward key samples outside a server excursion, including starts or attempts that never opened a four-block gap. The later session cancelled countdown R20 before combat. Its raw marker remains in all three traces. Toggle sprint status in that later session was not labelled by the player.

The primary label measures command direction using recorded keys, local yaw and the client-visible opponent. Turn-and-run requires two consecutive W-away samples with the opponent more than 110° off the front. Backpedal requires two consecutive outward S samples and no qualifying turn-and-run. The labels allow mixed movement within an episode. Incoming velocity overlaps at least one outward key sample in 49 of the 84 sustained sprint-enabled active exits. A key input shows participation in the exit but does not explain its whole displacement. The 16-block recorder range can hide the target during a long retreat. Missing client target samples split the visible distance series.

All original Max/Fixed and V3/V4 client/server hashes matched the existing manifests. The additional three traces are preserved under `recordings/managed-p4/`, copied from `recordings/duel.JbiVbOMJ/server.jsonl`, Lunar `1798505111937-11115021303937684425.jsonl` and OneClient `1798505111943-8953205216669683665.jsonl`. All three sessions have clean recorder and server stop markers. The raw and derived files remain local.

## Recorded technique and failure cases

The 54 sustained turn-and-run episodes had median peak separation **8.94 blocks** and duration about **2.0 s**. The 30 backpedals had median peak **7.15 blocks** and duration **1.0 s**. Each had a sampled jump-key takeoff between peak separation and 100 ms after re-entry. Median visible gaps at the first such takeoff were **6.18** and **5.82** blocks. The median takeoff preceded the server's return to 3.4 blocks by **336 ms** and **286 ms**, respectively. These timings describe this player's jumps and include clock and application delay.

Across the 84 sprint-enabled active exits, the human hit first on **55**, had a positive re-entry damage margin on **58**, tied **15** and lost **11**. The first accepted human hit was critical in **60 of 76** episodes with accepted human damage. In the later session the human hit first on **4 of 27** active exits and had a positive margin on **14**. The later opponents therefore often struck first even when the human recovered the exchange. Margin is HP dealt minus HP received from 50 ms before crossing 3.4 to 500 ms after, cut off at the next detected exit or round end. Differences below 0.0001 HP are treated as zero.

From the peak to the end of that contact window in the sprint-enabled active exits, Lunar logged **177** physical attack down edges, **166** swing sends and **109** attack sends. The cached pick was an entity on **115** down edges and a miss on **62**. There was one client tick with two physical down edges. In the server contact windows the human had **76 fresh hits, one accepted damage override and 32 rejected damage calls**. These counts come from different stages and time windows. Among the 60 active exits with both an attack send and a use send in the peak-to-contact window, use followed the attack on **52** and preceded it on **8**. This sample supports attack-then-block as the common order while leaving room for pre-blocking. Use sends, held input, accepted block damage and release sends remain separate in the index.

Three sprint-enabled examples, with times relative to the server's 3.4-block return:

| Trial | Observed sequence |
|---|---|
| V3/V4 R35 E3, favorable | Turn and sprint out to 5.89 blocks, turn back and jump. At −287 ms the visible gap was 5.43 and vertical motion +0.33. At +16 ms it was 3.05 and motion −0.16. Entity click and attack at +62/63 ms, server fresh critical for 2.4 HP at +98 ms, outgoing velocity (0.475, 0.461, −0.744). Use at +114 ms, bot hit at +148 ms for 0.9 HP, incoming velocity receipt at +149 ms, release and sprint-start send at +163 ms. |
| V3/V4 R34 E5, losing trade despite first hit | Turn out to 9.93 blocks and return with a jump. Landed by +14 ms. Entity click, swing and attack at +65 ms. Grounded first hit for 1.6 HP at +96 ms. Bot traded 1.6 HP at +146 ms. Use came at +165 ms. Another entity click at +213 ms produced no paired new attack before release at +264 ms. A later bot critical override added 0.8 HP. |
| V3/V4 R16 E4, targeting miss | Turn and sprint to 7.27 blocks, return jumping. At +15 ms local gap was 3.47 while falling. The +65 ms cache said MISS and a swing went out with no attack packet. Bot hit for 1.6 HP at +146 ms and local velocity arrived at +149 ms. |

The compact scorecards show every episode, successful and unsuccessful alike. The indexed JSONL has raw sequence links for both local timelines, positions, movement, body and head yaw, cached picks, use/release, sprint actions, server damage, raw velocity and available post-hit displacement. Its server and client stages keep their own timestamps. Comparisons around a tick boundary use shared host wall time and the recorded sequence order within each trace. The server critical signature combines nominal damage and falling airborne state. Jump takeoff, short key transitions and sprint packets are evidence of executed behavior. Deliberate jump resets, sprint intent, a click consumed by blocking and the exact point at which the player chose to leave remain interpretations. The recorder does not provide frame-by-frame mouse deltas or physical W/S/jump edges.

## Offline recreation and causal check

`HumanReentry` is a standalone observation-only controller for the body-yaw flat-ground scheduler. It uses delayed opponent pose and hurt indicator plus its own applied state and a small phase counter. It approaches, jumps around 6.2 blocks when aligned, looks for a descending pick, occasionally takes a close grounded or pressured trade, uses a short post-click block, and exits. An already outward-moving state while still aligned can lead to a tracked S exit. Otherwise it turns away to sprint and then reacquires the target. The 8.7-block reset, lateral bias, phase timers and tap gating are explicit approximations. The script has one attack tap per tick and a two-tick minimum between its own taps. The pilot phases have no knowledge of opponent health, future packets, server hurt resistance, true hit outcomes or the opponent's next action.

The tuned comparison dispatches its original threshold logic at 27°. A direct check against the external Spacer probe matched **3,722 decoded decisions** exactly. Its frozen configuration uses a 7.31-block jump threshold, pre-raises within 4.78, uses a 3.71-block release gate with a vertical-motion predicate, and waits for visible low hurt before swinging. It aims for an 8.89-block reset and can go to backpedal after a short trade. The live player usually jumped later, often blocked after attacking, sometimes took grounded trades and could make both much shorter and much longer resets. The tuned controller landed roughly 96–98% criticals in the fresh sweep. The reconstruction landed far more grounded hits and spent far fewer ticks holding use. At 65° it triggered the backpedal state about 2.6 times per fight in the main set compared with 0.4 for tuned Spacer. These two simulator controllers bracket different aspects of the recordings, and the reconstruction still uses more S-exits than a literal copy of the sprint-enabled V3/V4 session.

For the short forks, the analysis anchors 150 ms before observed peak separation, with up to 24 ticks of free-running combat. Initial setup uses past or current client samples for motion and the latest past server sample for HP, counters and server motion. This anchoring is retrospective and is used only to choose a validation window. The open-loop control applies recorded keys, rotation deltas and click edges from that point and caps attacks at one per tick. The causal forks run fresh controllers on both sides. No mode injects recorded positions, damage or knockback after initialization. Exact input micro-timing, client interpolation backlog, pending packets and rival controller memory are missing. The control uses zero transport delay with phases inferred from sampled tick times.

| Recorded-state fork set | Windows | Positive recorded margin | Positive reproduced by recorded-input control | Positive reproduced by causal 27° / 65° / 180° |
|---|---:|---:|---:|---:|
| Original Max/Fixed and V3/V4 | 87 | 42 | 40 | 36 / 38 / 38 |
| Later P4/Max/Fixed | 27 | 11 | 10 | 0 / 0 / 0 |

The recorded-input control matched the first accepted actor or absence of damage in 82/87 and 24/27 cases. At 65°, the causal controller matched 53/87 and 16/27. Original positive windows preserved range recovery in 42/42 at 65° while the causal script's average damage was lower than the recorded control. In the later session the causal controller recovered the range threshold in 27/27 at 65° and still lost the recorded favorable margins. Closing the gap is insufficient against opponents that contest the re-entry. These forks establish repeatability of the basic behavior in the reference simulator, with weaker evidence for exact timing and no evidence of reliable transfer to all styles.

## Fresh yaw sweep

Both strategies were held fixed while yaw changed. The 0.15° mouse step and existing small-angle yaw bins remain in place. All pitch bins stay at the legacy ±10.8° limit. The cap of 65° permits up to 64.95° after quantization. Every configuration uses matched seeds and mirrored player seats. The main suite crosses Max, Fixed, sampled B-73907, sampled V3 and sampled V4, three distance bands (2.6–6, 7–10 and 12–16 blocks), four kit cells and three RTT cells. Gear cells are diamond/diamond, independently sampled mixed kits and each direction of mixed vs full diamond. The nominal RTT ranges are 0/0 ms, 85–120 vs 10–30 ms and the reverse, with independent clock phases and transport jitter. Each exact cell has one seed mirrored in both seats, so fine-grained cells are exploratory. The P4 supplement uses the same design and separate opponent pairing. The timeout is 500 server ticks. The score assigns half a point to a draw; raw wins and draws remain available individually.

| Yaw cap | Tuned score, main 360 | Recreation score, main 360 | Tuned P4 score, 72 | Recreation P4 score, 72 |
|---:|---:|---:|---:|---:|
| 27° | 59.7% | 48.6% | 69.4% | 33.3% |
| 45° | 60.3% | 50.6% | 65.3% | 36.1% |
| 65° | 60.8% | 50.0% | 68.1% | 38.9% |
| 90° | 61.7% | 48.1% | 65.3% | 38.9% |
| 180° | 60.3% | 48.9% | 66.7% | 36.1% |

At 65°, the recreation scored 41.7% vs Max, 25.0% vs Fixed, 63.9% vs B-73907, 58.3% vs V3 and 61.1% vs V4, 72 fights each. It scored 45.8% at close starts, 53.3% at 7–10 blocks and 50.8% at 12–16 blocks. It scored 56.7% at zero RTT, 41.7% with its own link disadvantaged and 51.7% with the rival link disadvantaged. Full diamond vs full diamond scored 51.1% and mixed vs mixed scored 48.9%. Against P4 in full diamond it scored 11.1%. Both 65° scripts won zero fights as mixed kit into full diamond in the main suite. The recreation scored 100% in the opposite assignment and Spacer 98.9%, so pooled results hide a large gear effect. The diamond deficit cell includes weapon, armor and starting-HP disadvantage. This experiment does not isolate those axes.

## What the policy interface limits

- **Yaw is the clearest demonstrated motor bottleneck.** Of the 54 sustained turn-and-run exits with sprint enabled, 54 had a sampled yaw delta above 27°, 53 above 45°, 29 above 65°, one above 90° and zero above 180°. Across both active exit types that is 334 sampled intervals above 27°, then 188, 41 and 1 above the successive caps. A 180° reversal takes at least seven ideal ticks at 27° versus two at 90°, before latency and movement. At 27° the actor can reproduce a slower exit by backpedaling first, but cannot issue the recorded flicks at their observed speed. Higher authority did not consistently improve either script's full-fight strength. Use a 90° experimental envelope with small-angle precision for future motor fidelity, without a claim that 90° is optimal.
- **Distance saturation is a real information loss.** `Features.encode` clips scalar gap at eight blocks and clips each ego-relative planar component at eight blocks. Off-axis components and bearing can still distinguish some distances after scalar saturation. A regression fixture shows two otherwise equivalent straight-ahead stationary observations at 8 and 10 blocks produce identical encoded features. In 49/84 active exits the server-observed peak exceeded eight blocks. That can eliminate the information needed for a fixed reset threshold or timing a return, even though a relative-velocity signal and a timer can partly compensate. Use a nonsaturating or smoothly compressed range feature in a new schema. No weights or legacy encoder have been changed.
- **Pitch is a narrower problem in this evidence.** Six of 84 active sprint-enabled exits had a sampled pitch step above 10.8°. The larger issue is the ability to recover after oversteering or after an elevated target changes rapidly. The previous live parity check showed V4 often actively drove pitch farther up on level long approaches, which widening the cap alone would not correct. This sweep held pitch fixed and establishes no outcome gain from widening it.
- **Two decisions are 100 ms at nominal 20 Hz.** Expanded `History` contains the last two legacy movement/aim/attack choices, only one prior sneak/right choice, and one relative-position finite difference. Typical active exits lasted 20–40 ticks. Own buttons, current block, hurt animation and observed pose allow some inference, but two actions cannot directly represent what happened on the prior contact or track a deliberate exit phase. Keep longer causal context such as elapsed seconds since own tap, local damage, visible hurt rise, and use press/release, or an equivalent longer history. This audit did not train or compare a memory architecture.
- **The remaining boundary is observation timing.** The actor has applied client pose, delayed opponent relative pose/orientation and selected flags and equipment. It lacks an actual cached crosshair pick, opponent health, server resistance, pending packets or server outcome. The expanded actor also omits explicit local fall distance, active-use age and opponent tracker update age despite the simulator having richer state. Features such as cached pick, observed-update age and local use/landing timing are candidates only when the live client can supply matching semantics. Authoritative counters and privileged critic features stay out of actor inputs.
- **Cadence and motor representation.** V3/V4 lack sneak and right-click. Expanded policy retains independent movement, sprint, jump, sneak, attack and use, with discrete rotation bins and one tap by default. Only one duplicate physical attack-down tick appeared in the targeted active moments, so increasing CPS is a low-priority fidelity change for this technique. The observed misses and resistance rejections point toward selection and delivery timing.

## Reproduction

Run from the acceleration worktree with the existing local artifacts.

```sh
mkdir -p out/human-reentry-repro
for name in max-fixed v3-v4; do
  capture="../SwordBot/recordings/managed-$name"
  (cd "$capture" && shasum -a 256 -c SHA256SUMS)
  python3 -B -m diagnostics.human_reentry "$capture" > "out/human-reentry-repro/$name.jsonl"
  python3 -B -m diagnostics.human_reentry "$capture" --scorecard > "out/human-reentry-repro/$name-episodes.csv"
done
(cd recordings/managed-p4 && shasum -a 256 -c SHA256SUMS)
python3 -B -m diagnostics.human_reentry recordings/managed-p4 > out/human-reentry-repro/p4.jsonl
python3 -B -m diagnostics.human_reentry recordings/managed-p4 --scorecard > out/human-reentry-repro/p4-episodes.csv
../SwordBot/out/rl-venv/bin/python -B -m learning.reentry_replay out/human-reentry-repro/{max-fixed,v3-v4,p4}.jsonl > out/human-reentry-repro/forks.jsonl
../SwordBot/out/rl-venv/bin/python -B -m learning.human_reentry_benchmark --output out/human-reentry-repro/fresh.jsonl --rivals Max Fixed B-73907 V3 V4
../SwordBot/out/rl-venv/bin/python -B -m learning.human_reentry_benchmark --output out/human-reentry-repro/fresh-p4.jsonl --rivals P4
```

The measured artifacts are in `out/human-reentry-v1/`. `fresh-final.jsonl` and `forks-final.jsonl` are the reported controller revision. The earlier run files are preserved there too. The scripted recreation is an offline evaluation opponent only. The reference simulator, trained models and sealed promotion holdout were untouched.
