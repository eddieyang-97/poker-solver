"""Verify and read an offline decision audit for the exact loaded profile."""
import json

import numpy as np

MAX_BYTES = 4 * 1024**2


class DecisionAudit:
    def __init__(self, game, report, protocol, policy_sha256, profile):
        self.history = tuple(report["history"])
        self.seat = len(self.history) % 2
        if (protocol['policy_sha256'] != policy_sha256 or protocol['audit_rows'] is not True
                or protocol['tolerance'] != .02 or report['seat'] != self.seat):
            raise ValueError('Decision audit needs the exact loaded model and the declared decision scope')
        if self.history:
            if profile is None:
                raise ValueError('A non-opening audit requires the policy for history validation')
            mass, _ = profile._posterior(self.history, 1-self.seat)
            opponent, _ = profile._posterior(self.history, self.seat)
            if mass is None or opponent is None:
                raise ValueError('No model support for this history')
            supported = np.flatnonzero(mass).tolist()
        else:
            supported = list(range(len(game.hands)))
        if not self.history:
            mass = np.asarray(game.prior)
        self.index = {hand: i for i, hand in enumerate(supported)}
        self.actions = game.actions(self.history)
        rows = report['private_rows']
        if tuple(report['root_actions']) != self.actions or rows['hand_indices'] != supported:
            raise ValueError('Decision audit has an incompatible hand or action ordering')
        self.probabilities = np.asarray(rows['probabilities'], dtype=float)
        self.regrets = np.asarray(rows['regrets'], dtype=float)
        self.value = float(report['strategy_value'])
        self.upper = float(report['hero_best_response_value'])
        self.lower = float(report['worst_opponent_reply_value'])
        gap = float(report['continuation_nashconv'])
        if (self.probabilities.shape != (len(supported), len(self.actions))
                or self.regrets.shape != (len(supported),)
                or not np.isfinite(self.probabilities).all() or (self.probabilities < 0).any()
                or not np.allclose(self.probabilities.sum(axis=1), 1., rtol=0, atol=1e-12)
                or not np.isfinite(self.regrets).all() or (self.regrets < 0).any() or (self.regrets > 2+1e-12).any()
                or not np.isfinite((self.value, self.upper, self.lower, gap)).all()
                or not -1-1e-12 <= self.lower <= self.value+1e-12 <= self.upper+2e-12 <= 1+3e-12
                or gap < 0 or abs(gap-max(0., self.upper-self.lower)) > 1e-12):
            raise ValueError('Invalid decision audit probabilities or values')
        if abs(float(mass[supported] @ self.regrets) - (self.upper-self.value)) > 1e-10:
            raise ValueError('Private regrets disagree with the public best response')
        self.gap = gap
        self.blocks = report['blocks']
        if type(self.blocks) is not int or not 1 <= self.blocks <= 120000:
            raise ValueError('Invalid decision audit block count')

    @classmethod
    def load(cls, game, path, policy_sha256, profile=None):
        protocol_path = path.with_name('continuation-protocol.json')
        try:
            if path.stat().st_size > MAX_BYTES or protocol_path.stat().st_size > MAX_BYTES:
                raise ValueError('Decision audit exceeds the file size limit')
            return cls(game, json.loads(path.read_bytes()), json.loads(protocol_path.read_bytes()), policy_sha256, profile)
        except (KeyError, TypeError) as error:
            raise ValueError('Invalid decision audit format') from error

    def choose(self, hand):
        if hand not in self.index:
            return {'status': 'zero_profile_reach', 'strategy': None}
        hand = self.index[hand]
        regret = float(self.regrets[hand])
        admitted = self.gap <= .02 and regret <= .02
        return {'status': 'computed' if admitted else 'abstain', 'seat': self.seat,
                'root_actions': self.actions, 'strategy': self.probabilities[hand].tolist() if admitted else None,
                'strategy_value': self.value, 'continuation_nashconv': self.gap, 'hero_hand_regret': regret,
                'hero_best_response_value': self.upper, 'worst_opponent_reply_value': self.lower,
                'scope': 'Offline decision audit with every legal bid and reply and fixed continuation.',
                'blocks': self.blocks, 'precomputed': True}


class OpeningAudit(DecisionAudit):
    def __init__(self, game, report, protocol, policy_sha256, profile=None):
        if report['history'] != []:
            raise ValueError('Expected an opening audit')
        super().__init__(game, report, protocol, policy_sha256, profile)
