"""Drive ordinary macOS input for the dedicated localhost click-burst experiment."""

import argparse
import json
from pathlib import Path
import random
import re
import select
import shutil
import subprocess
import tempfile
import time
from uuid import uuid4

from diagnostics.analyze_click_burst import automated
from diagnostics.deploy_lab import deploy
from diagnostics.experiments import TARGET, plan
from physics.validate_duel import by_id


ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "out/localhost-input"
PORT = "127.0.0.1:25565"
ATTACKER = (-443.5, 4, -619.5)
PROFILE_DIRS = {
    "lunar": Path.home() / "Library/Application Support/minecraft/combat-recordings",
    "oneclient": Path.home() / "Library/Application Support/Polyfrost/OneClient/.minecraft/combat-recordings",
}
TRACE_NAMES = {"lunar": "lunar-main.jsonl", "oneclient": "oneclient-alt.jsonl"}


def run(*args):
    return subprocess.run(args, check=True, text=True, stdout=subprocess.PIPE, timeout=25).stdout.strip()


def build_helper():
    source = ROOT / "diagnostics/localhost_input.m"
    HELPER.parent.mkdir(exist_ok=True)
    if not HELPER.exists() or HELPER.stat().st_mtime_ns < source.stat().st_mtime_ns:
        run("clang", "-Wall", "-Wextra", "-fobjc-arc", "-framework", "AppKit", "-framework", "CoreGraphics",
            "-framework", "ApplicationServices",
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


def client_sockets(rows, server_pid, login_peers=None):
    listeners = {(pid, address) for pid, address in rows if "->" not in address}
    if listeners != {(server_pid, PORT)}:
        raise RuntimeError("Expected only the harness server listening at 127.0.0.1:25565")
    peers = {address.partition("->")[2] for pid, address in rows if pid == server_pid and "->" in address}
    if any(not re.fullmatch(r"127\.0\.0\.1:\d+", peer) for peer in peers):
        raise RuntimeError("Found an unexpected server peer")
    if login_peers is not None:
        peers &= login_peers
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


def lab_command(profile, command):
    directory = PROFILE_DIRS[profile].parent / ".swordbot-local-lab"
    directory.mkdir(mode=0o700, exist_ok=True)
    request = directory / "request.json"
    reply = directory / "reply.json"
    token = uuid4().hex
    temporary = directory / f"{token}.tmp"
    temporary.write_text(json.dumps({"token": token, "command": command, "ms": time.time_ns() // 1_000_000}))
    temporary.replace(request)

    def response():
        if reply.exists():
            result = json.loads(reply.read_text())
            if result.get("token") == token:
                return result

    try:
        result = wait_for(response, 4, f"{profile} lab reply to {command}. Install recorder-lab.jar and relaunch 1.8.9")
    finally:
        if request.exists():
            request.unlink(missing_ok=True)
    if not result["ok"]:
        screen = result.get("screen") or "none"
        raise RuntimeError(f"{profile} {command}: {result['error']} (screen: {screen})")
    return result


def require_setup(profile, state, *, focus=False):
    problems = []
    for key, expected, message in (
        ("survival", True, "player must be in Survival"),
        ("empty_hand", True, "select an empty hotbar slot"),
        ("armor_empty", True, "remove all equipped armor"),
        ("sprinting", False, "release movement and disable sticky sprint if it persists"),
        ("pause", False, "pause on lost focus is still enabled"),
        ("perspective", 0, "first-person camera was not set"),
        ("screen", "", "a menu is covering gameplay"),
    ):
        if state.get(key) != expected:
            problems.append(message)
    if focus and not (state.get("active") and state.get("focused")):
        problems.append("the foreground OneClient window did not capture gameplay input")
    if problems:
        raise RuntimeError(f"{profile}: {'; '.join(problems)}")


def focus_attacker(pid, *, pointer=False):
    def focus():
        state = lab_command("oneclient", "status")
        if not state.get("active"):
            run(str(HELPER), "focus", str(pid))
            return None
        if not state.get("focused") or state.get("screen"):
            return lab_command("oneclient", "focus")
        return state

    run(str(HELPER), "focus-input" if pointer else "focus", str(pid))
    state = wait_for(focus, 6, "OneClient to acquire gameplay focus after native window activation")
    require_setup("oneclient", state, focus=True)
    # Drain any cursor repositioning from the focus handoff before the next server pose reset.
    time.sleep(.25)
    return state


def logged_in_peers(console, names, profiles):
    ports = dict(re.findall(r"([a-zA-Z0-9_]+)\[/127\.0\.0\.1:(\d+)\] logged in with entity id", console))
    if not all(name in ports for name in names.values()):
        return None
    return {f"127.0.0.1:{ports[name]}": profiles[profile] for profile, name in names.items()}


def verify_game_sockets(rows, listener, peers):
    entries = set(rows)
    listeners = {(pid, address) for pid, address in rows if "->" not in address}
    if listeners != {(listener, PORT)}:
        raise RuntimeError("The harness loopback listener changed during the experiment")
    return all((listener, f"{PORT}->{peer}") in entries and (pid, f"{peer}->{PORT}") in entries
               for peer, pid in peers.items())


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


def check_start(trace, client_id, target_id, yaw, after_ms, *, target_feet, pick):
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
    target = next((player for player in aim["players"] if player["id"] == target_id), None)
    if target is None:
        return False
    lo, hi = target["box"]
    feet = ((lo[0] + hi[0]) / 2, lo[1], (lo[2] + hi[2]) / 2)
    return (max(abs(a - b) for a, b in zip(feet, target_feet)) < .001 and cached.get("kind") == pick
            and (pick != "ENTITY" or cached.get("id") == target_id))


def check_server(trace, ids, yaw, after_ms, target=TARGET):
    end = next((r for r in reversed(recent_rows(trace)) if r["type"] == "tick_end"), None)
    if end is None or end["ms"] < after_ms:
        return False
    players = by_id(end)
    if players.keys() != set(ids.values()):
        return False
    for profile, pos, angle in (("oneclient", ATTACKER, yaw), ("lunar", target, 180)):
        player = players[ids[profile]]
        if (max(abs(a-b) for a, b in zip(player["pos"], pos)) > .001
                or abs((player["yaw"] - angle + 180) % 360 - 180) > .01
                or player["pitch"] != 0 or player["health"] != 20 or player["resistance"] != 0
                or not player["ground"] or player["item"] != 0 or player["armor"] != 0
                or player["sprinting"] or player["blocking"]):
            return False
    return True


def restore_players(command, names, yaw, target=TARGET):
    for profile, pos, angle in (("oneclient", ATTACKER, yaw), ("lunar", target, 180)):
        name = names[profile]
        x, y, z = pos
        command(f"tp {name} {x} {y} {z} {angle} 0")
        command(f"effect {name} 6 1 4 true")


def jump_probe(pid, delay, command):
    """Pair a native Space press with a real projectile impulse in an isolated lab world."""
    args = (str(HELPER), "jump-probe", str(pid), str(delay))
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as helper:
        try:
            if not select.select([helper.stdout], [], [], 8)[0] or helper.stdout.readline().strip() != "ready":
                raise RuntimeError("No native jump readiness acknowledgement")
            arrow_at = time.time_ns()
            command("summon Arrow -444.35 5.1 -619.5 {pickup:0b,life:1195s,Motion:[0.9d,0d,0d],damage:1d}")
            helper.communicate("\n", timeout=3)
            if helper.returncode:
                raise RuntimeError(f"Native jump helper exited {helper.returncode}")
            return arrow_at
        finally:
            if helper.poll() is None:
                helper.kill()


def collect(repeats, seed, *, setup_only=False, prepare_clients=None, experiments=("click-burst",), max_attempts=3,
            isolated_world=False, accounts=None):
    if {"jump-timing", "jump-window"}.intersection(experiments) and not isolated_world:
        raise ValueError("jump-timing requires a fresh isolated lab world")
    build_helper()
    if not setup_only and subprocess.call((str(HELPER), "probe")):
        raise RuntimeError("Open Terminal, grant it Accessibility permission, and rerun the input probe there.")
    if socket_owners():
        raise RuntimeError("Port 25565 is in use. Stop the previous runner with Ctrl+C, or use stop in the old server console.")
    for folder in PROFILE_DIRS.values():
        if not folder.is_dir():
            raise RuntimeError("The passive recorder must already be installed and used in both profiles")
    recording_root = ROOT / "recordings"
    recording_root.mkdir(exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix="click-burst.", dir=recording_root))
    print(f"Experiment directory: {output.relative_to(ROOT)}", flush=True)
    console_path = output / "server-console.log"
    paths, ids, names, profiles = {}, {}, {}, {}
    prepared, started = set(), set()
    game_peers = None
    trace = None
    with console_path.open("w") as log:
        server_args = ("bash", "server.sh", "--duel-trace", *(("--isolated-world",) if isolated_world else ()))
        server = subprocess.Popen(server_args, stdin=subprocess.PIPE,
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
            wait_for(lambda: verify_game_sockets(socket_owners(), listener, game_peers), 2,
                     "the two authenticated gameplay sockets")

        try:
            trace = wait_for(server_ready, 45, "loopback diagnostic server")
            listeners = [pid for pid, address in socket_owners() if address == PORT]
            if len(listeners) != 1:
                raise RuntimeError("Dedicated server did not bind to 127.0.0.1:25565")
            listener = listeners[0]
            if listener != server.pid and int(run("ps", "-p", str(listener), "-o", "ppid=")) != server.pid:
                raise RuntimeError("The listener is not owned by the harness server")
            command("gamerule naturalRegeneration false")
            if prepare_clients is not None:
                prepare_clients()
            print("Connecting the two open 1.8.9 clients to localhost…", flush=True)
            prejoin = {}
            setup_path = output / "setup.json"
            for profile in ("lunar", "oneclient"):
                if prepare_clients is None:
                    joined = lab_command(profile, "join")
                else:
                    state = lab_command(profile, "status")
                    if state["connected"] or (state.get("screen") or "").endswith("GuiConnecting"):
                        joined = state
                    else:
                        joined = lab_command(profile, "join")
                prejoin[profile] = {key: joined.get(key) for key in ("screen", "world_loaded", "player_loaded", "network_handler")}
                setup_path.write_text(json.dumps({"prejoin": prejoin}, indent=2) + "\n")
            for profile in ("lunar", "oneclient"):
                def local_status():
                    result = lab_command(profile, "status")
                    return result if result["connected"] else None

                state = wait_for(local_status, 30, f"{profile} to finish logging in to the lab world")
                if state["recording"]:
                    raise RuntimeError(f"{profile} already has a J recording running. Stop and save it before retrying.")
                name = state["name"]
                if not re.fullmatch(r"[a-zA-Z0-9_]{1,16}", name) or name.casefold() in (n.casefold() for n in names.values()):
                    raise RuntimeError("Lab clients must report distinct, valid names")
                names[profile], ids[profile] = name, state["id"]
            if accounts and tuple(names[p].casefold() for p in ("lunar", "oneclient")) != tuple(n.casefold() for n in accounts):
                raise RuntimeError("The connected accounts do not match the requested Lunar and OneClient assignments")
            ports = wait_for(lambda: logged_in_peers(console_path.read_text(), names, dict.fromkeys(names)), 4,
                             "both authenticated loopback player endpoints")
            profiles = identify_clients(client_sockets(socket_owners(), listener, set(ports)))
            game_peers = logged_in_peers(console_path.read_text(), names, profiles)
            verified_clients()
            spawn_ready_at = time.monotonic() + 4
            for profile, name in names.items():
                command(f"gamemode 0 {name}")
                wait_for(lambda: lab_command(profile, "status").get("survival"), 5, f"{profile} Survival mode")
                prepared.add(profile)
                require_setup(profile, lab_command(profile, "prepare"))
            released = lab_command("lunar", "release")
            if released["focused"] or released["screen"]:
                raise RuntimeError("Lunar did not release gameplay input without opening a menu")
            verified_clients()
            one_setup = focus_attacker(profiles["oneclient"])
            lunar_setup = lab_command("lunar", "status")
            require_setup("oneclient", one_setup, focus=True)
            require_setup("lunar", lunar_setup)
            if lunar_setup["active"] or lunar_setup["focused"]:
                raise RuntimeError("Lunar retained input focus after OneClient activation")
            restore_players(command, names, 0)
            after_ms = time.time_ns() // 1_000_000 - 500
            wait_for(lambda: check_server(trace, ids, 0, after_ms), 4, "settled authoritative setup")
            keys = ("id", "screen", "active", "focused", "pause", "perspective", "recording", "survival",
                    "empty_hand", "armor_empty", "sprinting")
            evidence = {profile: {key: state[key] for key in keys}
                        for profile, state in (("lunar", lunar_setup), ("oneclient", one_setup))}
            setup_path.write_text(json.dumps({"prejoin": prejoin, "gameplay": evidence}, indent=2) + "\n")
            if setup_only:
                print("Verified both client setups and OneClient gameplay focus. No clicks posted.")
                return output
            for profile in ("lunar", "oneclient"):
                verified_clients()
                before = set(PROFILE_DIRS[profile].glob("*.jsonl"))
                lab_command(profile, "start")
                started.add(profile)
                paths[profile], recorded_id = wait_for(lambda: recording_path(profile, before), 6,
                                                        f"a new active {profile} recorder file")
                if recorded_id != ids[profile]:
                    raise RuntimeError(f"{profile} recorder player changed during setup")
            time.sleep(max(0, spawn_ready_at - time.monotonic()))
            schedule = tuple(plan(experiments, repeats, seed))
            rng = random.Random(seed)
            with (output / "stimulus.jsonl").open("x", buffering=1) as manifest:
                print(json.dumps({"seed": seed, "repeats": repeats, "experiments": experiments,
                                  "attacker": ids["oneclient"], "target": ids["lunar"]}),
                      file=manifest)
                def perform_trial(index, case, attempt, trial):
                    verified_clients()
                    try:
                        focus_attacker(profiles["oneclient"], pointer=True)
                        restore_players(command, names, trial.yaw, trial.target)
                        time.sleep(1.5)
                        after_ms = time.time_ns() // 1_000_000 - 500
                        wait_for(lambda: check_server(trace, ids, trial.yaw, after_ms, trial.target), 3,
                                 "settled authoritative setup")
                        wait_for(lambda: check_start(paths["oneclient"], ids["oneclient"], ids["lunar"], trial.yaw,
                                                     after_ms, target_feet=trial.target, pick=trial.pick),
                                 3, "focused OneClient at the intended cached pick")
                    except (RuntimeError, subprocess.SubprocessError) as error:
                        print(json.dumps(dict(trial=index, case=case, attempt=attempt, experiment=trial.experiment,
                                              setup_error=str(error))), file=manifest)
                        print(f"Case {case}/{len(schedule)} attempt {attempt}: {error}", flush=True)
                        return False
                    verified_clients()
                    phase_ms = rng.randrange(50)
                    time.sleep(phase_ms / 1000)
                    before_ms = time.time_ns() // 1_000_000
                    route = "keyboard" if trial.action in ("walk", "jump-probe") else ("hid", "session")[(attempt - 1) % 2]
                    print(json.dumps(dict(trial=index, case=case, attempt=attempt, experiment=trial.experiment, action=trial.action,
                                          yaw=trial.yaw, gap_ms=trial.ms, pick=trial.pick, target_feet=trial.target,
                                          route=route, phase_ms=phase_ms, start_ms=before_ms)),
                          file=manifest)
                    args = (str(trial.ms),) if route == "keyboard" else (str(trial.ms), route)
                    details = {}
                    try:
                        if trial.action == "jump-probe":
                            details["arrow_command_ns"] = jump_probe(profiles["oneclient"], trial.ms, command)
                            posted = ""
                        else:
                            posted = run(str(HELPER), trial.action, str(profiles["oneclient"]), *args)
                            if trial.action in ("cadence", "cadence-unlimited"):
                                details.update(json.loads(posted))
                    except (RuntimeError, subprocess.SubprocessError) as error:
                        print(json.dumps(dict(trial=index, native_error=str(error),
                                              end_ms=time.time_ns() // 1_000_000)), file=manifest)
                        print(f"Case {case}/{len(schedule)} attempt {attempt}: {error}", flush=True)
                        return False
                    actual_gap = (float(posted) if trial.action == "pair" else
                                  [float(x) for x in posted.split()] if trial.action == "triple" else None)
                    time.sleep(.5)
                    lab_command("oneclient", "flush")
                    rows = [row for row in recent_rows(paths["oneclient"], 1_000_000) if row["ms"] >= before_ms]
                    if trial.action == "walk":
                        captured = any(row["type"] == "tick" and row["keys"]["w"] for row in rows)
                    elif trial.action == "jump-probe":
                        edges = [row["down"] for row in rows if row["type"] == "input" and row.get("binding") == "jump"]
                        captured = (edges == ([True, False] if trial.ms >= 0 else [])
                                    and any(r["type"] == "velocity" and r["id"] == ids["oneclient"] for r in rows))
                    else:
                        edges = [row["down"] for row in rows if row["type"] == "input" and row.get("binding") == "attack"]
                        count = {"quiet": 0, "tap": 1, "pair": 2, "triple": 3, "cadence": 36, "cadence-unlimited": 36}[trial.action]
                        captured = edges == [True, False] * count
                    print(json.dumps(dict(trial=index, posted_gap_ms=actual_gap, captured=captured,
                                          end_ms=time.time_ns() // 1_000_000, **details)),
                          file=manifest)
                    print(f"Case {case}/{len(schedule)} {trial.experiment}, {trial.pick}, {trial.ms} ms, "
                          f"attempt {attempt}{'' if captured else ' — no input acknowledgement'}", flush=True)
                    return captured

                index = 0
                for case, trial in enumerate(schedule, 1):
                    for attempt in range(1, max_attempts + 1):
                        index += 1
                        if perform_trial(index, case, attempt, trial):
                            break
        finally:
            for profile in ("oneclient", "lunar"):
                if profile not in started and profile not in prepared:
                    continue
                try:
                    if lab_command(profile, "status").get("connected"):
                        if profile in started:
                            lab_command(profile, "stop")
                        if profile in prepared:
                            lab_command(profile, "restore")
                except (RuntimeError, OSError, subprocess.SubprocessError) as error:
                    print(f"Recorder cleanup for {profile}: {error}")
            if server.poll() is None:
                command("stop")
                server.wait(timeout=20)
            for profile, path in paths.items():
                try:
                    wait_for(lambda: (fresh_ends(path) or {}).get("type") == "end", 3,
                             f"closed {profile} recording")
                except RuntimeError as error:
                    print(error)
                shutil.copyfile(path, output / TRACE_NAMES[profile])
            if trace is not None and trace.exists():
                shutil.copyfile(trace, output / "server.jsonl")
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    commands.add_parser("probe", help="compile the Quartz helper and check posting permission")
    deploy_args = commands.add_parser("deploy", help="build and deploy the localhost lab JAR to both Mac profiles")
    deploy_args.add_argument("--launch", action="store_true", help="start the verified OneClient profile and open Lunar")
    collect_args = commands.add_parser("run", help="run a fresh click-burst session on localhost")
    collect_args.add_argument("--repeats", default=3, type=int)
    collect_args.add_argument("--seed", default=19, type=int)
    collect_args.add_argument("--setup-only", action="store_true", help="verify both clients and stop before recording or clicking")
    args = parser.parse_args()
    try:
        if args.mode == "probe":
            build_helper()
            raise SystemExit(subprocess.call((str(HELPER), "probe")))
        if args.mode == "deploy":
            deploy(args.launch)
            return
        if not 1 <= args.repeats <= 10:
            parser.error("Choose 1–10 repetitions")
        output = collect(args.repeats, args.seed, setup_only=args.setup_only)
        if not args.setup_only:
            automated(output)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{error}\n")
    if not args.setup_only:
        print(f"Repeat analysis with python3 -B -m diagnostics.analyze_click_burst {output.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
