"""Independently price each offline first strategy against the best legal reply."""
import json
from pathlib import Path

import numpy as np

from game import Game
from opening_audit import DecisionAudit
from profile_values import ProfileValues
from run_profile_response import GreedyResponse
from solve_round import load_policy


def replay(profile, audit, response):
    history = audit.history
    hero = audit.seat
    p, _ = profile._posterior(history, 1-hero)
    q, _ = profile._posterior(history, hero)
    graph = profile.graph
    node = profile._node(hero, history)
    total = 0.
    for column, child in enumerate(graph.children[node]):
        reach = np.zeros_like(p)
        hands = list(audit.index)
        reach[hands] = p[hands]*audit.probabilities[:, column]
        if child is None:
            total += reach @ response.payoff(hero, history, None) @ q
        elif reach.any():
            actor, previous = graph.keys[child]
            # Minimize after integrating hidden Hero types, separately for each opponent type.
            replies = [reach @ response.payoff(actor, previous, leaf) for leaf in graph.children[child]]
            total += np.min(replies, axis=0) @ q
    return float(total)


def main():
    out = Path(__file__).resolve().parent/'outputs'
    game = Game()
    policy, fingerprint = load_policy(game, out/'native-training/native-linear-490221.npz')
    profile = ProfileValues(game, (policy, policy))
    for seat in (0, 1):
        response = GreedyResponse(profile, seat)
        for path in sorted((out/'refined-decisions').glob('*-[0-9]*.json')):
            audit = DecisionAudit.load(game, path, fingerprint, profile)
            if audit.seat != seat:
                continue
            lower = replay(profile, audit, response)
            if abs(lower-audit.lower) > 1e-10 or not np.isfinite(lower):
                raise ArithmeticError(f'Best reply mismatch for {path.name}')
            print(json.dumps(dict(file=path.name, lower=lower, gap=audit.upper-lower,
                                  hands=len(audit.index), max_regret=float(audit.regrets.max()))))
        del response


if __name__ == '__main__':
    main()
