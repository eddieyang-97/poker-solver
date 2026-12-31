"""Independent all-action pricing for complete sparse Liar's Dice policies."""
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import struct

import numpy as np

from sparse_solver import menu


class Policy:
    """A missing non-root decision explicitly means challenge."""
    def __init__(self, game, seat, rows):
        if seat not in (0, 1) or (seat == 0 and () not in rows):
            raise ValueError('Invalid seat or missing opener')
        self.game, self.seat, self.rows = game, seat, rows
        self.fallback = ((-1,), np.ones((1, len(game.prior))))
        for history, (actions, probs) in rows.items():
            if len(history) % 2 != seat or any(
                    a < 0 or a not in game.actions(history[:i]) for i, a in enumerate(history)):
                raise ValueError('Wrong actor or illegal history')
            if len(history) >= 2 and (history[:-2] not in rows or history[-2] not in rows[history[:-2]][0]):
                raise ValueError('Missing parent decision')
            if (not actions or len(set(actions)) != len(actions) or not set(actions) <= set(game.actions(history))
                    or probs.shape != (len(actions), len(game.prior)) or not np.isfinite(probs).all()
                    or (probs < 0).any() or not np.allclose(probs.sum(axis=0), 1., atol=1e-12, rtol=0)):
                raise ValueError('Invalid action probabilities')

    def policy(self, player, hand, history):
        history = tuple(history)
        if player != self.seat or len(history)%2 != player or not 0 <= hand < len(self.game.prior):
            raise ValueError('Wrong player or hand')
        if any(a < 0 or a not in self.game.actions(history[:i]) for i, a in enumerate(history)):
            raise ValueError('Illegal history')
        legal = self.game.actions(history)
        actions, row = self.rows.get(history, self.fallback)
        result = np.zeros(len(legal))
        result[[legal.index(a) for a in actions]] = row[:, hand]
        return result


def read_policy(path, game, seat, mode):
    raw = Path(path).read_bytes()
    n = len(game.prior)
    rows = {}
    offset = 0
    while offset < len(raw):
        size, = struct.unpack_from('<i', raw, offset)
        if size < 0 or size > len(game.bids):
            raise ValueError('Invalid history length')
        history = struct.unpack_from(f'<{size}i', raw, offset+4)
        offset += 4*(size+1)
        if history in rows:
            raise ValueError('Duplicate decision')
        actions = tuple(menu(game, history, mode))
        data = np.frombuffer(raw, dtype='<f8', count=len(actions)*n, offset=offset)
        rows[history] = actions, data.reshape(-1, n)
        offset += data.nbytes
    return Policy(game, seat, rows)


def best_response(target, *, plan=None):
    """Integrate over the target hand before each max, including all off-tree raises."""
    game = target.game
    prior = np.asarray(game.prior)
    counts = np.asarray(game.counts).T
    q = np.array([b.quantity for b in game.bids])
    # Distinct terminal tests depend on face/mode, own contribution and quantity.
    # Reuse identical threshold tests including across different bid quantities.
    thresholds = q[:, None]-counts
    indices, tests = {}, []
    lookup = np.empty_like(counts)
    for a, bid in enumerate(game.bids):
        for h, threshold in enumerate(thresholds[a]):
            key = bid.face, bid.mode, threshold
            if key not in indices:
                indices[key] = len(tests)
                tests.append(np.where(counts[a] >= threshold, 1., -1.))
            lookup[a, h] = indices[key]
    tests = np.array(tests)
    children = {}
    for history in target.rows:
        if history:
            children.setdefault(history[:-1], []).append(history[-1])

    @lru_cache(None)
    def raises(last):
        moves = [a for a in game.actions(() if last < 0 else (last,)) if a >= 0]
        return np.array(moves, dtype=int), lookup[moves]

    def walk(history, mass):
        if len(history)%2 == target.seat:
            result = np.zeros_like(mass)
            actions, probs = target.rows[history]
            for a, row in zip(actions, probs, strict=True):
                branch = mass*row
                if not branch.any():
                    continue
                if a == -1:
                    result += (tests @ branch)[lookup[history[-1]]]
                else:
                    result += walk(history+(a,), branch)
            return result

        last = history[-1] if history else -1
        moves, index = raises(last)
        values = tests @ mass
        pay = values[index]
        for a in children.get(history, ()):
            pay[np.searchsorted(moves, a)] = walk(history+(a,), mass)
        if history:
            pay = np.vstack((-values[lookup[last]], pay))
        if plan is not None:
            plan[history] = np.array(game.actions(history), dtype=np.int16)[pay.argmax(axis=0)]
        return pay.max(axis=0)

    try:
        return float(prior @ walk((), prior))
    finally:
        raises.cache_clear()


def replay(pair, plan=None, attacker=None):
    """Forward propagation of two independent hand reaches. Return opener utility."""
    game = pair[0].game
    prior = np.asarray(game.prior)
    counts = np.asarray(game.counts).T
    mass = value = 0.

    def walk(history, left, right):
        nonlocal mass, value
        seat = len(history)%2
        if seat == attacker:
            selected = plan[history]
            actions = np.unique(selected)
            if not set(actions) <= set(game.actions(history)):
                raise ValueError('Illegal deviation')
            rows = (selected == a for a in actions)
        else:
            actions, rows = pair[seat].rows.get(history, pair[seat].fallback)
        for a, row in zip(actions, rows, strict=True):
            p, q = (left, right*row) if seat else (left*row, right)
            if not p.any() or not q.any():
                continue
            if a != -1:
                walk(history+(int(a),), p, q)
                continue
            b = history[-1]
            total = p.sum()*q.sum()
            # Directly sum the two players' count distributions at this leaf.
            wins = np.convolve(np.bincount(counts[b], weights=p),
                               np.bincount(counts[b], weights=q))[game.bids[b].quantity:].sum()
            value += (2*wins-total)*(1 if seat else -1)
            mass += total
    walk((), prior, prior)
    if not np.isfinite(value) or abs(mass-1.) > 1e-10:
        raise ArithmeticError('Invalid payoff or incomplete terminal mass')
    return float(value)


def audit(pair):
    if any(p.seat != i or p.game is not pair[0].game for i, p in enumerate(pair)) or len(pair) != 2:
        raise ValueError('Expected two policies on the same game')
    ev = replay(pair)
    attacks = []
    for seat in (0, 1):
        plan = {}
        score = best_response(pair[1-seat], plan=plan)
        check = replay(pair, plan, seat)*(1 if seat == 0 else -1)
        if abs(score-check) > 1e-10 or score+1e-10 < (ev if seat == 0 else -ev):
            raise ArithmeticError('Best response replay or dominance failed')
        attacks.append(dict(value=score, replay=check, decisions=len(plan)))
    lower, upper = -attacks[1]['value'], attacks[0]['value']
    return dict(profile_ev=[ev, -ev], attacks=attacks, value_interval=[lower, upper],
                nashconv=upper-lower, exploitability=(upper-lower)/2)


def save_archive(path, pair, *, denominator=255):
    """Round cumulative probabilities, preserving unit mass. Reprice after loading."""
    if denominator not in (255, 65535):
        raise ValueError('Unsupported precision')
    paths, weights = [], []
    for policy in pair:
        for h, (actions, row) in policy.rows.items():
            paths.extend((len(h), *h, len(actions), *actions))
            cdf = np.rint(row.cumsum(axis=0)*denominator).astype(np.int32)
            weights.append(np.diff(cdf, axis=0, prepend=0).ravel())
    dtype = np.uint8 if denominator == 255 else np.uint16
    np.savez_compressed(path, paths=np.array(paths, dtype=np.int16), weights=np.concatenate(weights).astype(dtype))
    return sha256(Path(path).read_bytes()).hexdigest()


def load_archive(path, game):
    with np.load(path, allow_pickle=False) as file:
        index, weights = file['paths'], file['weights']
    if (index.dtype != np.int16 or weights.dtype not in (np.uint8, np.uint16)
            or index.ndim != 1 or weights.ndim != 1):
        raise ValueError('Invalid policy format')
    p = weights.astype(float)/np.iinfo(weights.dtype).max
    n = len(game.prior)
    rows = [{}, {}]
    offset = pos = 0
    while pos < len(index):
        length = int(index[pos])
        if not 0 <= length <= len(game.bids) or pos+length+1 >= len(index):
            raise ValueError('Invalid history length')
        history = tuple(map(int, index[pos+1:pos+1+length]))
        pos += length+1
        width = int(index[pos])
        if width <= 0 or pos+width >= len(index) or history in rows[length%2]:
            raise ValueError('Invalid action list')
        actions = tuple(map(int, index[pos+1:pos+1+width]))
        pos += width+1
        rows[length%2][history] = actions, p[offset:offset+width*n].reshape(width, n)
        offset += width*n
    if offset != len(p):
        raise ValueError('Extra weights')
    return tuple(Policy(game, seat, data) for seat, data in enumerate(rows))
