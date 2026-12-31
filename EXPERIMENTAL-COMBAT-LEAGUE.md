# Experimental combat league and CompMC private-duel setup

## Ten-hour resident run

This continues both resident lineages from `out/resident-league-next/archive/round-01221.pt`. The actor tensors match the frozen A223 and B223 exports. Each lineage restores its actor, critic, both Adam optimizers, lineage RNG and counters. Prior historical actors remain on disk and their paths are inherited. The previous run did not serialize live arena slots, so the new process starts fresh seeded arenas. Saved rounds include the historical archive references for another continuation.

| Parameter | Experimental value |
|---|---:|
| Base horizontal knockback | 0.4 |
| Extra sprint horizontal | 0.5 |
| Base vertical knockback | 0.4 |
| Extra sprint vertical | 0.07 |
| Vertical limit | 0.4 |
| Horizontal friction divisor | 1 |
| Vertical friction divisor | 2 |
| Effective damage immunity | 10 ticks |

The three base 0.4 values retain the simulator's existing Java float representation. The ten-tick profile is separate from the earlier nine-tick hypothesis. Both are experimental. Vanilla remains the simulator default. The profile travels through every arena assignment and its native reset plan, including current-policy, peer, historical, scripted and specialist fights. Corrected own-player sprint flag and speed metadata use the existing ABI 9 implementation.

The runner uses the existing 55% current-policy or peer, 20% historical, 5% specialist, 10% scripted and 10% close-range rehearsal mix. Both roles keep independently assigned rolling CPS limits: 50% at 30, 30% at 12–29 and 20% at 4–11, with three presses per tick as the ceiling. The PPO objective, action schema and two-lineage structure are unchanged. At startup and every 192 paired updates, both profiles run the same working panel with mirrored seats, 6/12/30 CPS and greedy/sampled inference. The final promotion holdout was not accessed.

### Launch manually

```zsh
cd "$HOME/Desktop/Bedwars AI/SwordBot-native-tracker"
PY=../SwordBot/out/rl-venv/bin/python
RUN=out/resident-hypixel-overnight
args=(out/sustained-v2-native-overnight-20261230-b "$RUN"
  --resident-source out/resident-league-next
  --library out/wave-sprint-metadata.so --profile hypixel-experimental
  --seconds 36000 --decisions 15360000000 --seed 8843971 --eval-seed 2018200000)
"$PY" -B -m learning.resident_league_v2 "${args[@]}"
```

The last line is a dry run. After it succeeds, run this in the same shell.

```zsh
nohup caffeinate -i "$PY" -B -m learning.resident_league_v2 "${args[@]}" --execute \
  > "${RUN}.log" 2>&1 </dev/null &
echo "caffeinate PID: $!"
```

Use a new output directory each time. `caffeinate -i` keeps the Mac awake while the process runs. The separate trainer PID is written after runtime validation. To monitor or stop, use the following.

```zsh
cat "$RUN/pid"
ps -p "$(cat "$RUN/pid")" -o pid,etime,%cpu,rss,command
"$PY" -B -m learning.resident_progress "$RUN" --watch 60
tail -f "${RUN}.log"
touch "$RUN/STOP"
tail -n 1 "$RUN/progress.jsonl"
```

Only use `touch` to request a stop. The ten-hour clock includes worker startup and evaluations. The runner finishes any paired update in progress before writing the final atomic checkpoint, so the reported runtime can exceed the cap by a small amount. A `finished` row with `reason: time` normally has `matched: false` because the decision ceiling is nonbinding. For another segment, use a fresh output directory and pass this completed run as `--resident-source` with the original sustained source still as the first positional argument. The new `--seconds` is additional time. Historical evaluation remains in the source run.

Allow roughly 40–45k combined learner decisions/s including dual-profile evaluation, based on roughly 52k/s previously measured during active resident training. That projects approximately 720–810M added decisions per lineage in ten hours. The experimental profile has not been benchmarked at full width.

### Checks

- The 292-test suite passed with randomized Python/native combat parity and a resident reset regression that alternates experimental and vanilla rules. The resident tests compare observations, actions, likelihoods, rewards and bootstrap values against Python. The checked-in learner and native library use corrected sprint metadata.
- A two-update trial collected 24 decisions per lineage and ran all 216 evaluation cells at both ends of the trial. Maximum rollout/learner log-probability error was 1.43e−6.
- A 30-second timed trial stopped after 146 paired updates and 1,752 decisions per lineage. Its final checkpoint passed the `--resident-source` dry run. This checks the timer and loader, not performance or learning.
- The full ten-hour configuration passed dry-run source and ABI checks. It was not started.

## CompMC private duel

The current authorization covers gameplay against `KDK0` (zero) in a manually arranged private duel on `compmc.net`. This build uses the frozen original V2A (39M), original V2B (40M), A223 and B223 checkpoints. The standard localhost build has no private-duel activation resource. The dedicated installer updates only OneClient and backs up its previous SwordBot artifact. Lunar is untouched. The current permission does not include recording, so this build refuses to start a recording on CompMC. The existing localhost recorder and managed rounds retain their normal workflow.

1. Close the OneClient game, then run:

   ```zsh
   cd "$HOME/Desktop/Bedwars AI/SwordBot-native-tracker"
   ../SwordBot/out/rl-venv/bin/python -B -m diagnostics.compmc_duel --install
   ```

2. Open OneClient's **1.8.9 Fabric** profile. Connect manually using `compmc.net` and arrange the private duel with KDK0. Wait for the server to confirm the private duel and identify KDK0 as your opponent. The duel mode name can vary. Enter Survival or Adventure gameplay with KDK0 loaded and within 100 blocks. Spectators and unrelated loaded players do not affect opponent selection. Close chat and menus.
3. Press **F8** to arm with **B223 greedy at 30 CPS**. Press **F8** again to stop. Disarm manually before leaving or rematching if a duel ends without a detectable client transition.

| Default key | Action |
|---|---|
| F8 | Arm or disarm |
| F6 | While disarmed, cycle CPS through 4, 6, 8, 10, 12, 15, 20 and 30 |
| F9 | While disarmed, cycle V2A (39M), V2B (40M), A223 and B223 |
| F10 | While disarmed, toggle sampled or greedy |

The keybinds are configurable in Minecraft Controls. The client reads `swordbot-private-duel.properties` in the game directory on arming. The `opponent=KDK0` entry defaults to the authorized account and only that account can arm. The allowed scope must be updated if another player is authorized.

The client requires the server's private duel acceptance for KDK0 followed by its opponent announcement. These markers come from normal client chat and are independent of duel mode and game-start banner. The arming permission is bound to the arena world, and a pending acceptance expires after 45 seconds. A mode that omits or changes the private acceptance or opponent message needs a new verified marker before it can arm. A result in chat or a title, lobby or queue command, session change, or unexplained large local teleport invalidates the match. A reported life loss disarms the policy while keeping the current match eligible for manual rearming. The session pins the connected world, socket, local player and opponent. It disarms on death, disconnect, world or player replacement, an absent or ambiguous KDK0 entity, large position jumps, loss of gameplay focus or a change out of a combat game mode. The local game mode comes from the player controller. A missing opponent tab-list entry is allowed. An advertised spectator or Creative mode is rejected. F8 reports why it cannot arm, and the reason is also written to the client log. Combat uses normal client inputs and does not initiate matchmaking. The 100-block limit is for arming only. Every policy decision reads KDK0's current client entity position. After applying the policy's camera turn, the controller refreshes the client's normal mouse pick before queuing a requested click. It suppresses air swings and attacks only when that pick identifies KDK0 at ordinary Minecraft reach. The scoped send guard drops an attack on any other entity if a later pick changes. Sword use is limited to situations where the pick cannot use a block or another entity. The rolling limit accounts for the presses actually queued. A one-second rearm guard preserves the rolling window across sessions.

The old client logged a combined participant-check failure during a confirmed private duel. An unrelated loaded entity was sufficient to cause that failure. The old message did not record whether a game-mode or target-visibility check also failed. The updated Forge build and JAR integrity checks ran locally. The four frozen checkpoints matched Python across 10,134 Java fixture decisions at the eight CPS limits, including greedy and sampled decisions. The fixture checks inference and cadence, while the client session guard still needs a live check. No connection to CompMC was made during verification. Continue using the existing `diagnostics.fixed_duel` command with the desired checkpoint pair for managed localhost rounds.

The 100-block update replayed two private starts and one result from the saved client chat log. A deterministic fixture also checks the distance boundary, rejects an unconfirmed public match banner, and verifies that a result, an exit command or a world change revokes the arming permission. This validates the marker parser. Packet delivery and the updated F8 workflow still need a live check.

A replay of the client chat with mode names and start banners removed recognized seven private starts, six results and eight knock-into-void deaths. The updated controller uses the latter notice to disarm. Previously this could be treated as an unexplained teleport and revoke the whole duel after a single life loss. The old dispatch path explicitly allowed swings when the cached pick was a miss and evaluated the cached pick before applying the new camera turn. Those are confirmed ways to swing at empty space. Existing chat logs cannot identify the cause of a particular visual episode. The new dispatch refreshes the normal picker and requires the target entity on each requested attack. Live validation of the new behavior is pending.
