# Sustained V2 live and independent evaluations

## Captures and outcomes

The main session has 39 eight-block, full-diamond rounds, 18 human wins and 21 losses. No round drew or timed out. The two preliminary rounds at 4 and 8 blocks ended in human wins at full health, with zero bot attack handlers in either round. They establish round setup and recorder behavior and are kept separate from active-policy scores. There was no verified 12-block match in this capture.

The source files are untouched. The nine SHA-256-checked copies under out/v2-live-review/raw include both server traces, three complete paired sets of active rounds, and a short unscored OneClient capture. The Lunar recorder in the direct segment ended on a connection change after the last boundary. Client role, session, round, actor entity, server tick, sequence and elapsed clock were checked before comparing the active rounds. Raw captures, the archive, model artifacts and detailed local outputs remain outside Git.

| Added transport | Opponent | Round IDs | Human W–L | Bot W–L |
|---|---|---|---:|---:|
| direct | V2A greedy | 1–6 | 4–2 | 2–4 |
| proxy, reported 40 ms | V2A greedy | 7–17 | 4–7 | 7–4 |
| proxy, reported 40 ms | V2A sampled | 18–25 | 4–4 | 4–4 |
| proxy, reported 40 ms | V2B greedy | 26–35 | 2–8 | 8–2 |
| proxy, reported 40 ms | V2B sampled | 36–39 | 3–1 | 1–3 |

Historical client socket ports establish direct versus proxied transport. The exact directional delay was not in these markers. Policy, mode, play order and latency were not crossed, and the human was learning the matchup, so the table supports neither a causal latency estimate nor a clean greedy/sampled ranking. The two preliminary direct rounds are excluded from all figures below.

## Combat measurements

Over 560 seconds of fight time, the human produced 1,584 physical attack edges (2.83/s), 1,562 swing sends, and 710 target attack sends. There were 716 attack edges associated with the target in the cached pick. The bot requested 13,477 presses (24.07/s), sent 10,518 swing packets and 3,584 target attack packets. 8,667 requests (64.3%) were from a policy-visible horizontal gap of at least 3.6 blocks. 2,473 decisions requested a burst. Captured sends and server handlers use their own round boundaries. Strict FIFO/time pairing resolved 706 human and 2,732 bot sends individually. The high burst rate and different client/server round boundaries leave some pairings ambiguous.

| Server measurement | Human | Bot |
|---|---:|---:|
| Attack handlers | 706 | 3,544 |
| No matched damage call | 1 | 19 |
| Rejected by damage handler | 310 | 2,971 |
| Fresh accepted | 338 | 449 |
| Accepted stronger overrides | 57 | 105 |
| Accepted with critical damage signature | 258 | 205 |
| Critical overrides | 57 | 105 |
| Health removed | 669.8 HP | 712.8 HP |
| Accepted hits into active block | 67 | 224 |
| Model HP saved by the defender's block on these hits | 57.3 | 156.0 |
| Attacker sprint cleared during accepted attack | 247 | 242 |
| Sprint-start report within 150 ms of such a clear | 23 | 12 |

The human took the first accepted hit in 20 rounds and the bot in 19. A combo here is consecutive accepted hits without an opposing accepted hit or a gap above 15 server ticks. The bot recorded 124 combos of two or more hits versus 54 for the human, with a longest run of six for each. There were 128 human and 134 bot accepted attacks followed by a server-confirmed block start within 100 ms. These are temporal sequences, and block use only enters the damage calculation when the target is actively blocking at its damage handler. Block savings estimate mitigation before the lethal-health clamp. Critical signatures derive from the raw unenchanted damage multiplier plus airborne fall state. A stronger override usually added critical damage, and no override produced a new victim S12 in these rounds.

For attacks originating from the human, median victim wire velocity was 0.896 horizontal and 0.409 vertical blocks/tick. For bot attacks it was 0.826 and 0.361. Five ticks after the packet, the median displacement projected away from the attacker was 0.363 blocks for the bot and 1.510 for the human, among 301 and 393 samples that survived and had no intervening accepted hit on that target. These contrasting displacement results coexist with somewhat larger initial wire velocities on the bot. Inputs, airborne state, subsequent client motion and unpaired contacts contribute to the displacement comparison.

With recorded server inputs, the Python mechanics matched all 4,230 damage decisions, raw damage, resistance, retained motion and velocity presence. All 787 self S12 vectors matched exactly in raw wire units. Maximum health difference was 0.000000763 HP. This is an observed-state replay, with the effective attack attribute reconstructed at living-task boundaries. It does not claim free-running trajectory reconstruction.

Summed client input counts include 125 human and 43 bot short W-release/return candidates near an attack send. They do not establish deliberate W-tapping or that the observed sprint restart was caused by W. The human had 32 grounded-to-airborne samples with jump held within 150 ms of own S12 receipt, median 5 ms. The bot had none. A receipt-to-sample interval does not measure when vanilla applied the packet or quantify the effect of a reset. Human and bot armor/held-weapon snapshots agreed with the assigned kit except for 11 human client ticks, all in direct greedy rounds. The same-input replay uses actual item/attribute state.

## Pursuit and action parity

Across the 39 competitive rounds, the geometry analyzer found 232 post-contact excursions from within 3.4 blocks to at least 4.0 blocks, including the one that never recovered. Of these, 91 contained sustained human turn-and-run inputs and reached at least 5 blocks. They all returned to the 3.4-block band. Median peak gap was 8.24 blocks and the median entire excursion lasted 1.85 s. From peak to recontact, median bot displacement projected toward contact was 3.56 blocks and human displacement was 1.45 blocks, measured independently for each side. The bots therefore did pursue on foot. This does not establish interception or effective jump pursuit against an opponent who never re-enters.

In the 91 turn-and-run excursions, the bot landed first 58 times, the human 32 times (30 critical), and one had no accepted hit in the scored contact window. Human health removed minus health received averaged +1.03 HP across the 90 windows with an accepted hit, despite landing first less often. Thirty excursions instead showed sustained human backpedaling with no sustained turn-and-run, and each returned. The bot landed first in 26 of those. Damage samples end at the earlier of the next excursion or 500 ms after crossing back into the contact band, and may include handlers up to 50 ms before the crossing. They do not isolate the causal contribution of blocking, backpedaling or criticals.

Both bots issued forward for 4,179 of 4,549 far client samples (at least 5 blocks) and faced within 45° in 4,538. Of 54 jump requests, zero came from a grounded or jump-eligible observation. No bot tick pair showed an input-associated launch from ground. The human had 457 such launches and 157 with sprint facing toward the opponent at far range. The movement problem is the absence of timely jump decisions and the repeated exposure to favorable re-entry, consistent with the recorded decisions. The bots did not realize a broad sprint-jump pursuit behavior.

Python recomputed all 10,952 Java action selections from the exact logged features, with recorded uniforms for sampled play. Forward/back/left/right/jump/held use matched 10,949 of 10,952 same-index client key samples. Three timing differences remain without exact input/application boundaries. Kit, actor schema and stored turn bins were held fixed. In all 10,952 decisions RTT estimate fields were marked unknown, matching the sustained training input contract, while RTT independently affected packet arrivals.

| Policy | Requested CPS | Swing sends/s | Sneak decisions | Use decisions (at ≥5 blocks) | Pitch ≤−15° at ≥5 blocks |
|---|---:|---:|---:|---:|---:|
| V2A greedy | 23.01 | 18.64 | 7 | 218 (94) | 980 |
| V2A sampled | 24.31 | 17.22 | 55 | 244 (142) | 360 |
| V2B greedy | 24.70 | 20.25 | 32 | 99 (26) | 127 |
| V2B sampled | 27.19 | 19.43 | 25 | 65 (31) | 0 |

In 1,441 of the 1,467 far upward-pitch decisions, the input also indicated more than 10° of downward aim error. Far upward aim was substantial for V2A, including greedy mode. The four V2B-sampled rounds provide no examples under this threshold. Far blocking and away clicks indicate wasted actions under the stated thresholds rather than proof that every local decision had zero tactical value.

## Matched CPS intervention

Two unchanged V2 checkpoints, two inference modes, six opponents (Max, Fixed, original HumanReentry, tuned tactical, spacer and blocker), 12 independent crossed scenes × both seats per opponent, 144 duels per cell and 2,304 total. The same initial weights, scenario and action-random streams were reused. Only the V2 subject's rolling budget, visible budget fields and legal attack mask changed. Its maximum remained three presses per client tick. The counterpart's behavior and budget were unchanged. Lower caps can alter other actions through the budget features, and short bursts can still spend most of the budget early in a window.

| Rolling cap | V2A sampled W | V2A greedy W | V2B sampled W | V2B greedy W | Realized pooled presses/s |
|---:|---:|---:|---:|---:|---:|
| 8 | 45/144 | 54/144 | 54/144 | 58/144 | 7.58 |
| 12 | 60/144 | 70/144 | 64/144 | 70/144 | 11.45 |
| 20 | 63/144 | 87/144 | 65/144 | 85/144 | 18.94 |
| 30 | 60/144 | 89/144 | 57/144 | 89/144 | 24.30 |

No draws or timeouts. Pooled score rose from 36.6% at 8 to 52.1% at 20, and 51.2% at 30. The 20-to-30 difference is small and mode-dependent. At 30 the subject issued ~28% more presses per second than at 20, and had a lower share accepted per requested press (5.7% versus 6.5%). Greedy performance increased slightly while sampled results fell in both lineages. This supports a meaningful cadence contribution under a severe cap reduction while leaving hit selection and positioning as separate determinants. It does not estimate what would happen if the human fought the same policies at lower CPS live. These are budget interventions on policies trained with 30 CPS.

## Independent evaluation and mechanics audit

The supplied suite ran unmodified on the flat-ground Python reference. The quick tier uses 35 opponents, 10 fresh scenes per opponent with both seatings (700 duels per policy and mode), and a 60-second cap. It crosses independently sampled weapons, distance bands, equipment assignments and asymmetric RTT, with only 10 of the possible scene combinations per matchup. No duel ended in a draw or timeout. Competitive score here is wins plus half of draws/timeouts divided by fights. Because there were zero, it equals outright win rate. The suite internally groups no-winner outcomes into timeouts, groups asymmetric labels by spawn orientation before swapping, and uses observed hurt rises as proxies. For role-specific RTT analysis use the raw reordered per-seat RTT array. The optional 60-HP mode was outside this test.

| Actor | Mode | Wins | Losses | Draws | Timeouts | Competitive score | Unseen-only wins |
|---|---|---:|---:|---:|---:|---:|---:|
| B-73907 | sampled | 320 | 380 | 0 | 0 | 45.7% | 86/200 |
| B-73907 | greedy | 451 | 249 | 0 | 0 | 64.4% | 128/200 |
| V2A | sampled | 486 | 214 | 0 | 0 | 69.4% | 148/200 |
| V2A | greedy | 537 | 163 | 0 | 0 | 76.7% | 163/200 |
| V2B | sampled | 491 | 209 | 0 | 0 | 70.1% | 153/200 |
| V2B | greedy | 510 | 190 | 0 | 0 | 72.9% | 151/200 |

Ten archive checks passed. Audited controller inputs are derived from client-visible poses and animation state. A visible hurt rise can be caused by a different accepted hit, and can miss overrides. The suite's click-to-hurt latency estimate includes server queuing, hurt/status visibility and application delay. Its tick-indexed 20-decision cadence limit and counter-click behavior are scripting heuristics, with the latter allowed to bypass the nominal profile click interval subject to its hard budget. A 20-decision window can differ from a real wall-time window during catch-up. The engine still enforces targeting, admission, use state and hurt resistance. A scripted burst or fresh hurt observation is not a proof of control technique.

Mapped MCP 1.8.9 methods inspected locally include Minecraft.runTick/clickMouse, EntityLivingBase.attackEntityFrom and EntityPlayer.attackTargetEntityWithCurrentItem. The accepted sprint hit path multiplies the attacker's horizontal motion by 0.6 and clears sprint. The client prediction and restart can occur independently of damage acceptance. The archive's single stationary check reproduced two sprint bonuses after a W, S, sneak or block interruption, and only the first bonus when continuously holding W on that trace. The live sprint flags include many clears with no closely matched restart packet, so there is no universal requirement to send a W-tap. A same-window stationary click fixture produces 10 hits and 16 damage at 1, 2 and 3 taps per tick. The unarmored block fixture yields 8.0 to 4.5 HP. These have the expected mechanisms and agree with the live replay's held-out same-input damage.

The archive's click on the scheduled velocity-arrival tick changes six-tick displacement from 2.257 to 1.051 blocks in one case. Mapped attack prediction can reduce local post-receipt motion when the local sprint attack is dispatched at that phase. Earlier and later taps in that fixture did not change the result. The advancing jump-reset fixture changes 12-tick displacement from 2.551 to 1.664 blocks, and the stationary fixture remains 4.425. These are conditional simulator observations. The diagnostics time those actions from a hurt signal or fixed tick offsets. The live round capture does not independently establish the melee reset displacement difference with matched initial states. The archive's published tactic ablation and 70.6 score are its reported findings. The present comparison did not repeat its parameter search or ablations.

Hash-reserved combinations are excluded from training. This includes the explicit unseen mixtures and the named evader-strong profile, which happens to hash into the reserved group. No profile from this package was admitted to the existing curriculum. For a later minority of the scripted share, the held-in blocker, spacer and tuned profiles are plausible candidates, subject to a training-eligible provenance record and an explicit curriculum change. The original archive has no stated distribution license. Its code and profiles remain local. The official promotion holdout was untouched.

## Human-reentry opponent and continuation

HumanReentryLive is a separate evaluation opponent, with the original unchanged. It uses visible geometry and movement only. It tries a bounded retreating sprint-jump, turns back around eight blocks, selects a descending targeted strike, can use the sword after that strike on the same decision, and holds S briefly while maintaining aim. The controller reproduces those input roles and has no access to the server's accepted-hit decisions. Its threshold choices are approximate. It cannot claim fidelity to any individual human sequence.

On bank 63, 20 mirrored sampled fights per opponent, B-73907 won 7/20 against the old re-entry and 6/20 against the new one. V2A and V2B each won 16/20 against either. The new controller covers more of the live technique and has no demonstrated increase in difficulty against V2. Treat it as a distinct behavior case, and retain the independently tuned spacer/blocker as harder probes. Before claiming sprint-jump or interception was learned, include a holdout where the retreating opponent never voluntarily gives back the gap and use opportunities that a direct pursuit controller demonstrably can close.

For the staged continuation, retain both lineages, terminal objective, optimizer/curriculum state, 30 CPS schema and existing 96-fight PPO cohorts. The previous native parity and measured 1.65× end-to-end speedup justify using native width 96 for the 30M-per-lineage continuation. Add read-only evaluation of fixed 20/30-CPS, retreat and block-trading panels alongside existing retention and archived cross-play. Preserve the official promotion holdout. Review worst-cell performance and pursuit on those panels before an explicit curriculum revision, then consider up to one quarter of the current scripted share for distinct held-in re-entry, blocker and spacer profiles. Do not fold an opponent or CPS change into the matched continuation. No continuation or training was launched.

## Local reproduction and validation

The original archive, raw hash manifest, extracted suite, per-round and per-excursion rows, observed-state checks, and per-fight results are under out/v2-live-review. The B-73907 checkpoint is resolved with the existing frozen-reference configuration. From the native worktree:

    PY=../SwordBot/out/rl-venv/bin/python
    S=../SwordBot-rollout-mp/out/sustained-v2-20261229-152403
    A="$S/v2-164113-039002826.pt"
    B="$S/v2-168307-039999733.pt"
    R=out/v2-live-review
    "$PY" -B "$R/pvp_eval/run_eval.py" evaluate --tier quick --workers 8 --out "$R/independent-sampled" --agent legacy:ref:B-73907 --agent "v2:$A" --agent "v2:$B"
    "$PY" -B "$R/pvp_eval/run_eval.py" evaluate --tier quick --workers 8 --greedy --out "$R/independent-greedy" --agent legacy:ref:B-73907 --agent "v2:$A" --agent "v2:$B"
    "$PY" -B -m diagnostics.cps_comparison "$R/pvp_eval" "$R/cps-repeat.jsonl" "$A" "$B"

For the active session pass the three sorted Lunar files, the three sorted OneClient files and
the main server trace to the two analyzers. Their output references original sequence numbers:

    raw="$R/raw"
    "$PY" -B -m diagnostics.combat_analysis "$raw" --server "$raw/server-duel.PUMWZFvh.jsonl" $(printf -- '--lunar %s ' "$raw"/lunar-*) $(printf -- '--oneclient %s ' "$raw"/oneclient-1798605*) --mechanics "$R/live-mechanics.txt" > "$R/live-rounds.jsonl"
    "$PY" -B -m diagnostics.human_reentry "$raw" --analysis "$R/live-rounds.jsonl" --server "$raw/server-duel.PUMWZFvh.jsonl" $(printf -- '--lunar %s ' "$raw"/lunar-*) $(printf -- '--oneclient %s ' "$raw"/oneclient-1798605*) > "$R/live-excursions.jsonl"

Run the two reproduction lines in Bash, where unquoted substitutions expand into separate flags. The active raw paths under out contain no spaces relative to the worktree.

The full repository suite passed 260 tests. The updated managed server and both client JARs build against the installed vanilla/Forge versions. The disposable two-player 1.8.9 test verifies direct operation and a proxied fight, including per-role fixed/random delays, metadata, mid-session setting changes with both sockets open, kit setup, and live server attack accounting. Client chat summaries build successfully and still need a Lunar/OneClient session with the updated JARs. The reference physics, actor contracts and native ABI are unchanged.

## Per-opponent independent results

Cells report sampled W–L / greedy W–L. All cells have zero draws and zero timeouts.

| Opponent | B-73907 | V2A | V2B |
|---|---|---|---|
| bot:adaptive-strong | 10–10 / 15–5 | 14–6 / 13–7 | 13–7 / 12–8 |
| bot:blocker-strong | 10–10 / 12–8 | 8–12 / 12–8 | 8–12 / 13–7 |
| bot:comboer-strong | 12–8 / 13–7 | 16–4 / 18–2 | 14–6 / 15–5 |
| bot:evader-strong | 5–15 / 14–6 | 16–4 / 17–3 | 15–5 / 16–4 |
| bot:random-strong-1 | 7–13 / 15–5 | 11–9 / 15–5 | 13–7 / 14–6 |
| bot:random-strong-2 | 8–12 / 13–7 | 14–6 / 16–4 | 14–6 / 16–4 |
| bot:random-strong-3 | 7–13 / 13–7 | 11–9 / 16–4 | 14–6 / 14–6 |
| bot:random-strong-4 | 7–13 / 14–6 | 14–6 / 16–4 | 15–5 / 15–5 |
| bot:random-strong-5 | 10–10 / 16–4 | 15–5 / 16–4 | 14–6 / 14–6 |
| bot:random-strong-6 | 10–10 / 16–4 | 15–5 / 17–3 | 18–2 / 18–2 |
| bot:random-strong-7 | 4–16 / 9–11 | 11–9 / 14–6 | 13–7 / 14–6 |
| bot:random-strong-8 | 12–8 / 17–3 | 15–5 / 15–5 | 14–6 / 15–5 |
| bot:rusher-average | 14–6 / 16–4 | 14–6 / 15–5 | 16–4 / 15–5 |
| bot:rusher-novice | 20–0 / 19–1 | 16–4 / 18–2 | 17–3 / 19–1 |
| bot:rusher-strong | 9–11 / 12–8 | 14–6 / 16–4 | 12–8 / 10–10 |
| bot:spacer-strong | 5–15 / 7–13 | 13–7 / 15–5 | 15–5 / 15–5 |
| bot:trader-expert | 9–11 / 14–6 | 14–6 / 13–7 | 12–8 / 13–7 |
| bot:trader-strong | 12–8 / 11–9 | 13–7 / 13–7 | 14–6 / 14–6 |
| bot:tuned-expert | 6–14 / 10–10 | 9–11 / 11–9 | 8–12 / 10–10 |
| bot:tuned-strong | 7–13 / 7–13 | 10–10 / 8–12 | 6–14 / 11–9 |
| bot:unseen-expert-201 | 11–9 / 16–4 | 17–3 / 15–5 | 15–5 / 16–4 |
| bot:unseen-expert-202 | 5–15 / 10–10 | 15–5 / 16–4 | 17–3 / 15–5 |
| bot:unseen-strong-101 | 7–13 / 10–10 | 16–4 / 16–4 | 16–4 / 15–5 |
| bot:unseen-strong-102 | 7–13 / 11–9 | 14–6 / 16–4 | 13–7 / 16–4 |
| bot:unseen-strong-103 | 7–13 / 14–6 | 15–5 / 16–4 | 17–3 / 15–5 |
| bot:unseen-strong-104 | 6–14 / 10–10 | 10–10 / 16–4 | 15–5 / 14–6 |
| bot:unseen-strong-105 | 12–8 / 13–7 | 16–4 / 17–3 | 16–4 / 15–5 |
| bot:unseen-strong-106 | 9–11 / 14–6 | 16–4 / 17–3 | 14–6 / 15–5 |
| bot:unseen-strong-107 | 13–7 / 17–3 | 15–5 / 17–3 | 17–3 / 14–6 |
| bot:unseen-strong-108 | 9–11 / 13–7 | 14–6 / 17–3 | 13–7 / 16–4 |
| script:Fixed | 9–11 / 10–10 | 12–8 / 14–6 | 15–5 / 16–4 |
| script:HumanReentry | 6–14 / 11–9 | 17–3 / 17–3 | 17–3 / 16–4 |
| script:Max | 17–3 / 15–5 | 15–5 / 17–3 | 16–4 / 15–5 |
| script:P4 | 14–6 / 16–4 | 17–3 / 17–3 | 16–4 / 17–3 |
| script:TunedSpacer | 4–16 / 8–12 | 14–6 / 15–5 | 9–11 / 12–8 |

## Per-round live scorecard

All rounds below start eight blocks apart. H and B are human and bot. The asterisk marks a critical opening hit.

| Round | Policy | Human result | Seconds | HP H / B | First | Accepted H / B |
|---:|---|---|---:|---|---|---|
| 1 | v2a-greedy | loss | 9.4 | 0.0 / 9.4 | H | 6 / 13 |
| 2 | v2a-greedy | win | 21.9 | 4.8 / 0.0 | B | 9 / 15 |
| 3 | v2a-greedy | loss | 8.1 | 0.0 / 7.3 | B | 8 / 14 |
| 4 | v2a-greedy | win | 39.7 | 2.7 / 0.0 | B | 9 / 17 |
| 5 | v2a-greedy | win | 25.3 | 3.3 / 0.0 | B | 9 / 16 |
| 6 | v2a-greedy | win | 26.9 | 5.0 / 0.0 | H | 9 / 15 |
| 7 | v2a-greedy | loss | 8.6 | 0.0 / 2.3 | B | 12 / 13 |
| 8 | v2a-greedy | win | 21.4 | 3.0 / 0.0 | B | 10 / 17 |
| 9 | v2a-greedy | win | 18.8 | 1.2 / 0.0 | B | 10 / 17 |
| 10 | v2a-greedy | loss | 12.8 | 0.0 / 5.6 | B | 7 / 13 |
| 11 | v2a-greedy | loss | 8.6 | 0.0 / 8.1 | B | 10 / 13 |
| 12 | v2a-greedy | loss | 5.8 | 0.0 / 9.7 | B | 10 / 12 |
| 13 | v2a-greedy | win | 11.2 | 4.3 / 0.0 | B | 16 / 15 |
| 14 | v2a-greedy | loss | 7.0 | 0.0 / 10.7 | B | 5 / 13 |
| 15 | v2a-greedy | win | 15.0 | 2.3 / 0.0 | H | 11 / 12 |
| 16 | v2a-greedy | loss | 10.5 | 0.0 / 1.4 | B | 12 / 12 |
| 17 | v2a-greedy | loss | 10.2 | 0.0 / 2.1 | H | 12 / 12 |
| 18 | v2a-sampled | loss | 23.0 | 0.0 / 1.1 | H | 13 / 13 |
| 19 | v2a-sampled | win | 14.7 | 7.9 / 0.0 | B | 9 / 11 |
| 20 | v2a-sampled | loss | 9.8 | 0.0 / 3.1 | B | 9 / 13 |
| 21 | v2a-sampled | loss | 10.9 | 0.0 / 3.9 | H | 10 / 13 |
| 22 | v2a-sampled | win | 22.7 | 1.0 / 0.0 | B | 11 / 15 |
| 23 | v2a-sampled | win | 11.1 | 5.4 / 0.0 | B | 11 / 14 |
| 24 | v2a-sampled | win | 11.2 | 2.3 / 0.0 | H | 15 / 13 |
| 25 | v2a-sampled | loss | 14.8 | 0.0 / 0.1 | B | 16 / 18 |
| 26 | v2b-greedy | loss | 7.5 | 0.0 / 8.0 | H* | 6 / 11 |
| 27 | v2b-greedy | loss | 14.3 | 0.0 / 4.8 | H* | 10 / 14 |
| 28 | v2b-greedy | loss | 10.0 | 0.0 / 1.0 | H* | 12 / 15 |
| 29 | v2b-greedy | loss | 21.7 | 0.0 / 1.6 | H* | 9 / 15 |
| 30 | v2b-greedy | loss | 14.5 | 0.0 / 0.3 | H* | 12 / 23 |
| 31 | v2b-greedy | win | 26.8 | 3.8 / 0.0 | H* | 9 / 16 |
| 32 | v2b-greedy | loss | 7.6 | 0.0 / 6.6 | B | 8 / 13 |
| 33 | v2b-greedy | win | 11.5 | 8.7 / 0.0 | H* | 10 / 13 |
| 34 | v2b-greedy | loss | 7.5 | 0.0 / 7.0 | H | 10 / 13 |
| 35 | v2b-greedy | loss | 6.4 | 0.0 / 8.2 | H | 8 / 14 |
| 36 | v2b-sampled | loss | 7.3 | 0.0 / 7.9 | H* | 9 / 12 |
| 37 | v2b-sampled | win | 19.6 | 3.2 / 0.0 | H* | 10 / 17 |
| 38 | v2b-sampled | win | 12.9 | 4.8 / 0.0 | H* | 11 / 15 |
| 39 | v2b-sampled | win | 13.6 | 2.5 / 0.0 | H* | 12 / 14 |
