# Localhost knockback experiment

**Status.** Recorder 0.2 captured an intact normal-punch smoke test and two ten-hit localhost batches. All batch hits paired with velocity packets. Seven normal hits matched the horizontal baseline within wire quantization, and three close-range hits exceeded it. All sprint hits were near the aligned prediction in magnitude. Directional comparisons and attacker inputs remain limited by the target-side view.

## Build and review

- Workspace is `~/Desktop/Bedwars AI/SwordBot`. Bedwars Bot is a separate repository in the sibling `Bedwars Bot` directory. The folder in the December handoff refers to the original setup.
- Use `out/recorder-only.jar` in OneClient’s **1.8.9 Fabric** profile. The separate `out/bot-and-recorder.jar` contains the localhost-only controller.
- The old recorder looked up hurt and attack targets in client world state from Netty’s thread. The revised tap obtains IDs from the packets’ own fields via their 1.8.9 serializers. Verified from the mapped packet bytecode that the ID is first, as an integer for `S19` and a VarInt for `C02`.
- The old tick writer could interleave with packet enqueues and stop could race with an old tap. Version 0.2 uses a per-session queue. A short lock orders all enqueues and closes capture before the final drain. The client thread owns the writer and world snapshots. The test exercises concurrent tick and packet capture, contiguous sequence numbers, monotonic elapsed time, and rejection of late packets.
- Schema 2 has `start` and `end` records, contiguous `seq`, wall-clock `ms`, and monotonic `elapsed_ns` since capture started. File order reflects capture order. Packet timestamps describe observation in the client’s pipeline and tick timestamps describe the serialized snapshot joining that stream. Neither provides server execution time. A wall-clock adjustment can affect `ms`.
- Velocity rows preserve `raw`, the signed packet components, and `v`, the components divided by 8000 in blocks per tick. The packet describes the velocity sent to the client. The subsequent tick snapshot includes client motion after processing and may reflect gravity and drag.

## Protocol

1. Start the vanilla 1.8.9 server with `bash server.sh` from SwordBot. Join `localhost` on both accounts in Survival. Use flat, open terrain, a stationary alt with empty hands, and an empty-handed attacker. Disable toggle sprint for the normal run. Keep effects that change damage, movement, or knockback out of the experiment.
2. On the alt, press **J**, wait a second, take one normal punch, then press **J** to save. Verify the result before collecting batches. Expected path is `~/Library/Application Support/Polyfrost/OneClient/.minecraft/combat-recordings/`.
3. Record **normal** and **sprint** in separate sessions. Preserve the timestamped originals and use labeled copies under `recordings/`, such as `normal-target.jsonl` and `sprint-target.jsonl`. Record about 20 successful hits in each. Allow at least two seconds between hits and enough time for the alt to be grounded and stationary. Heal between batches of at most ten punches. Keep the attacker directly in front of the target, line up the sprint with the hit direction, and stop short of player collision.
4. For the sprint session, start a fresh sprint into each hit and release movement and sprint after the strike. For the normal session, stop before punching. If the attacker can also run the passive recorder, capture the matching attacker logs and map both files by their entity IDs. The attacker’s `attack` and ordered `START_SPRINTING` / `STOP_SPRINTING` events provide client-side evidence in addition to the run labels. If using Lunar without a recorder, note observed sprint attempts and keep attribution provisional wherever evidence disagrees.

## Validation and hypotheses

- Confirm clean session boundaries, no `capture_error` rows, contiguous tick/sequence counters, nondecreasing elapsed times, and plausible tick intervals. Report wall-clock changes and long gaps separately.
- Confirm target-local hurt and velocity events match successful hits. Inspect their order relative to surrounding ticks and to later changes in client motion. Use the two-second spacing to isolate trials. Keep unmatched and ambiguous events in the raw data and account for them in the results.
- Check the wire components against `v` and use the operator labels to summarize normal and sprint sessions separately. For each hit, record whether the last target snapshot shows grounded/still and whether the nearby attacker flag agrees with the assigned session. Use the attacker’s own recorded sprint actions where available. That flag and the client-side actions cannot prove when the server applied sprint state.
- The mapped 1.8.9 code halves existing target motion, applies about 0.40 horizontal away from the attacker, and adds 0.40 vertical capped at 0.40. A sprint hit adds 0.50 horizontal along attacker yaw and 0.10 vertical. Hypotheses for this setup are around 0.40 and 0.90 horizontal when prior motion is negligible and directions are aligned, and around 0.36 and 0.46 vertical if pre-hit vertical motion is near −0.0784. With zero pre-hit vertical motion the corresponding predictions are around 0.40 and 0.50. Direction, residual velocity, and packet quantization can change the results.

| Condition | Live sample count | Measured horizontal | Measured vertical | Remaining discrepancies |
| --- | --- | --- | --- | --- |
| Normal smoke test | 1 | 0.39988721 blocks/tick | 0.36075 blocks/tick | Small X component in packet was absent from the post-tick client motion. Cause of the server-side lateral component is unresolved. |
| Normal batch | 10 | 0.39996138 median, 0.41961686 mean | 0.36075 for every hit | Hits 5, 8, and 10 exceeded the horizontal prediction at close range. All samples are included. |
| Sprint batch | 10 | 0.89967652 median, 0.89952439 mean | 0.46075 for every hit | Hits 4–6 have the largest directional residuals from the target-side snapshot. Attacker inputs are unobserved. |

## Normal-punch recording

The original OneClient file is `1798246152258-5604273422598735665.jsonl`. A byte-identical copy labeled by the operator’s normal-punch condition is preserved at `recordings/normal-smoke-target-1798246152258-5604273422598735665.jsonl` (72,073 bytes, SHA-256 `8bbdbd8a5651aabef185d2a88432fa137050af0a5c7e8f7408b102d3c66b5641`). The original was read in place. The local archive is Git-ignored.

- Schema 2, server `localhost`, target entity ID `0`, and one other visible player, ID `1`. All 125 JSONL records parsed and the file ends with a newline. The session starts at sequence 0 and ends at sequence 124 with `reason=manual`. It contains 121 consecutive ticks (0–120), one hurt, one velocity, and zero capture errors.
- Sequence numbers are contiguous. `elapsed_ns` rises strictly throughout, with no wall-clock reversals. Tick intervals range from 44.71 to 54.06 ms (median 49.98 ms). Sequence 61 (tick 60) precedes the hurt at sequence 62 and the velocity at sequence 63, both for ID `0`. Velocity arrived 1.677 ms after hurt at the client tap. Sequence 64 is the next tick snapshot.
- The velocity packet contains signed integers `[-25, 2886, -3199]`. Dividing by 8000 gives `[-0.003125, 0.36075, -0.399875]` blocks per tick, matching the recorded decoded vector exactly.

| Target state | Grounded | Position (X, Y, Z) | Tick motion (X, Y, Z) | Health | Hurt timer |
| --- | --- | --- | --- | --- | --- |
| Tick 60, immediately before | Yes | (453.5, 4.0, 63.34189) | (0, −0.0784, 0) | 20 | 0 |
| Tick 61, first tick after | No | (453.5, 4.36075, 62.94202) | (0, 0.27514, −0.21833) | 19 | 9 |
| Tick 120, last snapshot | Yes | (453.5, 4.0, 61.35842) | (0, −0.0784, 0) | 19 | 0 |

All logged target keys were up immediately before and after the punch. The nearby player started swinging by tick 61 and had `sprinting=false` throughout the session. This agrees with the operator’s normal-punch label. There is no attacker-side packet log or server-authoritative sprint state in this capture.

The horizontal magnitude is within 0.000113 blocks/tick of the 0.40 hypothesis. Using the pre-hit vertical sample, `0.40 + (−0.0784 / 2)` gives 0.3608, which encodes to 2886 and decodes to the observed 0.36075 when truncated at the 1/8000 packet resolution. The post-tick vertical motion is consistent with applying gravity and drag to the packet velocity. The mapped client code zeroes motion components with magnitude below 0.005, which is consistent with the packet X component disappearing by tick 61. The target’s view placed both players at the same X in the surrounding ticks, so those snapshots cannot establish why the server included a small lateral component.

## Ten-hit normal-punch batch

Original OneClient file `1798246519359-12910756100986963587.jsonl`. Labeled byte-identical copy `recordings/normal-10hit-target-1798246519359-12910756100986963587.jsonl` (472,493 bytes, SHA-256 `d8302b7e3aacbae9eb8aea8535ab3e8aa1c99c04fdc3b788eff4ad76911b7e97`).

- Schema 2, server `localhost`, target ID `0`, and one other observed player, ID `1`. All 812 lines parsed as JSON, with a final newline and a manual end. Sequences 0–811 and ticks 0–789 are contiguous. There are 790 ticks, ten target hurt rows, ten target velocity rows, and zero capture errors or unmatched events.
- Each punch has the same order, from pre-hit tick to hurt packet to velocity packet to post-hit tick. Each pair coincides with exactly one health point lost and a hurt timer of 0 → 9. At the pre-hit tick, the target has all recorded keys released, is grounded, and has motion `[0, −0.0784, 0]` for every hit. ID `1` has `sprinting=false` immediately before and after all ten punches, and is swinging at every first post-hit tick. Its sprint flag is true on 87 other ticks, between hits. Server-side sprint state is unobserved.
- Session length was 39.499 s. The monotonic timestamp strictly increases and the wall clock has eight adjacent ties and no reversals. Tick intervals range from 44.36 to 56.02 ms (median 50.02 ms). The hurt-to-velocity gap ranges from 0.045 to 0.239 ms and consecutive punches are 2.347–5.299 s apart. Eight one-point health increases occur between punches.

Horizontal is the Euclidean magnitude of the packet’s X/Z components. Vertical is the signed Y component. All decoded components match the raw signed integers divided by 8000. Pre-hit distance is the horizontal center-to-center separation in the target client’s last pre-hit snapshot.

| Hit | Pre-hit tick | Hurt → velocity seq | Raw X, Y, Z | Horizontal (blocks/tick) | Vertical (blocks/tick) | Pre-hit distance (blocks) |
| ---: | ---: | --- | --- | ---: | ---: | ---: |
| 1 | 61 | 63 → 64 | −125, 2886, −3197 | 0.39993035 | 0.36075 | 1.111 |
| 2 | 126 | 130 → 131 | −103, 2886, −3198 | 0.39995728 | 0.36075 | 3.063 |
| 3 | 196 | 202 → 203 | −2912, 2886, −1324 | 0.39985779 | 0.36075 | 2.173 |
| 4 | 255 | 263 → 264 | −2883, 2886, −1388 | 0.39996549 | 0.36075 | 1.429 |
| **5** | 332 | 342 → 343 | −3345, 2886, −1920 | **0.48210841** | 0.36075 | **0.587** |
| 6 | 385 | 397 → 398 | −2776, 2886, −1591 | 0.39995033 | 0.36075 | 2.974 |
| 7 | 453 | 467 → 468 | −3148, 2886, 573 | 0.39996549 | 0.36075 | 1.580 |
| **8** | 559 | 575 → 576 | −3715, 2886, 449 | **0.46775438** | 0.36075 | **0.490** |
| 9 | 606 | 624 → 625 | −3177, 2886, 376 | 0.39989657 | 0.36075 | 2.801 |
| **10** | 687 | 707 → 708 | 3131, 2886, −1724 | **0.44678254** | 0.36075 | **0.132** |

| Axis | Mean | Median | Min | Max | Sample standard deviation |
| --- | ---: | ---: | ---: | ---: | ---: |
| Horizontal | 0.41961686 | 0.39996138 | 0.39985779 | 0.48210841 | 0.03278360 |
| Vertical | 0.36075000 | 0.36075000 | 0.36075000 | 0.36075000 | 0.00000000 |

All ten match the quantized vertical prediction from the observed pre-hit vertical motion. Seven horizontal magnitudes are within 0.000143 blocks/tick of the 0.40 prediction, consistent with truncation of two packet components at 1/8000 resolution. Hits 5, 8, and 10 exceed 0.40 by 0.08211, 0.06775, and 0.04678 blocks/tick, respectively. They are the only three hits at observed horizontal separations below 0.60 blocks. Close-range player collision and unobserved server-side residual motion are plausible explanations. The client snapshots cannot establish server contact or pre-hit server motion. The outliers have the same vertical component as the rest of the batch and lack the additional 0.10 vertical predicted for a sprint bonus under this setup. All ten are retained in the raw file and statistics.

### Collision reanalysis

The three outliers are the only hits whose last client snapshot shows both physical box overlap and eligibility for the vanilla push-region query. Applying recorded poses as proxies for server geometry, with one or two simulated pushes per observed tick, can approach the horizontal magnitudes for hits 5 and 8. Neither schedule reconstructs the wire vectors. Hit 10 retains an X/Z error of about 0.183–0.186 blocks/tick. The snapshots omit the exact collision and attack order, server positions, and server motion. The raw file and measurements are unchanged. See the [collision analysis](physics/README.md#close-range-normal-punches) for the counterfactual setup and numbers.

## Ten-hit sprint-punch batch

Original OneClient file `1798247530569-3231121088044225136.jsonl`. Labeled byte-identical copy `recordings/sprint-10hit-target-1798247530569-3231121088044225136.jsonl` (270,564 bytes, SHA-256 `f15f92fb8c13f61c59009b9d35bb5568d777b76c453f3802c09bed605972acf2`).

- All 471 records parsed as strict JSON and the file ends with a newline. Schema 2, server `localhost`, target ID `0`, sole observed opponent ID `1`. Sequences 0–470 and ticks 0–448 are contiguous, the session ends manually, and there are no capture errors. All ten hurt packets precede their corresponding velocity packets in the same interval between adjacent ticks. No unmatched packets. Each hit reduces health by exactly one point (20 → 10 across the run) and changes the target hurt timer from 0 to 9 in the first following tick.
- Session span 22.449 s. Monotonic timestamps strictly increase. Wall time has nine ties and no reversals. Tick intervals 46.863–53.580 ms (median 49.995 ms), hurt-to-velocity capture gap 0.042–0.172 ms. Punch intervals were 1.549–1.954 s, shorter than the protocol’s two-second guideline. At each last pre-hit tick, the target was grounded at the attacker’s recorded Y level with motion `[0, −0.0784, 0]`, hurt timer zero, and every recorded target key up.
- At the last pre-hit and first post-hit snapshots for **every** hit, opponent ID `1` changes from sprinting to not sprinting and from not swinging to swinging. These are target-client observations. The operator labeled this a sprint batch and reported possible A/D strafing around hits 5 and 6, with uncertain indices. No attacker-side keys or attack-time server pose were recorded.

Packet components are in X, Y, Z order. All decoded components match the signed integers divided by 8000 exactly. Position delta is target minus attacker at the last pre-hit tick, and separation is the horizontal center-to-center distance. All motion values are in blocks per tick and positions in blocks.

| Hit | Pre-hit tick | Hurt → velocity seq | Wire X, Y, Z | Decoded X, Y, Z | Horizontal | Target − attacker (X, Y, Z) | Separation | Attacker yaw (°) |
| ---: | ---: | --- | --- | --- | ---: | --- | ---: | ---: |
| 1 | 74 | 76 → 77 | 6228, 3686, −3608 | 0.7785, 0.46075, −0.451 | 0.899702 | 2.83516, 0, −1.54637 | 3.22946 | −119.53125 |
| 2 | 109 | 113 → 114 | 6301, 3686, −3480 | 0.787625, 0.46075, −0.435 | 0.899766 | 2.96008, 0, −1.54957 | 3.34114 | −119.53125 |
| 3 | 144 | 150 → 151 | 6371, 3686, −3346 | 0.796375, 0.46075, −0.41825 | 0.899526 | 2.78259, 0, −1.36419 | 3.09900 | −119.53125 |
| 4 | 175 | 183 → 184 | 3342, 3686, −6371 | 0.41775, 0.46075, −0.796375 | 0.899293 | 1.36720, 0, −2.39164 | 2.75485 | −145.60764 |
| 5 | 207 | 217 → 218 | −414, 3686, −7185 | −0.05175, 0.46075, −0.898125 | 0.899615 | 0.16465, 0, −3.49229 | 3.49617 | −176.90180 |
| 6 | 241 | 253 → 254 | 494, 3686, −7169 | 0.06175, 0.46075, −0.896125 | 0.898250 | −0.03938, 0, −3.13223 | 3.13248 | −183.65475 |
| 7 | 279 | 293 → 294 | 1897, 3686, −6943 | 0.237125, 0.46075, −0.867875 | 0.899686 | 0.80840, 0, −3.08234 | 3.18659 | −163.12500 |
| 8 | 318 | 334 → 335 | 1676, 3686, −7001 | 0.2095, 0.46075, −0.875125 | 0.899852 | 0.68890, 0, −2.86449 | 2.94616 | −163.12500 |
| 9 | 352 | 370 → 371 | 1622, 3686, −7014 | 0.20275, 0.46075, −0.87675 | 0.899888 | 0.66996, 0, −2.90184 | 2.97817 | −163.12500 |
| 10 | 384 | 404 → 405 | 1520, 3686, −7035 | 0.19, 0.46075, −0.879375 | 0.899667 | 0.49804, 0, −2.39945 | 2.45059 | −163.12500 |

Horizontal mean 0.89952439, median 0.89967652, minimum 0.89825001, maximum 0.89988784, and sample standard deviation 0.00047858. Vertical mean, median, minimum, and maximum are all 0.46075, with sample standard deviation zero. All ten samples are included.

### Directional comparison with mapped 1.8.9

The mapped `EntityLivingBase.attackEntityFrom` and `knockBack` methods use the normalized horizontal attacker-to-target direction for the 0.40 base impulse. They halve the target’s existing motion and add 0.40 vertically, capped at 0.40. In `EntityPlayer.attackTargetEntityWithCurrentItem`, sprinting adds one to the knockback level. For a single level, the extra horizontal impulse is 0.50 times the attacker’s yaw-facing direction, and the vertical bonus is 0.10. The code clears sprint and sends the target a velocity packet. `S12PacketEntityVelocity` clamps each component to ±3.9, multiplies it by 8000, and truncates to an integer.

With `u` the normalized X/Z position delta, yaw `θ` in radians, and `m` the pre-hit X/Z target motion, the approximate vector is `m/2 + 0.40u + 0.50(−sin θ, cos θ)`. When aligned and with zero horizontal prior motion, the magnitude is 0.90. An angle between the contributions lowers the magnitude. The vertical prediction using the observed motion is `min(0.40, −0.0784/2 + 0.40) + 0.10 = 0.4608`, which truncates to wire value 3686 and decodes to 0.46075 on every hit.

The model below uses ordinary trigonometry and the last pre-hit snapshot. The vector error is the Euclidean X/Z difference between the predicted vector and the packet. Lateral step is the observed attacker displacement over the final pre-hit tick projected perpendicular to sampled yaw. It describes movement in the target’s view.

| Hit | Predicted X, Z | Predicted horizontal | X/Z vector error | Lateral step (blocks) |
| ---: | --- | ---: | ---: | ---: |
| 1 | 0.786206, −0.437982 | 0.899971 | 0.015128 | +0.00651 |
| 2 | 0.789423, −0.431963 | 0.899878 | 0.003529 | −0.00703 |
| 3 | 0.794203, −0.422530 | 0.899605 | 0.004800 | +0.00003 |
| 4 | 0.480944, −0.759857 | 0.899272 | 0.072987 | −0.09058 |
| 5 | 0.045861, −0.898825 | 0.899995 | 0.097614 | −0.20305 |
| 6 | −0.036901, −0.898952 | 0.899709 | 0.098691 | +0.20577 |
| 7 | 0.246618, −0.865385 | 0.899839 | 0.009814 | +0.00205 |
| 8 | 0.238674, −0.867381 | 0.899620 | 0.030184 | +0.01444 |
| 9 | 0.235125, −0.868218 | 0.899492 | 0.033480 | +0.02028 |
| 10 | 0.226435, −0.870122 | 0.899103 | 0.037592 | +0.01931 |

- Magnitudes fit the approximate aligned hypothesis. The directional discrepancies are much larger than packet quantization, especially on hits 4–6. Hits 5 and 6 show the largest lateral steps in opposite directions, consistent with the operator’s uncertain report of strafing. Hit 4 also shows lateral movement and changing yaw. Vanilla has no separate strafe term in this calculation. Lateral movement changes the relative-position direction at impact, and turns change the yaw contribution.
- `EntityOtherPlayerMP.onLivingUpdate` interpolates remote position and yaw. As a sensitivity check, holding the pre-hit target position fixed and using the attacker snapshot three ticks later reduces the X/Z error on hits 5 and 6 to about 0.024 and 0.011. Hit 6’s observed yaw also shifts from −183.65° before the hit to −181.22° two ticks later. This illustrates sensitivity to snapshot timing. Those later samples do not establish the true hit-time pose or identify the exact key presses.
- `Entity.applyEntityCollision` can add horizontal velocity that would enter the halved pre-hit motion term. Here the target’s last snapshots show zero residual X/Z, all ten pre-hit separations are at least 2.45 blocks, and the three following snapshots for each punch also show no close approach when compared with the fixed pre-hit target position. This batch offers little evidence for the close-range collision pattern seen in the normal batch. The target-side recording cannot exclude unobserved server-side motion.

## Combat fields for a possible Bedwars Bot handoff

SwordBot’s recorder is specialized combat instrumentation. Bedwars Bot’s existing trajectory, entity, inventory, geometry, world-belief, replay, and dataset infrastructure should supply the surrounding context. Its current telemetry already includes local attack attempts, monotonic capture time, motion, grounding, sprinting, health, and sampled hurt state. A future combat experiment may need these additional observations tied to that existing stream.

| Combat observation | Fields and purpose |
| --- | --- |
| Inbound velocity | Target entity ID within the existing session scope and signed wire X/Y/Z, with a versioned scale and decoded units. Distinguishes packet velocity from later movement. Keep explosion impulses separately typed if a utility experiment needs them. |
| Inbound hurt status | Hurt opcode and affected entity ID. Correlate with velocity and health changes while preserving uncertainty about the cause and source. |
| Outbound attack and sprint transitions | Target entity ID on the outgoing attack and start/stop sprint actions. Retain the local callback as attack intent and record packet observations separately. |
| Evidence and timing | Reuse existing scope and monotonic timestamps. Preserve packet direction and source, capture order relative to ticks, and capture gaps. Carry operator trial labels in experiment metadata and distinguish them from client flags or independently observed server state. |
