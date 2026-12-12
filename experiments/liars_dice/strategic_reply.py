"""Solve and audit a two-ply public subgame with fixed-policy continuation.

The initial action and the other seat's reply are strategic. All later
actions follow a supplied profile. The audit admits every legal move at
both strategic turns, with fixed-profile fallback after omitted first bids.
"""
import numpy as np

from native_reply import train_reply
from profile_values import ProfileValues

MAX_TABLE_BYTES = 160 * 1024**2


def normalize_positive(rows):
    positive = np.maximum(rows, 0.)
    mass = positive.sum(axis=1, keepdims=True)
    return np.divide(positive, mass, out=np.full_like(positive, 1/rows.shape[1]), where=mass > 0)


def actions_by_score(actions, scores, cap):
    chosen = set(sorted(actions, key=lambda a: (-scores[a], a))[:cap])
    if -1 in actions and -1 not in chosen:
        chosen.remove(min(chosen, key=lambda a: (scores[a], -a)))
        chosen.add(-1)
    return tuple(a for a in actions if a in chosen)


def solve_menu(root_payoffs, p, q, iterations):
    """Full-chance CFR+ on a fixed set of strategic actions in each information set."""
    regrets = np.zeros((len(p), len(root_payoffs)))
    replies = [None if a.ndim == 2 else np.zeros((len(q), len(a))) for a in root_payoffs]
    accumulated = np.zeros_like(regrets)
    accumulated_replies = [None if r is None else np.zeros_like(r) for r in replies]
    challenge = {i: a @ q for i, a in enumerate(root_payoffs) if a.ndim == 2}
    values = np.empty_like(regrets)
    scale = iterations*(iterations+1)/2
    for step in range(1, iterations+1):
        first = normalize_positive(regrets)
        for i, (payoffs, reply) in enumerate(zip(root_payoffs, replies, strict=True)):
            if reply is None:
                values[:, i] = challenge[i]
                continue
            second = normalize_positive(reply)
            values[:, i] = np.einsum('bij,jb,j->i', payoffs, second, q, optimize=False)
            opponent_values = np.einsum('bij,i->jb', payoffs, p*first[:, i], optimize=False)
            reply += (second*opponent_values).sum(axis=1, keepdims=True)-opponent_values
            np.maximum(reply, 0., out=reply)
            accumulated_replies[i] += step*second
        regrets += values-(first*values).sum(axis=1, keepdims=True)
        np.maximum(regrets, 0., out=regrets)
        accumulated += step*first
    return accumulated/scale, [None if r is None else r/scale for r in accumulated_replies]


def refine_rows(first, values, tolerance):
    """Move just enough mass to a best action to reach 95% of the hand limit."""
    best = values.argmax(axis=1)
    regret = values.max(axis=1) - (first*values).sum(axis=1)
    changed = np.flatnonzero(regret > tolerance)
    fraction = 1 - .95*tolerance/regret[changed]
    refined = first.copy()
    refined[changed] *= 1 - fraction[:, None]
    refined[changed, best[changed]] += fraction
    return refined, changed


class StrategicReply:
    def __init__(self, game, policies):
        self.profile = ProfileValues(game, policies)
        self.game = game

    def analyze(self, hand, history, *, menu=12, replies=12, iterations=192, rounds=4, tolerance=.02,
                library=None, blocks=8192, seed=490241, clip=False, audit_rows=False, sampling_mix=0., focus_hand=False, guaranteed_checks=False, refine=False):
        if (type(hand) is not int or not 0 <= hand < self.profile.n
                or any(type(x) is not int for x in (menu, replies, iterations, rounds))
                or not 1 <= menu <= 12 or not 1 <= replies <= 12 or not 1 <= iterations <= 2048
                or not 1 <= rounds <= 8 or not np.isfinite(tolerance) or tolerance <= 0
                or type(blocks) is not int or not 1 <= blocks <= 120000 or type(seed) is not int or type(clip) is not bool or type(audit_rows) is not bool
                or not 0 <= sampling_mix < 1 or type(focus_hand) is not bool or type(guaranteed_checks) is not bool):
            raise ValueError('Invalid Hero hand or continuation budget')
        history = tuple(history)
        hero = len(history) % 2
        opponent_mass, _ = self.profile._posterior(history, hero)
        hero_mass, _ = self.profile._posterior(history, 1-hero)
        if opponent_mass is None or hero_mass is None or not hero_mass[hand]:
            return {'status': 'zero_profile_reach', 'strategy': None}

        hero_hands, opponent_hands = np.flatnonzero(hero_mass), np.flatnonzero(opponent_mass)
        p, q = hero_mass[hero_hands], opponent_mass[opponent_hands]
        hand_index = int(np.searchsorted(hero_hands, hand))
        profile = self.profile
        graph = profile.graph
        node = profile._node(hero, history)
        shape = (len(hero_hands), len(opponent_hands))
        table_bytes = (len(graph.keys)-node) * shape[0] * shape[1] * 8
        if table_bytes > MAX_TABLE_BYTES:
            return {'status': 'budget_exceeded', 'strategy': None}
        table = np.zeros((len(graph.keys)-node, *shape))
        scratch = np.empty(shape)
        terminal = {}

        def claim(bid):
            if bid not in terminal:
                counts = profile.counts[bid]
                total = counts[hero_hands, None] + counts[None, opponent_hands]
                terminal[bid] = np.where(total >= self.game.bids[bid].quantity, np.int8(1), np.int8(-1))
            return terminal[bid]

        for i in range(len(graph.keys)-1, node-1, -1):
            seat, previous = graph.keys[i]
            rows = profile.rows[i][hero_hands if seat == hero else opponent_hands]
            for edge, child in enumerate(graph.children[i]):
                value = (-claim(previous[-1]) if seat == hero else claim(previous[-1])) if child is None else table[child-node]
                prob = rows[:, edge]
                np.multiply(value, prob[:, None] if seat == hero else prob, out=scratch)
                table[i-node] += scratch

        root_choices = graph.actions[node]

        def continuation(action):
            return -claim(history[-1]) if action == -1 else table[profile._node(1-hero, (action,))-node]

        base = {a: continuation(a) @ q for a in root_choices}
        root_profile = table[0] @ q
        incentives = {a: float(p @ np.maximum(base[a]-root_profile, 0.)) for a in root_choices}
        active = actions_by_score(root_choices, incentives, min(menu, 4) if rounds > 1 else menu)
        reply_sets = {}

        def reply_value(action, reply):
            return claim(action) if reply == -1 else table[profile._node(hero, (reply,))-node]

        def expand(current, legal, gains, limit):
            add = sorted((a for a in legal if a not in current and gains[a] > 1e-12),
                         key=lambda a: (-gains[a], a))[:min(3, limit-len(current))]
            return tuple(a for a in legal if a in current or a in add)

        work = 0
        if library is not None:
            legal = {a: self.game.actions((a,)) for a in root_choices if a >= 0}

            def cutoff_id(action, reply):
                if reply >= 0:
                    return profile._node(hero, (reply,))-node
                return -(history[-1] if action == -1 else action)-1

            blueprint = {-1: profile.rows[node][hero_hands]}
            for a in legal:
                blueprint[a] = profile.rows[profile._node(1-hero, (a,))][opponent_hands]
            counts = np.ascontiguousarray(np.column_stack((profile.counts[:, hero_hands],
                                                          profile.counts[:, opponent_hands])), dtype=np.int32)
            quantities = np.asarray([b.quantity for b in self.game.bids], dtype=np.int32)
            first, second = train_reply(library, table, root_choices, legal, cutoff_id, counts,
                                        quantities, (p, q), blueprint, blocks, seed, clip=clip,
                                        sampling_mix=sampling_mix, focus=hand_index if focus_hand else None,
                                        guaranteed_checks=guaranteed_checks)
            values = np.empty_like(first)
            lower = 0.
            for i, (a, response) in enumerate(zip(root_choices, second, strict=True)):
                weights = p*first[:, i]
                if a == -1:
                    values[:, i] = base[a]
                    lower += float(weights @ base[a])
                    continue
                best_reply = np.full(len(q), np.inf)
                values[:, i] = 0.
                for j, b in enumerate(legal[a]):
                    payoff = reply_value(a, b)
                    values[:, i] += payoff @ (q*response[:, j])
                    np.minimum(best_reply, weights @ payoff, out=best_reply)
                lower += float(best_reply @ q)
            original_lower = lower
            changed = []
            if refine:
                first, changed = refine_rows(first, values, tolerance)
                # The reply policy is held fixed for Hero EVs. Its best deviation
                # depends on every modified bid reach and must be recomputed.
                lower = 0.
                for i, action in enumerate(root_choices):
                    weights = p*first[:, i]
                    if action == -1:
                        lower += float(weights @ base[action])
                    elif weights.any():
                        worst = np.minimum.reduce([weights @ reply_value(action, b) for b in legal[action]])
                        lower += float(worst @ q)
            realized = (values*first).sum(axis=1)
            best = values.max(axis=1)
            value = float(p @ realized)
            upper = float(p @ best)
            gap = upper-lower
            hand_regret = float(best[hand_index]-realized[hand_index])
            if (not np.isfinite((value, upper, lower, gap, hand_regret)).all()
                    or lower > value + 1e-12 or value > upper + 1e-12 or hand_regret < -1e-12):
                raise ArithmeticError('Invalid full-action strategic continuation audit')
            admitted = gap <= tolerance and hand_regret <= tolerance
            output = {'status': 'computed' if admitted else 'abstain', 'seat': hero, 'blocks': blocks,
                    'root_actions': root_choices, 'training_actions': root_choices,
                    'trained_replies': legal, 'training_strategy': first[hand_index].tolist(),
                    'strategy': first[hand_index].tolist() if admitted else None,
                    'strategy_value': value, 'hero_best_response_value': upper,
                    'worst_opponent_reply_value': lower, 'continuation_nashconv': max(0., gap),
                    'hero_hand_regret': max(0., hand_regret), 'hand_action_ev': values[hand_index].tolist(),
                    'profile_action_ev': [float(base[a][hand_index]) for a in root_choices],
                    'table_bytes': table_bytes, 'sampled_regret_clipping': clip,
                    'sampling_mix': sampling_mix, 'focused_hand_sampling': focus_hand,
                    'guaranteed_checks': guaranteed_checks,
                    'scope': 'Full legal single-reply game with fixed continuation'}

            if refine:
                output['refined_hands'] = hero_hands[changed].tolist()
                output['original_worst_opponent_reply_value'] = original_lower
            if audit_rows:
                output['private_rows'] = {'hand_indices': hero_hands.tolist(), 'probabilities': first.tolist(),
                                          'regrets': np.maximum(0., best-realized).tolist()}
            return output

        for round_index in range(rounds):
            for action in active:
                if action == -1 or action in reply_sets:
                    continue
                replies_here = self.game.actions((action,))
                weights = p*profile.rows[node][hero_hands, root_choices.index(action)]
                if not weights.any():
                    weights = p
                scores = {r: -float(weights @ reply_value(action, r) @ q) for r in replies_here}
                reply_sets[action] = actions_by_score(replies_here, scores, min(replies, 4) if rounds > 1 else replies)
            update_cells = sum(1 if a == -1 else len(reply_sets[a]) for a in active)*iterations*shape[0]*shape[1]
            if work+update_cells > 2_000_000_000:
                if round_index == 0:
                    return {'status': 'budget_exceeded', 'strategy': None}
                break
            work += update_cells
            trained, trained_replies = active, reply_sets.copy()
            payoffs = [continuation(a) if a == -1 else np.asarray([reply_value(a, r) for r in reply_sets[a]])
                       for a in active]
            first, second = solve_menu(payoffs, p, q, iterations)
            root_values = base.copy()
            worst_reply_value = restricted_reply_value = 0.
            for i, (a, array, reply) in enumerate(zip(active, payoffs, second, strict=True)):
                weights = p*first[:, i]
                if reply is None:
                    fixed = float(weights @ root_values[a])
                    worst_reply_value += fixed
                    restricted_reply_value += fixed
                    continue
                root_values[a] = np.einsum('bij,jb,j->i', array, reply, q, optimize=False)
                legal = self.game.actions((a,))
                q_values = {r: weights @ reply_value(a, r) for r in legal}
                restricted = np.min([q_values[r] for r in trained_replies[a]], axis=0)
                worst = np.min(list(q_values.values()), axis=0)
                worst_reply_value += float(worst @ q)
                restricted_reply_value += float(restricted @ q)
                gains = {r: float(np.maximum(restricted-q_values[r], 0.) @ q) for r in legal}
                reply_sets[a] = expand(trained_replies[a], legal, gains, replies)

            best = np.max(list(root_values.values()), axis=0)
            first_values = np.column_stack([root_values[a] for a in active])
            realized = (first_values*first).sum(axis=1)
            value = float(p @ realized)
            br_value = float(p @ best)
            restricted_best = first_values.max(axis=1)
            restricted_br = float(p @ restricted_best)
            gap = br_value-worst_reply_value
            hand_regret = float(best[hand_index]-realized[hand_index])
            if (not np.isfinite((value, br_value, worst_reply_value, gap, hand_regret)).all()
                    or worst_reply_value > value + 1e-12 or value > br_value + 1e-12 or hand_regret < -1e-12):
                raise ArithmeticError('Invalid strategic continuation audit')
            admitted = gap <= tolerance and hand_regret <= tolerance
            gains = {a: float(p @ np.maximum(root_values[a]-restricted_best, 0.)) for a in root_choices}
            active = expand(trained, root_choices, gains, menu)
            if admitted or (active == trained and reply_sets == trained_replies):
                break

        return {
            'status': 'computed' if admitted else 'abstain', 'seat': hero,
            'root_actions': root_choices, 'training_actions': trained,
            'trained_replies': trained_replies, 'iterations_per_round': iterations, 'pair_updates': work,
            'training_strategy': first[hand_index].tolist(),
            'strategy': first[hand_index].tolist() if admitted else None,
            'strategy_value': value, 'hero_best_response_value': br_value,
            'worst_opponent_reply_value': worst_reply_value,
            'continuation_nashconv': max(0., gap), 'hero_hand_regret': max(0., hand_regret),
            'hand_action_ev': [float(root_values[a][hand_index]) for a in root_choices],
            'profile_action_ev': [float(base[a][hand_index]) for a in root_choices],
            'restricted_nashconv': max(0., restricted_br-restricted_reply_value),
            'omitted_hero_gain': max(0., br_value-restricted_br),
            'omitted_opponent_gain': max(0., restricted_reply_value-worst_reply_value),
            'table_bytes': table_bytes,
            'scope': 'One strategic reply with fixed continuation. The audit includes all legal bids and replies.',
        }
