# Overnight checkpoint review and first Bedwars terrain curriculum

The experimental Hypixel trainer is independent of this worktree. Its final two-lineage checkpoint and evaluation records are the inputs for the next review. The experimental knockback profile remains a hypothesis. Vanilla 1.8.9 is the mechanics reference.

## Review after the run finishes

The working review keeps A223 and B223 fixed and selects quarter, midpoint, three-quarter and final cuts for each new lineage. It also includes each lineage's strongest complete dual-profile working evaluation that has a saved bundle. That choice adds a candidate to the fresh comparison. Confirm an improvement with the new panel before selecting a checkpoint. The final promotion holdout is outside this procedure.

Run from this worktree once the trainer has written its final `finished` event. Omit `--execute` to inspect which checkpoints the review will use. The command reads existing artifacts and writes a new directory in this worktree.

```sh
cd "$HOME/Desktop/Bedwars AI/SwordBot-terrain-fall"
PY=../SwordBot/out/rl-venv/bin/python
ART=../SwordBot-native-tracker/out
"$PY" -B -m learning.overnight_checkpoint_review \
  "$ART/resident-hypixel-overnight" "$ART/resident-league-review-models" \
  out/overnight-working-review \
  --workers 6 --pairs 48 --caps 4 6 8 10 12 15 20 30 \
  --suite "$ART/v2-live-review/pvp_eval" \
  --independent adaptive-strong --independent blocker-strong \
  --independent comboer-strong --independent evader-strong \
  --independent tuned-strong --execute
```

The full panel is deliberately expensive. Run a 1-pair smoke in a separate output directory before allocating the full evaluation. The 48-pair panel yields 96 mirrored bouts per cell and crosses four armor assignments, three distances and four directional RTT assignments. The learner and modern checkpoint opponent receive the specified cap. Scripted and legacy controls keep their established cadence, so a script's win-rate change is an intervention on the learner cap. Each side has its own seeded client clock, sampling and link. Score outright W/L/draw/timeout separately and count a timeout or draw as half a win only for competitive score. The reciprocal panel includes final and working-best challengers against each other and both 223M references. Compare changes on paired seeds and use the unrounded match counts for uncertainty intervals.

The review writes a training-curve CSV from the old working panel, checkpoint provenance and hashes, per-duel results, per-condition summaries, and a separate no-voluntary-reentry pursuit probe under vanilla rules. Rank checkpoints on both sampled direct cross-play and retention at 30 CPS. Inspect weak cells at 6 and 12 CPS, long starts and disadvantaged equipment. Keep the duel cap and unenchanted gear in this review so it measures changes in the original domain.

- For pursuit, report visible and server reach recovery, time to recovery, and closure against the escape-only opponent. Use the direct sprint controller as a physical opportunity control.
- For held-out re-entry, compare first-hit and incoming damage margins per completed excursion, with success and failures. The timed human recreation remains a diagnostic opponent.
- For combos, a streak here means consecutive accepted hits from the same side with at most 20 server ticks between hits. A return hit interrupts a streak. Report the full streak measures alongside damage overrides rather than treating every acceptance as fresh knockback.
- Compare accepted hits and damage per requested tap, actual swings and generated attack packets, far input rates per far decision, and pursuit closure per receding tick. Sprint stop/restart within 200 ms and jumps on the first decision after velocity application are candidates for a technique. They do not establish intent or a causal benefit. Do not promote a checkpoint on higher action frequency.

## Mapped mechanics and validation

The local authorized MCP stable 22 build gives the movement path `NetHandlerPlayServer.processPlayer` → `EntityPlayerMP.handleFalling` → `Entity.updateFallState` → `Block.onFallenUpon` → `EntityLivingBase.fall`. The authoritative accumulation is a double position difference subtracted from the previous Java float, rounding once to float. A grounded report uses the distance accumulated *before* that report. On an ordinary solid block with no Jump Boost, the raw damage is `max(0, ceil(float(fallDistance - 3)))`. Thus a geometric drop height need not equal the value used by the handler. Normal armor points and sword block do not reduce fall damage. General Protection can reduce it. Landing shares the raw-damage resistance window with melee, including stronger overrides. A fresh fall raises the hurt state and marks velocity dirty, with no attacker impulse. Model S12 uses existing server motion at the tracker pass, or at an intervening accepted melee hit that consumes the flag. Health is reported at the next movement handler's entity update. Clients that stop processing at a natural episode end can still have undelivered updates.

Sharpness adds 1.25 HP per level to the selected sword after multiplying the effective attack attribute for a critical. The hotbar selection and attack attribute retain separate timing. The kit adapter associates Sharpness with the exact starting sword type in the current one-sword-per-material model. General Protection levels I–IV contribute raw EPF 1, 2, 3 and 5 per piece. The damage roll clamps total raw EPF at 25, selects `ceil(EPF/2) + nextInt(floor(EPF/2)+1)`, and caps the result at 20. It applies after melee armor/block, and on top of raw fall damage. The testable per-arena RNG uses Java's bounded-int algorithm. Its seed is independent of overlap/transport streams and cannot reconstruct the actual server's global enchantment RNG from traces. Frozen policies retain their observation widths and receive no server-side enchantment state. Equip fixed kits in the first comparison and report the enchantment-observation gap before expanding policy inputs.

Scope covers ordinary full blocks and trusted Survival movement reports. Slime, hay, cobwebs, fluids, ladders, Jump Boost, Feather Falling, item durability, Inventory/NBT switching, arbitrary partial collision shapes and corrections from server movement validation need separate work. Void elimination is still immediate at the arena cutoff. Actual vanilla below-world damage can kill later. Opponent tracker interpolation remains the existing pose model. The ABI 10 simulator library must be rebuilt for this worktree. The ABI 9 library and all training artifacts used by the overnight job stay unchanged.

### Localhost controls

Perform these after the overnight run and only on an isolated loopback server. The new fall trace hooks compile against the pinned 1.8.9 server. They log the entry and return of `DamageSource.fall` separately from PvP and include authoritative state. Use the existing passive recorder JARs.

1. In this worktree run `bash server.sh --duel-trace --isolated-world`. Connect exactly two clients to localhost. After loading the trial area in spectator mode, run `"$PY" -B -m diagnostics.terrain_lab commands --layout drop` and enter the commands in that disposable world's console. Save `"$PY" -B -m diagnostics.terrain_lab layout --layout drop > out/fall-layout.json`. Keep side B away from the drop. Start both client recorders with J. Use Survival with natural regeneration disabled, no effects and no spawn protection in the measured window.
2. Set A to `-443.5 7 -620.5 -90 0`. Walk east off the short ledge without jumping, release movement once falling and wait for the landing. This checks the no-damage boundary. Then set A to `-437.5 9 -620.5 -90 0` and repeat. The recorded pre-landing distance is the prediction input. Reset health and wait at least one second between trials.
3. Repeat the larger drop wearing ordinary diamond armor and holding block through landing. Compare both with the unarmored drop. For a separate Protection sample, equip full Protection IV diamond, repeat with the same approach, and compare the observed loss with the predicted interval. Run the short/large drops twice each before adding other cases. Add a higher drop with low HP to test lethal landing and distinguish it from the void.
4. Once passive landings match, arrange a punch immediately before a landing. Use a sufficiently tall drop to exercise both rejected landing damage and a larger landing override within the resistance window. Classify each attempt by actual server order and raw landing amount, including misses. Run the independent Sharpness controls in [BEDWARS-ACTIONS.md](BEDWARS-ACTIONS.md#enchantment-gate) before enabling enchanted training.
5. Stop both client recorders with J, then the server normally. Preserve all three raw captures. Run `"$PY" -B -m diagnostics.fall_damage_review SERVER_JSONL` on an unenchanted session or add `--protection-epf 20` on a separate full-P4 session. The checker compares raw amount, acceptance and health interval at each fall handler. The trace and client packets establish movement order, S19/S12/S06 timing and whether the player was grounded. Use the [bridge controls](TERRAIN-STAGE1.md#prepared-localhost-validation) for ledges, sneaking, knockback direction and void timing.

## Proposed mixed curriculum

[The arena adapter](learning/bedwars_terrain_curriculum.py) takes `TerrainCurriculum(stage, max_ticks, enchants=False)` as `PoolLeague(configure=…)` in the resident collector. Starting HP, gear, clocks, CPS and layout use independent streams, with the original close-range rehearsal preset preserved. Stage 0 uses a walled 48×48 interior, 90-second administrative cap, and independently drawn unenchanted leather/wood and Bedwars iron/wood kits. Support unenchanted full-diamond reference bouts via the existing benchmark. The opt-in gear pool adds permanent leather with diamond leggings/boots and a Sharpness I iron sword, plus full Protection IV diamond and a Sharpness I diamond sword. The P4-Hacker opponent remains a separate opponent. The gear gate requires the localhost controls above before setting `enchants=True`.

Keep two lineages and the established 55% current/peer self-play, 20% archive, 5% specialist, 10% scripted and 10% rehearsal mix. Preserve independent weighted CPS with 50% at 30 and both directional latencies. Extend starts through 12–16 blocks alongside close and 7–10-block games.

| Stage | New non-rehearsal arena mix | Gate before progressing |
|---|---|---|
| 0 | 100% bounded flat | Dual physics working checkpoint review, longer bouts complete naturally, and sustained sampled 6/12/30-CPS flat retention. |
| 1 | 90% bounded flat, 10% platforms | Local platform parity, deliberate edge recovery on held-out pushes, and few unforced void exits on wider layouts. |
| 2 | 80% bounded flat, 7% platforms, 8% bridges, 5% ledges | Close gaps and survive realistic bridge approaches, including asymmetric ping. Verify crossings, crouched edge recovery and landings live. |
| 3 | 65% bounded flat and 35% mixed platforms, bridges, walls, ledges and irregular layouts | Generalize across held-out orientations and layouts while retaining flat strength. |

Use the zero-initialized `TerrainActor` residual over the frozen V2 prefix so initial logits agree. Native local voxels distinguish occupancy and validity for the loaded static map. Treat an edge or wall as geometry available from the client, with no future pose, true remote state or scripted input leakage. Use the existing observation-only edge guard as a safety specialist alongside unguarded and pressure opponents. Evaluate void awareness, recovery probability after a controlled lateral S12, deliberate disengagement, closure and knockback redirection against fixed references. Action and terrain changes should remain separable. No mutable blocks, breaking, placement, inventory extension or new goal reward is enabled.

Natural defeat remains terminal. Collector cuts and 90-second administrative caps bootstrap the current critic without creating a defeat or a win. No positive reward is paid for surviving longer. A neutral cap can still make hiding attractive if the critic is miscalibrated. Track censoring, kill latency, time in contact and prolonged one-sided retreats. Re-evaluate on 90- and 150-second caps. Delay progression when caps rise or engagement vanishes rather than declaring high timeout rates acceptable. For the first stage, use measured flat retention and uncertainty intervals to choose practical thresholds on an independent development panel before optimization. Keep the final holdout sealed.

Single-process terrain fragments, local voxels and bootstrap cuts already have regression coverage. The next production gate is a small sharded terrain actor and Adam migration/resume check, including historical snapshots with a terrain residual. The existing sharded overnight launcher still uses the frozen flat observation and does not select the new curriculum. No sustained terrain run is authorized by this preparation.

## Throughput

The active run log showed a median of 65.7k server ticks/s over 1,000 recent collection-plus-PPO updates. The previous peer-heavy resident benchmark reached 66.4k server ticks/s across both-player simulation, with 0.326 s for collection and 0.419 s for PPO at 1,536 × 32 learner decisions. At the user's 8.65-hour snapshot, 769M new decisions per lineage imply about 49.4k combined learner decisions/s including evaluation overhead. A cumulative server tick counter includes initialization from prior runs. Do not divide that total by the new run's time to estimate new throughput.

Plan provisionally for 40–55k combined server ticks/s or roughly 30–42k combined learner decisions/s during the early mixed terrain stage. At that rate 120M additional decisions per lineage would take about 1.6–2.2 hours before external evaluation. These are planning estimates. Re-measure with matched widths, archive density, cap and opponent mix once the overnight process exits. Record both units and peak parent/worker RSS. Capture cold setup, reset latency, native geometry and encoding, Python dispatch, historical inference, worker barrier, tensor assembly and PPO forward/backward/Adam separately. The likely priorities are tensor/loss preparation and PPO compute, then archived-policy groups and scripted dispatch. Measure local voxel encoding and wall queries before specializing them. Earlier CPU sampling/inference beat MPS end to end even when MPS forward alone was faster.

## Completion follow-up

The [overnight review](HYPIXEL-OVERNIGHT-REVIEW.md) records the completed checkpoint
panels, selected localhost models, pinned-vanilla fall and enchantment results,
live terrain trial instructions, sharded preflight and measured throughput.
It supersedes the planning-only sharded gate and throughput projection above.
