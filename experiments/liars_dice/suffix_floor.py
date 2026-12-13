"""Lower bound for every opening and first reply with the same fixed suffix."""
import argparse
import json
from pathlib import Path
from time import perf_counter, process_time

import numpy as np

from game import Game
from prefix_bounds import claim, frontier
from prefix_defense import Defense
from profile_values import ProfileValues
from run_fixed_strategy import peak_memory
from solve_round import load_policy
from train_defense import initial_replies, source_hashes
from train_opening import optimize
from train_prefix import POLICY


def opener_attack(profile, openings, steps):
    """Restrict the attacker only. The defender can pick ANY legal first reply."""
    game = profile.game
    values = frontier(profile, 0, False)
    # Disable the outside option by assigning the minimum possible payoff.
    outside = -np.ones_like(profile.rows[0])
    trainer = Defense(profile, values, initial_replies(profile), outside, openings, len(game.bids)+1)
    for a, menu in zip(openings, trainer.menus, strict=True):
        if sorted(menu) != sorted(game.actions((a,))):
            raise ArithmeticError('Missing first reply')
    # Keep challenge against every bid, including raises above quantity six.
    trainer.raises = {a: rows for a, rows in trainer.raises.items() if game.bids[a].quantity <= 6}
    _, trace = trainer.train(steps)
    return trace


def counterplans(profile, values, bid):
    """Seat one raises to bid and optimizes once more after a fixed seat-zero response.

    Ignore the opening when designing the second action. Use the fair prior
    updated by the observed counterbid. Each chosen action is shared across
    the entire row of actual hidden deals. Keep the actual deal payoffs.
    """
    prior = np.asarray(profile.game.prior)
    node = profile._node(0, (bid,))
    probabilities = profile.rows[node].T
    result = claim(profile, bid)*probabilities[0]
    for child, row in zip(profile.graph.children[node][1:], probabilities[1:], strict=True):
        if not row.any():
            continue
        last = profile.graph.keys[child][1][-1]
        chosen = -claim(profile, last)
        belief = prior*row
        best = chosen @ belief
        for next_node in profile.graph.children[child][1:]:
            candidate = values[next_node] @ belief
            improved = candidate > best
            chosen[improved] = values[next_node][improved]
            np.maximum(best, candidate, out=best)
        result += chosen*row
    return result


def responder_attack(profile, steps):
    """Seat zero can pick ANY opening. Seat one's continuation is executable."""
    values = frontier(profile, 1, False)
    root = profile.game.actions(())
    bids = sorted({b for a in root for b in profile.game.actions((a,)) if b != -1})
    # Construct from the unmodified suffix. A second raise can have the
    # same label as a first raise in another plan.
    plans = {profile._node(0, (b,)): counterplans(profile, values, b)
             for b in bids if profile.game.bids[b].quantity <= 5}
    for node, matrix in plans.items():
        values[node] = matrix
    _, trace = optimize(profile, values, range(len(root)), steps)
    return trace


def run(output):
    start, cpu = perf_counter(), process_time()
    game = Game()
    policy, digest = load_policy(game, POLICY)
    profile = ProfileValues(game, (policy, policy))
    openings = [a for a in game.actions(()) if game.bids[a].quantity == 3
                and game.bids[a].mode == 'fly' and game.bids[a].face != 1]
    report = dict(policy_sha256=digest, numpy=np.__version__, openings=openings,
                  sources_lf=source_hashes(('suffix_floor.py', 'prefix_defense.py', 'train_opening.py',
                                            'prefix_bounds.py', 'train_defense.py', 'strategic_reply.py',
                                            'run_profile_response.py', 'profile_values.py', 'game.py',
                                            'fixed_strategy.py', 'recall_training.py')))
    for name, train in [('responder', lambda: responder_attack(profile, 256)),
                        ('opener', lambda: opener_attack(profile, openings, 256))]:
        before, clock = perf_counter(), process_time()
        trace = train()
        report[name] = dict(trace=trace, cpu_seconds=process_time()-clock, wall_seconds=perf_counter()-before)
        print(name, trace[-1], flush=True)
    floor = sum(report[name]['trace'][-1]['lower'] for name in ('responder', 'opener'))
    report.update(nashconv_floor=floor, cpu_seconds=process_time()-cpu,
                  wall_seconds=perf_counter()-start, peak=peak_memory())
    output.parent.mkdir(exist_ok=True, parents=True)
    output.write_text(json.dumps(report, indent=2, allow_nan=False)+'\n', newline='\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    run(parser.parse_args().output)
