"""Build six frozen models into a private-duel JAR and optionally install on OneClient."""
import argparse
import fcntl
import json
from pathlib import Path
import re
import subprocess
import tempfile
from zipfile import ZipFile

from diagnostics.deploy_lab import (
    COMP_MC_NAME, OUT, ROOT, call, detect_oneclient, digest, install_oneclient, jar_kind, oneclient_cli,
)
from diagnostics.sustained_policy import export

MODELS = {
    "V2A": "../SwordBot-rollout-mp/out/sustained-v2-20261229-152403/v2-164113-039002826.pt",
    "V2B": "../SwordBot-rollout-mp/out/sustained-v2-20261229-152403/v2-168307-039999733.pt",
    "A223": "../SwordBot-native-tracker/out/resident-league-review-models/A223.pt",
    "B223": "../SwordBot-native-tracker/out/resident-league-review-models/B223.pt",
    "A-q2": "out/overnight-independent-confirm/A-q2.pt",
    "B-final": "out/overnight-independent-confirm/B-final.pt",
}
MARKER = "assets/swordbot/compmc-private-duel"


def prepare():
    entries = {}
    checksums = {}
    for label, filename in MODELS.items():
        path = ROOT / filename
        entries[f"assets/swordbot/policies/{label}.bin"] = export(path)
        checksums[label] = digest(path)
    artifact = OUT / COMP_MC_NAME
    with tempfile.TemporaryDirectory(dir=OUT) as staging:
        base = Path(staging) / "base.jar"
        subprocess.run(("bash", "build.sh", "--bot-only", str(base)), cwd=ROOT, check=True, timeout=240)
        staged = Path(staging) / COMP_MC_NAME
        with ZipFile(base) as source, ZipFile(staged, "w") as target:
            for entry in source.infolist():
                if entry.filename == MARKER or entry.filename in entries:
                    raise RuntimeError("Private duel resources unexpectedly present in the standard build")
                target.writestr(entry, source.read(entry))
            for filename, model in entries.items():
                target.writestr(filename, model)
            target.writestr(MARKER, "configurable private-duel target\n")
        with ZipFile(staged) as jar:
            if jar.testzip() is not None or jar_kind(staged) != "private-duel":
                raise RuntimeError("Invalid private duel artifact")
        staged.replace(artifact)
    print(json.dumps({"jar":str(artifact), "sha256":digest(artifact), "checkpoints":checksums}, indent=2))
    return artifact


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true", help="back up the existing OneClient mod and install the private duel JAR")
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    with (OUT / "recorder-lab-deploy.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.install:
            if any(re.search(r"/Polyfrost/OneClient/.+/bin/java$", path)
                   for path in call("ps", "-ax", "-o", "comm=").splitlines()):
                raise RuntimeError("Close the running OneClient game before installation")
            cli = oneclient_cli()
            mods = detect_oneclient(cli, Path.home())
        artifact = prepare()
        if args.install:
            install_oneclient(cli, mods, artifact, OUT / "recorder-lab-backups" / "oneclient")


if __name__ == "__main__":
    main()
