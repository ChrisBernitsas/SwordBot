# Minecraft 1.8.9 melee knockback

`melee_knockback` takes the attacker and target positions, the target’s pre-hit velocity, and the attacker’s yaw and sprint state. It returns the target velocity at the point the server constructs the velocity packet. Positions are in blocks, velocity in blocks per tick, and yaw in degrees. Use `encode_velocity_packet` for the signed wire components and `decode_velocity_packet` for the velocity a client receives.

## Mapped source reference

The technical reference is the Minecraft 1.8.9 bytecode resolved by SwordBot’s Forge build, inspected with `javap -c`. The Loom artifact is `minecraft-mapped.jar` with MCP stable 22 mappings and Forge 11.15.1.2318.

| Class and method | Behavior used |
| --- | --- |
| `EntityLivingBase.attackEntityFrom`, `knockBack` | The base impulse points from attacker to target in X/Z. Vanilla halves each existing motion component, adds the horizontal impulse of strength `0.4F`, and adds `0.4F` on Y with an upper cap of `0.4F`. When horizontal squared separation is below `1e-4`, vanilla samples a replacement direction. |
| `EntityPlayer.attackTargetEntityWithCurrentItem` | With an unenchanted sprint hit, add `0.5 × (−sin(yaw), cos(yaw))` on X/Z and `0.1` on Y after the base cap. For a player target the server builds `S12PacketEntityVelocity` and then restores the target’s saved pre-hit server motion fields. |
| `MathHelper.sqrt_double`, `sin`, `cos` | The normalization square root is rounded to Java float. The yaw calculation uses Java float arithmetic and the 65,536-entry sine table’s index rules. Python evaluates the requested table entries on demand. |
| `S12PacketEntityVelocity` | Clamp each component independently to ±3.9, multiply by 8000, then truncate toward zero. Decoding divides by 8000. |
| `NetHandlerPlayClient.handleEntityVelocity` | The client applies the decoded packet velocity. Subsequent drag, gravity and collision belong to the client movement step. |

The caller supplies finite hit-time inputs for a successful, fresh hit with base knockback applied, an unenchanted attacker, and a player target. Hit eligibility, resistance, damage, sprint state tracking, and enchantments are outside this function. For near-overlapping players the caller must supply a resolved outward X/Z direction. This keeps the function deterministic and lets the caller own random state. Collision or utility impulses can be reflected in the supplied pre-hit motion or handled by their own physics functions. This module does not advance a tick or own world state.

## Verification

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
