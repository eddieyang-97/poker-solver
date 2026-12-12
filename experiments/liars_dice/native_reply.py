"""Native full-action one-reply CFR, using the offline continuation table."""
from bisect import bisect
import ctypes
from pathlib import Path
import random

import numpy as np


def train_reply(library, table, root, legal, cutoff_id, counts, quantities, priors, blueprint, blocks, seed, *, clip=False, sampling_mix=0., focus=None, guaranteed_checks=False):
    library = ctypes.CDLL(str(Path(library).resolve(strict=True)))
    step = library.dice_reply_step_weighted
    step.argtypes = (
        [ctypes.c_int] * 5 + [ctypes.c_void_p] * 9 + [ctypes.c_double] + [ctypes.c_void_p] * 8
    )
    step.restype = ctypes.c_int
    p, q = priors
    hero, opp = len(p), len(q)
    cutoff, mapping, edges, lengths = [], {}, [], []

    def outcome(terminal):
        if terminal not in mapping:
            mapping[terminal] = len(cutoff)
            cutoff.append(terminal)
        return mapping[terminal]

    for a in root:
        if a == -1:
            edges.append(-outcome(cutoff_id(a, -1))-1)
            lengths.append(1)
        else:
            choices = legal[a]
            edges.extend(outcome(cutoff_id(a, b)) for b in choices)
            lengths.append(len(choices))

    starts = np.cumsum([0]+lengths, dtype=np.int32)
    arrays = (starts, np.asarray(edges, dtype=np.int32), np.asarray(cutoff, dtype=np.int32),
              quantities, counts)
    regret0 = np.ascontiguousarray(blueprint[-1]).copy()
    regret1 = np.zeros(len(edges)*opp)
    for i, a in enumerate(root):
        if a >= 0:
            regret1[starts[i]*opp:starts[i+1]*opp] = blueprint[a].ravel()
    totals0, totals1 = np.zeros_like(regret0), np.zeros_like(regret1)
    buf = (np.empty(8*len(root)), np.empty(8*max(lengths)), np.empty(8*len(root)), np.empty(64*len(cutoff)))
    train_arrays = tuple(a.ctypes.data for a in (regret0, regret1, totals0, totals1, *buf))
    guaranteed = np.zeros((len(root), opp), dtype=np.uint8)
    if guaranteed_checks:
        for i, action in enumerate(root):
            if action >= 0:
                if legal[action][0] != -1:
                    raise ValueError('The challenge must be the first reply')
                guaranteed[i] = counts[action, :hero].max()+counts[action, hero:] < quantities[action]
    constant = tuple(a.ctypes.data for a in arrays)
    rng = random.Random(seed)
    proposals = [(1-sampling_mix)*prior + sampling_mix/len(prior) for prior in (p, q)]
    if focus is not None:
        # This changes proposal frequency only. Utilities and best responses
        # are evaluated with the original public belief for both seats.
        proposals[0] *= .9
        proposals[0][focus] += .1
    cdfs = [np.cumsum(prob).tolist() for prob in proposals]
    ratios = [prior/proposal for prior, proposal in zip((p, q), proposals, strict=True)]
    importance = np.empty((2, 8))
    draws = np.empty((2, 8), dtype=np.int32)
    for block in range(1, blocks+1):
        for seat, weights in enumerate(cdfs):
            offset = rng.random()
            draws[seat] = [bisect(weights, (i+offset) * weights[-1]/8) for i in range(8)]
            importance[seat] = ratios[seat][draws[seat]]
        code = step(len(root), hero, opp, len(cutoff), int(clip), *constant, draws.ctypes.data, guaranteed.ctypes.data,
                    importance.ctypes.data,
                    table.ctypes.data,
                    float(block), *train_arrays)
        if code:
            raise ArithmeticError('Nonfinite native strategic update')
    if not np.isfinite(totals0).all() or not np.isfinite(totals1).all():
        raise ArithmeticError('Nonfinite native strategic accumulation')
    # An unsampled private type retains its blueprint. The full audit still
    # allows it to deviate to any legal action under the supplied prior.
    first_sum = totals0.sum(axis=1, keepdims=True)
    first = np.divide(totals0, first_sum, out=blueprint[-1].copy(), where=first_sum > 0.)
    replies = []
    for i, a in enumerate(root):
        if a == -1:
            replies.append(None)
            continue
        total = totals1[starts[i]*opp:starts[i+1]*opp].reshape(opp, lengths[i])
        mass = total.sum(axis=1, keepdims=True)
        row = np.divide(total, mass, out=blueprint[a].copy(), where=mass > 0.)
        certain = guaranteed[i].astype(bool)
        row[certain] = 0.
        row[certain, 0] = 1.
        replies.append(row)
    return first, replies
