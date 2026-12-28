# League replication and equipment rehearsal pilot

## Design

All arms started from the same frozen-V3 transplant. The simulator used terminal-only reward, a single tap per client decision, body-yaw targeting, unenchanted equipment, independent actions and client-visible observations. PPO and the validated eight-worker collector used the prior pilot’s settings. The new training seeds were 71069 and 73907.

| Arm | Scripted | Current policy | Historical | Ordinary close rehearsal | Focused close rehearsal |
| --- | --- | --- | --- | --- | --- |
| A · fresh self-play ablation | 60% | 0% | 20% | 20% | 0% |
| B · replicate prior B | 35% | 25% | 20% | 20% | 0% |
| E · targeted equipment | 35% | 25% | 20% | 10% | 10% |

A provides a fresh-seed check on the effect of self-play. B and E used the same frozen-within-rollout opponent construction and the same mixture. E replaced the equipment in half of the existing close rehearsal bouts. It retained the same opponent, starting health, geometry, directional RTT, seed, and learner seat in those bouts. Equipment overrides take effect after the scenario's original equipment and health draws, preserving the original health RNG. Each update assigned exactly 24 duels per learner seat. Complete duels and update counts were matched. Episode duration can change the number of training ticks per arm.

Targeted kit severity was sampled in proportions 30% mild, 45% moderate, and 25% severe. Mild meant 1–3 fewer armor points with matched swords. Moderate meant 4–6 fewer armor points with matched swords. Severe meant at least seven fewer armor points and a weaker sword. These are controlled equipment deficits. Initial health remains independently randomized and can favor either player.

## Development and cross-play

The fresh development panel mirrored seats. It combined conventional Max, Fixed and Counterstep close anchors, a crossed panel with pilot-only novel scripts and other frozen scripts, and controlled severity cases against Easy, Medium, Max, Fixed and the three novel styles. Each severity category used the same 112 scenario assignments for V3 and each trained endpoint, per inference mode. V3's win rate and damage margin under the same kit deficit are the reference for interpreting those cases.

The ordered cross-play table covers original V3, V4, the archived 36M approach specialist, both prior B endpoints and all six fresh endpoints. Each of 55 unique policy pairs played 72 bouts in each mode. Both players used the specified inference mode. The roster used the same mirrored jobs across pairings, with both asymmetric RTT orientations represented. Timeouts have their own column. The fixed 240-bout monitoring subset was used at updates 0, 75 and 150 and extracted at the endpoint. The selection rule was the paired update budget. No promotion jobs were evaluated.

## Archive and opponent weighting

Each 50-update checkpoint and every matched endpoint were saved with optimizer state and scenario RNG state. The archive stores local checkpoint bytes under their SHA-256 digest and records the label, update and source. All checkpoint artifacts stay local.

The next-stage sampler uses sampled head-to-head wins, losses and timeouts oriented to the focal policy. A symmetric Beta(8, 8) prior smooths its win estimate, with timeouts adding half a win and half a loss to the matchmaking estimate. The score `4p(1-p)` favors competitive opponents. Half of the sampling mass remains uniform so veterans, specialists and unrated snapshots keep exposure. This score affects proposed opponent sampling only. In training a timeout still receives −1. The weighting helper was tested and can consume the local matrix. The matched pilot used its predefined fixed mixture.

## Results

The pilot finished in **983.1 seconds**. Each configuration and seed completed **225 updates × 48 bouts** for 64,800 training duels and 6,529,095 simulator ticks. All equipment and seat matches were verified.

| Development slice | Bouts per policy seed/mode | V3 greedy / sampled | A greedy / sampled | B greedy / sampled | E greedy / sampled |
| --- | --- | --- | --- | --- | --- |
| All scenarios | 1200 | 65.3% / 66.7% | 63.1% / 60.5% | 63.7% / 62.2% | 64.8% / 60.0% |
| Novel scripts | 288 | 71.5% / 65.3% | 68.4% / 63.5% | 69.8% / 63.5% | 71.9% / 62.8% |
| Close anchors | 288 | 84.7% / 93.1% | 80.6% / 85.1% | 82.3% / 88.5% | 83.0% / 84.0% |
| Close Max | 96 | 100.0% / 95.8% | 93.8% / 87.5% | 97.9% / 92.7% | 97.9% / 93.8% |
| Close Fixed | 96 | 54.2% / 85.4% | 51.0% / 70.8% | 52.1% / 78.1% | 53.1% / 72.9% |
| Close Counterstep | 96 | 100.0% / 97.9% | 96.9% / 96.9% | 96.9% / 94.8% | 97.9% / 85.4% |
| Mild | 112 | 67.9% / 71.4% | 72.3% / 64.3% | 72.3% / 60.7% | 74.1% / 58.9% |
| Moderate | 112 | 60.7% / 57.1% | 59.8% / 47.3% | 61.6% / 51.8% | 62.5% / 50.9% |
| Severe | 112 | 8.9% / 26.8% | 6.2% / 17.9% | 6.2% / 19.6% | 4.5% / 14.3% |
| Random mixed vs diamond | 144 | 13.9% / 16.7% | 7.6% / 12.5% | 6.9% / 13.9% | 8.3% / 10.4% |

| Sampled severity | V3 HP margin | A HP margin | B HP margin | E HP margin |
| --- | --- | --- | --- | --- |
| mild | +4.46 | +3.81 | +3.06 | +3.18 |
| moderate | +2.54 | +1.61 | +1.66 | +1.64 |
| severe | -5.25 | -6.38 | -6.56 | -6.82 |

| Matched checkpoint | A greedy / sampled | B greedy / sampled | E greedy / sampled |
| --- | --- | --- | --- |
| 0 | 72.5% / 65.0% | 72.5% / 65.0% | 72.5% / 65.0% |
| 75 | 71.7% / 65.0% | 70.8% / 66.7% | 68.3% / 65.4% |
| 150 | 72.9% / 69.2% | 72.5% / 67.9% | 70.0% / 65.4% |
| 225 | 68.3% / 67.1% | 70.0% / 67.5% | 72.1% / 67.5% |

| Direct learned matchup | Greedy W–L–T | Sampled W–L–T |
| --- | --- | --- |
| B vs A | 150–138–0 | 152–136–0 |
| E vs B | 146–142–0 | 152–136–0 |
| E vs A | 154–134–0 | 154–134–0 |
| A vs FrozenV3 | 72–72–0 | 68–76–0 |
| A vs FrozenApproach | 62–78–4 | 70–74–0 |
| A vs FrozenV4 | 50–78–16 | 70–68–6 |
| A vs PriorB-61011 | 72–72–0 | 78–66–0 |
| A vs PriorB-63377 | 66–78–0 | 70–74–0 |
| B vs FrozenV3 | 76–68–0 | 80–64–0 |
| B vs FrozenApproach | 64–76–4 | 60–84–0 |
| B vs FrozenV4 | 56–70–18 | 68–76–0 |
| B vs PriorB-61011 | 72–72–0 | 80–64–0 |
| B vs PriorB-63377 | 64–80–0 | 68–76–0 |
| E vs FrozenV3 | 76–68–0 | 74–70–0 |
| E vs FrozenApproach | 64–76–4 | 70–74–0 |
| E vs FrozenV4 | 56–70–18 | 66–76–2 |
| E vs PriorB-61011 | 78–66–0 | 90–54–0 |
| E vs PriorB-63377 | 76–68–0 | 72–72–0 |

- Sampled B minus A, all, +1.7 points (+1.3 and +2.0 by training seed, paired interval -0.3 to +3.8).
- Sampled B minus A, close anchors, +3.5 points (+4.2 and +2.8 by training seed, paired interval -1.7 to +8.7).
- Sampled B minus A, novel, +0.0 points (+1.4 and -1.4 by training seed, paired interval -3.8 to +3.8).
- Sampled E minus B, all, -2.2 points (-4.7 and +0.3 by training seed, paired interval -4.4 to +0.1).
- Sampled E minus B, close anchors, -4.5 points (-11.1 and +2.1 by training seed, paired interval -10.1 to +0.7).
- Sampled E minus B, mild, -1.8 points (+0.0 and -3.6 by training seed, paired interval -8.9 to +5.4).
- Sampled E minus B, moderate, -0.9 points (+0.0 and -1.8 by training seed, paired interval -7.1 to +5.4).
- Sampled E minus B, severe, -5.4 points (-8.9 and -1.8 by training seed, paired interval -12.5 to +1.8).
- Sampled E minus FrozenV3, severe, -12.5 points (-12.5 and -12.5 by training seed, paired interval -22.3 to -4.5).

Intervals resample mirrored development seeds and condition on the two training seeds. The full ordered cross-play matrix is in `crossplay.csv`. `strata.csv` includes absolute returns, timeouts, damage and action counters by group, checkpoint and inference mode.

## Interpretation and next step

**B replicated a smaller sampled retention gain.** Against fresh A controls it gained 1.7 sampled points overall and 3.5 on full-diamond close anchors. Both training seeds improved on those measures. Sampled novel-script wins were identical in aggregate, and the seed effects pointed in opposite directions. B's pooled direct record against A was 152–136 sampled and 150–138 greedy. The sampled lead was concentrated in seed 73907, which went 86–58 against both A endpoints. Seed 71069 went 66–78. B beat frozen V3 80–64 in sampled direct cross-play and lost to V4 and the approach specialist. That result and its 88.5% sampled anchor rate measure different opponent sets. V3 achieved 93.1% sampled close-anchor retention against the scripts.

**Replacing 10% of training bouts with these targeted kits did not improve sampled equipment-deficit performance.** E finished below B in the mild, moderate and severe tiers and lost 4.5 pooled points on sampled close anchors. The severe result was 14.3%, versus 19.6% for B and 26.8% for V3, with mean margins of −6.82, −6.56 and −5.25 HP respectively. E did improve greedy overall win rate and won its pooled sampled head-to-head against B, so the sampled severity regression should be read as a failure to transfer the targeted skill under the chosen conditions. The E–B severe interval spans zero, and both training seeds moved in the same negative direction.

The severe training subset produced **zero wins in 561 bouts** against Max and Fixed. On the equally severe development cases, V3 and both new self-play arms scored zero sampled wins against Max, Fixed, AirReentry and WideCounter. All severe wins came against Easy, Medium and PatientBlock. Terminal-only reward gave E no winning trajectories on its severe training slice. The 26.8% V3 reference comes from the crossed opponent mix and is a relevant benchmark for that panel. It provides no basis for a 50% target against Max or Fixed.

Keep **B** as the next general league baseline. Before scaling, calibrate disadvantaged rehearsal by crossing measured kit deficits with opponent difficulty and checking that frozen reference policies can sometimes win. Introduce the hardest deficits in the styles with demonstrated win opportunities before increasing their share or facing Max and Fixed under those same deficits. Keep the scripted range, fixed close anchors and independent evaluation. Preview and test performance-weighted historical sampling separately on development cross-play scores with frozen references pinned in the pool. Reserve fresh scenario seeds for evaluating any resulting adaptive mixture.

All 180 tests passed. The local archive was verified against 35 digests, covering 30 new checkpoints and five fixed references, in addition to the saved common initialization. The tested sampler produced the archived weight preview from the sampled matrix. The promotion holdout remains unopened, and no checkpoint was promoted.

## Reproduce

```sh
cd "$HOME/Desktop/Bedwars AI/SwordBot-rollout-mp"
../SwordBot/out/rl-venv/bin/python -B -m learning.bedwars_league_equipment \
  --output out/bedwars-league-equipment-reproduction
PATH="../SwordBot/out/rl-venv/bin:$PATH" bash test.sh
```

The completed comparison is `out/bedwars-league-equipment-v1`. Run `python3 out/bedwars-league-equipment-v1/summarize.py` to regenerate the tables from the local logs. To preview the next-stage opponent weights:

```sh
python3 -B -m learning.league_archive out/bedwars-league-equipment-v1/evaluation.jsonl \
  --focal B-71069 --opponents FrozenV3 FrozenV4 FrozenApproach PriorB-61011 PriorB-63377 E-71069 E-73907
```
