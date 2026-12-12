"""Verify and read an offline opening audit for the exact loaded profile."""
import json

import numpy as np

MAX_BYTES = 4 * 1024**2


class OpeningAudit:
    def __init__(self, game, report, protocol, policy_sha256):
        if (protocol['policy_sha256'] != policy_sha256 or protocol['audit_rows'] is not True
                or protocol['tolerance'] != .02 or report['history'] != [] or report['seat'] != 0):
            raise ValueError('Opening audit needs the exact loaded model and the declared opening scope')
        self.actions = game.actions(())
        rows = report['private_rows']
        if tuple(report['root_actions']) != self.actions or rows['hand_indices'] != list(range(len(game.hands))):
            raise ValueError('Opening audit has an incompatible hand or action ordering')
        self.probabilities = np.asarray(rows['probabilities'], dtype=float)
        self.regrets = np.asarray(rows['regrets'], dtype=float)
        self.value = float(report['strategy_value'])
        self.upper = float(report['hero_best_response_value'])
        self.lower = float(report['worst_opponent_reply_value'])
        gap = float(report['continuation_nashconv'])
        if (self.probabilities.shape != (len(game.hands), len(self.actions))
                or self.regrets.shape != (len(game.hands),)
                or not np.isfinite(self.probabilities).all() or (self.probabilities < 0).any()
                or not np.allclose(self.probabilities.sum(axis=1), 1., rtol=0, atol=1e-12)
                or not np.isfinite(self.regrets).all() or (self.regrets < 0).any() or (self.regrets > 2+1e-12).any()
                or not np.isfinite((self.value, self.upper, self.lower, gap)).all()
                or not -1-1e-12 <= self.lower <= self.value+1e-12 <= self.upper+2e-12 <= 1+3e-12
                or gap < 0 or abs(gap-max(0., self.upper-self.lower)) > 1e-12):
            raise ValueError('Invalid opening audit probabilities or values')
        self.gap = gap
        self.blocks = report['blocks']
        if type(self.blocks) is not int or not 1 <= self.blocks <= 120000:
            raise ValueError('Invalid opening audit block count')

    @classmethod
    def load(cls, game, path, policy_sha256):
        protocol_path = path.with_name('continuation-protocol.json')
        try:
            if path.stat().st_size > MAX_BYTES or protocol_path.stat().st_size > MAX_BYTES:
                raise ValueError('Opening audit exceeds the file size limit')
            return cls(game, json.loads(path.read_bytes()), json.loads(protocol_path.read_bytes()), policy_sha256)
        except (KeyError, TypeError) as error:
            raise ValueError('Invalid opening audit format') from error

    def choose(self, hand):
        regret = float(self.regrets[hand])
        admitted = self.gap <= .02 and regret <= .02
        return {'status': 'computed' if admitted else 'abstain', 'seat': 0,
                'root_actions': self.actions, 'strategy': self.probabilities[hand].tolist() if admitted else None,
                'strategy_value': self.value, 'continuation_nashconv': self.gap, 'hero_hand_regret': regret,
                'hero_best_response_value': self.upper, 'worst_opponent_reply_value': self.lower,
                'scope': 'Offline opening audit with every legal bid and reply and fixed continuation.',
                'blocks': self.blocks, 'precomputed': True}
