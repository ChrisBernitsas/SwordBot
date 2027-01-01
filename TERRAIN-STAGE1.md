# Stage 1 terrain and void combat

The [resident terrain follow-up](NATIVE-TERRAIN-SPECIALISTS.md#terrain-and-fidelity) integrates automatic reset, bridges, full-block elevations and walls. The scope below records the original stage-1 validation.

The Python reference supports immutable rectangular platforms, one-block-wide or wider bridges, and air between them. Footprints use integral half-open X/Z intervals. The block layer lies immediately beneath a shared configurable top Y. An empty platform list is open void. The scheduled simulator uses the same geometry for client travel and picks and for authoritative movement and visibility. Local and server states, report ordering, knockback packet delivery, and applied motion remain separate. The existing flat configuration still uses the infinite floor and the original timeout behavior.

## Mechanics and scope

- Use `DuelConfig(terrain=bridge_arena(width=1), max_ticks=1800, administrative_limit=True)` for a 90-second administrative cap, or `max_ticks=None` for natural termination. Spawn points can be airborne in the gap. Full-height movement resolves Y, then X, then Z against solid block volumes. A player may step past the edge on a grounded tick and begin falling on a subsequent tick. Horizontal sides block travel from below the deck.
- Grounded sneak reduces horizontal displacement in 0.05-block increments, checking X, Z, then the combined diagonal against the player box translated down one block. Sneak edge trimming alone does not set a collision flag or clear horizontal velocity. This can hold a player slightly past the block edge because the body has width. The guard is absent once airborne. A received vertical knockback impulse can therefore lift a crouching player and allow later horizontal motion to carry them over the edge.
- The local 1.8.9 server's `pk.d(DDD)` disassembly shows the grounded/sneaking check, the downward support offset and the 0.05 increments. The axis order follows mapped `Entity.moveEntity` and `AxisAlignedBB.calculate*Offset`. These checks establish the algorithm and constants. Python/C++ differential tests verify the implementation under the modeled scheduler. The [live bridge-edge replay](TERRAIN-EDGE-RESULTS.md) confirms the grounded sneak stop and ordinary void trajectory.
- A server movement report below the configured `void_y` (default −64) eliminates the player, sends health through the existing packet path and gives a natural void outcome. Crossing at exactly the plane does not eliminate. Two eliminations processed in the same terrain server tick draw. Natural outcomes take precedence over the administrative cap on that tick. This plane is an arena adjudication rule. Vanilla begins out-of-world damage below Y=−64 and may take multiple ticks to kill. Compare live movement through first crossing, and measure the delay to health loss and death separately. Ordinary fall damage on landing, step-up, irregular block shapes, dynamic blocks, game-mode protections and server movement corrections are outside Stage 1.
- The native wave implements the same terrain, uses the same trusted movement reports, and exposes explicit end reasons through `wave.end_reasons()`. Set `Fixture.fight(..., world=terrain, end=Deadline.TRUNCATE)` for an administrative deadline at the final scheduled server tick, or `Deadline.OPEN` to keep a living arena running through a finite supplied clock window. Supply later clock entries ahead of time for additional waves. Rebuild the library for ABI 6.

## Policy observations and longer fights

`local-floor-v1` is separate from frozen flat policy schemas. `floor_patch` encodes a configurable square of known and solid cells centered on the applied local pose. Coordinates align to world axes and the subcell offset is explicit. Known air and unknown cells have different masks. The native `wave.floor_patches(radius)` returns contiguous float32 rows at the same client decision boundaries as V2. Stage 1 assumes the static local map is loaded. The Python adapter can mask cells outside a client-known region.

Future observations can extend `ClientWorldPercepts` with independently versioned nearby block, inventory and visible entity channels, each carrying an observation time and validity mask. Populate inventory from known slots and entity channels from applied tracking. Distinguish known empty, unknown, stale and removed entities or blocks using their client-observed status. `TacticalGoal` is explicit scenario/strategic input, so surviving, disengaging, crossing a bridge or holding a route can later have their own completion events and rewards. None of these future channels gives the actor authoritative world state or changes the frozen V2 features.

The 15-second timeout remains part of the existing benchmark and sustained-run configuration. For future training, use natural objectives and treat an administrative limit as a censored trajectory with its own outcome count. A collector budget can cut a trajectory without ending the arena. At either kind of live boundary, bootstrap from the frozen critic evaluated at the next causal learner decision, without adding a loss reward. A true outcome terminates the trace with zero bootstrap. Report defeats, draws, truncations, cut lengths, objective completion and censored duration separately.

The feed-forward PPO update accepts explicit `FragmentEnd` values for these cases and keeps the original GAE and outcome-calibration behavior for complete duels. A future persistent collector should retain per-arena world, packet queues, opponent state, RNG and input history between collection windows. Stop at a learner decision for critic bootstrapping, preserve the rollout policy through collection of the fragment, and tag each fragment with policy version and episode identity before the synchronous update. For a native administrative reset, collect the last value with an open clock window that includes the boundary before discarding the arena. Recurrent fragments also need a stored or replayed hidden-state prefix. The sustained collectors still collect complete flat-ground duels and do not use this path.

## Prepared localhost validation

These commands operate on the separate terrain worktree and reuse the current passive recorder and diagnostic agent. No live sessions were launched during implementation.

1. Use a disposable world on the existing localhost-only server. Build the lab recorder and install exactly one copy on each test client when ready. Start `bash server.sh --duel-trace --isolated-world`. Connect exactly two test clients to localhost. Position them near `-442.5 6 -623.5` in spectator mode to load the area safely. Generate the console setup and its replay layout in the terrain worktree.

   ```sh
   PY=../SwordBot/out/rl-venv/bin/python
   "$PY" -B -m diagnostics.terrain_lab commands
   "$PY" -B -m diagnostics.terrain_lab layout > out/terrain-layout.json
   ```

   Execute the printed fills in the disposable world only. They clear the blocks down to Y=0 around the test footprint and install two stone platforms and a one-block bridge at Y=3. Teleport onto solid starting points at Y=4 before switching to Survival. Wait for respawn protection, disable toggle sprint and begin both recordings with J. Keep unenchanted equipment or empty hands as specified. Use console teleports and healing outside scored windows.

2. **Grounded sneak and ordinary fall.** Teleport A to `-442.50 4 -616.50 -90 0` on the bridge. Park B on the room at `-442.50 4 -623.50 0 0`. Hold sneak and W on A for two seconds, then release both and wait one second. Repeat the reset without sneak and hold W for one second, release and watch A fall. This isolates the supported edge, grounding delay, free-fall trajectory and point where vanilla starts void damage. Press J before respawning if the recorder is still active, then restart it for the next trial and label the files.

3. **Normal knockback at an edge.** Put A at `-442.45 4 -622.50 -90 0` and B at `-440.25 4 -622.50 90 0`. Both hands empty. Land one stationary punch from A. Keep B's movement keys released. Reset, heal, wait for resistance and repeat with B holding sneak at impact. Two operators or a verified held sneak state are needed for this pair. Classify by recorded sneak and ground state, because switching focus can release the key. This isolates S12, the first airborne tick, horizontal displacement and eventual survival. A crouch in the first tick is compatible with a later fall.

4. **Bridge crossing and landing.** Reset A to `-442.50 4 -621.50 0 0`. Have A walk straight onto the bridge, stop and jump once in place, then walk into the opposite room. Keep B stationary away from the path. This checks uninterrupted support and landing at the bridge seams. Include a diagonal sneak check from the room corner if the cardinal result differs from the model.

Stop both client recorders, then stop the server normally. Preserve the raw files, the printed world setup, layout, trial labels and reset points. The recorder captures sneak key and entity state. The server includes sneak in boundary snapshots. Void is not a player-source damage-handler event in the current instrumentation. Use server position and S06 health to locate threshold crossing and actual death.

For each trial use the usual tick anchors and run the comparison with explicit terrain geometry.

```sh
"$PY" -B -m physics.validate_duel SERVER_JSONL A_JSONL B_JSONL \
  --terrain out/terrain-layout.json --targeting-yaw body \
  --after SERVER_TICK A_TICK B_TICK --ticks 35 --attack-source edge --events
```

Use `--packet-trajectories` with the same layout to test passive S12 motion independently from attack dispatch. Record the cross-stream timing uncertainty, edge position, grounded transitions, applied velocity, falling trajectory and room-to-bridge seam behavior. In the void trial, report the first server/client below-plane ticks and vanilla health history separately. Avoid using model/vanilla death-time difference as an alignment adjustment.

## Verification

Focused tests cover missing support, Y-before-X contact, side collision and recovery from below, cardinal and diagonal edge guards, upward knockback with both stances, real end reasons and native open windows, observation masks, and bootstrapped partial credit. The native comparison includes 32 seeded terrain combat duels with mixed equipment and input schedules, opposing clock order, asymmetric latency and catch-up. It compares packet order, hit results, motion and terminal state against Python. Existing flat-ground suites run alongside these checks. No native throughput benchmark or training run is part of Stage 1.

## Next-stage landing and kit controls

[The next terrain stage](BEDWARS-TERRAIN-NEXT.md#mapped-mechanics-and-validation)
adds ordinary solid-block landing damage and opt-in enchanted kits in both
simulators. Its localhost drop controls supplement the bridge validation above.
Existing flat-ground checkpoints retain their observation and action contracts.
