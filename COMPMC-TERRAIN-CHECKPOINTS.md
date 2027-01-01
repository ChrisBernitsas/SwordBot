# CompMC model catalog and offline terrain comparison

The F12 model dropdown groups 16 frozen V2 checkpoints by training stage.
**Contested edge, original CPS** and **Lower-CPS terrain** both have
iteration-245 entries. **30M lower-CPS continuation** contains the two
iteration-611 endpoints. Saved selections use stable identifiers. Greedy
and sampled inference, the 1–30 CPS setting, the three-press ceiling and
the existing HUD editor are available. The fresh-profile defaults are B223
greedy and 10 CPS.

Enter the exact authorized opponent username under **Set target** before
arranging the private duel. The harness waits for matching private-duel
confirmation and only attacks the designated entity through normal reach.
The F8 toggle, spectator support and same-world round pause and resume
remain in place. World changes and disconnects require manual rearming.
An empty username restores KDK0. Recording remains disabled on CompMC.

## Matched offline results

Eight candidate checkpoints each played A-q2 and B-final at 6, 12 and 30
CPS on flat ground, platforms, wide bridges and raised ledges. Both players
used sampled inference and equal CPS within a bout. Each cell used eight
fresh development seeds and both player slots. Equipment included mixed
gear, symmetric P4 and P4 versus iron-wood. RTT was drawn independently
from the existing scenario panel ranges. Fights used the continuation's
vanilla knockback profile with unbreakable equipment and synchronized
blocking, with a 480-tick cap. The sealed promotion holdout stayed closed.

Each entry is **wins–losses–timeouts–draws (half-credit score)**, over 96
bouts against the two references for a given checkpoint and course.

| Model | Flat | Platform | Wide bridge | Raised ledge |
|---|---:|---:|---:|---:|
| A-terrain | 64–32–0–0 (66.7%) | 58–38–0–0 (60.4%) | 55–40–0–1 (57.8%) | 51–44–0–1 (53.6%) |
| B-terrain | 58–38–0–0 (60.4%) | 62–34–0–0 (64.6%) | 54–38–0–4 (58.3%) | 53–41–0–2 (56.2%) |
| A-edge245 | 58–38–0–0 (60.4%) | 72–24–0–0 (75.0%) | 69–27–0–0 (71.9%) | 57–38–0–1 (59.9%) |
| B-edge245 | 56–39–1–0 (58.9%) | 72–24–0–0 (75.0%) | 75–20–0–1 (78.6%) | 59–34–0–3 (63.0%) |
| A-low245 | 64–32–0–0 (66.7%) | 79–17–0–0 (82.3%) | 68–28–0–0 (70.8%) | 55–41–0–0 (57.3%) |
| B-low245 | 63–32–1–0 (66.1%) | 74–22–0–0 (77.1%) | 75–19–0–2 (79.2%) | 63–32–0–1 (66.1%) |
| A-cont611 | 64–30–2–0 (67.7%) | 76–19–1–0 (79.7%) | 68–28–0–0 (70.8%) | 58–37–0–1 (60.9%) |
| B-cont611 | 63–33–0–0 (65.6%) | 72–24–0–0 (75.0%) | 67–29–0–0 (69.8%) | 64–31–0–1 (67.2%) |

| Course | 6 CPS leader | 12 CPS leader | 30 CPS leader |
|---|---|---|---|
| Flat | A-low245 71.9% | A-terrain 68.8% | B-low245 71.9% |
| Platform | A-low245 93.8% | A-edge245 and A-cont611 84.4% | A-low245 87.5% |
| Wide bridge | A-low245 87.5% | B-low245 85.9% | B-edge245 87.5% |
| Raised ledge | B-edge245, B-low245 and B-cont611 71.9% | B-low245 68.8% | A-cont611 and B-cont611 62.5% |

A-cont611 leads the pooled flat comparison. A-low245 leads platforms,
B-low245 leads wide bridges, and B-cont611 leads raised ledges. B-low245
has the highest overall half-credit score, 72.1%. Its separate scores are
74.0% against A-q2 and 70.3% against B-final. B-cont611 leads against
A-q2 alone at 77.9%, with 60.9% against B-final. The 1.0-point leads on
flat and ledges and 0.5-point bridge lead are practical ties at this
sample size. These ranks describe the fixed reference panel. The newer
candidates did not play each other. Each CPS-specific lead uses only
32 bouts, and the mirrored slots share seeds.

The per-opponent and CPS counts are in
`out/compmc-terrain-direct-v1/scores.csv`. The directory also contains raw
bout records and the scenario plan with model hashes. To reproduce the
panel into a new directory:

```sh
../SwordBot/out/rl-venv/bin/python -B -m learning.terrain_checkpoint_match \
  out/compmc-terrain-direct-repeat --pairs 8 --workers 8
```

## Corrected continuation report

The completed iteration-611 run delivered exactly 30,001,152 additional
learner decisions per lineage in 25.23 minutes of trainer wall time.
The original CPS summary attempted a nonexistent `A-legacy-end` reference
for A. The corrected summary uses `A-bridge-reference` for A and
`B-legacy-end` for B, along with each lineage's start. It validates
paired scenario coverage and writes the regenerated CSVs separately under
`out/terrain-cps-continuation-30m/summary-corrected`. No training or
recorded continuation evaluation was rerun. Both lineages passed the
existing flat and platform checks. Repeat melee edge survival remained
below its 65% gate (A 60/95, B 51/87), and A missed 30-CPS bridge retention.

## Validation

The Forge JAR built successfully. All 306 Python regression tests and the
Java checks passed. Each of the 16 bundled actor byte streams matched
its frozen export. Java and Python agreed on all 16,801 greedy and
seeded-sampled decisions tested at 1, 10 and 30 CPS. The maximum feature
difference was zero and the maximum logit difference was 1.01e-5. The
terrain fixture reconstructs the shared encoder's voxel patch from
coordinate-addressed cells on flat ground, a bridge and a raised landing.
The live adapter samples only loaded client blocks and represents full
cubes. Partial blocks are outside the current terrain observation
contract. The installed GUI and per-mode CompMC handshake still need a
live check.

## Deployment

Close OneClient with Command-Q before installing.

```sh
cd "$HOME/Desktop/Bedwars AI/SwordBot-terrain-fall"
../SwordBot/out/rl-venv/bin/python -B -m diagnostics.compmc_duel --install
```

The guarded installer backs up the old JAR and checks the replacement.
Relaunch OneClient 1.8.9 Fabric, open F12, select a checkpoint and
inference mode, set CPS and save the exact target username. Arrange the
authorized duel manually and press F8 after closing the menu.
