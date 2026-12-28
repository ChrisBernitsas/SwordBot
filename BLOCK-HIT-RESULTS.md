# Localhost block-hit control

The latest capture is preserved in the ignored directory `recordings/duel.azAh6k3q/`. The two originals remain in their client recording directories. `SHA256SUMS` next to the preserved files verifies all three.

| File | Role | JSONL rows |
|---|---|---:|
| `oneclient.jsonl` | Attacker, entity 2, original `1798433269833-8310552263051380290.jsonl` | 10,033 |
| `lunar-main.jsonl` | Target, entity 1, original `1798433276030-12862127631275382174.jsonl` | 9,468 |
| `server.jsonl` | Authoritative loopback trace | 35,190 |

The three traces have consecutive sequence numbers, nondecreasing monotonic times, and normal end markers. The client ends were manual and the server end was a shutdown. FIFO matching finds 10 C02, 27 C08 and 24 C07 handlers. Median send-to-handler wall intervals were 28, 29 and 28.5 ms respectively. They include local queueing and timestamp granularity. The first and last partial client ticks remain in the raw logs.

## Attack attempts

OneClient sent eleven swings from twenty down callbacks. All on-target attack packets were admitted and damage was accepted. The target was unarmored and unblocked for every handler. OneClient used an iron sword throughout the attacks. Each hit supplied 7 raw HP, with health clamped at zero on death. The four deaths and the moving or repositioned attempts are included.

| Client ticks | Actual input and result | Server ticks |
|---|---|---|
| 1248, 1820, 2474, 2543, 2599, 2678, 2752 | Seven cached entity picks while already blocking, with no swing or attack packet | No attack handler |
| 2557, 2639 | Attack down and use up in the same tick, in opposite callback orders. C07 only in both cases | 5753, 5835 |
| 1300, 1888, 2502, 2696, 2767 | Click on the tick after C07. C0A then C02 | 4496, 5084, 5698, 5892, 5963 |
| 2043 | Idle attack and use presses, cached miss. C0A then C08 | Use at 5239 |
| 2080, 2997, 3035 | Idle attack and use presses, cached entity. C0A, C02 then C08 | 5276, 6193, 6231 for both handlers in order |
| 2113, 3065 | Attack first, new use on the next client tick | Attack at 5309, 6261. Use at 5310, 6262 |

The client's attack input is drained if item use is active when clicks are dispatched, even when the tick releases use. When dispatch begins idle, attack is handled before the new use. The observed-cache and tick-boundary comparison had zero packet-order mismatches over 1,513 focused complete ticks. The same-input damage probe matched all ten raw damage values, accepted flags, final health, resistance counts, retained motion and velocity payloads. These checks supply recorded pre-handler state and cached picks. They do not measure free-running reconstruction of movement or targeting.

## Brief block interruptions

After the three same-tick attacks followed by use, OneClient left block on the next client tick while use was still held. It sent no C07 and resumed block on a new C08 four client ticks after the first C08. The corresponding server block was already active during each refresh. The current free-running simulation without inventory correction misses three refresh packets and nine local block-state samples. No physical attack down was recorded during those nine ticks. The session therefore cannot measure whether the interruption enables an extra attack or affects a nearby hit, and does not reproduce a blocked incoming hit. Two incoming blocked iron hits and moving block slowdown remain covered by the earlier captures in [BEDWARS-ACTIONS.md](BEDWARS-ACTIONS.md).

Mapped Java confirms a mechanism for this behavior. `NetHandlerPlayClient.handleSetSlot` can replace the selected stack with a new object of the same item type and leaves active use unchanged at packet application. `EntityPlayer.onUpdate` checks stack identity after click processing and silently clears use if the stack changed. The updated oracle invokes the mapped S2F handler. The scheduler now handles a confirmed selected-stack replacement at the client intake boundary, preserving click draining and server blocking, and the regression checks a held-key restart on the fourth tick. The recording lacks S2F packets and stack identities. Free-running duels do not synthesize a correction from each hit. The recorded interruption's cause, the actual frequency of inventory corrections under latency and the effect on combat exchanges remain open. A future targeted capture needs only selected-slot stack updates and a fixed incoming hit during the interruption.

## Reproduction

```sh
(cd recordings/duel.azAh6k3q && shasum -a 256 -c SHA256SUMS)
python3 -B -m physics.block_hit_validation recordings/duel.azAh6k3q
bash test.sh
out/rl-venv/bin/python -B -m unittest discover -s tests -p 'test_*_physics.py'
```
