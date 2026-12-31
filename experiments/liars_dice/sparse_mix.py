"""Price one legal attack against every mixture in a family of frozen policies."""
import numpy as np

from sparse_audit import Policy, best_response, replay


def mix(policies, weights):
    """Realization-equivalent strategy for a private draw before the deal."""
    game, seat = policies[0].game, policies[0].seat
    if (any(p.game is not game or p.seat != seat for p in policies)
            or len(weights) != len(policies) or not all(w > 0 for w in weights)
            or abs(sum(weights)-1) > 1e-12):
        raise ValueError('Invalid policy mixture')
    rows, reaches = {}, {}
    histories = set().union(*(p.rows for p in policies))
    # Only this player's own preceding choices enter its realization.
    for h in sorted(histories, key=lambda h: (len(h), h)):
        actions = tuple(sorted({a for p in policies for a in p.rows.get(h, p.fallback)[0]}))
        joint = np.zeros((len(actions), len(game.prior)))
        for i, (p, w) in enumerate(zip(policies, weights, strict=True)):
            if len(h) < 2:
                mass = np.full(len(game.prior), w)
            else:
                prev, prob = p.rows.get(h[:-2], p.fallback)
                if h[-2] not in prev or (h[:-2], i) not in reaches:
                    continue
                mass = reaches[h[:-2], i]*prob[prev.index(h[-2])]
            reaches[h, i] = mass
            moves, policy = p.rows.get(h, p.fallback)
            for a, row in zip(moves, policy, strict=True):
                joint[actions.index(a)] += mass*row
        total = joint.sum(axis=0)
        joint[0, total == 0] = 1.
        rows[h] = actions, joint/np.where(total > 0, total, 1.)
    return Policy(game, seat, rows)


def witness(policies, weights):
    target = mix(policies, weights)
    plan = {}
    score = best_response(target, plan=plan)
    attacker = 1-target.seat
    # replay uses only the defended seat's policy when given a pure attack.
    parts = [replay((p, p), plan, attacker)*(1 if attacker == 0 else -1) for p in policies]
    if abs(np.dot(weights, parts)-score) > 1e-10:
        raise ArithmeticError('Realization mixture disagrees with component replays')
    return dict(weights=weights, attack=score, replays=parts, mixture_floor=min(parts))
