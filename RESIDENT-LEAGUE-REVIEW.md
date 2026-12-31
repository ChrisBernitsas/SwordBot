# Resident league evaluation and localhost follow-up

A223 and B223 are the recommended pair for managed localhost evaluation.
B219 remains an archived alternate. These are development selections.
The final promotion holdout stayed sealed. No further training was launched. All 287 repository tests passed.

## Run and learning curves

The run finished at iteration 1,221 with exactly **60,014,592 learner decisions
per lineage**, at server-tick counters 222,891,077 for A and 222,888,579 for B.
Elapsed time was 38m21s. Median collection-plus-PPO throughput was 62.4k
server ticks/s. The whole run, including evaluations and saving, averaged
52.7k server ticks/s. All 59 files in the run's archive were retained.

The working panel has eight games per cell. Scores give half credit to a
scored timeout. The peer changes during training, so the peer-inclusive
curves are useful for run monitoring. Compare fixed-rival scores for learning
and the fresh panel for checkpoint selection.

| Update | Added decisions per lineage | A working, all | B working, all | A fixed working | B fixed working |
|---:|---:|---:|---:|---:|---:|
| 0 | 0 | 54.9% | 54.0% | 55.6% | 54.9% |
| 192 | 9.44M | 61.5% | 59.1% | 62.2% | 61.8% |
| 384 | 18.87M | 66.8% | 66.4% | 68.9% | 69.8% |
| 576 | 28.31M | 68.2% | 66.8% | 71.0% | 69.8% |
| 768 | 37.75M | 68.0% | 66.4% | 71.4% | 68.8% |
| 960 | 47.19M | 69.0% | 67.4% | 70.5% | 72.0% |
| 1152 | 56.62M | 69.5% | 67.9% | 72.0% | 71.5% |
| 1221 | 60.01M | 71.0% | 64.3% | 72.4% | 68.8% |

A's working gain was steady after the early jump. B flattened after
about 19M decisions on fixed rivals and slipped on the small endpoint
working panel. The large fresh panel reverses that late ordering and
supports keeping B223. The working cap-6 scores including the changing peer
rose from 38.4% to 69.6% for A and 37.1% to 57.6% for B. At cap 12 the
endpoints moved from 60.3% to 71.0% and 57.6% to 67.9%. At cap 30 they
moved from 66.1% to 72.3% and 67.4% to 67.4%.

The evaluation folder contains the complete cap, opponent, inference-mode
and iteration learning curves in **working.csv**, complete fresh results in
**fresh.csv**, and the pursuit details in **pursuit.csv**.

## Fresh fixed opponents

The blind-to-training working review used 20,160 duels, 96 per cell with
48 independent scenario seeds and both seats. The same scenario bank crossed
distance, gear and independently jittered directional latency for all models.
Fixed modern rivals were A162 and B162 at 30 CPS. The other references were
Max, Fixed, HumanReentryLive, ReentryCycleEarly and Tuned Spacer. Inference
mode was held constant per comparison. The reference panel includes cases
where a reduced-cap A162 or B162 faces its own 30-CPS weights.

| Model | 6 CPS | 12 CPS | 30 CPS | Pooled W–L–T | Pooled half-credit |
|---|---:|---:|---:|---:|---:|
| A162 | 34.9% | 51.7% | 64.8% | 1954–1914–164 | 50.5% |
| A223 | 58.0% | 61.6% | 66.2% | 2463–1501–68 | 61.9% |
| B162 | 32.7% | 45.8% | 61.2% | 1755–2032–245 | 46.6% |
| B219 | 54.8% | 62.1% | 68.2% | 2472–1532–28 | 61.7% |
| B223 | 57.3% | 62.8% | 68.9% | 2524–1479–29 | 63.0% |

No draws occurred in these flat-ground settings. Resampling paired scenario
seeds gave these approximate 95% intervals for change in score:

- A223 versus A162 at 6, 12 and 30 CPS gained **23.0** [17.4, 28.5],
  **9.9** [6.2, 13.8] and **1.4** [−0.7, 3.6] percentage points.
- B223 versus B162 gained **24.6** [19.3, 29.8], **17.0** [12.6, 21.4] and
  **7.7** [5.4, 10.0] points.
- B223 versus B219 gained **2.5** [0.9, 4.2] points at 6 CPS. Differences at
  12 and 30 CPS were each under one point and their intervals included zero.

A223 scored 49.5% against A162 and 53.8% against B162 across caps and modes.
B223 scored 49.9% against A162 and 49.1% against B162. This compares
reduced-cap candidates with the frozen rivals' fixed 30-CPS budget. At
30 CPS on the full panel A223 scored 65.7% sampled and 66.7% greedy,
versus A162's 64.5% and 65.1%. B223 scored 67.9% sampled and 69.8% greedy,
versus B162's 58.5% and 63.9%.

### Behavior

At 6 CPS A223 produced **4.44 clicks/s**, down from A162's 5.38, while
damage per click rose **0.193 to 0.398 HP** and accepted hits per click
rose **9.1% to 18.6%**. B223 went from **5.78 to 5.13 clicks/s**, **0.139 to
0.396 HP/click** and **6.0% to 18.3%** accepted. Far clicks fell from
60.0% to 50.9% for A and 72.8% to 51.4% for B using a 3.6-block
client-center proxy. At 30 CPS A's HP/click was essentially unchanged
(0.098). B's rose from 0.077 to 0.107 while its actual cadence fell from
26.7 to 23.9. The 6-to-30 score gap fell from 29.9 to 8.3 points for A
and 28.5 to 11.6 points for B. Higher caps still help.

The fixed re-entry scores against HumanReentryLive, ReentryCycleEarly and
Tuned Spacer were **68.2/54.2/55.5 → 75.6/55.3/65.1%** for lineage A and
**64.5/44.8/49.7 → 76.2/66.8/72.4%** for B. Pooled critical fraction rose
35.7% to 41.6% for A and 29.6% to 48.7% for B. A's post-attack sprint
starts within 200 ms increased; B's decreased. B also received fewer
blocked incoming hits per duel while improving outcomes. Those rates
depend on exposure and do not establish deliberate resetting or blocking.

A separate 3,360-case pursuit panel tested walkers, turning runners, strafers,
slowdowns and continuously sprinting targets that never voluntarily re-enter.
Each style has 32 trials per checkpoint, cap and mode. Reach is a successful
client pick within 76 server ticks. Damage was scored separately.

| Model | Sprint target, sampled 6 CPS | Sprint target, greedy 6 CPS | Sprint target, sampled 30 CPS | Sprint target, greedy 30 CPS |
|---|---:|---:|---:|---:|
| A162 and B162, each | 0/32 | 0/32 | 0/32 | 0/32 |
| A223 | 6/32 | 0/32 | 18/32 | 0/32 |
| B219 | 24/32 | 26/32 | 28/32 | 18/32 |
| B223 | 28/32 | 30/32 | 32/32 | 24/32 |

The direct sprint-only control recovered reach in 0/32 continuous-sprint
cases. At 30 CPS sampled B223 reached and damaged all 160 targets across
styles, with median first pick at tick 27. Sampled B162 reached 126/160
and had a median of 33 ticks. Actual sprint takeoffs plus closure against
a non-reentering target support learned sprint-jump pursuit, particularly
for B223. A223 produced many sprint jumps but its greedy policy could
still miss a continuously sprinting opponent.

## Live follow-up

The latest session is archived byte-for-byte under
**out/resident-live-followup/raw**. Sources were the Lunar recording
1798676884524-288547676894240194.jsonl, OneClient recording
1798676884529-7076641015822065547.jsonl, and recordings/duel.C2Nz6TKR/server.jsonl. All three copies passed SHA-256
verification. The server ended cleanly with 263,300 rows. OneClient ended
cleanly with 101,801 rows, and Python replay exactly reproduced all 10,505
bot decisions with A223 and B223. The installed Java bundles matched those
exported weights. The older A162/B162 weights failed the exact replay.
Lunar has 89,811 contiguous valid rows and one torn final JSON row.
The prefix has a monotonic elapsed clock. The last Lunar round has no client
end marker. The server recorded that round as aborted when players became
unavailable and the analysis preserves it outside scored outcomes.

| Bot cap | Human wins | Human losses | Draws | Aborted | Actual bot clicks/s | Bot HP/click |
|---:|---:|---:|---:|---:|---:|---:|
| 6 | 7 | 10 | 1 | 0 | 4.77 | 0.459 |
| 10 | 10 | 8 | 1 | 0 | 9.27 | 0.294 |
| 12 | 1 | 0 | 0 | 1 | 11.58 | 0.211 |
| 20 | 5 | 25 | 3 | 0 | 18.60 | 0.149 |

All rounds used diamond armor with wooden swords. The human had 40 ms
added RTT and the bot used 40, 80 or 200 ms. The per-condition
**live-cells.csv** separates model aliases, modes, cap, start gap, both
directions of added delay and kit. The session used no 30-CPS condition.
In the identical B223-greedy, 40/40 RTT cell, the four cap-6 rounds were
human wins. The cap-20 cell had 16 human losses and one draw. The order
was uncontrolled and the four-round arm is small.

Across the 71 scored rounds, the bots requested 6,346 taps (12.18/s),
sent 2,369 attack packets, landed 589 accepted hits (97 overrides),
and dealt 1,345.6 HP. The human logged 1,657 physical click edges
(3.18/s), sent 844 attack packets, landed 435 accepted hits (42 overrides),
and dealt 1,130.4 HP. The bots accepted 9.3% of taps versus the human's
26.3%. Critical signatures were 282/589 bot and 259/435 human accepted
hits. A far-center proxy classified 3,430 bot taps, 54.0%, as over
3.6 blocks. It does not replace the pick result. No mask, click-budget
timestamp, or three-tap-ceiling violations were found in any live
decision. The bot had 71 accepted sprint-clears followed by a sprint start
within 150 ms, and 72 incoming hits were mitigated by block for a modeled
82.32 HP saved. Those measures establish mechanics, not that a W-tap,
block-hit or jump reset was intended.

The excursion detector found seven turn-and-run re-entries, five with
positive human damage margins, one negative and one even. Seven of eight
backpedal excursions reached contact again and five of those seven had a
positive human margin. Many geometric excursions had no sampled away input.
These live sequences preserve the human counterexample. The controlled
offline panel shows more resistance to scripted variants.

### Rejected attacks, received velocity and movement

The audit uses FIFO-matched outgoing attacks and server handlers, local
tick boundaries, and exact agreement of a received S12 vector with the
pre-movement snapshot. For the conservative motion fit it excludes
jump inputs, active block, a second velocity receipt in the tick, ambiguous
movement-send ordering and low-motion starts. It predicts the same tick
twice with the recorded input, yaw, observed travel sprint state and
known flat floor. Only one prediction multiplies horizontal premove velocity
by 0.6. It scores horizontal displacement and end motion jointly.

| Verified subset | Human | Bot |
|---|---:|---:|
| Own S12 receipts in complete client windows | 492 | 398 |
| Exact first tick-start motion matches S12 | 449 | 366 |
| Outgoing attack on that first applied tick | 130 | 236 |
| Matched rejected hits on that tick with a strong 0.6 fit | 20 | 86 |
| Median modeled reduction in that tick's travel | 0.352 blocks | 0.360 blocks |
| Median delay from receipt in verified reduction subset | 10.4 ms | 38.8 ms |

All 106 had target resistance above ten and no accepted damage from
the outgoing hit. The accepted-packet server replay matched 3,117 damage
calls and 891 velocity vectors with zero acceptance, resistance or
wire-presence differences. The local effect can occur even when the
server no longer sees the attacker sprinting. In human round 3, the
first travel after S12 fit the local slowdown to 0.00011 blocks versus
0.3532 without it, with target resistance 16 and the server attacker sprint
bit false. The raw S12 vector stays intact. The local attack scales already
applied horizontal motion before movement. A later S12 assignment can
overwrite that earlier slowdown. Vertical velocity has no 0.6 multiplier.

There were also 131 human and 210 bot outgoing attack sends inside 50 ms
**before** a receipt versus 130 and 239 after. A receive timestamp is
network observation, so the damping test uses the applied motion snapshot
to anchor the order. The bot's 236 first-applied-tick attacks versus
the human's 130 reflect useful opportunities. Cadence, distance and
target availability also determine those opportunities. The data does
not establish a deliberately timed response on each occurrence. Together
the low-CPS offline gains and dedicated pursuit tests demonstrate skill
beyond click rate. The live inefficiency and strong cadence dependence show
that frequent attacks still account for some strength.

## Launch A223 and B223 for managed localhost rounds

All three exports passed Java/Python V2 feature, logit and selected-action
parity at 4, 6, 8, 10, 12, 15, 20 and 30 CPS. Feature error was zero.
The launch instructions rebuild and install the selected pair locally.
Close both games and stop the previous test server before running them.

```zsh
cd "$HOME/Desktop/Bedwars AI/SwordBot-native-tracker"
PY=../SwordBot/out/rl-venv/bin/python
MODELS=out/resident-league-review-models
printf 'Lunar account: '; read -r HUMAN
printf 'OneClient account: '; read -r BOT
"$PY" -B -m diagnostics.fixed_duel --sustained "$MODELS/A223.pt" "$MODELS/B223.pt" \
  --server-only --rounds "$HUMAN" "$BOT"
```

Start the existing proxy in a second terminal from the same worktree.

```zsh
../SwordBot/out/rl-venv/bin/python -B -m diagnostics.round_latency --human 20 20 --bot 20 20
```

Open Minecraft manually. Join Lunar at 127.0.0.1:25566 and OneClient at
127.0.0.1:25567. In Lunar enable toggle sprint. Select commands between
rounds. Zero in the last argument disables the round limit.

```text
/round status
/round kit human iron-wood
/round kit bot iron-wood
/round latency human fixed 20 20
/round latency bot fixed 20 20
/round cps 6
/round start 8 v2a-greedy 120
/round start 8 v2b-greedy 120
/round cps 12
/round start 12 v2b-sampled 120
/round cps 30
/round latency bot random 20 100 0.35
/round start 12 v2a-sampled 0
/round stop
```

Use diamond-wood for a direct kit match to this live session. B219 can
be loaded in the v2b slot by substituting B219.pt at launch. When done,
stop the managed session and wait for the recordings to close before
quitting either client. Keep server and both client paths.

### First live terrain trial

Use a separate disposable world. With both clients closed, run
`python3 -B -m diagnostics.click_burst deploy`, then
`bash server.sh --duel-trace --isolated-world`. Join both clients
directly on localhost:25565. In Spectator, teleport both near
`-442.5 6 -623.5` to load the area. Run
`python3 -B -m diagnostics.terrain_lab commands` and paste the output
into the server console. Save the replay geometry using
`python3 -B -m diagnostics.terrain_lab layout > out/terrain-bridge.json`.

Put both players in Survival. Teleport the mover to
`-442.50 4 -616.50 -90 0` and park the observer at
`-442.50 4 -623.50 0 0`. Start both recordings with J. On the mover,
hold sneak and W for two seconds and release. Reset to the same pose,
hold W without sneak for one second, and let the fall play out. Stop
both recorders with J before quitting, then stop the server normally.
This isolates the sneak edge and the first airborne and void-threshold
transitions. Leave melee and knockback for the next labeled trial.

## Reproduce

```sh
PY=../SwordBot/out/rl-venv/bin/python
RUN=out/resident-league-next
"$PY" -B -m learning.resident_league_review out/resident-league-review-models/models.json out/resident-league-fresh-repeat --workers 8
"$PY" -B -m learning.resident_league_metrics "$RUN" out/resident-league-fresh-repeat
LIVE=out/resident-live-followup
"$PY" -B -m diagnostics.combat_analysis "$LIVE/raw" --allow-incomplete-clients --mechanics "$LIVE/observed-mechanics.txt" > "$LIVE/rounds.jsonl"
"$PY" -B -m diagnostics.live_sprint_motion "$LIVE" > "$LIVE/sprint-motion.jsonl"
"$PY" -B -m diagnostics.human_reentry "$LIVE/raw" --analysis "$LIVE/rounds.jsonl" --scorecard --allow-incomplete-clients > "$LIVE/excursions.csv"
"$PY" -B -m diagnostics.resident_live_metrics "$LIVE"
```
