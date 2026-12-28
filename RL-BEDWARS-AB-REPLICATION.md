# Feed-forward A/B league replication

Both actors initialize from frozen quarter-rate D at seed 55261. A keeps the independent action heads and B uses the zero-initialized conditional adapters. Both use the same visible history, full action schema, balanced PPO, privileged critic, selective B-73907 retention, terminal-only reward, quarter-rate actor optimizer, and existing opponent sampler. The three new training seeds are 81263, 85009 and 89741. Each matched update has 48 completed duels per arm using eight workers. Episode duration can change the realized tick count.

The primary comparison is **nominal sampled reciprocal direct score** on new development seeds. The five archived learned opponents are B-73907, V3, the approach specialist, and the frozen A-71437 and D-69161 endpoints of the prior architecture pilot. The last two were absent from training. Their checkpoint hashes are pinned. Each endpoint plays 192 bouts per policy role, rival and inference mode. Swapping roles balances the two policies' starting conditions and sampling streams. Both physical player slots appear in each layout. Greedy direct play, outcomes against each individual rival, and scripted retention are secondary. Saved evaluation rows preserve timeouts. Direct display uses half credit for a timeout and training still scores it as a loss.

## Competitive gate, set before the run

Advance B only if sampled direct score improves by at least **2 percentage points** over A, with a paired scenario bootstrap interval wholly above zero and gains on at least **two of three training seeds**. B must also have a nonnegative pooled change versus A against the two unseen archived opponents and a nonnegative overall change versus frozen quarter-rate D. Scripted results are used to assess retention and never substitute for the direct requirement.

The full endpoint uses new bank seeds distinct from the sealed promotion holdout. The midpoint uses fixed subsets of those development cases. Learning-curve points are diagnostic and do not select an endpoint.
