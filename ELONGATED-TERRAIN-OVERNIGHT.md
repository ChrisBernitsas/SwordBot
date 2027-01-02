# Elongated-terrain overnight league

The offline resident launcher restores A-low245 and B-low245 from the full
iteration-245 bundle of `out/terrain-cps-wide-p1`. It preserves both actors,
privileged critics, optimizers, lineage counters and inherited historical
archive. Vanilla physics, synchronized blocking and unbreakable swords remain
enabled. The observation schema stays at radius two.

CPS assignments are independent and integer-uniform within each band.
The weights for 1–3, 4–7, 8–11, 12–19, 20–29 and 30 CPS are
5%, 20%, 25%, 30%, 15% and 5%. Both players keep independent latency and
clock sampling. The opponent split is 55% current self or peer, 20% historical,
5% specialists, 10% scripted and 10% flat close rehearsal. P4 keeps its weight
of three in the scripted draw, and the non-rehearsal administrative limit
remains 1,800 server ticks. All existing action heads and the terminal PPO
objective are retained.

| Terrain share among non-rehearsal bouts | Stage 1 | Stage 2 | Stage 3 |
| --- | ---: | ---: | ---: |
| Bounded flat courts | 60% | 55% | 50% |
| Centered platforms | 10% | 10% | 10% |
| Elongated elevated platforms | 10% | 10% | 10% |
| Contested platform edges | 15% | 15% | 15% |
| Wide bridges | 5% | 5% | 5% |
| Wide ledges | 0% | 5% | 5% |
| Two- and three-block bridges | 0% | 0% | 5% |

Elevated training platforms include 12 × 60, 10 × 48, 16 × 40 and 8 × 32.
Their height, orientation, player edge margins and longitudinal separation
vary deterministically across arenas. A fall below two blocks under the
fighting surface eliminates the player. This is a simulator bout rule with
vanilla travel above the cutoff. Narrower bridges also use an early cutoff.
The elongated working-development bank uses other dimensions.

## Pilot and decisions

The launcher first evaluates the initializers, then collects exactly
**30,001,152 additional decisions per lineage** in 611 PPO updates. The
last pilot fragment is 12 decisions per arena. Each lineage is assessed
on its own changes from initialization. Further reviews occur every
37,748,736 decisions on the active lineage schedule. The first pilot
review decides whether each lineage may continue. A stopped lineage retains
its checkpoint and remains available as a frozen opponent for the other.

Each complete review uses 12 paired seeds across four opponents and mirrored
seats, giving 96 sampled bouts per flat CPS cap at 6, 12 and 30, and 96 per
terrain course at 12 CPS. The wide bridge has an additional 30-CPS cell.
Working bouts use the existing 480-tick evaluation limit for matched comparisons.
The panel crosses kits, including Protection IV, and asymmetric latency.
It measures contested-edge melee and terrain positioning, damage per click,
and reach recovery against four styles of non-reentering retreaters at 6
and 30 CPS. It separately runs calibrated single and repeated velocity
probes with idle and inward controls. Synthetic impulses and actual melee
are reported separately. The matched bank is reused for working decisions.
It is separate from the sealed promotion holdout.

Pilot continuation requires flat retention, 30-CPS flat loss of at most five
percentage points, the platform/elongated/bridge positioning checks,
pursuit reach loss of at most eight percentage points, damage per tap of at
least 90% of baseline, and contested score loss of at most 7.5 points.
The positioning checks allow at most 10% void exits without a recently applied
melee impulse and 7.5 points of score loss on each course. A lineage must
also either meet all advancement checks or show a minimum improvement in
positioning, pursuit, efficiency, knockback recovery or combat score.
The exact thresholds are in [the gate implementation](learning/elongated_overnight.py).

Stage advancement requires two successive passing reviews. In addition to the
pilot guardrails, both qualifying impulse probes require at least 24 eligible
cases and 60% recovery. Contested melee requires at least 24 repeated outward
knockback cases and 65% survival. The 30-CPS wide bridge must also pass
positioning and score retention. Ledge performance is checked before adding
narrower bridges. A lineage below advancement thresholds stays at its current
stage. Four consecutive reviews without a one-point improvement in the working
quality measure stop that lineage. Stage advancement resets the stagnation
counter. The run ends when both lineages stop or the eight-hour deadline
arrives. Gate failures and best checkpoints are recorded separately for A and B.

## Terminal commands

```bash
cd "$HOME/Desktop/Bedwars AI/SwordBot-terrain-fall"
RUN="out/elongated-terrain-overnight-$(date +%Y%m%d-%H%M%S)"

# Verify source bundles, archives and native library, and print the plan.
bash scripts/elongated-terrain-overnight.sh preview "$RUN"

# Launch only when ready.
( set -o noclobber; nohup caffeinate -i bash scripts/elongated-terrain-overnight.sh \
    launch "$RUN" > "${RUN}.launch.log" 2>&1 < /dev/null ) &

# Monitor or inspect the launch log. Keep the RUN value for a new Terminal.
bash scripts/elongated-terrain-overnight.sh monitor "$RUN"
tail -f "${RUN}.launch.log"

# Request a graceful stop and summarize the saved results.
bash scripts/elongated-terrain-overnight.sh stop "$RUN"
bash scripts/elongated-terrain-overnight.sh summary "$RUN"
```

At the previous continuation's active rate the 30M pilot needs about
25 minutes of collection and PPO. Allow roughly 35–60 minutes including
the two working evaluations. This is an estimate from earlier throughput.
The eight-hour cap includes setup and working evaluations. The deadline and
STOP are checked between updates and groups of evaluation tasks. The trainer
finishes the current group and writes the final atomic bundle before exiting.

Full bundles are saved every 64 updates and at each gate and clean exit.
After stopping, resume into a fresh directory by passing the previous run
as the third argument to `preview` or `launch`.

```bash
NEXT="${RUN}-resume"
bash scripts/elongated-terrain-overnight.sh preview "$NEXT" "$RUN"
( set -o noclobber; nohup caffeinate -i bash scripts/elongated-terrain-overnight.sh \
    launch "$NEXT" "$RUN" > "${NEXT}.launch.log" 2>&1 < /dev/null ) &
```

The saved elapsed time
counts against the same eight-hour allowance. The bundle restores the stages,
gate counters, best checkpoint index, pending gate boundary and learner states.
Native in-flight arena queues restart with fresh deterministic segment seeds.
If interrupted unexpectedly, progress since the last atomic bundle is
uncommitted and may be replayed. Keep the previous run directory for its
baseline, archive, and evaluation logs. The final bundle can be continued with
a separately chosen future training budget.

## Subsequent observation milestone

The multiscale design remains separate. Preserve the radius-two tensor and
checkpoint interface, then prototype a versioned, client-visible terrain
summary with own and last-observed opponent support, edges and elevation
at larger radii. Compare Python, native and Java encoding and checkpoint
migration before using it in training. See
[the observation proposal](CHECKPOINT-BEHAVIOR-AND-TERRAIN.md).

## Verification

The launcher preview verified the selected bundle, native library and all 682
inherited historical snapshot paths. The Java checks and 312 Python regressions
passed, including elevated Python/native cutoff parity, independent gate
decisions and recovery of a periodic bundle after an interrupted write.
Read-only fixture rollouts exercised both seats on flat, elongated, edge,
ledge and narrow courses, as well as pursuit and a repeated-impulse probe.
The overnight training and its full working panel have yet to run.
