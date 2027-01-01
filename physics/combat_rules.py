"""Server melee parameters. Defaults retain the pinned vanilla 1.8.9 arithmetic."""

from dataclasses import dataclass
from math import isfinite

from physics._math import float32


@dataclass(frozen=True)
class CombatRules:
    horizontal: float = float32(.4)
    vertical: float = float32(.4)
    sprint_horizontal: float = .5
    sprint_vertical: float = .1
    vertical_limit: float = float32(.4)
    horizontal_divisor: float = 2.
    vertical_divisor: float = 2.
    # Zero retains vanilla's threshold derived from max_hurt_resistant_time.
    immunity_ticks: int = 0
    unbreakable_equipment: bool = False
    synchronize_blocking: bool = False

    def __post_init__(self):
        if type(self.unbreakable_equipment) is not bool or type(self.synchronize_blocking) is not bool:
            raise ValueError("equipment and blocking modes must be boolean")
        impulses = (self.horizontal, self.vertical, self.sprint_horizontal, self.sprint_vertical, self.vertical_limit)
        divisors = (self.horizontal_divisor, self.vertical_divisor)
        if (any(not isfinite(v) or not 0 <= v <= 4 for v in impulses)
                or any(not isfinite(v) or not 1 <= v <= 16 for v in divisors)
                or type(self.immunity_ticks) is not int or not 0 <= self.immunity_ticks <= 20):
            raise ValueError("expected impulses in [0, 4], divisors in [1, 16], and immunity ticks in [0, 20]")
        object.__setattr__(self, "sprint_horizontal", float32(self.sprint_horizontal))


VANILLA = CombatRules()
REPORTED_HYPOTHESIS = CombatRules(horizontal_divisor=1., sprint_vertical=.07, immunity_ticks=9)

# The overnight experiment changes the proposed immunity window to ten ticks.
EXPERIMENTAL_HYPIXEL = CombatRules(horizontal_divisor=1., sprint_vertical=.07, immunity_ticks=10)
