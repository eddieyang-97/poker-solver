"""Train seat one's first replies against two optimizing seat-zero decisions."""
import numpy as np

from prefix_bounds import claim
from strategic_reply import normalize_positive


class Defense:
    """Exact opening attack versus regret matching over restricted defender replies.

    Every opener hand may instead take its best two-decision payoff outside
    the training set. Non-selected openings keep their original defense.
    """
    def __init__(self, profile, fixed, original, baseline_scores, openings, width):
        game = profile.game
        root = game.actions(())
        self.profile = profile
        self.prior = np.asarray(game.prior)
        if not openings or len(set(openings)) != len(openings) or not set(openings) <= set(root) or width < 1:
            raise ValueError('Invalid defense menu')
        self.openings = tuple(openings)
        self.original = original
        outside = [i for i, bid in enumerate(root) if bid not in openings]
        self.outside = baseline_scores[:, outside].max(axis=1) if outside else -np.ones(profile.n)
        self.menus = []
        self.challenges = []
        self.branches = []
        for i, bid in enumerate(openings):
            legal = game.actions((bid,))
            ranking = np.argsort(-(self.prior @ original[bid][:, 1:]), kind='stable')
            menu = [-1] + [legal[k+1] for k in ranking[:width-1]]
            self.menus.append(menu)
            self.challenges.append(claim(profile, bid))
            for j, b in enumerate(menu[1:], 1):
                self.branches.append((i, j, b))
        self.challenges = np.asarray(self.challenges)
        self.calls = {b: -claim(profile, b) for _, _, b in self.branches}
        self.raises = {}
        for k, (_, _, b) in enumerate(self.branches):
            for action in game.actions((b,))[1:]:
                self.raises.setdefault(action, []).append(k)
        self.after = {c: fixed[profile._node(1, (c,))] for c in self.raises}

    def attack(self, strategy):
        # Return the value and a supporting linear payoff for this pure
        # attacker plan. It can depend on the public reply and own hand.
        n = self.profile.n
        gradients = [np.empty_like(row) for row in strategy]
        payoffs = np.empty((len(strategy), n))
        choices = {}
        for i, row in enumerate(strategy):
            payoffs[i] = self.challenges[i] @ (self.prior*row[:, 0])
        # A raise has the same continuation in every branch where it is
        # legal. Batch those products without pooling the rows' beliefs.
        mass = np.asarray([self.prior*strategy[i][:, j] for i, j, _ in self.branches])
        best = np.empty((len(self.branches), n))
        chosen = np.full(best.shape, -1, dtype=np.int32)
        for k, (_, _, b) in enumerate(self.branches):
            best[k] = self.calls[b] @ mass[k]
        for c, indices in self.raises.items():
            candidate = mass[indices] @ self.after[c].T
            improved = candidate > best[indices]
            chosen[indices] = np.where(improved, c, chosen[indices])
            np.maximum(candidate, best[indices], out=candidate)
            best[indices] = candidate
        for k, (i, j, _) in enumerate(self.branches):
            payoffs[i] += best[k]
            choices[i, j] = chosen[k]
        first = payoffs.argmax(axis=0)
        best = payoffs.max(axis=0)
        outside = best < self.outside
        first[outside] = -1
        constant = float(self.prior[outside] @ self.outside[outside])
        for i, grad in enumerate(gradients):
            active = np.flatnonzero(first == i)
            grad[:, 0] = self.prior[active] @ self.challenges[i, active]
            for j, b in enumerate(self.menus[i][1:], 1):
                selected = choices[i, j]
                grad[:, j] = 0.
                for c in np.unique(selected[active]):
                    hands = active[selected[active] == c]
                    matrix = self.calls[b] if c == -1 else self.after[c]
                    grad[:, j] += self.prior[hands] @ matrix[hands]
        upper = float(self.prior @ np.maximum(best, self.outside))
        replay = constant + sum(self.prior @ (g*x).sum(axis=1) for g, x in zip(gradients, strategy, strict=True))
        if not np.isfinite(upper) or abs(upper-replay) > 1e-11:
            raise ArithmeticError('Pure attack replay mismatch')
        return upper, gradients, constant

    def train(self, steps):
        if steps < 1:
            raise ValueError('Positive training steps required')
        regret = [np.zeros((self.profile.n, len(menu))) for menu in self.menus]
        cumulative = [np.zeros_like(row) for row in regret]
        constant = 0.
        best = np.inf
        trace = []
        for step in range(1, steps+1):
            policy = [normalize_positive(row) for row in regret]
            upper, gradients, offset = self.attack(policy)
            if upper < best:
                best, incumbent, selected = upper, policy, step
            constant += step*offset
            for x, grad, total, row in zip(policy, gradients, cumulative, regret, strict=True):
                total += step*grad
                row += (grad*x).sum(axis=1, keepdims=True)-grad
                np.maximum(row, 0., out=row)
            lower = (constant+sum(self.prior @ g.min(axis=1) for g in cumulative))/(step*(step+1)/2)
            if lower > best+1e-11:
                raise ArithmeticError('Reversed restricted game bounds')
            if step & (step-1) == 0 or step == steps:
                trace.append(dict(step=step, lower=float(lower), upper=best, selected=selected))
        result = self.original.copy()
        for bid, menu, x in zip(self.openings, self.menus, incumbent, strict=True):
            legal = self.profile.game.actions((bid,))
            row = np.zeros_like(self.original[bid])
            row[:, [legal.index(b) for b in menu]] = x
            result[bid] = row
        return result, trace
