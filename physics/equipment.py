"""Unenchanted armor slots for flat-ground Survival combat."""

from dataclasses import dataclass
from enum import Enum
from itertools import product


class ArmorMaterial(str, Enum):
    LEATHER = "leather"
    CHAIN = "chain"
    IRON = "iron"
    DIAMOND = "diamond"


# ItemArmor.ArmorMaterial, indexed helmet through boots.
_POINTS = {
    ArmorMaterial.LEATHER: (1, 3, 2, 1),
    ArmorMaterial.CHAIN: (2, 5, 4, 1),
    ArmorMaterial.IRON: (2, 6, 5, 2),
    ArmorMaterial.DIAMOND: (3, 8, 6, 3),
}


@dataclass(frozen=True)
class Armor:
    helmet: ArmorMaterial | None = None
    chestplate: ArmorMaterial | None = None
    leggings: ArmorMaterial | None = None
    boots: ArmorMaterial | None = None

    def __post_init__(self):
        if any(piece is not None and not isinstance(piece, ArmorMaterial) for piece in self.slots):
            raise ValueError("armor slots must contain an ArmorMaterial or None")

    @property
    def slots(self):
        return self.helmet, self.chestplate, self.leggings, self.boots

    @property
    def points(self):
        return sum(_POINTS[piece][slot] for slot, piece in enumerate(self.slots) if piece is not None)


FULL_DIAMOND = Armor(*(ArmorMaterial.DIAMOND,) * 4)
BEDWARS_ARMOR = tuple(Armor(ArmorMaterial.LEATHER, ArmorMaterial.LEATHER, legs, boots)
                      for legs, boots in product(ArmorMaterial, repeat=2))
