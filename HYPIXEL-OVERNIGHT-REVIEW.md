# Experimental overnight checkpoint review

The run ended cleanly at iteration 16,704 after 33,524.6 seconds, with 821,035,008 additional learner decisions per lineage. The saved counters are 1,051,683,286 cumulative server ticks for A and 1,051,884,515 for B. Both original lineages and all scheduled and final checkpoints are intact.

**Choose A-q2 and B-final for managed testing.** A-q2 is iteration 8,320 (635,744,560 cumulative server ticks). B-final is iteration 16,704. The result supports stronger play than A223/B223 in both physics profiles. It does not establish a decisive ordering among the four late candidates, nor does it validate the experimental physics as Hypixel's actual behavior. The final promotion holdout remains sealed.

## Training and independent evaluation

The existing working panel improved quickly and then plateaued. The terminal working pass was interrupted during B's vanilla grid (10 of 54 cells), so it is not used for endpoint selection. The fresh evaluation includes that final checkpoint in full.

| Updates | Additional decisions per lineage | A vanilla | A experimental | B vanilla | B experimental |
|---:|---:|---:|---:|---:|---:|
| 0 | 0 | 61.5% | 61.8% | 59.1% | 58.2% |
| 1,920 | 94.4M | 66.9% | 67.1% | 66.3% | 65.4% |
| 3,840 | 188.7M | 67.1% | 67.2% | 70.5% | 70.3% |
| 5,760 | 283.1M | 70.7% | 69.2% | 66.4% | 68.5% |
| 9,600 | 471.9M | 68.9% | 68.6% | 69.4% | 69.1% |
| 13,440 | 660.6M | 68.1% | 71.5% | 68.2% | 69.7% |
| 15,360 | 755.0M | 70.7% | 70.5% | 69.6% | 69.4% |
| 16,512 | 811.6M | 69.1% | 70.1% | 70.1% | 72.1% |

All three fresh panels use independent seeds, both seat assignments and the same conditions within each comparison. Counts are perspective rows. The reciprocal fixtures can describe the same fight from each side, so uncertainty is clustered by scenario seed. Wins, losses, draws and timeouts remain separate. Half-credit scores add half a point per draw or timeout.

| Panel | Coverage | Wins | Losses | Timeouts | Draws |
|---|---|---:|---:|---:|---:|
| Screen | All intermediate, final and complete working-best cuts, plus A223/B223. Includes established opponents, old learned policies and five independent profiles. Four perspective rows per cell. | 8,779 | 1,605 | 0 | 0 |
| Confirmation | Six shortlisted cuts, A223/B223, both physics profiles, all eight sampled caps and greedy at 6/12/30. Sixteen rows per usual cell, 48 for the named 12-CPS direct cells. | 13,862 | 6,986 | 80 | 0 |
| Deep reciprocal | Four late finalists and the two 223M references. Both profiles, sampled 12 CPS, full 48-scenario gear/distance/RTT cross with mirrored roles. 96 rows per directional cell. | 2,880 | 2,880 | 0 | 0 |

Raw duel JSONLs, condition summaries, provenance/hashes, pursuit rows and working curve CSVs are in `out/overnight-independent-{screen,confirm,direct}`. The three panels total 37,072 perspective rows, plus 3,620 standalone pursuit rows. Fine-grained high-CPS and gear strata in the confirmation have fewer scenarios than the deep 12-CPS panel. Treat apparent small rank reversals there as uncertain.

### Direct strength

Wins/losses against A223/B223 in the confirmation, with both modes pooled over their measured CPS cells. There were zero draws and zero timeouts in these matches.

| Cut | Vanilla W–L | Experimental W–L | Sampled 6/12/30 | Greedy 6/12/30 |
|---|---:|---:|---:|---:|
| A-q2 | 341–139 | 343–137 | 228–92 | 201–119 |
| A-q3 | 349–131 | 335–145 | 226–94 | 210–110 |
| A-final | 324–156 | 321–159 | 216–104 | 195–125 |
| B-q2 | 323–157 | 315–165 | 211–109 | 199–121 |
| B-working-best | 318–162 | 311–169 | 204–116 | 195–125 |
| B-final | 335–145 | 341–139 | 224–96 | 213–107 |

The exact reciprocal panel below shows **wins**, with 192 fights per cell across vanilla and experimental combined, split evenly by profile. Losses are 192 minus wins and every cell has zero timeouts and draws. See the JSONLs for separate profile matrices.

| Row wins against column | A223 | B223 | A-q2 | A-q3 | B-q2 | B-final |
|---|---:|---:|---:|---:|---:|---:|
| A223 | | 99 | 66 | 72 | 77 | 73 |
| B223 | 93 | | 63 | 68 | 70 | 68 |
| A-q2 | 126 | 129 | | 97 | 96 | 94 |
| A-q3 | 120 | 124 | 95 | | 102 | 96 |
| B-q2 | 115 | 122 | 96 | 90 | | 96 |
| B-final | 119 | 124 | 98 | 96 | 96 | |

In the full-cross deep panel, A-q2 beat the 223M references 255–129 (66.4%) and B-final 243–141 (63.3%). Profile-specific results were A-q2 129–63 vanilla and 126–66 experimental, and B-final 125–67 vanilla and 118–74 experimental. A-q2 and A-q3 were 97–95 head-to-head, and B-final and B-q2 split 96–96. Against common opponents, the paired confidence intervals span zero for both within-lineage comparisons. A-q2 gets the live slot for stronger sampled retention against the 223M references and better re-entry and pursuit results than A's final. B-final gets the slot for strongest overall B confirmation across both modes. Retain A-q3 and B-q2 as close alternatives. The working-best cuts at A 13,824 and B 7,872 do not get precedence based on their old panel scores.

### Cadence, RTT and gear

Sampled challenger wins against both 223M references at the same cap on each side. Both physics profiles are pooled. There were no timeouts or draws. Denominators differ because 12 CPS includes the larger direct subpanel.

| Cut | 4 | 6 | 8 | 10 | 12 | 15 | 20 | 30 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A-q2 | 53/64 | 52/64 | 55/64 | 50/64 | 132/192 | 51/64 | 46/64 | 44/64 |
| A-q3 | 53/64 | 49/64 | 51/64 | 49/64 | 135/192 | 48/64 | 47/64 | 42/64 |
| A-final | 50/64 | 47/64 | 46/64 | 51/64 | 125/192 | 45/64 | 42/64 | 44/64 |
| B-q2 | 47/64 | 49/64 | 43/64 | 43/64 | 122/192 | 49/64 | 46/64 | 40/64 |
| B-final | 52/64 | 51/64 | 52/64 | 46/64 | 129/192 | 49/64 | 40/64 | 44/64 |

The selected policies retained a 44–20 edge at matched 30 CPS, but their edge was larger at 4–10 CPS. They remained favored when their actual RTT was more than 40 ms higher than their rival's at 6/12/30 CPS (A-q2 69/108, B-final 65/108). With RTTs within 40 ms they won 83/104 and 85/104. Both have much more difficulty in mixed gear versus full diamond (15/68 and 7/68) and won all 68 bouts when the equipment advantage was reversed. Against both references, they won 87/120 and 83/120 from 12–16 blocks, and 59/88 and 55/88 from the close band. These equipment and distance results do not isolate the sword, armor and starting-HP contributions. Exact kits and realized role RTTs are recorded per match.

## Combat behavior

The following rates combine the matched sampled ReentryCycleEarly, HumanReentryTimed and adaptive-strong cells across measured caps and both profiles. Ranged-action rates use far decisions (at least six blocks), and accepted hits are determined by the server. A requested tap can miss or be suppressed by item use or click handling, and a server-accepted hit may be a damage override.

| Metric | A223 → A-q2 | B223 → B-final |
|---|---:|---:|
| Accepted hits / requested taps | 7.1% → 8.1% | 7.1% → 8.8% |
| Damage HP / requested tap | 0.137 → 0.165 | 0.142 → 0.173 |
| Taps farther than 3.6 blocks / taps | 66.1% → 63.1% | 65.7% → 63.6% |
| Accepted sprint hits / accepted hits | 72.0% → 77.6% | 47.7% → 71.1% |
| Criticals / accepted hits | 36.8% → 52.9% | 47.4% → 45.9% |
| Blocked incoming accepted hits / incoming accepted hits | 16.3% → 54.0% | 5.6% → 49.5% |
| Next-decision takeoff / applied velocity opportunities | 73.0% → 58.8% | 1.1% → 78.8% |
| Gap closes / receding-opponent ticks | 15.1% → 27.3% | 21.2% → 27.7% |
| Mean longest consecutive accepted-hit streak | 2.16 → 2.46 | 2.17 → 2.49 |
| Far upward aim decisions | 6.4% → 22.5% | 28.9% → 23.0% |
| Far sneak decisions | 16.1% → 2.4% | 9.6% → 2.6% |
| Far held-use decisions | 18.4% → 6.5% | 15.3% → 7.4% |
| Far decisions with one or more taps | 37.3% → 39.1% | 44.3% → 45.0% |
| Rapid yaw reversals / decisions | 5.2% → 2.5% | 3.9% → 2.9% |

- More incoming hits were actually blocked. A and B followed those blocks with an accepted return hit within ten server ticks on 981 and 966 occasions, up from 215 and 35. This supports better defensive timing. The metric does not establish a full unblock/attack/reblock sequence or its causal advantage.
- Sprint hits increased even though A's sprint stop/restart candidates decreased and B's were nearly unchanged. B's takeoff timing after velocity changed sharply. It still takes a matched jump intervention to measure whether those takeoffs improve displacement or outcomes. Sprint persistence and frequent jumps can create the same event signatures. The observed critical increase was specific to A.
- Longer streaks did not translate into more observed interruptions of incoming streaks (A 101 → 91, B 92 → 86). Accepted returns within ten ticks per incoming accepted hit were approximately flat (A 63% → 60%, B 63% → 64%). Strafing input became less frequent overall, and sampled B remained balanced left/right. The data show better offensive sequencing and damage efficiency with limited evidence of better combo escapes or mid-trade reactions.
- The strongest new improvement is pursuit of a target that does not re-enter voluntarily. Against a continuously sprinting escape script at 6 CPS, A223 recovered a visible hitbox pick on 0/16 bouts, B223 on 12/16, and both selected cuts on 16/16. Accepted damage followed in 16/16 for A-q2 and 14/16 for B-final. At 30 CPS both selected cuts converted all 16, with median first damage at 51.5 and 50.5 ticks. The direct non-jumping sprint control made no contact in the sprint subgroup. In the catchable subgroup all policies dealt damage in 64/64 at both caps. These are interception results against a motion model, with more sprint-jump takeoffs than the old policies. A race against a human who chooses when to re-enter can differ.
- HumanReentryTimed at sampled 6/12/30 ended A223 75–21–0 and B223 72–23–1, versus both selected policies at 84–12–0 (W/L/timeout). Transfer to the recorded human strategy remains unmeasured. On completed wide excursions against the timed specialist, the selected policies opened with the first accepted hit in 72% and 74%, versus 43% and 55%. Mean excursion damage margin rose from +0.63 to +1.63 HP for A and +0.68 to +1.46 HP for B. ReentryCycleEarly still beat or timed out against each selected model in 21 of 96 sampled matched bouts. Upward aim, extra clicks and some unnecessary movement remain.

## Managed localhost comparisons

The four-policy JAR was built and verified locally. Java and Python agreed on 8,142 feature/action fixture decisions across all eight caps, in both greedy and sampled modes. Maximum logit error was 5.72e-6. The ordinary localhost JAR includes no remote-duel marker. A separate disposable vanilla server verified the named round, eight-CPS control, adjustable proxy latency, P4 kit metadata and round lifecycle.

Close both Minecraft clients and stop any server already using port 25565. In Terminal:

```sh
cd "$HOME/Desktop/Bedwars AI/SwordBot-terrain-fall"
PY=../SwordBot/out/rl-venv/bin/python
ART=../SwordBot-native-tracker/out/resident-league-review-models
CANDIDATES=out/overnight-independent-confirm
"$PY" -B -m diagnostics.fixed_duel --server-only \
  --rounds iB4NANA_ SplitSplat72 \
  --overnight "$ART/A223.pt" "$ART/B223.pt" "$CANDIDATES/A-q2.pt" "$CANDIDATES/B-final.pt"
```

For direct localhost, join both clients to 127.0.0.1:25565. For adjustable RTT, run the following in another Terminal from the same worktree, then connect Lunar on 25566 and OneClient on 25567.

```sh
../SwordBot/out/rl-venv/bin/python -B -m diagnostics.round_latency --human 20 20 --bot 0 0
```

Run the commands from Lunar. The latency commands apply to subsequent rounds when the proxy is in use.

```text
/round kit human iron-wood
/round kit bot iron-wood
/round cps 12
/round latency human fixed 20 20
/round latency bot random 20 100 0.35
/round telemetry on
/round start 8 overnight-a-sampled 0
```

Use `overnight-a`, `overnight-b`, `a223` or `b223` with `-greedy` or `-sampled`. Use the same kit and fixed delays when comparing checkpoint behavior. Repeat from 4, 8 and 12 blocks. A trailing `0` leaves fights open-ended. `/round reset` repeats the current setup and `/round stop` closes the recordings. Select `p4-diamond` for full Protection IV diamond and a Sharpness I diamond sword, `diamond-iron-sharp` for permanent leather, diamond leggings and boots and a Sharpness I iron sword, or the existing `diamond` and armor-sword presets. Any integer CPS cap from 1 to 30 works, with at most three presses per tick. Estimated HP saved by block is omitted for a Protection-equipped defender because the random reduction was not recorded. Accepted blocked hits remain in the telemetry.

## Local mechanics and terrain acceptance

The pinned server ran headless client protocol tests on a disposable loopback world. A three-block drop produced no fall damage. On the five-block drop, the server used **4.844478 blocks** of accumulated fall distance and applied **2 HP** in both unarmored and blocking diamond cases. Full Protection IV reduced a 2 HP fall to 0.64 HP and 0.96 HP across two runs, both inside the predicted 0.40–1.20 HP interval. A preceding wooden hit rejected the fall's raw 2 HP at resistance 18. A preceding fist hit allowed a 1 HP fall override at resistance 18. A Sharpness I wooden sword produced **6.25 HP raw grounded** and **8.75 HP raw descending**. These tests exercised the actual server movement and damage handlers with test movement reports. They do not establish normal Lunar/OneClient edge movement or client packet-application timing. The raw traces are in `out/fall-enchant-control` and `out/fall-enchant-resistance-control`. The Java collision oracle also matched all 516 full-block clipping cases with zero position discrepancy.

### First manual terrain trial

After any managed round session, stop that server normally. Leave the two JARs installed. Start a diagnostic-only world from this worktree and reconnect both clients directly to 25565. Keep the bot idle. Leave toggle sprint off for this control.

```sh
bash server.sh --duel-trace --isolated-world
```

1. Load the trial area by bringing both accounts to `-442.5 6 -623.5` in spectator mode. In a second Terminal in the worktree, run `"$PY" -B -m diagnostics.terrain_lab commands --layout bridge`. Enter the printed setup in the **isolated** server console. Run `"$PY" -B -m diagnostics.terrain_lab layout --layout bridge > out/manual-bridge-layout.json` to save the geometry.
2. Open both games in first person. Park OneClient at `-442.50 4 -623.50 0 0`. Put Lunar at `-442.50 4 -616.50 -90 0`. Switch both to Survival, leave hands empty and start recording on both clients with J. Keep OneClient stationary.
3. On Lunar, hold sneak and W for two seconds, then release both for one second. Expected observation is grounded edge trimming. Use the console to reset Lunar to exactly `-442.50 4 -616.50 -90 0`. Hold W for about one second **without sneak**, then release. Let the fall play out and keep both recordings running until the death or landing state is visible.
4. Stop both recorders with J, then stop the server normally. Preserve all three trace files. Compare the last supported position, first airborne report, first Y below −64 and death separately. Actual vanilla void damage is time-distributed. The simulated arena eliminates at its cutoff plane. This trial checks normal client movement at the edge and separates the elimination rule from movement error.

After the bridge pair is analyzed, repeat the logged larger drop by walking off the real ledge on each client and compare the first applied S19/S12/S06 with the headless trace. The [drop and knockback setups](BEDWARS-TERRAIN-NEXT.md#localhost-controls) and [side-punch positions](TERRAIN-STAGE1.md#prepared-localhost-validation) specify the remaining manual controls. Those are the gates for increasing the terrain share and using landing hit timing as an evaluation signal.

## Sharded preflight and throughput

The native preflight used two independent shards, 16 arenas, radius-two voxels, two 36-decision fragments per arena, terrain and enchanted test gear. Single-pool and sharded runs selected identical actions and matched features, critic inputs, terminal rewards, clock-derived trajectories and all 28 administrative cut records. Maximum joint likelihood difference between shard counts was 6.68e-6. Adam was migrated without replacing old actor parameters, and a checkpoint restored before update two produced identical actor/critic and optimizer states to the uninterrupted learner on the same saved fragment. Terrain historical models reloaded with their observation manifest intact. Restoration starts fresh arenas after a process restart. This check does not serialize in-flight packet queues.

Bounded per-lineage benchmarks use the final weights and optimizers, six workers, four learner threads and 32-decision fragments. Values are medians of three collection-plus-PPO updates, with evaluation and process startup outside timing. RSS is parent peak. Worker peak totals can count shared pages multiple times.

| Width | Arena assignment | Server ticks/s | Learner decisions/s | Parent RSS |
|---:|---|---:|---:|---:|
| 768 | Flat reference | 63.0k | 62.5k | 739 MiB |
| 768 | Stage 0 bounded | 44.0k | 43.4k | 818 MiB |
| 768 | Stage 3 mixed terrain | 43.9k | 42.4k | 820 MiB |
| 1,536 | Flat reference | 53.2k | 52.9k | 960 MiB |
| 1,536 | Stage 0 bounded | 49.7k | 49.2k | 1,110 MiB |
| 1,536 | Stage 3 mixed terrain | 48.0k | 47.6k | 1,107 MiB |

At Stage 0 width 1,536, collection and PPO took around 0.44 and 0.55 seconds per update. The parent spent about 0.52 seconds in minibatches, including about 0.26 seconds in forward/loss, 0.19 in backward/clipping and 0.06 in Adam. Typical worker phase medians were 0.088 s in V2 inference and sampling, 0.087 s in dispatch, 0.050 s in native simulation/encoding, 0.047 s in packing and 0.042 s in historical inference. Parent merge took about 0.01 s. Summed worker peaks were about 3.4 GiB. Prioritize PPO compute and the residual policy's batched inference/sampling path. A native geometry rewrite would not address the largest measured costs. Repeat at a longer steady-state window before using a small difference between settings to change the run.

## Prepared next curriculum

Start Stage 0 under vanilla physics with the complete overnight A/B bundle as the training continuation, preserving both optimizers and lineage history. The localhost A choice is a frozen evaluation reference. It does not roll the A learner back. Keep the 55% live self/peer mix, 20% historical, 5% specialist, 10% scripted and 10% flat rehearsal, plus independent directional latency and the existing CPS mixture. Use long bounded fights with a 90-second administrative cap, value bootstrap and unchanged natural kill rewards. In the opt-in enchanted mix, independently sample leather/wood, iron/wood, diamond/iron-sharp and full P4 kits in proportions 35/35/20/10. Preserve the old diamond benchmark and separate P4-Hacker controller. The equipment observations and action space of the actors remain compatible with earlier flat references. Live kit effects are not inferred from privileged state.

Reserve a 30M-decision checkpoint review per lineage before extending to 120M. Compare A-q2/B-final and A223/B223 for flat retention at 6, 12 and 30 CPS. Inspect armor/RTT disadvantages and count administrative censoring separately. Advance from platforms to bridges, ledges, and irregular layouts when the current terrain passes the live gate, agents recover from lateral knockback near the edge, and failures no longer concentrate in unforced void exits. An observation-only edge guard supplies some scripted opposition. Other scripted opponents remain unguarded to keep both challenge types represented. Measure knockback redirection with fixed initial S12/contact heading and varied actions, scoring edge survival and the next accepted trade. Do not infer redirection from movement inputs alone. This stage has no mutable blocks.

The launch configuration is available as a dry run. No sustained training was started.

```sh
cd "$HOME/Desktop/Bedwars AI/SwordBot-terrain-fall"
PY=../SwordBot/out/rl-venv/bin/python
ART=../SwordBot-native-tracker/out
"$PY" -B -m learning.resident_league_v2 \
  "$ART/sustained-v2-native-overnight-20261230-b" out/bedwars-terrain-stage0 \
  --artifact-root ../SwordBot-native-tracker \
  --resident-source "$ART/resident-hypixel-overnight" \
  --library out/wave-terrain-abi10.so --profile vanilla \
  --terrain-stage 0 --terrain-radius 2 --terrain-limit 1800 \
  --width 1536 --length 32 --workers 6 --threads 4 \
  --decisions 120000000 --seconds 10800
```

At the measured Stage 0 throughput, the 120M-per-lineage budget is around 1.35 hours of collection plus PPO. Allow roughly 1.5–1.9 hours with evaluation and checkpointing. The optional enchanted mix is a separate `--enchanted-kits` flag, to be enabled after the managed kit and client controls. Checkpoints are atomic, the stop mechanism remains a run-directory `STOP` file, and new training-bank seeds stay independent of the sealed promotion data.
