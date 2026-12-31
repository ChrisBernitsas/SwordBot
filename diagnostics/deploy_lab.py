"""Deploy the localhost lab artifact to the established macOS test profiles."""

import fcntl
import hashlib
import json
from pathlib import Path
import platform
import plistlib
import re
import shutil
import subprocess
import tempfile
from zipfile import BadZipFile, ZipFile


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "out"
LAB_NAME = "recorder-lab.jar"
BOT_NAME = "bot-and-recorder.jar"
RECORDER_NAME = "recorder-only.jar"
COMP_MC_NAME = "swordbot-compmc-private.jar"
ARTIFACT_KINDS = {LAB_NAME: "lab", BOT_NAME: "bot", RECORDER_NAME: "recorder", COMP_MC_NAME: "private-duel"}
ONE_APP = Path("/Applications/OneClient.app")
LUNAR_APP = Path("/Applications/Lunar Client.app")
ONE_CLUSTER = "1.8.9 Fabric"


def call(*args):
    completed = subprocess.run(args, cwd=ROOT, check=True, capture_output=True, text=True, timeout=120)
    return completed.stdout.strip()


def digest(path, algorithm="sha256"):
    with path.open("rb") as data:
        return hashlib.file_digest(data, algorithm).hexdigest()


def atomic_copy(source, destination):
    with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".swordbot-", delete=False) as stream:
        staged = Path(stream.name)
    try:
        shutil.copyfile(source, staged)
        staged.chmod(0o644)
        staged.replace(destination)
    finally:
        staged.unlink(missing_ok=True)


def jar_kind(path):
    try:
        with ZipFile(path) as jar:
            for cls, marker, kind in (("LocalLab", b"swordbotlocallab", "lab"),
                                      ("SwordBot", b"swordbot", "bot"),
                                      ("Recorder", b"combatrecorder", "recorder")):
                resource = f"com/example/{cls}.class"
                if resource in jar.namelist() and marker in jar.read(resource):
                    if kind == "bot" and "assets/swordbot/compmc-private-duel" in jar.namelist():
                        return "private-duel"
                    return kind
    except BadZipFile:
        pass
    return None


def active_swordbot(mods):
    active = []
    for path in sorted(mods.glob("*.jar")):
        if path.is_file() and jar_kind(path):
            active.append(path)
        elif path.name in ARTIFACT_KINDS:
            raise RuntimeError(f"Cannot replace an unrecognized SwordBot JAR at {path}")
    return active


def verify(mods, expected, name=LAB_NAME):
    installed = mods / name
    if active_swordbot(mods) != [installed] or digest(installed) != expected or jar_kind(installed) != ARTIFACT_KINDS[name]:
        raise RuntimeError(f"Expected exactly one active SwordBot JAR matching {name} in {mods}")
    print(f"Verified {installed}", flush=True)


def oneclient_cli():
    with (ONE_APP / "Contents/Info.plist").open("rb") as file:
        version = plistlib.load(file)["CFBundleShortVersionString"]
    arch = {"arm64": "aarch64", "x86_64": "x86_64"}.get(platform.machine())
    if not arch or not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise RuntimeError("Unsupported macOS arch or OneClient launcher version")
    name = f"oneclient-cli-darwin-{arch}"
    executable = OUT / f"{name}-{version}"
    checksum = OUT / f"{executable.name}.sha256"
    if executable.is_file() and checksum.is_file() and digest(executable) == checksum.read_text().strip():
        return executable
    base = "https://github.com/Polyfrost/OneLauncher/releases/download"
    tag = f"oneclient-{version}"
    api = f"https://api.github.com/repos/Polyfrost/OneLauncher/releases/tags/{tag}"
    release = json.loads(call("curl", "-fsSL", "--max-time", "30", api))
    asset = next((item for item in release["assets"] if item["name"] == name), {})
    expected = (asset.get("digest") or "").removeprefix("sha256:")
    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise RuntimeError(f"OneClient {version} has no published checksum for {name}")
    with tempfile.TemporaryDirectory(dir=OUT) as temporary:
        download = Path(temporary) / name
        call("curl", "-fsSL", "--max-time", "90", f"{base}/{tag}/{name}", "-o", str(download))
        if digest(download) != expected:
            raise RuntimeError("OneClient CLI download differs from the official release checksum")
        download.chmod(0o755)
        download.replace(executable)
        checksum.write_text(expected + "\n")
    return executable


def detect_oneclient(cli, home):
    cluster = Path(call(str(cli), "cluster", ONE_CLUSTER, "path", "cluster")).resolve(strict=True)
    instance = json.loads((cluster / ".instance.json").read_text())
    if instance.get("mc_version") != "1.8.9" or instance.get("mc_loader") not in ("Fabric", "Ornithe"):
        raise RuntimeError("OneClient's selected profile is not the 1.8.9 Fabric/Ornithe test profile")
    one_root = (home / "Library/Application Support/Polyfrost/OneClient/clusters").resolve(strict=True)
    mods = (cluster / "mods").resolve(strict=True)
    if not cluster.is_relative_to(one_root) or mods.parent != cluster or not mods.is_dir():
        raise RuntimeError("OneClient mods directory is outside the expected 1.8.9 profile")
    return mods


def detect_profiles(cli, home):
    oneclient = detect_oneclient(cli, home)
    lunar_root = (home / ".lunarclient/profiles/1.8").resolve(strict=True)
    lunar = (lunar_root / "mods/forge-1.8.9").resolve(strict=True)
    if not lunar.is_relative_to(lunar_root) or not lunar.is_dir():
        raise RuntimeError("Lunar mods directory is outside the expected 1.8.9 profile")
    return {"oneclient": oneclient, "lunar": lunar}


def latest_build():
    artifact = OUT / LAB_NAME
    stamp = OUT / "recorder-lab-build.json"

    def inputs():
        sources = ("build.sh", "src/Recorder.java", "src/RecordingEvents.java", "src/RoundClient.java", "src/CompMcScope.java",
                   "diagnostics/LocalLab.java",
                   "template/build.gradle.kts", "template/gradle.properties", "template/settings.gradle.kts")
        return {name: digest(ROOT / name) for name in sources if (ROOT / name).is_file()}

    prior = json.loads(stamp.read_text()) if stamp.is_file() else {}
    if not artifact.is_file() or prior != {"inputs": inputs(), "jar": digest(artifact)}:
        subprocess.run(("bash", "build.sh", "--lab"), cwd=ROOT, check=True, timeout=240)
        stamp.write_text(json.dumps({"inputs": inputs(), "jar": digest(artifact)}) + "\n")
    if jar_kind(artifact) != "lab":
        raise RuntimeError("Latest build is not a localhost lab JAR")
    return artifact


def backup(path, directory):
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / f"{path.stem}-{digest(path)[:16]}.jar"
    if not destination.exists():
        atomic_copy(path, destination)
    if digest(destination) != digest(path):
        raise RuntimeError(f"Backup did not match {path}")


def install_lunar(mods, artifact, backups):
    installed = mods / artifact.name
    previous = active_swordbot(mods)
    changed = [path for path in previous if path != installed or digest(path) != digest(artifact)]
    for path in changed:
        backup(path, backups)
    if not installed.is_file() or installed in changed:
        atomic_copy(artifact, installed)
    for path in changed:
        if path != installed:
            path.unlink()


def install_oneclient(cli, mods, artifact, backups):
    def package(*args):
        return call(str(cli), "cluster", ONE_CLUSTER, "package", *args)

    expected = digest(artifact, "sha1")  # OneClient package identity.
    installed = mods / artifact.name
    known = {entry["hash"]: entry for entry in json.loads(package("list", "--kind", "mod", "--json"))["packages"]}
    manifest_path = mods.parent / ".oneclient-mods.json"
    manifest = json.loads(manifest_path.read_text())
    if manifest.get("version") != 1 or not isinstance(manifest.get("entries"), list):
        raise RuntimeError("Unsupported OneClient mod deployment manifest")
    store = mods.parents[2] / "metadata/packages/mods/local/imported"

    def cached(identity, entry):
        filename = entry["file_name"]
        if not re.fullmatch(r"[0-9a-f]{40}", identity) or Path(filename).name != filename:
            raise RuntimeError("Unexpected OneClient package identity or filename")
        return store / identity[:16] / filename

    active = active_swordbot(mods)
    previous = [path for path in active if path != installed or digest(path, "sha1") != expected]
    obsolete = {}
    for identity, entry in known.items():
        if identity == expected or entry.get("provider") is not None or not entry["enabled"]:
            continue
        path = cached(identity, entry)
        if path.is_file() and jar_kind(path):
            obsolete[identity] = path
    backups.mkdir(parents=True, exist_ok=True)
    for path in (*previous, *obsolete.values()):
        backup(path, backups)
    original_links = [(path, path.resolve() if path.is_symlink() else None,
                       backups / f"{path.stem}-{digest(path)[:16]}.jar") for path in previous]
    entry = {"path": f"mods/{artifact.name}", "hash": expected}
    manifest_backup = backups / f"manifest-{digest(manifest_path)[:16]}.json"
    if previous or obsolete or entry not in manifest["entries"] or not installed.exists():
        atomic_copy(manifest_path, manifest_backup)
    disabled = []
    added = expected not in known or not known[expected]["enabled"]
    linked = False
    try:
        for identity in obsolete:
            package("disable", identity)
            disabled.append(identity)
        for path in previous:
            if path.is_file():
                path.unlink()
        if expected not in known:
            package("import", str(artifact))
        elif not known[expected]["enabled"]:
            package("enable", expected)
        # The CLI may defer filesystem materialization until the next game launch.
        expected_file = cached(expected, {"file_name": artifact.name})
        if not expected_file.is_file() or digest(expected_file) != digest(artifact):
            raise RuntimeError("OneClient did not import the expected SwordBot bytes into its package store")
        if not installed.is_file():
            installed.symlink_to(expected_file)
            linked = True
        latest = json.loads(manifest_path.read_text())
        old_paths = {f"mods/{path.name}" for path in previous} | {
            f"mods/{known[identity]['cluster_file_name']}" for identity in obsolete
        }
        if old_paths or entry not in latest["entries"]:
            latest["entries"] = [item for item in latest["entries"] if item["path"] not in old_paths | {entry["path"]}]
            latest["entries"].append(entry)
            with tempfile.TemporaryDirectory(dir=manifest_path.parent) as temporary:
                staged = Path(temporary) / manifest_path.name
                staged.write_text(json.dumps(latest, indent=2) + "\n")
                staged.replace(manifest_path)
        verify(mods, digest(artifact), artifact.name)
    except (OSError, RuntimeError, subprocess.SubprocessError):
        if linked:
            installed.unlink(missing_ok=True)
        if added:
            try:
                package("disable", expected)
            except subprocess.SubprocessError:
                pass
        for identity in disabled:
            package("enable", identity)
        for path, source, saved in original_links:
            if not path.exists():
                if source is None:
                    atomic_copy(saved, path)
                else:
                    path.symlink_to(source)
        if manifest_backup.is_file():
            atomic_copy(manifest_backup, manifest_path)
        raise


def deploy(launch, *, fixed_duel=False, trained=False, sustained=None, overnight=None):
    if platform.system() != "Darwin":
        raise RuntimeError("Deployment supports the macOS localhost test profiles")
    OUT.mkdir(exist_ok=True)
    with (OUT / "recorder-lab-deploy.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        running = call("ps", "-ax", "-o", "comm=").splitlines()
        if any(re.search(r"/(?:\.lunarclient|Polyfrost/OneClient)/.+/bin/java$", path) for path in running):
            raise RuntimeError("Close both running Minecraft games before deploying")
        cli = oneclient_cli()
        mods = detect_profiles(cli, Path.home())
        if fixed_duel:
            subprocess.run(("bash", "build.sh"), cwd=ROOT, check=True, timeout=240)
            bot, recorder = OUT / BOT_NAME, OUT / RECORDER_NAME
            if trained:
                from diagnostics.trained_policy import bundle
                bundle(bot)
            if sustained:
                from diagnostics.sustained_policy import bundle as bundle_sustained
                bundle_sustained(bot, sustained)
            if overnight:
                from diagnostics.sustained_policy import bundle_named
                bundle_named(bot, overnight)
        else:
            bot = recorder = latest_build()
        for artifact in (bot, recorder):
            if jar_kind(artifact) != ARTIFACT_KINDS[artifact.name]:
                raise RuntimeError(f"Artifact does not match its expected mod type: {artifact}")
        expected = digest(bot)
        active_swordbot(mods["lunar"])  # Preflight the destination before changing either profile.
        backups = OUT / "recorder-lab-backups"
        install_oneclient(cli, mods["oneclient"], bot, backups / "oneclient")
        install_lunar(mods["lunar"], recorder, backups / "lunar")
        verify(mods["lunar"], digest(recorder), recorder.name)
        print(f"OneClient SHA-256: {expected}\nLunar SHA-256: {digest(recorder)}"
              f"\nBackup directory: {backups}", flush=True)
        if launch:
            call("open", "-a", str(LUNAR_APP))
            print("Requested the Lunar Client launcher. Select its 1.8.9 Forge profile and press Launch Game.", flush=True)
            try:
                call(str(cli), "cluster", ONE_CLUSTER, "launch", "--detach")
            except subprocess.SubprocessError:
                call("open", "-a", str(ONE_APP))
                print("Opened OneClient. Select 1.8.9 Fabric and press Play if the game is not at its menu.", flush=True)
            else:
                print("Launched OneClient's 1.8.9 Fabric game.", flush=True)
            verify(mods["oneclient"], expected, bot.name)
