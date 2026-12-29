"""Exact integer best responses for the byte-weight, fair house-game archive."""
from fractions import Fraction

import numpy as np


def exact_response(target):
    """Return a rational payoff. No posterior rounding or revealed hands."""
    game = target.game
    chance = [round(p*7776) for p in game.prior]
    if sum(chance) != 7776 or any(w/7776 != p for w, p in zip(chance, game.prior, strict=True)):
        raise ValueError('Requires exact fair five-die multiplicities')
    depth = max((len(h)//2+1 for h in target.rows), default=0)
    scale = 255**depth
    # Each array holds signed payoff sums weighted by one private hand.
    # Do the outer sum with Python integers, including on the fast path.
    dtype = np.int64 if 7776*scale <= np.iinfo(np.int64).max else object
    mass = np.array([w*scale for w in chance], dtype=dtype)
    counts = np.array(game.counts).T
    groups = {}
    for i, bid in enumerate(game.bids):
        groups.setdefault((bid.face, bid.mode), []).append(i)
    families = list(groups.values())
    index = np.empty((len(counts), len(chance)), dtype=int)
    for k, bids in enumerate(families):
        for b in bids:
            # Required opposing count. 8 encodes all impossible thresholds.
            index[b] = 9*k+np.clip(game.bids[b].quantity-counts[b], 0, 8)
    by_count = [np.nonzero(counts[bids[0]] == c)[0] for bids in families for c in range(8)]
    children = {}
    for history in target.rows:
        if history:
            children.setdefault(history[:-1], []).append(history[-1])
    legal = {}

    def attack(history, weights):
        # Sum opposing weights at each count, then form signed tail probabilities.
        bins = np.array([weights[ids].sum() for ids in by_count], dtype=dtype).reshape(-1, 8)
        signed = np.zeros((len(families), 9), dtype=dtype)
        signed[:, :8] = bins[:, ::-1].cumsum(axis=1)[:, ::-1]
        signed = (signed-(weights.sum()-signed)).ravel()
        last = history[-1] if history else -1
        if last not in legal:
            legal[last] = np.array([a for a in game.actions(history) if a != -1], dtype=int)
        moves = legal[last]
        # The fallback is challenge. Overwrite every expanded continuation.
        pay = signed[index[moves]]
        for bid in children.get(history, ()):
            pay[moves == bid] = defend(history+(bid,), weights)
        if not history:
            return pay.max(axis=0)
        call = -signed[index[last]]
        return np.maximum(call, pay.max(axis=0)) if len(pay) else call

    def defend(history, weights):
        actions, policy = target.rows[history]
        numerators = np.rint(policy*255).astype(np.int64)
        if not np.array_equal(numerators/255, policy) or not (numerators.sum(axis=0) == 255).all():
            raise ValueError('Strategy is not a normalized byte policy')
        result = np.zeros_like(weights)
        base = weights//255
        for a, prob in zip(actions, numerators, strict=True):
            branch = base*prob
            if not branch.any():
                continue
            if a == -1:
                b = history[-1]
                truth = np.add.outer(counts[b], counts[b]) >= game.bids[b].quantity
                result += np.where(truth, 1, -1) @ branch
            else:
                result += attack(history+(a,), branch)
        return result

    payoff = (attack if target.seat else defend)((), mass)
    return Fraction(sum(w*int(v) for w, v in zip(chance, payoff, strict=True)), 7776**2*scale)


def certify(pair, measured):
    first, second = (exact_response(pair[seat]) for seat in (1, 0))
    gap = first+second
    if gap < 0 or abs(float(gap)-measured['nashconv']) > 1e-10:
        raise ArithmeticError('Exact response gap mismatch')
    for exact, attack in zip((first, second), measured['attacks'], strict=True):
        if abs(float(exact)-attack['value']) > 1e-10:
            raise ArithmeticError('Exact attack mismatch')
    return dict(attacks=[str(first), str(second)], nashconv=str(gap), exploitability=str(gap/2))
