# Flat-ground Bedwars actions and equipment

Stage 1 expands the shared simulator with sneak, independent right-button input and unenchanted equipment. Frozen V3, V4 and the pursuit-learning checkpoints stay the comparison baselines.

## Inputs and state

- **Sneak.** `MovementInput.sneak` scales each movement axis by 0.3, cancels or prevents sprint through the forward-input threshold, and still permits jumping. When using a sword, the subsequent 0.2 use multiplier gives a combined axis scale of 0.06. Local sneak lowers eye height from 1.62 by 0.08. The pick sees the sneak state from the preceding living update, and C0B sneak transitions follow sprint transitions and precede C03. The opponent's sneak flag goes through the delayed tracker view. The standing hitbox is retained in this version. Edge protection needs a floor with edges.
- **Right button.** `DuelAction.right_click=RightClick(presses, held)` supplies queued down events plus the held state at dispatch. `RightClick(1)` is a tap, `RightClick(1, True)` starts a hold and `RightClick()` releases it. A held button can retry after the four-tick use delay. Explicit queued presses bypass that retry delay. A sword starts local block and sends C08. Releasing active use sends C07, with the server switching state on packet processing. The mapped client suppresses queued attack and use presses if already using an item at dispatch, including the release tick. From idle, an attack and a use press in the same tick dispatch attack before use. Attack, sprint, sneak, jump, both movement axes and aim remain independently selectable.
- **Scope.** The duel handles the sword-in-air use path and its combat effects. Inert right-click entity interactions, block-face use, mining conflicts, item durability, long sword-use expiration and general inventory actions are outside this stage. The sampled held bit models a focused vanilla client. Archived Lunar captures include focus-related ambiguity, so diagnostic replays retain the legacy `block` and explicit `use_released` inputs.
- **Attack cadence.** `attack_presses` remains a queued count. Each valid same-tick tap dispatches against the same cached pick, then admission and damage run separately. The default policy schema allows 0 or 1. Add further counts with `head_sizes(max_attack_presses=2)` and use the same maximum in `decode` to compare cadence without requiring a burst. Sub-tick timestamps and attack-button holds are outside this policy schema.

## Equipment and policy

`Armor` describes the four visible slots. The Bedwars presets fix leather helmet and chestplate, with independent leather, chain, iron or diamond choices for leggings and boots (16 profiles, 7–13 points). `FULL_DIAMOND` is the 20-point benchmark. `PlayerSetup.armor` supplies the points to the existing damage resolver. Legacy setups can still supply only an aggregate point count, in which case the policy sees unknown armor slots. Profiles are fixed during a duel and model the equipment already visible after spawn/tracker setup. Dynamic S04 synchronization and gear swaps are future work.

Pass two independent `LoadoutOptions` to the scenario factory. Each role samples its own armor and initial HP with a dedicated seeded stream. Mirroring swaps roles and their entire sampled loadouts. The default remains two diamond swords, full diamond armor and 20 HP. Damage reporting uses the starting HP of each player.

`learning.bedwars_space` provides the opt-in `flat-bedwars-v1` schema, with nine categorical heads and a 91-value observation vector. It extends the existing per-tick actions with sneak and right-click, plus visible held items, visible armor slots with an explicit unknown mask, current local and observed remote sneak/block states, and recent action choices. It excludes opponent health, hidden enchantment levels, exact resistance and server state. The existing feed-forward model accepts a configurable input width. V3/V4 keep their original seven heads, feature vectors and Java export format. Any transfer to the expanded schema needs a separate initialization and parity check before it is used live.

## Evidence

| Check | Result |
| --- | --- |
| Mapped 1.8.9 runtime | The existing Java fixture checks sneak axes, eye height and C0B, sword C09/C08/C07 dispatch and the four-tick delay, armor slot points and actual blocked and unblocked damage with mixed armor. Inspection of `Minecraft.runTick`, `EntityPlayerSP.onLivingUpdate/onUpdateWalkingPlayer`, `PlayerControllerMP`, and `EntityPlayer.damageEntity` establishes dispatch order and the item-use multiplier. |
| Archived localhost use/release | In the timing capture, all seven Lunar and one OneClient C08/C07 pairs aligned with authoritative handlers. Both blocked iron-sword hits dealt the predicted 4 HP. See [timing follow-up](DUEL-TIMING-RESULTS.md). |
| Archived localhost movement | Seven grounded sneak ticks had median/max horizontal motion error 0.053507/0.053511 without slowdown and 0.000020/0.000020 with sneak. Eleven grounded block ticks went from 0.042807/0.042811 to 0.000004/0.000006 blocks/tick. These are isolated next-tick checks initialized from recorded state, with sneak inferred from outgoing C0B. No combined sneak-and-block sample qualified. |
| Archived localhost cadence | The completed combined run contains 18 complete burst pairs. All nine aimed pairs generated two attacks, with one accepted hit and one hurt-resistance rejection each. All nine off-target pairs generated zero attacks. Three same-tick off-target pairs generated one swing each. The consecutive-tick off-target pair with one swing retained the attack-held bit on the first tick, consistent with the mapped miss counter. Seven stimulus attempts without native edges remain in the capture alongside successful retries. This is pair evidence and does not establish sustained 40 CPS behavior. [Click-burst results](DUEL-FIDELITY-RESULTS.md#automated-click-burst-validation-setup) |
| Regression | All 150 Python tests passed with Torch. The standard shell suite also passed, with two Torch-dependent checks skipped there. The archived duel replay metrics are identical to `4610bbf`. The 320 mirrored latency matches retained digest `3819599f`, 154 wins per slot, 12 timeouts and zero mirrored disagreements. One before/after sample ran at 5,707 → 5,127 server ticks/s (about 10% slower), with 25.2 → 25.5 MiB peak RSS. |
| V3/V4 | The local SHA-256 checks for both baselines and all ten pursuit checkpoint files matched. The Python-to-Java parity check matched 5,696 decisions for each of V3 greedy, V3 sampled, V4 greedy and V4 sampled. |

The fresh [localhost control](BLOCK-HIT-RESULTS.md) verifies release-and-click timing and attack-before-use dispatch. It also records brief local block interruptions whose inventory trigger needs a packet-level capture. Combined sneak and sword use and mixed armor matches still lack dedicated live controls.

## Enchantment gate

The authorized mapped build confirmed Sharpness I adds 1.25 HP of raw damage against an ordinary player, the Knockback helper reads level II as 2, and Protection I–IV contribute raw melee EPF of 1, 2, 3 and 5 per piece. The full attack path applies the critical multiplier to the base attribute before adding Sharpness. Raw damage then enters hurt resistance, with mitigation applied to the admitted fresh amount or override difference.

Before enabling enchanted training, add deterministic comparisons for the following and then record controlled live samples:

1. **Sharpness.** Vary level, critical eligibility and hit resistance. Include a hotbar switch before the attack-attribute refresh and compare raw damage, override amount and health.
2. **Protection.** Validate the random EPF roll independently of combat RNG. The mapped helper clamps the sum to 25, computes `ceil(sum/2) + randInt(0..floor(sum/2))`, then the damage path caps effective EPF at 20. Check roll support, mitigation after armor/block, and cumulative health across mixed profiles. Live samples should test the resulting distribution.
3. **Knockback.** Validate the sum of the enchantment level and sprint bonus, including accepted overrides and rejected hits. Compare yaw-scaled horizontal impulse, the single vertical bonus, local attack slowdown, pre-packet server motion, S12 quantization and the server motion restore. Use a dedicated observation audit before adding any enchantment features. For an opponent, a visible glint does not identify the enchantment or level.

## Reproduction

```sh
bash test.sh
bash tests/reference/run-client-fidelity.sh "$MINECRAFT_189_CLASSPATH"
python3 -B -m physics.bedwars_validation recordings/duel.YPgQMlFD recordings/duel.wz4A5P1Z/lunar-main.jsonl recordings/duel.YPgQMlFD/lunar-main.jsonl
python3 -B -m diagnostics.analyze_click_burst recordings/click-burst.cmx4m6y8
python3 -B -m physics.fidelity_check recordings/duel.wz4A5P1Z recordings/duel.YPgQMlFD --compare-body
python3 -B -m physics.benchmark --mode latency --mirrored-phases --episodes 320
PYTHONPATH=. out/rl-venv/bin/python -B tests/trained_policy_parity.py recordings/managed-v3-v4/oneclient.jsonl
```
