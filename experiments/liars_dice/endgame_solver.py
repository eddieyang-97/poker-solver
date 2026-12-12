"""Full-history CFR and exact best-response evaluation on bounded suffixes."""
import numpy as np

from strategic_reply import normalize_positive

MAX_HISTORIES = 512
MAX_PAIR_EDGES = 500_000_000
MAX_NODE_BYTES = 96*1024**2


def suffix_tree(game, history, pairs, iterations):
    paths = [history]
    edges = []
    edge_count = 0
    for public in paths:
        choices = []
        for action in game.actions(public):
            choices.append((action, None if action == -1 else len(paths)))
            if action != -1:
                paths.append((*public, action))
                if len(paths) > MAX_HISTORIES or len(paths)*pairs*24 > MAX_NODE_BYTES:
                    return None
        edges.append(choices)
        edge_count += len(choices)
        if edge_count*pairs*iterations > MAX_PAIR_EDGES:
            return None
    return paths, edges


def conditional_endgame(profile, hand, history, *, iterations=256, tolerance=.02):
    """Solve the remaining original game under the profile-induced public belief."""
    if (type(hand) is not int or not 0 <= hand < profile.n or type(iterations) is not int
            or not 1 <= iterations <= 2048 or not np.isfinite(tolerance) or tolerance <= 0):
        raise ValueError('Invalid Hero hand or endgame budget')
    history = tuple(history)
    hero = len(history) % 2
    opponent, _ = profile._posterior(history, hero)
    hero_prior, _ = profile._posterior(history, 1-hero)
    if opponent is None or hero_prior is None or not hero_prior[hand]:
        return {'status': 'zero_profile_reach', 'strategy': None}
    own_ids, opp_ids = np.flatnonzero(hero_prior), np.flatnonzero(opponent)
    priors = (hero_prior[own_ids], opponent[opp_ids])
    shape = (len(own_ids), len(opp_ids))
    tree = suffix_tree(profile.game, history, shape[0]*shape[1], iterations)
    if tree is None:
        return {'status': 'budget_exceeded', 'strategy': None}
    paths, edges = tree
    seats = [(len(h) % 2) ^ hero for h in paths]
    regrets = [np.zeros((shape[seat], len(row))) for seat, row in zip(seats, edges, strict=True)]
    averages = [np.zeros_like(r) for r in regrets]
    showdown = {}
    claims = {}
    for i, (public, seat) in enumerate(zip(paths, seats, strict=True)):
        if not public:
            continue
        bid = public[-1]
        if bid not in showdown:
            counts = profile.counts[bid]
            total = counts[own_ids, None]+counts[None, opp_ids]
            showdown[bid] = total >= profile.game.bids[bid].quantity
        claims[i] = np.where(showdown[bid] == (seat == 1), 1., -1.)
    values = np.empty((len(paths), *shape))
    scratch = np.empty(shape)

    def reach_and_values(strategies):
        reach = [priors]+[None]*(len(paths)-1)
        for i, (row, seat) in enumerate(zip(edges, seats, strict=True)):
            for a, (_, child) in enumerate(row):
                if child is not None:
                    own = reach[i][seat]*strategies[i][:, a]
                    other = reach[i][1-seat]
                    reach[child] = (own, other) if seat == 0 else (other, own)
        for i in range(len(paths)-1, -1, -1):
            seat = seats[i]
            values[i].fill(0.)
            for a, (_, child) in enumerate(edges[i]):
                payoff = claims[i] if child is None else values[child]
                prob = strategies[i][:, a]
                np.multiply(payoff, prob[:, None] if seat == 0 else prob, out=scratch)
                values[i] += scratch
        return reach

    for k in range(1, iterations+1):
        strategy = [normalize_positive(row) for row in regrets]
        reach = reach_and_values(strategy)
        for i, (row, seat) in enumerate(zip(edges, seats, strict=True)):
            matrix = values[i] if seat == 0 else -values[i].T
            baseline = matrix @ reach[i][1-seat]
            for a, (_, child) in enumerate(row):
                payoff = claims[i] if child is None else values[child]
                matrix = payoff if seat == 0 else -payoff.T
                regrets[i][:, a] += matrix @ reach[i][1-seat] - baseline
            np.maximum(regrets[i], 0., out=regrets[i])
            averages[i] += k * reach[i][seat][:, None] * strategy[i]

    strategy = [normalize_positive(row) for row in averages]
    reach = reach_and_values(strategy)
    br = [None]*len(paths)
    for i in range(len(paths)-1, -1, -1):
        seat = seats[i]
        options = []
        for a, (_, child) in enumerate(edges[i]):
            if child is not None:
                options.append(br[child])
                continue
            current = list(reach[i])
            current[seat] = current[seat]*strategy[i][:, a]
            options.append((claims[i] @ current[1], -current[0] @ claims[i]))
        row0, row1 = (np.asarray(r) for r in zip(*options, strict=True))
        br[i] = (row0.max(axis=0), row1.sum(axis=0)) if seat == 0 else (row0.sum(axis=0), row1.max(axis=0))
    h = int(np.searchsorted(own_ids, hand))
    evs = values[0] @ priors[1]
    value = float(priors[0] @ evs)
    hero_br = float(priors[0] @ br[0][0])
    other_br = float(priors[1] @ br[0][1])
    gap = hero_br + other_br
    regret = float(br[0][0][h]-evs[h])
    if (not np.isfinite((value, gap, regret)).all() or regret < -1e-12
            or value > hero_br+1e-12 or -value > other_br+1e-12):
        raise ArithmeticError('Invalid full-history suffix best response')
    admitted = gap <= tolerance and regret <= tolerance
    return {'status': 'computed' if admitted else 'abstain', 'seat': hero,
            'root_actions': tuple(a for a, _ in edges[0]), 'strategy': strategy[0][h].tolist() if admitted else None,
            'training_strategy': strategy[0][h].tolist(),
            'strategy_value': value, 'nashconv': max(0., gap), 'hero_hand_regret': max(0., regret),
            'hero_best_response_value': hero_br, 'opponent_best_response_value': other_br,
            'public_histories': len(paths), 'iterations': iterations,
            'scope': 'Complete remaining legal game under the stated profile-induced public belief'}
