"""Continue training a verified sparse strategy and audit the stored result."""
import argparse
from dataclasses import asdict, dataclass
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
from time import perf_counter, process_time

import numpy as np

from game import Game
from run_fixed_strategy import peak_memory
from solve_sparse import assess, package, write_json
from sparse_audit import load_archive, read_policy
from sparse_exact import certify
from sparse_mix import witness
from sparse_solver import encode, menu
from train_defense import source_hashes

BASELINE = Path(__file__).resolve().parent/'outputs/sparse'


@dataclass(frozen=True)
class Trial:
    extra: int
    growth: int
    challenge: float = .1
    parent: str | None = None
    taper: bool = False
    opener_factor: float = 1.
    step_divisor: int = 1


STUDY = {
    'fixed': Trial(0, 16),
    'uniform': Trial(2048, 16, challenge=0.),
    'challenge': Trial(2048, 16),
    'second': Trial(4096, 32, parent='challenge'),
    'decay': Trial(2048, 16, parent='challenge', taper=True, step_divisor=2),
    'taper': Trial(4096, 32, parent='challenge', taper=True, opener_factor=20.),
}


def write_seed(policy, mode, path):
    """Serialize in defender menu order. Opponent edges retain insertion order."""
    children = {}
    for history in policy.rows:
        if history:
            children.setdefault(history[:-1], []).append(history[-1])
    with path.open('wb') as out:
        def walk(history):
            if len(history)%2 == policy.seat:
                actions, probs = policy.rows[history]
                legal = menu(policy.game, history, mode)
                if not set(actions) <= set(legal):
                    raise ValueError('Restart menu omits a stored action')
                rows = np.zeros((len(legal), len(policy.game.prior)), dtype='<f8')
                rows[[legal.index(a) for a in actions]] = probs
                out.write(rows.tobytes())
                for a in legal:
                    if a != -1:
                        walk(history+(a,))
            else:
                active = children.get(history, ())
                out.write(struct.pack('<i', len(active)))
                for a in active:
                    out.write(struct.pack('<i', a))
                    walk(history+(a,))
        walk(())


def run_seat(exe, stem, policy, mode, steps, budget, growth, strength, challenge, taper=False):
    """The input probabilities are a prior. No old regret totals are assumed."""
    if (steps < 1 or growth < 1 or budget < max(1, len(policy.rows))
            or not np.isfinite(strength) or strength <= 0
            or not np.isfinite(challenge) or challenge < 0):
        raise ValueError('Invalid restart parameters or insufficient budget')
    start = perf_counter()
    with tempfile.TemporaryDirectory() as temp:
        seed = Path(temp)/'start.bin'
        write_seed(policy, mode, seed)
        with stem.with_suffix('.txt').open('w') as log:
            subprocess.run([exe, str(policy.seat), str(steps), str(budget), str(growth),
                            stem.with_suffix('.bin'), seed, str(strength), str(challenge), str(int(taper))],
                           input=encode(policy.game, mode), text=True, stdout=log, check=True)
    stem.with_suffix('.time').write_text(str(perf_counter()-start))


def load_start(folder, game):
    report = json.loads((folder/'report.json').read_bytes())
    archive = report['archive']
    path = folder/'strategy.npz'
    if sha256(path.read_bytes()).hexdigest() != archive['sha256'] or report['rules'] != asdict(game.rules):
        raise ValueError('Seed archive or game mismatch')
    pair = load_archive(path, game)
    if certify(pair, archive['evaluation']) != archive['exact']:
        raise ArithmeticError('Seed certificate mismatch')
    return pair, archive


def study(exe, output, *, seed=BASELINE, schedule=STUDY, steps=512, strength=80., completed=None):
    if steps < 1:
        raise ValueError('Expected a positive step count')
    game = Game()
    output.mkdir(parents=True, exist_ok=True)
    start, cpu = perf_counter(), process_time()
    pair, archive = load_start(seed, game)
    report = dict(rules=asdict(game.rules), start_sha256=archive['sha256'],
                  start_exact=archive['exact'], strength=strength, trials={}, numpy=np.__version__,
                  sources_lf=source_hashes(('restart_sparse.cpp', 'restart_sparse.py', 'sparse_solver.cpp',
                                            'sparse_solver.py', 'sparse_audit.py', 'sparse_exact.py',
                                            'sparse_mix.py', 'solve_sparse.py', 'game.py')))
    mode = 'wide'
    with tempfile.TemporaryDirectory() as temp:
        def stem(name, seat):
            return (completed or Path(temp))/f'{name}{seat}'

        for name, trial in schedule.items():
            parent = trial.parent
            rounds = max(1, steps//trial.step_divisor)
            strengths = [strength*trial.opener_factor, strength]
            reference = report['trials'][parent] if parent else archive
            sizes = [len(policy.rows) for policy in pair] if not parent else [
                sum(run['depth_counts'].values()) for run in reference['runs']]
            budget = max(sizes)+trial.extra
            if completed is None:
                for seat in (0, 1):
                    policy = read_policy(stem(parent, seat).with_suffix('.bin'), game, seat, mode) if parent else pair[seat]
                    run_seat(exe, stem(name, seat), policy, mode, rounds, budget, trial.growth,
                             strengths[seat], trial.challenge, trial.taper)
                    del policy
            row = assess(game, lambda s: stem(name, s), (mode, rounds, budget, trial.growth))
            row.update(parent=parent, challenge=trial.challenge, strengths=strengths, taper=trial.taper)
            for seat, run in enumerate(row['runs']):
                initial = reference['evaluation']['attacks'][1-seat]['value']
                first = run['trace'][0]
                if first['step'] != 1 or first['histories'] != sizes[seat] or abs(initial-first['score']) > 1e-10:
                    raise ArithmeticError('The first checkpoint differs from the supplied policy')
                if run['trace'][-1]['best'] > initial+1e-10:
                    raise ArithmeticError('Restart regressed')
            report['trials'][name] = row
            print(name, row['evaluation']['nashconv'], flush=True)
        # Each best response depends on a single defended seat.
        best = [min(schedule, key=lambda k: report['trials'][k]['evaluation']['attacks'][1-seat]['value'])
                for seat in (0, 1)]
        if len(schedule) > 1:
            checks = []
            for seat, seed_policy in enumerate(pair):
                weights = [.05/len(schedule)]+[.95 if k == best[seat] else .05/len(schedule) for k in schedule]
                policies = [seed_policy]+[read_policy(stem(key, seat).with_suffix('.bin'), game, seat, mode)
                                          for key in schedule]
                check = witness(policies, weights)
                del policies
                checks.append(check)
                print('mixture', seat, check['mixture_floor'], flush=True)
            report['mixtures'] = dict(order=['seed', *schedule], checks=checks,
                                      floor=sum(c['mixture_floor'] for c in checks))
        selected = [read_policy(stem(best[s], s).with_suffix('.bin'), game, s, mode) for s in (0, 1)]
        report['raw_choices'] = best
        report['raw_nashconv'] = sum(report['trials'][k]['evaluation']['attacks'][1-s]['value']
                                      for s, k in enumerate(best))
        report['selected'] = best
        candidate = package(game, output, selected)
        # Rounding can undo small gains. Retain the seed on an exact tie or loss.
        if Fraction(candidate['exact']['nashconv']) >= Fraction(archive['exact']['nashconv']):
            report['rejected_archive'] = candidate
            report['selected'] = 'seed'
            shutil.copyfile(seed/'strategy.npz', output/'strategy.npz')
            candidate = archive
        report['archive'] = candidate
        report['wall_seconds'] = perf_counter()-start
        report['python_cpu_seconds'] = process_time()-cpu
        report['python_peak'] = peak_memory()
        write_json(output/'report.json', report)
        return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--exe', type=Path, required=True)
    parser.add_argument('--seed', type=Path, default=BASELINE)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--benchmark', action='store_true')
    modes.add_argument('--taper', action='store_true')
    parser.add_argument('--max-nashconv', type=Fraction)
    parser.add_argument('--steps', type=int, default=512)
    parser.add_argument('--add', type=int, default=2048)
    parser.add_argument('--growth', type=int, default=16)
    parser.add_argument('--strength', type=float, default=80.)
    args = parser.parse_args()
    if args.output.exists() and any(args.output.iterdir()):
        parser.error('Use a new output directory')
    if args.max_nashconv is not None and not 0 <= args.max_nashconv <= 2:
        parser.error('NashConv limit must lie in [0,2]')
    if min(args.steps, args.growth) < 1:
        parser.error('Positive step and growth counts required')
    if args.add < 0:
        parser.error('Nonnegative history increment required')
    settings = STUDY if args.benchmark else {'run': Trial(args.add, args.growth, taper=args.taper)}
    result = study(args.exe.resolve(strict=True), args.output, seed=args.seed, schedule=settings,
                   steps=args.steps, strength=args.strength)
    print(json.dumps(result['archive']['exact'], indent=2))
    if args.max_nashconv is not None and Fraction(result['archive']['exact']['nashconv']) > args.max_nashconv:
        raise SystemExit(3)
