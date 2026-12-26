# Minecraft 1.8.9 physics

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

The caller supplies finite hit-time inputs for a successful, fresh hit with base knockback applied, an unenchanted attacker, and a player target. Hit eligibility, resistance, damage, sprint state tracking, and enchantments are outside this function. For near-overlapping players the caller must supply a resolved outward X/Z direction. This keeps the function deterministic and lets the caller own random state. Collision or utility impulses can be reflected in the supplied pre-hit motion or handled by their own physics functions. This module does not advance a tick or own world state.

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
