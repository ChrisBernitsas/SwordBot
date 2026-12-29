# Native cadence and jump timing on localhost

Both accounts joined the isolated IPv4 loopback server. The harness verified separate authenticated sockets, no equipment or active use, Survival, first person and OneClient foreground focus. A fresh flat world supplied separate test inventories. The earlier same-account attempt and the later armor prerequisite failure remain preserved. The managed arena's inventory data was not cleared.

The harness uses native mouse input for stationary on-target, off-target and quiet controls. The rolling cadence comparison uses twelve bursts of three, with the first ten planned 80 ms apart and 7 ms between taps in each burst. The paced helper waits for three rolling-second slots before issuing a burst. The unpaced control keeps the same nominal inputs without a rolling limit. The simulator's policy control is different: it masks attack counts at each actual client decision, using decision timestamps and the same half-open rolling-second rule. Both clocks are scored. Minecraft itself does not receive or enforce the experimental 30 CPS setting.

For jump timing the native helper waits for the runner to queue a horizontal arrow in the isolated server. OneClient stays foreground, stationary and in Survival. The experiment uses no jump and delays of 0, 35, 70, 105 and 150 ms between command acknowledgement and the native Space request. These are stimulus settings. Analysis uses the actual jump down, S12 receive, START and END sequence and timings. The projectile supplies a real server-authoritative velocity packet and isolates the client movement response. It does not measure how a melee attacker creates an impulse or whether a human can react in time. The existing melee captures cover damage and velocity generation.

The recorder now logs physical jump edges and a pre-input START snapshot of own position, velocity, ground and jump-held state on loopback timing builds. A match between the decoded S12 and that START motion identifies the first scored movement tick with the applied vector. The one-step comparison seeds from that actual START boundary and uses sampled input state. No movement or damage rule has been changed for this experiment.

## Captures and results

The main capture is `recordings/click-burst.b1h7mu78/` and the focused jump follow-up is `recordings/click-burst.8f4ugalf/`. They preserve both clients, the authoritative server trace, setup, stimulus manifest, and SHA-256 manifests. All 44 main cases and all 10 follow-up cases had complete input and outcome acknowledgements on the first attempt. Both client recorders and both servers stopped cleanly. The earlier armor prerequisite failure is preserved separately as `recordings/click-burst.46idfsou/`. Derived reports are local under `out/combat-live-v2/`.

### Click dispatch and damage

| Physical input control | Live result |
|---|---|
| Zero | Two quiet controls with no down edges, swings or attacks. |
| One | Eight complete controls, four entity picks and four misses. Each swung. The four entity picks sent attacks and applied 1 HP each. |
| Two | Both on-target pair controls sent two attacks, one accepted and one rejected per control. Same-tick doubles also appeared in the split triple trials. |
| Three | All 16 triples captured all six native edges. Four on-target triples landed in one tick, with three swings, three attack packets, one accepted hit and two hurt-resistance rejections each. Three off-target triples landed in one tick, with one swing and no attack packet each. The other nine triples split across ticks and remain in the analysis. |

Every on-target triple produced one accepted 1-HP hit. In the 127 client ticks compared against the mapped click-dispatch function, including intermediate no-input ticks, swing and attack counts matched exactly. No attack edge was unassigned. The sampled default miss-counter behavior therefore explains the reduced swing counts at sustained off-target cadence.

The Lunar recorder saw S0B before S12 on all 14 melee damage events. The earliest preceding swing packet led S12 by a median of **0.168 ms**, range **0.057–4.388 ms**. No victim START fell between those two packet receipts. For these stationary loopback hits the swing packet gave no extra tick of warning. Different packet timing, or an earlier swing that misses or precedes a subsequent attack, remains outside that conclusion.

### Rolling 30 CPS

| Trial | Native presses | Max over rolling second at posting/device | Max when grouped at client START | V2 budget replay rejected |
|---|---:|---:|---:|---:|
| 28 paced | 36 | 30/30 | 32 | 2 |
| 29 unpaced | 36 | 36/36 | 36 | 6 |
| 31 paced | 36 | 30/30 | 30 | 0 |
| 32 unpaced | 36 | 36/36 | 36 | 6 |

All four streams preserved every native down/up edge. No individual tick contained more than three downs. The two paced streams needed two and one native refill waits. In trial 28, native time satisfied the rolling budget and tick grouping compressed it enough to exceed the same budget at the client decision boundary. The Python replay grouped physical downs using the recorded client tick clock, applied the v2 per-tick cap and rolling mask, and consumed only admitted down counts. That check is separate from the native generator's mask and from vanilla damage admission. It verifies why a future v2 controller must apply its budget using its own decision timestamps. All four sustained streams were off-target. Sustained on-target damage throughput was not tested.

### Jump and velocity integration

All 22 projectile knocks had a uniquely matched server S12 vector and an exact vector match at the next OneClient START. The physical input and applied motion separated into these cases:

| Actual order | Trials | Applied S12 Y | Integrated first-tick Y displacement | Recorded first-tick Y motion after drag |
|---|---:|---:|---:|---:|
| Grounded, Space polled in the same client tick as S12 application | 10 | 0.36075 | 0.42000 | 0.33320 |
| Grounded, Space absent in the application tick (late or no jump) | 9 | 0.36075 | 0.36075 | 0.27514 |
| Jump already occurred and the client was airborne at S12 application | 3 | 0.40000 | 0.40000 | 0.31360 |

In the ten same-tick cases, the jump callback came **13.22–23.50 ms after wire receipt**, and after START had already observed the applied S12. The callback came before movement integration. This is a scheduled native input test, not a human reaction-time measurement. The baseline and same-tick groups had the same **0.399875-block horizontal wire motion** and the same first-tick horizontal displacement within recorder precision. The early-jump group was already airborne and retained the higher air-friction horizontal motion. The experiment verifies overwrite and ordering. It does not establish a universal reduction in horizontal displacement from a jump reset.

The one-step reference comparison had maximum position error **0.00000501 blocks** and velocity error **0.00000531 blocks/tick**. Both fit the five-decimal END recorder precision. All 22 scored trials agreed on whether the client initiated a grounded jump at the application tick. No movement discrepancy was found in these cases. The new S0B timing and jump findings apply to this localhost setup. They do not by themselves validate latency-dependent reaction policies.

## Reproduction

Use two separate signed-in accounts with both clients on their 1.8.9 menus. Run from the rollout worktree and substitute the account names.

```sh
python3 -B -m diagnostics.integration --isolated-world --accounts LUNAR ONECLIENT \
  --experiment targeting --experiment combat --experiment click-triple \
  --experiment click-budget --experiment jump-timing --repeats 2 --max-attempts 2
python3 -B -m diagnostics.integration --isolated-world --accounts LUNAR ONECLIENT \
  --experiment jump-window --repeats 2 --max-attempts 2
python3 -B -m diagnostics.combat_live_v2 recordings/click-burst.<run>
python3 -B -m diagnostics.combat_signal_audit --lab recordings/click-burst.<run>
PATH="../SwordBot/out/rl-venv/bin:$PATH" bash test.sh
```

The raw JSONL files and stimulus manifest stay local. Multi-tap support remains gated for training, and no substantial training ran.
