"""Stock 1.8.9 loopback control for use state after attack plus stale C08."""
from argparse import ArgumentParser
from hashlib import sha1
import json
from pathlib import Path
import socket
import struct
import subprocess
import time

from diagnostics.sprint_wire_control import Probe

class StockProbe(Probe):
    def loop(self):
        try:
            while True:
                kind, raw = self.read()
                if kind == 1:
                    self.entity = struct.unpack_from(">i", raw)[0]
                elif kind == 8:
                    self.send(6, raw[:32] + b"\x01")
                elif kind == 0:
                    self.send(0, raw)
                if kind in (0x06, 0x12, 0x1c, 0x2f):
                    self.packets.append((kind, raw.hex()))
        except (EOFError, OSError):
            pass

    def use(self, durability):
        self.send(8, struct.pack(">qBhBhB", -1, 255, 268, 1, durability, 0) + bytes(3))

    def release(self):
        self.send(7, bytes([5]) + struct.pack(">q", 0) + bytes(1))

    def health(self):
        return [struct.unpack(">f", bytes.fromhex(raw)[:4])[0] for k, raw in self.packets if k == 6]



def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--trace-agent", type=Path, help="Repeat with the read-only trace enabled")
    args = parser.parse_args()
    folder = args.output.resolve()
    root = Path(__file__).resolve().parents[2]
    jar = root / "server/server.jar"
    if sha1(jar.read_bytes()).hexdigest() != "b58b2ceb36e01bcd8dbf49c8fb66c55a9f0676cd":
        parser.error("The control requires the pinned vanilla Minecraft 1.8.9 server JAR")
    folder.mkdir()
    with socket.socket() as temp:
        temp.bind(("127.0.0.1", 0))
        port = temp.getsockname()[1]
    (folder / "eula.txt").write_text("eula=true\n")
    (folder / "server.properties").write_text(
        f"server-ip=127.0.0.1\nserver-port={port}\nonline-mode=false\nnetwork-compression-threshold=-1\n"
        "level-type=FLAT\ngenerate-structures=false\nspawn-protection=0\nspawn-monsters=false\n"
        "spawn-animals=false\nspawn-npcs=false\nview-distance=3\n")
    jdk = subprocess.check_output(["/usr/libexec/java_home", "-v", "1.8"], text=True).strip()
    flags = [f"-javaagent:{args.trace_agent.resolve()}={folder / 'server.jsonl'}"] if args.trace_agent else []
    with (folder/"console.log").open("w") as log:
        server = subprocess.Popen([jdk+"/bin/java", "-Xmx1G", *flags, "-jar", str(jar), "nogui"],
            cwd=folder, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.PIPE, text=True)
        def wait(predicate):
            for _ in range(200):
                if value := predicate():
                    return value
                if server.poll() is not None:
                    raise RuntimeError("Stock server exited")
                time.sleep(.05)
            raise TimeoutError("Stock scenario timed out")

        def command(text):
            print(text, file=server.stdin, flush=True)

        a = b = None
        try:
            wait(lambda: "Done (" in (folder/"console.log").read_text())
            a,b = StockProbe("HumanProbe",port), StockProbe("BotProbe",port)
            wait(lambda: a.entity is not None and b.entity is not None)
            command("gamerule naturalRegeneration false")
            command("gamemode survival HumanProbe")
            command("gamemode survival BotProbe")
            command("tp HumanProbe 0.5 4 0.5 0 0")
            command("tp BotProbe 0.5 4 2.0 180 0")
            for p in (a,b):
                for slot,item in (("hotbar.0","wooden_sword"),("armor.head","leather_helmet"),
                                  ("armor.chest","leather_chestplate"),("armor.legs","diamond_leggings"),
                                  ("armor.feet","diamond_boots")):
                    command(f"replaceitem entity {p.name} slot.{slot} minecraft:{item}")
            time.sleep(3.6)
            b.sprint()
            start = len(b.packets)
            b.attack(a)
            b.use(0)
            time.sleep(.1)
            b.sprint()                    # START after use, no release.
            a.sprint()
            time.sleep(.1)
            a.attack(b)
            time.sleep(.12)
            b.send(3, b"\x01")
            hp = wait(lambda: next((v for v in b.health() if v < 20), None))
            correction_trial = b.packets[start:]
            assert (0x2f, "000024010c01000100") in correction_trial  # Window 0, slot 36, bumped durability.
            flags = [bytes.fromhex(raw)[2] for kind, raw in correction_trial
                     if kind == 0x1c and raw.startswith(f"{b.entity:02x}00")]
            assert (16, 24) in zip(flags, flags[1:]), flags
            assert any(kind == 0x12 for kind, _ in correction_trial)
            b.release()
            time.sleep(1.1)
            a.sprint()
            a.attack(b)
            time.sleep(.12)
            b.send(3, b"\x01")
            hp2 = wait(lambda: next((v for v in b.health() if v < hp), None))
            def sword_slots(packets):
                return [raw for kind, raw in packets if kind == 0x2f and raw.startswith("000024")]

            # An accepted sword hit alone sends S2F. Two immediate attempts
            # against the same resistance window produce one durability increment.
            time.sleep(1.1)
            start = len(b.packets)
            b.attack(a)
            b.attack(a)
            wait(lambda: sword_slots(b.packets[start:]))
            time.sleep(.15)
            attack_only = sword_slots(b.packets[start:])
            assert attack_only == ["000024010c01000200"], attack_only

            # A mismatched sword-use payload alone starts authoritative use
            # but does not execute C08's inline correction for zero-duration items.
            start = len(b.packets)
            b.use(0)
            time.sleep(.3)
            stale_c08_only = b.packets[start:]
            assert not sword_slots(stale_c08_only), stale_c08_only
            assert any(kind == 0x1c and int(raw[4:6], 16) & 16
                       for kind, raw in stale_c08_only if raw.startswith(f"{b.entity:02x}00")), stale_c08_only
            b.release()

            # Even a C08 carrying the locally predicted correct durability
            # does not cancel the inventory scan's outstanding S2F.
            start = len(b.packets)
            b.attack(a)
            b.use(3)
            matching_c08 = wait(lambda: sword_slots(b.packets[start:]))
            assert matching_c08 == ["000024010c01000300"], matching_c08
            result = {"first_hp": hp, "second_hp": hp2, "bot": b.packets, "human": a.packets,
                      "initial_bot_packets": correction_trial, "attack_only": attack_only,
                      "stale_c08_only": stale_c08_only, "matching_c08": matching_c08}
            (folder/"results.json").write_text(json.dumps(result, indent=2)+"\n")
            print(hp, hp-hp2, correction_trial)
            assert abs((20-hp) - 1.44) < 1e-5 and abs((hp-hp2) - 2.4) < 1e-5
        finally:
            if a and b:
                (folder / "wire.json").write_text(json.dumps({"human": a.packets, "bot": b.packets}))
            if server.poll() is None:
                command("stop")
                try:
                    server.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    server.terminate()
                    server.wait(timeout=5)
                    raise
    if args.trace_agent:
        from physics.validate_duel import iter_trace
        rows = list(iter_trace(folder / "server.jsonl", 1, "shutdown"))
        assert any(r["type"] == "hotbar_slot_send" and r["slot"] == 0
                   and r["stack"] == {"id": 268, "damage": 1, "count": 1} for r in rows)
        assert any(r["type"] == "use_begin" and r["face"] == 255
                   and r["stack"] == {"id": 268, "damage": 3, "count": 1} for r in rows)


if __name__ == "__main__":
    main()
