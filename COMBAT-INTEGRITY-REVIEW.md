# A-q2 localhost movement integrity review

**The fast blocking movement was real. The traces explain it with vanilla slowdown and carried motion.** The policy asked for sprint and sword use together in some ticks. The client accepted the sword use, scaled its movement axes and cleared actual sprint. Its existing velocity persisted and decayed under ordinary drag. Some bursts were also preceded by knockback. A smaller subset used ordinary attack-before-block sequencing. The Lunar pose and blocking flag were sometimes one or more updates behind.

## Evidence and scope

Five raw captures are preserved in `out/combat-integrity-capture` with `SHA256SUMS`. The originals were left in place. They cover one closed server session, `recordings/duel.lgyacoI9/server.jsonl`, and two recording segments per client. All files have continuous sequences, monotonic capture clocks and normal end markers. The capture covers 19 managed A-q2 greedy rounds with matched diamond leggings/boots, permanent leather and wooden swords. The cap was 12 for three rounds, 4 for five, 2 for two and 1 for nine. The round markers show no injected delay. This is evidence for those installed clients, settings and caps.

`diagnostics.combat_integrity` matches each tick's actual key state and pre-movement motion to the same tick's position, reconciles outgoing C03 reports to server handlers and samples the nearest recorded Lunar view within 50 ms. That Lunar pairing is descriptive. It does not claim exact application order across clients. It checks blocking X/Z travel from recorded initial state through both reference implementations. Prior airborne speed factor and applicable attack damping are allowed as alternatives when the capture lacks the precise processing state. The audit uses recorded state per step and does not claim free-running trajectory accuracy.

- **3,101 matched policy ticks**, including **341** actually blocking at tick end. Zero tick-end samples showed simultaneous local blocking and sprint. All 341 matched blocked movement, with maximum horizontal error **0.000007 blocks**. Python and C++ agreed on the checked travel states. In 13 ticks the free-vs-blocked travel test lacked enough input separation, so those ticks alone cannot establish item slowdown.
- **150** blocking ticks moved at least 0.22 blocks horizontally. Sixty-two moved toward the observed opponent by at least 0.15 blocks. Of the 150, 134 began and ended airborne, ten landed during the tick, and six began and ended grounded. The blocked model explains all 150. Unblocked input disagrees beyond position rounding in 137.
- Exact reported XYZ matched the server's accepted position for 135 of the 150 fast cases. Every matched server snapshot showed blocking active and sprint off. The remaining 15 lack a unique matched position report within the pairing window. The server shadow velocity is typically smaller than the controlling client's integrated velocity, so compare report displacement to client motion rather than substituting the server's motion field.
- Lunar's nearest sample showed the blocking flag in 88 fast cases. The flag can differ while tracker updates and interpolation are in flight. That lag explains some visual timing, while actual fast blocked travel is recorded by the controlling client and server.

## Representative sequences

Distances are blocks per gameplay tick. Positive travel is toward the opponent in the bot's observed frame.

| Round and OneClient sequence | Horizontal distance | Record and cause |
|---|---:|---|
| 11, segment 1, seq 279042 | 0.2790 toward | First grounded tick after a sprint-jump landing. Pre-tick horizontal motion was 0.2594. C08 use → C0B STOP_SPRINTING → C03 move. Blocked acceleration was 0.0196 and post-tick motion fell to 0.1523. An unblocked movement step misses by 0.1078. |
| 18, segment 2, seq 6690–6698 | 0.2602 and 0.2563 toward | Block began on landing after a sprint jump and remained active on the next grounded movement report. An S12 arrived later, after the intervening release, so it cannot explain these two ticks. Both captured server positions match and both have block on and sprint off. |
| 4, segment 1, seq 14761 | 0.8601 away | Recent incoming S12 supplied nearly all the pre-tick horizontal velocity. The bot sent use and stopped sprinting before the move. This fast retreat is knockback carry. |
| 6, segment 1, seq 21496 | 0.7942 | C0A swing → C02 attack → C08 use. This is legal block-hit order on a high-momentum tick. It does not indicate attacking continuously while already blocking. |

Across the blocking samples, 63 ticks had C02 before C08, including only three fast blocking ticks. The normal attack/use path can account for those three. Minecraft's mapped `Minecraft.runTick` dispatches clicks and item use before local travel. `EntityPlayerSP.onLivingUpdate` reads key axes, multiplies them by 0.2F when actively using an item, and its forward-input check clears sprint. This step leaves existing horizontal velocity available for travel. Ground traction then reduces it. A prior air tick with 0.91F drag can carry appreciable speed onto the first grounded blocked tick. The ordinary default stone floor has 0.546 ground drag after travel. The policy's held sprint binding and the player's actual sprint flag are different signals.

## Reach, dispatch and cadence

The managed Java controller writes ordinary key states, queues `KeyBinding.onTick` input and adjusts the camera via `setAngles`. It does not set position, velocity, the sprint attribute or reach, and it does not emit its own attacks. Minecraft handles the actual reach and dispatch using its native pick and click pipeline. Under mapped 1.8.9 Survival the entity intersection limit is 3 blocks from the eye to the expanded hitbox point, separate from server admission. The 165 scored C02 attempts matched the intended opponent. Their recorded client eye-to-expanded-box lower bound was within 3 blocks. A lower bound does not prove the exact dispatch ray. The recorded cache can lag render/rotation. Existing reach-boundary fixtures cover the exact ray and misses. This session offers no evidence of a reach bypass or movement acceleration above mapped item-use behavior.

There were 357 requested taps, 310 outgoing C0A swings and 165 C02 attack attempts in aligned policy ticks. Minecraft may suppress requests or swing at air. No scored attack started in a tick whose recorded pre-travel snapshot already had blocking set. The otherwise comparable C02/C08 cases swung and attacked before beginning item use.

**Confirmed timing difference:** the rolling cap is enforced at the decision timestamp. At 1 CPS, four emitted swing pairs were 999.842–999.979 ms apart while their paired decisions were 1000.014–1000.063 ms apart. The faster second decision-to-wire dispatch accounts for the sub-millisecond boundary difference. The strict trailing-one-second wire meter can momentarily show 2. The policy's one-second budget never exceeded its cap and no tick requested more than three presses. This was not a sustained cadence advantage. The audit leaves the established decision-budget semantics intact.

Replaying all 3,108 captured Java policy decisions against the frozen A-q2 Python actor produced the same choices. The larger count includes boundary decisions outside the aligned motion window. The C++/Python replay used the actual recorded pre-tick velocity, key axes and stance. The mapped Java bytecode establishes the item-use multiplier and control order, and the pinned vanilla server supplied the authoritative reports above. These checks distinguish the movement result from the client renderer and profile configuration.

## OneClient HUD and manual check

For the current compact F7 display and paired sprint and sneak controls, see the [input integrity follow-up](COMBAT-INPUT-INTEGRITY.md). The description below covers the original display. F7 toggles the HUD in the loopback client. It defaults off and can be rebound. The policy row shows the current decision's requested movement, LMB press count and RMB mode. The keys row shows the actual bound key states at tick end. The applied row shows the native movement input axes after slowdown and actual blocking/sprinting. The wire row counts the last second of C0A swings, C02 attack attempts and C08 uses. Swing CPS measures emitted swings, which include air swings and exclude suppressed taps. It is independent of server hit acceptance. The HUD does not press keys, perform targeting or alter any packets. The passive recorder now also captures the applied movement axes and active item-use timer.

The mod builds against mapped 1.8.9 and the installed OneClient ForgeCompat 1.1.13 exposes the overlay `Post(ALL)` event. Actual on-screen rendering remains a manual check.

Close both games, stop any server using 25565, then run:

```sh
cd "$HOME/Desktop/Bedwars AI/SwordBot-terrain-fall"
PY=../SwordBot/out/rl-venv/bin/python
ART=../SwordBot-native-tracker/out/resident-league-review-models
CUT=out/overnight-independent-confirm
"$PY" -B -m diagnostics.fixed_duel --server-only \
  --rounds iB4NANA_ SplitSplat72 \
  --overnight "$ART/A223.pt" "$ART/B223.pt" "$CUT/A-q2.pt" "$CUT/B-final.pt"
```

1. Launch both 1.8.9 profiles and join `127.0.0.1:25565`. Toggle F7 on OneClient. Use direct localhost for the first check.
2. From Lunar, run `/round kit human diamond-wood`, `/round kit bot diamond-wood`, `/round cps 4`, then `/round start 12 overnight-a-greedy 0`. Keep Lunar stationary through the first approach. Watch OneClient when the bot raises the sword. A held sprint binding can coexist with actual sprint off. Forward input should fall to 0.20 for straight unsneaked movement while blocking. The recorder keeps pre-tick motion and applied axes.
3. Repeat from 8 blocks. Land one punch as the bot approaches, then release attack and movement. This separates recent knockback carry from ordinary sprint-jump momentum. Use `/round stop` from Lunar once finished so the client recorders close normally. Stop the server normally from its Terminal.
4. For a human-controlled baseline, leave the managed session stopped and the bot disabled. On OneClient, start J recording, hold forward and sprint for one second, then add RMB while continuing W for one second. Repeat after a sprint-jump. The steady unsneaked block speed should approach 0.043 blocks/tick on stone after prior momentum decays. Stop with J. The policy row will be blank because these are manual controls.

To reproduce the original audit with the existing local library:

```sh
"$PY" -B -m diagnostics.combat_integrity out/combat-integrity-capture \
  out/combat-integrity-recheck.jsonl --library out/wave-terrain-abi10.so
```

The original weights, action choices, simulator, public-server scopes, training outputs and sealed holdout are unchanged. No training was run.
