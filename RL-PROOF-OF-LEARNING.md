# Initial flat-ground proof of learning

The sections below describe the broader proof-of-learning protocol, the bounded first pilot, and its measured results. Use the Python causal scheduler with `DuelConfig(targeting_yaw=TargetingYaw.BODY)` for the Lunar/OneClient-oriented experiment. Use stock head yaw for a held-out comparison. The option changes the pick ray. The same server rules, packet scheduling, interpolation, and click dispatch apply in both modes.

## Environment and inputs

- Use first-person Survival duels on the flat floor, with 20 HP, equal 20-point armor and unenchanted diamond swords, matching the benchmark. Disable blocking and item switching for this run. End on death or 360 server ticks. Start 3.2–4.8 blocks apart at random headings and with small, seeded aim offsets. Assign the learner to either slot with equal probability.
- Make one policy decision per local logical client tick (nominally 20 Hz), via the scheduler's observation callback. Keep key levels in effect until the next decision. Emit zero or one attack **press** per decision, as a complete tap, with `attack_held=False` after polling. Consecutive taps are legal. The picker, miss counter, local sprint prediction, FIFO delivery and server damage decide the outcome. Physical press bursts and held-input experiments remain available to the simulator separately.
- Use two ternary movement axes (backward/neutral/forward and left/neutral/right), two binary levels (jump and dedicated sprint), one binary attack tap, and two relative mouse axes. Quantize each mouse axis to integral counts. Start with sensitivity .5 (~.15° per count), bounds of ±400 counts yaw and ±266 counts pitch per decision, and vanilla pitch clamping at ±90°. Use the same float32 mouse conversion as the scripted opponent. The counts limit is an experiment control comparable to Max, so report it with each run. The policy has no absolute-aim or target-ID action.
- Build features from `Observation` and the policy's own prior controls. Use own applied motion, own HP, ground/sprint flags, hurt animation and view angles; opponent relative feet position in local view coordinates, body/head yaw and pitch, visible ground/sprint and hurt animation; and finite differences of observed relative positions and own pose, using elapsed local time. Encode angles as sine/cosine. Normalize distances and motion with fixed scales and clip extrema explicitly. Supply validity masks for unavailable features and episode-start derivatives. Exclude opponent HP, instantaneous server velocity, hurt resistance, actual link delay, entity IDs, and ordered server events. Keep rewards and evaluation counters on a separate interface. Do not feed previous privileged reward into the policy.
- Start with a width-64 MLP and 64-unit GRU feeding factored action heads and a value head. Reset hidden state at episode start. For recurrent PPO, retain hidden state at rollout boundaries, mask resets inside a sequence, and train with contiguous chunks of 32 decisions. Use independent RNG streams for scenarios, opponents, links, clocks, exploration and slot assignment.

## Training and evaluation protocol

1. Use four Python rollout workers. Start with a 100,000-duel-step smoke run to measure actual inference, update and collection throughput and confirm the seed/reset/evaluation pipeline. A starting PPO configuration is 256 learner decisions per worker per rollout, four epochs, learning rate `3e-4`, discount `.995`, GAE `.95`, clipping `.2` and entropy coefficient `.01`. Document changes before comparing runs.
2. Run three independent seeds with a cap of 5 million duel steps each. Begin against Medium. Reward a win `+1`, a loss `−1` and a timeout `−0.1`. Start with `0.1 × (damage dealt − damage received) / 20` from accepted HP changes and anneal its multiplier to zero by 1 million steps. Attribute rewards between decision boundaries and include the final interval. Keep the terminal reward active throughout. Compare against the untrained checkpoint and a fixed Medium controller under the same conditions.
3. Evaluate every 250,000 steps with 100 paired seeds per opponent. Use a disjoint final seed list of 200 pairs per level, crossing Medium, Hard and Max. A pair swaps slots while carrying setups, aim, clock phases, link profiles, random streams and tie priority with each logical player. Score a draw as half a win and report it separately. Report win rate with a paired bootstrap interval, damage difference, first-hit rate, timeouts, match length, taps, swings, attack requests, admitted attacks, accepted hits and velocity packets. Report outcomes by latency bucket and by head/body pick when comparing modes. Preserve the separate setup IDs needed to reproduce each match.
4. Call Medium learning demonstrated when the held-out paired improvement over the untrained learner reaches 15 percentage points, its 95% interval excludes zero, and the resulting win rate is above 50%, in at least two of three seeds. Check that timeouts and damage statistics support improvement. Promote after two scheduled checkpoints meet the 50% Medium threshold, then mix 25% Medium and 75% Hard. After the same promotion threshold on Hard, introduce Max. Treat Hard and Max results as progression evidence, with no requirement to beat both within the initial budget. After meeting the Medium learning criterion, a separately scoped continuation can allocate 25% of matches to frozen earlier checkpoints while retaining scripted opponents for calibration. Keep population training out of this first experiment.

Sample nominal RTT independently for each logical player, uniformly from 0–75 ms at first, and split each RTT with an independent outbound share in `[.3, .7]`. Sample independent client frame phases uniformly on `[0, 50 ms)`. Start with 16 ms frame clocks with ±2 ms period jitter and per-direction FIFO link jitter of ±min(3 ms, one-way nominal delay). Keep the nominal server tick at 50 ms. Hold out seeded symmetric and asymmetric link pairs covering 0–150 ms for evaluation. Report the sampled nominal transport, queue and client application timing separately. The full simulated range is a stress test until verified by injected-delay captures.

Save an immutable experiment manifest with Git commit, runtime/library versions, all configurations, split/evaluation seeds, policy weights and feature normalization. Save optimizer, RNG and recurrent rollout state with checkpoints, or resume at explicitly reproducible episode/reset boundaries and record that choice. Write model artifacts and local diagnostic traces to ignored local storage. Rerun fixed-seed evaluation on saved checkpoints and check outcome digests before interpreting learning curves.

## Extensibility and compute

Keep the feature encoder and action adapter outside mechanics. Version the observation schema and keep optional channels masked, with client-visible timestamps. Future channels can represent equipment and inventory, terrain and block geometry, utility cues and sound events. Keep high-level objectives and interruptible skill state above the per-tick input adapter so canceling a skill can release its keys at the next decision. This experiment needs only the flat-ground feature set and the existing scoped action inputs.

One duel step is one authoritative server tick. Learner decisions can differ in count under catch-up. Four scripted rollout workers yield about 20,000 duel steps/s in the current mirrored latency workload. At that rate, 100,000 steps take about 5 seconds, one million about 50 seconds, and three 5-million-step runs about 12–13 minutes of simulator time. PPO inference, updates, feature packing, checkpointing and evaluation add to that time. Reserve a one-hour local pilot for the smoke run and one full seed, then budget the remaining runs using measured end-to-end steps/s. Keep the Python reference and its validation configurations fixed across seeds.

The scoped simulator is suitable for a small offline learning test using single taps and a fixed flat arena. The remaining live boundary and burst captures close client-input validation for the existing profiles. Current limitations include tracker/handler timing residuals, frame sampling and Lunar's trig and interpolation differences. They limit interpretation of near-edge and high-latency transfer. Live deployment and claims about client advantage require separate evidence. See [fidelity results](DUEL-FIDELITY-RESULTS.md).

## Bounded first pilot

The first experiment isolates tactical input learning. A 32-unit encoder and GRU
choose attack timing (reference timing, tap, or skip), longitudinal movement
(reference, forward, neutral, or backward), and jump timing (reference, jump
on a recent visible hurt animation, or hold jump). Medium supplies the
observation-only mouse counts, strafe, and sprint controls. The all-default
action reproduces Medium. The learner therefore starts from an existing
controller and tests whether PPO can improve it. Learning aim, independent
strafe and sprint, and broader training remain outside this pilot.

The feature vector uses relative observed pose and changes per local logical
tick, own applied motion and HP, visible hurt and movement flags, and the
learner's last forward/jump/tap controls. The network sees no server positions,
opponent HP, effective delay, or packet/handler state. Accepted HP changes and
terminal outcomes enter only the trainer and evaluator. Each policy action
emits at most one tap with the held flag released. The simulator decides what
is targeted, sent, admitted, and accepted.

Use one CPU thread, three fixed seeds, at most 120,000 server ticks per seed,
and a ten-minute wall budget for the entire run. PPO uses complete episodes,
32-decision recurrent chunks, a 2,048-decision rollout target and three
optimizer epochs. The initial damage shaping coefficient is 0.30 and decays
over the pilot budget. Validation uses 12 fixed mirrored scenario pairs every
30,000 ticks. Final checkpoints are evaluated on disjoint held-out pairs
against Medium, Hard and Max, with additional stock-head-yaw and 150 ms RTT
cap tests against Medium. Neither held-out set selects checkpoints. A
timeout is reported separately from a win, and as half a point in scores.
Targeting accuracy is the fraction of taps that produce an entity attack
request. Acceptance per tap is reported separately.

The proposed proof threshold remains a held-out Medium win-rate improvement
of at least 15 percentage points, a paired 95% interval excluding zero, and
greater than 50% wins in at least two of three seeds. The paired bootstrap
resamples complete scenario pairs. Deterministically initialized greedy
policies must reproduce the independent scripted baseline before updates.
Weights are saved for deterministic evaluation, and each run starts from seed
rather than resuming midway through training.

From the repository root with Python 3.12:

```sh
python3.12 -m venv out/rl-venv
out/rl-venv/bin/python -m pip install torch==2.9.1
out/rl-venv/bin/python -B -m learning.pilot out/rl-pilot-smoke --smoke
out/rl-venv/bin/python -B -m learning.pilot out/rl-pilot
```

Choose new output paths for reruns. The manifest stores the source revision
and file hashes, all run settings, seed splits, and versions. The local
directory holds model weights, checkpoint metrics, and raw mirrored results.

## Pilot results

Run revision `aee13d6` used Python 3.12.13 and PyTorch 2.9.1 on the
arm64 M4 host. The pipeline smoke test took 2.99 seconds for 3,788
training ticks and its evaluation. The full pilot consumed 359,386
training server ticks and 217.19 seconds including evaluation. The
three training seeds used 119,685, 119,920 and 119,781 ticks respectively.
All 110 Python regressions and the existing Java bot and recorder checks
passed.

Every training seed scored 12 wins and 12 losses on the 24 validation
duels at initialization, near 30k, 60k and 90k ticks, and at its final
checkpoint. Targeting stayed at 92.9%, damage dealt/received stayed at
18.67/18.33 HP per duel, and no duel timed out. The optimizer changed
parameters in every run. The Euclidean distances from initial to final
parameters were 1.249, 0.972 and 1.407, in seed order.

Every individual held-out match row agreed across the independent
scripted baseline, the untrained greedy policy, and all three final
greedy checkpoints. The table gives the outcome for each controller
over the same cases. Mirroring kept each logical player's setup, clock,
links and tie priority through the slot swap.

| Held-out opponent and condition | Duels per controller | Wins | Damage dealt / received (HP per duel) | Entity requests / taps | Accepted hits / taps |
|---|---:|---:|---:|---:|---:|
| Medium, body yaw, 0–75 ms RTT | 80 | 36 (45.0%) | 18.90 / 18.60 | 96.2% | 87.7% |
| Hard, body yaw, 0–75 ms RTT | 48 | 6 (12.5%) | 16.73 / 19.83 | 96.4% | 90.0% |
| Max, body yaw, 0–75 ms RTT | 48 | 4 (8.3%) | 16.03 / 19.93 | 96.7% | 88.2% |
| Medium, body yaw, 0–150 ms RTT | 32 | 20 (62.5%) | 18.75 / 18.60 | 97.0% | 71.0% |
| Medium, stock head yaw, 0–75 ms RTT | 32 | 14 (43.8%) | 18.15 / 19.60 | 100.0% | 94.8% |

No held-out duel timed out. The primary paired win-rate gain was zero
percentage points in all three runs, with observed bootstrap intervals
of [0, 0] because each paired outcome was identical. The different RTT
and yaw rows use distinct scenario seeds, so their win rates do not
estimate the causal effect of either condition.

**No measurable learning under greedy evaluation.** The result rejects
promotion or a larger run of this configuration under the predeclared
criterion. It establishes a deterministic offline evaluation baseline
for observation-only tactical adaptation around Medium. Only greedy
deployment was evaluated. Weight changes alone cannot establish that
the policy improved, and the experiment did not measure learned aiming.

All timing and opponent information came from the existing scheduled
simulator. The existing handler-order residuals and about 0.09–0.10-block
free-running opponent-position RMS error can affect spacing and moving
reach decisions. The latency distribution is synthetic and only an
offline stress condition. The fixed equipment, flat floor and scripted
rotation scaffold limit what these outcomes say about real client input
and broader combat. See [live simulator limitations](DUEL-FIDELITY-RESULTS.md).

The run manifest, checkpoint weights, progress log and five held-out
result files are preserved locally under `out/rl-pilot/`. The held-out
Medium replay of one mirrored pair matched after loading each saved
checkpoint.

The [follow-up diagnostics](RL-PILOT-DIAGNOSTICS.md) explain the unchanged
greedy outcomes and report the sampled policies and staged learning tests.
