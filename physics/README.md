# Minecraft 1.8.9 physics

The [flat-ground Bedwars action notes](../BEDWARS-ACTIONS.md) describe sneak, right-button and sword-use timing, optional attack bursts, damage mitigation, unenchanted loadouts and the validation boundary.

## Melee knockback

`melee_knockback` takes the attacker and target positions, the target’s pre-hit velocity, and the attacker’s yaw and sprint state. It returns the target velocity at the point the server constructs the velocity packet. Positions are in blocks, velocity in blocks per tick, and yaw in degrees. Use `encode_velocity_packet` for the signed wire components and `decode_velocity_packet` for the velocity a client receives.

### Mapped source reference

The technical reference is the Minecraft 1.8.9 bytecode resolved by SwordBot’s Forge build, inspected with `javap -c`. The Loom artifact is `minecraft-mapped.jar` with MCP stable 22 mappings and Forge 11.15.1.2318.

| Class and method | Behavior used |
| --- | --- |
| `EntityLivingBase.attackEntityFrom`, `knockBack` | The base impulse points from attacker to target in X/Z. Vanilla halves each existing motion component, adds the horizontal impulse of strength `0.4F`, and adds `0.4F` on Y with an upper cap of `0.4F`. When horizontal squared separation is below `1e-4`, vanilla samples a replacement direction. |
| `EntityPlayer.attackTargetEntityWithCurrentItem` | With an unenchanted sprint hit, add `0.5 × (−sin(yaw), cos(yaw))` on X/Z and `0.1` on Y after the base cap. For a player target the server builds `S12PacketEntityVelocity` and then restores the target’s saved pre-hit server motion fields. |
| `MathHelper.sqrt_double`, `sin`, `cos` | The normalization square root is rounded to Java float. The yaw calculation uses Java float arithmetic and the 65,536-entry sine table’s index rules. Python evaluates the requested table entries on demand. |
| `S12PacketEntityVelocity` | Clamp each component independently to ±3.9, multiply by 8000, then truncate toward zero. Decoding divides by 8000. |
| `NetHandlerPlayClient.handleEntityVelocity` | The client applies the decoded packet velocity. Subsequent drag, gravity and collision belong to the client movement step. |

The caller supplies finite hit-time inputs for a successful, fresh hit with base knockback applied, an unenchanted attacker, and a player target. Use the melee damage component below to resolve hurt resistance and route base and sprint-only knockback. For near-overlapping players the caller must supply a resolved outward X/Z direction. This keeps the function deterministic and lets the caller own random state. Collision or utility impulses can be reflected in the supplied pre-hit motion or handled by their own physics functions. This module does not advance a tick or own world state.

### Verification

`bash test.sh` passes the existing recorder/analyzer tests and seven deterministic physics tests. The physics tests cover residual motion, normal and sprint impulses, perpendicular, opposed and non-cardinal yaw, vertical limits, near-overlap direction, and signed packet quantization.

A temporary JVM check ran 1,000 seeded input cases against the mapped `EntityLivingBase.knockBack` method, the sprint addition via mapped `MathHelper` and `Entity.addVelocity`, and the mapped `S12PacketEntityVelocity` constructor. All 1,000 wire vectors matched exactly. This check exercises the arithmetic with known state. The full attack eligibility and network paths were not exercised by the JVM check.

The [experiment log](../KNOCKBACK-EXPERIMENT.md) identifies the independent live recordings and their checksums. The comparison uses the run labels as the sprint condition and the last target-client tick before each hurt packet as a proxy for hit-time server state. It compares at the packet stage.

```sh
python3 -B -m physics.validate_knockback normal recordings/normal-*.jsonl
python3 -B -m physics.validate_knockback sprint recordings/sprint-*.jsonl
```

| Recording | Exact packet Y | Exact packet X/Z pair | Horizontal magnitude and direction |
| --- | ---: | ---: | --- |
| Normal smoke | 1/1 | 0/1 | Magnitude difference 0.000113 blocks/tick. X/Z vector error 0.003127. |
| Normal batch | 10/10 | 0/10 | Seven hits within 0.000063 blocks/tick in horizontal magnitude. Hits 5, 8, and 10 were recorded at close range and exceeded predicted magnitude by about 0.08219, 0.06778, and 0.04680. |
| Sprint batch | 10/10 | 0/10 | All magnitudes within 0.001382 blocks/tick. Hits 4–6 still have the largest directional residuals, with X/Z vector errors of about 0.0730, 0.0976, and 0.0987. |

The live data supports the vertical and typical horizontal magnitudes, with three normal-hit magnitude discrepancies. The recording contains interpolated opponent position and yaw, and client motion snapshots instead of the exact server inputs to the packet calculation. Close-range collision may have changed residual motion in the normal batch. Pose timing and lateral motion can change the predicted sprint direction. These are plausible explanations for the observed discrepancies. Exact live X/Z reconstruction remains unverified, while the same-input Java comparison verifies the implemented arithmetic.

## Flat-ground player movement

`step_movement` advances one local-client tick from `ClientMovement`, `MovementInput`, a yaw in degrees, and a `MovementWorld`. Initialize feet position, velocity and grounded status at a tick boundary. If starting mid-action, also supply the current jump cooldown, sprint timer and previous horizontal collision flag. The movement inputs are the current forward, back, left, right, jump and sprint keys. Use `FlatGround(height=4.0, slipperiness=0.6)` for the recording arena. `MovementTuning` supplies the base walk speed and air acceleration, with vanilla defaults.

The world interface provides the slipperiness under the player and the result of moving a feet position by a displacement, including which axes were clipped. The included implementation resolves a single solid floor. This interface can later support a block grid with a player bounding box while leaving travel and packet application separate.

`apply_velocity_packet` replaces the client’s existing velocity from the wire components before moving. For deterministic experiments, compose `melee_knockback`, `encode_velocity_packet`, and `apply_velocity_packet` when you have the server-side hit inputs. For recorded trajectories, inject the observed wire values directly. This isolates local movement and avoids treating a target-client pose as an exact server hit state.

### Tick order and mapped methods

1. Read key axes as `MovementInputFromOptions.updatePlayerMoveState` does. Apply the dedicated sprint key and timeout rules from `EntityPlayerSP.onLivingUpdate` before jump or travel. Sprint continues while forward qualifies, with the sprint timer, forward release or a prior horizontal collision able to end it. The scoped model assumes sufficient hunger and clear hands.
2. `EntityLivingBase.onLivingUpdate` decrements the jump cooldown, clears motion components with magnitude strictly below 0.005, applies a grounded jump if allowed, and scales the travel input axes by `0.98F`. A released jump clears the cooldown. A jump sets Y motion to `0.42F`, and sprint jumping adds a yaw-directed `0.2F` impulse.
3. `EntityLivingBase.moveEntityWithHeading` selects ground acceleration and friction from the starting grounded flag and floor slipperiness. Ground friction is `slipperiness × 0.91F` and the acceleration factor uses `0.16277136F / friction³`. Air travel uses the `jumpMovementFactor` set at the end of the previous `EntityPlayer.onLivingUpdate` tick, about 0.02 when walking or 0.026 when sprinting. `Entity.moveFlying` normalizes diagonal input and rotates it by yaw with the mapped float and trigonometric operations.
4. `Entity.moveEntity` clips displacement against the floor and derives grounding from a clipped downward move. Ordinary solid floors zero the clipped Y motion. An exact unshortened move to the surface does not ground the player until a subsequent downward request is clipped. After collision, travel subtracts 0.08 from Y motion, applies vertical drag of `0.9800000190734863`, and applies the friction selected before collision to X/Z. A takeoff tick uses ground friction and the initial landing tick uses air friction.

Scope is local dry Survival travel over loaded ordinary solid ground. Double-tap sprint input, hunger and item effects, sneaking, stepping up, terrain effects, player collisions, server corrections, and network scheduling are outside this component. Keep velocity packet application and local movement snapshots distinct from server observations.

### Movement validation

`bash test.sh` passes seven deterministic movement tests, seven knockback tests, and the existing recorder and bot checks. A temporary JVM harness drove 60 seeded 40-tick sequences through mapped `EntityPlayer.onLivingUpdate` with local movement enabled and a flat collision box. It supplied control and sprint state to the mapped movement methods, with varied positions, residual motion, yaw, directional inputs, and jumps. Across 2,400 ticks the maximum Euclidean position and velocity errors were `7.11e-15` blocks and zero blocks/tick, with all grounded flags agreeing. This checks the mapped travel, jump and collision methods under the supplied inputs. It does not exercise the physical keyboard or client/server synchronization.

```sh
python3 -B -m physics.validate_movement --floor-height 4 recordings/*.jsonl
```

Each replay starts from the last grounded local snapshot before a hurt/velocity pair, applies the actual packet, then predicts through the first observed grounded tick with zero horizontal motion. It does not reset position or motion to each observation. Errors are Euclidean and are measured against the recorder’s five-decimal local snapshots.

| Recording | Hits | Compared ticks | Landing tick, observed / modeled | Position RMS / max (blocks) | Velocity RMS / max (blocks/tick) |
| --- | ---: | ---: | --- | --- | --- |
| Normal smoke | 1 | 16 | 10 / 10 | 0.00000465 / 0.00000842 | 0.00000348 / 0.00000599 |
| Normal batch | 10 | 161 | 10 / 10 for every hit | 0.00000604 / 0.00001186 | 0.00000440 / 0.00000712 |
| Sprint batch | 10 | 200 | 13 / 13 for every hit | 0.00000632 / 0.00001244 | 0.00000443 / 0.00000798 |

All 377 modeled grounded flags agree with the recordings, including the three close-range normal hits. The residual differences are consistent with rounding the initial and comparison snapshots to five decimal places. The recordings validate passive displacement, drag, truncation, and landing after a real packet. Active directional movement and jumping are verified against mapped Java for this scope. Live active-input validation would need a passive-recorded walk and stop, a sideways or diagonal walk at known yaw, and a sprint jump on the same floor.

## Server-side player melee damage

`physics/damage.py` models a Survival player attacking another Survival player. Supply a `MeleeAttacker` snapshot of the attacker's weapon and server-side critical and sprint state, and a `PlayerDamageState` snapshot of the target. Initialize health in hit points (20 by default, two per heart), counters in ticks, and armor with its total vanilla armor points (0–20). Set `blocking` when the server considers the target to be actively using a sword. The caller can supply `valid_target=False` for an attempt rejected by targeting, reach or visibility, server PvP rules, invulnerability, or other admission checks. Respawn protection is a separate admission check in `EntityPlayerMP.attackEntityFrom`.

`attack_damage`, `critical_eligible`, `classify_hit`, and `mitigate_melee_damage` can be used independently. `resolve_melee_attempt` returns whether damage was accepted, how it was classified, the attempted raw damage, the mitigated amount before health clamping, and the updated target state. Health reaching zero immediately marks it dead for further damage. Death animation, respawning, regeneration, item durability and breakage, effects, absorption, enchantments, and damage sources other than scoped melee belong outside this component.

### Mapped rules and update order

The primary reference is the MCP stable 22 mapped bytecode from the local Forge/Loom build. The model also checks the corresponding classes in the local Mojang 1.8.9 server JAR, including the vanilla player armor path where Forge inserts its special armor hook. [Forge/Loom build template](https://github.com/lineargraph/Forge1.8.9Template) · [Mojang 1.8.9 server JAR](https://launcher.mojang.com/v1/objects/b58b2ceb36e01bcd8dbf49c8fb66c55a9f0676cd/server.jar)

| Mapped method | Rule |
| --- | --- |
| `EntityPlayer.applyEntityAttributes`, `ItemSword.getItemAttributeModifiers` | The player attack attribute starts at 1. Unenchanted sword totals are 5 for wood or gold, 6 for stone, 7 for iron, and 8 for diamond. |
| `EntityPlayer.attackTargetEntityWithCurrentItem` | A critical against a player requires positive fall distance, airborne state, and no ladder, water, blindness, or riding. A critical multiplies base damage by 1.5. Sprinting can coexist with a critical. |
| `EntityLivingBase.attackEntityFrom` | With `hurtResistantTime > maxHurtResistantTime / 2`, compare against raw `lastDamage`. Equal or weaker damage is rejected. A stronger hit replaces `lastDamage` and sends only the raw difference to mitigation. At or below half, apply the whole hit, store the new raw damage, and set the counters to 20 (default resistance maximum) and 10 (`hurtTime`). |
| `EntityPlayer.damageEntity`, `EntityLivingBase.applyArmorCalculations` | On the full hit or accepted raw difference, active sword blocking applies `(1 + damage) × 0.5`, then armor applies `damage × (25 − armor points) / 25`. Java float rounding is applied at each arithmetic step. This means a blocked punch still deals 1 HP before armor. |
| `EntityPlayerMP.onUpdate`, `EntityLivingBase.onEntityUpdate` | Resistance decrements once per multiplayer server-player tick. The entity base update separately decrements `hurtTime`. For a server player the base update is reached via `EntityPlayerMP.onUpdateEntity` in movement packet handling. |

Call `tick_hurt_resistance` at the authoritative server tick and `tick_hurt_animation` at the entity base update if tracking that counter. Resolve attempts in their actual order relative to those updates. Attempts do not advance either counter. With the default resistance of 20, equal damage becomes a fresh hit after ten resistance decrements. A stronger hit above that threshold leaves both timers as they were. Multiple attacks between resistance updates see the same timer and the latest accepted `lastDamage`, even when armor or blocking changed.

### Damage and velocity outcomes

| Attempt outcome | Health effect | Hurt animation | Impulse for ordinary Survival player targets |
| --- | --- | --- | --- |
| Rejected | No damage | No new hurt status | None. The attacker keeps their sprint state. |
| Additional damage | Mitigated raw difference | No new hurt status or timer reset | Sprint bonus only if the attacker was sprinting. |
| Fresh hit | Mitigated full damage | New hurt status and timer reset | Base knockback, plus sprint bonus if the attacker was sprinting. |

When `base_knockback` is true, call `melee_knockback` with `sprinting=result.sprint_bonus`. On a sprint-only result, call `add_sprint_knockback` with the pre-hit target velocity and attacker yaw. This adds the yaw-directed bonus without halving existing velocity or applying the base vertical cap. An accepted sprint hit also stops server sprinting and multiplies the attacker's server X/Z motion by 0.6. The caller owns these updates. The velocity outcome assumes the vanilla zero knockback-resistance player attribute and an initially clear target velocity-change flag. On a fresh hit vanilla sends the target's packet and restores its pre-hit server motion, while the receiving client starts from the decoded packet velocity. An additional sprint hit applies the bonus to server motion and leaves that motion in place. The bonus alone does not set the velocity-change flag. The live trace confirms this in trial 7d.

The recorder's outgoing attack denotes an attempt. Target-client health samples can show a health change, but a damage override can occur without a new hurt packet. Client `hurtTime` is an animation counter. Client sprint, blocking and fall snapshots and outgoing sprint actions do not settle what the server had processed at hit time. The server owns `lastDamage`, the resistance counter, the effective attack attribute, and movement state. Pass `MeleeAttacker.attack_attribute` when it differs from the selected weapon immediately after a slot change.

### Damage verification and next local captures

`bash test.sh` passes 10 damage tests and the existing movement, knockback, bot, and recorder checks. A temporary JVM harness called the mapped `EntityPlayer.attackTargetEntityWithCurrentItem` against another mapped player with a stub world. All 2,304 deterministic cases matched on incoming damage, acceptance, health, last damage, timers immediately after the attempt, hurt status, accepted critical effects, attacker sprint state, and resulting target Z motion. The cases covered all weapons, full diamond armor, blocking, falling and grounded attacks, lethal outcomes, and resistance counters at 9, 10, 11 and 20. The harness exercised the mapped attack and damage methods with Forge's ordinary armor path. Multiplayer tick sites, vanilla mitigation arithmetic and velocity packet handling were checked in bytecode. The harness did not run the server packet loop.

The existing target-side knockback recordings contain 21 hurt events. Each first post-event health sample is 1 HP below the preceding sample, in line with both normal and sprint punches. The spaced-out design verifies the fresh-punch case and does not resolve the hurt-resistance threshold.

For live validation, use passive recordings on both localhost clients, turn off natural regeneration, and label equipment and trial conditions. Let hurt resistance expire between trials. The minimum comparisons are:

1. On an unarmored target, land two equal attacks at counters 11 and 10 in separate trials, and land a weaker follow-up above 10. Confirm the first equal and the weaker follow-up are rejected and the second equal hit is fresh.
2. Start with a punch, then use a stronger sword above 10, first walking and then server-sprinting in separate trials. Compare the health difference, hurt status and velocity packet. Repeat the setup until both follow-ups are confirmed in reach.
3. With one sword, compare grounded unblocked, falling unblocked, grounded blocking, and grounded blocking with known armor. For the last trial start at low enough health to include a lethal hit, or capture a separate lethal hit if a larger starting health is needed to measure the mitigated amount.

For an exact boundary check, pair the passive recordings with read-only diagnostics in a controlled local server run. Log the processing tick and order, incoming and previous raw damage, pre/post health and counters, target equipment and active item use, attacker server sprint and fall state, and emitted hurt/velocity events. Client timestamps alone cannot establish whether a hit was processed at 11 or 10. No additional live session was started for this implementation.

## Client targeting and server attack admission

These components model one opposing player in first-person Survival on a flat, loaded arena. The caller supplies when the client and server snapshots were sampled. A client pick yields an entity ID. A queued press can attempt that ID, the server can admit it, and damage can still be rejected by hurt resistance. [Mapped build template](https://github.com/lineargraph/Forge1.8.9Template) · [Vanilla 1.8.9 server JAR](https://launcher.mojang.com/v1/objects/b58b2ceb36e01bcd8dbf49c8fb66c55a9f0676cd/server.jar)

### Client pick

- The mapped scheduled duel defaults to `DuelConfig(targeting_yaw=TargetingYaw.HEAD)`. Use `TargetingYaw.BODY` to use the current local `rotationYaw` for the cached pick, as observed on Lunar and OneClient. Both modes use the same pitch, interpolated opponent box, stock trig table, item and click processing, and authoritative attack rules. The historical direct and legacy paths already pick with body yaw. See [live comparison and replay](../DUEL-FIDELITY-RESULTS.md#targeting-yaw-option-and-boundary-checks).
- Supply `ClientView` with client feet position, head yaw, pitch, and eye height. The default eye height is standing `1.62F`. `Entity.getPositionEyes` adds it to feet Y, and `EntityLivingBase.getLook` uses head yaw and pitch with the mapped float sine table. The tick pick in `Minecraft.runTick` uses partial ticks of 1 before it processes the click queue. Supply the view and the opponent's box at that pick rather than extrapolating the opponent from its server velocity.
- `player_bounds` builds a standing box of `0.6F` by `1.8F`, with feet at the center of the bottom face. Supply different dimensions or a different `Bounds` if the caller has a different pose. Mark the candidate unpickable if the client's non-spectator and collidable filters would exclude it. Transparency and target health are separate from those filters.
- `intersect_segment` checks the six faces as `AxisAlignedBB.calculateIntercept` does, using inclusive endpoints and vanilla's near-parallel cutoff. The caller can use it independently. `pick_player` expands the target by the entity collision border `0.1F` and handles an eye strictly inside the expanded box. `EntityRenderer.getMouseOver` traces 4.5 blocks for Survival blocks and rejects entity hit points beyond 3.0 blocks. Exactly 3.0 is eligible when nearer than the block-ray result. The distance is from the eye to the picked point.
- Pass an integer `floor_height` for the top of the solid flat floor. The scoped block trace handles a solid floor hit and Minecraft's last uncollidable air-cell `MISS`. Both set a distance limit when present. A floor hit can prevent an entity pick and produces a block result for input timing. Omit the height for an all-air trace. Terrain geometry and block actions remain outside this model.

### Input and server processing

1. Pass the cached pick, queued press count, held state, and existing miss counter to `step_attack_input`. Vanilla decrements a positive counter before draining presses. Active item use drains queued attacks without invoking `clickMouse`, even if item use is released in that branch. A processed miss sets the counter to 10 and suppresses later presses in the same tick. A floor click is a block action and does not set the miss counter.
2. Holding the attack key alone does not issue repeat player attacks. Multiple queued presses on an entity can send multiple attempts with the same cached target in one tick. `swing_calls` counts calls from queued clicks before animation rules. The final `sendClickBlockToController(false)` clears the counter if attack is released or gameplay does not have focus. This happens after queued clicks, so a previously blocked click stays blocked on the release tick. The function receives the queue after UI and hardware input handling.
3. For each attempted ID, use `admits_player_attack` with the server attacker and the player resolved in the attacker's world, if any. Supply server eye-to-eye visibility, PvP and team permission, and any respawn or damage protection. `NetHandlerPlayServer.processUseEntity` uses strict squared feet-to-feet limits of 36 when visible and 9 otherwise. It checks the identified entity with the current server positions. There is no second aim ray in this handler. Self-attacks are rejected in the simulator. Vanilla can disconnect the client for that invalid request.
4. Pass the admission boolean as `valid_target` to `resolve_melee_attempt`. Use the returned target state for subsequent attempts in the same server tick and apply the attacker's sprint or equipment changes in order. Advance hurt resistance at its own server update. A client miss generates zero attempted IDs and never reaches this path.

### Verification and limits

`bash test.sh` passes 13 targeting and attack tests plus the previous suites. A temporary headless JVM harness drove the mapped `EntityRenderer.getMouseOver` over an ordinary flat floor and compared pick type, hit point and look vector. All 5,180 cases matched exactly. It also ran mapped `Minecraft.clickMouse` and `sendClickBlockToController` with an instrumented controller and the documented input-loop order. All 384 cases agreed on attack counts, swing calls and the final counter. A stubbed server handler comparison matched 450 mapped `processUseEntity` cases for entity resolution, self-attack and distance admission. Server visibility and world lookup inputs were controlled in that comparison. PvP protections come from the mapped player damage path and have focused Python tests.

This verifies the scoped mechanics against Java. Live confirmation of click timing, packet arrival, and client and server state divergence still requires a controlled localhost capture. Client UI transitions, mouse event and render scheduling, target pose interpolation, multiple candidates, vehicles, non-Survival targeting, custom server rules, and world occlusion beyond the flat floor are outside scope. Supply observed or externally scheduled snapshots when those details matter.

## Player-to-player collision

`physics/collision.py` models one Survival player's post-travel push scan against one distinct neighbor. `CollisionBody` accepts feet position, existing motion, optional explicit bounds, and eligibility flags. It uses the same standing box helper as targeting by default. Supply the box corresponding to that world's pose if it differs from the standing box. [Mapped build template](https://github.com/lineargraph/Forge1.8.9Template)

| Mapped method | Rule |
| --- | --- |
| `EntityLivingBase.onLivingUpdate`, `collideWithNearbyEntities` | Travel runs before the push scan. The scan runs in the server world. It expands only the scanning player's X/Z bounds by `0.2F` and tests for strict intersection with the neighbor's actual box. Touching faces alone do not intersect. The neighbor must be non-spectating and pushable. |
| `EntityLivingBase.collideWithEntity`, `Entity.applyEntityCollision` | The scanner calls the method on its neighbor. For X/Z offset `d` from that neighbor to the scanner, set `m = max(abs(dx), abs(dz))`. Skip the impulse when `m < 0.01F` or either entity has no-clip. Otherwise let `r = float32(sqrt(m))`. Add `(d / r) × min(1, 1/r) × 0.05F × (1F − neighborReduction)` to the scanner and subtract it from the neighbor. The reduction is zero for ordinary Survival players. |
| `Entity.addVelocity`, `World.getCollidingBoundingBoxes` | The push modifies existing X/Z motion and leaves Y, positions and block clipping unchanged. The method sets the airborne bookkeeping flag, which differs from ground contact, and does not set the `velocityChanged` flag that causes melee's immediate player velocity packet. Ordinary players supply no solid collision box for terrain motion. |

Call `resolve_player_push` after the updating player's travel, with the neighbor's state at that moment. Carry both output velocities to subsequent events. A second player update can scan the same pair again, using the positions and motion then available. Exact horizontal overlap yields zero push. Vanilla's separate random replacement direction for near-overlap melee knockback still belongs in the knockback caller.

For server players, the living update is reached from `EntityPlayerMP.onUpdateEntity` during movement packet processing. An attack consumes the server motion present when its handler runs. On a fresh melee hit, the knockback calculation keeps half of the target's existing horizontal motion before adding the base impulse. If vanilla sends the immediate player velocity packet it then restores the saved pre-hit server motion. The receiving client applies the packet as a velocity assignment and subsequently moves using its own tick state. The client skips the regular living push scan, so its reported zero horizontal motion does not rule out residual motion on the server. The component leaves packet scheduling, event ordering between players, mounts, and terrain clipping to their respective callers.

### Verification

`bash test.sh` passes 43 physics tests, including six new collision tests. A temporary JVM harness matched both players' velocities exactly in 2,799 cases against mapped Java. Cases covered the small-offset threshold, vertical overlap, scan edges, pre-existing motion, no-clip, pushability and collision reduction. The harness also ran 28 server and 28 client `EntityLivingBase.onLivingUpdate` cases with a controlled travel step to verify that server pushing sees the post-travel position and that the same client update skips the scan. The harness supplied the world query through a stub using mapped box intersection and predicates. Multiplayer packet scheduling remains outside this comparison.

### Close-range normal punches

In the [ten-hit normal batch](../KNOCKBACK-EXPERIMENT.md#ten-hit-normal-punch-batch), hits 5, 8 and 10 were the only hits with box overlap at the last target-client sample. Using the observed positions and the exact push formula, compare the wire values to two illustrative histories. Start horizontal residual motion at zero and walk the consecutive pre-hit client samples that pass the push query. At each sample apply the vanilla ordinary-ground horizontal drag once, then one or two push scans at that sample's poses. At the hit, use the last client snapshot's vertical motion and observed attacker-to-target direction. This holds the scan schedule and drag constant as a sensitivity check. The samples do not establish the actual server schedule.

| Hit | Last separation | Consecutive nearby samples | Observed packet H | One scan per sample H / XZ error | Two scans per sample H / XZ error |
| --- | ---: | ---: | ---: | ---: | ---: |
| 5 | 0.587 | 23 | 0.482108 | 0.444319 / 0.053250 | 0.488662 / 0.039900 |
| 8 | 0.490 | 18 | 0.467754 | 0.439302 / 0.060617 | 0.478747 / 0.056757 |
| 10 | 0.132 | 24 | 0.446783 | 0.419909 / 0.183145 | 0.439840 / 0.185672 |

Horizontal magnitudes and Euclidean X/Z errors are in blocks/tick. All scenarios preserve the observed packet Y of `0.36075`. With zero horizontal residual motion, the X/Z errors were 0.089605, 0.084972 and 0.182769. Collision is a plausible contributor to the extra speed on hits 5 and 8, with substantial direction residuals. For hit 10, matching the wire vector with the final observed geometry would require about 0.365 blocks/tick of sideways pre-hit motion. The tested schedules leave that directional discrepancy unresolved. At this separation, differences between the interpolated client pose and the server pose can also change the inferred direction sharply.

To verify causation, capture a no-attack close pass and paired normal punches inside and outside the push region, with comparable equipment and no sprinting. On the controlled localhost server, log both positions and motions around each push scan and attack, in processing order, and compare them to the target-client recording. No new live test was started.

## Deterministic flat-ground duel

`physics/duel.py` composes the existing components. Create a `Duel` with two independent `PlayerSetup` values. Each specifies initial feet position, velocity, ground state, orientation, weapon and damage state, including armor, health and any preexisting resistance. You can seed server motion separately from local motion. Provide a seed for reproducible melee directions when the horizontal overlap rule is triggered. The duel uses a uniform unit direction in this case, with one random draw per qualifying fresh hit. Vanilla's overlap sampler has a different distribution.

```python
from physics.duel import Duel, DuelAction, PlayerSetup
from physics.movement import ClientMovement

first = PlayerSetup(ClientMovement((0, 4, 0), (0, -0.0784, 0), True))
second = PlayerSetup(ClientMovement((0, 4, 2), (0, -0.0784, 0), True), yaw=180)
duel = Duel(first, second, seed=7)
tick = duel.step(DuelAction(attack_presses=1))
packet = tick.attacks[0].velocity
target = duel.observe(1)
```

Actions supply movement keys, optional absolute aim, queued attack presses, held attack, sword use and optional selection of an unenchanted weapon. Armor is an initial total armor value. Weapon selection models the selected item directly without inventory or durability. `observe(player)` exposes local state and the immediately replicated visible opponent state. `duel.server` provides diagnostic server snapshots, including fall distance, residual motion and exact hurt resistance. A velocity update records the signed S12 wire components. The local client consumes those components before travel.

### Processing order

1. `step` supplies one input phase and one travel phase per player in ID order. `step_events` accepts a caller-controlled sequence of `ClientInput` and `ClientTravel` events. It can produce zero, one or multiple movement reports per player before a single server tick completes. Every report comes from simulated client travel and accepts no supplied pose or velocity. The returned event list preserves attack and movement handler order.
2. Client input syncs the previously selected slot before polling new actions. An outgoing attack syncs the resulting slot before C02. The server applies the effective attack attribute during the living update, so an immediately following attack may still use the previous value. Targeting uses the client's cached pick. Each admitted attempt consumes the current authoritative pose, sprint, attack attribute and resistance. Accepted health updates and any real wire velocity updates are delivered immediately to the corresponding client.
3. Each server movement report runs neutral-input living travel at the previously accepted pose. Its push scan uses the transient post-travel position and the neighbor's current position. The handler then rewinds position, uses packet yaw and lift to trigger the shared jump impulse when eligible, checks the report displacement against the flat floor, and publishes the report pose, ground state and fall distance. The movement report never supplies the client's motion.
4. After all queued handlers, the server-player tick decrements hurt resistance once. Hurt animation advances on the relevant client or living update. The first fatal attack stops later damage by the dead player. `DuelConfig.max_ticks` ends a surviving match as a draw. Death takes precedence over timeout.

### Verification and limits

`bash test.sh` covers equipment refresh, retained sprint-override motion, multiple reports around an attack, and collision before report application. The measured before/after comparison is in [DUEL-VALIDATION-RESULTS.md](../DUEL-VALIDATION-RESULTS.md#rerun-after-the-three-simulator-corrections).

The direct Duel interface uses a fixed order and immediate delivery. The causal scheduler below models clock and packet stages. The direct interface also accepts explicit event sequences. This model accepts trusted flat-ground reports and leaves vanilla correction packets, client UI phases and full item-use synchronization outside scope. Replay timing, blocking inputs, and simultaneous-opponent cases have the documented limits.

### Localhost validation framework

[DUEL-VALIDATION.md](../DUEL-VALIDATION.md) describes paired client recordings, read-only vanilla server hooks, and the replay commands. The replay seeds one duel from a settled baseline, compares its free-running state to the three streams, and reports same-input damage and shadow motion separately. Diagnostic samples do not feed back into the running prediction.

### Causal client and server scheduler

`physics.scheduler.DuelScheduler` advances a fresh `Duel` on independent integer nanosecond clocks. Each `TickClock` defines the first deadline, the default period, optional successive intervals and seeded interval jitter. For frame-based clients, `ClientFrameClock` polls a 20 Hz accumulator and runs catch-up ticks in a batch. Inbound work is drained once per frame, even in frames without a game tick. Inputs are requested by client ID and zero-based client tick. A clock can complete zero or several client ticks in one server step.

```python
from physics.scheduler import DuelScheduler, TickClock

scheduled = DuelScheduler(
    Duel(first, second, seed=7),
    client_clocks=(TickClock(), TickClock(phase_ns=15_000_000)),
)
frame = scheduled.step(lambda player, tick: DuelAction(attack_presses=int(player == 0 and tick == 0)))
view = scheduled.observe(1)
```

At a shared timestamp, deliver previously due packets, run due client frames in ID order, deliver their zero-delay sends, then run the due server tick. The scheduler also accepts an explicit tie order for mirrored experiments. The server drains its inbox in delivery order before decrementing resistance. Server packets generated at that boundary can enter an inbox immediately and are applied at the recipient's next frame. Every generated packet has a sequence ID and sampled transport delay. Generation, delivery and server processing or client application are timed separately. Per-connection FIFO is separate for each direction. `LinkTiming` configures each player's base outbound/inbound delays and jitter. The base round trip can range from 0 to 150 ms. The scheduler also accepts a custom `delay_ns(packet, sent_at_ns)` callback in place of link settings.

```python
from physics.timing import ClientFrameClock, LinkTiming, MS_NS, TickClock

scheduled = DuelScheduler(
    Duel(first, second, seed=7),
    client_clocks=(ClientFrameClock(TickClock(3 * MS_NS, 16 * MS_NS)),
                   ClientFrameClock(TickClock(15 * MS_NS, 66 * MS_NS))),
    links=(LinkTiming(15 * MS_NS, 5 * MS_NS),
           LinkTiming(90 * MS_NS, 60 * MS_NS, 12 * MS_NS, 8 * MS_NS)),
    timing_seed=19,
)
frame = scheduled.step_observed(
    lambda player, tick, view: DuelAction(attack_presses=int(player == 0 and tick == 2))
)
```

`step_observed` supplies the local client state and last applied opponent view before each input. The stage log and `duel.server` remain diagnostics. `python3 -B -m physics.timing_experiment --help` lists simulated link and clock controls and accepts both stored capture directories for comparison. See [timing and latency results](../DUEL-LATENCY-RESULTS.md) for the setup, distributions, deterministic combat scenarios and limits.

Mapped sources are `Minecraft.runTick` and `PlayerControllerMP` for control and item synchronization, `EntityPlayerSP.onUpdateWalkingPlayer` for sprint action and C03 emission, `PacketThreadUtil` and the dedicated server tick for main-thread handling, and `EntityPlayerMP.onUpdateEntity` for S06 health refresh. C03 payloads carry ground every tick, position when squared displacement exceeds 0.0009 or 20 reports have omitted it, and look when yaw or pitch changes. The last reported pose and counter start at the settled setup with counter zero. An omitted field uses the server pose when processed. C09 changes selection and leaves the effective attack attribute to the movement-driven living update. S19 hurt and S12 velocity are generated at the attack. Fresh S12s use the same wire encoding as the direct duel. Client health is carried separately on a subsequent movement-driven refresh. A movement report already queued after lethal damage can generate zero-HP S06 before the duel stops. The flat-ground model retains terminal pose and omits post-death travel. A player's local use state and authoritative C08/C07-style sword state can diverge while packets are pending. `DuelAction.use_released` can explicitly supply a release separately from the held-use sample. The default derives release from the held-use sample. The raw-edge replay is a sensitivity comparison because some live releases lack input callbacks.

Opponent targeting uses the receiver’s interpolated tracker pose. The scheduled default models fixed-point relative and absolute movement, distinct head rotation, and client-side hurt timing. It also models local sprint attack prediction and the cached head-yaw pick before C02. Tracker visibility, exact equipment/metadata scheduling, and render-time interpolation remain scoped approximations. See the [fidelity audit](../DUEL-FIDELITY-RESULTS.md). A zero-delay transport setting still has discrete processing boundaries. A result is decided on the server and further ticking stops at the outcome, so terminal in-flight client updates can remain unapplied. `Duel.step` and `Duel.step_events` retain the immediate-delivery interface for mechanics tests and the historical baseline.

The validation CLI defaults to causal mode with nominal 50 ms clocks, fixed ties and the mapped client. Use `--client-model legacy` for historical output. Client inputs come from each recording's aligned action proxies. Positions, motions, actual handler order and inbound packets stay outside the prediction after initialization. The measured blocking flag is available as a separately labeled sensitivity input. Live timing, replay changes and the remaining capture needs are recorded in [DUEL-VALIDATION-RESULTS.md](../DUEL-VALIDATION-RESULTS.md#causal-scheduler-rerun).

The follow-up matched both clients’ outbound and inbound packet streams to the server in FIFO order. See the [localhost timing measurements](../DUEL-TIMING-RESULTS.md) for the health refresh correction, raw-edge replay comparison and remaining order errors.

### Reference opponents and rollout benchmark

`physics.scripted.ScriptedOpponent` ports Easy, Medium, Hard and Max from `src/BotBrain.java` and the Forge mouse quantization. Create one instance per player per episode and pass only the player's applied `Observation` to `act`. Its output is a regular `DuelAction`. The simulator's targeting and damage rules still decide what happens. The port uses the local head yaw when the simulator supplies it. The benchmark uses `DuelScheduler.step_observed` in both scheduled modes.

```sh
python3 -B -m physics.benchmark --mode causal --episodes 320 --workers 1 2 4 8 10 --repeat 3
```

The same command can use `direct` or `latency`. `--profile /tmp/sword.prof` records a single-worker profile. See [DUEL-BENCHMARK.md](../DUEL-BENCHMARK.md) for workload, measurement scope and the optimization plan.


## Stage 1 terrain

See [terrain, void and longer fights](../TERRAIN-STAGE1.md) for coplanar block collision, edge sneak, the separate client floor feature lane, native parity, the explicit administrative end reason and the localhost runbook. Infinite flat ground remains the reference for existing recording replays and frozen benchmarks.


### Own sprint metadata

The mapped scheduled client receives the server's dirty sprint bit and watched
movement-speed modifier through its own inbound connection. They can change
the next local attack prediction independently of the local sprint timer and
last C0B report. Neither packet sets velocity. The legacy immediate duel
interface retains its synchronous mechanics scope. See the
[sprint packet controls and matched validation](../SPRINT-METADATA-VALIDATION.md).

### Sword durability and local use identity

The mapped scheduler and native event wave wear swords independently on dispatch and on server acceptance. The server's player-tick inventory scan coalesces changed slots and delivers them as ordinary inbound updates. An applied selected-slot replacement invalidates active use at the local player update, after the click and release branch. The server keeps its independently active stack until vanilla ends use. See the [stock controls and live incidence](../COMBAT-INTEGRITY-SWORD-USE.md). The wave library must be rebuilt for ABI 11.

### Sword durability modes for scheduled duels

`CombatRules(unbreakable_equipment=True)` suppresses modeled sword wear on both sides of a scheduled duel. `synchronize_blocking=True` independently emits an ordinary simulated release on implicitly invalidated local use, subject to the same outbound FIFO and handler clock as explicit use changes. Vanilla diagnostics keep both flags false. The native event-wave plan carries both fields in ABI 12. See [the integrity milestone](../COMBAT-NEXT-MILESTONE.md#simulation-rules) for scope and validation.
