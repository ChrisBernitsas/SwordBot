# Four-checkpoint CompMC build and localhost comparison

## Playable checkpoints

| Selector | Frozen source |
|---|---|
| V2A (39M) | Lineage 164113 at 39,002,826 ticks |
| V2B (40M) | Lineage 168307 at 39,999,733 ticks |
| A223 | First 223M resident lineage |
| B223 | Second 223M resident lineage |

The private-duel artifact starts at **B223 greedy, 30 CPS**. F9 cycles models, F10 toggles greedy or sampled, and F6 cycles 4, 6, 8, 10, 12, 15, 20 and 30 CPS. Model, mode and cap are shown in chat after each change while disarmed. F8 arms or disarms. The three-press limit and rolling budget are unchanged.

Close OneClient, then install with:

```zsh
cd "$HOME/Desktop/Bedwars AI/SwordBot-native-tracker"
../SwordBot/out/rl-venv/bin/python -B -m diagnostics.compmc_duel --install
```

Open OneClient 1.8.9, connect manually to `compmc.net`, arrange a private duel against **KDK0** and wait for server confirmation naming KDK0 as your opponent before pressing F8. KDK0 must be loaded and within 100 blocks, including when spectators are present. Attack reach remains the normal client reach. The controller does not retarget. Lobby, match-end and disconnect guards still apply. CompMC recording remains disabled under the current gameplay-only permission. See the [private-duel runbook](EXPERIMENTAL-COMBAT-LEAGUE.md#compmc-private-duel).

The packaged model bytes matched the frozen exports. Java and Python agreed across 10,134 fixture decisions covering all four models, all eight caps and both inference modes. Maximum logit difference was 2.50e−6, and encoded feature differences were zero. This checks encoder and policy inference on identical inputs. The newly built JAR was not installed over the running client or exercised in a new CompMC duel.

## Recorded outcomes

We reviewed 39 active original-model rounds from `out/v2-live-review` and 72 resident-model rounds from `out/resident-live-followup`. One B223 round aborted and is reported separately. Two original-model setup rounds had zero bot attack handlers and are unscored. The archives already have exact Python replays of the checkpoint decisions. Separate 162M live sessions use different weights and are excluded. All data here comes from localhost.

The table shows **bot wins / human wins / draws** and the bot's outright win percentage over scored rounds. For the 39M/40M session, all rows used full diamond armor and diamond swords, at 8 blocks and 30 CPS. The old proxy session was labeled 40 ms added delay in the experiment, with unrecorded directional settings. Direct means 0 ms added proxy delay. For A223/B223, all rows used permanent leather, diamond leggings and boots, and wooden swords. Added RTTs are from each round marker. Caps came from observed policy inputs and were cross-checked against the available round markers.

| Model | Mode | CPS cap | Added RTT human / bot (ms) | Start | W/L/D | Bot wins | Bot presses/s |
|---|---|---:|---|---:|---:|---:|---:|
| A223 | greedy | 6 | 40 / 40 | 8 | 4/0/1 | 80% | 4.6 |
| A223 | greedy | 6 | 40 / 80 | 8 | 4/2/0 | 67% | 4.2 |
| A223 | greedy | 20 | 40 / 200 | 8 | 4/2/0 | 67% | 17.5 |
| A223 | sampled | 6 | 40 / 40 | 8 | 2/1/0 | 67% | 5.2 |
| A223 | sampled | 10 | 40 / 40 | 8 | 3/2/0 | 60% | 8.3 |
| A223 | sampled | 20 | 40 / 200 | 8 | 0/1/0 | 0% | 18.0 |
| B223 | greedy | 6 | 40 / 40 | 8 | 0/4/0 | 0% | 5.4 |
| B223 | greedy | 10 | 40 / 40 | 8 | 4/6/1 | 36% | 9.7 |
| B223 | greedy | 10 | 40 / 200 | 8 | 0/1/0 | 0% | 9.2 |
| B223 | greedy | 12 | 40 / 40 | 9 | 0/1/0 (+1 abort) | 0% | 11.6 |
| B223 | greedy | 20 | 40 / 40 | 8 | 9/0/1 | 90% | 18.9 |
| B223 | greedy | 20 | 40 / 40 | 9 | 7/0/0 | 100% | 19.0 |
| B223 | greedy | 20 | 40 / 200 | 8 | 1/0/1 | 50% | 18.5 |
| B223 | sampled | 10 | 40 / 40 | 8 | 1/1/0 | 50% | 9.5 |
| B223 | sampled | 20 | 40 / 200 | 8 | 4/2/1 | 57% | 18.9 |
| V2A 39M | greedy | 30 | 0 / 0 | 8 | 2/4/0 | 33% | 23.3 |
| V2A 39M | greedy | 30 | proxy, reported 40 ms | 8 | 7/4/0 | 64% | 22.8 |
| V2A 39M | sampled | 30 | proxy, reported 40 ms | 8 | 4/4/0 | 50% | 24.3 |
| V2B 40M | greedy | 30 | proxy, reported 40 ms | 8 | 8/2/0 | 80% | 24.7 |
| V2B 40M | sampled | 30 | proxy, reported 40 ms | 8 | 1/3/0 | 25% | 27.2 |

At 8 blocks and 40/40 ms added RTT in the newer kit, A223 greedy at 6 CPS went **4/0/1** while B223 greedy went **0/4/0**. B223 greedy at 20 CPS went **9/0/1** under those same recorded conditions, plus **7/0/0** at 9 blocks. The order, human play and training generation were uncontrolled. There is no 30-CPS A223/B223 live cell here, and no shared gear-and-CPS condition across the old and new checkpoint families. The aggregate outcomes cannot establish a checkpoint-only improvement or rank all eight settings.

The CSV also includes mean client attack-send to server-handler delay for paired attacks. That includes server scheduling and pairing uncertainty, so it is not an RTT estimate. For example, the original V2A greedy bot averaged about 19 ms direct and 57 ms proxied. The 223 human averaged about 65–68 ms across cells. Several high-delay bot cells had no usable paired attacks. Eleven server kit-mismatch samples were retained in the original session.

## Far-range behavior and pursuit

Far range is **at least five horizontal blocks in the bot's view**. Each row reports counts per 100 eligible observations rather than total action count:

- **Up/off aim** requires pitch at or above 15° upward and more than 10° of downward correction indicated by the policy's visible aim error.
- **Big yaw/pitch** counts actual changes of at least 45° yaw or 15° pitch across adjacent far client tick samples with the opponent visible. A large turn can be a legitimate correction. The CSV also includes selected bin rates, which separate decisions from applied movement.
- **Sneak/block** are chosen actions, with block limited to right-button choices that hold use. **Unavailable jump** requires a jump selection when the visible jump eligibility bit is false. **Presses** counts left presses including bursts, so it can exceed 100 per 100 decisions. These far-context counters measure action use where immediate contact is unlikely. They do not label every action unproductive.

| Model | Mode | Far decisions | Up/off aim | Big yaw | Big pitch | Sneak | Block | Unavailable jump | Presses |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A223 | greedy | 926 | 0.0 | 0.0 | 2.3 | 0.3 | 0.0 | 9.7 | 32.8 |
| A223 | sampled | 856 | 3.5 | 0.6 | 18.6 | 2.6 | 2.5 | 23.4 | 53.2 |
| B223 | greedy | 1365 | 12.3 | 0.0 | 0.8 | 0.0 | 1.2 | 41.9 | 67.8 |
| B223 | sampled | 325 | 18.8 | 0.7 | 15.4 | 2.5 | 12.3 | 32.6 | 79.1 |
| V2A 39M | greedy | 2252 | 42.4 | 0.0 | 0.0 | 0.3 | 4.2 | 0.0 | 129.3 |
| V2A 39M | sampled | 746 | 48.1 | 0.2 | 1.0 | 5.6 | 12.5 | 1.2 | 138.9 |
| V2B 40M | greedy | 1029 | 12.3 | 0.0 | 0.0 | 1.3 | 2.5 | 0.0 | 122.4 |
| V2B 40M | sampled | 391 | 0.0 | 0.0 | 0.0 | 3.6 | 5.1 | 0.0 | 137.1 |

Pursuit uses paired authoritative server positions at five blocks or more when the human's outward displacement exceeded 0.05 blocks that tick. **Bot pursued** means its inward displacement exceeded 0.05 blocks and **gap shrank** means separation fell by more than 0.02 blocks. Displacement can include knockback. **Sprint jumps** are client sprint launches with jump held and facing within 45° of the target, per 100 consecutive visible far tick pairs. **Gait changes** count differences in forward/back, strafe or sprint choices per 100 consecutive far decision pairs.

| Model | Mode | Human receding ticks | Bot pursued | Gap shrank | Sprint jumps | Gait changes |
|---|---|---:|---:|---:|---:|---:|
| A223 | greedy | 530 | 52.6 | 27.2 | 1.7 | 5.6 |
| A223 | sampled | 687 | 65.5 | 33.2 | 6.1 | 46.6 |
| B223 | greedy | 1010 | 60.0 | 33.2 | 6.5 | 7.9 |
| B223 | sampled | 109 | 37.6 | 13.8 | 5.6 | 48.7 |
| V2A 39M | greedy | 2009 | 77.1 | 22.9 | 0.0 | 4.8 |
| V2A 39M | sampled | 452 | 80.5 | 10.0 | 0.0 | 44.6 |
| V2B 40M | greedy | 839 | 92.7 | 13.9 | 0.0 | 15.1 |
| V2B 40M | sampled | 304 | 93.4 | 11.2 | 0.0 | 42.7 |

- **A223 cleaned up V2A's sustained upward aim.** Upward/off-target decisions fell from 42–48 per 100 far decisions to 0–3.5 in these sessions. Sampled A223 still made large pitch changes in 18.6% of far camera pairs. B223's sampled pitch-change rate was 15.4%, and its sustained upward aim was also more frequent than the four original V2B sampled rounds showed.
- **The newer checkpoints sprint-jumped in pursuit.** Neither original checkpoint had a far sprint-jump candidate. A223 sampled and B223 greedy produced about six per 100 visible far tick pairs. They still issued many jumps before eligibility, notably B223 greedy at 41.9 per 100 far decisions.
- **Forward pressure alone did not produce closure.** Both original V2B modes progressed toward a receding human on more than 92% of qualifying ticks, but the gap shrank on only 11–14%. A223 sampled and B223 greedy narrowed the gap on about 33% of qualifying ticks. B223 sampled narrowed it on 13.8% of 109 ticks and averaged −0.028 blocks of projected inward motion. The human can voluntarily re-enter, so the near-universal recontact in the CSV does not prove good interception.
- **Greedy locomotion was steadier in every capture group.** Sampled policies changed gait on about 43–49% of consecutive far decision pairs. B223 sampled also held block on 12.3% of far decisions, versus 1.2% greedy. The old 30-CPS policies requested 122–139 far presses per 100 decisions, versus 33–79 for the newer models under lower caps. That difference cannot separate better attack selection from tighter budgets.

The per-round, per-condition and normalized behavior CSVs are local under `out/compmc-four-checkpoint-review-final`. Regenerate in a fresh directory with:

```zsh
../SwordBot/out/rl-venv/bin/python -B -m diagnostics.four_checkpoint_live_review \
  out out/compmc-four-checkpoint-review-repeat
```

All raw captures, frozen weights and overnight configuration were preserved. No training was started.
