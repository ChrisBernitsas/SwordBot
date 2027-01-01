# Live bridge-edge validation

Both clients connected directly to the isolated vanilla 1.8.9 server at
`127.0.0.1:25565`. Lunar (entity 1) moved east off the one-block bridge.
OneClient (entity 0) stayed at `(-442.5, 4, -623.5)`. The replay uses the saved
bridge geometry and advances from one settled snapshot per trial using recorded
keys and yaw. It uses one local decision per recorded client tick. It does not
supply later positions, velocities or health to either simulator. The server
movement handlers independently confirm the stopped position and void crossing.
This control exercises client movement geometry. It does not measure latency or
opponent interpolation.

| Trial | Lunar ticks and recorded keys | Result | Position RMS / max (blocks) | Velocity RMS / max (blocks/tick) |
|---|---|---|---|---|
| Shift+W | 180–232, 25 forward ticks with sneak, 32 sneak ticks total | Grounded throughout. Stopped 0.299249 blocks past the east boundary at X = −442 while the body still overlapped the bridge. | 0.00000258 / 0.00000485 | 0.00000231 / 0.00000478 |
| W alone | 553–605, 12 forward ticks | Airborne at tick 558. First below Y = −64 at tick 605, at `(-438.927182, -64.913955, -616.5)`. | 0.00000390 / 0.00000621 | 0.00000378 / 0.00000670 |

Python and C++ agree exactly on the tested trajectory states, with no grounded
mismatches against Lunar. Live residuals are consistent with the client recorder's
five-decimal output. At the unrounded server landmarks the simulated stop and
first below-plane position match the reported coordinates exactly. The shorter
recorded holds are the replay inputs, regardless of how long they felt in game.

Both simulators adjudicate void elimination immediately at crossing. The live
server accepted the below-plane movement at tick 5431 with 20 HP, sent 16 HP at
5432, then 12, 8, 4 and 0 at 5442, 5452, 5462 and 5472. Death was 41 server ticks
(2.051 seconds) after crossing. The post-crossing health and motion are outside
the current arena model. No melee or fall landing occurred in the scored windows.
No physics change was needed for the measured edge movement.

## Raw captures and replay

Originals remain in place. Byte-for-byte copies and `SHA256SUMS` are under
`out/manual-bridge-edge/`.

| Stream | Original | Records | End |
|---|---|---:|---|
| Lunar | `1798784405455-7067228043595473820.jsonl` | 2,173 | Manual |
| OneClient | `1798784403670-8822768931022315335.jsonl` | 2,466 | Manual |
| Server | `recordings/duel.UJTzs0tO/server.jsonl` | 36,762 | Shutdown |

All rows parsed and sequence numbers and elapsed clocks passed validation. Both
client tick streams were continuous. The local report is
`out/manual-bridge-edge/replay.json`. From the terrain worktree:

```sh
PY=../SwordBot/out/rl-venv/bin/python
"$PY" -B -m diagnostics.terrain_edge_review out/manual-bridge-edge \
  --library out/wave-terrain-abi12.so --window 179 232 --window 552 605
```

## Remaining localhost controls

Keep SwordBot and Toggle Sprint off on both clients, use empty hands, keep the
existing passive recorders, and connect directly to `127.0.0.1:25565`. Use a new
isolated world for the drop layout. Start the server in Terminal:

```sh
cd "$HOME/Desktop/Bedwars AI/SwordBot-terrain-fall"
unset SWORDBOT_LOCAL_COMBAT_RULES
bash server.sh --duel-trace --isolated-world
```

After both clients join, paste these lines in the **server console** to load the
area. Wait until both clients can see the terrain:

```text
gamemode 3 iB4NANA_
gamemode 3 SplitSplat72
tp iB4NANA_ -442.5 6 -623.5
tp SplitSplat72 -442.5 6 -623.5
```

From a second Terminal in the same worktree, generate the bridge. Paste the
printed commands in the server console.

```sh
PY=../SwordBot/out/rl-venv/bin/python
"$PY" -B -m diagnostics.terrain_lab layout --layout bridge > out/manual-combat-bridge-layout.json
"$PY" -B -m diagnostics.terrain_lab commands --layout bridge
```

### 1. Knockback at the platform edge

Paste in the server console:

```text
tp iB4NANA_ -442.45 4 -622.50 -90 0
tp SplitSplat72 -440.25 4 -622.50 90 0
clear iB4NANA_
clear SplitSplat72
gamemode 0 iB4NANA_
gamemode 0 SplitSplat72
```

Wait one second and start both recorders with J. With no keys held, use Lunar
to punch OneClient once and watch it settle or fall. After any respawn, repeat
the two teleport commands once both are in Survival. Heal any surviving hurt
player with `effect SplitSplat72 6 1 5 true` and wait one second. For the second
attempt have OneClient hold Shift starting before the punch and through the
first few movement ticks. A second operator can hold Shift on a separate input
seat if focus switching releases it. Keep any unverified Shift attempt and label
it. Compare S12, grounded state, travel and void crossing.

### 2. Walk and jump across the bridge

While still on the bridge layout, reset both clients:

```text
tp SplitSplat72 -444.5 4 -623.5 0 0
tp iB4NANA_ -442.50 4 -621.50 0 0
```

From Lunar, walk straight with W from the platform until about Z = −617.5.
Release W, wait for the movement to settle, jump once with Space and land in
place. Walk straight with W into the far room (past Z = −612), then release.
This checks both seams and landing support. Stop the active recorders with J,
then type `stop` in the server console. Keep both client filenames and the
server path printed at startup.

### 3. Short and long fall damage

Restart the isolated server using the same command above, reconnect both
clients, and repeat the spectator loading commands. Generate the separate drop
layout and paste the printed setup in the server console:

```sh
"$PY" -B -m diagnostics.terrain_lab layout --layout drop > out/manual-fall-layout.json
"$PY" -B -m diagnostics.terrain_lab commands --layout drop
```

```text
tp SplitSplat72 -446.5 4 -623.5 0 0
tp iB4NANA_ -443.5 7 -620.5 -90 0
clear iB4NANA_
clear SplitSplat72
gamemode 0 iB4NANA_
gamemode 0 SplitSplat72
```

Wait one second and start both recorders with J. On Lunar walk east with W
without jumping and release W once you start falling. Wait for landing. Repeat
from the same teleport once. For the longer drop, repeat twice from
`tp iB4NANA_ -437.5 9 -620.5 -90 0`. Between attempts, heal with
`effect iB4NANA_ 6 1 5 true` and wait at least one second. Expect the short drop
to stay at the no-damage boundary. The fall handler's measured distance
determines the longer drop's raw damage. Stop both active recordings with J
before typing `stop`. Record the order of attempts and retain the three
filenames. The [follow-up protocol](BEDWARS-TERRAIN-NEXT.md#localhost-controls)
covers the later armored, blocking and damage-override comparisons.

```sh
"$PY" -B -m diagnostics.fall_damage_review recordings/duel.REPLACE_WITH_TRACE_DIRECTORY/server.jsonl
```

## Follow-up live capture

The follow-up session ended cleanly on both clients and the server. The originals
and checksummed copies under `out/manual-bridge-combat/` were preserved. Lunar
(entity 0) recorded 6,683 rows, OneClient (entity 1) 6,728 and the server 39,170.
All streams passed sequence, monotonic-clock and clean-end checks. The client
tick sequences were continuous. Source files in order were
`1798785005205-2333102535757891304.jsonl`,
`1798785003857-13893150559338970840.jsonl` and
`recordings/duel.BK3DOQQt/server.jsonl`.

| Server tick | Hit and raw S12 XYZ | Received motion | Result |
|---|---|---|---|
| 2104 | Lunar → OneClient `(3199, 2886, 0)` | 0.399875 horizontal, 0.360750 up | Carried off the platform. First below Y = −64 at server tick 2157, with 19 HP. Death at 2200. |
| 2644 | OneClient → Lunar `(3190, 2886, -244)` | 0.399915 horizontal, 0.360750 up | Landed inside the platform at Lunar tick 650. |
| 2680 | OneClient → Lunar `(-3162, 2886, -490)` | 0.399968 horizontal, 0.360750 up | Landed inside the platform at Lunar tick 686. |

The mapped melee probes in Python and C++ agreed exactly with all three 1-HP
hits and packet integers. Starting from the preceding client tick and the
received S12, the passive predictions agreed exactly between backends. Position
error against the clients stayed below 0.000012 blocks, with no grounded
mismatches through the two landings and the first void crossing. The server
position at the crossing matched the prediction. The immediate simulated
elimination differs from the live 43-tick delay to death, consistent with the
known arena void rule.

Lunar's bridge replay used one settled snapshot and 216 recorded inputs through
both seams. The jump started at client tick 1966, peaked at Y = 5.24919 on tick
1971, and landed at Y = 4 on tick 1977 without damage. Lunar ended in the far
room at Z = −611.81727. Python and native movement, velocity and grounded state
agreed exactly. The maximum position error against Lunar was 0.0000051 blocks.

None of the three punches landed on a sneaking target. The session includes
standalone sneak attempts, so those remain in the captures without being counted
as simultaneous sneak-and-impact trials. For that control, use the existing
deterministic terrain knockback tests. For damaging falls, use the existing
pinned-vanilla headless controls. No new fall or sneak-impact discrepancy arose
that requires repeating these manually.

```sh
PY=../SwordBot/out/rl-venv/bin/python
"$PY" -B -m diagnostics.terrain_edge_review out/manual-bridge-combat \
  --library out/wave-terrain-abi12.so --window 1824 2040 \
  --impulse oneclient 127 181 --impulse lunar 641 650 --impulse lunar 677 686
```
