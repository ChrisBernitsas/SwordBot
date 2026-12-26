# Localhost timing follow-up

The later [client fidelity audit](DUEL-FIDELITY-RESULTS.md) compares the mapped default against this historical client. Use `--client-model legacy` in the scheduled reproduction commands below for this report's original behavior.

The recorder emitted the new timing fields on both profiles. All 24 outgoing attacks paired with authoritative server handlers. The server accepted 23, comprising 14 fresh hits and nine damage overrides. One second empty-hand hit was rejected. Two other Lunar combat clicks produced no attack packet. Both blocked hits dealt 4 HP even though Lunar's sampled use bit was false at the time.

## Capture and correspondence

The files are preserved under ignored directory `recordings/duel.YPgQMlFD/`. The two named copies are byte-identical to the originals. Sequence and elapsed clocks pass the strict validator, all three files have clean end markers, and server tick ends are contiguous from 456 through 6186.

| File | Entity | Rows | SHA-256 |
| --- | ---: | ---: | --- |
| `lunar-main.jsonl` | 1 | 16,016 | `9a8f33bd5a86ea3729180bfd8da3695815932f08d3f9e37a896d92f13af3fa4d` |
| `oneclient-alt.jsonl` | 0 | 15,865 | `2a28b612ba52dc28b416daa829a6b8fcfd0e56d09379f14a6fb3b9ec6a657611` |
| `server.jsonl` | Both | 56,826 | `a0f248124b99e58625fff2340014db968d1f16cdd3436b1cd7965dbcb514115b` |

| Recorded marker | Lunar | OneClient |
| --- | ---: | ---: |
| Complete ordered START/END pairs | 5,284 | 5,323 |
| Attack down/up edges | 24 / 24 | 4 / 4 |
| Use down/up edges | 8 / 5 | 1 / 1 |
| C03 movement / C09 slot sends | 5,285 / 23 | 5,138 / 1 |
| C02 attack sends | 21 | 3 |
| C08 use / C07 release sends | 7 / 7 | 1 / 1 |
| S06 health receipts | 4 | 24 |

Each client has one leading END-only and one trailing START-only tick. The exact ordered combination of C03 position, look and ground fields, C09 slot, C02 target and tracked action types gives a unique contiguous outbound match for each connection. There are 5,359 matched outgoing rows for Lunar and 5,154 for OneClient. This alignment includes repeated ground-only C03s once anchored by the distinctive payloads. All 75 tracked inbound S06, S19 and S12 rows also align exactly in recipient order and payload. The additional S12s around the first death target dropped-item entity 2. The players' own S12 count is 14.

| Stage interval, shared wall clock | Lunar min / median / max (ms) | OneClient min / median / max (ms) |
| --- | --- | --- |
| C03 tap → server handler | 0 / 34 / 66 | 1 / 38 / 74 |
| C09 tap → server handler | 40 / 43 / 46 | 45 / 45 / 45 |
| C02 tap → server handler | 13 / 42 / 45 | 40 / 45 / 45 |
| C08 tap → server handler | 39 / 42 / 44 | 43 / 43 / 43 |
| C07 release tap → server handler | 33 / 42 / 44 | 46 / 46 / 46 |
| S06 server send → client tap | 0 / 0 / 0 | 0 / 1 / 1 |

All 28 S06 receipts fell between a client END and the following START in the trace. The new value appeared by the next END, 1–62 ms after tap. All 30 S06 sends in the server trace, including the two before client recording, occurred inside the recipient's movement handler. Zero-HP S06 sometimes followed the lethal hit in the same server tick (4835 and 5657) and sometimes in the next (5364 → 5365). The outgoing interval includes Netty and server main-thread queueing. There is no server-side network arrival hook, and tick-END health bounds application without marking its exact instruction.

The server's median tick spacing was 50.016 ms. Lunar's tick-END median was 49.996 ms with no gaps under 1 ms. OneClient's median was 65.266 ms with 328 gaps under 1 ms. Across the full server trace the movement-handler maxima were five from Lunar and four from OneClient in one server tick. OneClient had 186 fewer movement sends than END samples, which is preserved in the pairing. Neither client clock should be reconstructed from a fixed median interval alone.

## Trial outcomes and focus

- **Lunar input check.** Tick 284 has a left-click down edge and no C02. The local aim snapshot also misses. At client ticks 297–325, use down starts active sword blocking and a use-up edge releases it. Server use and release are at ticks 1059 and 1087.
- **OneClient input check.** Tick 461 has an attack edge and no C02. Block starts and releases at client ticks 472 and 503, matched to server ticks 1259 and 1290.
- **Blocked hit 1.** Lunar used the sword at client tick 1324, server tick 2086. At client tick 1392 the use bit was false at both START and END and the sword was still active. There was no use-up callback or release packet at that boundary. OneClient hit at server tick 2293 for 4 HP (20 → 16). Lunar sent release at client tick 1552, matched to server tick 2314, with no recorded use-up callback.
- **Blocked hit 2.** Lunar began blocking at client tick 2058, server tick 2820. The use bit went false at client tick 2110 with the same pattern. The server hit at 2935 dealt 4 HP (20 → 16), and the release arrived at server tick 3355, after Lunar client tick 2593. This produces the two false-use/active-block spans of 160 and 483 END samples. There was also an earlier release at Lunar tick 1164 without a use-up callback. A focus transition is consistent with the user's account. The trace has no focus marker or physical button measurement, so the mechanism that gated release on Lunar remains unresolved.
- **Unblocked hit.** OneClient hit at server tick 3558 for 7 HP (16 → 9) with Lunar's authoritative block false. The capture also contains an extra unblocked 7 HP hit in the opposite direction at tick 2048 (20 → 13). It remains in the analysis.
- **Extra empty-hand pair.** At ticks 4696 and 4699 Lunar was still empty-handed. The first punch dealt 1 HP. The second was rejected at resistance 17. C09 selected the sword only at 4701.
- **Two clicks with no C02.** Lunar clicked at client ticks 4370 and 4374. C09 selected the sword before the second click. Neither click issued a player attack. No opponent was in the recorder's local nearby list at either click, consistent with an aim or range miss. The exact crosshair result and whether an input gate intervened are unknown. Both attempts remain in the edge replay.

### Punch-to-sword overrides

All nine confirmed pairs first dealt 1 HP with an empty hand, then applied 6 HP of additional iron-sword damage, capped by remaining health. No opposing player S12 was generated by these overrides. Every follow-up had Lunar's C09 selection followed by its own living update, then the attack. The measured 7 HP incoming damage is consistent with the refreshed attack attribute. The numeric attribute itself was not recorded. The earlier session's 7c still provides the complementary case where an attack immediately after C09 used the old 1 HP attribute.

| Pair | Punch / sword server ticks | Sword C09 / last living tick | Resistance at sword | OneClient HP before → after sword |
| --- | --- | --- | ---: | --- |
| 1 | 4752 / 4757 | 4756 / 4756 | 15 | 18 → 12 |
| 2 | 4801 / 4806 | 4804 / 4805 | 15 | 11 → 5 |
| 3 | 4830 / 4835 | 4834 / 4834 | 15 | 4 → 0 |
| 4 | 5286 / 5290 | 5289 / 5289 | 16 | 19 → 13 |
| 5 | 5325 / 5329 | 5328 / 5328 | 16 | 12 → 6 |
| 6 | 5359 / 5364 | 5363 / 5363 | 15 | 5 → 0 |
| 7 | 5597 / 5605 | 5604 / 5604 | 12 | 19 → 13 |
| 8 | 5626 / 5632 | 5629 / 5631 | 14 | 12 → 6 |
| 9 | 5653 / 5657 | 5656 / 5656 | 16 | 5 → 0 |

The isolated, observed-input probes match all 24 damage amounts, acceptances, health, resistance, retained motion and player S12 presence. All 14 player S12 vectors match. The maximum motion error across 11,264 observed movement handlers was `3.89e-16` blocks/tick for both mover and neighbor. These probes use actual pre-handler state and are kept separate from free-running predictions.

## Replay changes and errors

The scheduler accepts an explicit sword-release input separate from the sampled hold bit. The ordinary key-driven default still infers release when use clears. The edge sensitivity run preserves active use in the two blocked-hit windows because it sees no use-up callback. It cannot infer Lunar's three later releases that have no callback. The scheduler also processes queued movement handlers far enough to generate the final health update when the duel has become lethal. It leaves post-death motion, respawn and later client application outside the terminal duel. The attribute refresh rule already matched and was retained.

All comparisons below start once per window, with seed 0, fixed 50 ms clocks, and zero transport delay. Anchors use the nearest client END wall time at a settled server END. There is no live packet schedule or pose reset in the prediction. The three lethal windows terminate early, leaving 814 scored ticks of 839 requested. The observed event probe still includes the remainder. With identical held-key/wire proxies, the scheduler change leaves trajectory maxima and order counts at their prior values. The edge sensitivity mode uses raw attack-down and use-up callbacks and the same movement, aim and item proxies. Selected item and aim are still END proxies. No observed block flags, C02 target IDs, C03 poses, S06 values or recorded handler order are supplied by the edge mode.

| Metric | Before `c42cf34`, held-key/wire | After, held-key/wire | After, raw-edge sensitivity |
| --- | ---: | ---: | ---: |
| Ordered attack tick/ID mismatches | 40 | 40 | 40 |
| Ordered S12 mismatches | 26 | 26 | 26 |
| Ordered movement/attack handler mismatches | 569 | 569 | 569 |
| Ordered S06 stream mismatches across full windows and players | 6 | 3 | 1 |
| Error in zero-HP S06 count across full windows | 3 | 0 | 0 |
| Per-player tick S06 mismatches while running | 37 | 40 | 40 |
| Maximum server health error, blocked windows (HP) | 3 | 3 | 0 |
| Maximum Lunar client health error, blocked windows (HP) | 4 | 4 | 4 |

The newly modeled zero-HP packets appear one or two ticks before the actual sends in the three lethal windows. This removes three full-window count errors and adds three per-tick errors. The blocked-hit client health error is transient and remains after the damage amount is corrected in edge mode. The remaining full-window S06 payload error is override 5. Packet grouping, client interpolation and delayed observation timing still affect the integrated prediction.

Maximum errors below are across both players. Position is in blocks and motion is in blocks/tick. Each value applies before and after for the held-key/wire comparison. The edge mode changes the two server health errors shown above and leaves the displayed position and motion maxima unchanged.

| Window | Server / Lunar / OneClient anchors | Scored / requested | Client pos / motion | Server pos / motion | Client / server HP |
| --- | --- | --- | --- | --- | --- |
| Lunar input | 1039 / 278 / 253 | 63 / 63 | <.00002 / <.00002 | <.00002 / <.00002 | 0 / 0 |
| OneClient input | 1240 / 479 / 454 | 63 / 63 | <.00002 / <.00002 | <.00002 / <.00002 | 0 / 0 |
| Extra iron | 2040 / 1279 / 1253 | 28 / 28 | <.00002 / <.00002 | .539 / .498 | 0 / 7 |
| Block 1 | 2082 / 1321 / 1295 | 231 / 231 | .539 / .416 | .213 / <.00002 | 4 / 3 |
| Block 2 | 2816 / 2055 / 2029 | 140 / 140 | .539 / .416 | .468 / <.00002 | 4 / 3 |
| Unblocked | 3550 / 2789 / 2764 | 28 / 28 | <.00002 / <.00002 | .539 / .498 | 7 / 7 |
| Extra punches | 4688 / 3927 / 3901 | 26 / 26 | .00047 / .00004 | .539 / .498 | 0 / 1 |
| Override 1 | 4747 / 3986 / 3960 | 26 / 26 | .00131 / .00009 | .539 / .498 | 6 / 6 |
| Override 2 | 4796 / 4035 / 4009 | 26 / 26 | .539 / .416 | .539 / .498 | 6 / 6 |
| Override 3 | 4826 / 4065 / 4039 | 8 / 16 | .556 / .422 | .649 / .499 | 1 / 4 |
| No C02 | 5075 / 4314 / 4288 | 66 / 66 | .00957 / .00030 | .742 / .537 | 0 / 0 |
| Override 4 | 5281 / 4520 / 4495 | 24 / 24 | .00373 / .00041 | .671 / .498 | 0 / 6 |
| Override 5 | 5321 / 4560 / 4535 | 24 / 24 | .103 / .0113 | .588 / .499 | 6 / 6 |
| Override 6 | 5355 / 4594 / 4568 | 8 / 17 | .539 / .416 | .887 / .498 | 1 / 5 |
| Override 7 | 5593 / 4832 / 4806 | 23 / 23 | .607 / .443 | .988 / .498 | 6 / 6 |
| Override 8 | 5622 / 4861 / 4835 | 23 / 23 | .0233 / .00256 | .629 / .500 | 6 / 6 |
| Override 9 | 5649 / 4888 / 4862 | 7 / 15 | .588 / .435 | .981 / .502 | 1 / 5 |

Run the exact correspondence summary and the block-1 sensitivity comparison from the repository:

```sh
d=recordings/duel.YPgQMlFD
python3 -B -m physics.validate_duel "$d/server.jsonl" "$d/lunar-main.jsonl" "$d/oneclient-alt.jsonl" --timing
python3 -B -m physics.validate_duel "$d/server.jsonl" "$d/lunar-main.jsonl" "$d/oneclient-alt.jsonl" \
  --after 2082 1321 1295 --ticks 231 --attack-source edge --block-source edge
```

Repeat with the table anchors and requested lengths. Omit both edge flags to reproduce the held-key/wire scores. The same-input full-session check runs `inspect_attacks` and `inspect_moves` over the validated server rows. The original 11 validation windows also reproduce their previous default results. The new input and packet markers are sufficient for these scoped corrections. A future experiment would need a focus marker to attribute Lunar's deferred release, and a server arrival marker to split transport from the handler queue. Opposed simultaneous attacks and the exact resistance boundary remain untested live.
