"""Compare full-game response intervals for immutable opening and first-reply policies."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
from time import perf_counter, process_time

import numpy as np

from game import Game
from opening_audit import OpeningAudit
from prefix_bounds import frontier, reply_scores, scores
from profile_values import ProfileValues
from run_fixed_strategy import peak_memory
from run_recall_training import sampled_payoff
from solve_round import load_policy
from train_defense import initial_replies, source_hashes
from train_prefix import OPENING, POLICY

DEEP_OPENINGS = 16


def read_replies(path, expected_digest, expected_bids, original):
    if sha256(path.read_bytes()).hexdigest() != expected_digest:
        raise ValueError('Unexpected reply archive')
    result = original.copy()
    with np.load(path, allow_pickle=False) as archive:
        if sorted(archive.files) != sorted(map(str, expected_bids)):
            raise ValueError('Unexpected opening set')
        for bid in expected_bids:
            row = archive[str(bid)]
            if (row.shape != original[bid].shape or row.dtype != np.float64
                    or not np.isfinite(row).all() or (row < 0).any()
                    or not np.allclose(row.sum(axis=1), 1., rtol=0, atol=1e-12)):
                raise ValueError('Invalid first reply')
            result[bid] = row
    return result


def check_order(one, two, reveal):
    difference = one-two if reveal else two-one
    if not np.isfinite(difference).all() or difference.min() < -1e-11:
        raise ArithmeticError('Deeper search violated bound direction')


class PrefixPolicy:
    """An executable fixed target. Repeated last bids in the suffix use the baseline."""
    def __init__(self, policy, opening, replies):
        self.base = policy
        self.opening = opening
        self.replies = replies

    def policy(self, player, hand, history):
        if player != len(history) % 2:
            raise ValueError('Wrong player to act')
        if not history:
            return self.opening[hand].copy()
        if len(history) == 1:
            return self.replies[history[0]][hand].copy()
        return self.base.policy(player, hand, history)


def load_targets(folder):
    game = Game()
    policy, digest = load_policy(game, POLICY)
    profile = ProfileValues(game, (policy, policy))
    audit = OpeningAudit.load(game, OPENING, digest)
    training = json.loads((folder/'training.json').read_bytes())
    defense = json.loads((folder/'defense.json').read_bytes())
    if training['policy_sha256'] != digest or defense['policy_sha256'] != digest:
        raise ValueError('Different continuation model')
    original = initial_replies(profile)
    replies = {'original': original, 'paired': read_replies(
        folder/'first-replies.npz', training['replies_sha256'], game.actions(()), original)}
    for name, row in defense['runs'].items():
        replies[name] = read_replies(folder/f'{name}.npz', row['sha256'], defense['openings'], original)
    openings = {'original': profile.rows[0], 'refined': audit.probabilities}
    receipt = json.loads((folder/'openings.json').read_bytes())
    if receipt['policy_sha256'] != digest:
        raise ValueError('Wrong policy for optimized openings')
    for width in ('16', '144'):
        path = folder/f'opening{width}.npy'
        if sha256(path.read_bytes()).hexdigest() != receipt['runs'][width]['sha256']:
            raise ValueError('Unexpected opening table')
        rows = np.load(path, allow_pickle=False)
        if (rows.shape != profile.rows[0].shape or not np.isfinite(rows).all() or (rows < 0).any()
                or not np.allclose(rows.sum(axis=1), 1., rtol=0, atol=1e-12)):
            raise ValueError('Invalid optimized opening')
        openings[f'opening{width}'] = rows
    combinations = {'control': ('original', 'original'), 'opening_only': ('refined', 'original')}
    combinations.update({name: ('refined', name) for name in replies if name != 'original'})
    for name in ('opening16', 'opening144'):
        for reply in ('original', 'fixed8', 'revealed8'):
            combinations[f'{name}_{reply}'] = (name, reply)
    return profile, policy, digest, audit, openings, replies, combinations


def evaluate(folder):
    start, cpu = perf_counter(), process_time()
    profile, policy, digest, audit, openings, replies, combinations = load_targets(folder)
    game = profile.game
    prior = np.asarray(game.prior)
    report = dict(policy_sha256=digest, opening_sha256_lf=sha256(OPENING.read_bytes().replace(b'\r\n', b'\n')).hexdigest(),
                  sources_lf=source_hashes(('run_prefix_bounds.py', 'prefix_bounds.py', 'train_defense.py',
                                            'opening_audit.py', 'run_profile_response.py', 'profile_values.py',
                                            'run_recall_training.py', 'solve_round.py', 'train_prefix.py',
                                            'game.py', 'fixed_strategy.py', 'recall_training.py')),
                  python=platform.python_version(), numpy=np.__version__, platform=platform.platform(),
                  openblas_threads=os.getenv('OPENBLAS_NUM_THREADS'), deep_openings=DEEP_OPENINGS,
                  stages={}, targets={})
    baseline = {}
    for seat in (0, 1):
        for reveal in (False, True):
            before, clock = perf_counter(), process_time()
            label = f"seat{seat}_{'upper' if reveal else 'lower'}"
            values = frontier(profile, seat, reveal)
            metrics = {}
            if seat == 0:
                for name, rows in replies.items():
                    one, two = scores(profile, (), prior, rows, values, deepen=True)
                    check_order(one, two, reveal)
                    metrics[name] = dict(one=float(prior @ one.max(axis=1)), two=float(prior @ two.max(axis=1)))
                    if not reveal:
                        for key, (opening, reply) in combinations.items():
                            if reply == name:
                                baseline[key] = float(prior @ (one*openings[opening]).sum(axis=1))
            else:
                for name, opening in openings.items():
                    one, two, selected, mass = reply_scores(profile, opening, values, DEEP_OPENINGS)
                    check_order(one, two, reveal)
                    metrics[name] = dict(one=float(prior @ one), two=float(prior @ two), selected=selected,
                                         mass=mass)
            del values
            report['stages'][label] = dict(rows=metrics, wall_seconds=perf_counter()-before,
                                           cpu_seconds=process_time()-clock)
            print(label, metrics, flush=True)

    stages = report['stages']
    for key, (opening, reply) in combinations.items():
        lo = [stages[f'seat{i}_lower']['rows'][name]['two'] for i, name in enumerate((reply, opening))]
        hi = [stages[f'seat{i}_upper']['rows'][name]['two'] for i, name in enumerate((reply, opening))]
        fixed = [baseline[key], -baseline[key]]
        for low, high, value in zip(lo, hi, fixed, strict=True):
            if not -1-1e-11 <= value <= low+1e-11 <= high+2e-11 <= 1+3e-11:
                raise ArithmeticError('Invalid full-game bounds')
        model = PrefixPolicy(policy, openings[opening], replies[reply])
        sample = sampled_payoff(game, model.policy, model.policy, 490311, 4096)
        report['targets'][key] = dict(opening=opening, replies=reply, profile_ev=fixed, lower=lo, upper=hi,
                                      scalar_replay=sample,
                                      nashconv_lower=sum(lo), nashconv_upper=sum(hi), width=sum(hi)-sum(lo))
    checks = ((baseline['paired'], audit.value),
              (stages['seat0_lower']['rows']['paired']['one'], audit.upper),
              (stages['seat1_lower']['rows']['refined']['one'], -audit.lower))
    if any(abs(actual-expected) > 1e-11 for actual, expected in checks):
        raise ArithmeticError('Paired prefix fails to reproduce the one-reply game')
    report.update(wall_seconds=perf_counter()-start, cpu_seconds=process_time()-cpu, peak=peak_memory())
    (folder/'bounds.json').write_text(json.dumps(report, indent=2, allow_nan=False)+'\n', newline='\n')
    for name, row in report['targets'].items():
        print(name, row['nashconv_lower'], row['nashconv_upper'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir', type=Path, required=True)
    evaluate(parser.parse_args().out_dir)
