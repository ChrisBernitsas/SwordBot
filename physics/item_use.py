"""Right-button input for a flat Survival duel with an ordinary floor and swords."""

from dataclasses import dataclass


@dataclass(frozen=True)
class RightClick:
    """Queued presses and the final held bit, including a press-and-release tap."""

    presses: int = 0
    held: bool = False

    def __post_init__(self):
        if type(self.presses) is not int or self.presses < 0 or type(self.held) is not bool:
            raise ValueError("right click requires nonnegative integer presses and a boolean held state")


@dataclass(frozen=True)
class ItemUseTick:
    blocking: bool
    delay: int
    starts: int = 0
    released: bool = False


def step_item_use(button: RightClick, delay: int, *, active: bool, same_slot: bool,
                  sword: bool) -> ItemUseTick:
    """Run the item-use side of runTick after the corresponding attack branch."""
    delay = max(0, delay - 1)
    if active:
        return ItemUseTick(same_slot and button.held, delay, released=not button.held)
    calls = button.presses or int(button.held and delay == 0)
    return ItemUseTick(bool(calls and sword), 4 if calls else delay, calls if sword else 0)
