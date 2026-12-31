# SwordBot research registry

SwordBot is the combat research workstream of Bedwars AI. Validated components can later feed the separate Bedwars Bot repository. The curriculum starts with flat-ground sword combat and progresses through varied equipment and health, terrain and void awareness, block interactions, utilities, and tactics. Observation and skill interfaces should accommodate those later stages. See the [combat roadmap](COMBAT-ROADMAP.md) for the Bedwars boundary, staged mechanics, and evaluation sequence.

The original [handoff](swordbot-handoff.md) and [project notes](AGENTS.md) retain the Claude session material available in this workspace. Add new entries and local verification evidence here as we encounter them.

| Source | Findings and implementation approach | Limitations and verification | License |
| --- | --- | --- | --- |
| [AlphaStar, Vinyals et al.](https://storage.googleapis.com/deepmind-media/research/alphastar/AlphaStar_unformatted.pdf) | Supervised initialization, V-trace-based learner, prioritized historical sampling, current opponents and two exploiter roles. Fixed held-out opponents and round robins separate progress from league drift. | Nature methods reviewed. Published final run used 44 days, 32 TPUv3 devices per agent and 512-sequence learner batches. Scale and results have not been reproduced. The SwordBot plan adapts the league concepts and keeps imitation optional. | Reference paper only. |
| [OpenAI Five, Berner et al.](https://cdn.openai.com/dota-2.pdf) | Recurrent distributed PPO, separate batched policy inference and game workers, 80% latest-policy self-play and 20% historical play. Reference matches are evaluated continuously. | Paper and appendices reviewed. Roughly two million frames per two seconds and ten months of continual training are reported. The game, frame units, rewards and hardware differ from SwordBot. | Reference paper only. |
| [rl-mc-pvp-bot](https://github.com/robbiebusinessacc/rl-mc-pvp-bot) | NumPy arrays batch position, motion, health and episode reset masks across duels. Its observation ring, dense time-by-arena PPO buffers, and pre-generated benchmark action batches are useful patterns. The trainer reports a median 296,159 environment steps/s across collection and PPO at 32,768 arenas. See the [SwordBot comparison](SIMULATOR-ACCELERATION.md#prior-art-and-implemented-scope). The upstream M4 Max table reports 2.43M default and 1.18M realism-enabled duel steps/s at width 4,096, with little improvement at 16,384. [Engine](https://github.com/robbiebusinessacc/rl-mc-pvp-bot/blob/main/pvpbot/sim/env.py), [throughput](https://github.com/robbiebusinessacc/rl-mc-pvp-bot/blob/main/docs/02-physics-engine.md#throughput). | Source and benchmark protocol were inspected. Throughput, handoff scale of roughly 99B steps and 0.007-block RMSE were not reproduced. There is no equivalent per-packet causal scheduler in the inspected tick path. The source documents approximate targeting, fixed immunity without damage overrides, and no sword blocking. | MIT |
| [PracticeHacker (P4)](https://github.com/robbiebusinessacc/rl-mc-pvp-bot/blob/f9182eac4f2402c7ddbbaa9c237e18939f060f6d/pvpbot/eval/practice.py) | Zero added reaction ticks, 30° steering bins with jitter, distance bands, random strafing and hops, pre-turn aim and hurt-time click gates, and a W-tap triggered by visible hurt rising. | Adapted to the existing SwordBot physics and client control paths with Java/Python parity and deterministic combat checks. Server registration verified locally. Live P4 fight performance and upstream Elo claims remain unverified. Opt-in only, outside training populations. [Adapter notes](PRACTICE-HACKER.md). | MIT, [upstream license](https://github.com/robbiebusinessacc/rl-mc-pvp-bot/blob/f9182eac4f2402c7ddbbaa9c237e18939f060f6d/LICENSE) |
| [TenetOne](https://github.com/zeyadhost/TenetOne/blob/master/README.md) | NumPy state arrays, fixed-size packet/history rings, Java golden fixtures and shared-memory worker shards. The handoff's PPO league, 150 ms motor delay and 57.2M-parameter policy are described upstream. [Simulator](https://github.com/zeyadhost/TenetOne/blob/master/mcpvp/sim/duel.py), [workers](https://github.com/zeyadhost/TenetOne/blob/master/mcpvp/rl/vec.py), [golden tests](https://github.com/zeyadhost/TenetOne/blob/master/tests/test_golden.py). | Inspected the public `master` branch through GitHub's repository API. Whole-tick latency, randomized same-tick handler order and simplified interpolation differ from SwordBot's scheduler. The reference training configuration targets a 32-vCPU/T4 host. Golden fixtures were inspected, and performance and skill claims remain independently unverified. | No grant found in the inspected README, packaging metadata or common license paths. |
| [MinecraftRL](https://github.com/AngelFireLA/MinecraftRL) | Pairs a Forge 1.8.9 mod with Python Gymnasium environments. On the integrated server, one step advances the game by a tick before producing an observation. | Upstream approach documented. Timing and performance have not been reproduced locally. The integrated-server setup differs from our two-client localhost setup. | MIT with Commons Clause 1.0 for original project material. See upstream third-party notices. |
| [Forge1.8.9Template](https://github.com/lineargraph/Forge1.8.9Template) | Architectury Loom template used to compile against Forge 1.8.9 and remap release JARs. | Both SwordBot JARs built locally. A successful build establishes compilation and packaging. | Unlicense or CC0 1.0 |
| [ForgeCompat](https://github.com/Polyfrost/ForgeCompat) | Loads selected Forge 1.8.9 mods on Ornithe. The prior session ran the original SwordBot through OneClient. | Forge API coverage is partial. Recorder 0.2 passed live OneClient capture. ForgeCompat 1.1.12 bytecode exposes tick START/END and mouse/keyboard input callbacks. Live loopback capture confirmed the timing rows on OneClient and Lunar. Lunar emitted three use releases without a matching use-up callback. See [timing follow-up](DUEL-TIMING-RESULTS.md). | GPL-3.0 |
| [Original video and transcript reference](https://www.youtube.com/watch?v=eza59HY3kI0) | The handoff records simulated sword training, in-fight adaptation, and an approximately 150 ms reaction time. | Reported by the video. Its cooldown-based combat differs from 1.8.9. No local reproduction. | Unverified |
| [Vanilla 1.8.9 dedicated server](https://launcher.mojang.com/v1/objects/b58b2ceb36e01bcd8dbf49c8fb66c55a9f0676cd/server.jar) | Local control for the knockback experiment. The mapped Minecraft classes describe knockback, movement, melee damage, attack targeting and admission, and player push scans. | Local server JAR matches its expected SHA-1. See the [experiment log](KNOCKBACK-EXPERIMENT.md) for live knockback evidence and the [physics notes](physics/README.md#client-targeting-and-server-attack-admission) for mapped targeting and admission checks, and [collision verification](physics/README.md#player-to-player-collision) for the close-range analysis. | Minecraft EULA |
| [Hypixel modification rules](https://support.hypixel.net/hc/en-us/articles/6472550754962) | Rules reference retained with the handoff’s account of permission and its suggestion to use replay data. | Private permission remains unverified. The current experiment uses localhost. Bot control remains localhost/singleplayer only. | Rules reference |
| [Minecraft sprint reset issue MC-69459](https://bugs.mojang.com/browse/MC-69459) | Handoff reference for sprint state divergence across successive hits. The experiment starts each sprint trial from a fresh sprint. | Issue claim carried forward. Local packet attribution is pending. | Issue reference |
| [Crosshair and pick lag MC-67665](https://mojira.dev/MC-67665), [MC-99604](https://bugs.mojang.com/browse/MC-99604), [MC-109254](https://bugs.mojang.com/browse/MC-109254) | The archived Mojang issue describes clicks and selection lagging behind the crosshair. It lists MC-99604 (aim a tick behind the crosshair) and MC-109254 (cached pick lagging behind the cursor) as duplicates. The discussion identifies `rotationYawHead` in the local look path and explores overriding it with the current player yaw. | Duplicate titles and status verified from the parent. The installed stock 1.8.9 bytecode and mapped renderer fixture independently verify the specific local head-yaw path, and live Lunar and OneClient traces verify the body-yaw difference. The issue also discusses render interpolation and general cursor timing. Those details and any competitive impact require their own evidence. The archive lists fixes in the 1.11/16w50a era. | Issue references |
| [MouseDelayFix](https://github.com/prplz/MouseDelayFix) | The archived project's README connects MC-67665 to the local player's yaw source. It describes overriding the local look method to use current player yaw. | Relevant precedent for a narrow simulator switch. The source does not establish that either tested client runs this mod or uses any particular patch. SwordBot's switch is based on its own mapped and live comparisons. | No license grant identified in the repository listing. Reference only. |

The local MCP stable 22 runtime also establishes sneak and sword-use paths, armor slot points and the raw Sharpness, Knockback and Protection helpers. The [first Bedwars stage](BEDWARS-ACTIONS.md#evidence) records mapped and archived localhost checks and the remaining enchantment test matrix.

### Independent PvP evaluation package

User-provided local archive ~/Downloads/pvp_eval.zip, SHA-256
43f63a75c991c1b6b0c2b89882e40660c4024ae72750cffad8728ec5eb54f14e. Its
opponents choose actions from client-visible observations and reuse SwordBot's scheduler.
The archive specifies no license and has no public source URL. The original is archived
locally and none of its implementation is vendored. Its complete quick panel, deterministic
mechanics checks, and limitations are documented in [Sustained V2 live results](SUSTAINED-V2-LIVE-RESULTS.md).
Hold the unseen profiles and all hash-reserved strategy combinations out of training.

### Persistent rollouts and active archives in rl-mc-pvp-bot

The pinned upstream collector reuses 32,768 NumPy arenas, resets completed
episodes inside 128-step fragments, and computes a boundary value for continuing
episodes. The league restricts active historical models, refreshes the subset at
gates, and resets per-arena opponent memory only on assignment. The scripts see
the upstream ungated observation lane. The repository is MIT-licensed. Its
reported training throughput is specific to its own model, simulator and
optimizer workload. Source and benchmark evidence, with SwordBot's separately
verified implementation, are in [NATIVE-FRAGMENT-PPO.md](NATIVE-FRAGMENT-PPO.md).
[Collector source](https://github.com/robbiebusinessacc/rl-mc-pvp-bot/blob/f9182eac4f2402c7ddbbaa9c237e18939f060f6d/pvpbot/train/run.py#L64-L119)
[League source](https://github.com/robbiebusinessacc/rl-mc-pvp-bot/blob/f9182eac4f2402c7ddbbaa9c237e18939f060f6d/pvpbot/train/league.py#L195-L235)

### Resident shard and re-entry follow-up

The pinned vector-arena and fixed-fragment sources in the [native collector report](NATIVE-FRAGMENT-PPO.md#architecture) informed persistent slots and bounded active archives. The [four-shard benchmark](NATIVE-TERRAIN-SPECIALISTS.md#end-to-end-native-throughput) measured 48.0k ticks/s through SwordBot's causal simulator and PPO on Apple M4. The upstream step rate remains a separate workload. The same report ties the observation-only re-entry specialists to the preserved live index and records separate sampled, greedy and scripted matchup evidence.

### Resident follow-up

The [resident follow-up](REENTRY-RESIDENT-NEXT.md) measures the upstream style
of persistent arenas and opponent rotation using SwordBot's complete
collection-plus-PPO workload. CPU batching leads MPS once transfer and
sampling are included at the tested widths. The static local voxel channel
and administrative cutoff have Python reference parity. Axis clipping
matched the authorized locally installed vanilla 1.8.9 JAR.

### Custom combat physics follow-up

| Source | Relevance and verification | License/status |
|---|---|---|
| [Hypixel Duels v1.5](https://hypixel.net/threads/duels-v1-5-war-spleef-update.5853809/) | Official announcement of a 20-to-18-tick delay change and mode-dependent knockback changes. Effective immunity boundary and current Bedwars settings remain unverified. | Public announcement |
| [Hypixel Duels knockback community report](https://hypixel.net/threads/fix-duels-knockback.5818710/) and [SportPaper](https://github.com/WalrusNetwork/SportPaper/blob/master/sportpaper.yml) | Community discussion of friction and hit chaining and an independent server implementation with configurable knockback. Neither establishes production Hypixel numbers. Settings and original implementation checked independently in the [combat diagnostics](COMBAT-PHYSICS-DIAGNOSTICS.md). | Public discussion and independent open source, no code reused |
| [AlphaStar](https://www.nature.com/articles/s41586-019-1724-z) and [OpenAI Five](https://arxiv.org/abs/1912.06680) | Published evidence for historical/exploiter diversity and substantial scaled self-play, respectively. No rate or training sample target transfers directly to SwordBot. | Research references |
| [MineStudio](https://github.com/CraftJarvis/MineStudio) and [MineRL demonstrations](https://www.cs.cmu.edu/afs/cs/user/mmv/www/papers/19ijcai-minerl.pdf) | Local game tasks, memory-based learning and video/input demonstrations. Transfer to 1.8.9 combat and training throughput remain unverified. | Research references, no code or dataset imported |
