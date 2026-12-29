"""Credit boundaries for long-lived, partially collected offline fights."""

from dataclasses import dataclass
from enum import Enum
from math import isfinite


class Boundary(str, Enum):
    TERMINATED = "terminated"
    TRUNCATED = "truncated"
    COLLECTION_CUT = "collection_cut"


@dataclass(frozen=True)
class FragmentEnd:
    """Supply the frozen critic's value at the causal next decision for a live end."""

    kind: Boundary
    bootstrap: float = 0.

    def __post_init__(self):
        if not isinstance(self.kind, Boundary) or not isfinite(self.bootstrap):
            raise ValueError("expected a known fragment kind and finite bootstrap")
        if self.kind is Boundary.TERMINATED and self.bootstrap != 0.:
            raise ValueError("true terminal transitions have zero bootstrap")


def fragment_advantages(rewards, values, ending: FragmentEnd, *, gamma: float, gae_lambda: float):
    """Trace within a fragment, bootstrap once, and never chain into the next arena."""
    if not rewards or len(rewards) != len(values) or not 0 <= gamma <= 1 or not 0 <= gae_lambda <= 1:
        raise ValueError("expected a nonempty aligned fragment and discount factors in [0,1]")
    tail = ending.bootstrap
    advantage = 0.
    result = []
    for reward, value in zip(reversed(rewards), reversed(values), strict=True):
        advantage = reward + gamma * tail - value + gamma * gae_lambda * advantage
        result.append(advantage)
        tail = value
    return result[::-1]
