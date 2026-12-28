# Critic verification and matched league PPO comparison

This follows the [PPO audit](RL-BEDWARS-PPO-AUDIT.md) at `87d3fea`. The comparison stays within the current offline, unenchanted flat-ground league. The actor architecture, controls, scenario generator, reward, scripted population, and final promotion holdout are preserved.

## Frozen-policy critic probe

Claude's local script and results in `out/critic-probe/` fit predictors on 9,600 frozen B-73907 fights, with the test split held apart by whole fight. Its principal result was that true opponent health and the health margin raised held-out outcome prediction R² from .501 to .648. Remaining time alone raised it to .541. The wrong-fight health control scored .539 with time. The reported quantity is R² from squared prediction error relative to the held-out outcome variance. It is distinct from variance-only explained variance.

The independent probe used a different scenario seed, 2,304 frozen B-73907 duels, and a whole-duel train/test split with 576 held out. Every feature was recorded at the normal learner decision boundary. The outcome was the final +1/−1 terminal label. Neither proposed privileged input uses knowledge of when a duel actually ends. Remaining time is the distance to the fixed 360-tick cap. Input tensors use pre-action server health. The separate critic receives opponent health, authoritative health margin, and remaining time alongside the actor's existing visible features. RTT, opponent identity, future inputs and damage outcomes are excluded from critic inputs.

| Critic inputs | Claude test R² | Independent test R² | Independent late decisions R² |
| --- | ---: | ---: | ---: |
| Existing B-73907 value head | .366 | .337 | −.060 |
| Fresh fit, visible only | .501 | .397 | −.113 |
| Visible + time | .541 | .434 | .123 |
| Visible + true health | .648 | .555 | .409 |
| Visible + true health + time | .650 | .546 | .464 |
| Visible + time + wrong-fight health | .539 | .422 | .064 |

The independent whole-fight bootstrap put the true-health gain over visible features at +.098 to +.217 R². Time alone had an interval of −.006 to +.082 overall and a larger measured late-fight benefit. Health plus time improved late prediction over health alone in this probe and scored slightly lower over all decisions. Late R² uses the held-out outcome variance of the whole panel in its denominator. A separate actor run is required to assess whether improved prediction translates into stronger policy updates. The comparison uses the independently fitted health-plus-time critic and does not reuse the prior probe's training artifacts or its test cases as a promotion gate.

## Implementation and study design

- **A** reproduces the previous padded, chunked PPO update. **B** shuffles valid feed-forward decisions into nearly equal-size minibatches, with the same number of optimizer steps as A for any fixed rollout. Batch sizes differ by at most one. Shuffling happens after full-trajectory GAE. The corrected path explicitly requires a feed-forward policy. The legacy path remains available for reproduction and for recurrent models.
- **C** adds the independently pretrained bounded critic and its own Adam optimizer. Privileged features are optional rollout side data. They are neither serialized in actor snapshots nor passed to actor or rival inference. Frozen critic values supply GAE for the full rollout before either network updates. PPO's value loss updates the separate critic without updating the actor's encoder or dormant value head. The bounded scalar keeps value predictions in the terminal objective's support.
- **D** adds a .03 selective forward KL toward frozen B-73907. The term applies on ordinary close-rehearsal states within four client-observed blocks and to the seven legacy action heads where B-73907's top action has at least .80 probability. Sneak and right-click remain fully selectable and receive no direct retention loss. The term applies to policy probabilities without imposing any executed action.
- Each seed and condition starts from the same SHA-verified B-73907 actor and reset Adam state. At every matched update, all four arms use the same seeded assignments for side, kit, initial health, latency, starting distance, and opponent identity. Each arm uses its own frozen current-policy rival for the 25% self-play share. The historical pool and weights follow the existing pre-refresh league. The trial ends at or before the first historical refresh after update 300.
- PPO keeps gamma 1, GAE .95, actor learning rate `3e-5`, three epochs, clip .2, entropy .004, and global actor gradient clipping .5. Each update uses 48 complete duels with eight workers. The comparison uses two fresh training seeds, 33013 and 39727. Saved diagnostics report on-policy critic RMSE and R² against terminal outcomes, joint and per-head KL from initialization on a fixed frozen-policy observation bank, and cosine similarity between policy gradients computed on two disjoint halves of each diagnostic rollout. Gradient cosine measures agreement between finite samples. It does not measure distance to the true gradient.
- The baseline and endpoint use a fresh 864-duel development panel per mode, with 96 duels per close anchor and distinct seeded starts from the earlier audits. Evaluation reads the frozen actor through its original visible observation path. Completed checkpoints, full per-duel summaries and intermediate diagnostics stay local.

## Reproduce

Run from the rollout worktree with fresh output directories.

```sh
../SwordBot/out/rl-venv/bin/python -B -m learning.league_critic_probe \
  --output out/critic-probe-reproduction
../SwordBot/out/rl-venv/bin/python -B -m learning.league_ppo_comparison \
  --probe out/critic-probe-reproduction --output out/league-ppo-reproduction \
  --updates 300 --seconds 1740
```

## Results

The comparison finished normally in **23m36s**, after 300 updates per arm and seed, 115,200 training duels, and 11,914,869 simulator ticks. Independent probe collection and fitting took another 26 seconds. All 96 new periodic checkpoints were retained. There were 22,464 development evaluation duels across the initial, intermediate, and endpoint panels.

| Arm | Greedy wins | Sampled wins | Greedy close wins | Sampled close wins | Sampled wins at ≥4 armor-point deficit | Greedy / sampled timeouts |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Frozen B-73907 | 76.6% | 80.8% | 80.6% | 89.6% | 46.3% | 0.0% / 1.4% |
| A · Existing | 75.1% | 74.8% | 81.3% | 83.3% | 38.4% | 0.2% / 2.4% |
| B · Balanced | 71.9% | 69.3% | 75.7% | 71.5% | 35.4% | 0.5% / 3.0% |
| C · B + critic | 77.8% | 75.1% | 84.4% | 85.1% | 34.1% | 0.0% / 1.5% |
| D · C + retention | **80.6%** | **75.7%** | **90.6%** | **86.1%** | 37.2% | 0.0% / 2.3% |

Endpoint figures pool the two training seeds. Each fitted policy played 864 duels per mode, with 288 close anchors and 164 four-or-more-point armor deficits. B-73907 played the same bank once. Its sampled HP margin was +5.97 versus +4.69, +4.08, +4.23 and +4.62 for A through D.

| Arm | Update 100 greedy / sampled | Update 200 greedy / sampled | Update 300 greedy / sampled |
| --- | ---: | ---: | ---: |
| A | 72.2% / 72.2% | 72.7% / 75.0% | 75.1% / 74.8% |
| B | 73.1% / 73.6% | 72.7% / 74.5% | 71.9% / 69.3% |
| C | 75.5% / 75.5% | 71.3% / 71.3% | 77.8% / 75.1% |
| D | 75.5% / 75.0% | 75.9% / 71.8% | 80.6% / 75.7% |

The intermediate panels have 216 duels per mode. The initializer's subset scores were 72.2% greedy and 75.0% sampled. Raw changes between 200 and 300 reflect both checkpoint progression and the larger endpoint panel.

- **Balanced batches solved the weighting defect.** The largest observed sampled max/min valid-decision count ratio was 49.85 for A and about 1.001 for B–D. B lost 8.1 and 2.8 sampled points relative to A across the two seeds, a pooled −5.4 points. The paired mirrored-scenario bootstrap interval was −8.3 to −2.5 points. Balanced weighting alone was insufficient at the original learning rate and step count.
- **The privileged critic improved calibration and recovered performance relative to B.** C gained 7.9 and 3.7 sampled points across the two seeds, a pooled +5.8 points (paired interval +2.8 to +8.8). Sampled close retention rose 13.5 pooled points. C's sampled overall result was close to A and its armor-disadvantage result was weaker. C changes inputs, pretraining, value bounds, and the shared-versus-separate architecture together. The independent input probe isolates the predictive value of the inputs. The policy comparison does not isolate those critic changes.
- **Selective retention controlled drift and improved greedy results.** D gained 2.3 and 3.2 greedy points over C across the two seeds (pooled +2.8 points, paired interval +0.8 to +4.7). Sampled D minus C moved +1.9 and −0.7 points (pooled +0.6, paired interval −2.0 to +3.1). Both D policies beat B-73907 in greedy overall and both trailed B-73907 in sampled overall. Bootstrap intervals resample scenarios conditional on the two completed training seeds.

| Arm | Mean rollout critic RMSE | Mean rollout critic R² | Value predictions outside [−1, 1] | Mean split gradient cosine | Endpoint KL by seed, nats |
| --- | ---: | ---: | ---: | ---: | ---: |
| A | .745 | .414 | 6.2% | −.002 | 1.50 / 1.18 |
| B | .742 | .419 | 5.8% | .008 | 3.35 / 2.44 |
| C | .631 | .570 | 0.0% | .039 | 2.59 / 1.15 |
| D | .618 | .587 | 0.0% | .013 | .28 / .57 |

Critic metrics average per-update estimates against actual terminal outcomes. Rollout state distributions differ as the actors change. As a separate matched check, 384 new frozen-policy duels were collected in eight batches. Scoring identical state/action trajectories with the two initial critics, mean RMSE fell from .743 to .629 and mean half-rollout gradient cosine rose from .066 to .193. RMSE improved in seven of eight batches and gradient cosine in six. The on-policy cosine averages remained close to zero. Better baseline estimates did not establish reliable agreement across training trajectories. Mean preclip minibatch gradient norm was 1.050 for A and .887, .905 and .883 for B–D. The endpoint KL uses the same fixed feature bank for all checkpoints. Pitch contributed 2.22 and 1.69 nats to B's endpoint drift, versus .06 and .09 for D.

The current evidence supports keeping balanced minibatches for correctness and D as the strongest follow-up candidate for greedy play and policy retention. Frozen B-73907 remains the sampled reference. The next focused comparison should lower the actor step size or impose a policy KL budget while holding the validated critic and curriculum fixed, and require sampled retention on new development seeds before scaling. No checkpoint was promoted or multi-hour training started.

`bash test.sh` passed 187 Python tests plus the Java and recorder checks. The independent critic artifacts are in `out/critic-probe-independent-v1`. The comparison checkpoints, complete logs, KL outputs, paired breakdown, and matched gradient probe are in `out/league-ppo-comparison-v1`. The existing Claude artifacts and earlier models were preserved. The final promotion holdout remains sealed.
