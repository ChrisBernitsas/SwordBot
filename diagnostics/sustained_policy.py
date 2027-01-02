"""Export independent sustained V2 actors into a locally built managed bot JAR."""

import argparse
import json
from pathlib import Path
import struct
from zipfile import ZipFile

NAMES = ("v2a", "v2b")


def export(checkpoint):
    import torch
    from learning.combat_space import CombatSpec, CURRENT_FIELDS, HISTORY_FIELDS, PITCH_COUNTS, YAW_COUNTS

    data = torch.load(checkpoint, map_location="cpu", weights_only=True)
    spec = CombatSpec(3, 30, 10)
    if data["schema"] != spec.manifest():
        raise ValueError(f"{checkpoint} uses an unsupported sustained V2 schema")
    state = data["actor"]
    if any(key.startswith("policy.frozen.") for key in state):
        raise ValueError("Managed sustained V2 expects an independent actor")
    parts = [struct.pack(">4s5i", b"SBV2", 3, 30, 10, len(CURRENT_FIELDS), len(HISTORY_FIELDS))]
    for bins in (YAW_COUNTS, PITCH_COUNTS):
        parts.append(struct.pack(f">{1+len(bins)}i", len(bins), *bins))
    for layer, dims in (("encoder.0", (72, spec.features)), ("encoder.2", (64, 72)),
                        ("output", (sum(spec.sizes), 64))):
        for suffix, shape in (("weight", dims), ("bias", dims[:1])):
            value = state[f"policy.{layer}.{suffix}"]
            if value.shape != shape or value.dtype != torch.float32 or not torch.isfinite(value).all():
                raise ValueError(f"Invalid sustained V2 tensor {layer}.{suffix}")
            parts.append(struct.pack(f">{value.numel()}f", *value.flatten().tolist()))
    if terrain := data.get("terrain"):
        from physics.terrain_observation import MULTISCALE_SCHEMA, MULTISCALE_WIDTH, VOXEL_SCHEMA, voxel_width

        radius = terrain["radius"]
        multiscale = terrain["schema"] == MULTISCALE_SCHEMA
        if terrain["schema"] not in (VOXEL_SCHEMA, MULTISCALE_SCHEMA) or (multiscale and radius != 2):
            raise ValueError("Unsupported managed terrain observation schema")
        parts.append(struct.pack(">4si", b"TRN2" if multiscale else b"TRN1", radius))
        for branch, width in (("residual", voxel_width(radius)), ("multiscale", MULTISCALE_WIDTH)):
            if branch == "multiscale" and not multiscale:
                break
            for name, shape in (("0.weight", (32, width)), ("0.bias", (32,)),
                                ("2.weight", (sum(spec.sizes), 32)), ("2.bias", (sum(spec.sizes),))):
                value = state[f"{branch}.{name}"]
                if value.shape != shape or value.dtype != torch.float32 or not torch.isfinite(value).all():
                    raise ValueError(f"Invalid terrain residual tensor {branch}.{name}")
                parts.append(struct.pack(f">{value.numel()}f", *value.flatten().tolist()))
    elif any(key.startswith("residual.") for key in state):
        raise ValueError("Terrain residual requires an observation manifest")
    return b"".join(parts)


def bundle(jar, checkpoints):
    bundle_named(jar, dict(zip(NAMES,checkpoints,strict=True)))


def bundle_named(jar, checkpoints):
    allowed = {*NAMES,"a223","b223","overnight-a","overnight-b"}
    allowed.update(f"terrain-{side}-{cut}" for side in "ab" for cut in ("mid","final"))
    if not checkpoints or not checkpoints.keys() <= allowed:
        raise ValueError("unknown managed round model labels")
    entries = {f"assets/swordbot/policies/{label}.bin": export(path)
               for label, path in checkpoints.items()}
    with ZipFile(jar, "a") as target:
        if set(entries).intersection(target.namelist()):
            raise ValueError("Rebuild the local bot JAR before bundling checkpoints")
        for entry, data in entries.items():
            target.writestr(entry, data)


def replay(path, checkpoints):
    return replay_named(path,dict(zip(NAMES,checkpoints,strict=True)))


def replay_named(path, checkpoints):
    import torch
    from learning.combat_space import CombatSpec, CURRENT_FIELDS
    from learning.native_pool_league import hydrate_weights
    from learning.terrain_actor import combat_width

    spec = CombatSpec(3, 30, 10)
    torch.set_num_threads(1)
    models = {}
    for name, checkpoint in checkpoints.items():
        state = torch.load(checkpoint, map_location="cpu", weights_only=True)
        if state["schema"] != spec.manifest():
            raise ValueError(f"Unexpected live V2 schema in {checkpoint}")
        models[name] = hydrate_weights(state, spec).eval()
    count = 0
    index = CURRENT_FIELDS.index("click_budget_left")
    with path.open() as stream, torch.no_grad():
        for line in stream:
            row = json.loads(line)
            if row.get("type") != "policy_decision" or row.get("policy") not in models:
                continue
            visible = torch.tensor(row["features"], dtype=torch.float32)
            model = models[row["policy"]]
            voxels = getattr(model,"voxels",0)
            if visible.numel() != spec.features + voxels:
                raise ValueError(f"Unexpected V2 input width at event {row['seq']}")
            mask = torch.arange(spec.max_attack_presses + 1) <= visible[index]
            legacy = torch.zeros(combat_width(spec)-spec.features-spec.sizes[6])
            values = torch.cat((legacy,visible[:spec.features],mask,visible[spec.features:]))
            heads = model.given(values,None)
            draws = row.get("draws")
            if draws is None:
                choices = [head.argmax().item() for head in heads]
            else:
                choices = [torch.searchsorted(head.double().softmax(-1).cumsum(-1), draw)
                           .clamp_max(head.numel()-1).item() for head, draw in zip(heads, draws, strict=True)]
            if choices != row["choices"]:
                raise ValueError(f"V2 inference differed at event {row['seq']}: {choices} vs {row['choices']}")
            count += 1
    if not count:
        raise ValueError("No sustained V2 policy decisions in recording")
    return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path, help="built JAR or client recording with --replay")
    parser.add_argument("--replay", action="store_true", help="verify recorded V2 model choices against Python")
    parser.add_argument("checkpoints", nargs=2, type=Path)
    args = parser.parse_args()
    if args.replay:
        print(f"Verified {replay(args.artifact, args.checkpoints)} recorded decisions")
    else:
        bundle(args.artifact, args.checkpoints)
