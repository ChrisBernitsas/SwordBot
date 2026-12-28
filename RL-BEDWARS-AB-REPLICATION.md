# Feed-forward A/B league replication

Both actors initialize from frozen quarter-rate D at seed 55261. A keeps the independent action heads and B uses the zero-initialized conditional adapters. Both use the same visible history, full action schema, balanced PPO, privileged critic, selective B-73907 retention, terminal-only reward, quarter-rate actor optimizer, and existing opponent sampler. The three new training seeds are 81263, 85009 and 89741. Each matched update has 48 completed duels per arm using eight workers. Episode duration can change the realized tick count.

The primary comparison is **nominal sampled reciprocal direct score** on new development seeds. The five archived learned opponents are B-73907, V3, the approach specialist, and the frozen A-71437 and D-69161 endpoints of the prior architecture pilot. The last two were absent from training. Their checkpoint hashes are pinned. Each endpoint plays 192 bouts per policy role, rival and inference mode. Swapping roles balances the two policies' starting conditions and sampling streams. Both physical player slots appear in each layout. Greedy direct play, outcomes against each individual rival, and scripted retention are secondary. Saved evaluation rows preserve timeouts. Direct display uses half credit for a timeout and training still scores it as a loss.

## Competitive gate, set before the run

Advance B only if sampled direct score improves by at least **2 percentage points** over A, with a paired scenario bootstrap interval wholly above zero and gains on at least **two of three training seeds**. B must also have a nonnegative pooled change versus A against the two unseen archived opponents and a nonnegative overall change versus frozen quarter-rate D. Scripted results are used to assess retention and never substitute for the direct requirement.

The full endpoint uses new bank seeds distinct from the sealed promotion holdout. The midpoint uses fixed subsets of those development cases. Learning-curve points are diagnostic and do not select an endpoint.

## Results

The offline run finished in **16m31s**. All six actors completed 100 updates, for 28,800 training duels and 2,912,751 simulator ticks. The run scored 42,432 evaluation bouts and saved 60 checkpoints. Initial A/B likelihood parity was within 0.00000310 and the maximum rollout-to-learner discrepancy across 600 updates was 0.00000859. Minibatch sizes differed by at most one valid decision. All archived inputs retained their original checkpoint hashes.

### Direct score and retention

| Policy | Sampled direct | Greedy direct | Sampled scripted wins | Greedy scripted wins | Sampled close retention | Greedy close retention |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Frozen quarter-rate D | 51.25% | 51.25% | 80.21% | 81.60% | 87.50% | 86.11% |
| A · independent | 50.38% | 49.38% | 78.94% | 79.28% | 86.57% | 84.95% |
| B · autoregressive | 49.67% | 50.17% | 79.28% | 80.44% | 85.42% | 87.50% |

The frozen initializer played 1,920 direct bouts per mode. Each fitted arm pooled 5,760. Scripted win rates count timeouts as non-wins. On crossed sampled scripts B won 73.15%, versus 71.30% for A and 72.92% for the initializer. B's sampled close retention fell 2.08 points versus the initializer and moved in the same direction on all three seeds. B's greedy close gain over A was 2.55 points, with a paired interval from +0.46 to +4.86. That gain did not transfer consistently to archived direct opponents.

| Archived rival | Sampled A | Sampled B | Greedy A | Greedy B |
| --- | ---: | ---: | ---: | ---: |
| Frozen B-73907 | 50.26% | 47.92% | 48.61% | 49.65% |
| Frozen V3 | 50.09% | 51.56% | 53.30% | 52.60% |
| Frozen approach specialist | 50.35% | 49.13% | 46.53% | 47.22% |
| Prior independent A-71437 | 50.17% | 49.05% | 48.26% | 50.35% |
| Prior recurrent AR D-69161 | 51.04% | 50.69% | 50.17% | 51.04% |

**The competitive gate failed.** In nominal sampling, B minus A was **−0.71 points** with a paired 95% interval of **−1.88 to +0.49**. Seed results were −0.47, −1.15 and −0.52. Against the two learned rivals absent from training, the pooled difference was −0.74 points (−2.60 to +1.17). B also fell 1.58 points below the initializer (−3.40 to +0.05). B's greedy direct score rose 0.80 points over A (−0.10 to +1.81), while both arms remained below the initializer. The intervals resample matched scenario seeds and retain the three training seeds, both role orientations and both physical seats.

### Learning curves and throughput

The table uses the **same** midpoint cases at all three checkpoints, including the endpoint. Each trained checkpoint has 480 direct and 144 scripted monitor duels per inference mode, pooled across three seeds. Scores in this table give half credit to a timeout in both panels.

| Checkpoint | A sampled direct | B sampled direct | A greedy direct | B greedy direct | A sampled scripted | B sampled scripted |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Frozen initialization | 51.88% | 51.88% | 50.83% | 50.83% | 79.17% | 79.17% |
| Update 50 | 50.21% | 52.01% | 50.42% | 50.69% | 78.24% | 78.47% |
| Update 100 | 51.39% | 49.86% | 50.56% | 51.11% | 75.93% | 78.94% |

Training win rates across consecutive 20-update windows were 56.7%, 57.8%, 57.3%, 56.3% and 56.7% for A, and 56.7%, 56.8%, 57.5%, 56.0% and 56.4% for B. These include changing current-policy opponents and measure training outcomes. The brief B lead on the small sampled direct panel did not persist to the endpoint.

A collected and optimized **9,389 simulator ticks/s**, versus **7,967** for B, a 15.1% reduction. A used 126 seconds for collection and 29 for PPO, compared with 149 and 33 for B. These rates exclude evaluation. Endpoint KL to the common frozen initializer was .038/.014/.071 nats for A and .015/.061/.080 for B. The measured changes in policy and the flat training curves do not support continuing to tune the conditional actor.

## Next proposed experiment

Use the independent feed-forward actor and keep the same client-visible controls, bounded privileged critic, terminal reward, opponent mixture, and quarter-rate optimizer. The scientific outcomes are archived-opponent gains and strategic diversity. Use close rehearsal retention as a floor.

1. **Separate credit horizon from critic fitting.** Run three arms with actor GAE lambda .95, .99, and Monte Carlo advantages. Hold the critic's target-generation rule fixed at its current .95 across all arms, alongside its architecture, optimizer, and initialization. With gamma 1, the MC actor advantage is the realized terminal return minus the decision-time baseline. Existing timeout handling stays intact. Use two or more matched seed pairs, 48 bouts per update, and a common cap of 100 updates per arm. On shared frozen rollouts, check the advantage distributions by time-to-terminal, critic error, split-rollout gradient agreement and the fraction of normalized actor signal attributable to long, stalled episodes. Then compare actual cross-play gains on new archived-policy scenarios with an independent final bank left sealed.
2. **Test independently initialized peers with the selected estimator.** Hold each focal initialization fixed across conditions. Compare self-play against its own snapshot, an independently updated peer starting from the same initialization, and an independently initialized and updated peer. Use two independent weight initializations with the same architecture and a shared bounded warm-up protocol that clears the same minimum strength checks before entering the experiment. Treat each initialization as focal in a mirrored pairing so strength or side does not determine the result. The peer fills the existing 25% current-policy share and uses a frozen snapshot for every collection interval. Match learner and peer interactions across conditions, and hold other opponent shares fixed. Count peer collection in the compute budget.
3. **Measure diversity at comparable strength.** Report role-swapped cross-play against both independently initialized populations, archived strategies and unseen scripts. Track distinct win-profile patterns, whether weaknesses are exploitable across populations, worst-stratum outcomes, and differences in pursuit, block use, jump, sprint and attack timing. Require gains against frozen external opponents together with distinct matchup profiles before extending the run. Mutual self-play score and increased action entropy alone cannot demonstrate productive diversity.

The credit-estimator and independent-peer comparisons remain proposals. This run authorizes no further architecture tuning or training.

## Reproduce and inspect

```sh
../SwordBot/out/rl-venv/bin/python -B -m learning.league_architecture_pilot \
  --replicate-ab --probe out/critic-probe-independent-v1 \
  --output out/league-ab-replication-reproduction --updates 100 --seconds 1170
python3 out/league-ab-replication-v1/summarize.py out/league-ab-replication-v1
```

All 198 tests passed. Raw scores, learning curves, scenario logs and all models are in `out/league-ab-replication-v1`. Earlier models and the sealed final promotion holdout were preserved.
