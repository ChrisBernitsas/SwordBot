# Local duel timing and latency

The later [client fidelity audit](DUEL-FIDELITY-RESULTS.md) compares the mapped default against this historical client. Use `--client-model legacy` in the scheduled reproduction commands below for this report's original behavior.

The scheduler supports independent client phases, frame polling and catch-up, a configurable server tick clock, and separate one-way link settings per player. The original direct-tick clocks and zero-delay defaults remain available for deterministic mechanics tests and the historical replay windows. No live traffic was delayed during this work.

## Timing model

- A client frame first applies its delivered packets and then runs the game ticks due on its 20 Hz accumulator. Frames with no game tick can still apply velocity and update the opponent view. A delayed frame may run several input and movement ticks at the same timestamp. The accumulator follows the 1.8.9 shape of capping elapsed frame time at one second and running at most ten catch-up ticks, discarding excess whole ticks. It uses integer time and omits vanilla's wall-clock drift correction and pause rules. The first configured frame runs one game tick.
- The server drains its delivered packet queue at each configured tick boundary, before the player tick that advances hurt resistance. The clock allows explicit intervals and bounded per-interval jitter. The server does not simulate handler execution time or CPU-dependent servicing while it drains. At an equal timestamp earlier deliveries are available to clients, clients run in ID order, and their zero-delay sends can reach the server boundary at that timestamp.
- Each player has independently configurable outbound and inbound base delays and jitter. Their base-delay sum is the nominal transport RTT, from 0 through 150 ms. Each packet samples uniform jitter in its direction, with negative results clipped to zero. Jitter can push a sample beyond the base RTT range. Per-direction FIFO may delay a packet behind an earlier packet. Packet transport sampling, FIFO wait, server queue wait and client application wait can be measured independently using event stages. The timing seed controls independent clock and connection RNG streams and leaves the physics seed under the caller's control.
- The observation API returns the player's local state and its last applied opponent view. The server snapshots opponent state at its tick boundary and sends it over the recipient's inbound link. Health, hurt and velocity use their existing server production points and the same link. Delayed observations or velocity cannot affect the client until the appropriate frame drains its inbox. The model still approximates Minecraft's tracker packets and interpolation with snapshots.

The primary mapped references are `Minecraft.runGameLoop` (scheduled tasks before the game tick loop), `Timer.updateTimer` (elapsed time and cap), and `PacketThreadUtil.checkThreadAndEnqueue` plus the server tick's scheduled task phase. The original server traces show the queue indirectly through handler order and elapsed timing. A recorder tap measures local client entry or exit at the connection, and its trace lacks an independent server network-receipt timestamp. Client tap to handler includes transport and handler wait. Server send to client tap measures a different leg. Client tap to the next recorded END is an observation marker and does not establish when the packet handler or motion step ran. No observed trace interval is interpreted as pure one-way delay or pure RTT.

## Capture and simulation comparison

Both recorded datasets are compared with a single illustrative configuration over 4,000 server ticks, seed 19. This run uses a 16 ms frame clock for A, 66 ms for B, up to 2 ms frame jitter, a 0.5% chance of a 100 ms frame stall, and up to 2 ms server interval jitter. Phases are 3 ms and 15 ms for the clients and 5 ms for the server. The configuration represents a fast and a frame-limited client. There is no per-window phase adjustment, replayed clock schedule or fitted link delay.

| Aggregate | First localhost run | Timing follow-up | Illustrative 0 ms RTT simulation |
| --- | --- | --- | --- |
| Server tick interval median / p95 (ms) | 50.03 / 53.86 | 50.02 / 54.13 | 49.98 / 51.81 |
| Lunar/A client tick interval median / p95 (ms) | 49.98 / 67.55 | 50.00 / 67.24 | 48.54 / 64.07 |
| OneClient/B client tick interval median / p95 (ms) | 66.10 / 67.11 | 65.27 / 67.12 | 65.33 / 67.75 |
| Lunar/A client intervals under 1 ms | 0.03% | 0% | 1.98% |
| OneClient/B client intervals under 1 ms | 17.72% | 6.16% | 24.56% |
| Lunar/A ticks with 0 / 2 movement handlers | 10.2% / 10.2% | 0.2% / 0.2% | 4.9% / 2.7% |
| OneClient/B ticks with 0 / 2 movement handlers | 23.4% / 23.3% | 21.9% / 18.3% | 24.6% / 24.1% |

Server distributions and report counts use the common wall-clock capture span. Client interval distributions use the entire respective client stream. Simultaneous logical ticks in one modeled frame have a zero gap. Recorder END markers also include the actual work of each tick. The simulation produces the rough median scale and distinguishes the two frame profiles. It produces too many sub-millisecond gaps and too many A stalls. The server jitter profile also has a narrower tail than either capture. A server receive clock and client frame markers would make it possible to distinguish rendering stalls from network batching and server queueing. These measurements do not justify adding delay to improve any individual replay.

In the follow-up, C03 tap-to-handler median/p95 was 34/44 ms on Lunar and 38/45 ms on OneClient. The zero-link simulation had 19.56/45.82 ms on A and 24.19/48.05 ms on B, entirely due to server queueing. The one scripted attack in this run waited 42.24 ms for the server. The target's S12 reached its link destination immediately and waited 56.64 ms for its next frame. On OneClient, the actual S12 send-to-tap median was 0.5 ms in the first run and 1 ms in the follow-up. The subsequent median time from tap to next END was 42.64 ms and 27.47 ms respectively. The simulated S12 is a single stage example, so it does not supply a simulated velocity-application distribution.

With the same clocks and seed, a 20 ms RTT link on A (15 out / 5 in) and 150 ms link on B (90 out / 60 in) moved C03 generation-to-handler medians to 37.83 and 114.64 ms. The attack still reached the same server tick. Its 42.24 ms total separated into 17.32 ms sampled transport and 24.92 ms server wait. B's S12 sample took 56.04 ms transport, 3.35 ms FIFO wait, and 64.86 ms client application wait. Its total from server generation to application was 124.25 ms. B's C03 FIFO wait reached 22.87 ms in this run. The asymmetric test used outbound jitter of 6 and 12 ms, and inbound jitter of 4 and 8 ms, for A and B respectively.

## Combat impact and verification

- In a deterministic lethal race, A wins with 0/150 ms out/in, while B wins when A's same 150 ms RTT is split 150/0. The difference comes from attack admission order.
- With the same total 60 ms RTT on the defender, putting the delay inbound lets blocking reach the server first and reduces a sword hit to 4 HP. Putting that delay outbound lets the attack precede the block and deals 7 HP.
- A delayed opponent view can retain stale position or blocking through an input tick. A delayed S12 can reach a frame that does no travel and only affect displacement on a later game tick. These timings matter for aim, closing distance, jump responses, and further hit eligibility. Burst timing can also place several attacks inside a single resistance decrement. The modeled frame stalls and missing interpolation are therefore most relevant around reach, block and resistance boundaries. The recorded Lunar focus-related release gap remains a separate input uncertainty.
- Regression tests cover clock phases, catch-up caps, multi-report server ticks, independently seeded jitter, FIFO, transport/queue/application boundaries, and observation isolation. The old 11 replay windows still produce 410/528 combined handler-order mismatches with their fixed clocks. The follow-up still produces 569/814 with the same baseline. Exact captured ordering is not a success criterion for the stochastic configurations.

## Reproduce

Run from SwordBot:

```sh
python3 -B -m physics.timing_experiment \
  --capture recordings/duel.wz4A5P1Z --capture recordings/duel.YPgQMlFD \
  --ticks 4000 --seed 19 --server-phase-ms 5 --server-jitter-ms 2 \
  --client-phase-ms 3 15 --frame-ms 16 66 --frame-jitter-ms 2 2 \
  --stall-ms 100 100 --stall-probability .005 .005
```

For the asymmetric run, use the same flags and add `--outbound-ms 15 90 --inbound-ms 5 60 --outbound-jitter-ms 6 12 --inbound-jitter-ms 4 8`. The capture comparisons are read-only. Live validation of injected latency and the simulated application phases is pending.
