"""Direct sprint pursuit and a paired voluntary-return ablation on recorded suite seeds."""

import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess

from learning.curriculum_env import PITCH, YAW, bearing, controls
from learning.engagement_benchmark import Trial, gap_projection
from learning.engagement_train import evaluations
from physics.fixed_rule import has_pick


def pursuit_choice(observation, *, hold=False):
    """An observation-only reference using the learned policy's seven discrete heads."""
    _, _, _, _, yaw_error, pitch_error = bearing(observation)
    yaw = min(range(len(YAW)), key=lambda i: abs(yaw_error - YAW[i] * .15))
    pitch = min(range(len(PITCH)), key=lambda i: abs(pitch_error - PITCH[i] * .15))
    aligned = abs(yaw_error - YAW[yaw] * .15) <= 55
    travel = int(aligned and not hold)
    candidate = (yaw, pitch, travel, 0, 0, travel, 0)
    action = controls(observation, candidate)
    return (*candidate[:-1], int(not hold and has_pick(observation, action.yaw, action.pitch)))


class PursuitTrial(Trial):
    def __init__(self, job, *, can_return):
        super().__init__(job)
        self.opponent.can_return = can_return
        self.excursion = False
        self.chased_contact = False
        self.first_retreat = None
        self.retreat_damage = 0.

    def finish_tick(self, frame, shaping):
        tick = frame.server.tick
        super().finish_tick(frame, shaping)
        gap = gap_projection(self.pos, self.pos)[0]
        if self.opponent.phase == "retreat":
            self.first_retreat = tick if self.first_retreat is None else self.first_retreat
            if not self.excursion and gap >= 4:
                self.excursion = True
                self.chased_contact = False
                self.metrics["retreat_excursions"] += 1
            if self.excursion and not self.chased_contact and gap <= 3.4:
                self.chased_contact = True
                self.metrics["contacts_before_return"] += 1
            for event in frame.server.attacks:
                if event.intent.attacker == self.player and event.damage.accepted:
                    self.metrics["hits_before_return"] += 1
                    self.retreat_damage += event.damage.applied_damage
        else:
            self.excursion = False


def run_trial(job, controller, can_return):
    trial = PursuitTrial(job, can_return=can_return)

    def act(player, _, obs):
        if player != trial.player:
            return trial.rival(obs)
        # Only the waiting ablation reads the scenario phase. The direct
        # controller has the same policy and observations in both worlds.
        choices = pursuit_choice(obs, hold=controller == "wait" and trial.opponent.phase == "retreat")
        action = controls(obs, choices)
        trial.taps += action.attack_presses
        return action

    while trial.outcome is None:
        trial.finish_tick(trial.scheduler.step_observed(act), False)
    return dict(trial.result(), controller=controller, can_return=can_return,
                first_retreat=trial.first_retreat, retreat_damage=trial.retreat_damage)


def summarize(rows):
    result = {}
    for row in rows:
        key = f"{row['style']}/{row['band']}/{row['controller']}/{'return' if row['can_return'] else 'stay-away'}"
        cell = result.setdefault(key, Counter())
        cell.update(row["metrics"])
        cell.update(duels=1, wins=row["win"], timeouts=row["timeout"], retreat_damage=row["retreat_damage"],
                    reentries=len(row["reentry_delays"]), rewards=row["reward"], dealt=row["dealt"],
                    received=row["received"], retreat_started=row["first_retreat"] is not None)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(Path("out").resolve()) or output == Path("out").resolve():
        parser.error("use a fresh directory under out/")
    output.mkdir()
    rows = []
    with (output / "duels.jsonl").open("x") as stream:
        for final, style in ((False, "CatchableRetreat"), (True, "HeldoutRetreat"), (True, "Retreat")):
            for job in evaluations(final):
                if job[2] != style:
                    continue
                # Use the full existing suite for direct pursuit. Restrict
                # the crossed return/wait comparison to the primary band.
                conditions = [("direct", True)]
                if job[3] == "approach" and style != "Retreat":
                    conditions.extend((("wait", True), ("direct", False), ("wait", False)))
                for name, can_return in conditions:
                    row = run_trial(job, name, can_return)
                    rows.append(row)
                    stream.write(json.dumps(row) + "\n")
    (output / "summary.json").write_text(json.dumps(summarize(rows), indent=2) + "\n")
    (output / "manifest.json").write_text(json.dumps(dict(
        commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(), duels=len(rows)),
        indent=2) + "\n")
    print(f"Saved {len(rows)} pursuit duels in {output}")


if __name__ == "__main__":
    main()
