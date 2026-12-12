"""Train and retain first replies for fixed and revealed continuation objectives."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from time import perf_counter, process_time

import numpy as np

from game import Game
from prefix_bounds import frontier, scores
from prefix_defense import Defense
from profile_values import ProfileValues
from run_fixed_strategy import peak_memory
from solve_round import load_policy
from train_prefix import BASE, POLICY

SCHEDULE = (('fixed8', False, 8, 512), ('fixed16', False, 16, 64), ('revealed8', True, 8, 512))


def source_hashes(files):
    return {s: sha256((BASE/s).read_bytes().replace(b'\r\n', b'\n')).hexdigest() for s in files}


def initial_replies(profile):
    return {a: profile.rows[profile._node(1, (a,))] for a in profile.game.actions(())}


def train(output):
    start, cpu = perf_counter(), process_time()
    game = Game()
    policy, digest = load_policy(game, POLICY)
    profile = ProfileValues(game, (policy, policy))
    original = initial_replies(profile)
    openings = [a for a in game.actions(()) if game.bids[a].quantity <= 4]
    output.mkdir(parents=True, exist_ok=True)
    report = dict(policy_sha256=digest, numpy=np.__version__, openblas_threads=os.getenv('OPENBLAS_NUM_THREADS'),
                  sources_lf=source_hashes(('prefix_defense.py', 'prefix_bounds.py', 'train_defense.py',
                                            'strategic_reply.py', 'run_profile_response.py', 'profile_values.py',
                                            'game.py', 'fixed_strategy.py', 'recall_training.py')),
                  openings=openings, runs={})
    for name, reveal, width, steps in SCHEDULE:
        before, clock = perf_counter(), process_time()
        values = frontier(profile, 0, reveal)
        prior = np.asarray(game.prior)
        _, baseline = scores(profile, (), prior, original, values, deepen=True)
        defense = Defense(profile, values, original, baseline, openings, width)
        result, trace = defense.train(steps)
        _, replay = scores(profile, (), prior, result, values, deepen=True)
        score = float(prior @ replay.max(axis=1))
        if not np.isfinite(score) or abs(score-trace[-1]['upper']) > 1e-11:
            raise ArithmeticError('Restricted menu and full replay disagree')
        path = output/f'{name}.npz'
        np.savez_compressed(path, **{str(a): result[a] for a in openings})
        report['runs'][name] = dict(reveal=reveal, width=width, steps=steps, trace=trace, replay=score,
                                    sha256=sha256(path.read_bytes()).hexdigest(),
                                    wall_seconds=perf_counter()-before, cpu_seconds=process_time()-clock)
        print(name, trace[-1], flush=True)
        del values, defense, result
    report.update(wall_seconds=perf_counter()-start, cpu_seconds=process_time()-cpu, peak=peak_memory())
    (output/'defense.json').write_text(json.dumps(report, indent=2, allow_nan=False)+'\n', newline='\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir', type=Path, required=True)
    train(parser.parse_args().out_dir)
