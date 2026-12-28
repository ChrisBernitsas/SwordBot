"""Balanced PPO over ordered client decisions for the league architecture pilot."""

from itertools import accumulate
from math import ceil

import torch
from torch.nn import functional as F
from torch.nn.utils import clip_grad_norm_
from torch.nn.utils.rnn import pad_sequence

from learning.curriculum_env import HEADS
from learning.pilot import CHUNK, CLIP, EPOCHS, GAE, balanced_batches, lambda_returns


def selected_log_probs(logits, choices):
    return torch.stack([h.log_softmax(-1).gather(-1, choices[..., i:i+1]).squeeze(-1)
                        for i, h in enumerate(logits)], -1)


def conditional_entropy(logits, chosen, old_chosen, order):
    entropies = torch.stack([-(h.softmax(-1) * h.log_softmax(-1)).sum(-1) for h in logits], -1)
    changes = (chosen - old_chosen)[..., list(order)]
    prefix_ratios = torch.cat((torch.ones_like(changes[..., :1]), changes[..., :-1].cumsum(-1).exp()), -1)
    return (entropies[..., list(order)] * prefix_ratios).sum(-1)


class Sequences:
    """Pack an update's decision rows with explicit episode and time coordinates."""

    def __init__(self, visible, lengths):
        self.x = visible
        self.lengths = tuple(lengths)
        self.starts = (0, *accumulate(self.lengths))
        if not self.lengths or min(self.lengths) <= 0 or self.starts[-1] != len(visible):
            raise ValueError("Expected nonempty complete decision sequences")
        self.padded = pad_sequence(visible.split(self.lengths), batch_first=True)
        self.valid = torch.arange(self.padded.shape[1])[None, :] < torch.tensor(self.lengths)[:, None]
        self.episode = torch.tensor([i for i, n in enumerate(self.lengths) for _ in range(n)])
        self.time = torch.tensor([j for n in self.lengths for j in range(n)])
        self.chunks = tuple(torch.arange(start, min(start + CHUNK, end))
                            for begin, end in zip(self.starts[:-1], self.starts[1:], strict=True)
                            for start in range(begin, end, CHUNK))

    def minibatches(self, generator, count):
        order = torch.randperm(len(self.chunks), generator=generator).tolist()
        shuffled = torch.cat([self.chunks[i] for i in order])
        return tuple(batch.sort().values for batch in balanced_batches(shuffled, count))

    def encoded(self, actor):
        if actor.recurrent:
            return actor.encode_sequence(self.padded)[0][self.valid]
        return actor.encode_sequence(self.x)[0]

    def batch(self, actor, ids):
        if not actor.recurrent:
            return actor.encode_sequence(self.x[ids])[0]
        # Split selected decision rows into contiguous spans within original episodes.
        selected = ids.tolist()
        split = [0]
        for i in range(1, len(selected)):
            if selected[i] != selected[i-1] + 1 or self.time[selected[i]] % CHUNK == 0:
                split.append(i)
        split.append(len(selected))
        lengths = torch.tensor([b - a for a, b in zip(split[:-1], split[1:], strict=True)])
        starts = ids[torch.tensor(split[:-1])]
        eps, offsets = self.episode[starts], self.time[starts]
        positions = torch.arange(int(lengths.max()))[None, :]
        valid = positions < lengths[:, None]
        source = (starts[:, None] + positions).masked_fill(~valid, 0)
        # Rebuild each prefix under the *current* weights. Only selected spans carry gradient.
        with torch.no_grad():
            latest = int(offsets.max())
            hidden = self.x.new_zeros((1, len(starts), actor.memory.hidden_size))
            use = offsets > 0
            if latest:
                history = actor.memory(actor.encoder(self.padded[:, :latest]))[0]
                hidden[0, use] = history[eps[use], offsets[use] - 1]
        states, _ = actor.encode_sequence(self.x[source], hidden)
        return states[valid]


def update(actor, optimizer, critic, critic_optimizer, bouts, teacher, seed, *, verify=True):
    steps = [step for bout in bouts for step in bout.trajectory]
    sequence = Sequences(torch.tensor([d.features for d in steps]), [len(b.trajectory) for b in bouts])
    choices = torch.tensor([d.choices for d in steps])
    old = torch.tensor([d.log_prob for d in steps])
    extra = torch.tensor([state for b in bouts for state in b.critic_inputs])
    if extra.shape != (len(steps), 3):
        raise ValueError("Missing aligned decision-time critic features")
    actual = torch.tensor([b.row["reward"] for b in bouts for _ in b.trajectory])
    with torch.no_grad():
        previous = critic(sequence.x, extra)
        for d, value in zip(steps, previous.tolist(), strict=True):
            d.value = value
        old_chosen = selected_log_probs(actor.given(sequence.encoded(actor), choices), choices)
        parity = (old - old_chosen.sum(-1)).abs().max().item()
        if verify and parity > 0.00005:
            raise AssertionError(f"Rollout joint log-probability mismatch {parity:g}")
        use = torch.tensor([b.row["stratum"] == "rehearsal" for b in bouts for _ in b.trajectory])
        use &= sequence.x[:, 0] <= 1.
        ref_logits = teacher(sequence.x, None)[0].split(actor.heads, -1)
        ref_logs = tuple(h.log_softmax(-1) for h in ref_logits)
        # Fixed independent B-73907 prefixes estimate the expectation in the teacher KL.
        teacher_rng = torch.Generator().manual_seed(seed ^ 0xA115F100)
        prefixes = torch.stack([torch.multinomial(h.exp(), 1, generator=teacher_rng).flatten() for h in ref_logs], -1)
    advantages = torch.tensor([v for b in bouts for v in lambda_returns(b.trajectory, 1., GAE)])
    target = advantages + previous
    advantages = (advantages - advantages.mean()) / advantages.std(unbiased=False).clamp_min(1e-6)
    count = ceil(len(sequence.chunks) / 32)
    generator = torch.Generator().manual_seed(seed)
    sizes = []
    entropy_values = []
    for _ in range(EPOCHS):
        for ids in sequence.minibatches(generator, count):
            states = sequence.batch(actor, ids)
            new_heads = actor.given(states, choices[ids])
            picked = selected_log_probs(new_heads, choices[ids])
            ratio = (picked.sum(-1) - old[ids]).exp()
            adv = advantages[ids]
            surrogate = torch.minimum(ratio * adv, ratio.clamp(1 - CLIP, 1 + CLIP) * adv)
            if actor.conditional:
                entropy = conditional_entropy(new_heads, picked, old_chosen[ids], actor.order)
            else:
                entropy = sum(-(h.softmax(-1) * h.log_softmax(-1)).sum(-1) for h in new_heads)
            loss = (-surrogate - .004 * entropy).mean()
            active = use[ids]
            if active.any():
                examples = ids[active]
                conditioned = actor.given(states[active], prefixes[examples])
                terms = []
                for i, (ref, h) in enumerate(zip(ref_logs, conditioned, strict=True)):
                    if i == len(HEADS):
                        break
                    ref = ref[examples]
                    probs = ref.exp()
                    terms.append((probs * (ref - h.log_softmax(-1))).sum(-1) * (probs.amax(-1) >= .8))
                loss = loss + .03 * torch.stack(terms).mean()
            value_loss = .5 * F.mse_loss(critic(sequence.x[ids], extra[ids]), target[ids])
            optimizer.zero_grad()
            critic_optimizer.zero_grad()
            loss.backward()
            value_loss.backward()
            clip_grad_norm_(actor.parameters(), .5)
            clip_grad_norm_(critic.parameters(), .5)
            optimizer.step()
            critic_optimizer.step()
            sizes.append(len(ids))
            entropy_values.append(entropy.detach().mean().item())
    rmse = (previous - actual).square().mean().sqrt().item()
    return dict(parity=parity, batch_min=min(sizes), batch_max=max(sizes),
                entropy=sum(entropy_values) / len(entropy_values), critic_rmse=rmse, decisions=len(steps))


@torch.no_grad()
def sequence_kl(actor, initializer, sequence, choices):
    """Forward KL on frozen initializer trajectories, with its sampled prefixes."""
    p = initializer.given(sequence.encoded(initializer), choices)
    q = actor.given(sequence.encoded(actor), choices)
    heads = [(x.softmax(-1) * (x.log_softmax(-1) - y.log_softmax(-1))).sum(-1).mean().item()
             for x, y in zip(p, q, strict=True)]
    return dict(joint=sum(heads), heads=heads)
