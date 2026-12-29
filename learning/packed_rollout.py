"""Lossless worker-local binary transport for complete rollout cohorts."""

from array import array
from dataclasses import dataclass
from itertools import chain


@dataclass
class PackedCohort:
    episodes: list
    trajectory: bytes
    choices: bytes
    critic: bytes
    features: int
    heads: int
    critic_width: int


def pack(episodes):
    paths = [row for episode in episodes for row in episode.trajectory]
    first = next(iter(paths), ((), (), 0., 0., 0.))
    features, heads = len(first[0]), len(first[1])
    critic_width = next((len(episode.critic_inputs[0]) for episode in episodes if episode.critic_inputs), 0)
    trajectory = array("d", chain.from_iterable((*f, logp, value, reward) for f, _, logp, value, reward in paths))
    choices = bytes(chain.from_iterable(row[1] for row in paths))
    critic = array("d", chain.from_iterable(values for episode in episodes for values in episode.critic_inputs or ()))
    metadata = [(episode.row, episode.actions, len(episode.trajectory),
                 None if episode.critic_inputs is None else len(episode.critic_inputs)) for episode in episodes]
    return PackedCohort(metadata, trajectory.tobytes(), choices, critic.tobytes(), features, heads, critic_width)


def unpack(packed, episode_type):
    doubles = memoryview(packed.trajectory).cast("d")
    extra = memoryview(packed.critic).cast("d")
    choices = packed.choices
    records, row_at, choice_at, critic_at = [], 0, 0, 0
    for row, actions, count, extras in packed.episodes:
        path = []
        for _ in range(count):
            end = row_at + packed.features
            take = choice_at + packed.heads
            path.append((tuple(doubles[row_at:end]), tuple(choices[choice_at:take]),
                         doubles[end], doubles[end + 1], doubles[end + 2]))
            row_at, choice_at = end + 3, take
        critic = None
        if extras is not None:
            critic = []
            for _ in range(extras):
                end = critic_at + packed.critic_width
                critic.append(tuple(extra[critic_at:end]))
                critic_at = end
        records.append(episode_type(row, actions, path, critic))
    if (row_at, choice_at, critic_at) != (len(doubles), len(choices), len(extra)):
        raise ValueError("Packed rollout shape does not match its episode metadata")
    return records
