"""Opt-in 1.8.9 round-manager integration test on a disposable loopback server."""

from contextlib import ExitStack, suppress
from io import BytesIO
import json
from pathlib import Path
from queue import Empty, Queue
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
from threading import Thread
from time import monotonic, sleep

ROOT = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1"
HUMAN, BOT = "RoundHuman", "RoundBot"


def varint(value):
    encoded = bytearray()
    while value >= 128:
        encoded.append((value & 127) | 128)
        value >>= 7
    return bytes(encoded) + bytes((value,))


def read_varint(stream):
    value = 0
    for shift in range(0, 35, 7):
        raw = stream.read(1)
        if not raw:
            raise EOFError
        value |= (raw[0] & 127) << shift
        if not raw[0] & 128:
            return value
    raise ValueError("oversized VarInt")


def text(value):
    encoded = value.encode()
    return varint(len(encoded)) + encoded


def read_text(stream):
    return stream.read(read_varint(stream)).decode()


class Player:
    def __init__(self, port, name):
        self.sock = socket.create_connection((HOST, port), timeout=5)
        self.sock.settimeout(None)
        self.messages = Queue()
        self.equipment = {}
        self.chat = []
        self.send(0, varint(47) + text(HOST) + struct.pack(">H", port) + varint(2))
        self.send(0, text(name))
        self.reader = Thread(target=self.receive, daemon=True)
        self.reader.start()

    def send(self, kind, payload):
        data = varint(kind) + payload
        self.sock.sendall(varint(len(data)) + data)

    def receive(self):
        try:
            with self.sock.makefile("rb") as stream:
                assert read_varint(BytesIO(stream.read(read_varint(stream)))) == 2
                while True:
                    packet = BytesIO(stream.read(read_varint(stream)))
                    kind = read_varint(packet)
                    if kind == 0:
                        self.send(0, packet.read())
                    elif kind == 0x02:
                        self.chat.append(json.loads(read_text(packet)))
                    elif kind == 0x3F and read_text(packet) == "SwordBotRound":
                        self.messages.put(json.loads(packet.read()))
                    elif kind == 0x04:
                        entity = read_varint(packet)
                        slot, item = struct.unpack(">hh", packet.read(4))
                        self.equipment[entity, slot] = (item, packet.read())
                    elif kind == 0x07:
                        self.messages.put({"event": "respawn"})
                    elif kind == 0x08:
                        x, y, z, yaw, pitch, flags = struct.unpack(">dddffB", packet.read())
                        if flags == 0:
                            self.send(0x06, struct.pack(">dddff?", x, y, z, yaw, pitch, True))
        except (OSError, EOFError):
            return

    def position(self, x, y, z, ground):
        self.send(0x04, struct.pack(">ddd?",x,y,z,ground))

    def command(self, message):
        self.send(1, text("/round " + message))

    def wait_for(self, event):
        deadline = monotonic() + 9
        while monotonic() < deadline:
            try:
                data = self.messages.get(timeout=max(.01, deadline - monotonic()))
            except Empty:
                break
            if data["event"] == event:
                return data
        raise AssertionError(f"no {event} packet")

    def close(self):
        with suppress(OSError):
            self.sock.shutdown(socket.SHUT_RDWR)
        self.sock.close()


def duel(server, port, trace, log, players, proxy_ports, agent):
    proxy = proxy_ports is not None
    def console(command):
        server.stdin.write(command + "\n")
        server.stdin.flush()

    deadline = monotonic() + 35
    while monotonic() < deadline:
        contents = log.read_text()
        if "Done (" in contents and "SwordBot rounds ready" in contents:
            break
        if server.poll() is not None:
            raise AssertionError("disposable server exited on startup")
        sleep(.1)
    else:
        raise AssertionError("disposable server did not become ready")
    human = Player(proxy_ports[0] if proxy else port, HUMAN)
    players.append(human)
    bot = Player(proxy_ports[1] if proxy else port, BOT)
    players.append(bot)
    deadline = monotonic() + 5
    while not all(f"{name} joined the game" in log.read_text() for name in (HUMAN, BOT)):
        assert monotonic() < deadline, "two-player login timed out"
        sleep(.05)

    bot.command("start")
    human.command("start NaN fixed")
    if proxy:
        # Build again before first use of RoundLatency.Plan, while the JVM holds the old JAR open.
        inode = agent.stat().st_ino
        subprocess.run(("bash", "diagnostics/build.sh", str(agent)), cwd=ROOT, check=True, timeout=30)
        assert agent.stat().st_ino != inode
        human.command("latency human fixed 20 20")
        human.command("latency bot fixed 40 40")
        human.command("kit human chain-iron-stone")
        human.command("kit bot iron-wood")
        human.command("cps 8")
    else:
        human.command("latency human fixed 20 20")
        human.command("start 8 v2a-greedy 0")
        deadline = monotonic() + 5
        while "Caused by: java.net.ConnectException" not in log.read_text():
            assert monotonic() < deadline, "proxy connection failure lost its stack trace"
            sleep(.05)
        human.command("latency human proxy")
    human.command("start 8 v2a-greedy 0")
    ready = human.wait_for("round_ready")
    assert (ready["round_id"], ready["distance"], ready["opponent"], ready["bot"]) == (1, 8, "v2a-greedy", False)
    assert ready["limit_seconds"] == 0
    assert bot.wait_for("round_ready")["bot"] is True
    start = human.wait_for("round_start")
    assert start["server_tick"] - ready["server_tick"] == 100
    assert start["chat_telemetry"] and start["bot_cps"] == (8 if proxy else 10)
    human.command("cps 12")  # Active fights cannot change the current or next-round cap.

    if proxy:
        assert start["latency_ms"] == {"human": [20, 20], "bot": [40, 40]}, start
        assert start["kits"]["human"]["weapon_id"] == 272 and start["kits"]["human"]["armor_points"] == 10
        assert start["kits"]["bot"]["name"] == "iron-wood"
        assert start["kits"]["bot"]["weapon_id"] == 268 and start["kits"]["bot"]["armor_points"] == 11
    assert bot.wait_for("round_start")["round_id"] == 1
    if proxy:
        console(f"tp {BOT} -443.5 4 -616.5")
        sleep(.35)
        # Normal C08 use-in-air packet with the assigned wooden sword.
        bot.send(0x08, struct.pack(">qBhBhBBBB", -1, 255, 268, 1, 0, 0, 0, 0, 0))
        sleep(.25)
        human.send(2, varint(start["bot_entity"]) + varint(1))
        sleep(.25)
    console(f"kill {BOT}")
    first = human.wait_for("round_end")
    assert (first["result"], first["wins"], first["human_health"], first["bot_health"]) == ("win", 1, 20, 0)
    assert first["duration_ticks"] >= 1 and first["duration_ms"] > 0
    assert first["session_id"] == start["session_id"]
    bot_entity = start["bot_entity"]
    helmet, helmet_tags = human.equipment[bot_entity, 4]
    chest, chest_tags = human.equipment[bot_entity, 3]
    assert (helmet, chest) == (298, 299)
    for tags in (helmet_tags, chest_tags):
        assert b"\x01\x00\x0bUnbreakable\x01" in tags
    assert b"\x02\x00\x02id\x00\x06" in helmet_tags
    assert b"\x02\x00\x03lvl\x00\x01" in helmet_tags
    assert b"ench" not in chest_tags
    if not proxy:
        assert start["kits"]["bot"] == {"name": "diamond-wood", "armor_points": 13, "weapon_id": 268,
                                         "permanent_leather": True, "helmet_aqua_affinity": 1,
                                         "sharpness": 0, "protection_per_piece": 0}
        assert human.equipment[bot_entity, 1][0] == 313  # Diamond boots.
        assert human.equipment[bot_entity, 2][0] == 312  # Diamond leggings.

    if proxy:
        assert first["combat"]["human"]["attack_packets"] == 1 and first["combat"]["human"]["damage_accepted"] == 1, first
        assert first["combat"]["bot"]["mitigating_blocks"] == 1 and first["combat"]["bot"]["effective_hp_prevented"] > 0, first
        assert "Bot blocked 1 damaging hits" in json.dumps(human.chat)
    bot.wait_for("respawn")

    if proxy:
        human.command("latency bot random 60 90 0.25")
    human.command("reset")
    again = human.wait_for("round_ready")
    assert again["distance"] == 8
    assert again["bot_cps"] == (8 if proxy else 10)
    if proxy:
        assert again["latency_ms"]["human"] == [20, 20], again
        outbound, inbound = again["latency_ms"]["bot"]
        assert 60 <= outbound + inbound <= 90 and abs(3 * outbound - inbound) < 1e-8
    assert bot.wait_for("round_ready")["distance"] == 8
    human.command("start 10 v4-sampled")
    aborted = human.wait_for("round_end")
    assert (aborted["reason"], aborted["duration_ticks"], aborted["wins"]) == ("reset", 0, 1)
    assert human.wait_for("round_ready")["opponent"] == "v4-sampled"
    assert bot.wait_for("round_ready")["opponent"] == "v4-sampled"
    second = human.wait_for("round_start")
    if proxy:
        console(f"tp {BOT} -443.5 4 -616.5")
        sleep(.35)
        sprint = varint(second["bot_entity"]) + varint(3) + varint(0)
        attack = varint(second["human_entity"]) + varint(1)
        bot.send(0x0B, sprint)
        bot.send(0x02, attack)
        bot.send(0x0B, sprint)
        sleep(.65)
        bot.send(0x02, attack)
        sleep(.3)
    console(f"kill {HUMAN}")
    loss = human.wait_for("round_end")
    assert (loss["round_id"], loss["result"], loss["wins"], loss["losses"]) == (3, "loss", 1, 1)
    if proxy:
        assert loss["combat"]["bot"]["sprint_resets_into_accepted_hits"] == 1, loss
        assert "Bot sprint resets into accepted sprint hits: 1" in json.dumps(human.chat)
        assert "attack packets/s" not in json.dumps(human.chat)
    human.wait_for("respawn")
    human.command("stop")
    assert human.wait_for("round_stop")["losses"] == 1
    human.command("cps 10")
    human.command("cps 31")  # Invalid input must leave the saved cap alone.
    human.command("telemetry off")
    human.command("kit bot p4-diamond")
    human.command("start 4 terrain-b-mid-greedy")
    ready = human.wait_for("round_ready")
    assert (ready["round_id"], ready["distance"], ready["opponent"]) == (4, 4, "terrain-b-mid-greedy")
    assert ready["bot_cps"] == 10 and not ready["chat_telemetry"]
    assert ready["kits"]["bot"]["armor_points"] == 20 and ready["kits"]["bot"]["weapon_id"] == 276
    assert ready["kits"]["bot"]["helmet_aqua_affinity"] == 0
    assert ready["kits"]["bot"]["protection_per_piece"] == 4
    assert ready["kits"]["bot"]["sharpness"] == 1
    console("stop")
    assert server.wait(timeout=20) == 0
    assert "Couldn't process command" not in log.read_text()

    rows = list(map(json.loads, trace.read_text().splitlines()))
    assert rows[-1]["reason"] == "shutdown"
    assert [row["seq"] for row in rows] == list(range(len(rows)))
    ends = [row["result"] for row in rows if row["type"] == "round_end"]
    assert ends == ["win", "aborted", "loss", "aborted"]
    assert any(row.get("reason") == "server_shutdown" and row["type"] == "round_end" for row in rows)
    assert sum(row["type"] == "round_stop" for row in rows) == 2
    for started in (start, second):
        tick = started["server_tick"]
        candidates = [row["states"] for row in rows
                      if row["type"] == "tick_end" and tick <= row["tick"] <= tick + 2]
        expected_kit = {started[f"{role}_entity"]: (kit["armor_points"], kit["weapon_id"])
                        for role, kit in started["kits"].items()}
        assert any(all((s["armor"], s["item"]) == expected_kit[s["id"]] for s in states) for states in candidates)
        assert abs(started["bot_feet"][2] - started["human_feet"][2]) == started["distance"], started
        assert started["bot_feet"][:2] == started["human_feet"][:2] == [-443.5, 4]
    print("Fixed rounds verified on vanilla 1.8.9: authorization, countdown, reset, kit, spacing, markers, win/loss and automatic respawn.")


def main(scenario=duel, preserve=None):
    java_home = subprocess.check_output(("/usr/libexec/java_home", "-v", "1.8"), text=True).strip()
    proxy = "--proxy" in sys.argv[1:]
    with ExitStack() as reserved:
        ports = []
        for _ in range(4):
            probe = reserved.enter_context(socket.socket())
            probe.bind((HOST, 0))
            ports.append(probe.getsockname()[1])
    port, human_port, bot_port, control = ports
    with tempfile.TemporaryDirectory(prefix="swordbot-round-test-") as directory:
        root = Path(directory)
        agent = root / "duel-trace-agent.jar"
        subprocess.run(("bash", "diagnostics/build.sh", str(agent)), cwd=ROOT, check=True, timeout=30)
        shutil.copyfile(ROOT / "server/eula.txt", root / "eula.txt")
        (root / "server.properties").write_text(
            f"server-ip={HOST}\nserver-port={port}\nonline-mode=false\nlevel-type=FLAT\n"
            "view-distance=2\ngenerate-structures=false\nspawn-protection=0\nnetwork-compression-threshold=-1\n"
        )
        for filename in ("banned-ips.json", "banned-players.json", "ops.json", "whitelist.json"):
            (root / filename).write_text("[]")
        log, trace = root / "console.log", root / "trace.jsonl"
        players = []
        with log.open("w") as stream:
            server = subprocess.Popen(
                (f"{java_home}/bin/java", "-Xmx768m", f"-Dswordbot.rounds.human={HUMAN}",
                 f"-Dswordbot.rounds.bot={BOT}", f"-Dswordbot.rounds.proxy.control={control}",
                 f"-javaagent:{agent}={trace}",
                 "-jar", str(ROOT / "server/server.jar"), "nogui"), cwd=root,
                stdin=subprocess.PIPE, stdout=stream, stderr=subprocess.STDOUT, text=True)
            relay = None
            try:
                if proxy:
                    relay = subprocess.Popen((sys.executable, "-B", "-c",
                        f"from diagnostics import round_latency as r; r.BACKEND = {port}; "
                        f"r.PORTS = {{'human': {human_port}, 'bot': {bot_port}}}; r.CONTROL = {control}; r.main()"), cwd=ROOT,
                        stdout=subprocess.PIPE, text=True)
                    assert f":{human_port}:" in relay.stdout.readline() and f":{bot_port}:" in relay.stdout.readline()
                scenario(server, port, trace, log, players, (human_port, bot_port) if proxy else None, agent)
            except Exception:
                print(log.read_text()[-6000:])
                raise
            finally:
                if relay is not None:
                    relay.terminate()
                    relay.wait(timeout=5)
                for player in players:
                    player.close()
                if server.poll() is None:
                    server.terminate()
                    server.wait(timeout=15)
                if preserve is not None:
                    preserve.mkdir()
                    if trace.exists():
                        shutil.copyfile(trace,preserve/"server.jsonl")
                    shutil.copyfile(log,preserve/"console.log")


if __name__ == "__main__":
    main()
