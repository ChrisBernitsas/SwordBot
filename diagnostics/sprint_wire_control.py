"""Probe own-player S1C and S20 on an isolated localhost vanilla server.

Uses two protocol fixtures, with no game accounts or application-level client prediction.
"""
import argparse
from io import BytesIO
import json
from pathlib import Path
import socket
import struct
import subprocess
import threading
import time

from physics.combat_rules import REPORTED_HYPOTHESIS

def vi(n):
    out = bytearray()
    while n > 127:
        out.append((n & 127) | 128)
        n >>= 7
    return bytes(out) + bytes([n])

def integer(stream):
    n = 0
    for i in range(5):
        b = stream.read(1)
        if not b:
            raise EOFError
        n |= (b[0] & 127) << (7*i)
        if b[0] < 128:
            return n
    raise ValueError("oversize varint")

def string(s):
    return vi(len(s)) + s.encode()

class Probe:
    def __init__(self, name, port):
        self.name = name
        self.socket = socket.create_connection(("127.0.0.1", port))
        self.fp = self.socket.makefile("rb")
        self.packets = []
        self.entity = None
        self.send(0, vi(47)+string("localhost")+struct.pack(">H", port)+vi(2))
        self.send(0, string(name))
        kind, _ = self.read()
        assert kind == 2, kind
        self.reader = threading.Thread(target=self.loop, daemon=True)
        self.reader.start()
    def send(self, kind, body):
        wire = vi(kind) + body
        self.socket.sendall(vi(len(wire))+wire)
    def read(self):
        raw = BytesIO(self.fp.read(integer(self.fp)))
        return integer(raw), raw.read()
    def loop(self):
        while True:
            try:
                kind, raw = self.read()
            except EOFError:
                return
            now = time.monotonic_ns()
            if kind == 1:
                self.entity = struct.unpack_from(">i", raw)[0]
            elif kind == 8:
                self.send(6, raw[:32]+b"\x01")
            elif kind == 0:
                self.send(0, raw)
            if kind in (0x1c, 0x20, 0x12, 0x1a, 0x40):
                self.packets.append(dict(who=self.name, at=now, kind=kind, raw=raw.hex()))
    def sprint(self):
        self.send(0x0b, vi(self.entity)+vi(3)+vi(0))
    def attack(self, target):
        self.send(2, vi(target.entity)+vi(1))

def check(folder, markers, packets, reported):
    trace = [json.loads(line) for line in (folder/"server.jsonl").open()]
    assert trace[-1]["type"] == "end"
    sends = [r["raw"] for r in trace if r["type"] == "velocity_send" and r["player"] == markers[0]["target"]]
    expected_y = 3446 if reported else 3686
    assert sends == [[0, expected_y, 7200]], sends
    hits = [r for r in trace if r["type"] == "damage_end"]
    assert [r["accepted"] for r in hits] == [True, False], hits
    ends = [r for r in trace if r["type"] == "attack_end"]
    attacker = markers[0]["attacker"]
    assert [next(s["sprinting"] for s in r["states"] if s["id"] == attacker) for r in ends] == [False, True]

    fresh, repeated = (marker["at"] for marker in markers)
    own = [p for p in packets if p["who"] == "SprintProbe"]
    flag_clear = vi(attacker) + bytes([0, 0, 127])
    clears = [p for p in own if p["kind"] == 0x1c and bytes.fromhex(p["raw"]) == flag_clear]
    assert any(fresh <= p["at"] < repeated for p in clears)
    assert not any(repeated <= p["at"] for p in clears)
    modifier = "662a6b8dda3e4c1c881396ea6097278d"
    properties = [p for p in own if p["kind"] == 0x20 and fresh <= p["at"] < repeated
                  and bytes.fromhex(p["raw"]).startswith(vi(attacker))]
    assert [modifier in p["raw"] for p in properties] == [False, True], properties
    assert not any(p["kind"] == 0x20 and repeated <= p["at"] for p in own)
    print(f"Fresh: same-tick server sprint clear and own S1C/S20. Rejected: no clear. {folder}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new output directory for isolated world and captures")
    parser.add_argument("--jar", type=Path, default=Path("server/server.jar"))
    parser.add_argument("--agent", type=Path, default=Path("out/duel-trace-agent.jar"))
    parser.add_argument("--reported-hypothesis", action="store_true", help="isolated experimental knockback and immunity settings")
    args = parser.parse_args()
    folder = args.output.resolve()
    folder.mkdir()
    with socket.socket() as reserve:
        reserve.bind(("127.0.0.1", 0))
        port = reserve.getsockname()[1]
    (folder / "eula.txt").write_text(Path("server/eula.txt").read_text())
    (folder / "server.properties").write_text(
        f"server-ip=127.0.0.1\nserver-port={port}\nonline-mode=false\nnetwork-compression-threshold=-1\n"
        "level-type=FLAT\ngenerate-structures=false\npvp=true\nspawn-protection=0\n"
        "spawn-monsters=false\nspawn-animals=false\nspawn-npcs=false\nview-distance=3\n")
    java = subprocess.check_output(["/usr/libexec/java_home","-v","1.8"],text=True).strip()+"/bin/java"
    jar = args.jar.resolve(strict=True)
    agent = args.agent.resolve(strict=True)
    override = []
    if args.reported_hypothesis:
        rules = REPORTED_HYPOTHESIS
        values = (rules.horizontal, rules.vertical, rules.sprint_horizontal, rules.sprint_vertical,
                  rules.vertical_limit, rules.horizontal_divisor, rules.vertical_divisor, rules.immunity_ticks)
        override = ["-Dswordbot.combat.rules=" + ",".join(map(str, values))]
    markers = []
    with (folder/"console.log").open("w") as stdout:
        server = subprocess.Popen([java,"-Xmx1G",*override,f"-javaagent:{agent}={folder / 'server.jsonl'}",
                                   "-jar", str(jar), "nogui"], cwd=folder, stdin=subprocess.PIPE,
                                  stdout=stdout, stderr=subprocess.STDOUT, text=True)
        def command(text):
            server.stdin.write(text+"\n")
            server.stdin.flush()
        def wait_for(test):
            for _ in range(200):
                if test():
                    return
                if server.poll() is not None:
                    raise RuntimeError("server exited")
                time.sleep(.1)
            raise TimeoutError("isolated vanilla server did not settle")
        try:
            wait_for(lambda: 'Done (' in (folder/"console.log").read_text())
            a,b = Probe("SprintProbe",port),Probe("TargetProbe",port)
            wait_for(lambda: a.entity is not None and b.entity is not None)
            time.sleep(.6)
            command("tp SprintProbe 0.5 4 0.5 0 0")
            command("tp TargetProbe 0.5 4 2.8 180 0")
            time.sleep(3.5)
            a.sprint()
            time.sleep(.2)
            markers.append(dict(case="fresh",at=time.monotonic_ns(),attacker=a.entity,target=b.entity))
            a.attack(b)
            time.sleep(.13)
            a.sprint()
            time.sleep(.1)
            markers.append(dict(case="resistant",at=time.monotonic_ns(),attacker=a.entity,target=b.entity))
            a.attack(b)
            time.sleep(.32)
            with (folder/"wire.jsonl").open("x") as stream:
                for p in sorted(markers+a.packets+b.packets,key=lambda r:r["at"]):
                    print(json.dumps(p),file=stream)
        finally:
            if server.poll() is None:
                command("stop")
                try:
                    server.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    server.terminate()
                    server.wait(timeout=5)
                    raise

    check(folder, markers, a.packets + b.packets, args.reported_hypothesis)


if __name__ == "__main__":
    main()
