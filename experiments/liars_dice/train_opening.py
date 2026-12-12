"""Choose an opening distribution against an informed continuation after the first response."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter, process_time

import numpy as np

from game import Game
from opening_audit import OpeningAudit
from prefix_bounds import claim, frontier, reply_scores
from profile_values import ProfileValues
from run_fixed_strategy import peak_memory
from solve_round import load_policy
from strategic_reply import normalize_positive
from train_defense import source_hashes
from train_prefix import OPENING, POLICY


def optimize(profile, values, selected, steps):
    """Regret matching+ on opening rows against exact pure first replies.

    The next player sees the bid and their own hand before picking the
    reply. Only subsequent decisions may use the revealed deal.
    """
    root = profile.game.actions(())
    prior = np.asarray(profile.game.prior)
    bids = [root[i] for i in selected]
    calls = np.array([-claim(profile, bid) for bid in bids])
    legal = {}
    for i, bid in enumerate(bids):
        for reply in profile.game.actions((bid,))[1:]:
            legal.setdefault(reply, []).append(i)
    raises = {a: values[profile._node(0, (a,))] for a in legal}
    regrets = np.zeros((profile.n, len(bids)))
    cumulative = np.zeros_like(regrets)
    upper = np.inf
    trace = []
    for step in range(1, steps+1):
        strategy = normalize_positive(regrets)
        mass = strategy.T*prior
        best = np.einsum('bij,bj->bi', calls, mass)
        choices = np.full(best.shape, -1)
        for a, rows in legal.items():
            candidate = mass[rows] @ raises[a].T
            choices[rows] = np.where(candidate > best[rows], a, choices[rows])
            best[rows] = np.maximum(best[rows], candidate)
        score = float(best.sum(axis=0) @ prior)
        if score < upper:
            upper, incumbent, iteration = score, strategy, step

        gradient = np.zeros_like(regrets)
        for i, actions in enumerate(choices):
            for a in np.unique(actions):
                matrix = calls[i] if a == -1 else raises[a]
                hands = actions == a
                gradient[:, i] += prior[hands] @ matrix[hands]
        realized = (strategy*gradient).sum(axis=1)
        if not np.isfinite(score) or abs(prior @ realized-score) > 1e-11:
            raise ArithmeticError('Reply replay disagrees with best response')
        regrets += realized[:, None]-gradient
        np.maximum(regrets, 0., out=regrets)
        cumulative += step*gradient
        lower = float(prior @ cumulative.min(axis=1)/(step*(step+1)/2))
        if lower > upper+1e-11:
            raise ArithmeticError('Reversed opening game bounds')
        if step & (step-1) == 0 or step == steps:
            trace.append(dict(step=step, lower=lower, upper=upper, selected=iteration))
    opening = np.zeros((profile.n, len(root)))
    opening[:, selected] = incumbent
    return opening, trace


def train(folder):
    start, cpu = perf_counter(), process_time()
    game = Game()
    policy, digest = load_policy(game, POLICY)
    profile = ProfileValues(game, (policy, policy))
    audit = OpeningAudit.load(game, OPENING, digest)
    order = np.argsort(-(np.asarray(game.prior) @ audit.probabilities), kind='stable')
    values = frontier(profile, 1, True)
    folder.mkdir(parents=True, exist_ok=True)
    receipt = dict(policy_sha256=digest, sources_lf=source_hashes((
        'train_opening.py', 'prefix_bounds.py', 'train_defense.py', 'opening_audit.py', 'strategic_reply.py',
        'game.py', 'fixed_strategy.py', 'profile_values.py', 'recall_training.py')), runs={})
    for width in (16, len(order)):
        before, clock = perf_counter(), process_time()
        opening, trace = optimize(profile, values, order[:width], 256)
        first, _, _, _ = reply_scores(profile, opening, values, 0)
        replay = float(np.asarray(game.prior) @ first)
        if abs(replay-trace[-1]['upper']) > 1e-11:
            raise ArithmeticError('Opening table and full response replay disagree')
        path = folder/f'opening{width}.npy'
        np.save(path, opening)
        receipt['runs'][str(width)] = dict(trace=trace, replay=replay, sha256=sha256(path.read_bytes()).hexdigest(),
                                           cpu_seconds=process_time()-clock, wall_seconds=perf_counter()-before)
        print(width, trace[-1], flush=True)
    receipt.update(wall_seconds=perf_counter()-start, cpu_seconds=process_time()-cpu, peak=peak_memory())
    (folder/'openings.json').write_text(json.dumps(receipt, indent=2, allow_nan=False)+'\n', newline='\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir', type=Path, required=True)
    train(parser.parse_args().out_dir)
