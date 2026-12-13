"""Train openings jointly with the opener's next move against two hidden decisions."""
import numpy as np

from prefix_bounds import claim
from strategic_reply import normalize_positive
from train_menus import selected_raises


class ThirdDecision:
    """Exact response in the training menu. Audit all opposing moves separately."""

    def __init__(self, profile, values, openings, width=8, limit=5, reply_cap=14):
        game = profile.game
        if (not openings or len(set(openings)) != len(openings)
                or not set(openings) <= set(game.actions(())) or not 1 <= width <= 16):
            raise ValueError('Invalid opening or counterbid menu')
        self.openings = tuple(openings)
        self.prior = np.asarray(game.prior)
        self.calls = {b: claim(profile, b) for b in range(len(game.bids))}
        self.after = {}
        self.menus = {}
        self.groups = {}
        self.replies = [game.actions((a,)) for a in openings]
        for i, replies in enumerate(self.replies):
            for j, b in enumerate(replies[1:], 1):
                if game.bids[b].quantity > limit:
                    continue  # Seat zero always challenges here.
                legal = game.actions((b,))
                original = profile.rows[profile._node(0, (b,))]
                columns = selected_raises(game, b, original, 'mixed')[:width-1]
                menu = [-1]+[legal[k] for k in columns]
                self.menus[i, j] = menu
                for k, c in enumerate(menu[1:], 1):
                    self.groups.setdefault(c, []).append((i, j, k))
                    for d in game.actions((c,))[1:]:
                        self.after[d] = values[profile._node(0, (d,))]
        self.follow = {c: [d for d in game.actions((c,))[1:] if game.bids[d].quantity <= reply_cap]
                       for c in self.groups}

    def attack(self, opening, rows):
        # Values and gradients in seat-one utility, rows indexed by seat-zero hand.
        mass = opening.T*self.prior
        scores = []
        for i, replies in enumerate(self.replies):
            score = [-self.calls[self.openings[i]] @ mass[i]]
            for j, b in enumerate(replies[1:], 1):
                weight = mass[i]*rows[i, j][:, 0] if (i, j) in rows else mass[i]
                score.append(self.calls[b] @ weight)
            scores.append(np.asarray(score))
        choices = {}
        for c, branches in self.groups.items():
            weights = np.array([mass[i]*rows[i, j][:, k] for i, j, k in branches])
            best = weights @ -self.calls[c].T
            chosen = np.full(best.shape, -1, dtype=np.int32)
            for d in self.follow[c]:
                candidate = weights @ self.after[d].T
                chosen[candidate > best] = d
                np.maximum(best, candidate, out=best)
            for key, payoff, actions in zip(branches, best, chosen, strict=True):
                i, j, _ = key
                scores[i][j] += payoff
                choices[key] = actions

        gradient = np.zeros_like(opening)
        counter = {key: np.zeros_like(row) for key, row in rows.items()}
        value = 0.
        for i, score in enumerate(scores):
            first = score.argmax(axis=0)
            value += self.prior @ score.max(axis=0)
            for j in np.unique(first):
                hands = np.flatnonzero(first == j)
                if j == 0:
                    gradient[:, i] -= self.prior[hands] @ self.calls[self.openings[i]][hands]
                    continue
                b = self.replies[i][j]
                call = self.prior[hands] @ self.calls[b][hands]
                if (i, j) not in rows:
                    gradient[:, i] += call
                    continue
                g = counter[i, j]
                g[:, 0] = call
                for k, c in enumerate(self.menus[i, j][1:], 1):
                    selected = choices[i, j, k]
                    for d in np.unique(selected[hands]):
                        active = hands[selected[hands] == d]
                        matrix = -self.calls[c] if d == -1 else self.after[d]
                        g[:, k] += self.prior[active] @ matrix[active]
                gradient[:, i] += (g*rows[i, j]).sum(axis=1)
        if not np.isfinite(value) or abs(value-self.prior @ (opening*gradient).sum(axis=1)) > 1e-11:
            raise ArithmeticError('Two-decision response replay mismatch')
        return float(value), gradient, counter

    def train(self, steps):
        if steps < 1:
            raise ValueError('Positive steps required')
        regret = np.zeros((len(self.prior), len(self.openings)))
        regrets = {key: np.zeros((len(self.prior), len(menu))) for key, menu in self.menus.items()}
        total = np.zeros_like(regret)
        joint = {key: np.zeros_like(row) for key, row in regrets.items()}
        trace = []
        best = np.inf
        for step in range(1, steps+1):
            opening = normalize_positive(regret)
            rows = {key: normalize_positive(row) for key, row in regrets.items()}
            value, gradient, counter = self.attack(opening, rows)
            if value < best:
                best, incumbent, selected = value, (opening, rows), step
            total += step*opening
            regret += (opening*gradient).sum(axis=1, keepdims=True)-gradient
            np.maximum(regret, 0., out=regret)
            for key, row in rows.items():
                # Counterfactual regret omits own reach. Averaging needs it.
                joint[key] += step*opening[:, key[0], None]*row
                g = counter[key]
                regrets[key] += (row*g).sum(axis=1, keepdims=True)-g
                np.maximum(regrets[key], 0., out=regrets[key])
            if step & (step-1) == 0 or step == steps:
                average = normalize_positive(total), {k: normalize_positive(v) for k, v in joint.items()}
                averaged = self.attack(*average)[0]
                if averaged < best:
                    best, incumbent, selected = averaged, average, -step
                trace.append(dict(step=step, latest=value, average=averaged, objective=best, selected=selected))
                print(trace[-1], flush=True)
        return incumbent[0], incumbent[1], trace
