"""Reusable spatial-prefix buffers for the event-wave shared library."""

import ctypes as c

INPUT = c.c_double * 12
OUTPUT = c.c_double * 16


class SpatialBatch:
    def __init__(self, library, capacity):
        if type(capacity) is not int or capacity < 1:
            raise ValueError("capacity must be a positive integer")
        self.capacity = capacity
        self.inputs = (INPUT * capacity)()
        self.outputs = (OUTPUT * capacity)()
        self._lib = c.CDLL(str(library))
        self._project = self._lib.swordbot_combat_spatial_v2
        self._project.argtypes = (c.POINTER(INPUT), c.POINTER(OUTPUT), c.c_size_t)
        self._project.restype = None

    def run(self, count):
        if type(count) is not int or not 0 <= count <= self.capacity:
            raise ValueError("count outside buffer capacity")
        self._project(self.inputs, self.outputs, count)
        return self.outputs
