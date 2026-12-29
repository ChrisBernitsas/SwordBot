"""Read-only import and atomic, two-lineage continuation for sustained V2."""

from dataclasses import dataclass
from hashlib import file_digest
import json
import os
from pathlib import Path
import random
from shutil import copyfile
from uuid import uuid4

import torch

BUNDLE = "continuation.pt"
LOGS = ("progress.jsonl", "evaluation.jsonl")
LEGACY_COMMIT = "4ca2056cd57408f4eede352670d138e859f44232"
VERSION = 1


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def durable_save(value, path):
    pending = path.with_name(f".{path.name}.{uuid4().hex}.pending")
    try:
        with pending.open("xb") as stream:
            torch.save(value, stream)
            stream.flush()
            os.fsync(stream.fileno())
        pending.replace(path)
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        pending.unlink(missing_ok=True)


def log_rows(path, limit):
    with path.open("rb") as stream:
        if os.fstat(stream.fileno()).st_size < limit:
            raise ValueError(f"truncated run log: {path}")
        while stream.tell() < limit:
            row = stream.readline(limit - stream.tell())
            if not row.endswith(b"\n"):
                raise ValueError(f"incomplete committed row in {path}")
            yield json.loads(row)


def evaluation_key(row):
    return row["lineage"], row["ticks"], row["bank"], row["mode"]


def complete_evaluations(rows):
    return {evaluation_key(row) for row in rows
            if row["kind"] == "evaluation" and row["complete"] and row["bank"] != "gate"}


@dataclass
class Resume:
    source: Path
    config: dict
    logs: dict
    rows: list
    archive: dict
    wall_seconds: float
    states: list
    rng: dict | None

    def copy_into(self, output):
        for name, count in self.logs.items():
            with (self.source / name).open("rb") as src, (output / name).open("xb") as target:
                remaining = count
                while remaining:
                    block = src.read(min(remaining, 1 << 20))
                    if not block:
                        raise ValueError("source log was truncated during import")
                    target.write(block)
                    remaining -= len(block)
                target.flush()
                os.fsync(target.fileno())
        copied = {}
        for label, path in self.archive.items():
            target = Path(copyfile(path, output / path.name))
            with target.open("rb+") as stream:
                os.fsync(stream.fileno())
            copied[label] = target
        return copied


def safe_file(source, name):
    if Path(name).name != name or name in ("", ".", ".."):
        raise ValueError(f"invalid checkpoint filename: {name}")
    return source / name


def read_resume(source):
    source = source.resolve(strict=True)
    with (source / "config.json").open() as stream:
        config = json.load(stream)
    pid = int((source / "pid").read_text())
    if pid <= 0:
        raise ValueError("invalid source runner PID")
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        pass
    except PermissionError as error:
        raise ValueError(f"cannot verify that source PID {pid} has exited") from error
    else:
        raise ValueError(f"source runner PID {pid} still exists; wait until it exits")

    bundle = source / BUNDLE
    if bundle.is_file():
        saved = torch.load(bundle, map_location="cpu", weights_only=True)
        if saved["version"] != VERSION or saved["config_sha256"] != digest(source / "config.json"):
            raise ValueError("unsupported continuation version or changed run configuration")
        logs = saved["logs"]
        rows = list(log_rows(source / LOGS[0], logs[LOGS[0]]))
        archive = {}
        for label, name, expected in saved["archive"]:
            path = safe_file(source, name)
            if digest(path) != expected:
                raise ValueError(f"historical archive hash mismatch: {path}")
            archive[label] = path
        return Resume(source, config, logs, rows, archive, saved["wall_seconds"], saved["lineages"], saved["rng"])

    # The original runner wrote lineages separately. Only its clean final log
    # identifies a consistent cut across both learners and the archive.
    if config.get("commit") != LEGACY_COMMIT:
        raise ValueError("no continuation bundle or supported legacy run")
    logs = {name: (source / name).stat().st_size for name in LOGS}
    rows = list(log_rows(source / LOGS[0], logs[LOGS[0]]))
    if not rows or rows[-1]["kind"] != "finished":
        raise ValueError("legacy continuation needs a clean finished event")
    final = rows[-1]
    states = [torch.load(safe_file(source, Path(name).name), map_location="cpu", weights_only=True)
              for name in final["checkpoints"]]
    if len(states) != len(config["seeds"]) or {
        f"v2-{state['seed']}": state["ticks"] for state in states
    } != final["ticks_by_lineage"]:
        raise ValueError("legacy final checkpoints disagree with the finished event")
    archive = {}
    for row in rows:
        if row["kind"] == "archived":
            path = safe_file(source, row["weights"])
            if not path.is_file():
                raise ValueError(f"missing historical checkpoint: {path}")
            archive[row["label"]] = path
    return Resume(source, config, logs, rows, archive, final["wall_seconds"], states, None)


def save_bundle(output, lineages, archive, progress, evaluation, wall_seconds, config_hash, archive_hashes):
    for stream in (progress, evaluation):
        stream.flush()
        os.fsync(stream.fileno())
    archives = []
    for label, path in archive.items():
        if label not in archive_hashes:
            archive_hashes[label] = digest(path)
        archives.append((label, path.name, archive_hashes[label]))
    durable_save(dict(version=VERSION, config_sha256=config_hash, wall_seconds=wall_seconds,
                      logs={name: (output / name).stat().st_size for name in LOGS}, archive=archives,
                      lineages=[learner.state() for learner in lineages],
                      rng=dict(torch=torch.get_rng_state(), python=random.getstate())), output / BUNDLE)


def restore_rng(rng):
    if rng is not None:
        torch.set_rng_state(rng["torch"])
        random.setstate(rng["python"])
