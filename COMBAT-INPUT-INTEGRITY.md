# Sprint, sneak and item-use integrity

The newest OneClient and Lunar recordings on disk end at 14:09 local time on December 31, 2026. They are the second segment of the 19 A-q2 greedy rounds from the [first integrity audit](COMBAT-INTEGRITY-REVIEW.md). The five files in `out/combat-integrity-capture` retain both segments from each client and the server trace through normal shutdown. The SHA-256 manifest verifies all five preserved copies. The last round was 19, with an eight-block start, matched diamond-wood gear, no injected delay and a 2-CPS bot cap. The captures predate the recorder fields for measured movement axes and item-use duration.

## Sprint input versus actual sprint

The installed OneClient profile uses PolySprint 1.3.9. Its saved configuration has the module, Toggle Sprint and the sprint latch enabled, with Always Sprint and Toggle Sneak off. The vanilla sprint key is LWJGL code 26, the left bracket. The saved configuration was written after the fights, so it cannot establish the addon's effective state throughout them. Disassembly of the installed mod confirms that its local-player mixin wraps the vanilla sprint-key query. An active latch returns true even if the binding is released. The ordinary attack, item-use and movement checks still run. A HUD sample of the binding outside that query can read false.

The Java controller writes the sprint binding on each decision. In the 3,101 matched ticks it agreed with the policy every time. Vanilla sprint can persist after releasing the binding while eligible forward movement continues. It clears when forward input is insufficient, on relevant collisions, and at sprint attacks, and can restart during the next eligible movement update. Stock also allows forward double-tap starts. The current controlled Python and C++ input paths model a held sprint binding and vanilla persistence. They do not simulate PolySprint or the stock double-tap timer. Leave PolySprint disabled on the bot profile for comparisons, and avoid double-tapping W in the manual control.

| Policy request and end-of-tick binding | Local start → end off/off | Off/on | On/off | On/on |
|---|---:|---:|---:|---:|
| Sprint on | 389 | 349 | 283 | 2,037 |
| Sprint off | 30 | 0 | 13 | 0 |

All 43 sprint-off decisions lacked W, and all 13 sprint cancellations in that group also sneaked. The final round has no sprint-off decisions. The recordings establish key control and real sprint cancellations. They provide no eligible continuous-forward sprint-off control with which to measure how often the addon intervened. Its override is confirmed in installed bytecode. The addon configuration was left for the operator to switch during the paired control below.

Among 2,936 matching accepted C03 positions, local/server sprint agreed 2,514 times. The other 422 had local sprint on and server sprint off. None had an outgoing C0B action in that client tick. For example, at round 19, server seq 968951 applies START_SPRINTING and the accepted bot attack at 968972 clears sprint. OneClient seq 8056 ends sprinting and has the clear flag and movement-speed update on receipt. At seq 8066, sprint starts locally again with the binding held. There is no second START_SPRINTING because the last reported value is already true. The server still has sprint off at the matching C03. Both simulators already separate client sprint metadata, local restarts, the last reported bit and the authoritative sprint flag. This packet sequence also illustrates why a server/client flag difference alone cannot diagnose Toggle Sprint.

## Blocking and sneaking

The authorized mapped Java runtime reads the movement bindings in `MovementInputFromOptions.updatePlayerMoveState`. Sneak scales forward and strafe by 0.3. `EntityPlayerSP.onLivingUpdate` applies a further 0.2 multiplier during active item use and clears the forward double-tap timer. The combined axes are about 0.06 before the common 0.98 travel multiplier. In these conditions, scaled forward falls below the 0.8 sprint threshold. An item-use press is processed before travel, and a release or inactive use can change which movement step is slowed. Existing horizontal motion persists. Stone ground drag is approximately 0.546, and air drag is 0.91. The first landing tick uses the airborne carry from its start.

- All 341 blocking and 170 sneaking ticks matched the slowed reference step to within 0.000007 blocks horizontally. Python and C++ agreed exactly on the checked position and velocity. Removing only the sneak multiplier spoiled the replay beyond recording tolerance in 168 of the 170 sneaking ticks. The other two lacked enough movement input to resolve the multiplier.
- Of 150 blocked ticks traveling at least 0.22 blocks, 62 advanced at least 0.15 toward the observed opponent. All 135 fast blocked ticks matched to an accepted server position showed blocking on and sprint off. Of 38 sneaking ticks at that speed, 36 were airborne throughout, one launched and one stayed grounded. All 38 traveled away from the opponent. The server confirmed sneak in all 37 exact position matches. The nearest Lunar sample had sneak visible for six of those 38. Tracker/interpolation timing affects what the human sees.
- **Final round, OneClient seq 8030.** The bot advanced 0.209 blocks toward Lunar during 0.220 blocks of grounded travel. It already carried 0.201 blocks/tick horizontally. C08 use, STOP_SPRINTING and C03 occurred in that order. The accepted server report shows block on and sprint off. The unblocked step misses by 0.108 blocks.
- **Final round, seq 8249.** The bot traveled 0.561 blocks, almost entirely away from Lunar, with block and sneak both active. Incoming S12 had supplied roughly 0.559 blocks/tick of horizontal motion 41 ms earlier. C08 use, STOP_SPRINTING, START_SNEAKING and C03 follow in order. The subsequent blocked movement decayed while airborne. This round has no fast blocking tick moving toward Lunar at the 0.22-block threshold.
- **Final round, seq 7520.** A distinct 0.157-block approach includes C0A, C02, C08 and STOP_SPRINTING in that order. This is ordinary attack then block with prior airborne motion.

The analyzer replays each travel step from captured state. It allows alternative previous air acceleration and local attack damping when the boundary is unobserved. Four unblocked, unsneaked attack ticks have residuals of 0.034–0.351 blocks under that bounded replay. They are unresolved and excluded from the slowdown claim. The managed control writes bindings, queues button presses and applies camera angles. No movement speed, velocity, position, reach or direct attack write was found in that path. No movement bypass or reason to remove the learned momentum sequences was found in these captures.

## Overnight rolling CPS

The completed experimental Hypixel resident run used `mixed=True`. The sampler in `learning/native_pool_league.py` draws independently for each arena role at reset, then keeps that cap for the fight. All integers from 4 through 30 were possible, with distinct weights.

| Cap | Total probability | Probability of each value |
|---|---:|---:|
| 4–11 inclusive | 20% | 2.5% |
| 12–29 inclusive | 30% | 1.667% |
| 30 | 50% | 50% |

The eight displayed evaluation or managed test caps are a separate panel. In training, each selected attack press consumes one slot from a trailing one-second budget at decision time, even if a press later whiffs or is suppressed. The legal action mask permits zero through the smaller of the remaining budget and three. A stamp expires at age one second, including stamps from multiple presses in one tick. The live Java budget uses the same rule at monotonic decision time. Network swing timing can differ slightly from the budget timestamps.

Right-click has a separate action head for release, hold, press-and-hold or press-and-release. It consumes no LMB budget and has no rolling cap. That head can queue at most one explicit right press per decision. Active use, release rules and the vanilla right-click timer govern actual dispatch. A held RMB can trigger vanilla retries without new input presses.

## Local HUD and matched control

The optional HUD stays off by default and requires a verified loopback connection. **F7** toggles the compact display. **Shift+F7** toggles diagnostics. WASD, Space, Shift and Sprint show sampled bindings. Sprinting and Blocking show actual local state. LMB and RMB count physical button-down events or policy presses queued through the ordinary key path over the previous second. Holding RMB does not add new presses. The expanded view shows requested policy controls, sampled applied bindings, native movement axes and separate C0A swing, C02 attack and C08 use rates. A pulse can register as input even when the game suppresses dispatch. The recorder now also logs raw sprint-binding edges. Rendering and paired controls still need a live OneClient pass.

With both clients closed and the previous server stopped, install the current build and open the loopback server with:

```sh
cd "$HOME/Desktop/Bedwars AI/SwordBot-terrain-fall"
PY=../SwordBot/out/rl-venv/bin/python
ART=../SwordBot-native-tracker/out/resident-league-review-models
CUT=out/overnight-independent-confirm
"$PY" -B -m diagnostics.fixed_duel --server-only \
  --rounds iB4NANA_ SplitSplat72 \
  --overnight "$ART/A223.pt" "$ART/B223.pt" "$CUT/A-q2.pt" "$CUT/B-final.pt"
```

Launch both 1.8.9 profiles and join `127.0.0.1:25565`. Keep the managed bot idle for the first three controls. On OneClient tap F7, then Shift+F7. On level, unobstructed stone with full hunger and a sword, record each test with J at the start and end.

1. **Sprint latch.** In the OneClient PolySprint settings turn Toggle Sprint on and latch it on. From a full stop hold W once for two seconds without pressing the sprint binding. End the recording. Turn the PolySprint module off, start a separate recording, and repeat exactly. With the module off, continue holding W, briefly press the sprint binding and release it while still holding W. Next release W for at least one second, then press W once. Check that the sprint tile and actual Sprinting tile differ where expected. Vanilla should keep sprint after release of the sprint binding until W is released or another cancellation condition occurs. Leave PolySprint and Toggle Sneak off on OneClient after the test.
2. **Grounded slowdown.** From rest hold W, then add Shift for two seconds. Return to rest and repeat with RMB in place of Shift, then repeat with both. Expected forward axes are 1.00, 0.30, 0.20 and 0.06 for these straight controls. Hold RMB through two seconds and verify that its press CPS returns to zero while Blocking remains on. Tap RMB three times and verify three input presses. Switch to the expanded view to compare with C08 use.
3. **Momentum.** Hold W plus sprint for about one second. Add RMB while continuing W. Repeat after a sprint jump and then after replacing RMB with Shift. Let each sequence settle. The first slowed ticks can still travel quickly. Sprinting should clear as the input axis falls. Steady straight stone travel is approximately 0.043 blocks/tick while blocking or 0.065 while sneaking. Keep Lunar stationary, then repeat once with a single landed punch for the incoming-velocity control.
4. **Policy.** On Lunar run `/round kit human diamond-wood`, `/round kit bot diamond-wood`, `/round cps 4`, then `/round start 12 overnight-a-greedy 0`. Stay still through the first approach. Repeat from eight blocks with a single punch. From Lunar finish with `/round stop` and then type `stop` in the server console. Keep the paired manual recordings and the server trace.

Re-run the historical input audit to a new output file:

```sh
"$PY" -B -m diagnostics.combat_integrity out/combat-integrity-capture \
  out/combat-integrity-inputs-repeat.jsonl --inputs --library out/wave-terrain-abi10.so
```
