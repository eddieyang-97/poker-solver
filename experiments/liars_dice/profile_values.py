"""Exact action values for an explicitly selected pair of one-bid policies."""
from math import exp, log

import numpy as np

from fixed_strategy import PublicGraph
from recall_training import RecallPolicy


class ProfileValues:
    """Evaluate fixed continuation while conditioning on the complete bid history."""

    def __init__(self, game, policies):
        if len(policies) != 2 or any(
                not isinstance(policy, RecallPolicy) or policy.game is not game
                or type(policy.layout.graph) is not PublicGraph or policy.layout.graph.recall != 1
                for policy in policies):
            raise ValueError('Two validated one-bid policies on the same game are required')
        self.game = game
        self.n = len(game.hands)
        self.graph = policies[0].layout.graph
        self.counts = np.asarray(game.counts, dtype=np.int16).T
        self.log_prior = np.log(np.asarray(game.prior))
        self.rows = []
        for i, (seat, _) in enumerate(self.graph.keys):
            policy = policies[seat]
            if policy.layout.graph.keys[i] != self.graph.keys[i]:
                raise ValueError('Incompatible policy graph')
            start, stop = policy.layout.offsets[i:i+2]
            self.rows.append(policy.data[start:stop].reshape(self.n, -1))

    def _node(self, seat, history):
        return self.graph.index[self.graph.key(seat, history)]

    def _posterior(self, history, hero):
        log_mass = self.log_prior.copy()
        for i, action in enumerate(history):
            prefix = history[:i]
            legal = self.game.actions(prefix)
            if type(action) is not int or action < 0 or action not in legal:
                raise ValueError(f'Illegal bid at history index {i}')
            seat = i % 2
            if seat != hero:
                node = self._node(seat, prefix)
                probs = self.rows[node][:, legal.index(action)]
                with np.errstate(divide='ignore'):
                    log_mass += np.log(probs)
        shift = float(log_mass.max())
        if not np.isfinite(shift):
            return None, None
        mass = np.exp(log_mass-shift)
        total = float(mass.sum())
        return mass/total, shift+log(total)

    def analyze(self, hand, history):
        """Return one-action-deviation EVs in win/loss units, with fixed follow-up."""
        if type(hand) is not int or not 0 <= hand < self.n:
            raise ValueError('An exact Hero hand index is required')
        history = tuple(history)
        hero = len(history) % 2
        posterior, log_support = self._posterior(history, hero)
        node = self._node(hero, history)
        actions = self.graph.actions[node]
        if posterior is None:
            return {'status': 'zero_model_support', 'seat': hero, 'actions': actions, 'values': None}

        opponent = np.flatnonzero(posterior > 0)
        mass = posterior[opponent]
        cards = self.counts[:, opponent] + self.counts[:, hand, None]
        values = np.zeros((len(self.rows), len(opponent)))
        root_choices = None
        for current in range(len(self.rows)-1, node-1, -1):
            seat, prefix = self.graph.keys[current]
            children = self.graph.children[current]
            choices = values[[0 if child is None else child for child in children]]
            if prefix:
                bid = prefix[-1]
                truth = cards[bid] >= self.game.bids[bid].quantity
                choices[0] = np.where(truth == (seat != hero), 1., -1.)
            if seat == hero:
                values[current] = self.rows[current][hand] @ choices
            else:
                values[current] = np.einsum('ij,ji->i', self.rows[current][opponent], choices)
            if current == node:
                root_choices = choices @ mass

        if not np.isfinite(root_choices).all() or (np.abs(root_choices) > 1 + 1e-12).any():
            raise ArithmeticError('Invalid fixed-profile expected utility')
        profile_value = float(values[node] @ mass)
        best = float(root_choices.max())
        return {'status': 'ok', 'seat': hero, 'actions': actions, 'values': root_choices.tolist(),
                'profile_value': profile_value,
                'best_one_action_deviation': [a for a, v in zip(actions, root_choices, strict=True)
                                              if best-v <= 1e-12],
                'posterior_hand_types': int(len(opponent)), 'opponent_history_log_mass': log_support,
                'opponent_history_mass': exp(log_support),
                'assumption': 'Both seats follow the stated fixed profile after the evaluated action'}
