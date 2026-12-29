"""Launch, reuse and drive the two localhost test clients."""

import argparse
import fcntl
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import time

from diagnostics import click_burst
from diagnostics.analyze_click_burst import automated
from diagnostics.click_burst import HELPER, build_helper, collect, lab_command, run, socket_owners, wait_for
from diagnostics.deploy_lab import LAB_NAME, ONE_CLUSTER, active_swordbot, deploy, detect_profiles, digest, latest_build, oneclient_cli
from diagnostics.experiments import EXPERIMENTS


LUNAR_LINK = "lunarclient://play?serverAddress=127.0.0.1&serverPort=25565"


def run_in_terminal():
    directory = Path(tempfile.mkdtemp(prefix="integration-terminal.", dir=HELPER.parent))
    launcher = directory / "run.command"
    log, result = directory / "run.log", directory / "exit"
    invocation = shlex.join([sys.executable, "-B", "-m", "diagnostics.integration", *sys.argv[1:], "--terminal-child"])
    launcher.write_text(f"#!/bin/bash\ncd {shlex.quote(str(click_burst.ROOT))} || exit 1\n"
                        f"{invocation} >{shlex.quote(str(log))} 2>&1\n"
                        f"printf '%s\\n' \"$?\" >{shlex.quote(str(result))}\n")
    launcher.chmod(0o700)
    run("open", "-g", "-a", "Terminal", str(launcher))
    print(f"Started a native Terminal session. Log: {log}", flush=True)
    wait_for(result.is_file, 900, "the Terminal integration run to finish")
    print(log.read_text(), end="", flush=True)
    return int(result.read_text().strip())


def active_clients():
    clients = {}
    for line in run("ps", "-ax", "-o", "pid=,comm=").splitlines():
        pid, _, executable = line.strip().partition(" ")
        match = re.search(r"/(\.lunarclient|polyfrost/oneclient)/.+/bin/java$", executable.lower())
        if match:
            profile = "lunar" if match[1] == ".lunarclient" else "oneclient"
            if profile in clients:
                raise RuntimeError(f"More than one {profile} game is running. Close the extra game before using the lab.")
            clients[profile] = int(pid)
    return clients


def status(profile):
    try:
        return lab_command(profile, "status")
    except RuntimeError as error:
        if str(error).startswith("Timed out waiting for"):
            return None
        raise


def stop_clients(clients, cli):
    for profile, pid in clients.items():
        state = status(profile)
        if state and not state["connected"] and any(state.get(k) for k in ("world_loaded", "player_loaded", "network_handler")):
            raise RuntimeError(f"{profile} is playing outside the lab. Leave that session before updating the lab.")
        if state and state.get("world_loaded") is not None:
            lab_command(profile, "quit")
        elif profile == "oneclient":
            run(str(cli), "cluster", ONE_CLUSTER, "stop")
        else:
            run(str(HELPER), "quit", str(pid))
    wait_for(lambda: not active_clients(), 20, "both test games to quit cleanly")


def provision(restart):
    if socket_owners():
        raise RuntimeError("Port 25565 is occupied. The harness can reuse clients but does not take over an existing server console.")
    build_helper()
    cli = oneclient_cli()
    mods = detect_profiles(cli, Path.home())
    artifact = latest_build()
    matching = all(active_swordbot(folder) == [folder / LAB_NAME] and digest(folder / LAB_NAME) == digest(artifact)
                   for folder in mods.values())
    clients = active_clients()
    if clients and (restart or not matching):
        stop_clients(clients, cli)
        clients = {}
    if not matching:
        try:
            deploy(False)
        except subprocess.CalledProcessError as error:
            if str(cli) not in error.cmd:
                raise
            # The vendor CLI can briefly hold the package database while a game exits.
            time.sleep(2)
            deploy(False)

    def ready_to_join():
        if "lunar" not in clients:
            run("open", LUNAR_LINK)
        if "oneclient" not in clients:
            subprocess.run((str(cli), "cluster", ONE_CLUSTER, "launch", "--detach"), check=True, timeout=120)

        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            current = active_clients()
            if current.keys() == {"lunar", "oneclient"} and all(status(profile) for profile in current):
                return
            time.sleep(1)
        absent = {"lunar", "oneclient"} - active_clients().keys()
        raise RuntimeError(f"Test games did not expose both lab bridges. Missing processes: {sorted(absent)}. "
                           "Check Lunar's 1.8.9 Forge launcher profile and any login or launch prompt.")

    return ready_to_join


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--setup-only", action="store_true")
    parser.add_argument("--accounts", nargs=2, metavar=("LUNAR", "ONECLIENT"))
    parser.add_argument("--isolated-world", action="store_true", help="use a new flat test world and player inventories")
    parser.add_argument("--restart", action="store_true", help="reload both test clients even if deployed bytes match")
    parser.add_argument("--repeats", default=3, type=int)
    parser.add_argument("--max-attempts", default=4, type=int)
    parser.add_argument("--seed", default=19, type=int)
    parser.add_argument("--terminal-child", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--experiment", action="append", choices=EXPERIMENTS,
                        help="repeat to run several plans with the same connected clients")
    args = parser.parse_args()
    if not 1 <= args.repeats <= 10 or not 1 <= args.max_attempts <= 4:
        parser.error("Choose 1–10 repetitions and 1–4 attempts for each case")
    if args.experiment and len(set(args.experiment)) != len(args.experiment):
        parser.error("Select each experiment at most once")
    try:
        build_helper()
        posting_denied = subprocess.call((str(HELPER), "probe"), stdout=subprocess.DEVNULL)
        if posting_denied:
            if not args.terminal_child:
                raise SystemExit(run_in_terminal())
            if not args.setup_only:
                raise RuntimeError("Grant Terminal Accessibility permission before collecting native inputs")
        with (HELPER.parent / "integration.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            prepare = provision(args.restart)
            output = collect(args.repeats, args.seed, setup_only=args.setup_only, prepare_clients=prepare,
                             experiments=tuple(args.experiment or ("click-burst",)), max_attempts=args.max_attempts,
                             isolated_world=args.isolated_world, accounts=args.accounts)
            if not args.setup_only:
                automated(output)
    except (KeyError, OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
