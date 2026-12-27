"""Drive ordinary macOS input for the dedicated localhost click-burst experiment."""

import argparse
import json
from pathlib import Path
import random
import re
import shutil
import subprocess
import tempfile
import time

from diagnostics.analyze_click_burst import automated
from physics.validate_duel import by_id


ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "out/localhost-input"
PORT = "127.0.0.1:25565"
ATTACKER = (-443.5, 4, -619.5)
TARGET = (-443.5, 4, -617.5)
PROFILE_DIRS = {
    "lunar": Path.home() / "Library/Application Support/minecraft/combat-recordings",
    "oneclient": Path.home() / "Library/Application Support/Polyfrost/OneClient/.minecraft/combat-recordings",
}
TRACE_NAMES = {"lunar": "lunar-main.jsonl", "oneclient": "oneclient-alt.jsonl"}
GAPS_MS = (6, 15, 30, 45, 55, 75, 100, 150, 200)


def run(*args):
    return subprocess.run(args, check=True, text=True, stdout=subprocess.PIPE).stdout.strip()


def build_helper():
    source = ROOT / "diagnostics/localhost_input.m"
    HELPER.parent.mkdir(exist_ok=True)
    if not HELPER.exists() or HELPER.stat().st_mtime_ns < source.stat().st_mtime_ns:
        run("clang", "-Wall", "-Wextra", "-fobjc-arc", "-framework", "AppKit", "-framework", "CoreGraphics",
            str(source), "-o", str(HELPER))


def wait_for(check, seconds, what):
    stop = time.monotonic() + seconds
    while time.monotonic() < stop:
        result = check()
        if result:
            return result
        time.sleep(.05)
    raise RuntimeError(f"Timed out waiting for {what}")


def socket_rows(output):
    pid = None
    for line in output.splitlines():
        if line.startswith("p"):
            pid = int(line[1:])
        elif line.startswith("n") and pid is not None:
            yield pid, line[1:]


def socket_owners():
    result = subprocess.run(("/usr/sbin/lsof", "-nP", "-iTCP:25565", "-sTCP:LISTEN,ESTABLISHED", "-Fpn"),
                            capture_output=True, text=True)
    if result.returncode not in (0, 1) or result.stderr:
        raise RuntimeError("Cannot inspect localhost Minecraft sockets")
    return tuple(socket_rows(result.stdout))


def client_sockets(rows, server_pid):
    listeners = {(pid, address) for pid, address in rows if "->" not in address}
    if listeners != {(server_pid, PORT)}:
        raise RuntimeError("Expected only the harness server listening at 127.0.0.1:25565")
    peers = {address.partition("->")[2] for pid, address in rows if pid == server_pid and "->" in address}
    if any(not re.fullmatch(r"127\.0\.0\.1:\d+", peer) for peer in peers):
        raise RuntimeError("Found an unexpected server peer")
    clients = {pid for pid, address in rows if address.partition("->")[0] in peers and address.endswith("->" + PORT)}
    if len(clients) != 2 or len(peers) != 2:
        raise RuntimeError("Expected two distinct, connected local Minecraft processes")
    return clients


def identify_clients(pids):
    profiles = {}
    for pid in pids:
        java = run("ps", "-p", str(pid), "-o", "comm=").lower()
        if "/.lunarclient/" in java:
            profiles["lunar"] = pid
        if "/polyfrost/oneclient/" in java:
            profiles["oneclient"] = pid
    if profiles.keys() != PROFILE_DIRS.keys():
        raise RuntimeError("Could not identify both Lunar and OneClient from their local Java executable paths")
    return profiles


def recent_rows(path, size=48_000):
    with path.open("rb") as stream:
        stream.seek(max(0, path.stat().st_size - size))
        if stream.tell():
            stream.readline()
        return [json.loads(line) for line in stream if line.endswith(b"\n")]


def fresh_ends(path):
    return next((row for row in reversed(recent_rows(path)) if row["type"] in ("end", "tick")), None)


def recording_path(profile, before):
    new = set(PROFILE_DIRS[profile].glob("*.jsonl")) - before
    if len(new) > 1:
        raise RuntimeError(f"Multiple new {profile} recordings")
    for path in new:
        if not path.stat().st_size:
            return None
        with path.open() as stream:
            start = json.loads(stream.readline())
        if not start.get("timing") or start.get("server") not in ("localhost", PORT, "127.0.0.1", "localhost:25565"):
            raise RuntimeError(f"{profile} recording is outside the localhost experiment")
        return path, start["me"]


def check_start(trace, client_id, target_id, yaw, after_ms):
    starts = [r for r in recent_rows(trace) if r["type"] == "tick_start" and r["ms"] >= after_ms]
    if not starts:
        return False
    aim = starts[-1].get("aim", {})
    if aim.get("viewer") != client_id or not aim.get("focus") or aim.get("gui") or starts[-1]["blocking"]:
        return False
    eye = aim["eye"]
    if max(abs(eye[0]-ATTACKER[0]), abs(eye[1]-(ATTACKER[1]+1.62)), abs(eye[2]-ATTACKER[2])) > .001:
        return False
    if any(abs((aim[key] - wanted + 180) % 360 - 180) > .01
           for key, wanted in (("yaw", yaw), ("headYaw", yaw), ("pitch", 0))):
        return False
    cached = aim.get("cached") or {}
    return (cached.get("kind") == "MISS" if yaw else cached.get("kind") == "ENTITY" and cached.get("id") == target_id)


def check_server(trace, ids, yaw, after_ms):
    end = next((r for r in reversed(recent_rows(trace)) if r["type"] == "tick_end"), None)
    if end is None or end["ms"] < after_ms:
        return False
    players = by_id(end)
    if players.keys() != set(ids.values()):
        return False
    for profile, pos, angle in (("oneclient", ATTACKER, yaw), ("lunar", TARGET, 180)):
        player = players[ids[profile]]
        if (max(abs(a-b) for a, b in zip(player["pos"], pos)) > .001
                or abs((player["yaw"] - angle + 180) % 360 - 180) > .01
                or player["pitch"] != 0 or player["health"] != 20 or player["resistance"] != 0
                or not player["ground"] or player["item"] != 0 or player["armor"] != 0
                or player["sprinting"] or player["blocking"]):
            return False
    return True


def restore_players(command, names, yaw):
    for profile, pos, angle in (("oneclient", ATTACKER, yaw), ("lunar", TARGET, 180)):
        name = names[profile]
        x, y, z = pos
        command(f"tp {name} {x} {y} {z} {angle} 0")
        command(f"effect {name} 6 1 4 true")


def collect(names, repeats, seed):
    build_helper()
    if subprocess.call((str(HELPER), "probe")):
        raise RuntimeError("Open Terminal, grant it Accessibility permission, and rerun the input probe there.")
    if socket_owners():
        raise RuntimeError("Stop the existing server on port 25565 before opening this dedicated session")
    for folder in PROFILE_DIRS.values():
        if not folder.is_dir():
            raise RuntimeError("The passive recorder must already be installed and used in both profiles")
    recording_root = ROOT / "recordings"
    recording_root.mkdir(exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix="click-burst.", dir=recording_root))
    print(f"Experiment directory: {output.relative_to(ROOT)}", flush=True)
    console_path = output / "server-console.log"
    paths, ids, profiles = {}, {}, {}
    trace = None
    with console_path.open("w") as log:
        server = subprocess.Popen(("bash", "server.sh", "--duel-trace"), stdin=subprocess.PIPE,
                                  stdout=log, stderr=subprocess.STDOUT, cwd=ROOT, text=True)

        def command(line):
            server.stdin.write(line + "\n")
            server.stdin.flush()

        def server_ready():
            if server.poll() is not None:
                raise RuntimeError(f"The diagnostic server stopped. See {console_path}")
            console = console_path.read_text(errors="replace")
            match = re.search(r"Recording authoritative duel events to (\.\./recordings/duel\.\w+/server\.jsonl)", console)
            if match and 'Done (' in console:
                return (ROOT / "server" / match.group(1)).resolve()

        def verified_clients():
            current = client_sockets(socket_owners(), listener)
            if current != set(profiles.values()):
                raise RuntimeError("A client connection changed during the experiment")

        try:
            trace = wait_for(server_ready, 45, "loopback diagnostic server")
            listeners = [pid for pid, address in socket_owners() if address == PORT]
            if len(listeners) != 1:
                raise RuntimeError("Dedicated server did not bind to 127.0.0.1:25565")
            listener = listeners[0]
            if listener != server.pid and int(run("ps", "-p", str(listener), "-o", "ppid=")) != server.pid:
                raise RuntimeError("The listener is not owned by the harness server")
            command("gamerule naturalRegeneration false")
            input("Join localhost in both clients. Leave them windowed, in first-person Survival with empty hands, "
                  "no armor, menus closed, pause-on-lost-focus off, and J recorders stopped. Press Return here when ready. ")
            profiles = identify_clients(client_sockets(socket_owners(), listener))
            for profile in ("lunar", "oneclient"):
                verified_clients()
                before = set(PROFILE_DIRS[profile].glob("*.jsonl"))
                run(str(HELPER), "toggle", str(profiles[profile]))
                paths[profile], ids[profile] = wait_for(lambda: recording_path(profile, before), 6,
                                                       f"a new active {profile} recorder file")
            schedule = [(yaw, gap) for yaw in (0, 30) for gap in GAPS_MS for _ in range(repeats)]
            rng = random.Random(seed)
            rng.shuffle(schedule)
            with (output / "stimulus.jsonl").open("x", buffering=1) as manifest:
                print(json.dumps({"seed": seed, "repeats": repeats, "attacker": ids["oneclient"], "target": ids["lunar"]}),
                      file=manifest)
                for index, (yaw, gap) in enumerate(schedule, 1):
                    verified_clients()
                    restore_players(command, names, yaw)
                    time.sleep(1.5)
                    after_ms = time.time_ns() // 1_000_000 - 500
                    wait_for(lambda: check_server(trace, ids, yaw, after_ms), 3, "settled authoritative setup")
                    wait_for(lambda: check_start(paths["oneclient"], ids["oneclient"], ids["lunar"], yaw, after_ms),
                             3, "focused OneClient at the intended cached pick")
                    verified_clients()
                    phase_ms = rng.randrange(50)
                    time.sleep(phase_ms / 1000)
                    before_ms = time.time_ns() // 1_000_000
                    print(json.dumps(dict(trial=index, yaw=yaw, gap_ms=gap, phase_ms=phase_ms, start_ms=before_ms)),
                          file=manifest)
                    actual_gap = float(run(str(HELPER), "pair", str(profiles["oneclient"]), str(gap)))
                    time.sleep(.5)
                    print(json.dumps(dict(trial=index, posted_gap_ms=actual_gap, end_ms=time.time_ns() // 1_000_000)),
                          file=manifest)
                    print(f"Trial {index}/{len(schedule)} {'off' if yaw else 'on'} target, {gap} ms", flush=True)
                    if index == 1:
                        wait_for(lambda: any(r["type"] == "input" and r.get("binding") == "attack"
                                             and r["ms"] >= before_ms for r in recent_rows(paths["oneclient"])),
                                 3, "OneClient LWJGL input after Quartz posts")
        finally:
            for profile in ("oneclient", "lunar"):
                if profile not in paths:
                    continue
                try:
                    verified_clients()
                    last = fresh_ends(paths[profile])
                    if last and last["type"] != "end":
                        run(str(HELPER), "toggle", str(profiles[profile]))
                        wait_for(lambda: (fresh_ends(paths[profile]) or {}).get("type") == "end", 5,
                                 f"clean {profile} recording stop")
                except (RuntimeError, OSError, subprocess.SubprocessError) as error:
                    print(f"Recorder cleanup for {profile}: {error}")
                shutil.copyfile(paths[profile], output / TRACE_NAMES[profile])
            if server.poll() is None:
                command("stop")
                server.wait(timeout=20)
            if trace is not None and trace.exists():
                shutil.copyfile(trace, output / "server.jsonl")
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    commands.add_parser("probe", help="compile the Quartz helper and check posting permission")
    collect_args = commands.add_parser("run", help="run a fresh click-burst session on localhost")
    collect_args.add_argument("--oneclient", required=True, help="local OneClient in-game name")
    collect_args.add_argument("--lunar", required=True, help="local Lunar in-game name")
    collect_args.add_argument("--repeats", default=3, type=int)
    collect_args.add_argument("--seed", default=19, type=int)
    args = parser.parse_args()
    try:
        if args.mode == "probe":
            build_helper()
            raise SystemExit(subprocess.call((str(HELPER), "probe")))
        names = {"oneclient": args.oneclient, "lunar": args.lunar}
        if any(not re.fullmatch(r"[a-zA-Z0-9_]{1,16}", name) for name in names.values()):
            parser.error("Expected two Minecraft player names")
        if args.oneclient.lower() == args.lunar.lower() or not 1 <= args.repeats <= 10:
            parser.error("Choose distinct players and 1–10 repetitions")
        output = collect(names, args.repeats, args.seed)
        automated(output)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{error}\n")
    print(f"Repeat analysis with python3 -B -m diagnostics.analyze_click_burst {output.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
