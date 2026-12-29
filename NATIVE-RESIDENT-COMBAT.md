# Resident native combat and V2 decision batches

The opt-in event wave now runs complete flat-ground duels with the mapped Python scheduler as its reference. Each arena retains its packet lanes, combat state and client observation history. The native path uses the same two targeting profiles and server movement approximation as Python. It has no connection to a live game or to the sustained training process.

## Mechanics

The mapped behavior and scope are documented with the [Python combat reference](physics/README.md).

- A logical client tick samples the applied opponent view, picks with head or body yaw, drains queued clicks, and handles sword use or release. A miss can consume the first swing and suppress the remaining presses. Attacking while already using an item drains input without sending melee. Local sprint prediction happens on a client entity pick, including attacks the server later rejects. The movement reporter compares sprint and sneak against the last sent bits.
- Server admission uses authoritative feet and the strict visible-range gate for this unobstructed arena. Ordered handlers update movement, selection, active sword use and melee. The effective attack attribute and visible held item refresh on the next live movement handler. Hurt resistance ticks once per server deadline, while the authoritative hurt animation advances on live movement handlers.
- Damage includes critical eligibility, raw-damage overrides, blocking and unenchanted armor. Fresh hits send ordered hurt and quantized velocity packets and preserve the target's earlier server motion. Accepted sprint overrides can change server motion without S12. Overlap randomness uses the same per-duel stream as Python. The wave ends at death or the last server deadline.
- Client feedback applies at the receiving frame before the next logical decision. It tracks S0B arm timing, local and remote hurt, S06 health, S12 assignment, and packet-driven poses, flags and weapons. The regular movement step decides whether a grounded jump overwrites received vertical motion. The diagnostic receipt path also accepts an explicit selected-stack replacement.

## Policy interface

Enable combat with `Fixture.fight(players, frames, deadlines, seed=...)`. Use `Command.combat` for packed absolute scripted commands. For policy inference, pass `WaveInputs(fixtures, policy=CombatSpec(...))` and describe each client frame as `(time_ns, logical_tick_count)`. This needs no Python command objects per decision. Replay-oriented delay tapes can supply independent outbound, inbound and swing delays. Packets still share FIFO order on their respective connection. Optional observed RTT estimates are explicit inputs and never derived from the hidden delay tapes.

```python
with EventWave(library, WaveInputs(fixtures, policy=spec)) as wave:
    while True:
        count, requests, obs, attack_mask = wave.ready_policy(server_limit)
        if not count:
            break
        # Run the policy and apply the attack mask before sampling.
        choices = act(obs, attack_mask).to(device="cpu", dtype=torch.int32).contiguous()
        wave.submit_policy(choices)
    outcomes, damage = wave.combat_states()
```

There is at most one pending row per arena in each batch. Two decisions within the same frame are processed in order. Observations are CPU float32 tensors with the 117 V2 current fields followed by up to 40 prior 33-field decisions. The mask is a contiguous bool tensor. A single call returns the native-backed buffers and request metadata, and a second call submits the entire action tensor. History, equipment, deltas and the rolling CPS window are resident. Native validation rejects the entire submission if a row is outside its action bounds or budget. Observations and masks borrow reusable storage. Read them before the next readiness call or clone them if they must outlive the batch. Never write to a borrowed batch.

## Verification

- Open-loop differential tests use 32 seeded two-player duels with independent frame offsets, zero and multiple logical ticks, asymmetric delays, both targeting modes, weapon changes, armor, held and tapped input, and 0–3 queued attacks. Tests compare generation, delivery, handler and application order, positions, hit classifications, health, resistance, motion, wire velocity and terminal outcomes. Focused cases cover stale client targeting with server rejection, a blocked critical sprint override with no S12, and grounded jump after a received S12.
- Full V2 batches compare every field and attack mask against `CombatInput`. The tests use asymmetric timing, observed and unknown RTT inputs, varied armor, history depths 0, 20 and 40, and 1-, 2- and 3-press configurations. Invalid submissions are checked without consuming an input. A correctness-only, 512-arena exercise validates batch shape and action routing through both player frontiers.
- The isolated archive probes condition on recorded click, movement or damage-handler inputs. Across 81 controlled server hits and attempts, acceptance, health, resistance and retained server motion match. All 48 S12 vectors match in wire units. Across 127 scored cadence ticks, swing and attack counts match. The 22 projectile velocity/application windows match the Python movement result, with up to 0.00000501 blocks position error and 0.00000531 blocks/tick velocity error against the five-decimal live recorder. The block-hit control reproduces the existing Python results over 1,513 focused ticks, including three autonomous input-order discrepancies around unobserved use interruption and nine end-of-tick block-state differences.
- The archived Max/Fixed capture also exercises criticals and armor. Native and Python agree on all 1,608 observed damage-handler inputs, including 504 critical-eligible attacks and 369 modeled accepted sprint attacks. All 506 emitted S12 vectors match. The shared model predicts three extra acceptances outside active rounds at sequences 89466, 107588 and 107622. The round manager disables PvP there. The largest resulting health error is 2.4 HP. These observations are kept in the report.
- Archive probes supply recorded boundary state to a single kernel at a time. The randomized duels run from initial conditions and independent input schedules, with no live state injected.

Reproduce the checks from this worktree with the training Python environment on `PATH`.

```bash
bash test.sh
python -B -c 'from physics.native_event_wave import build; build("out/wave-combat.so")'
python -B -m physics.native_combat_replay out/wave-combat.so \
  ../SwordBot/recordings/duel.wz4A5P1Z ../SwordBot/recordings/duel.YPgQMlFD \
  ../SwordBot/recordings/duel.azAh6k3q ../SwordBot/recordings/managed-max-fixed \
  ../SwordBot-rollout-mp/recordings/click-burst.b1h7mu78 \
  ../SwordBot-rollout-mp/recordings/click-burst.8f4ugalf \
  --block-control ../SwordBot/recordings/duel.azAh6k3q
```

The tracker replay also matches Python across 9,313 recorded receiver ticks and 556 pose and head receipts.

The native ABI is version 4. Rebuild old shared libraries. Python remains the authoritative simulator and the production collector still uses it. Native support is limited to the existing flat-ground Survival duel, with configured unenchanted armor, unobstructed server visibility and no managed-round PvP transitions. End-to-end collector adoption and throughput comparisons remain pending. The next useful measurement is total PPO interactions per second at progressively wider batch sizes, including scheduling, inference, collection and optimization.
