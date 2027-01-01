# Sword use and inventory correction audit

This follow-up supersedes the proposed C08 mismatch trigger in [the Round 19 report](COMBAT-INTEGRITY-ROUND19.md). Round 19 still establishes a real server-side block while the OneClient player was locally out of use. The older client capture does not record the particular inventory packet that caused that transition.

## Mapped 1.8.9 and independent controls

- The vanilla client dispatches the attack before starting new sword use when both buttons are queued in one tick. `PlayerControllerMP.attackEntity` sends C02 and runs local attack prediction. `EntityOtherPlayerMP.attackEntityFrom` accepts the prediction even if the later authoritative attempt will be rejected. The local sword can therefore gain one durability damage per dispatch and reach C08 carrying the already incremented damage.
- On the server, an accepted normal hit or damage override wears the sword. A hurt-resistance rejection does not. `EntityPlayerMP.onUpdate` calls `Container.detectAndSendChanges` on the open inventory. When the worn sword differs from the previous server snapshot, `sendSlotContents` emits S2F. The comparison is against the server's previous slot contents.
- The C08 handler in `NetHandlerPlayServer.processPlayerBlockPlacement` skips its inline stack comparison while the current held item has nonzero maximum use duration. A still-equipped sword has a use duration of 72,000 ticks. An isolated mismatched sword C08 sent no hotbar update. An accepted hit without C08 sent the update, and an accepted hit followed by a matching C08 also sent it.
- `NetHandlerPlayClient.handleSetSlot` installs the packet's hotbar stack object even when item, count and damage are identical. The local `EntityPlayer.onUpdate` checks whether the held object is the active-use object. On a mismatch it calls `clearItemInUse`, which sends no C07. Selecting another slot can also invalidate the object. Releasing RMB **while the client still considers use active at input dispatch** follows `PlayerControllerMP.onStoppedUsingItem` and sends C07. Releasing it after the silent clear misses that branch.
- The server retains its own active-use object when its sword takes ordinary durability damage in place. New client movement can therefore have full vanilla acceleration while the server still mitigates an incoming hit. Incoming knockback and the slowdown while actually using a sword keep their existing mechanics.

The pinned, unmodified dedicated server verified a selected-slot damage-1 update and the original 1.44 versus 2.40 HP hit pair. Additional controls verified one update with damage 2 for two attempts without C08, no update for a stale sword C08 alone, and an update with damage 3 for a matching C08. The trace-enabled repeat also checked the new decoded C08 and S2F records against the raw packets.

The locally mapped stock client oracle used ordinary `KeyBinding` press queues and stock `clickMouse` and `rightClickMouse`. C02 was followed by C08 with the predicted durability already incremented. The stock slot handler replaced a same-damage stack, and the next player update silently ended use. Explicit release emitted C07. These are executable stock-client tests of the gameplay path. They do not include physical mouse polling in a graphical stock session.

## Live incidence

Both integrity bundles were analyzed across their 45 managed rounds. The analyzer requires a prior C08 and sampled local use, then a live local transition out of use without an intervening C07. It checks the server block state at the incoming attack handler. The main counts require the hit to be at least 50 ms inside the observed gap to allow for sampling boundaries. Edge cases retain their original timestamps and are listed separately. The counterfactual damage uses the observed normal hit or override damage, armor and pre-hit health, with server blocking disabled for that hit.

| Capture | Defender | Damaging hits | Server blocked | Inside silent-use gap | HP saved | Near a gap boundary | Possible additional HP saved |
|---|---|---:|---:|---:|---:|---:|---:|
| Round 19 cohort | Bot | 121 | 74 | 14 | 13.44 | 16 | 15.96 |
| Round 19 cohort | Human | 110 | 4 | 0 | 0 | 0 | 0 |
| PolySprint off cohort | Bot | 124 | 69 | 11 | 11.08 | 4 | 4.44 |
| PolySprint off cohort | Human | 208 | 21 | 11 | 9.36 | 3 | 2.08 |

There were 85 candidate silent local-use gaps. The interior sample contains **25 of 245 incoming bot hits (10.2%)**, worth **24.52 HP**, and **11 of 318 incoming human hits (3.5%)**, worth **9.36 HP**. These samples establish the phenomenon on both the controlled OneClient and human-driven Lunar sides. This is a conservative count for these synchronized recordings. Older recordings without matching local and authoritative state cannot add reliable counts. Historical gaps cannot be attributed individually to S2F, slot changes or another inventory mutation. Round 19's highlighted server handler at seq 968626 saved 0.96 HP and is included.

## Simulator and controller

The mapped Python scheduler and resident native wave track separate local/server wear, coalesce changed modeled hotbar slots at the server inventory scan, and deliver corrections through normal inbound timing and FIFO. A correction to the selected slot marks active use invalid even when both wear counters agree. Input dispatch still sees the previous active use until the player update. A genuine release at that input boundary sends C07. Holding through that boundary clears silently. A correction to a different slot leaves the selected use alone. The regression covers matching wear, divergent predicted wear from a rejected second attempt, and right-button release at the correction boundary, with matching Python and native packet traces. An intact selected sword can be worn or break independently on each side. The native ABI is 11, so rebuild the library. Checkpoint input/output formats and weights are unchanged.

The scope is the scheduled duel's fixed sword hotbar, with one modeled slot per weapon kind. The legacy unscheduled duel compatibility API remains as before. General inventory transactions, other item uses, armor durability and Unbreaking are outside this model. Normal inventory corrections alter packet counts and can shift later packet timings in stochastic runs. Old policy scores retain their original simulator semantics.

The managed V2 controller uses stock held bindings and queued press dispatch. It neither calls item-use clearing nor writes inventory or gameplay packets. Consecutive policy decisions can schedule attack and right-button presses together more often than a person, so incidence may differ. The captured block-state mismatch and the stock controls establish no controller-specific dispatch defect for this sequence. No synthetic C07, policy change or special stale-block action was added. Include silent-use incidence and damage mitigation in future integrity evaluations before training on the revised environment.

The two live damage-handler replays covered 1,389 attempts with zero acceptance, resistance or velocity-presence mismatches, and 512 exact raw velocity vectors. These are observed-state comparisons. The free-running regression separately tests correction delivery and resulting local and server use states without injecting future observations.

## Remaining physical-input control

1. Stop the existing local server if it is running. In this worktree run `bash server.sh --duel-trace --isolated-world`. Leave any proxy off. Launch the official, unmodified Release 1.8.9 client, with no SwordBot or PolySprint, on the attacking account. Join `127.0.0.1:25565` with both accounts.
2. In the server console disable natural regeneration with `gamerule naturalRegeneration false`. Give both accounts Survival with `gamemode survival iB4NANA_` and `gamemode survival SplitSplat72`. Give the stock attacker a wooden sword in hotbar slot 0 with `replaceitem entity SplitSplat72 slot.hotbar.0 minecraft:wooden_sword`. Put the stock attacker at `tp SplitSplat72 0.5 4 0.5 0 0` and the other account at `tp iB4NANA_ 0.5 4 2.5 180 0`. Select slot 1 on the stock client and wait for the setup packets.
3. Screen-record the stock first-person view. As a control, hold RMB for half a second and release, with no LMB. The server should record C08 then C07. Next, while aimed at the other player and initially unblocked, tap LMB and press RMB almost together. Hold RMB briefly, then release. Repeat eight times, repositioning between attempts and waiting at least a second. Include deliberately separated presses as a timing control. Leave the other player stationary during the input sequence.
4. Stop the server with `stop` and keep the capture path printed at launch and the video. Score successful stock attempts by accepted C02, adjacent C08, selected-slot S2F, followed by a visible drop in the stock sword pose and no corresponding C07. Right-button hold can cause a later vanilla retry. Retain all control and ambiguous attempts. This checks the complete physical path, which was not exercised by the headless oracle.

## Reproduction

```sh
PY=../SwordBot/out/rl-venv/bin/python
"$PY" -B -m diagnostics.stale_blocking \
  out/combat-integrity-capture out/combat-integrity-polysprint-off
PYTHONPATH="$PWD" "$PY" -B tests/reference/round19_stock_server.py out/stock-use-new
bash diagnostics/build.sh "$PWD/out/stale-block-agent.jar"
PYTHONPATH="$PWD" "$PY" -B tests/reference/round19_stock_server.py \
  out/stock-use-traced-new --trace-agent out/stale-block-agent.jar
"$PY" -B -c 'from pathlib import Path; from physics.native_event_wave import build; build(Path("out/wave-terrain-abi11.so"))'
"$PY" -B -m physics.native_combat_replay out/wave-terrain-abi11.so \
  --managed-pvp out/combat-integrity-capture --managed-pvp out/combat-integrity-polysprint-off \
  out/combat-integrity-capture out/combat-integrity-polysprint-off
```

The stock client tests can be repeated with `tests/reference/run-client-fidelity.sh` and the authorized local mapped runtime classpath from the Round 19 control. All raw traces, fixture logs and binaries remain local. No policy evaluation on the sealed holdout or training was run.
