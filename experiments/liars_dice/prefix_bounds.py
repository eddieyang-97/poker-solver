"""Bound unrestricted responses to a two-ply prefix with a frozen one-bid suffix."""
import numpy as np

from run_profile_response import GreedyResponse


def frontier(profile, seat, reveal):
    """Per-deal values after the last hidden decision, indexed by responder then opponent."""
    if not reveal:
        return GreedyResponse(profile, seat).values
    graph = profile.graph
    shape = profile.n, profile.n
    values = np.empty((len(graph.keys), *shape))
    scratch = np.empty(shape)
    for node in reversed(range(1, len(graph.keys))):
        actor, previous = graph.keys[node]
        bid = previous[-1]
        counts = profile.counts[bid]
        true = np.add.outer(counts, counts) >= profile.game.bids[bid].quantity
        # The first edge is always challenge at a non-root node.
        value = values[node]
        value[:] = np.where(true == (actor != seat), 1., -1.)
        rows = profile.rows[node]
        if actor != seat:
            value *= rows[:, 0]
        for column, child in enumerate(graph.children[node][1:], 1):
            if actor == seat:
                np.maximum(value, values[child], out=value)
            else:
                np.multiply(values[child], rows[:, column], out=scratch)
                value += scratch
    # The original root is never a continuation.
    values[0].fill(np.nan)
    return values


def claim(profile, bid):
    counts = profile.counts[bid]
    truth = np.add.outer(counts, counts) >= profile.game.bids[bid].quantity
    return np.where(truth, 1., -1.)


def scores(profile, history, opponent_mass, replies, values, *, deepen):
    """First-action EVs weighted by public reach, with one or two hidden decisions.

    The responder can vary the next move with the full observed sequence.
    Only the fixed target (or the relaxation) uses the suffix matrices.
    """
    game = profile.game
    seat = len(history) % 2
    actions = game.actions(history)
    one = np.zeros((len(actions), profile.n))
    two = np.zeros_like(one)
    groups = {}
    for index, bid in enumerate(actions):
        if bid == -1:
            one[index] = -claim(profile, history[-1]) @ opponent_mass
            two[index] = one[index]
            continue
        row = replies[bid]
        one[index] = claim(profile, bid) @ (opponent_mass*row[:, 0])
        two[index] = one[index]
        for column, reply in enumerate(game.actions((bid,))[1:], 1):
            mass = opponent_mass*row[:, column]
            if mass.any():
                groups.setdefault(reply, []).append((index, mass))

    # Histories sharing the latest reply use the same continuation matrices.
    # Each row keeps its own unnormalized opponent posterior through the max.
    for reply, histories in groups.items():
        indices, weights = zip(*histories, strict=True)
        selected = list(indices)
        mass = np.asarray(weights)
        node = profile._node(seat, (reply,))
        one[selected] += mass @ values[node].T
        if deepen:
            best = mass @ -claim(profile, reply).T
            for child in profile.graph.children[node][1:]:
                np.maximum(best, mass @ values[child].T, out=best)
            two[selected] += best
    return one.T, two.T if deepen else one.T


def reply_scores(profile, opening, values, limit):
    """Seat one can respond separately to every opening, including the tail."""
    prior = np.asarray(profile.game.prior)
    mass = opening.T * prior
    root = profile.game.actions(())
    best = np.empty_like(mass)
    groups = {}
    for i, bid in enumerate(root):
        best[i] = -claim(profile, bid) @ mass[i]
        for reply in profile.game.actions((bid,))[1:]:
            groups.setdefault(reply, []).append(i)
    for reply, indices in groups.items():
        node = profile._node(0, (reply,))
        best[indices] = np.maximum(best[indices], mass[indices] @ values[node].T)

    deep = best.copy()
    selected = np.argsort(-mass.sum(axis=1), kind='stable')[:limit]
    for i in selected:
        bid = root[i]
        rows = {a: profile.rows[profile._node(0, (a,))] for a in profile.game.actions((bid,)) if a != -1}
        first, second = scores(profile, (bid,), mass[i], rows, values, deepen=True)
        if not np.allclose(first.max(axis=1), best[i], rtol=0., atol=1e-12):
            raise ArithmeticError('First decision disagrees with the batched evaluation')
        deep[i] = second.max(axis=1)
    return best.sum(axis=0), deep.sum(axis=0), [root[i] for i in selected], float(mass[selected].sum())
