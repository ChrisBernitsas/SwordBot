# V2 live client regression audit

At 30 CPS the previous and updated deployed Java actors produce byte-identical
features, masked logits and actions when given the same observations, clock and
random draws. Today's live fights did get harder for B162 in the matched greedy
cells. In the asymmetric latency cell, the median bot C02 send-to-handler time
increased from 45 to 79 ms despite identical configured one-way delays. The
capture supports a change in when attacks reached the server tick, with no
confirmed click-budget or dispatch regression.

## Live conditions and results

The three December 30 follow-up traces are preserved in
`out/v2-live-regression/raw/` with a SHA-256 manifest. They came from
`recordings/duel.WMLHngKd/server.jsonl`, Lunar recording
`1798647742164-11051497652880003978.jsonl`, and OneClient recording
`1798647742184-8012540008707087347.jsonl`. The synchronized recordings passed
sequence, monotonic clock, stop-marker and round identity checks. Both clients
used the assigned loopback proxies, Lunar on 25566 and OneClient on 25567.

All 12 rounds started at eight blocks with the `iron-wood` kit on both sides
(11 armor points, wooden sword, permanent leather with Aqua Affinity I on the
helmet). Every new client and server kit sample matched. All rounds used
**B162**, `v2-168307-162254994.pt`. The installed OneClient JAR matched the
new built JAR by SHA-256. Its A162 and B162 weight blobs matched the pre-deployment
backup and the exact B162 checkpoint reproduced all 1,434 new decisions in
Python. Archived A162/B162 actors reproduced all 13,394 earlier decisions.
Recorded sampled draws and their absence on greedy decisions verified the modes.

| Rounds | Mode | Rolling cap | Added RTT human / bot | Bot W–L–D | Requested presses/s | Swings/s | C02/s | Accepted |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 1–2 | Sampled | 6 | 40 / 80 ms | 0–2–0 | 5.99 | 3.94 | 1.00 | 8 |
| 3–5 | Sampled | 30 | 40 / 80 ms | 1–2–0 | 27.12 | 20.49 | 9.84 | 20 |
| 6 | Sampled | 10 | 40 / 80 ms | 0–1–0 | 9.83 | 6.55 | 2.62 | 4 |
| 7–9 | Greedy | 30 | 40 / 80 ms | 2–1–0 | 25.88 | 20.62 | 9.89 | 22 |
| 10–12 | Greedy | 30 | 40 / 40 ms | 1–2–0 | 25.83 | 20.41 | 9.01 | 21 |

The latency pair is the proxy-confirmed transport configuration, split evenly
outbound and inbound. It excludes server tick queueing and client application.
Rates use the client round window counts divided by authoritative round
duration. Some packets sent before the client received the result reached
the server after the combat window. The accepted column counts damage handlers
during that window. There were no draws or truncated rounds.

For the matched historical comparisons below, any round with a detected kit
mismatch was excluded from the strict cell. The previous session had no B162
sampled rounds, so those rows cannot be used for a historical win-rate comparison.

| B162 greedy, cap 30 | Old bot W–L–D | New bot W–L–D | Old → new requested presses/s |
|---|---:|---:|---:|
| Human 40 ms, bot 80 ms | 16–6–2 | 2–1–0 | 25.21 → 25.88 |
| Human 40 ms, bot 40 ms | 11–3–1 | 1–2–0 | 26.54 → 25.83 |

The change is real as a session result, but the samples are small and not paired
by human input or clock phase. The human pressed attack faster in both new greedy
cells. At 40/40 both builds landed the first accepted hit in every compared round.
At 40/80 B162 landed first in 20/24 earlier and 2/3 new rounds.

## Actor, clock and dispatch

The old OneClient deployment backup is
`out/recorder-lab-backups/oneclient/bot-and-recorder-2ca9d813b8f8230b.jar`.
It predates the configurable `RollingClicks` class. Its V2 actor still enforced
30 presses per rolling second and up to three per tick through its own deque.
The updated implementation uses the same one-second boundary and masks only
attack counts above the remaining budget. The movement, rotation and use heads
remain unmasked by CPS, while their logits can respond to the new budget inputs.

The deployed Java comparison used identical bundled weights, current
observations, re-encoded history, timestamps and recorded sampling draws.
It compared the full binary output, including encoded observations and logits.
At 30 CPS the JARs agreed on 14,284 decisions across both sessions. The new
890 observations used the recorded pre-inference clock and reproduced the live
choices exactly. The legacy 13,394 observations used the post-inference
recorder clock as a common approximation. This still yielded exact **build
versus build** agreement, but 810 re-encoded choices differed from the original
live choices due to unavailable exact timestamps and ensuing history changes.
The exact-feature Python replay verified all of the original choices separately.

In the new code `decision_elapsed_ns` records a decision timestamp that was
already used for observation, mask and budget spend. It does not change the
clock used by any of those operations. Using it, every one of the new 1,434
remaining-budget and refill features matched an independent reconstruction.
The rolling peaks were 6, 10 and 30 in their respective rounds, with a maximum
of three presses in any tick. The old apparent peak of 32 derives from
post-inference event timestamps and does not demonstrate overspending.
The new median decision-to-event timestamp gap was about 0.11–0.15 ms across
cells and includes inference, history and recording.

The V2 dispatch path in both builds applies controls and queues attack through
`KeyBinding.onTick`; there is no additional dispatch gate at 30 CPS. In both
captures, tick-local swing and attack counts never exceeded the queued policy
presses. The counts need not be equal: a swing can miss, and active use or
miss-counter processing can consume queued presses without an attack packet.
Same-input analysis matched all 600 server damage decisions and all 124 velocity
vectors in the new session.

## Matched-delay timing discrepancy

Pairing C02 sends and server handler starts in FIFO order, including late
packets past the round end, yields the following results. This timing view
includes all kit-labeled rounds in the matched B162 greedy cells, since it is
a transport diagnostic. It does not measure RTT.

| Added RTT human / bot | Earlier C02 n, median, p95 | New C02 n, median, p95 |
|---|---|---|
| 40 / 80 ms | 1,261, 45 ms, 93 ms | 141, 79 ms, 92 ms |
| 40 / 40 ms | 1,003, 43 ms, 72 ms | 128, 40 ms, 71 ms |

At 40/80 the earlier client decision spacing was usually 50 ms; the new greedy
rounds often had 66–67 ms gaps with shorter and catch-up gaps. The 40/40 cell
already showed that cadence in both sessions. A simple phase check projects
each send plus nominal one-way delay onto the next recorded server tick.
At 40/80 the median predicted wait after nominal transport rose from 4 to
31 ms. The median residual between predicted tick and actual handler is 0 ms
in both sessions, although some packets waited another tick. This establishes
a meaningful difference in the effective attack timing at the same settings.
It cannot isolate the cause of the client cadence change or prove that timing
caused the win-rate change. For a live code A/B, alternate builds over the same
foreground/FPS conditions and both RTT cells, and compare C02 handler phase as
well as outcomes.

## Why 6 CPS looks different

At 6 CPS the remaining budget was zero on 72% of decisions. At matched 40/80
added RTT with sampled B162, lateral choices occurred on 42% of decisions
versus 6% at 30, sneak on 16% versus 0%, and use on 31% versus 3%.
The lower cap was enforced and the behavior was decoded from the original
weights. A frozen-observation probe replaced only the visible cap value
with 30, leaving the real six-CPS remaining budget, mask, history and random
draws in place. It reduced lateral choices from 177 to 118, jump from 120 to
67, sneak from 69 to 31, and use from 132 to 79 of 421 decisions; sprint
increased from 262 to 342. This isolates a direct policy response to an
unfamiliar cap value. Budget exhaustion, history and the sampled policy
account for additional differences. The probe does not justify changing the
live feature or claim a win-rate improvement. Greedy and sampled 30-CPS
choices also differ under identical observations, especially on aim and
attack; mode must stay fixed for a live comparison.

## Reproduction

From the native worktree:

```zsh
PY=../SwordBot/out/rl-venv/bin/python
R=out/v2-live-regression
OLD=out/recorder-lab-backups/oneclient/bot-and-recorder-2ca9d813b8f8230b.jar
RUN=out/sustained-v2-native-overnight-20261230-b
shasum -a 256 -c "$R/raw/sha256.txt"
"$PY" -B -m diagnostics.combat_analysis "$R/raw" --mechanics "$R/mechanics.txt" > "$R/rounds.jsonl"
"$PY" -B -m diagnostics.live_v2_jar_replay "$R/raw/oneclient.jsonl" "$OLD" out/bot-and-recorder.jar
"$PY" -B -m diagnostics.live_v2_jar_replay out/v2-live-162/raw/oneclient.jsonl "$OLD" out/bot-and-recorder.jar
"$PY" -B -m diagnostics.sustained_policy --replay "$R/raw/oneclient.jsonl" \
  "$RUN/v2-164113-162261606.pt" "$RUN/v2-168307-162254994.pt"
```

The local `timing.py`, `phase.py`, `compare.py` and `label_probe.py` in
the audit output directory reproduce the timing, live strata and fixed-input
intervention. Run them with `PYTHONPATH=.` and the same interpreter. No client,
server, model, checkpoint or training configuration was changed.
