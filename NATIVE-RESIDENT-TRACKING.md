# Resident tracking, targeting and spatial observations

The [resident combat follow-up](NATIVE-RESIDENT-COMBAT.md) adds the complete flat-ground combat path and V2 policy batches. This document records the earlier milestone.

The opt-in offline C++ event wave now retains the tracker sender and client receiver for each player. The Python scheduler and sustained training runner remain the combat reference. This work was developed in `SwordBot-native-tracker` from `4ca2056`, separate from the running training worktree.

## Scope and boundaries

- Server movement handlers update the tracked head angle and dirty flags. After ordered server handlers drain, the tracker applies the mapped position and rotation thresholds, ground-change absolute updates, two-tick cadence, 60-tick refresh and forced absolute age. Sender and receiver coordinate bases are separate, including the sub-threshold absolute case.
- Tracker pose, head and sprint/sneak flags share an ordered inbound packet queue per receiver. Each lane can take a constant delay or pre-seeded delay samples. Delivery and application remain separate, including frames with zero logical ticks and multiple catch-up ticks. Received ground and head apply immediately at the frame boundary. Interpolation advances once per logical client tick, after processing input. Existing injected S12 receipts remain diagnostic inputs with their own already-observed receipt times.
- The same compiled Survival flat-floor picker used by the standalone query kernel now works directly from the resident local eye and the applied opponent hitbox. It uses the submitted pitch and the configured stock head yaw or body-yaw profile at the action boundary. The optional trace records the resulting pick and intercept. Pick output currently supports diagnostic comparisons and the future click path.
- `ready_visible` returns the ready requests and a borrowed, contiguous N×16 double buffer in the same call, with one row per ready arena. The prefix uses visible relative position, own movement, the previous visible opponent sample, bearing, body yaw and head yaw. It uses the same v2 spatial kernel as the standalone batch. Remote pose time, flags, and prior-sample validity are in the request rows. Both buffers are borrowed until submit or close. A policy client can consume the numeric buffer without building Python per-arena feature tuples.
- Weapon and armor changes, sword use, hurt and swing state, history and click-budget encoding, click dispatch, damage, and native knockback generation remain outside this slice. The backend cannot produce complete V2 observations or native duel outcomes. The external C++ wave library must be rebuilt for the new ABI; the Python bindings detect older builds.

## Correctness checks

The deterministic differential runs the packed and interactive native paths against the same Python scenarios. The assertions cover packet payloads, sequence, generation, delivery, application ordering, local state, applied remote pose and orientation, pose application timestamps, ground/sprint/sneak flags, and targeting kind and intercept. Spatial rows match within 1e-12 absolute tolerance in the test fixtures. The scenarios include asymmetric sampled delays, both player orders, zero/multiple client steps per frame, airborne transitions, forced absolute sends, inside/outside reach and lateral controls, and rapid turns in both yaw profiles.

The archived Trial 2 receiver replay starts from one settled visible pose and applies actual inbound pose and head receipts at their recorded START boundaries. It compares native and Python receiver state after every client tick. Later recorded poses are used for scoring. The diagnostic replay does not estimate server generation or transport timing.

| Archive | Receiver ticks | Pose/head receipts | Native vs Python state | Maximum position error vs capture |
|---|---:|---:|---|---:|
| Lunar | 4,679 | 461 | Exact | 0.000006897 blocks |
| OneClient | 4,634 | 95 | Exact | 0.000006285 blocks |

The existing movement replay also matched Python for all 377 steps across 21 passive knockback trajectories and 950 steps across both active movement variants. The full regression suite passed 248 tests plus the Java bot and recorder checks.

The [original fidelity report](DUEL-FIDELITY-RESULTS.md#live-follow-up-trial-2) still applies. Lunar's body yaw and pitch can continue their prior interpolation target on a no-look packet. Both reference and native defaults implement the mapped Java behavior. Near-perfect diagnostic receipt positions do not establish free-running tracker generation or live combat parity.

## Reproduce without benchmarking

From the acceleration worktree:

```sh
PY=../SwordBot/out/rl-venv/bin/python
"$PY" -B -m unittest discover -s tests -p 'test_native_tracking_physics.py'
"$PY" -B -c 'from physics.native_event_wave import build; build("out/wave.so")'
"$PY" -B -m physics.native_tracking_replay out/wave.so \
  ../SwordBot/recordings/duel.ooCy7Gxy/lunar-main.jsonl \
  ../SwordBot/recordings/duel.ooCy7Gxy/oneclient-alt.jsonl
```

## Next native milestone

Extend the resident frontier to the full causal V2 observation row, including equipment/use, swing and local health/velocity feedback, then add attack dispatch and server admission with packet-level differential fixtures. Only after that, connect native damage and knockback and compare ordered combat events and outcomes under the same frozen policies. Once the sustained training run finishes, benchmark full PPO throughput at progressively wider arena batches and include feature transfer, worker utilization, rollout storage and the cost of learning updates. Selection should use end-to-end training throughput and learning per wall hour. No throughput benchmark was run for this slice.
