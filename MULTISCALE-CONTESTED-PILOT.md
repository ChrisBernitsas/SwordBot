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
