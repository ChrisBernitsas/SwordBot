"""Build selected frozen models into a private-duel JAR and optionally install on OneClient."""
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

# Insertion order determines the menu categories and entries. Model identifiers
# are stable across builds so the user's saved selection survives reordering.
MODELS = {
    "V2A": ("Original V2", "../SwordBot-rollout-mp/out/sustained-v2-20261229-152403/v2-164113-039002826.pt", "V2A / original 39M"),
    "V2B": ("Original V2", "../SwordBot-rollout-mp/out/sustained-v2-20261229-152403/v2-168307-039999733.pt", "V2B / original 40M"),
    "A162": ("Resident flat-ground", "../SwordBot-native-tracker/out/sustained-v2-native-overnight-20261230-b/v2-164113-162261606.pt", "A162 / native continuation 162M"),
    "B162": ("Resident flat-ground", "../SwordBot-native-tracker/out/sustained-v2-native-overnight-20261230-b/v2-168307-162254994.pt", "B162 / native continuation 162M"),
    "A223": ("Resident flat-ground", "../SwordBot-native-tracker/out/resident-league-review-models/A223.pt", "A223 / resident league 223M"),
    "B223": ("Resident flat-ground", "../SwordBot-native-tracker/out/resident-league-review-models/B223.pt", "B223 / resident league 223M"),
    "A-q2": ("Experimental knockback overnight", "out/overnight-independent-confirm/A-q2.pt", "A-q2 / overnight midpoint (636M ticks)"),
    "B-final": ("Experimental knockback overnight", "out/overnight-independent-confirm/B-final.pt", "B-final / overnight endpoint (1,052M ticks)"),
    "A-terrain": ("Terrain overnight", "out/terrain-overnight-independent-v2/A-final.pt", "A / terrain overnight 9683"),
    "B-terrain": ("Terrain overnight", "out/terrain-overnight-independent-v2/B-best.pt", "B / terrain overnight 5062"),
    "A-edge245": ("Contested edge, original CPS", "out/terrain-edge-p1-review/A-contested-end.pt", "A / contested edge it. 245"),
    "B-edge245": ("Contested edge, original CPS", "out/terrain-edge-p1-review/B-contested-end.pt", "B / contested edge it. 245"),
    "A-low245": ("Lower-CPS terrain", "out/terrain-cps-p1-review/A-wide-end.pt", "A / lower CPS it. 245"),
    "B-low245": ("Lower-CPS terrain", "out/terrain-cps-p1-review/B-wide-end.pt", "B / lower CPS it. 245"),
    "A-cont611": ("30M lower-CPS continuation", "out/terrain-cps-continuation-30m/development/A-next-end.pt", "A / platform and bridge it. 611"),
    "B-cont611": ("30M lower-CPS continuation", "out/terrain-cps-continuation-30m/development/B-next-end.pt", "B / ledge exposure it. 611"),
}
CATALOG = "assets/swordbot/compmc-models.tsv"
MANIFEST = "assets/swordbot/checkpoint-hashes.properties"
MARKER = "assets/swordbot/compmc-private-duel"


def prepare(model_root=ROOT, extra=()):
    import torch

    entries = {}
    checksums = {}
    rows = []
    catalog = {label: (category, model_root / filename, description)
               for label, (category, filename, description) in MODELS.items()}
    for label, filename, description in extra:
        if (not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", label) or label in catalog
                or not description.strip() or any(c in description for c in "\r\n\t")):
            raise ValueError(f"Invalid or duplicate extra policy label {label}")
        catalog[label] = ("Multiscale terrain", Path(filename).resolve(), description)
    for label, (category, path, description) in catalog.items():
        entries[f"assets/swordbot/policies/{label}.bin"] = export(path)
        checksums[label] = digest(path)
        if category in ("Terrain overnight", "Contested edge, original CPS",
                        "Lower-CPS terrain", "30M lower-CPS continuation", "Multiscale terrain"):
            ticks = torch.load(path, map_location="cpu", weights_only=True)["ticks"]
            description += f" ({ticks / 1e6:,.0f}M ticks)"
        rows.append("\t".join((label, category, description)))
    entries[CATALOG] = ("\n".join(rows) + "\n").encode()
    entries[MANIFEST] = "".join(f"{name}={sha}\n" for name, sha in checksums.items()).encode()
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
    parser.add_argument("--model-root", type=Path, default=ROOT, help="worktree containing the existing catalog exports")
    parser.add_argument("--extra-model", action="append", nargs=3, metavar=("LABEL", "CHECKPOINT", "DESCRIPTION"),
                        default=[], help="add a local frozen actor to the multiscale catalog")
    parser.add_argument("--install-built", action="store_true", help="install the existing recorder-enabled private-duel JAR")
    args = parser.parse_args()
    if args.install and args.install_built:
        parser.error("choose --install or --install-built")
    OUT.mkdir(exist_ok=True)
    with (OUT / "recorder-lab-deploy.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.install or args.install_built:
            if any(re.search(r"/Polyfrost/OneClient/.+/bin/java$", path)
                   for path in call("ps", "-ax", "-o", "comm=").splitlines()):
                raise RuntimeError("Close the running OneClient game before installation")
            cli = oneclient_cli()
            mods = detect_oneclient(cli, Path.home())
        artifact = OUT / COMP_MC_NAME if args.install_built else prepare(args.model_root.resolve(), args.extra_model)
        if args.install_built:
            with ZipFile(artifact) as jar:
                if jar.testzip() is not None or MANIFEST not in jar.namelist() or jar_kind(artifact) != "private-duel":
                    raise RuntimeError("Expected the built recorder-enabled private-duel JAR")
        if args.install or args.install_built:
            install_oneclient(cli, mods, artifact, OUT / "recorder-lab-backups" / "oneclient")


if __name__ == "__main__":
    main()
