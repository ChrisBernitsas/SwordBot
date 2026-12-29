"""Offline experimental binding for the flat-floor C++ picker."""

import ctypes as c
from pathlib import Path
import subprocess

from physics.targeting import MouseOver, PickKind

_VEC = c.c_double * 3
_KINDS = (PickKind.MISS, PickKind.BLOCK, PickKind.ENTITY)


class Query(c.Structure):
    _fields_ = [("eyes", _VEC), ("minimum", _VEC), ("maximum", _VEC),
                ("yaw", c.c_double), ("pitch", c.c_double), ("floor_height", c.c_double),
                ("has_floor", c.c_int32), ("pickable", c.c_int32)]

    @classmethod
    def from_view(cls, view, target, floor):
        if not -1e6 <= view.head_yaw <= 1e6 or not -1e6 <= view.pitch <= 1e6:
            raise ValueError("native targeting requires finite, bounded camera angles")
        active = target is not None and target.pickable
        return cls(_VEC(*view.eyes), _VEC(*target.bounds.minimum) if active else _VEC(),
                   _VEC(*target.bounds.maximum) if active else _VEC(), view.head_yaw, view.pitch,
                   floor if floor is not None else 0., floor is not None, active)


class Result(c.Structure):
    _fields_ = [("point", _VEC), ("kind", c.c_int32), ("has_point", c.c_int32)]

    def mouse_over(self, target):
        return MouseOver(_KINDS[self.kind], tuple(self.point) if self.has_point else None,
                         target.entity_id if self.kind == 2 else None)


class NativeTargeting:
    def __init__(self, library):
        self._lib = c.CDLL(str(Path(library).resolve()))
        self._pick = self._lib.swordbot_pick_batch
        self._pick.argtypes = [c.POINTER(Query), c.POINTER(Result), c.c_size_t]
        self._pick.restype = None

    def run(self, queries, results):
        """Run on reusable contiguous arrays without per-query Python calls."""
        if len(queries) != len(results):
            raise ValueError("query and result counts must match")
        self._pick(queries, results, len(queries))

    def pick(self, view, target, *, floor_height=None):
        query = Query.from_view(view, target, floor_height)
        result = Result()
        self._pick(c.byref(query), c.byref(result), 1)
        return result.mouse_over(target)


def build(output):
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    source = Path(__file__).parent / "native" / "targeting.cpp"
    subprocess.run(["c++", "-std=c++20", "-O3", "-ffp-contract=off", "-shared",
                    "-fPIC", str(source), "-o", str(output)], check=True)
    return output
