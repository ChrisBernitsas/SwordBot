# Bounded terrain and CPS continuation

The launcher restores both actors, privileged critics, optimizer states and
saved counters from iteration 245 of `out/terrain-cps-wide-p1`. It preserves
the inherited historical population and starts fresh deterministic native arena
queues for the new segment. The target is **30,001,152 additional learner
decisions per lineage** over 611 updates, including a shorter final fragment.

| Setting | A | B |
| --- | --- | --- |
| Stage | 1 | 2 |
| Bounded flat / centered platform / contested edge / wide bridge / wide ledge | 70 / 10 / 15 / 5 / 0 | 65 / 10 / 15 / 5 / 5 |
| Flat rehearsal, outside the above mix | 10% | 10% |

B's ledges use a raised landing and the existing 4–6 block wide crossings.
The terrain mix remains fixed for each lineage during this bounded run.
The final review reports whether each lineage qualifies for further progression
independently. Narrow bridges and irregular layouts stay out of this run.

Both players draw independent integer cap assignments using the tested
lower-CPS distribution. The CPS bands 1–3, 4–7, 8–11, 12–19, 20–29 and
30 receive 5%, 20%, 25%, 30%, 15% and 5% respectively. All validated
controls, 3 presses per client tick, the rolling CPS window, native resident
PPO, equipment and asymmetric latency sampling remain available. P4 retains
its scripted weight of 3 and the longer 1,800-tick administrative limit
in non-rehearsal training. The pilot's 10% flat rehearsal and its terminal
rules are preserved. Vanilla mechanics, unbreakable equipment, and corrected
blocking synchronization remain enabled.

The trainer saves full bundles every 64 updates, at initialization and on
exit. Working evaluations run at initialization, 192, 384, 576 and the
final update. The working panel uses sampled and greedy policies and the
existing 6/12/30-CPS protocol. The final review controls both sides'
caps and runs 192 sampled bouts per fixed cell against A223, B223,
PracticeHacker P4 and HumanReentryLive. It includes all eight established
symmetric flat caps, the established asymmetric pairs in both directions,
crossed Protection IV equipment and RTT, and platforms, contested edges,
wide bridges and wide ledges at 6/12/30 CPS. Simulated auxiliary impulse
probes are recorded separately from the contested-melee recovery criterion.
The review compares each endpoint to its initializer, plus the earlier
contested endpoint for A's bridge retention and the legacy-CPS endpoint for B.
It records voids, pursuit, re-entry, combos, damage overrides, damage and
accepted hits per tap, and far actions. It writes independent A/B checks
without promoting either model or reading the sealed promotion holdout.

At the latest measured throughput, the training budget is about 25 minutes
active, with roughly 35–55 minutes total including development evaluations.
The training process has a 70-minute fallback wall-clock cap. Collection
and PPO wall durations are logged each round. Every 32 updates it also logs
per-shard native, inference and dispatch timings, peak worker RSS, and
sampled PPO preparation, forward, backward and optimizer timings. Worker
seconds are summed across parallel processes.

## Terminal commands

```bash
cd "$HOME/Desktop/Bedwars AI/SwordBot-terrain-fall"
RUN=out/terrain-cps-continuation-30m

# Validate paths and print the configuration. Creates no training directory.
bash scripts/terrain-cps-continuation.sh preview "$RUN"

# Start the trainer and its automatic final review in the background.
( set -o noclobber; nohup caffeinate -i bash scripts/terrain-cps-continuation.sh \
    launch "$RUN" > "${RUN}.launch.log" 2>&1 < /dev/null ) &

# Show both lineages, latest checkpoint, recent scores and evaluation status.
bash scripts/terrain-cps-continuation.sh status "$RUN"
tail -f "${RUN}.launch.log"

# Request a clean final checkpoint and stop after the current update.
bash scripts/terrain-cps-continuation.sh stop "$RUN"

# Summarize the saved run and its throughput profile.
bash scripts/terrain-cps-continuation.sh summary "$RUN"
```

After a graceful stop, the trainer saves a resumable bundle and skips
automatic final assessment. Run `bash scripts/terrain-cps-continuation.sh
review "$RUN"` to assess that saved cut. If a review was interrupted, keep
its partial `development` directory under a fresh name before rerunning the
review. While final assessment is running, its progress is reported as
recorded bouts. The terminal summary shows each lineage's final gate
outcome when `development/retention.json` is available. Full per-bout
records, breakdowns, and matched comparisons are kept beside it.
