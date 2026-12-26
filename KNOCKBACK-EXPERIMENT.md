# Localhost knockback experiment

**Status.** Recorder 0.2 compiled against Forge 1.8.9 and passed offline regression tests. No live trial data has been collected for this run. Recorder reliability and all knockback measurements remain pending.

## Build and review

- Workspace is `~/Desktop/Bedwars AI/SwordBot`. Bedwars Bot is a separate repository in the sibling `Bedwars Bot` directory. The folder in the December handoff refers to the original setup.
- Use `out/recorder-only.jar` in OneClient’s **1.8.9 Fabric** profile. The separate `out/bot-and-recorder.jar` contains the localhost-only controller.
- The old recorder looked up hurt and attack targets in client world state from Netty’s thread. The revised tap obtains IDs from the packets’ own fields via their 1.8.9 serializers. Verified from the mapped packet bytecode that the ID is first, as an integer for `S19` and a VarInt for `C02`.
- The old tick writer could interleave with packet enqueues and stop could race with an old tap. Version 0.2 uses a per-session queue. A short lock orders all enqueues and closes capture before the final drain. The client thread owns the writer and world snapshots. The test exercises concurrent tick and packet capture, contiguous sequence numbers, monotonic elapsed time, and rejection of late packets.
- Schema 2 has `start` and `end` records, contiguous `seq`, wall-clock `ms`, and monotonic `elapsed_ns` since capture started. File order reflects capture order. Packet timestamps describe observation in the client’s pipeline and tick timestamps describe the serialized snapshot joining that stream. Neither provides server execution time. A wall-clock adjustment can affect `ms`.
- Velocity rows preserve `raw`, the signed packet components, and `v`, the components divided by 8000 in blocks per tick. The packet describes the velocity sent to the client. The subsequent tick snapshot includes client motion after processing and may reflect gravity and drag.

## Protocol

1. Start the vanilla 1.8.9 server with `bash server.sh` from SwordBot. Join `localhost` on both accounts in Survival. Use flat, open terrain, a stationary alt with empty hands, and an empty-handed attacker. Disable toggle sprint for the normal run. Keep effects that change damage, movement, or knockback out of the experiment.
2. On the alt, press **J**, wait a second, take one normal punch, then press **J** to save. Verify the result before collecting batches. Expected path is `~/Library/Application Support/Polyfrost/OneClient/.minecraft/combat-recordings/`.
3. Record **normal** and **sprint** in separate sessions. Preserve the timestamped originals and use labeled copies under `recordings/`, such as `normal-target.jsonl` and `sprint-target.jsonl`. Record about 20 successful hits in each. Allow at least two seconds between hits and enough time for the alt to be grounded and stationary. Heal between batches of at most ten punches. Keep the attacker directly in front of the target, line up the sprint with the hit direction, and stop short of player collision.
4. For the sprint session, start a fresh sprint into each hit and release movement and sprint after the strike. For the normal session, stop before punching. If the attacker can also run the passive recorder, capture the matching attacker logs and map both files by their entity IDs. The attacker’s `attack` and ordered `START_SPRINTING` / `STOP_SPRINTING` events provide client-side evidence in addition to the run labels. If using Lunar without a recorder, note observed sprint attempts and keep attribution provisional wherever evidence disagrees.

## Validation and hypotheses

- Confirm clean session boundaries, no `capture_error` rows, contiguous tick/sequence counters, nondecreasing elapsed times, and plausible tick intervals. Report wall-clock changes and long gaps separately.
- Confirm target-local hurt and velocity events match successful hits. Inspect their order relative to surrounding ticks and to later changes in client motion. Use the two-second spacing to isolate trials. Keep unmatched and ambiguous events in the raw data and account for them in the results.
- Check the wire components against `v` and use the operator labels to summarize normal and sprint sessions separately. For each hit, record whether the last target snapshot shows grounded/still and whether the nearby attacker flag agrees with the assigned session. Use the attacker’s own recorded sprint actions where available. That flag and the client-side actions cannot prove when the server applied sprint state.
- The mapped 1.8.9 code halves existing target motion, applies about 0.40 horizontal away from the attacker, and adds 0.40 vertical capped at 0.40. A sprint hit adds 0.50 horizontal along attacker yaw and 0.10 vertical. Hypotheses for this setup are around 0.40 and 0.90 horizontal when prior motion is negligible and directions are aligned, and around 0.36 and 0.46 vertical if pre-hit vertical motion is near −0.0784. With zero pre-hit vertical motion the corresponding predictions are around 0.40 and 0.50. Direction, residual velocity, and packet quantization can change the results.

| Condition | Live sample count | Measured horizontal | Measured vertical | Remaining discrepancies |
| --- | --- | --- | --- | --- |
| Normal | Pending | Pending | Pending | Awaiting smoke test and batch |
| Sprint | Pending | Pending | Pending | Awaiting smoke test and batch |
