"""Compare deployed V2 Java actors with identical recorded features, time and draws."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from diagnostics.live_session_review import rows
from learning.combat_space import CombatSpec

SPEC = CombatSpec(3, 30, 10)
CURRENT = 117
LOGITS = sum(SPEC.sizes)
LAYOUT = struct.Struct(f">{SPEC.features + LOGITS}f9i")


def collect(capture):
    groups = defaultdict(list)
    for row in rows(capture):
        if row["type"] == "policy_decision" and row.get("policy") in ("v2a", "v2b"):
            groups[row["policy"], int(row["features"][61])].append(row)
    return groups


def request(records):
    data = [struct.pack(">i", len(records))]
    for row in records:
        draws = row.get("draws")
        data.append(struct.pack(f">?q{CURRENT}d?", row["reset"],
                                row.get("decision_elapsed_ns", row["elapsed_ns"]),
                                *row["features"][:CURRENT], draws is not None))
        if draws is not None:
            data.append(struct.pack(">9d", *draws))
    return b"".join(data)


def run(jar, folder, weights, cap, data, legacy=False):
    result = subprocess.check_output(
        ["java", "-cp", f"{folder}:{jar}", "com.example.LiveV2JarFixture",
         str(weights), str(cap), *(["legacy"] if legacy else [])], input=data)
    return result, list(LAYOUT.iter_unpack(result))


def compare(capture, old_jar, new_jar):
    with TemporaryDirectory() as temp, ZipFile(old_jar) as old, ZipFile(new_jar) as new:
        folder = Path(temp)
        subprocess.run(["javac", "-proc:none", "-cp", str(new_jar), "-d", temp,
                        "tests/LiveV2JarFixture.java"], check=True)
        for (name, cap), recorded in sorted(collect(capture).items()):
            entry = f"assets/swordbot/policies/{name}.bin"
            weights = folder / f"{name}.bin"
            model = new.read(entry)
            if old.read(entry) != model:
                raise ValueError(f"Mismatched bundled weights for {name}")
            weights.write_bytes(model)
            data = request(recorded)
            new_output, fresh = run(new_jar, folder, weights, cap, data)
            _, capped30 = run(new_jar, folder, weights, 30, data)
            old_output, legacy = run(old_jar, folder, weights, 30, data, legacy=True)
            if cap == 30 and old_output != new_output:
                raise ValueError(f"Java actor regression at 30 CPS for {name}")
            if legacy != capped30:
                raise ValueError(f"Java actor regression at matched 30 CPS for {name}")
            changed = Counter()
            differences = []
            for row, a, b in zip(recorded, fresh, legacy, strict=True):
                x, y = a[-9:], b[-9:]
                changed.update({str(i): m != n for i, (m, n) in enumerate(zip(x, y))})
                changed["choice_vs_live"] += list(x) != row["choices"]
                differences.append(max(abs(m - n) for m, n in zip(a[:SPEC.features], row["features"])))
            print(name, cap, len(recorded), "matched 30-CPS output bytes", len(old_output),
                  "max reconstructed feature error", max(differences), "changed decisions by head", dict(changed))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("old_jar", type=Path)
    parser.add_argument("new_jar", type=Path)
    args = parser.parse_args()
    compare(args.capture, args.old_jar.resolve(), args.new_jar.resolve())
