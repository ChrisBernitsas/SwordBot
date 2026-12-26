# First localhost duel validation

The later [client fidelity audit](DUEL-FIDELITY-RESULTS.md) compares the mapped default against this historical client. Use `--client-model legacy` in the scheduled reproduction commands below for this report's original behavior.

The later paired packet and input capture is documented in [DUEL-TIMING-RESULTS.md](DUEL-TIMING-RESULTS.md).

The authoritative damage trace covers 15 attacks, with 13 accepted and 2 rejected. Ten fresh hits sent ten S12 velocity packets, and all ten wire payloads matched both the same-input knockback calculation and the receiving client. The live run also exposed two simulator errors. One newly selected iron sword still dealt empty-hand damage, and a sprint damage override applied server motion without an immediate S12. Simultaneous opposing attacks were outside this session.

## Capture integrity and preservation

All three complete streams have contiguous sequence numbers, nondecreasing elapsed clocks and clean termination. Both clients identified the host as localhost, recorded the expected item and armor fields, and stopped manually. The server terminated normally. There were 15,105 consecutive server tick ends including the initial partial tick. The server paired all 15 attack handlers with damage entry and return. Recipient S12 vectors matched in order across streams at all ten events. There were no capture errors.

The following files are preserved in ignored local directory `recordings/duel.wz4A5P1Z/`. The labeled client files are byte-identical copies. The earlier six-tick Lunar capture is also retained locally and precedes the matched trial window.

| File | Entity | Rows | SHA-256 |
| --- | ---: | ---: | --- |
| `lunar-main.jsonl` | 0 | 11,431 | `74c00bf1530d37fbcf3d7ef8109e4e1cdfe573cd08b29f6b4b68e8fd683b5871` |
| `oneclient-alt.jsonl` | 1 | 11,389 | `f36ff9dbf8de79b38a20e7362fb0aad86a9c480b5eae031146fbd611cf4dc28e` |
| `server.jsonl` | both | 151,167 | `401b836fb0e061a7a5797728536548dbcace5cd09d6d632b75b3a0868d55e40e` |
| `lunar-earlier-short.jsonl` | 0 | 8 | `638b65cda8a0601149832f55acdc854e71403efdccafd79c53b2e3d3dc782c72` |

Observed healing was kept outside the scored replay windows. Separate settled seeds were used for the walk, strafe and jump segments, and for later trial windows after healing or repositioning. No prediction was reseeded within a window.

## Authoritative results by trial

Target health and resistance values below are read inside the server attack handler. Resistance is sampled before the hit.

| Trial | Server tick(s) | Authoritative result |
| --- | --- | --- |
| 1. Walk, strafe, jump | windows below | Walk and strafe met the push-region query. During the walk, the stationary alt reached 0.1504 blocks/tick of horizontal server motion while its client remained stationary. The jump cleared the floor and returned to Y=4. No attacks in these windows. Main held the sprint key while walking and strafing. |
| 2. Standing punch | 15094 | 1 HP, alt 20→19. S12 `[236,2886,-3191]`. Attacker not sprinting. |
| 3. Sprint punch | 15700 | 1 HP, alt 19→18. S12 `[542,3686,-7175]`. Server sprint flag was true at the attack and was consumed. |
| 4. Blocked iron hit | 17791 | 7 raw → 4 applied, main 20→16 with server block true. S12 `[-105,2886,3198]`. |
| 5. Unblocked iron hit | 18766 | 7 applied, main 16→9. S12 `[-23,2886,3199]`. |
| 6. Punch sequence | 21855, 21861, 21917 | Fresh 1 HP, equal punch rejected at resistance 14, then fresh 1 HP at resistance 0 after repositioning. The first gap was 6 ticks (302 ms), the next 56 ticks (2,795 ms). Fresh S12s were `[72,2886,-3895]` and `[88,2886,-3340]`. The target already carried server motion on both accepted hits. |
| 7a. Punch and switch | 23303, 23306 | Fresh punch 1 HP then iron override 6 HP at resistance 17 (alt 20→19→13). Punch S12 `[80,2886,-3198]`. The override sent no fresh hurt or S12. |
| 7b. Punch and switch | 23328, 23333 | Fresh punch 1 HP then iron override 6 HP at resistance 15 (alt 13→12→6). Punch S12 `[154,2886,-3196]`. The override sent no fresh hurt or S12. |
| 7c. Reported miss | 23569, 23573 | Fresh punch 1 HP, S12 `[259,2886,-3189]`. The follow-up reached the server and the slot change finished immediately beforehand. The held item was iron, but incoming damage was 1 HP and was rejected at resistance 16. A separate aim miss cannot be inferred from outgoing attack packets. |
| 7d. Punch and switch | 23683, 23688 | Fresh punch 1 HP, S12 `[580,2886,-3146]`. Sprinting iron override applied 6 HP at resistance 15 (alt 19→18→12). Sprint cleared and target server motion changed from approximately `[0,0.003016,0]` to `[0.047863,0.103016,-0.497704]`, with no fresh hurt or S12. |

## Free-running replay

A is main and B is alt. Anchors are server/A/B end ticks. Each pair is RMS/max. Position uses blocks and motion uses blocks/tick. The last column is the **separate** same-input shadow mover-motion comparison over observed movement handlers, with pre-handler server inputs and accepted report held fixed.

| Window | Anchors | Ticks | A position | A motion | B position | B motion | Shadow motion |
| --- | --- | ---: | --- | --- | --- | --- | --- |
| 1 walk | 13268/369/408 | 38 | 2.96e-6/7.02e-6 | 2.93e-6/6.18e-6 | 0/0 | 1.53e-9/1.53e-9 | .00747/.0413 |
| 1 strafe | 13393/494/533 | 34 | 7.09e-6/1.04e-5 | 3.51e-6/6.75e-6 | 0/0 | 1.53e-9/1.53e-9 | .00664/.0429 |
| 1 jump | 13501/602/641 | 24 | 1.74e-6/4.93e-6 | 1.72e-6/4.00e-6 | 0/0 | 1.53e-9/1.53e-9 | .0125/.0868 |
| 2 | 15088/2189/2228 | 30 | 0/0 | 1.53e-9/1.53e-9 | .320/.887 | .140/.416 | .0111/.0868 |
| 3 | 15688/2789/2828 | 42 | .113/.134 | .00611/.0332 | .268/1.01 | .128/.667 | .00936/.0868 |
| 4 | 17785/4886/4925 | 35 | 6.38e-6/1.20e-5 | 2.77e-6/7.17e-6 | 0/0 | 1.53e-9/1.53e-9 | .0103/.0868 |
| 5 | 18760/5861/5901 | 35 | .159/.539 | .0927/.416 | 0/0 | 1.53e-9/1.53e-9 | .0104/.0868 |
| 6 | 21820/8921/8960 | 125 | .00172/.00222 | 2.90e-5/8.68e-5 | .156/.588 | .0715/.436 | .0208/.0976 |
| 7a–b | 23289/10390/10429 | 80 | .00140/.00188 | 3.25e-5/8.68e-5 | .150/.539 | .0867/.416 | .00970/.0868 |
| 7c | 23559/10660/10698 | 43 | 4.44e-6/1.08e-5 | 2.22e-6/5.38e-6 | .267/.887 | .117/.416 | .00936/.0868 |
| 7d | 23675/10776/10814 | 42 | .0931/.114 | .00520/.0280 | 2.01/2.64 | .146/.416 | .00947/.0868 |

Free-running final health matched in every window except 4 and 7c. The key-driven replay missed the block state in 4 and overpredicted damage by 3 HP. Main had 1,604 ticks with observed blocking and a false use-key sample. Supplying the observed blocking flag as an alternate **input** fixed health in 4 without changing its trajectory. In 7c the duel incorrectly applied a 6 HP override.

Client movement agrees closely in the three movement-only windows. By comparison, free-running jump server-motion error reached 0.2982 blocks/tick, and alt walk/strafe server-motion errors reached 0.0814/0.1108. Same-input shadow errors show the shadow mismatch persists even with known handler inputs. The actual server processed zero, one or two move packets in 4,936, 20,381 and 4,887 player-ticks respectively, with six higher-count cases. Eight of 15 attack ticks had at least one completed move before the attack. The idealized loop processes attacks before all movement and assumes one report per player per tick.

Anchors were picked using settled movement and nearest wall time, then checked against attack and S12 ordering. The scores use one fixed alignment per window. Shifting both local anchors by one tick can change per-tick order agreement without changing the chronological wire sequence. For example, the one-tick earlier client anchors for trial 2 removed its two attack-order and two wire mismatches while the relative client trajectory error stayed at 0.320/0.887. In trial 7d the default alignment already matched attack IDs on all 42 ticks and still yielded one S12 mismatch and 2.64 blocks of maximum target position error.

As a separate check, the packet-conditioned replay starts from the local pose immediately before each observed S12, applies the actual wire vector once, then predicts 20 passive ticks. Across 200 samples, the largest position error was 0.00001368 blocks and the largest motion error was 0.00000839 blocks/tick. All grounded flags agreed, with landing at tick 10 for the nine normal packets and tick 13 for the sprint packet. This confirms the local movement response in these trials. The integrated timing and server motion errors remain visible in the free-running results.

## Corrections to prioritize

1. Separate **applying** sprint bonus motion from the decision to **send** S12 and restore the target's prior server motion. In mapped Java, `Entity.addVelocity` sets airborne bookkeeping, and the immediate player send tests `velocityChanged`. Trial 7d confirms the additional hit can modify server motion without a client assignment. The existing duel invents an S12 here.
2. Track the selected slot separately from the active attack-damage attribute. Mapped `EntityLivingBase.onUpdate` refreshes equipment attribute modifiers. In trial 7c, the slot update finished with no intervening attacker living or movement update before the 1 HP attack. The raw damage and sequence are confirmed; the attribute value itself was not instrumented.
3. Make server movement and collision follow the observed handler boundaries and packet counts. Revisit when reported coordinates and grounding take effect relative to the living step and push scan. Keep client input sampling and packet delivery phase explicit. Use held-use and active-item observations separately in validation.
4. Repeat only the gaps that matter after those changes. Capture opposed attempts with two human operators and include resistance-11 versus resistance-10 cases. This run confirms rejection at 14 and 16 and overrides at 15 and 17. It does not establish live behavior at the exact boundary or simultaneous opposing order.

## Reproduce

From the repository use the anchors and durations above with `--floor-height 4 --seed 0`. For example:

```sh
d=recordings/duel.wz4A5P1Z
python3 -B -m physics.validate_duel "$d/server.jsonl" "$d/lunar-main.jsonl" "$d/oneclient-alt.jsonl" \
  --after 23675 10776 10814 --ticks 42 --floor-height 4 --seed 0 --events
python3 -B -m physics.validate_duel "$d/server.jsonl" "$d/lunar-main.jsonl" "$d/oneclient-alt.jsonl" \
  --packet-trajectories
```

For the blocked hit, use `--after 17785 4886 4925 --ticks 35 --block-source observed` for the sensitivity comparison. All raw files remain local.

## Rerun after the three simulator corrections

The table above is the original `6449e6b` baseline. This rerun uses the same 11 windows, 528 ticks, anchors, inputs, seed and original raw files. Maxima below are over both players, with position in blocks, motion in blocks/tick and health in HP. Each arrow gives baseline → corrected. Complete per-player RMS, maximum and final values are available from the original replay commands.

| Window | Client position | Client motion | Server position | Server motion | Client / server health maxima |
| --- | --- | --- | --- | --- | --- |
| 1 walk | 7.02e-6 → 7.02e-6 | 6.18e-6 → 6.18e-6 | .279 → .279 | .0826 → .0596 | 0 / 0 |
| 1 strafe | 1.04e-5 → 1.04e-5 | 6.75e-6 → 6.75e-6 | .216 → .216 | .111 → .0844 | 0 / 0 |
| 1 jump | 4.93e-6 → 4.93e-6 | 4.00e-6 → 4.00e-6 | .377 → .377 | .298 → .298 | 0 / 0 |
| 2 | .887 → .887 | .416 → .416 | 1.16 → 1.16 | .412 → .498 | 1 / 1 |
| 3 | 1.01 → 1.01 | .667 → .667 | 1.62 → 1.62 | .412 → .498 | 1 / 1 |
| 4 | 1.20e-5 → .539 | 7.17e-6 → .273 | .539 → .239 | .412 → .0834 | 3 / 3 |
| 5 | .539 → 8.42e-6 | .416 → .594 | .887 → .539 | .412 → .498 | 7 / 7 |
| 6 | .588 → .596 | .436 → .438 | .959 → .970 | .418 → .499 | 1 / 1 |
| 7a–b | .539 → .539 | .416 → .416 | .887 → .887 | .412 → .498 | 6 / 6 |
| 7c | .887 → .887 | .416 → .416 | .887 → .887 | .412 → .498 | 6 → 1 / 6 → 0 |
| 7d | 2.64 → .539 | .416 → .416 | 2.64 → .539 | .532 → .498 | 6 / 0 |

Trial 7c now rejects the follow-up with 1 HP incoming damage. The residual client health difference is one sample before the fresh punch is reflected on both clocks. Trial 7d retains the sprint override on the server and no longer produces an extra predicted S12. Trial 4's key-based block reconstruction still overpredicts damage by 3 HP. The observed-block input variant still removes that health error. It uses the flag only as an input, with no position or motion resets.

Across the fixed windows, attack tick/ID mismatches stayed at 18, ordered S12 mismatches fell from 13 to 12, and attack/movement handler-order mismatches fell from 411 to 410 of 528 server ticks. The combined comparison uses each tick's ordered `attack_begin` and `move_begin` rows. The baseline lists all predicted attacks before its movement reports, and the corrected loop reports its actual generated sequence. A move count difference also counts as an order mismatch. Fixed client ordering improved trial 5 position and worsened trial 4 position, and several peak velocity errors grew. The free-running schedule still picks one report per player per tick by default. No server trace order or report content is passed into that schedule.

In the **separate same-input checks**, all 1,062 report handlers in the windows matched both players' post-handler motion exactly. The previous maximum mover-motion error was 0.09762 blocks/tick. All 15 damage handlers now match acceptance, raw damage, health, resistance, velocity presence, and retained server motion. The 10 actual S12 vectors still match exactly. Effective attack damage in the diagnostic is reconstructed from the selected item at each recorded living update. The original trace did not measure the numeric attribute directly.

The capture shows the important timings in mapped `NetHandlerPlayServer.processPlayer`. It first calls `EntityPlayerMP.onUpdateEntity`, including travel and collision at a transient pose. It then rewinds position before applying the packet displacement and checks for the jump transition with the new packet orientation. In the jump trial, server Y motion was `0.42F` at the end of the first lifted report, with gravity and drag on the following movement handler. Fresh damage at tick 15094 left resistance 20 in the handler and 19 at tick end. That fixes the timer phase relative to multiple queued reports and attacks.

No additional capture is needed to verify these three mechanics in the recorded cases. Live validation of cross-client event order, especially opposed attacks and the exact 11-to-10 resistance boundary, still needs a targeted capture. Exact client-side scheduling would benefit from recording C03 and C09 sends alongside client tick boundaries and the raw attack and use inputs. No latency model or training was started.

## Causal scheduler rerun

`--timing` analyzes the original streams independently of the simulator. Median tick intervals were 50.012 ms on the server, 49.984 ms in Lunar and 66.097 ms in OneClient. The number of adjacent client tick-end markers less than 1 ms apart was 3 in Lunar and 2,013 in OneClient. Each client had 14 gaps over 75 ms. In the full server trace, the distribution of movement handlers per player per server tick was:

| Player | 0 | 1 | 2 | 3 | 4 | 5 | 9 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Lunar (A) | 1,445 | 12,218 | 1,441 | 0 | 1 | 0 | 0 |
| OneClient (B) | 3,491 | 8,163 | 3,446 | 3 | 0 | 1 | 1 |

All 15 outgoing attacks pair with server handlers by connection order and target. Client packet tap to server handler was 1–52 ms by the shared host wall clock. This interval includes main-thread queueing and clock resolution. It cannot identify one-way network delay. The C03 arrival schedule cannot be reconstructed from client end snapshots alone. Batches could originate in the client game loop, Netty, or the server main-thread queue. The short tick-end intervals show that client batching is plausible.

The experiment below uses all 11 original windows, 528 ticks, the same seed, anchors and inferred actions. The causal run uses independent clocks set to the same nominal 50 ms period and phase, with zero transport delay. That choice avoids fitting phases or replaying recorded server events. The clocks can generate zero or multiple reports, but this particular nominal configuration generates one per active client per server tick. The scheduler uses the mapped C03 position/rotation flags and applies delivered feedback before the next client travel. Client metrics are compared at each generated client tick end. Position is in blocks, motion in blocks/tick, and health in HP. Each cell shows the maximum across both players as legacy → causal.

| Window | Client position | Client motion | Server position | Server motion | Client health | Server health |
| --- | --- | --- | --- | --- | --- | --- |
| 1 walk | 7.02e-6 | 6.18e-6 | .279 | .0596 | 0 | 0 |
| 1 strafe | 1.04e-5 | 6.75e-6 | .216 | .0844 | 0 | 0 |
| 1 jump | 4.93e-6 | 4.00e-6 | .377 | .298 | 0 | 0 |
| 2 | .887 → .539 | .416 | 1.16 → .887 | .498 | 1 | 1 |
| 3 | 1.01 → .134 | .667 → .0332 | 1.62 → 1.01 | .498 | 1 → 0 | 1 |
| 4 | .539 | .273 → .416 | .239 | .0834 | 3 → 4 | 3 |
| 5 | 8.42e-6 | .594 → 5.99e-6 | .539 | .498 | 7 | 7 |
| 6 | .596 → .112 | .438 → .0177 | .970 → .596 | .49939 → .49961 | 1 → 0 | 1 |
| 7a–b | .539 → .0270 | .416 → .00511 | .887 → .539 | .498 | 6 | 6 |
| 7c | .887 → .539 | .416 | .887 → .539 | .498 | 1 | 0 |
| 7d | .539 → .114 | .416 → .0280 | .539 → .351 | .498 → .0901 | 6 | 0 |

Single values are equal to the displayed precision. Ordered attack IDs (18), S12 sends (12) and combined movement/attack handlers (410) retain the same mismatch counts out of 528. Movement counts differ on 204 Lunar and 230 OneClient player-ticks. Client tap S12 vectors differ from modeled applications on two Lunar and eight OneClient player-ticks. Better client trajectories in several hit windows are consistent with separating application from server processing. Packet-handler timing remains unresolved. The separate same-input probes still agree for all 15 damage handlers and 1,062 movement handlers. To reproduce either prediction, use the original replay commands with `--schedule causal` (default) or `--schedule legacy`. Run the same command with `--timing` and the three paths to reproduce the capture summary.

### Blocking input and the next capture

The Lunar trace contains one continuous interval of 1,604 tick-end samples where use was false and blocking was true (ticks 3760–5363). All use-key and block samples agree in OneClient. The authoritative Lunar block began at server tick 16568, remained active during the trial 4 hit at 17791, and ended on the next recorded Lunar release handler at 18264. The mapped client checks the held key in `Minecraft.runTick` when an item is active and normally calls `PlayerControllerMP.onStoppedUsingItem` when it sees release. The existing trace establishes a mismatch between the end-of-tick key bit and the active item. It cannot tell whether focus changes, a client-specific input path, or the sampled phase caused it. Under `--block-source observed`, the causal replay removes trial 4's 3 HP server damage error but still has a transient 4 HP client error. S06 is modeled at the next eligible movement handler and applied on a client boundary. The original capture lacks its send and tap markers.

A short paired capture is needed before validating the timing model against real client and server phases. The updated recorder logs loopback-only tick starts, attack/use input edges, C03/C09, C08/C07 release, and incoming S06. The server logger adds S06 send to the existing hook. Use the [targeted timing runbook](DUEL-VALIDATION.md#targeted-timing-follow-up). The updated instrumentation has build and local ForgeCompat hook inspection coverage. Its in-game emission on both profiles is pending.
