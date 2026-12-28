# Matched league architecture pilot

The pilot tests the [proposed 2×2 comparison](RL-BEDWARS-COORDINATION.md). Every arm initializes from the same frozen quarter-rate D checkpoint, `Dquarter-55261-0250.pt`. The second quarter-rate checkpoint and frozen B-73907 remain unchanged. B-73907 is still the selective-retention teacher and is also one of the frozen evaluation opponents.

| Arm | Actor history | Action distribution |
| --- | --- | --- |
| A | Existing two-frame feed-forward actor | Independent categoricals |
| B | Same feed-forward actor | Conditional categoricals within each decision |
| C | Same feed-forward encoder plus a residual 32-unit GRU | Independent categoricals |
| D | Same residual GRU | Conditional categoricals within each decision |

The GRU output projection and conditional prefix adapters start at zero. The unchanged visible encoder, output logits and learned per-head temperatures are copied exactly. Conditional order is yaw, pitch, forward/back, strafe, sprint, jump, sneak, right-click, then attack. Every head retains all prior choices on each decision. Greedy conditional inference uses the local greedy choice at each prefix. It does not search for the globally most probable tuple.

The same separately pretrained bounded critic and Adam configuration are used for all arms. Its current authoritative health and remaining-time features stay in a distinct critic input path. The actor observes the existing delayed client state and visible history. PPO preserves terminal-only reward, gamma 1, GAE .95, three epochs, clip .2, entropy coefficient .004 and the .03 B-73907 retention term. Actor learning rate is the quarter rate, .0000075, and critic learning rate is .00003. Retention uses the same confident older heads and visible close rehearsal range. Conditional retention evaluates the student at sampled teacher prefixes rather than sampled student prefixes.

## Sequence and likelihood safeguards

- Workers collect with a fixed policy snapshot. Self-play uses that same snapshot for the whole rollout and holds independent recurrent state for each player. The historical sampler and scripted pool are unchanged, with 25% current-policy self-play before the first archive refresh. The policy-only architecture is tagged in rollout snapshots. Earlier feed-forward snapshots keep their existing format.
- Conditioning uses only prior choices within the current action tuple. PPO teacher-forces recorded choices, then sums selected categorical log-probabilities over the actual sampling order. Every training update verifies that recomputed joint log-probabilities agree with the stored worker values before optimization. Conditional entropy estimates weight prior prefixes by their current-to-old likelihood ratio.
- All arms shuffle the same kind of chronological chunks and split them into minibatches with valid-decision counts differing by at most one. The recurrent arms rebuild the prefix from the same duel under current weights before each selected span. The burn-in has no loss and no gradient. Gradients traverse the selected unroll only. Hidden state resets for each duel and padded or later decisions do not contribute to a loss. This shared sequence-balanced partition is a pilot design choice relative to the prior feed-forward trial, which shuffled individual decisions.
- The real frozen-policy preflight uses the same game seeds across all four architectures. Initial choices, visible observations and complete outcome rows matched on the fixture. Maximum joint log-probability error was 0.00000310 for each arm. Tests also cover normalization of a trained-shape conditional distribution on an enumerable fixture, alternate prefixes, nonzero recurrent weights, full-sequence versus ordered-minibatch inference, masked padding, a critic-only value update path and deterministic worker replay.

## Evaluation plan

Training seeds 69161 and 71437 use identical per-update scenario draws across all arms, with 48 completed duels per update and eight workers. The match verifier checks realized role, kit, starting health, latency, distance and opponent identity. Game duration can change the number of ticks per arm. The 1,770-second cap includes evaluation and reserves enough time for the full endpoint. Both training seeds use the one documented initializer, with fresh optimizer states.

The frozen initializer and all endpoints play the same fresh 576-case scripted panel in sampled and greedy mode, including 288 full-diamond close anchors. They also play 96 direct duels in each inference mode, per opponent and role orientation, against B-73907, V3 and the approach specialist. Both physical player slots and both policy-role orientations are represented. Direct reporting uses half credit for timeouts. That scoring convention is only for evaluation. Checkpoint KL measures forward conditional KL from the frozen initializer over its ordered trajectories and sampled action prefixes. The estimates share a fixed observation bank throughout the comparison.

## Reproduce

From the rollout worktree, use a fresh output directory.

```sh
../SwordBot/out/rl-venv/bin/python -B -m learning.league_architecture_pilot \
  --probe out/critic-probe-independent-v1 --output out/league-architecture-reproduction \
  --updates 100 --seconds 1770
```

## Results

All eight runs finished **100 matched updates in 13m28s**, with 38,400 training duels, 3,888,519 simulated server ticks and 23,040 evaluation duels. The 80 periodic and endpoint checkpoints remain local. The maximum joint rollout-to-PPO likelihood discrepancy across 800 updates was 0.00000811. Every update maintained a valid-decision minibatch size gap of at most one.

| Policy | Sampled scripted wins | Greedy scripted wins | Sampled close-anchor wins | Sampled direct score | Greedy direct score |
| --- | ---: | ---: | ---: | ---: | ---: |
| Frozen quarter-rate initializer | 77.8% | 81.3% | 84.7% | 49.5% | 49.5% |
| A · feed-forward independent | 80.7% | 80.0% | 90.6% | 48.4% | 50.0% |
| B · feed-forward conditional | **83.2%** | **81.4%** | **91.0%** | **49.1%** | 51.0% |
| C · GRU independent | 79.2% | 80.4% | 86.8% | 48.7% | 49.0% |
| D · GRU conditional | 80.7% | 79.5% | 89.2% | 47.7% | **52.1%** |

The initializer played 576 scripted bouts and 576 reciprocal direct bouts per mode. Each trained arm pooled two seed endpoints for twice those counts. The table uses wins divided by bouts for scripted rows and wins plus half of timeouts for direct score. B recorded 6 sampled scripted timeouts in 1,152 bouts, compared with 12 for A, 16 for C, 12 for D and 6 in 576 bouts for the initializer. All greedy scripted bouts finished.

Under nominal sampling, B improved timeout-adjusted scripted score by **5.1 points** over the initializer (both seeds positive, paired development interval +0.9 to +9.3). It improved by **2.2 points** over retrained A (both seeds positive, interval −0.5 to +4.9). The control itself gained 3.0 points on this panel. The increase over the initializer therefore includes the effect of continuing training. B's sampled crossed-script win rate was 75.3% versus 70.8% for the initializer. Its sampled close-anchor rate was 91.0% versus 84.7%. It did not gain sampled direct strength over the initializer. The pooled direct change was −0.35 points (−5.03 to +4.34). In greedy direct play D gained 2.6 points over the initializer (+0.17 to +5.56) and 3.1 over C (+0.69 to +5.9), with positive changes on both seeds. D's sampled direct score and greedy scripted result moved in the opposite direction. All intervals resample scenario seeds conditional on the two trained seeds and the common initialization.

### Direct head-to-head

Each cell shows sampled / greedy W–L–T, oriented to the learner policy regardless of role.

| Policy | B-73907 | Frozen V3 | Approach specialist |
| --- | --- | --- | --- |
| Frozen initializer | 86–104–2 / 94–98–0 | 96–96–0 / 106–86–0 | 102–90–0 / 84–106–2 |
| A | 172–208–4 / 190–194–0 | 206–176–2 / 206–178–0 | 176–208–0 / 178–202–4 |
| B | 176–200–8 / 192–192–0 | 198–186–0 / 210–174–0 | 188–196–0 / 184–196–4 |
| C | 182–198–4 / 194–190–0 | 196–182–6 / 198–186–0 | 178–206–0 / 170–210–4 |
| D | 182–198–4 / 204–180–0 | 198–182–4 / 208–176–0 | 166–218–0 / 186–194–4 |

### Coordination, drift and throughput

| Arm | Sampled locomotion changes | Sampled sprint-request changes | Sampled accepted hits per tap | Mean training entropy | Endpoint KL by seed, nats | Training ticks/s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Frozen initializer | 49.3% | 38.1% | 7.57% | — | — | — |
| A | 49.0% | 37.9% | 7.49% | 3.27 | .026 / .019 | 9,149 |
| B | 50.2% | 38.8% | 7.61% | 3.31 | .063 / .036 | 7,762 |
| C | 50.5% | 38.7% | 7.59% | 3.31 | .022 / .049 | 6,226 |
| D | 50.5% | 39.2% | 7.63% | 3.30 | .106 / .070 | 5,629 |

Coordination rates come from the endpoint scripted panel. Nominal sampled forward-plus-strafe stayed between 93.4% and 94.1% of decisions across arms. Grounded jump requests were 2.29–2.37%, sneak requests 1.75–1.83%, and right use alongside an attack tap 2.09–2.11%. Observed client blocking was 3.32–3.42% of ticks. Greedy policies selected neither sneak nor held right use in these scripted bouts. These counts describe combined inputs and applied state. They do not establish deliberately timed techniques. The pilot found no stabilizing effect on sampled movement from either architecture change at this budget. Critic RMSE against observed terminal outcomes ranged from .622 to .649 across the eight runs. Pitch contributed most to endpoint KL in every run. Throughput divides ticks by collection plus PPO time and excludes evaluation. Relative to A, B collected and optimized 15% fewer ticks per second, C 32% fewer, and D 38% fewer. Recurrent PPO prefix processing accounts for most of the recurrent optimization time increase.

**Decision.** Keep the frozen quarter-rate checkpoint as the reference and B as the first architecture to replicate on new seeds and both quarter-rate checkpoint provenances. Its scripted sampled improvement was the clearest signal, with a modest throughput cost relative to adding recurrence. D is worth keeping as a greedy cross-play candidate, but the sampled losses, especially against the approach specialist, make it a weaker choice for scaling sampled training. A follow-up should require reproducible sampled direct gains as well as close retention. The short pilot and single shared initialization limit conclusions about recurrent architectures in longer training.

All 197 tests passed. Complete evaluation logs, matched rollout summaries, diagnostic curves, and the paired analysis are in `out/league-architecture-pilot-v1`. All original models and new checkpoints were preserved, the promotion holdout remains sealed, and no longer training run was launched.
