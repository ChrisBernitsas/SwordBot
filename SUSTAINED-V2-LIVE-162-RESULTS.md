# A162 and B162 live combat and cadence review

## Live rounds

The three synchronized Dec 30 traces contain 116 started eight-block rounds. The human won
28, lost 81, and drew 4 by mutual death. Three rounds were aborted, two before any bot
decision. No round hit an administrative timeout. All scored rounds used the iron/wood kit
on both sides (11 armor points, wooden sword, permanent leather and Aqua Affinity I).
The human had 15 off-kit client samples and the bot had zero. The authoritative samples
contained 16 off-kit player ticks overall. These small deviations remain in the analysis.

The table reports the actual proxy settings applied to each round as added RTT. Every
listed direction was symmetric within a player, e.g. 40 means 20 ms outgoing and 20 ms
incoming. It excludes ordinary client and server scheduling delay. Both clients stayed
on the proxy even in the zero-delay cell. Outcomes are from the human perspective.

| Checkpoint and mode | Human / bot added RTT (ms) | Wins | Losses | Draws | Aborted |
|---|---:|---:|---:|---:|---:|
| A162 greedy | 40 / 40 | 1 | 10 | 0 | 0 |
| A162 greedy | 40 / 80 | 1 | 9 | 0 | 1 |
| A162 greedy | 40 / 100 | 3 | 3 | 0 | 0 |
| A162 sampled | 40 / 100 | 2 | 4 | 0 | 0 |
| A162 sampled | 200 / 40 | 0 | 5 | 0 | 0 |
| A162 sampled | 200 / 100 | 0 | 1 | 0 | 0 |
| B162 greedy | 0 / 0 | 4 | 6 | 0 | 1 |
| B162 greedy | 40 / 40 | 3 | 11 | 1 | 0 |
| B162 greedy | 40 / 80 | 6 | 17 | 2 | 1 |
| B162 greedy | 40 / 200 | 4 | 2 | 1 | 0 |
| B162 greedy | 40 / 400 | 2 | 0 | 0 | 0 |
| B162 greedy | 80 / 40 | 0 | 6 | 0 | 0 |
| B162 greedy | 160 / 40 | 0 | 1 | 0 | 0 |
| B162 greedy | 200 / 40 | 2 | 6 | 0 | 0 |

There were no B162 sampled rounds. A162 greedy went 22–5, A162 sampled 10–2, and B162
greedy 49–21 with four draws from the bot perspective. Relative latency plausibly matters.
For example, B162 won 17 of 25 at 40/80 ms human/bot and 2 of 7 at 40/200 ms. Match order,
human adaptation and small cells prevent a causal estimate.

The original recordings were left in place. Three matched captures and two preflight
server traces were copied byte for byte into `out/v2-live-162/raw`, with SHA-256 checksums.
Both clients and the server have clean end markers. The analyzers checked sequence and
monotonic timing, round markers and client identities. The 116 per-round attack and
displacement records are in `rounds.jsonl`, with analogues for all excursions in
`excursions.jsonl` and the aggregated latency/kit cells in `live-cells.csv`.

## Combat timing and repeated behavior

| Across 113 scored rounds, 669.3 s | Human | Bot |
|---|---:|---:|
| Physical attack edges / policy-requested presses | 2,147 | 16,037 |
| Edges or presses per fight second | 3.21 | 23.96 |
| Swing sends | 2,140 | 13,197 |
| Target attack sends | 1,302 | 5,758 |
| Server attack handlers | 1,266 | 5,632 |
| Fresh accepted hits | 510 | 706 |
| Stronger accepted overrides | 90 | 174 |
| Rejected by damage handler | 661 | 4,707 |
| No matching damage call | 5 | 45 |
| Accepted hits per physical edge / requested press | 28.0% | 5.5% |
| Health removed | 1,822.6 | 2,141.0 |
| HP removed per edge / press | 0.849 | 0.134 |
| Accepted critical signatures | 409 | 327 |
| First accepted hit of round | 24 | 89 |
| Same-side accepted follow-ups within two server ticks | 19 | 100 |
| Same-side accepted follow-ups in the same server tick | 0 | 6 |
| Combos of at least two accepted hits, 15-tick gap rule | 88 | 190 |

The bot pressed about 7.5 times as often, landed 1.47 times as many hits, and removed
1.17 times as much health. All six same-tick bot doubles came from greedy B162 and paired
a fresh noncritical with a stronger critical override. Vanilla hurt resistance remained in
effect. Across recorded inputs the reference reproduced all 6,925 damage decisions and all
1,225 self S12 vectors exactly in wire units. Maximum health discrepancy was 0.000000763 HP.
This is a same-input mechanics replay. It makes no claim about predicting live play from
an initial state alone.

- **Sprint and W-tap.** Attacks cleared sprint 417 human and 365 bot times. A later server
  sprint-start report followed within 150 ms in 78 and 35 cases. Separately, client samples
  found 222 and 20 brief W-release/return candidates near attack sends. These counts do
  not tie the key release to the sprint restart. Evidence supports repeated sprint-hit
  mechanics, with limited evidence for deliberate bot W-taps.
- **Jump and pursuit.** The human logged 494 input-associated launches, including 234
  sprint launches while facing the rival at five or more blocks. The bot logged zero of
  either. All 33 bot jump actions were issued while the bot observed itself airborne.
  Client samples found 64 human jump launches within 150 ms of a received own S12 and
  zero bot launches. These are receipt-to-sample candidates, and the capture does not
  establish the jump's knockback effect. Conversely the bot held forward in 4,210 of
  4,217 far samples and faced within 45° in all 4,217. It pursued on foot and often cut
  off the re-entry, with no demonstrated sprint-jump pursuit behavior.
- **Blocking and sequencing.** Accepted human attacks met 95 bot damage-saving blocks.
  Accepted bot attacks met 145 human damage-saving blocks. The existing pre-clamp model
  attributed 137.9 and 165.2 HP of mitigation to those blocks. There were 152 human
  and 218 bot accepted attacks followed by server-confirmed block use within 100 ms,
  roughly one-quarter of each side's accepted attacks. These are clear attack/use
  sequences. They do not establish that the actor chose block in anticipation of a
  particular return hit. The bot actively blocked on 432 sampled ticks and only 3 of
  those were far.
- **Aim, spacing and movement.** 8,739 of 16,037 bot presses (54.5%) came from a visible
  horizontal gap of at least 3.6 blocks. At five or more blocks, 665 bot samples had
  pitch at or above 15° upward, and 645 corresponding decisions had over 10° of
  downward correction available. The bot strafed on 241/13,389 sampled ticks and
  backpedaled in 7 visible samples. It requested sneak 13 times (12 sampled A162 and
  one greedy A162). The human strafed on 2,629/13,385 ticks and backpedaled in 997
  visible samples. Bot lateral input varied substantially by mode: approximately 10%
  of sampled A162 client ticks versus 0.7% greedy A162 and 1.1% greedy B162. Mean
  spacing across rounds was 4.33 blocks, down from 4.98 in the earlier session, with
  14.7% of authoritative frames under two blocks versus 6.1% earlier.
- **Knockback.** Median victim wire H/Y was 0.897/0.461 blocks/tick after human hits
  and 0.602/0.361 after bot hits. Median displacement away from the attacker five
  server ticks later was 0.314 blocks for the bot and 1.139 for the human on 449
  and 526 living, non-interrupted samples. Different incoming directions, later inputs,
  contacts and air state prevent attributing the displacement difference to jump resets.

The bot's 13,394 logged Java decisions (including the aborted material) all matched the
two A162/B162 checkpoints in Python, including sampled uniforms. No decision exceeded
its recorded remaining budget or the three-press limit. Combining decisions by client
tick also gives a maximum of three. The old recorder stamped these rows after inference.
Using those stamps as decision time gives 903 different budget reconstructions and an
apparent maximum of 32 presses in a second around window boundaries. The exact budget
sample clock was not recorded and these are not certified cap violations. New client
records include `decision_elapsed_ns` for the same monotonic clock used by enforcement.

## Human re-entry and the 40M comparison

After a contact at or below 3.4 blocks, the wider excursion detector requires sustained
turn-away W input and peak gap of at least five blocks. All 48 such scored windows
returned to the contact band. The human hit first in 7 and all 7 were criticals. The bot
hit first in 41. The human still led on net health removed in 35 windows, tied in 5,
and trailed in 8, scoring +0.85 HP per window overall. The human delivered a critical
in 34 of 35 net-positive windows, versus 1 of 8 net-negative and none of 5 even windows.
At least one actual block sample followed the contact crossing in 43 windows. At least
one backpedal sample followed in 21, including 18 positive and 3 negative windows.
The scoring phase ends at the next exit or 500 ms after crossing back into contact.
Positive damage sequencing can happen even if the bot wins the first-hit race.

| Localized result | Windows | Peak gap median | Human launch gap median | Launch to first accepted hit median | Human net HP mean |
|---|---:|---:|---:|---:|---:|
| Human struck first | 7 | 10.77 | 7.42 | 550 ms | +2.06 |
| Bot struck first | 41 | 7.84 | 6.52 (40 launches) | 403 ms (40 launches) | +0.64 |

The first-hit gap is a correlation. Larger exits may make space for the descending
phase, but the approach, latency and contact geometry vary. In round 31 episode 1
(40/80 ms), the human turned back after reaching 11.00 blocks, launched at 7.31 blocks,
landed a critical first 550 ms after the sampled launch, then blocked and backpedaled,
leading by 2.52 HP. In round 83 episode 2 (40/40 ms), the launch came with only a 5.93-block
gap, the bot hit first after 356 ms, and a later block/backpedal did not recover the
2.80 HP deficit. A wider exit alone was insufficient: round 7 episode 2 peaked at 11.64,
but the bot hit first and led by 2.80. Round 105 episode 1 is the reverse case: bot first,
then a human critical and block, leaving the human +2.52. At 40/40 ms the human hit
first in just 1 of 16 wide windows but averaged +0.90 HP per window. Only 9 of the
48 windows were zero-delay, so the data do not isolate the cost of latency on the technique.

The earlier full-diamond session had 18 human wins and 21 losses over 39 active rounds.
The newer iron/wood session had 28 wins, 81 losses and four draws. Typical rounds were
about five to six seconds versus 11–13 previously. Under the closest live comparison,
the eight-block nominal 40/40 ms greedy cells, A's bot score went from 7/11 to 10/11,
and B's went from 8/10 to 11/15 with one draw. Kit and human play still differ.
The old A live checkpoint was near 39M. The offline A40 control is at 40M.

A fresh matched six-opponent 30 CPS bank holds scenario seeds, clock phases, equipment,
latency, opponent and seats fixed across checkpoints, with 96 duels per cell.

| Model | Greedy W/L/T | Sampled W/L/T |
|---|---:|---:|
| A40 | 67 / 29 / 0 | 58 / 37 / 1 |
| A162 | 74 / 21 / 1 | 69 / 27 / 0 |
| B40 | 69 / 27 / 0 | 63 / 33 / 0 |
| B162 | 67 / 29 / 0 | 60 / 34 / 2 |

A gained in this panel and roughly doubled the frequency of accepted follow-ups within
two ticks. For A, critical shares rose from about 29% to 44% greedy and 42% sampled.
B's greedy and sampled results stayed close to its 40M reference in this panel. The
earlier, much broader overnight report showed stronger sampled B generalization and
archive performance. The difference is panel sensitivity, and the small matched bank
does not reverse the prior larger comparison.

The newer live sequences were also forked at one anchor, using the actual iron/wood kit,
the proxy's recorded directional delay, and recorded human inputs played open-loop.
The bot made its own decisions after the anchor. Across 22 A-greedy windows, mean human
margin was +0.18 HP against the earlier A and +0.28 against A162 (real +0.31). Across
26 B-greedy windows it was −1.21 against B40 and −0.43 against B162 (real +0.79).
B162 struck first more often in these forks but gave back more damage. The short fork
does not carry the original in-flight packets or actor history, and does not reproduce
the human response to a changed bot. It supports continued vulnerability. The combined
evidence supports better close-range effectiveness and sampled generalization overall.
It does not pin the live win-rate change to training alone or establish acquisition of
advanced resets and sprint-jump pursuit.

## Matched cadence sweep

A162 and B162, sampled and greedy, each fought six opponents across eight fresh crossed
scenes and both seats per opponent. Max, Fixed, TunedSpacer, HumanReentryLive, FourRule,
and the independently supplied tuned-strong bot span different cadence and movement
styles. The comparison holds all input conditions and opponent cadence fixed when changing
the subject's cap. Each complete cap row has 384 fights. A win earns one and a draw or
administrative timeout earns half a point for this evaluation. No fights drew in this panel.

| Cap | W / L / T | Score | A greedy / sampled wins | B greedy / sampled wins | Presses per decision-second | HP / press | Hit / press | Accepted interval (ticks) | Lateral / sneak / use decisions |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 4 | 55 / 284 / 45 | 20.2% | 18 / 12 | 15 / 10 | 3.77 | .169 | .091 | 38.3 | 32.0 / 10.1 / 21.3% |
| 6 | 80 / 270 / 34 | 25.3% | 27 / 20 | 20 / 13 | 5.67 | .141 | .080 | 30.7 | 28.7 / 8.6 / 18.7% |
| 8 | 111 / 247 / 26 | 32.3% | 37 / 28 | 25 / 21 | 7.56 | .125 | .075 | 26.5 | 26.8 / 7.5 / 17.4% |
| 10 | 144 / 214 / 26 | 40.9% | 45 / 35 | 36 / 28 | 9.43 | .116 | .070 | 23.4 | 24.2 / 6.5 / 15.7% |
| 12 | 173 / 194 / 17 | 47.3% | 54 / 38 | 43 / 38 | 11.31 | .115 | .070 | 20.7 | 21.4 / 5.3 / 13.8% |
| 15 | 200 / 176 / 8 | 53.1% | 55 / 48 | 58 / 39 | 14.04 | .105 | .064 | 19.0 | 18.9 / 4.5 / 12.2% |
| 20 | 232 / 147 / 5 | 61.1% | 60 / 60 | 61 / 51 | 18.46 | .098 | .059 | 16.9 | 13.4 / 2.8 / 8.4% |
| 30 | 270 / 111 / 3 | 70.7% | 74 / 69 | 67 / 60 | 25.12 | .086 | .051 | 14.9 | 8.0 / 1.4 / 5.6% |

There are 96 fights per checkpoint/mode/cap cell. The shorter interval at 30 CPS
comes with more rapid accepted pairs (8.5% within two ticks, versus 2.1% at 4 CPS).
Four-CPS policies moved forward on 80.2% of decisions and reduced incoming damage
with active block on roughly 32.5% of accepted incoming contacts, versus 97.2% and
17.3% at 30 CPS. They used fewer clicks, but spent 67.2% of those clicks from the far
band (strictly over 3.6 blocks), versus 53.1% at 30. Greater efficiency per press at
lower caps coexisted with poor attack opportunity selection.

At 6 / 12 / 30 CPS respectively, equal-armor scores were 20.6 / 49.7 / 77.3%, while
severe armor deficit scored 0.7 / 1.4 / 20.8%. The corresponding scores on seven-to-ten
block approaches were 14.6 / 37.5 / 71.9%, on close starts 29.2 / 49.3 / 68.1%, and
when the subject had at least 40 ms more RTT than the rival 15.8 / 42.9 / 63.3%.
Max scored 18.8 / 53.1 / 78.1% from the subject's perspective, the old HumanReentryLive
60.2 / 73.4 / 90.6%, and independently tuned-strong 9.4 / 27.3 / 53.1%. Detailed
opponent, mode, armor, distance and RTT cells are in the local cadence scorecards.

### Budget familiarity and transfer control

On 192 matched fights per setting against Max, Fixed and HumanReentryLive, the
normal 6-CPS actor went 57–124 with 11 timeouts (32.6% score). Replacing only the
displayed limit feature with its trained value of 30, while retaining the real 6-CPS
mask, remaining balance and refill, raised this to 70–118 with 4 timeouts (37.5%).
Lateral actions fell from 26.1% to 7.7% and forward rose from 85.2% to 97.7%. Unfamiliar
budget inputs affected movement and defense as well as attack availability.

An independent one-step observation-only pick filter withheld obviously wasted
requests while leaving the trained movement and aim outputs intact. At 6 CPS it went
68–113 with 11 timeouts (38.3%) and improved HP per press from .189 to .408. The
same filter at 30 CPS went 144–48 against the unchanged actor's 152–40. Efficiency
improved, but the wins gained at low CPS did not transfer to the high-cap probe.
This is a transferable-rule test, not learned-skill transfer. No model was trained
at a lower cap in this study. The caps remove real press opportunities, and unfamiliar
observations and wasteful scheduling compound that effect. Neither intervention removes
the large observed competitive gap between 6 and 30 CPS.

## Timed re-entry specialist

`HumanReentryTimed` is a separate observation-only opponent. After a short retreat and
turn it estimates visible closing speed and varies launch distance within 4.4–8.0
blocks. It looks for a pick on descent, taps attack before sword use, and backpedals
briefly while trying to hold spacing. It has no true RTT, future positions, server
hurt resistance or damage acceptance. Its thresholds are derived from broad recorded
launch distances and the available approach timing, and are neither a fitted human
imitation nor a modification to the learned policies.

| Subject / opponent added RTT (ms) | Old specialist W–L | Timed specialist W–L | Old / timed first accepted hits per re-entry windows |
|---|---:|---:|---:|
| 0 / 0 | 8–40 | 13–35 | 9/234 / 17/191 |
| 40 / 40 | 8–40 | 11–37 | 21/228 / 38/215 |
| 80 / 40 | 10–38 | 12–36 | 20/240 / 72/227 |
| 40 / 120 | 8–40 | 9–39 | 3/211 / 9/217 |

384 paired fights used six new mirrored scenarios per model/mode/link/rival cell.
There were no draws or timeouts. RTT was fixed for each role with seeded directional
splits. The challenger won 45/192 versus 34/192 for the old one. Its first-hit
share on wide re-entries increased, especially with a latency advantage, but it
still won far fewer than half its fights and did not reproduce the human margin.
Keep both as distinct diagnostic opponents. This variant was not added to training.

## Next controlled training stage

1. Keep A162, B162, B-73907, V3/V4 and the frozen specialists immutable. Compare three
   arms, with matched initial weights, two independent seeds, identical opponent draws,
   PPO settings, terminal-only rewards and per-arm interaction budgets. Use fixed 30;
   per-duel randomized CPS over 4/6/8/10/12/15/20/30 with more mass on 8–20; and a
   low-to-high schedule that begins around 6–12 and adds 15–30 while retaining low-cap
   rehearsal. Keep the counterpart budget draw independent of equipment and distance
   and fixed across arms initially so strength improvements can be attributed to the
   subject schedule. Once the schedule is selected, randomize both roles independently
   in the full league. Keep both the true remaining balance and the legal mask causal.
2. At initialization and fixed milestones, test each checkpoint at all caps and both
   inference modes against the same opponent budgets and held-out scenes. Require gains
   at 6/12 without materially losing sampled 20/30 performance or reciprocal archived
   matchups. Check a low-trained checkpoint directly at 30 before the curriculum raises
   its cap. Hit/press, damage/press, accepted-hit intervals, stopping while budget is
   empty, pursuit and blocks are diagnostics. Preserve independent attack selection,
   sneak, block, sprint, jump, full aim and the maximum of three presses per client
   tick. Avoid formal reward bonuses for named techniques or for click economy itself.
3. An initial stage of 5M ticks per seed per arm uses 30M combined ticks. At the measured
   overnight aggregate 8.35k server ticks/s that is about an hour of training before
   extra evaluation cost. Use a separately authorized time cap and check whether
   improvement continues per million ticks and per wall-hour before expanding the run.
   Preserve a permanent reference floor in a predominantly self-play/history league,
   rotate diverse archived snapshots and allow specialist exploiters and stronger
   scripts to probe specific weaknesses. Keep a path for genuinely fresh lineages.
4. Native collection currently has one CPS spec per wave. Add per-role budget handling
   with Python differential parity before mixed-cap PPO, or use fixed-cap native
   cohorts as a transitional benchmark. Persistent native arenas, automatic resets,
   contiguous fixed-length fragments, and larger batches grouped by acting opponent
   draw on the array/reset pattern documented in the research registry. Keep in-flight
   packets, history, and seeded per-arena time across cuts. Bootstrap administrative or
   fragment truncation separately from terminal loss, and confirm policy likelihood and
   optimizer parity before widening PPO. Stage platform, bridge, void, then block
   placement work after reference and localhost validation. The final promotion holdout
   stays sealed.

## Reproduction and validation

From the native worktree with the local Python environment and checkpoint paths:

```zsh
PY=../SwordBot/out/rl-venv/bin/python
R=out/v2-live-162
RUN=out/sustained-v2-native-overnight-20261230-b
OLD=../SwordBot-rollout-mp/out/sustained-v2-20261229-152403
SUITE=out/v2-live-review/pvp_eval
shasum -a 256 -c "$R/raw/sha256.txt"
"$PY" -B -m diagnostics.combat_analysis "$R/raw" --mechanics "$R/mechanics.txt" > "$R/rounds.jsonl"
"$PY" -B -m diagnostics.human_reentry "$R/raw" --analysis "$R/rounds.jsonl" > "$R/excursions.jsonl"
"$PY" -B -m diagnostics.live_session_review "$R" > "$R/summary.json"
"$PY" -B -m learning.live_cps_audit "$RUN" "$OLD" "$SUITE" "$R/cadence-repeat.jsonl"
"$PY" -B -m learning.live_cps_audit "$RUN" "$OLD" "$SUITE" "$R/reentry-repeat.jsonl" --panel reentry --scenes 6
"$PY" -B -m learning.sustained_reentry_forks "$R/excursions.jsonl" out/v2-overnight-evaluation/models.json \
  "$OLD/v2-164113-039002826.pt" "$R/forks-repeat.jsonl" --managed-server "$R/raw/server.jsonl"
```

The Java bot class and Python matched the attack masks, observation values and
all 5,170 sampled/greedy choices from A162 and B162 at the eight caps. Maximum logit
difference was 2.44e-6. The vanilla 1.8.9 proxy fixture confirmed that chat reports a
block that saved HP and a sprint clear/restart that led to another accepted sprint hit.
Client JARs build. The new exact decision clock and lower caps were not used
in a new two-client managed fight in this iteration. Models and the promotion holdout
were left untouched. No training was launched.
