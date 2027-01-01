# Staged terrain overnight run

## Independent checkpoint comparison

The fresh development bank contains 4,608 sampled duels and 2,304 impulse
probes including idle and inward controls. Each row has 192 bouts at each
flat CPS cap and 192 platform bouts at 12 CPS. The same seeds, seat swaps,
four opponents (A223, B223, P4, HumanReentryLive), equipment and asymmetric
delays apply to each checkpoint. Platform shapes were 12×17, 19×13 and 16×16.
The bank differs from both earlier Stage 1 banks and the overnight gate bank.
The final promotion holdout stays sealed.

Entries under CPS and platform are wins–losses–draws–timeouts. Flat retention
uses half credit for draws and timeouts. Recovery is the number of calibrated
cases recovered by the policy. The two-impulse probe is an isolated diagnostic
with a second identical outward velocity update 10 server ticks after the
first is queued. It goes through the inbound FIFO. It exercises the timing and
redirection response without relying on a second combat hit occurring. Platform
duels retain all attacks and ordinary melee handling.

| Checkpoint | Flat 6 CPS | Flat 12 CPS | Flat 30 CPS | Low-CPS delta | Platform | Own void / no recent impulse | Single recovery | Two-impulse recovery |
|---|---|---|---|---:|---|---:|---:|---:|
| A-q2 | 142–50–0–0 | 144–48–0–0 | 130–61–0–1 | — | 152–39–1–0 | 24 / 8 | 44/72 | 22/56 |
| A Stage 1 midpoint 128 | 139–53–0–0 | 138–54–0–0 | 131–61–0–0 | −2.34 pp | 134–57–1–0 | 32 / 8 | 35/72 | 14/56 |
| A Stage 1 endpoint 245 | 147–45–0–0 | 139–53–0–0 | 130–62–0–0 | +0.00 pp | 141–51–0–0 | 24 / 6 | 45/72 | 28/56 |
| B-final | 151–41–0–0 | 145–47–0–0 | 142–50–0–0 | — | 161–31–0–0 | 9 / 1 | 48/72 | 18/56 |
| B Stage 1 midpoint 128 | 144–48–0–0 | 134–58–0–0 | 131–61–0–0 | −4.69 pp | 137–55–0–0 | 32 / 6 | 44/72 | 16/56 |
| B Stage 1 endpoint 245 | 142–50–0–0 | 140–52–0–0 | 134–58–0–0 | −3.65 pp | 145–47–0–0 | 28 / 7 | 49/72 | 18/56 |

All four candidates pass retention on this larger bank. A endpoint matches
A-q2 at pooled low CPS, unlike the prior smaller bank. Its repeat recovery
improves by six cases and it gives up 5.99 pp of platform score. Continue
**A endpoint 245**. For B, keep **B-final** from the full Stage 0 starting
bundle. The B endpoint gained one single recovery, drew even on repeat
recovery and gave up 16 platform wins. This selects independent full states,
including each actor, critic and both optimizers. No model was overwritten.
Neither lineage currently meets the 60% two-impulse gate.

Raw comparisons are in `out/stage1-overnight-comparison`. To reproduce, run
`../SwordBot/out/rl-venv/bin/python -B -m learning.combat_stage1_review out/next-combat-stage0 out/NEW --stage1 out/next-combat-stage1 --comparison --pairs 24 --workers 6`.

## Overnight schedule and gates

The eight-hour cap uses the current run's monotonic wall clock. The
2,999,998,464 additional decisions per lineage ceiling is nonbinding at
measured performance. Width 1,536, fragment length 32, six resident shards
and four learner threads match the Stage 1 pilot. The two lineages retain
the inherited PPO settings. All stages use vanilla coefficients,
unbreakable swords, corrected blocking synchronization, variable equipment,
asymmetric directional delays, and the established variable CPS distribution
(50% at 30, 30% at 12–29, 20% at 4–11). The initial opponent mix is 55%
current self-play, 20% historical, 5% specialist, 10% scripted and 10%
flat-ground rehearsal. Rehearsal stays on flat ground at all stages.

| Stage | Layout mix within non-rehearsal bouts |
|---|---|
| 1 | 90% bounded flats, 10% wide platforms |
| 2 | 80% bounded flats, 7% wide platforms, 8% bridges, 5% raised ledges |
| 3 | 65% bounded flats, 8% wide platforms, 9% bridges, 6% ledges, 6% walls, 6% irregular |

Begin Stage 1. Evaluate after 15 minutes, then 45 minutes after each completed
review. Two consecutive complete passes by **both lineages** on the fixed
development bank are required to progress by one stage. Each review uses
paired seeds and both player slots. It requires:

- Flat sampled retention against the corresponding frozen original at 6,
  12 and 30 CPS. Pooled low-CPS score can drop at most 5 pp, any individual
  cap 8⅓ pp, and any rival pooled over low CPS 25 pp.
- At least 60% recovery on both the single and two-impulse panels, with at
  least 24 calibrated cases in each. Cases qualify when idle falls and the
  inward reference survives with five grounded ticks. In platform duels,
  at most 5% own voids without a recent applied velocity update and loss of
  at most 8⅓ pp of score against the original across at least 96 bouts.
- In Stage 2, add separate 96-bout bridge and ledge gates. Each requires
  at least 45% competitive score and at most 15% own voids without a recent
  applied velocity update. In Stage 3, monitor the same metrics on wall
  and irregular layouts too.

The two-impulse panel is a controlled proxy for repeated edge pressure.
The full-combat platform panel and the no-recent-impulse void measure have
different failure modes. An older hit, collision or opponent positioning
can contribute to the latter. Two passes use different checkpoints on the
same bank, and this gate establishes readiness to expand the curriculum.
Final promotion still needs the separate holdout.

A failed gate keeps the current stage and raises rehearsal by five
percentage points, up to 20%, drawing exclusively from current self-play.
Five consecutive reviews without progress in the number of passed checks
or a one-point increase in the aggregate score at the same check count
end the run. Advancement starts a fresh stagnation window. A stage or
rehearsal change rebuilds arena queues with a distinct seeded stream and
retains both learners, optimizer states and historical checkpoints.
Checkpoints are atomic every 256 updates, immediately around gate decisions,
and at graceful stop. The best-development index keeps a separate full
checkpoint pointer per stage and lineage. The source runs and periodic
bundles remain intact. The gate schedule is for this standalone run.
Restarting from a saved bundle rebuilds resident queues.

Previous Stage 1 measured 51k combined active learner decisions/s and 37k
including evaluations and checkpointing. At that wall rate, an eight-hour
run would yield roughly 538M additional decisions per lineage. Several
terrain reviews or an early stagnation stop can lower that total.

## Commands

Run from the terrain worktree. Preview loads the selected bundles, native
library and fixed reference files, then exits without starting the trainer.
Use a new output directory for each approved launch.

```sh
cd "$HOME/Desktop/Bedwars AI/SwordBot-terrain-fall"
RUN="out/terrain-overnight-$(date +%Y%m%d-%H%M%S)"
bash scripts/terrain-overnight.sh preview "$RUN"
```

After approval, use the same Terminal and `RUN` value.

```sh
nohup bash scripts/terrain-overnight.sh launch "$RUN" > "$RUN.launch.log" 2>&1 &
echo "$RUN  launcher PID $!"
```

```sh
bash scripts/terrain-overnight.sh status "$RUN"
tail -f "$RUN.launch.log"
bash scripts/terrain-overnight.sh stop "$RUN"
```

The status command shows the current stage, rehearsal, throughput, per-lineage
counters, most recent complete gate and latest checkpoint. The STOP file
allows the current update or batch of evaluation tasks to complete. Wait for
`Finished (stop)` in status before leaving the process. The eight-hour cap
uses the same clean exit path and reports `Finished (time)`.

Validation covered a no-write launch preview, full repository regression,
targeted gate state tests, independent Python evaluation, and the tiny
mixed-source native sharded PPO/resume preflight. No overnight run was launched.
