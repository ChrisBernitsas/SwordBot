"""One- or three-tick joint planar motion with independent jump, sprint and tap."""
from dataclasses import dataclass

JOINT_TRAVEL = 2


@dataclass
class Travel:
    forward: int = 0
    strafe: int = 0
    remaining: int = 0

    def apply(self, option):
        if self.remaining == 0:
            planar, duration = divmod(option, 2)
            self.forward, self.strafe = divmod(planar, 3)
            self.remaining = 2 * duration + 1
        self.remaining -= 1
        return self.forward, self.strafe
