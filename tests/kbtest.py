import sys, json
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import knockback as k
me = {"pos":[0,4,0],"ground":True}
rows = [{"type":"start","me":1,"server":"x"},
        {"type":"tick","me":me,"others":[{"pos":[2,4,0],"sprinting":True}]},
        {"type":"velocity","id":2,"v":[9,9,9]},
        {"type":"velocity","id":1,"v":[0.3,0.36,0.4]},
        {"type":"explosion","v":[1.0,0.5,0.0]}]
got = list(k.samples(rows))
assert got == [("hit: me on ground, attacker sprinting", 0.5, 0.36), ("explosion", 1.0, 0.5)], got
print("knockback.py ok")
