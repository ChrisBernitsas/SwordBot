"""Balanced PPO over ordered client decisions for the league architecture pilot."""

from functools import cached_property
from itertools import accumulate
from math import ceil

import torch
from torch.nn import functional as F
from torch.nn.utils import clip_grad_norm_
from torch.nn.utils.rnn import pad_sequence

from learning.curriculum_env import HEADS
from learning.pilot import CHUNK, CLIP, EPOCHS, GAE, balanced_batches, lambda_returns
from learning.trajectory import Boundary, fragment_advantages


def selected_log_probs(logits, choices):
    return torch.stack([h.log_softmax(-1).gather(-1, choices[..., i:i+1]).squeeze(-1)
                        for i, h in enumerate(logits)], -1)



def independent_terms(heads, choices):
    """Use one normalized log-probability tensor per head for both losses."""
    logs = tuple(h.log_softmax(-1) for h in heads)
    chosen = torch.stack([h.gather(-1, choices[..., i:i+1]).squeeze(-1)
                          for i,h in enumerate(logs)], -1)
    entropy = sum(-(h.exp()*h).sum(-1) for h in logs)
    return chosen, entropy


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
        self.chunks = tuple(torch.arange(start, min(start + CHUNK, end))
                            for begin, end in zip(self.starts[:-1], self.starts[1:], strict=True)
                            for start in range(begin, end, CHUNK))

    @cached_property
    def padded(self):
        return pad_sequence(self.x.split(self.lengths), batch_first=True)

    @cached_property
    def valid(self):
        return torch.arange(self.padded.shape[1])[None, :] < torch.tensor(self.lengths)[:, None]

    @cached_property
    def episode(self):
        return torch.tensor([i for i, n in enumerate(self.lengths) for _ in range(n)])

    @cached_property
    def time(self):
        return torch.tensor([j for n in self.lengths for j in range(n)])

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


def credit_vectors(episodes, previous, actor_lambda, *, boundaries=None):
    """Keep critic targets at the baseline GAE lambda, independent of actor credit."""
    if boundaries is not None:
        def collect(lam):
            out = [v for episode, end in zip(episodes, boundaries, strict=True) for v in fragment_advantages(
                [d.reward for d in episode], [d.value for d in episode], end, gamma=1., gae_lambda=lam)]
            return previous.new_tensor(out)

        critic_adv = collect(GAE)
        actor_adv = critic_adv if actor_lambda == GAE else collect(actor_lambda)
        return actor_adv, critic_adv + previous

    critic_adv = torch.tensor([v for e in episodes for v in lambda_returns(e, 1., GAE)])
    if actor_lambda == GAE:
        actor_adv = critic_adv
    elif actor_lambda == 1.:
        returns = []
        for e in episodes:
            # Undiscounted returns; this also gives the correct target for a dense fixture.
            returns.extend(reversed(tuple(accumulate(step.reward for step in reversed(e)))))
        actor_adv = torch.tensor(returns) - previous
    elif 0 <= actor_lambda < 1.:
        actor_adv = torch.tensor([v for e in episodes for v in lambda_returns(e, 1., actor_lambda)])
    else:
        raise ValueError("Actor lambda must be between zero and one")
    return actor_adv, critic_adv + previous


def variance_by_horizon(advantages, lengths):
    remaining = torch.tensor([n for length in lengths for n in range(length - 1, -1, -1)])
    groups = {"under20": remaining < 20, "20to59": (remaining >= 20) & (remaining < 60), "60plus": remaining >= 60}
    return {name: dict(decisions=int(mask.sum()), variance=advantages[mask].var(unbiased=False).item())
            for name, mask in groups.items() if mask.any()}


def gradient_agreement(actor, sequence, choices, advantage, seeds):
    """Compare the policy-only gradient on two disjoint sets of complete duels."""
    if len(seeds) < 2:
        raise ValueError("Gradient agreement requires at least two episodes")
    chosen = sorted(range(len(seeds)), key=seeds.__getitem__)[::2]
    first = torch.zeros(len(seeds), dtype=torch.bool)
    first[chosen] = True
    halves = first[sequence.episode]
    normalized = (advantage - advantage.mean()) / advantage.std(unbiased=False).clamp_min(1e-6)
    logits = actor.given(sequence.encoded(actor), choices)
    log_prob = selected_log_probs(logits, choices).sum(-1)
    parameters = (*actor.encoder.parameters(), *actor.logits.parameters())
    vectors = []
    for i, mask in enumerate((halves, ~halves)):
        loss = -(normalized[mask] * log_prob[mask]).mean()
        derivatives = torch.autograd.grad(loss, parameters, retain_graph=i == 0)
        vectors.append(torch.cat([g.reshape(-1) for g in derivatives]))
    return dict(cosine=F.cosine_similarity(*vectors, dim=0).item(), norms=[v.norm().item() for v in vectors])


def frozen_credit_diagnostics(actor, critic, bouts, estimators):
    """Measure all estimators on exactly the same untouched actor and critic states."""
    steps = [d for b in bouts for d in b.trajectory]
    sequence = Sequences(torch.tensor([d.features for d in steps]), [len(b.trajectory) for b in bouts])
    choices = torch.tensor([d.choices for d in steps])
    with torch.no_grad():
        values = critic(sequence.x, torch.tensor([row for b in bouts for row in b.critic_inputs]))
        for step, value in zip(steps, values.tolist(), strict=True):
            step.value = value
    results = {}
    for name, actor_lambda in estimators.items():
        advantage, _ = credit_vectors([b.trajectory for b in bouts], values, actor_lambda)
        results[name] = dict(variance=advantage.var(unbiased=False).item(),
                             horizons=variance_by_horizon(advantage, sequence.lengths),
                             gradient=gradient_agreement(actor, sequence, choices, advantage, [b.row["seed"] for b in bouts]))
    return results


def rollout_matrices(bouts):
    if all(getattr(b, "features", None) is None for b in bouts):
        return (torch.tensor([d.features for b in bouts for d in b.trajectory]),
                torch.tensor([row for b in bouts for row in b.critic_inputs]))
    return (torch.cat([b.features if getattr(b, "features", None) is not None
                       else torch.tensor([d.features for d in b.trajectory]) for b in bouts]),
            torch.cat([torch.as_tensor(b.critic_inputs) for b in bouts]))


def fragment_credit(rewards, terminal, values, bootstrap, gae_lambda, cutoff_values=None):
    """Undiscounted GAE per arena. Reset boundaries cut both value and trace."""
    # Match the complete-fight path's scalar double arithmetic before storing FP32.
    rewards, values = rewards.double().numpy(), values.double().numpy()
    live = (~terminal).numpy()
    following = bootstrap.double().numpy()
    tail = following * 0.
    advantage = rewards.copy()
    if cutoff_values is not None:
        advantage += cutoff_values.double().numpy()
    for t in range(rewards.shape[1] - 1, -1, -1):
        tail = advantage[:, t] - values[:, t] + live[:, t] * (following + gae_lambda * tail)
        advantage[:, t] = tail
        following = values[:, t]
    return torch.from_numpy(advantage).float().flatten()


def update_fragment(actor, optimizer, critic, critic_optimizer, fragment, seed, *, optimizer_audit=None,
                    profile=None, reuse_log_probs=True):
    if actor.recurrent or actor.conditional:
        raise ValueError("resident fragments currently use the independent feed-forward V2 actor")
    return update(actor, optimizer, critic, critic_optimizer, None, None, seed,
                  fragment=fragment, optimizer_audit=optimizer_audit, profile=profile,
                  reuse_log_probs=reuse_log_probs)


def update(actor, optimizer, critic, critic_optimizer, bouts, teacher, seed, *, verify=True,
           actor_lambda=GAE, credit_audit=False, agreement_audit=False, optimizer_audit=None,
           fragment=None, profile=None, boundaries=None, reuse_log_probs=False):
    from time import perf_counter

    start = perf_counter()
    if boundaries is not None:
        if fragment is not None or len(boundaries) != len(bouts):
            raise ValueError("expected one boundary per reference rollout")
        if actor.recurrent and any(end.kind is not Boundary.TERMINATED for end in boundaries):
            raise ValueError("partial recurrent PPO requires a prefragment hidden-state prefix")
    if fragment is None:
        steps = [step for bout in bouts for step in bout.trajectory]
        visible, extra = rollout_matrices(bouts)
        sequence = Sequences(visible, [len(b.trajectory) for b in bouts])
        choices = torch.tensor([d.choices for d in steps])
        old = torch.tensor([d.log_prob for d in steps])
        terminal = [True] * len(bouts) if boundaries is None else [
            end.kind is Boundary.TERMINATED for end in boundaries]
        terminal_rows = torch.tensor([done for b, done in zip(bouts, terminal, strict=True) for _ in b.trajectory])
        actual = torch.tensor([b.row["reward"] for b, done in zip(bouts, terminal, strict=True)
                               if done for _ in b.trajectory])
    else:
        visible, extra = fragment.features.flatten(0, 1), fragment.critic_inputs.flatten(0, 1)
        sequence = Sequences(visible, fragment.lengths)
        choices = fragment.choices.flatten(0, 1)
        old = fragment.log_probs.flatten()
    if extra.shape != (len(choices), 3):
        raise ValueError("Missing aligned decision-time critic features")
    with torch.no_grad():
        previous = critic(sequence.x, extra)
        if fragment is None:
            for d, value in zip(steps, previous.tolist(), strict=True):
                d.value = value
        else:
            bootstrap = torch.zeros(len(fragment.bootstrap), dtype=previous.dtype)
            use_bootstrap = fragment.bootstrap
            bootstrap[use_bootstrap] = critic(fragment.next_features[use_bootstrap], fragment.next_critic[use_bootstrap])
            cutoff_values = None
            if fragment.truncations:
                arenas, times, visible_cut, extra_cut = zip(*fragment.truncations, strict=True)
                cutoff_values = torch.zeros_like(fragment.rewards)
                cutoff_values[list(arenas), list(times)] = critic(torch.stack(visible_cut), torch.stack(extra_cut))
        old_chosen = selected_log_probs(actor.given(sequence.encoded(actor), choices), choices)
        parity = (old - old_chosen.sum(-1)).abs().max().item()
        if verify and parity > 0.00005:
            raise AssertionError(f"Rollout joint log-probability mismatch {parity:g}")
        if teacher is not None:
            use = torch.tensor([b.row["stratum"] == "rehearsal" for b in bouts for _ in b.trajectory])
            use &= sequence.x[:, 0] <= 1.
            ref_logits = teacher(sequence.x, None)[0].split(actor.heads, -1)
            ref_logs = tuple(h.log_softmax(-1) for h in ref_logits)
            # Fixed independent B-73907 prefixes estimate the expectation in the teacher KL.
            teacher_rng = torch.Generator().manual_seed(seed ^ 0xA115F100)
            prefixes = torch.stack([torch.multinomial(h.exp(), 1, generator=teacher_rng).flatten() for h in ref_logs], -1)
    if fragment is None:
        advantages, target = credit_vectors([b.trajectory for b in bouts], previous, actor_lambda, boundaries=boundaries)
    else:
        values = previous.reshape_as(fragment.rewards)
        critic_adv = fragment_credit(fragment.rewards, fragment.terminal, values, bootstrap, GAE, cutoff_values)
        advantages = critic_adv if actor_lambda == GAE else fragment_credit(
            fragment.rewards, fragment.terminal, values, bootstrap, actor_lambda, cutoff_values)
        target = critic_adv + previous
        actual = target
    credit = {}
    if credit_audit:
        credit = dict(variance=advantages.var(unbiased=False).item(),
                      horizons=variance_by_horizon(advantages, sequence.lengths))
        if agreement_audit:
            credit["gradient"] = gradient_agreement(actor, sequence, choices, advantages, [b.row["seed"] for b in bouts])
    advantages = (advantages - advantages.mean()) / advantages.std(unbiased=False).clamp_min(1e-6)
    count = ceil(len(sequence.chunks) / 32)
    generator = torch.Generator().manual_seed(seed)
    sizes = []
    entropy_values = []
    if profile is not None:
        profile["ppo_prepare_s"] += perf_counter() - start
    start = perf_counter()
    for _ in range(EPOCHS):
        for ids in sequence.minibatches(generator, count):
            minibatch_start = perf_counter()
            states = sequence.batch(actor, ids)
            new_heads = actor.given(states, choices[ids])
            if reuse_log_probs and not actor.conditional:
                picked, entropy = independent_terms(new_heads, choices[ids])
            else:
                picked = selected_log_probs(new_heads, choices[ids])
            ratio = (picked.sum(-1) - old[ids]).exp()
            adv = advantages[ids]
            surrogate = torch.minimum(ratio * adv, ratio.clamp(1 - CLIP, 1 + CLIP) * adv)
            if actor.conditional:
                entropy = conditional_entropy(new_heads, picked, old_chosen[ids], actor.order)
            elif not reuse_log_probs:
                entropy = sum(-(h.softmax(-1) * h.log_softmax(-1)).sum(-1) for h in new_heads)
            loss = (-surrogate - .004 * entropy).mean()
            if teacher is not None:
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
            if profile is not None:
                profile["ppo_forward_s"] += perf_counter() - minibatch_start
                minibatch_start = perf_counter()
            optimizer.zero_grad()
            critic_optimizer.zero_grad()
            loss.backward()
            value_loss.backward()
            actor_norm = clip_grad_norm_(actor.parameters(), .5)
            critic_norm = clip_grad_norm_(critic.parameters(), .5)
            if optimizer_audit is not None:
                with torch.no_grad():
                    outside = (ratio < 1 - CLIP) | (ratio > 1 + CLIP)
                    active = ((ratio < 1 - CLIP) & (adv < 0)) | ((ratio > 1 + CLIP) & (adv > 0))
                    optimizer_audit.append((actor_norm.item(), critic_norm.item(), outside.sum().item(),
                                            active.sum().item(), len(ids)))
            if profile is not None:
                profile["ppo_backward_clip_s"] += perf_counter() - minibatch_start
                minibatch_start = perf_counter()
            optimizer.step()
            critic_optimizer.step()
            if profile is not None:
                profile["ppo_adam_s"] += perf_counter() - minibatch_start
            sizes.append(len(ids))
            entropy_values.append(entropy.detach().mean().item())
    if profile is not None:
        profile["ppo_minibatches_s"] += perf_counter() - start
    compared = previous if fragment is not None else previous[terminal_rows]
    rmse = (compared - actual).square().mean().sqrt().item() if len(actual) else None
    return dict(parity=parity, batch_min=min(sizes), batch_max=max(sizes),
                entropy=sum(entropy_values) / len(entropy_values), decisions=len(choices),
                **{("critic_target_rmse" if fragment is not None else "critic_rmse"): rmse}, **credit)


@torch.no_grad()
def sequence_kl(actor, initializer, sequence, choices):
    """Forward KL on frozen initializer trajectories, with its sampled prefixes."""
    p = initializer.given(sequence.encoded(initializer), choices)
    q = actor.given(sequence.encoded(actor), choices)
    heads = [(x.softmax(-1) * (x.log_softmax(-1) - y.log_softmax(-1))).sum(-1).mean().item()
             for x, y in zip(p, q, strict=True)]
    return dict(joint=sum(heads), heads=heads)
