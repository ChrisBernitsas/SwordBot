# Localhost combat integrity with PolySprint disabled

## Captures and comparison

The two latest OneClient segments and their Lunar counterparts were preserved alongside `recordings/duel.jxafb2A7/server.jsonl` in `out/combat-integrity-polysprint-off/`. Its SHA-256 manifest covers all five byte-identical files. The first OneClient segment ended cleanly on a connection or player change. The other three client segments closed with a round-session stop and the server ended normally. All files passed schema, sequence and monotonic-clock checks. All 26 started rounds had end markers on both clients and the server. The frozen A-q2 checkpoint reproduced all 3,961 recorded Java policy decisions in Python, including the recorded draws for sampled actions.

Every new fight used diamond-wood, an eight-block start and vanilla server physics. The user reports PolySprint remained off. The prior PolySprint-on cohort used the same checkpoint, start and kit but direct connections. No earlier fight matches the new added delays. The closest comparison is the greedy 4-CPS cap. There were also changes in human click cadence and play, so no causal estimate of PolySprint's effect is available.

| Cohort | Mode | Cap | Added RTT human / bot | Bot W–L–aborted | Sprint request | Binding | Local sprint | Server sprint | Mean forward closure past 4 blocks |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Prior | Greedy | 1 | 0 / 0 | 3–4–2 | 97.6% | 97.6% | 68.6% | 60.5% | .071 |
| Prior | Greedy | 2 | 0 / 0 | 2–0–0 | 100% | 100% | 87.2% | 73.0% | .089 |
| Prior | Greedy | 4 | 0 / 0 | 4–1–0 | 100% | 100% | 88.6% | 58.1% | .104 |
| Prior | Greedy | 12 | 0 / 0 | 3–0–0 | 100% | 100% | 87.6% | 75.3% | .167 |
| Off | Greedy | 4 | 40 / 40 | 4–1–0 | 98.8% | 98.1% | 86.8% | 72.3% | .220 |
| Off | Greedy | 15 | 40 / 40 | 3–0–0 | 100% | 100% | 89.6% | 75.0% | .174 |
| Off | Greedy | 15 | 40 / 80 | 8–0–0 | 99.4% | 99.2% | 86.1% | 56.4% | .198 |
| Off | Sampled | 15 | 40 / 80 | 9–0–0 | 89.4% | 89.4% | 90.1% | 75.1% | .266 |
| Off | Sampled | 8 | 40 / 80 | 1–0–0 | 93.8% | 93.8% | 81.4% | 54.0% | .108 |

Client percentages use 3,101 prior and 3,960 newer decisions with matching start/end snapshots. Server percentages use 3,050 and 3,875 exact accepted C03 position matches. Closure is blocks per active forward-input tick projected toward the client-visible opponent. It includes momentum and knockback. No rounds drew. The prior cohort won 12 of 17 completed fights. The newer cohort won 25 of 26. At greedy 4 CPS both won four of five, with received S12 horizontal norms averaging .835 and .824 blocks/tick, respectively.

Under the new follow-up definition, rescoring the server traces gives 60 confirmed
conversions out of 77 eligible accepted follow-ups in the prior cohort (77.9%) and
99 of 140 in the new cohort (70.7%). The nearer 4-CPS comparison gives 15/24 (62.5%)
versus 22/26 (84.6%). Server-observed START transitions after a clear numbered 126
and 154, respectively. Differences in transport, cadence and play limit the comparison.

The newer recording shows 190 requested sprint-off decisions and 151 of those finish still sprinting. Releasing the binding while eligible W continues preserves vanilla sprint. Eight sprint-on decisions finished with the binding off and zero movement axes. Seven are followed by a snapshot with focus lost and a GUI open. The eighth starts already unfocused and the next snapshot is focused. These are focus-transition observations and provide no evidence of a PolySprint latch in the new fights. The controller also reasserted ordinary independent movement bindings in 1,302 decision ticks sampled without focus. The observed local/server sprint gap is compatible with the already-modeled metadata and last-reported-bit sequence in [the earlier audit](COMBAT-INPUT-INTEGRITY.md).

The installed PolySprint bytecode confirms a latched binding override and the upstream project documents user configuration and toggle binds. No supported API for a scoped suspend, latch snapshot and restore was identified. Keep it disabled on the OneClient bot profile. The controller leaves it alone. [PolySprint upstream](https://github.com/Polyfrost/PolySprint)

## Final fight, sampled at 8 CPS and 40 / 80 ms RTT

The fastest **blocked advance** in round 26 is OneClient tick 5324, seq 23987. This is the best match for the reported lunge. The launch was two ticks earlier with the sword down, and the first airborne block lasted one local movement step. The recordings also contain a later visible two-tick block, covered below. Without a timestamp from the human view, the exact moment that drew attention cannot be independently identified.

Local motion vectors are XYZ in blocks/tick, with tick-end motion measured after drag and gravity. Horizontal advance is toward the client-visible opponent. W and the sprint binding were requested and held throughout this excerpt. No strafe, S or sneak was requested or applied. The local applied forward axis was 1.00 except when shown at .20.

| Tick | Inputs and packets | Local block / sprint at end | XYZ motion before → after | Forward advance | Vertical travel |
|---:|---|---|---|---:|---:|
| 5321 | W, sprint, one LMB. C0A but no C02 | Off / on | (−.00493, −.07840, −.11999) → (.00073, −.07840, −.13507) | .24738 | .00000 |
| 5322 | W, sprint, jump. C03 launch | Off / on | (.00073, −.07840, −.13507) → (.00093, .33320, −.25251) | .46247 | .42000 |
| 5323 | W, sprint. C03 | Off / on | (.00093, .33320, −.25251) → (−.00012, .24814, −.25297) | .27797 | .33320 |
| 5324 | W, sprint, RMB hold. C08 → C0B STOP → C03. Forward .20 | On / off | (−.00012, .24814, −.25297) → (.00002, .16477, −.23484) | .25805 | .24814 |
| 5325 | W, sprint, release RMB. C07 release → C0B START → C03 | Off / on | (.00002, .16477, −.23484) → (.00009, .08308, −.23154) | .25442 | .16477 |
| 5326 | W, sprint. C03 precedes receipt of S12 | Off / on | (.00009, .08308, −.23154) → (.00024, .00302, −.23388) | .25700 | .08308 |
| 5327 | W, sprint, jump requested and held while airborne, one LMB. C0A → C02 → C03 | Off / on | (−.00175, .50000, .81575) → (.00030, .41160, .42221) | −.46390 | .50000 |
| 5328 | W, sprint, one LMB. C0A without C02 → C03 | Off / on | (.00030, .41160, .42221) → (.00042, .32497, .36103) | −.39670 | .41160 |

The launch combines .135 prior forward motion, about .200 of vanilla sprint-jump impulse and .127 of ground acceleration. By the blocked tick it already carries .253 forward. Scaled input adds only .00510 and air drag leaves .235. The unblocked counterfactual advances another .01450 blocks even at ordinary airborne acceleration. Both simulator implementations match the slowed step within .000004 blocks. The server applied use seq 366889, STOP seq 366891 and the position seq 366895. Its movement shadow had different motion, while accepting the client's position. Lunar first showed the blocked state near local tick 5326, after the bot had locally released, consistent with the added transport delays and tracking.

Lunar's server attack at seq 366898 arrived while the server still had the bot blocking. It took 1.44 HP instead of 2.40 and sent S12 `[-14,4000,6526]`, or (−.00175, .5, .81575). The block saved .96 HP. The bot began tick 5327 with exactly that velocity. Its local sprint attack multiplied X/Z by .6 before travel and left vertical motion unchanged. After straight movement against recoil, travel was .464 away. The no-damp counterfactual misses by .326 blocks. The server rejected Lunar's next hit inside hurt resistance, then accepted the bot's attack and cleared server sprint. The bot restarted local sprint during its own movement update. The final fight had 9 accepted hits on each side. Five of the bot's nine incoming accepted hits were blocked, saving 5.92 HP after the lethal clamp. The bot won with 0.88 HP.

The other visible candidate, ticks 5439–5440, has continuous block across the boundary and no jump. The bot approached unblocked at .261 blocks/tick, attacked before C08, then advanced .147 and .137 while blocked with axes .20 and actual sprint off. The first tick used the .6 reduction and both carried airborne momentum into the landing. Lunar's nearby frames show the sword raised. None of the 232 observed bot jumps in this cohort initiated in a locally blocking tick.

## Mechanics and behavior

- Mapped `MovementInputFromOptions` scales both axes by .3 for sneak. Mapped `EntityPlayerSP.onLivingUpdate` applies .2 for item use, after the raw movement input and before travel. The resulting forward axis falls below the sprint threshold, but existing momentum remains. Mapped jump applies .42 vertical and .2 horizontal if actually sprinting. Ordinary horizontal drag is .546 on level stone and .91 in air. Block and sneak are input slowdowns, not a velocity clamp.
- All 3,960 newer and 3,101 older movement samples match a reference step within .000007 blocks horizontally. Python and C++ agree on scored position and velocity. All 398 newer blocked ticks matched. Ninety-three exceeded .22 blocks of horizontal travel, including 50 that started blocked. All 24 fast sneak ticks moved away or had no approach projection. The controller uses ordinary bindings and the vanilla click pipeline. There is no position, movement speed, velocity, reach or direct attack write in that path.
- The four old residuals at seq 12703, 12837, 22066 and 273789 were missing late C02 writes. Netty wrote the packets after the tick-end log, followed by C03 with that tick's exact final XYZ. Lining up those reports gives errors of .0000049, .0000036, .0000018 and .0000034 blocks. At seq 273789 the pre-travel S12 supplied horizontal .877, the sprint attack reduced it, and the sprint-jump boost opposed the remaining recoil. Five new residuals around .0294–.0300 blocks came from replaying damping without the corresponding local sprint clear on a released sprint binding. Including the clear yields normal ground acceleration instead of sprint acceleration. Both production simulators already apply the clear. These are diagnostic corrections.
- All 691 aligned recent C02 packets targeted Lunar and had an eye-to-expanded-box lower bound within three blocks. The tick-start cache was for Lunar in 620 cases. Two cached points measured 3.013 and 3.082 against the **current** tick eye. The cached point and current eye come from different render and tick boundaries, so these distances do not measure dispatch reach. The remaining cached or boundary cases do not prove an exact ray. The ordinary native pick path and previous direct reach controls remain the stronger reach checks. All 240 aligned C08 uses coincided with a nonzero right-click action, and no newly blocked tick requested RMB up. Current captures show no evidence of a reach increase, blocking bypass, NoSlow or automatic blocking outside ordinary policy RMB.
- In the new cohort the native and Python melee probes agreed on 947 mapped-server damage handlers, including 20 outside active PvP. There were zero acceptance, resistance or packet-presence discrepancies. All 296 sent velocity vectors matched their raw values. Max HP error was .000001. Managed rounds used vanilla physics even though this policy was trained on the experimental profile.
- Blocking prevented 85.96 HP over the 26 new fights. The bot blocked 69 of 124 incoming accepted hits. On fresh sprint hits from Lunar, the bot received horizontal S12 norms averaging .879 blocked versus .882 unblocked. Blocking affects damage and can affect whether damage is accepted in later contexts. It does not directly shrink the packet impulse for an otherwise identical accepted hit. Of 124 accepted hits, 16 were damage overrides without a fresh packet. Incoming fresh normal hits had lower impulses than incoming fresh sprint hits. Round-level perceived displacement should not be read as the packet impulse.
- The .6 local damping is identifiable on 579 recent ticks, including 364 matched server rejections, 157 fresh hits, 25 overrides and 8 attacks without a damage call. The remaining identified ticks lacked a unique matched handler for attribution. Of 107 received impulses with an exact next applied pre-travel motion sample, 60 had identifiable .6 damping on that first movement step. Earlier that was 27 of 109. This cadence can substantially reduce displacement without requiring accepted damage or a server sprint reset. Sampled air drag, opposing movement and jump timing further change displacement. The combat analyzer marked 54 receipt-to-jump candidates in the new bot traces. Temporal proximity alone does not prove deliberate reset timing or its independent benefit.
- Sprint-jump pursuit occurs often and is mainly straight. 230 jump launches were sprinting without strafe, one was sprinting with strafe and one was not sprinting. At at least four blocks with W and local sprint active, median radial travel was .275 blocks on 1,944 straight-input ticks and .015 on 29 diagonal-input ticks. Those contexts differ and diagonal inputs often face across the line to the opponent. This is weak evidence for deliberate 45-degree sprint-jump pursuit. The bot used lateral input in 4.2% of recent recorded fight ticks and switched lateral direction 37 times. At a 15-server-tick combo gap, the bot had 40 multi-hit strings, with a longest string of seven. Five ended a round and 16 were broken by an accepted counter-hit. Lunar had ten multi-hit strings, nine of which ended by counter-hit. These are sequence counts, with no claim of deliberate combo escapes or optimal redirection.
- Bot wire swing rates averaged 2.00/s in the earlier fights and 6.78/s in the new fights, with .353 versus .109 accepted hits per swing and .967 versus .272 damage per swing. Human wire swings averaged 4.18/s versus 2.40/s. The bot landed 208 hits in the new cohort, including 30 overrides, against 124 landed by Lunar. Its high success and reduced displacement can coexist with many wasted presses. No decision-window CPS overages were observed, and there were 16 three-press decisions in the new cohort. Eight strict swing-wire window crossings reflect the different dispatch timestamps. The three-press ceiling and rolling decision-time budget were unchanged.

## HUDs, defaults and validation

The two panel layouts and visibility are stored in OneClient's `config/swordbot-huds.properties`. F7 toggles keystrokes, Shift+F7 toggles diagnostics, Option+F7 toggles stats, and Control+F7 opens the drag and resize editor. Sprint Key is the sampled vanilla sprint binding, Sprinting the live entity flag. RMB counts input presses over the trailing second and lights while held. Blocking reads actual sword use separately.

The stats panel uses authoritative server counters. It resets at round start, updates twice per second and retains the final summary across round stop on that connection. It shows accepted incoming, blocked fraction, HP saved relative to the same accepted hit without a block, normal and override counts, blocked/open overrides, outgoing hits, criticals, sprint hits and reset conversion. The denominator is the first **accepted** follow-up after an accepted sprint attack cleared sprint. A server-observed restart that survives to an accepted sprint follow-up counts once. Rejected attempts don't consume it. The server can confirm the transition and hit, but C0B contains no key or reason. The panel labels W-tap, S-tap, sneak, sword block and binding cause unconfirmed and counts the verified conversions under ambiguous cause. Detailed local input trails are retained for analysis. Protection, Resistance and absorption block cases without a reliable same-exchange counterfactual are counted as unknown HP saved.

The pinned vanilla server fixture verified the default kit, 20 CPS and uncapped duration. It also verified live and final payloads, one blocked incoming hit saving .96 HP, two accepted sprint hits including the verified reset, and one rejected attack in between. `bash test.sh` passed 299 Python tests plus Java controls. Both JARs built. Layout rendering, persistent settings after restart and the authenticated operator grant need a graphical/account retest. The headless fixture uses unauthenticated disposable connections. The managed client only dismisses the vanilla Escape menu during an active verified loopback round. Other screens release inputs, and the HUD editor stays usable. The focus-loss setting is restored when managed control ends.

## Retest

Stop the previous local server, close both clients, and run:

```sh
cd "$HOME/Desktop/Bedwars AI/SwordBot-terrain-fall"
PY=../SwordBot/out/rl-venv/bin/python
ART=../SwordBot-native-tracker/out/resident-league-review-models
CUT=out/overnight-independent-confirm
"$PY" -B -m diagnostics.fixed_duel --server-only \
  --rounds iB4NANA_ SplitSplat72 \
  --overnight "$ART/A223.pt" "$ART/B223.pt" "$CUT/A-q2.pt" "$CUT/B-final.pt"
```

For both players at 40 ms added RTT, start the proxy in a second Terminal. Both directions default to 20 ms for each role.

```sh
cd "$HOME/Desktop/Bedwars AI/SwordBot-terrain-fall"
../SwordBot/out/rl-venv/bin/python -B -m diagnostics.round_latency
```

Launch Lunar and OneClient manually. Connect Lunar to `127.0.0.1:25566` and OneClient to `127.0.0.1:25567`. Leave PolySprint and Toggle Sneak disabled on OneClient. For direct tests, skip the proxy and join `127.0.0.1:25565` from both. In OneClient toggle the two panels, enter the editor, drag and resize each, then press Escape to save. The local key and momentum controls in the [preceding audit](COMBAT-INPUT-INTEGRITY.md#local-hud-and-matched-control) can be run with the bot idle.

Then enter on Lunar:

```text
/round status
/round start 8 overnight-a-sampled
/round stop
/round cps 8
/round latency human fixed 20 20
/round latency bot fixed 40 40
/round start 8 overnight-a-sampled 0
/round stop
```

The first round tests 20 CPS and focus transfer. Press Escape in OneClient during the active round, then return focus to Lunar. The vanilla Escape screen should close, the bot should continue to approach, and the stats should update. Stop and check the final numbers remain. The second round reproduces the final fight's kit, distance, cap and delays. To isolate PolySprint, repeat the [stationary latch control](COMBAT-INPUT-INTEGRITY.md#local-hud-and-matched-control) with only the addon setting changed. Keep the account roles and proxy unchanged for paired policy rounds. Type `stop` on the server console after `/round stop`.

Replay both movement engines and the pinned server comparison locally:

```sh
"$PY" -B -m diagnostics.combat_integrity out/combat-integrity-polysprint-off \
  out/combat-integrity-polysprint-off-repeat.jsonl --inputs --library out/wave-terrain-abi10.so
"$PY" -B -m physics.native_combat_replay out/wave-terrain-abi10.so \
  --managed-pvp out/combat-integrity-polysprint-off out/combat-integrity-polysprint-off
```
