# Multiscale terrain observations

The opt-in `multiscale-support-v1` schema preserves the 253-value radius-two XYZ voxel grid and adds 536 values. The local grid keeps its cell order and features. In the Java multiscale path, an unloaded chunk is marked unknown in both the local grid and the new channels. The old Java export retains its original sampling behavior.

## Feature layout

Each anchor contributes 268 values. Own feet come first, followed by the last interpolated opponent feet in the observing client's state. Each anchor begins with its validity and a center column. Eight rays then run clockwise from world north, with diagonal strides rounded to the nearest cell. Each ray reports an edge triple followed by ten column triples.

- Edge triple is `(step/16, confirmed_drop, visibility_stop)`. A ray scans through step 16 one sample at a time and stops its edge search at the first unknown column or at a support drop more than one block below the anchor's integer feet Y. At a clear 16-step horizon both flags are zero. Fractions describe sampled steps rather than continuous distance to the collision boundary.
- Column triple is `(known, full_block_in_band, relative_surface/8)`. Near samples are at 2, 4, 6, 8, 12 and 16 blocks. Sparse longer-range samples are at 24, 32, 48 and 64. Relative surface height is the highest full block top with the block itself in the band `[floor(feetY)-8, floor(feetY)+3]`. Known empty is `(1,0,0)`. Unknown is `(0,0,0)`. A higher column is evidence of geometry and can be a wall.
- An unavailable opponent anchor is all zeros. The live controller normally requests a decision only with a valid visible target. Simulator arenas have an initialized packet-derived opponent view and completely loaded static geometry. Live support comes exclusively from the observer's loaded chunks. The mapped 1.8.9 client provider always returns true from `chunkExists`, so the adapter checks the returned chunk's `EmptyChunk` behavior to distinguish missing columns from loaded air.

This is a sparse representation. It can miss terrain between rays and above or below the vertical band. It does not encode connected walking routes, partial collision shapes or mutable terrain in simulated bouts. Java samples the current chunk contents on each decision. No server coordinates, future tracker updates or arena fall cutoff are encoded. Simulated training does not yet randomize client chunk visibility.

## Compatibility and verification

The 32-unit support residual starts with an exactly zero output layer. Both original actor branches, the privileged critic, their optimizer moments and all action heads are retained. The existing logits and attack masks are unchanged for inputs with the same radius-two prefix. Old and multiscale opponents can share a native collector. Each receives only its own observation width. Frozen TRN1 and earlier Java binaries still load. TRN2 records the additional weights.

- The repository suite passed 317 tests plus the Java runner checks. Python and native trajectories matched over persistent resets and fragment cuts with multiscale active, a nonzero support residual, elevated platforms, asymmetric delays and mixed rolling CPS. Compared fields included all observations, actions, action likelihoods, rewards and bootstrap rows.
- Java compiled against the installed mapped 1.8.9 dependencies. Tests matched unknown, empty, elevated, changed and absent-opponent fixtures. The full-link Java fixture matched Python features exactly and decoded identical sampled and greedy actions. The two migrated production initializers were also tested on 1,024 rows each with bit-identical pre/post-migration logits, 10 preserved actor optimizer states each, and 547 Java fixture decisions combined. Maximum Java logit difference for these initializers was 0.00000381. The test did not run an in-game capture.
- The migrated actors ran a small read-only smoke through the normal working panel callbacks. Checkpoint inputs were read from the completed iteration-245 source. Model exports used temporary files.

## Measured throughput

Bounded local benchmark on the M4, using the full sharded resident collection and PPO path. Each row has five 49,152-decision updates, four timed after warm-up. Both arms used width 1,536, fragment length 32, six collection workers, four learner threads, stage-one elongated geometry, lower CPS distribution and the same starting actor, critic, optimizers and opponents within a lineage. Memory is process peak RSS, so parent and worker figures should not be summed.

| Initializer | Features | Decisions/s | Server ticks/s | Collection s/update | PPO s/update | Parent peak MiB | Largest worker peak MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A-low245 | Radius two | 38,075 | 38,647 | 0.62 | 0.63 | 1,053 | 535 |
| A-low245 | Multiscale | 31,446 | 31,855 | 0.73 | 0.83 | 1,401 | 522 |
| B-low245 | Radius two | 38,114 | 38,624 | 0.57 | 0.69 | 1,110 | 565 |
| B-low245 | Multiscale | 24,334 | 24,716 | 0.90 | 1.08 | 1,036 | 527 |

The short sample puts the throughput cost at about 17–36%. Worker terrain encoding including row assembly rose from about 15–16 ms to 47–51 ms per update on the slowest shard. The larger rollout tensors and additional actor branch also raised PPO time. Measured PPO rollout/learner likelihood parity was exact in all benchmark runs. Use the short matched learning pilot to decide whether the new input earns back that cost. The 30M overnight pilot would need roughly 36 minutes of active collection and updates at these measured rates for the two lineages combined, plus evaluation and checkpointing.

## Matched pilot and overnight

The launcher reads the original A-low245 and B-low245 iteration-245 bundle.
The small pilot uses 1,572,864 decisions per lineage per arm (32 updates),
with the same seed, environment, CPS distribution and stage-one schedule.
It runs the standard development panel at initialization and after training.
It compares edge and repeated knockback survival, unforced void exits,
pursuit, flat combat and 30-CPS retention, and damage per tap. It stops the
comparison if an arm fails to finish its exact budget and endpoint review.
The promotion holdout is excluded. A short pilot is an early check for
harm and meaningful signal rather than a final promotion decision.

The overnight plan uses the original exact 30,001,152-decision pilot and
independent continuation and progression gates. It keeps lower-CPS
randomization, independent latency, early fall elimination, longer P4
fights, rehearsal and the existing historical, specialist and self-play
mix. See [the original overnight plan](ELONGATED-TERRAIN-OVERNIGHT.md) for
terrain proportions, gate sample sizes, thresholds and eight-hour stop
behavior. The full learning pilot and overnight run were prepared for
manual launch.

```bash
cd "$HOME/Desktop/Bedwars AI/SwordBot-multiscale"
SCRIPT=scripts/multiscale-terrain-overnight.sh
PILOT="out/multiscale-pilot-$(date +%Y%m%d-%H%M%S)"
RUN="out/multiscale-overnight-$(date +%Y%m%d-%H%M%S)"

# Inspect both arms or start the small comparison.
bash "$SCRIPT" pilot-preview "$PILOT"
caffeinate -i bash "$SCRIPT" pilot-launch "$PILOT"
bash "$SCRIPT" summary "$PILOT/control"
bash "$SCRIPT" summary "$PILOT/multiscale"

# Preview the overnight configuration, then launch manually after review.
bash "$SCRIPT" preview "$RUN"
( set -o noclobber; nohup caffeinate -i bash "$SCRIPT" launch "$RUN" \
    > "${RUN}.launch.log" 2>&1 < /dev/null ) &
bash "$SCRIPT" monitor "$RUN"
bash "$SCRIPT" summary "$RUN"
bash "$SCRIPT" stop "$RUN"
```

Keep the value of `RUN` when opening a new Terminal. Use the preceding run
directory as the third argument of `preview` and `launch` to resume into a
fresh path. A resume uses the same observation schema and counts previous
elapsed time against the original cap. To stop the small comparison, pass
the currently active arm directory to `stop`.

On a new checkout, build the local library before previewing:

```bash
../SwordBot/out/rl-venv/bin/python -B -c \
  'from physics.native_event_wave import build; build("out/wave-multiscale-abi12.so")'
```

The fallback remains `scripts/elongated-terrain-overnight.sh` in the
`SwordBot-terrain-fall` worktree. It starts a fresh run from the original
checkpoints with the original features.
