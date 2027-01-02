# Matched multiscale contested-terrain pilot

Each arm restores A-2147 and B-611 from the completed multiscale overnight bundles, including both critics and optimizers. Each lineage receives exactly 12,042,240 additional learner decisions in 245 updates. The action/observation schema, training seed, corrected blocking rules, unbreakable equipment, longer P4 bouts, independent lower-CPS and latency assignment, opponent mix and historical archive are matched.

Both arms keep the baseline progression stage through the common budget. Each lineage receives a separate continuation and advancement decision at the endpoint. The arms make no post-gate updates. This protects the matched comparison while retaining each lineage's independent eligibility for the next run.

The control uses Stage 1 of the existing elongated curriculum. The intervention moves ten points of non-rehearsal assignments from bounded courts into contested starts, from 15% to 25%. It draws the reassignment from the original bounded assignments with a separate RNG, preserving the courses for other seeds. Contested starts draw exposed role, edge side, .55–4.5-block starting margin, longitudinal separation, lateral approach angle, and each player's initial radial and lateral momentum. Velocity is represented in the actual terrain spawn bearing and is propagated through the native fixture, rather than indirectly emulated with initial actions. Normal physics and normal observations apply from the first decision.

## Reproduce the experiment

```bash
cd "$HOME/Desktop/Bedwars AI/SwordBot-multiscale"
ROOT=out/another-contested-pilot
bash scripts/multiscale-contested-pilot.sh preview control "$ROOT/control"
bash scripts/multiscale-contested-pilot.sh preview contested "$ROOT/contested"
bash scripts/multiscale-contested-pilot.sh launch control "$ROOT/control"
bash scripts/multiscale-contested-pilot.sh launch contested "$ROOT/contested"
../SwordBot/out/rl-venv/bin/python -B -m learning.multiscale_contested_review "$ROOT" "$ROOT/fresh" --pairs 12 --workers 8
../SwordBot/out/rl-venv/bin/python -B -m learning.multiscale_contested_report "$ROOT" "$ROOT/fresh" "$ROOT/report"
```

The fresh bank uses sampled inference at symmetric 6 and 30 CPS, directional latency, varied equipment with balanced P4/iron assignments, and swapped player seats. It keeps the evaluated player in the exposed role in contested bouts. The fixed opponent panel includes the two starting checkpoints, HumanReentryLive, and two variants of the same P4-based terrain diagnostic. Both role-specific starts and outcomes are matched across policies. Report half-credit scores for draws and timeouts alongside the separate counts. Sample uncertainty is estimated over seeds with both seats and both caps kept in each cluster. The separate pursuit panel tracks client reach, server reach, time to reach and actual sprint takeoffs against non-reentering runners. Terrain bouts also retain movement and closure metrics against retreating opponents.

The redirection specialist sees its own movement, opponent view and a local support query to known blocks. It evaluates nine normal movement combinations and changes movement bindings when projected drift or the proposed route leaves support. Its aim, attack, right button and reach remain those of the base P4 controller. The paired Guard variant uses the same base with a local sneak guard and no momentum-directed steering. Neither variant is sampled in training. Tests verify that the specialist can select reverse input after an outward velocity with no extra attack or rotation.

For melee recovery, the evaluator records the pre-impulse margin and signed packet velocity on the contested edge axis. A near-edge impulse has positive outward velocity from an applied melee update and a start margin of `(0, 1.5]` blocks. Recovery requires five consecutive grounded server-frame samples with at least .35 blocks of margin within 35 ticks after the impulse. A fall before return counts as a failure and a round ending early for a different reason is censored. Some pulse windows overlap, so counts are descriptive rather than independent samples. These metrics describe return to support, not the intent behind a movement or demonstrated knockback redirection. Pre-hit proactive exposure counts near-edge frames before any accepted incoming hit or outward impulse.

## Private-duel build

The validated unified recorder changes from `aeeb6ef` are integrated into the multiscale build. Local JAR inspection verified gzip recorder classes, all 20 unchanged policy payloads, the exact checkpoint hash manifest and the private-duel marker. We reran the strict unified reader on the preserved local Forge fixture. The 321-test suite passed, including native/Python multiscale trajectories with nonzero terrain-start momentum and the private-duel scope controls. The combined OneClient build has not been exercised in a new live game.

With OneClient closed:

```bash
cd "$HOME/Desktop/Bedwars AI/SwordBot-multiscale"
../SwordBot/out/rl-venv/bin/python -B -m diagnostics.compmc_duel --install-built
```

After testing the capture on localhost, select the authorized opponent and model in **F12**. **F8** retains the existing activation guard, and **J** controls the passive recorder independently. Record remote sessions only where permission includes recording. Schema-3 captures stay under the client profile's `combat-recordings` directory. [Recorder format, permission scope and test steps](UNIFIED-PASSIVE-RECORDER.md).

## Results and checkpoint selection

Both arms reached exactly 12,042,240 additional decisions for each lineage, and every arm ended at update 245. The control took **12m25s** at **32,319 decisions/s** including working evaluation and checkpointing. The contested arm took **11m30s** at **34,908 decisions/s** on the same accounting. Median active throughput was **40,491** and **41,917** aggregate learner decisions/s. Median collection and PPO wall times were **1.170 s / 1.250 s** for control and **1.105 s / 1.233 s** for contested. Evaluation ran after both arms. The realized share of completed contested-edge bouts rose from 13.5% in both controls to 22.5% for A and 22.6% for B, with flat rehearsal near 10% throughout. A single sequential run per arm does not establish a throughput difference caused by the terrain mix.

A and B had separate gate decisions. A-control qualified to continue at Stage 1, while B-control did not register a qualifying gain. Both contested endpoints qualified to continue at Stage 1. Neither qualified for advancement. A-contested recovered **37/56** in the working double-impulse test, versus **30/56** control and **34/56** start. B recovered **31/56**, versus **26/56** control and **25/56** start. A still missed single-impulse recovery (42/72), and B still missed double-impulse recovery. The working pursuit score was 96/96 for all six actors.

### Fresh duel and pursuit banks

The fresh review completed **4,992 duels**, **576 pursuit bouts** and **1,152 isolated diagnostic trials**. Each cell below is half-credit score in the same balanced rival panel for its two arms. The per-rival CSV keeps distinct wins, losses, timeouts and draws and reports the start actors. The chance of a decided loss at a contested start depends strongly on whether the rival has an interior starting position.

| Lineage and arm | Flat | Elongated | Contested edge | Wide bridge | Wide ledge |
| --- | ---: | ---: | ---: | ---: | ---: |
| A-control | 58.7% | 76.7% | 68.8% | 71.9% | 68.4% |
| A-contested | 55.2% | 80.0% | 69.6% | 74.3% | 68.8% |
| B-control | 55.9% | 77.7% | 74.2% | 72.2% | 73.6% |
| B-contested | 57.3% | 80.2% | 69.0% | 75.0% | 79.2% |

B's +5.6-point wide-ledge change had a nominal paired seed-bootstrap interval of **+0.7 to +10.8 pp**. Its contested-edge change was **−5.2 pp** (−9.2 to −0.4 pp). All of A's differences and the other B differences included zero. The intervals are exploratory and use 12 scenario clusters without multiplicity adjustment. For the learned-only opposite-lineage check, A's contested endpoint scored 66.7% on wide bridges versus 60.4% control and 55.2% start. A-2147 still led on elongated and ledge. B-contested scored **69.8% on ledges** versus **52.1% control** and **56.3% start**, and recorded one own void on wide bridges versus eight for control and nine for the start, per 48 bouts. Against the opposite learner, B-control led B-contested at contested edges, 18W/30L versus 15W/33L. These directions are more informative than the pooled gains against weaker scripted rivals.

Against the opposite-lineage learned anchor, flat retention at 6/30 CPS was A-start 50.0/50.0%, A-control 50.0/50.0%, A-contested 50.0/41.7%, B-start 54.2/45.8%, B-control 54.2/41.7%, and B-contested 45.8/50.0%. Each point is only 24 bouts. B traded 6-CPS performance for some 30-CPS retention, and A's 30-CPS loss makes A-contested a terrain candidate instead of a general replacement. B-contested did 0.138 flat damage per click against A-2147 versus 0.157 for B-control and 0.144 for B-611.

All six policies found a client-visible pick in all 96 isolated pursuit bouts per actor, so that metric is saturated. A-contested reached authoritative geometric attack range in 54/96, up from 44/96 control and 48/96 start. Its median first client pick was one tick earlier than the start (30 versus 31). B-contested reached authoritative range in **24/96**, down from **44/96** control and **40/96** start, despite a faster median client pick (31.5 ticks versus 35.5 control). Mean sprint takeoffs fell from 4.71 to 3.77 per bout relative to B-control. B's ledge improvement does not carry over to this pursuit measure.

### Actual melee recovery and the diagnostic opponent

These counts use only opposite-lineage learned opponents from the fresh contested course. The exposed player had 48 bouts per checkpoint. “Pre-hit exposed” is the share of pre-hit time inside 1.5 blocks of the edge. Stable returns use the five-sample definition above.

| Actor | Pre-hit exposed | Own voids | Survived repeated pressure | Stable / near-edge impulses | Censored impulses |
| --- | ---: | ---: | ---: | ---: | ---: |
| A-2147 | 62/354 | 16 | 30/46 | 7/18 | 1 |
| A-control | 65/345 | 16 | 29/45 | 8/21 | 2 |
| A-contested | 61/299 | 14 | 30/44 | 4/16 | 4 |
| B-611 | 55/239 | 19 | 28/47 | 5/26 | 2 |
| B-control | 55/242 | 18 | 30/48 | 4/27 | 2 |
| B-contested | 56/242 | 20 | 28/48 | 10/29 | 3 |

A spent a slightly higher fraction of pre-hit time near the edge in the contested arm, with less mean pre-hit inward travel than control. B was nearly unchanged in pre-hit positioning. Successful grounded returns increased for B, but its exposed-bout survival and win score fell. Peak outward displacement per tagged impulse was **1.054 versus 1.001 blocks** for A-contested/control and **1.078 versus 1.061** for B. Reduced displacement and proactive positioning did not move consistently with the isolated recovery gate. These traces show why two scripted impulses and conditional, possibly overlapping stable-return windows should both remain diagnostics.

In isolated, recoverable same-input starts, the Redirect specialist recovered **28/72 single** and **16/56 repeated** cases, versus **18/72** and **14/56** for Guard. Against the six checkpoints, Redirect won **36 of 288** edge duels versus Guard's **38**, and **38 of 288** elongated duels versus Guard's **33**. Neither consistently reduced its own void eliminations (comparison was 155 versus 153 edge and 145 versus 151 elongated). Keep Redirect as a separate diagnostic. The single-impulse gain is useful, but neither the repeated probe nor actual combat supports adding it to the training population yet.

### Recommendation

- **A.** Keep A-2147 as the general reference and A-control for current flat retention. Save A-contested as the wide-bridge and pursuit candidate. Its apparent narrow recovery gain on the working bank did not transfer to stable melee support.
- **B.** Keep B-611 as the general reference and B-control for contested edges and pursuit. Use B-contested for wide ledge/bridge live checks. Its stronger conditional return and ledge wins came with poorer actual edge and pursuit results.
- **Next bounded study.** Keep the bridge/ledge gains under independent progression. Separate extra exposure from the changed starting conditions in the next comparison. Train chiefly on contested exchanges with reachable opponents and recoverable outward vectors, and explicitly track how often the first hit occurs near the edge, return to stable support before the next hit, and eventual survival. Confirm against moving opponents at independently varied latency. Require repeated fresh melee evidence alongside flat and pursuit retention before increasing geometry difficulty. Keep the injected pulses as a diagnostic and leave narrower bridges gated.

The raw data and exports are in `out/multiscale-contested-fresh`; `out/multiscale-contested-report` contains grouped scores, paired intervals, recovery, pursuit and throughput tables. The private-duel build includes all four pilot endpoints under **Multiscale terrain**, plus the prior 20 choices. Python and Java matched the four pilot actors on all fixture decisions at 6 and 30 CPS with zero observation difference and at most 5.72e-6 logit error. The checkpoints and archives were retained, the final promotion holdout stayed sealed, and no further training launched.
