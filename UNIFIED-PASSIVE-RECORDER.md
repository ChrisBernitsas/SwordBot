# Unified passive recorder

SwordBot retains its combat JSONL events and adds a schema-3 client observation stream. The recorder reads the loaded client world and observes existing decoded Play packets. It never sends gameplay packets, generates input, opens containers or requests chunks. Bedwars Bot remains a separate repository.

## Install and test

Close the OneClient game before installing. The installer imports the built private-duel JAR through OneClient, backs up the old SwordBot JAR and verifies the installed copy.

```sh
cd "$HOME/Desktop/Bedwars AI/SwordBot-passive-recorder"
python3 -B -m diagnostics.compmc_duel --install-built
```

1. Launch OneClient's **1.8.9 Fabric** profile. Join the owned localhost 1.8.9 server. Leave F8 off for the passive control.
2. Press **J** in gameplay. Confirm the red **REC** label. Walk across a chunk boundary, place and break a block, and open and close a chest or your inventory. In managed combat, include a hit, block and jump. Press **J** again and wait for the save message. To run a separate localhost profile with recorder code only, install `out/swordbot-unified-recorder.jar` as its only SwordBot JAR.
3. Audit the saved file in the profile's `combat-recordings` directory. A coordinate query shows the reconstructed state of one block at an optional sequence cutoff.

```sh
python3 -B -m diagnostics.unified_recording "/path/to/session.jsonl.gz"
python3 -B -m diagnostics.unified_recording "/path/to/session.jsonl.gz" --block 10 64 -4 --at 1200
```

For CompMC, select the agreed opponent in **F12** and enter the authorized private duel manually. Wait for the private acceptance and opponent announcements, then press **J**. F8 controls the policy independently and can stay off for human-only data. Match exit, world replacement and disconnect stop the capture. Same-world death notices produce inferred round boundaries. Press J again for a new match. An unrecognized announcement can leave the result unknown or prevent private-duel confirmation. Keep captures local and record only in sessions where recording is permitted.

Rebuild from the original frozen checkpoint files if needed.

```sh
bash build.sh --unified-recorder
../SwordBot/out/rl-venv/bin/python -B -m diagnostics.compmc_duel --checkpoint-root ../SwordBot-terrain-fall
```

## Format and provenance

| Event family | Contents |
|---|---|
| Session and time | Start/end, sequence, elapsed monotonic nanoseconds and wall-clock milliseconds. Align separate files using observable anchors. |
| Terrain | Baselines and subsequent snapshots of the loaded client provider, with two chunk columns per end tick. The Bedwars Bot terrain dialect supplies load generation, runtime state IDs and section encodings `uniform_u16_v1` and `u16le_base64_v1`. The dense layout is Y/Z/X with X fastest. Client block callbacks emit reconciled observations, including local predictions where exposed. Later chunk generations supersede older coverage. Pending or unloaded geometry is unknown. The format covers block state, with lighting, biomes and tile-entity payloads outside this release. |
| Entities | Tick observations of loaded players, NPCs, mobs, projectiles, drops and other entities. Includes numerical entity ID and generation, registry kind, positions, motion, rotations, visible equipment, tracking flags and available animation and health fields. Short-lived entities can appear only in packet markers. Entity frames omit names and UUIDs. |
| Inventory | Changed snapshots of the selected slot, main inventory, armor, cursor and slots from the currently open container GUI. Stack data includes ID, count, damage and enchantments. The recorder leaves custom text, arbitrary item NBT and unopened containers out. |
| Network | Direction, vanilla Play protocol ID and observation timestamp for each observed Play packet, with decoded fields for selected combat and terrain packets. Inbound timing is at the observer before client application. C03 movement, velocity, health, attacks, swing, tracking, slot changes and use/release retain their existing detailed events. Packet bodies, chat contents and account data are excluded. |
| Policy | Existing decision input features, head choices and sampled draws. Submission records distinguish requested and filtered actions, target entity, the configured rolling CPS cap, budget before/after submission, the visible terrain slice, the inference mode and the bundled checkpoint hash. Submitted clicks are queued input presses. Tick keys, physical edges and emitted packets provide evidence of the later execution stages. |
| Combat | Existing combat events, plus local sprint/block transitions and the local jump event when exposed by the client. Sprint key changes and outgoing sprint actions can identify reset candidates. Accepted sprint hits, prevented damage and true remote sprint or block state require independent authoritative evidence. The owned localhost trace can supply that evidence. |
| Rounds | Managed localhost round payloads come from the local server harness. CompMC rounds and outcomes inferred from observed announcements carry the `client_inferred` label. A manual capture can begin or end during an unfinished round. |

Gzip writes run on a background thread with periodic flushes. An 8 Mi-character queue bound ends capture with an explicit gap marker on overflow. The writer also checks a 256 MiB compressed size ceiling. Files are written to `.jsonl.gz.partial` and published after gzip finalization. Keep partial files if needed for offline diagnosis. The strict reader requires a complete stream and footer. Legacy lab automation retains plain schema-2 output by default. The new stream shares Bedwars Bot's terrain representation inside SwordBot's own envelope. Bedwars Bot's complete trajectory tools still need an envelope adapter.

## Validation

The disposable Forge 1.8.9 client and local vanilla 1.8.9 server captured 200 ticks. The archive closed cleanly at 56,370 bytes with 49 completed initial chunks, 784 sections and no gaps. The terrain query reconstructed a test block changing from air to diamond block at the server-commanded coordinate. The recording included a player, villager, dropped item, arrow, a wooden-sword inventory update and velocity events. It contained 59 inbound and 205 outbound Play packet observations. The idle client emitted 200 normal movement reports and five keepalive responses.

The mapped Forge fixture calls the recorder's start/stop lifecycle directly. The packaged OneClient J key, HUD and live CompMC capture still need the short in-profile smoke above. No remote capture was made during development.

The original and rebuilt private-duel JARs contain the same 16 policy binaries byte for byte. The separate recorder-only artifact contains no policy controller. Local fixture evidence is retained in `out/recorder-fixture-evidence/`.
