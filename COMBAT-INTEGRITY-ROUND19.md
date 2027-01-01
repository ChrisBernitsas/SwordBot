# Round 19 video and combat integrity

Follow-up stock validation identified the normal container scan as the source of the hotbar correction, even with a matching C08. See [the sword-use and inventory audit](COMBAT-INTEGRITY-SWORD-USE.md) for live incidence and the simulator update.


The lunge combines **ordinary stock sprint-jump movement** with **stale authoritative sword use**. The bot moved with RMB up and local use off. Lunar showed a raised sword because the server still advertised active use. That stale state saved the bot **0.96 HP** on one accepted hit before the approach. The jump itself matched the unmodified Minecraft 1.8.9 client and both simulators exactly.

## Evidence and alignment

The clip shows the earlier direct-connect Round 19, session ending in `a25f`, using `overnight-a-greedy`, **2 CPS**, eight-block start and diamond-wood kits. Both players used port 25565 and the round had no added proxy delay. The later Round 19 used sampled inference and a proxy. The direct round lasted 8.353 s and the bot finished with 5.12 HP.

The cut has an export timestamp rather than original capture time. I aligned it by the visible round marker, then matched the floored Lunar HUD coordinates at 20 Hz through 3.0–5.55, including the two height changes, the lateral approach and the recoil after the second exchange. The best-fit source clock interval was roughly `1798744125290 ms + video PTS − 21 to 45 ms` using the floor samples. Treat individual frames as bracketed to about one client tick. Each position-bearing C03 was matched by exact XYZ to the server handler. Client states are the sampled client ticks and server states are post-handler samples. Render interpolation, local tick boundaries and server handler boundaries can fall at different instants.

The complete [tick-by-tick CSV](out/round19-video/timeline.csv) and [event timeline](out/round19-video/timeline.json) are local. They include both players' applied keys, human input edges, bot requested heads, both position and motion vectors, observed remote flags, absolute and monotonic time, client packet sequence, and matched server states and packet handlers. The CSV pairs same-numbered local ticks for reading. Use the per-event timestamps and server sequences for cross-client ordering. Both older and newer recording bundles pass their SHA-256 manifests. The original video and an identical copy are retained locally.

## What happened

All bot ticks 1684–1726 requested W and the sprint binding and neither S, lateral movement nor sneak. Recorded bindings agree. The only queued bot LMB during 1693–1725 occurred on 1693 and 1699. The 1699 press swung without an attack packet. The next queued LMB was on 1726. The trace records held RMB and C08. The right-head value 1 requests holding without an explicit queued press, so the C08 on 1693 and 1723 was the ordinary held-use path.

| OneClient ticks | Local input and motion | Server and Lunar |
|---|---|---|
| 1682–1685 | W held throughout, A and RMB applied on 1682–1683. Actual local blocking on those two ticks. RMB up and local sprint on from 1684. | C08 7798, STOP 7799, then C07 7812 and START 7813 on 1684. This was a regular, transmitted release. |
| 1686–1692 | First S12 `[-1436,3686,7054]` applied on grounded 1686. The jump rewrites Y to .420 and sprint jump plus movement oppose recoil. Horizontal travel .573 away on launch, falling to .074 by 1692. Local block off. | Lunar's earlier sprint hit was unblocked. Two following human attempts were rejected during resistance. |
| 1693 | W, jump binding still held while airborne, LMB 1 and RMB held. Local sprint attack reduces X/Z to .6 before travel. Sword use starts and local sprint ends. Actual travel is .035 horizontally and −.155 vertically. | C0A 7865 → C02 7866 → C08 7867 → STOP 7868 → C03. The attack landed for 3.60 HP. Server C08 at 968593–968594 enabled block. Lunar received flags 16. |
| 1694 | RMB **still held**, but local use went from active to cleared or invalid before movement. Local sprint restarted. Horizontal displacement was only .013 because forward acceleration opposed the remaining recoil. | START 7877 reached the server at 968608–968609 with **no C07**. Flags 24 confirmed simultaneous server-side sword use and sprint. Lunar's next sampled opponent state also showed blocking. |
| 1695–1706 | RMB up throughout. Lunar struck during the stale block. S12 7893 applied on 1697 at `(−.184375,.347750,.854375)`. Travel was .849 horizontally **away** on 1697, tapering through air drag and opposing sprint input. Jump was held 1697–1704 while airborne, so no jump launched. Single LMB at 1699 produced C0A only and did not damp velocity. Landed at 1706. | Attack 968626 at server tick 100088 found the bot blocking and dealt 1.44 HP. S12 968631 was full sprint knockback. The same hit without block deals 2.40 HP. The stale use genuinely mitigated .96 HP. Lunar still sampled blocking. |
| 1707–1709 | Grounded, W and sprint binding held, RMB up, no attacks. Ground sprint adds about .1274 horizontal per tick before drag. It first cancels recoil and then advances. Horizontal displacement .058, .097, .180. | Matched C03s. Server still blocking and sprinting. Lunar still tracks block. |
| 1710 | Grounded sprint jump, RMB up. Prior horizontal momentum .0985, sprint jump impulse .200 and W acceleration .1274 combine into **.426 blocks** horizontal and **.420 vertical**. | Server accepts the C03 at seq 968787 and still shows block and sprint. The two players close .435 blocks in this numbered tick pair. The bot contributes .426 and Lunar .010 with rounding. |
| 1711–1721 | No local sword use. W and sprint carry it .258–.271 blocks/tick horizontally. Jump held through 1717, no new impulse. Airborne W acceleration .02548 and horizontal drag .91. Y settles to floor on 1721. | Server and Lunar continue to show block. At 1715 closing speed was .434 blocks/tick, with .262 projected from the bot and .172 from Lunar. At 1720 the split was .253 plus .153. |
| 1722 | W and sprint on, RMB still up. First full ground-sprint travel after landing was .368 horizontal. | Players close .475, with .339 from the bot and .136 from Lunar. Server and remote use still active. |
| 1723–1724 | W and sprint binding still held. RMB held again, local use returns and actual sprint clears. Forward axis is slowed by the item-use multiplier. Horizontal travel drops to .220 and .138. | C08 8027 → STOP 8028 → C03. The next accepted Lunar hit, seq 968926, found real local use and server blocking. It dealt 1.44 HP and sent S12 968931 `[3163,3686,6337]`, or `(.395375,.460750,.792125)`. |
| 1725–1727 | RMB up and jump on 1725. The actual release emits C07 8045, restores local sprint and launches against the new knockback. Travel is .559 **away**, with Y .420. On 1726 one LMB generates C0A 8053 and C02 8054. Local X/Z damping .6 plus airborne input produces .158 horizontal travel. | C07 968948–968949 → START 968950–968951 → C03. Lunar still sampled remote block on its tick 1725 and cleared by 1726. Lunar's next attempt was rejected. The bot's 1726 attack was accepted, sent S12 968971 to Lunar, and cleared server sprint. |

RMB was up for **28 consecutive bot ticks, 1695–1722**, about 1.40 s. Actual local block was already off in tick 1694 with RMB still held, then remained off through 1722. The server saw one continuous block across the whole gap, and from 1694 onward Lunar sampled that same state. The sword is visibly raised across the body in the footage at 4.75, 5.00 and 5.10 s, including the airborne approach. It is still raised at 5.20 and visibly down at 5.30. The images establish a rendered blocking pose at those sampled times. The recorded remote item-use bit establishes the replicated game state across client ticks. Individual frames do not establish input timing.

The attack at 1693 and attack on 1726 each produce normal stock client-side .6 horizontal damping. Neither the recoil from S12 7893 nor the approach jump at 1710 had an attack immediately before movement. Blocking changes damage for the accepted hit at 100088. That hit still delivered .874 blocks/tick of horizontal impulse. The rapid approach came after landing and reversing the recoil, with fresh sprint-jump acceleration and both players approaching. The brief .6 damping at 1726 occurred after the visible approach.

## Independent vanilla controls and limits

- I checked the local stock client SHA-1 `3870888a6c3d349d3771a3e9d16c9bf5e076b908` and the pinned dedicated server SHA-1 `b58b2ceb36e01bcd8dbf49c8fb66c55a9f0676cd`. The headless client test used the installed stock binary with local mapping names, ordinary key bindings, stock client movement methods and a flat test world. It initialized once immediately before tick 1707 and advanced all 16 captured movement inputs and yaws through 1722. Stock Java, Python and C++ matched each exact C03 position on all 16 ticks. Their maximum motion error versus the five-decimal recorder field was .00000676 blocks/tick. The neutral flat test isolates the launch and entire approach before re-blocking. It is not a graphical stock-versus-stock end-to-end replay of the whole fight.
- The stock client oracle confirms selected-stack replacement silently clears local use in `EntityPlayer.onUpdate`, while explicit release through `PlayerControllerMP` sends C07. Inspection of stock `Minecraft.runTick` shows it polls the release only while the local player is still using an item. Pressing or releasing a key after use already cleared therefore need not produce C07. Stock travel independently confirms .3 sneak and .2 use multipliers, with normal sprint cancellation, jump and drag. Original reach and attack probes independently confirm Survival reach, normal misses, target-cache behavior and sprint attack damping.
- A disposable **unmodified vanilla dedicated server**, with no diagnostic agent, accepted a C02 followed by C08 carrying the pre-hit wooden sword durability. It sent S2F for the selected sword with damage 1, and issued entity flags 16 then 24 after START without C07. A subsequent sprint hit did 1.44 damage while stale use was active. After explicit C07 the same fresh hit did 2.40 damage. Both produced S12. This is a separate protocol control of the server-side mechanism with the same kit and ordering. The capture omitted S2F and stack identity, so the exact trigger of the live silent clear remains unproven. The new recorder logs incoming hotbar S2F, use-packet stack snapshots, selected slot, held durability and end/start identity match to resolve that in one repeat.
- The older cohort replay contains 442 mapped damage handlers including two outside enabled PvP. Python/C++ matched accepted/rejected decisions, fresh hits and overrides, resistance and all 216 raw S12 vectors. Max health error was below .000001 HP. The saved Round 19 evidence establishes actual stock-server damage inputs and outputs, including the stale block, independently of Python/C++.
- Both simulators have an explicit selected-stack-replacement event path and preserve server blocking after silent local use clear. Free-running duels do not currently generate a modeled durability-mismatch S2F after attack-plus-use. That is a confirmed coverage gap relative to the stock control. The free-running simulator should reproduce it only after the conditions and incidence of real hotbar corrections are measured. I left the learned policy and combat mechanics unchanged.
- The four earlier movement residuals remain resolved by the exact C03 joins documented in the preceding audit. They were different samples. There is no need to reuse that explanation for this stale-use interval.

## Implementation audit and reach

The local V2 controller reads client-visible state, computes a nine-head action, calls the same camera angle helper used for mouse turns, applies ordinary key binding state, and queues vanilla attack and use presses. The managed path does not perform a custom pick or change reach. It has no direct position, velocity, movement attribute, damage or gameplay-packet write. In particular it neither prolongs server use nor sends arbitrary attack/use packets. The recorder traffic handler forwards each original message and the HUD is read-only. Disassembly of the currently installed JAR confirms the mapped angle and key-binding calls. It contains a regular-picker refresh in its separate private mode, outside the managed path audited here. The installed JAR has a mixin discovery descriptor and no SwordBot gameplay mixin class listed under that package. The server agent logs vanilla handlers and its round manager sets up kits, positions and round state. Its optional combat-parameter transformers require explicit configuration. This session had no combat profile override in the start record. Manual inspection and exact stock comparisons cover this loopback path, not every historical third-party transform.

I inventoried the current 1.8.9 mod bundle and checked the relevant mixin names. PolySprint can override sprint-key evaluation when enabled. OverflowAnimations and item render modules can affect pose presentation. PolyHitbox is an overlay. The archived capture does not contain a complete historical applied-mixin or addon-settings manifest. The exact stock movement result shows that no addon speed boost is needed to explain the lunge. Vanilla's stale-block behavior did confer the measured HP advantage during local use loss. It is distinct from deliberately bypassing item-use slowdown. No evidence of custom reach, NoSlow, AutoBlock, altered resistance or extra motion was found in the captured lunge.

| Round 19 measure, blocks | Bot | Human |
|---|---:|---:|
| First accepted hit, authoritative separation | 2.092 at +650 ms | 1.938 at +703 ms |
| First accepted hit, sampled eye-to-expanded-box lower bound | 2.686 | 2.195 |
| Server separation, median / nearest-rank p95 / maximum | 2.560 / 3.492 / 3.492 | 2.793 / 3.542 / 3.542 |
| Client eye-to-expanded-box lower bound, median / p95 / maximum | 2.686 / 2.894 / 2.894 | 2.337 / 2.904 / 2.904 |
| Cached point measured from tick-start eye, median / p95 / maximum | 2.688 / 2.812 / 2.812 (7) | 2.405 / 2.958 / 2.958 (17) |
| Admitted attack packets / accepted / damage-rejected | 9 / 7 / 2 | 17 / 9 / 8 |

The positions in the cache and the sampled eye may come from different frames. Authoritative separation is the full XYZ distance between player feet at handler time, a different quantity from the three-block client ray. The two older ambiguous cached distances, 3.013 and 3.082, have contemporaneous eye-to-expanded-box lower bounds of 2.632 and 2.824. They retain valid target IDs with no exact originating render-frame eye and ray. They remain ambiguous for exact pick distance and do not establish extended reach.

First accepted hit counts were bot/human 7/12 in the direct cohort, 7/1 at human/bot 40/40 ms added RTT and 8/10 at 40/80 ms. Those groups also differ in CPS, inference mode, play and sprint addon settings. They describe the recordings and do not isolate the effect of latency on first hit.

## HUD and local defaults

The conventional key panel, separate diagnostics and server statistics have independent visibility and layout. Presses illuminate ordinary applied key bindings, with a brief distinct flash for a queued tap. CPS counts distinct local input presses in a trailing second, including bot taps and excluding keyboard auto-repeat, held duration and automatic vanilla use retries. The diagnostics show local blocking and sprinting, velocity, requested and applied keys and emitted packet rates. Lunar documents movement and mouse-key highlighting, per-button CPS and an option to ignore cancelled clicks. Its public documentation does not specify an exact expiry-clock implementation. [Lunar Keystrokes](https://www.lunarclient.com/news/lunar-clients-keystrokes-mod-explained) · [Lunar CPS options](https://lunarclient.dev/apollo/developers/mods/cps)

The installed OneConfig 1.13 Ornithe JAR exposes a supported native registration path using `org.polyfrost.oneconfig.api.hud.v1.HudManager.register(Hud)`. Its native HUDs depend on PolyCompose and the Fabric distribution. The current dual-client Forge-compatible JAR has no OneConfig dependency. I used the shared standalone editor for this release instead of adding a OneClient-specific companion artifact. Right Shift remains unchanged. Control+F7 opens the unified editor, and the SwordBot Controls section allows assigning a custom editor key. The Visibility page controls each key and statistics line. Positions, scales and toggles persist in `config/swordbot-huds.properties`. F7, Shift+F7 and Option+F7 remain independent toggles. [OneConfig](https://github.com/Polyfrost/OneConfig) · [OneClient](https://polyfrost.org/projects/oneclient)

The managed default is now 10 CPS. The pinned runtime confirmed it with diamond-wood and an open-ended limit. Scoped operator grant and 20 ms each way per proxy client remain configured. HUD graphics and persistence across a restart still require a live GUI check.

## Localhost retest

Close both clients and stop both the old server and proxy before deploying. Start the server from the terrain-fall worktree with the existing frozen models.

```sh
cd "$HOME/Desktop/Bedwars AI/SwordBot-terrain-fall"
PY=../SwordBot/out/rl-venv/bin/python
ART=../SwordBot-native-tracker/out/resident-league-review-models
CUT=out/overnight-independent-confirm
"$PY" -B -m diagnostics.fixed_duel --server-only \
  --rounds iB4NANA_ SplitSplat72 \
  --overnight "$ART/A223.pt" "$ART/B223.pt" "$CUT/A-q2.pt" "$CUT/B-final.pt"
```

For 40 ms added RTT each, run this in a second Terminal. Start the clients manually. Lunar connects to `127.0.0.1:25566`, OneClient to `127.0.0.1:25567`.

```sh
cd "$HOME/Desktop/Bedwars AI/SwordBot-terrain-fall"
../SwordBot/out/rl-venv/bin/python -B -m diagnostics.round_latency
```

1. With no active duel, enable F7 and Shift+F7 on OneClient. Hold RMB for one second. The RMB tile should stay lit with one initial press, then zero CPS. Release and tap repeatedly. Confirm only distinct presses count and compare the separate use packet rate. Open Control+F7, move and resize each panel, change the visibility of a key and a statistic, then press Escape. Reopen to verify the settings.
2. For a targeted direct control, skip the proxy and connect both clients to `127.0.0.1:25565`. Disable PolySprint and other toggle inputs. Use `/round status`, then `/round cps 2` and `/round start 8 overnight-a-greedy 0` on Lunar. The managed recorders keep client/server state and sword snapshots. When a block-hit exchange is followed by renewed approach, note the approximate time or save the short clip. Use `/round stop`.
3. A separate stock graphical control can use the official 1.8.9 profile on the bot account, with no gameplay mods, at the same direct server address. Leave the managed bot idle. Equip both accounts with diamond-wood, put them two blocks apart, start passive server recording, and use one ordinary attack then hold RMB. After a short pause release RMB, sprint-jump toward the other player, and let that player tap once as you approach. Repeat with plainly separated LMB and RMB as the control if the use state never diverges. The stock graphical control addresses exact event occurrence with human inputs. The headless stock tests already establish both mechanics independently.

A repeat capture with the new hotbar fields is the shortest path to deciding whether the live correction came from a stale durability snapshot. Do that before introducing spontaneous S2F into training. No new gameplay sessions, policy edits or training were run.

## Reproduce the offline checks

```sh
"$PY" -B -m diagnostics.round_video out/combat-integrity-capture 19 \
  out/round19-video/timeline.json --movement 1707 1722 --library out/wave-terrain-abi10.so
"$PY" -B -m physics.native_combat_replay out/wave-terrain-abi10.so \
  --managed-pvp out/combat-integrity-capture out/combat-integrity-capture
bash out/round19-video/run-oracle.sh
PYTHONPATH="$PWD" "$PY" -B tests/reference/round19_stock_server.py out/round19-video/stock-repeat
```

The stock fixture wrapper remaps only the already installed local JAR and uses its existing libraries. Its transcript and the unmodified server probe are under `out/round19-video`. The local diagnostic runtime and remapped binaries stay out of Git.
