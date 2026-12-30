# SwordBot combat research roadmap

The [sustained V2 training roadmap](RL-SUSTAINED-V2.md) sets the next flat-ground milestone, from demonstrated foundation competence through independent league lineages.

SwordBot owns combat intelligence research for Bedwars AI. Its first reference environment is a flat-ground 1.8.9 sword duel. Keep SwordBot and Bedwars Bot in separate repositories. Bedwars Bot owns general telemetry, world belief, and strategic decision-making. Transfer validated mechanics and skills through explicit interfaces as those components mature.

## Combat scope and interfaces

The curriculum expands from flat-ground melee to varied equipment, enchantments and health. Terrain adds bridges, void clearance, and block placement and breaking. Later scenarios include bows, knockback sticks, fireballs, pearls, TNT, potions, mobs, consumables, and interactions between those mechanics.

Treat client-visible observations as partial and time-dependent. Skills should handle missing or stale evidence, retain temporal memory, and accept context-dependent objectives such as surviving, disengaging, crossing a bridge, or creating space. Skills should be interruptible and composable so a tactical objective can change while an action sequence is under way. The simulator can expose authoritative state for diagnostics and evaluation while policies receive observations available to the client. These requirements guide interface design as capabilities are added.

## Sequencing

1. Maintain the Python reference and validate local input, damage, movement, tracking and timing against mapped 1.8.9 and controlled localhost recordings. Keep packet and observation discrepancies visible in the reports.
2. The first [bounded Python pilot](RL-PROOF-OF-LEARNING.md#pilot-results) used body-yaw targeting and a held-out stock head-yaw comparison. Its three final greedy policies matched scripted Medium, so the learning criterion remains open. Benchmarking a controlled environment using the installed game as the reference engine remains a subsequent milestone.
3. Evaluate compiled CPU acceleration using measured bottlenecks and differential tests against the Python reference.
4. Develop curriculum and population-based self-play with historical policies and specialists. Randomize latency independently for each side and retain controlled mirrored evaluations.
5. Transfer validated combat components to Bedwars Bot at stable interfaces. Expand the mechanic and tactical curriculum in stages.

## Flat-ground Bedwars expansion

The [first action and equipment stage](BEDWARS-ACTIONS.md) adds sneak, right-button press/hold/release, opt-in attack counts, unenchanted loadouts and independent starting HP. The next validation window focuses on live release-and-click timing. Stock targeting and the full-diamond V3/V4 baseline stay available for regression. Then validate enchantments against the mapped runtime and targeted localhost controls before enabling them in training. Later equipment and terrain stages can extend the same controls and client-visible observations as more right-click actions become meaningful.

The existing scripted control path remains singleplayer and localhost only. Automated experiments run on controlled infrastructure.


## Terrain and long-lived combat

[Stage 1](TERRAIN-STAGE1.md) adds static platforms, bridges, missing floor, edge sneak and void elimination to the Python reference and native wave. The versioned client floor patch leaves frozen policies compatible. Validate edge and airborne knockback locally before training on these arenas.

For future objectives, use natural termination and generous administrative limits. Distinguish true defeats from censored results. Collect bootstrapped fragments from live arenas so a long wait, defensive position or disengagement can span updates. Preserve existing benchmark time limits for comparisons. Extend the client observation contract when blocks, inventory, entities or strategic goals become actionable.

The [next league design and acceleration results](NATIVE-TERRAIN-SPECIALISTS.md) propose independent lineages, specialists, substantial 30-CPS rehearsal and staged terrain. Adoption requires competitive gains and separate terrain-observation parity.

## Resident league checkpoint

The [resident league follow-up](REENTRY-RESIDENT-NEXT.md) prepares a 55% self/peer
flat-ground stage using two independent lineages, an evolving archive, and
weighted CPS. Judge scale-up by reciprocal and held-out strength. Introduce
static terrain observations after localhost edge and knockback checks, with
flat rehearsal alongside terrain. Stage mutable blocks and inventory through
client-known state and ordered actions before relying on them in a policy.
