"""Deploy the localhost bot and passive human recorder for a manual Fixed rule duel."""

import argparse
import re
import shlex
from pathlib import Path
import subprocess
from diagnostics.deploy_lab import OUT, ROOT, call, deploy
from diagnostics.click_burst import socket_owners, wait_for


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    startup = parser.add_mutually_exclusive_group()
    startup.add_argument("--launch", action="store_true", help="open test clients and a diagnostic server console")
    startup.add_argument("--server-only", action="store_true",
                         help="install both JARs and start the managed server without opening either client")
    parser.add_argument("--isolated-world",action="store_true",help="use a fresh local world for managed terrain tests")
    parser.add_argument("--rounds", nargs=2, metavar=("HUMAN", "BOT"),
                        help="enable in-game round management for two Minecraft account names")
    parser.add_argument("--trained", action="store_true", help="bundle the local v3 and v4 checkpoints on OneClient")
    parser.add_argument("--sustained", nargs=2, type=Path, metavar=("V2A", "V2B"),
                        help="bundle two local sustained V2 checkpoints")
    parser.add_argument("--overnight", nargs=4, type=Path, metavar=("A223","B223","A","B"),
                        help="bundle A223, B223 and the selected two overnight checkpoints")
    parser.add_argument("--terrain-models",nargs=4,type=Path,metavar=("A_MID","A_FINAL","B_MID","B_FINAL"),
                        help="bundle four terrain-aware checkpoints for managed localhost rounds")
    args = parser.parse_args()
    overnight = None if args.overnight is None else dict(zip(
        ("a223","b223","overnight-a","overnight-b"),args.overnight,strict=True))
    if args.terrain_models:
        overnight = dict(overnight or {}, **dict(zip(
            ("terrain-a-mid","terrain-a-final","terrain-b-mid","terrain-b-final"),
             args.terrain_models,strict=True)))
    start_server = args.launch or args.server_only
    if args.rounds and (not start_server or any(not re.fullmatch(r"[A-Za-z0-9_]{1,16}", name) for name in args.rounds)
                        or args.rounds[0].casefold() == args.rounds[1].casefold()):
        parser.error("--rounds requires --launch or --server-only and two distinct Minecraft account names")
    if (args.server_only or ((args.trained or args.sustained or overnight) and start_server)) and not args.rounds:
        parser.error("managed server or learned policy launch requires --rounds")
    if args.isolated_world and not args.rounds:
        parser.error("--isolated-world requires --rounds")
    try:
        if start_server:
            properties = (ROOT / "server/server.properties").read_text().splitlines()
            if "server-ip=127.0.0.1" not in properties or "server-port=25565" not in properties:
                raise RuntimeError("Configure the existing server for 127.0.0.1:25565 before launching")
            if socket_owners():
                raise RuntimeError("Port 25565 is occupied. Stop the previous server before starting this duel.")
        deploy(args.launch, fixed_duel=True, trained=args.trained, sustained=args.sustained, overnight=overnight)
        if start_server:
            launcher = OUT / "fixed-duel-server.command"
            flags = ["--fixed-rounds", *args.rounds] if args.rounds else ["--duel-trace"]
            if args.isolated_world:
                flags.append("--isolated-world")
            launcher.write_text(f"#!/bin/bash\ncd {shlex.quote(str(ROOT))} || exit 1\n"
                                f"exec bash server.sh {shlex.join(flags)}\n")
            launcher.chmod(0o700)
            call("open", "-g", "-a", "Terminal", str(launcher))
            rows = wait_for(socket_owners, 30, "the manual duel server to listen on port 25565")
            if [address for _, address in rows if "->" not in address] != ["127.0.0.1:25565"]:
                raise RuntimeError("The manual duel server did not bind exclusively to 127.0.0.1:25565")
            print("Server is listening. Join 127.0.0.1:25565 on both 1.8.9 clients.", flush=True)
    except (KeyError, OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
