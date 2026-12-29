"""Solve, audit or inspect the full two-player house game offline."""
import argparse
from collections import Counter
from dataclasses import asdict
from fractions import Fraction
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import platform
import shutil
import tempfile
from time import perf_counter, process_time

import numpy as np

from game import Bid, Game
from run_fixed_strategy import peak_memory
from sparse_audit import Policy, audit, load_archive, read_policy, save_archive
from sparse_exact import certify
from sparse_mix import witness
from sparse_solver import encode, read_trace, train
from train_defense import source_hashes

# (menu, steps, histories per seat, additions per round)
TRIALS = {
    'unrestricted': ('all', 128, 128, 4),
    'all512': ('all', 1024, 512, 8),
    'slow': ('jump', 2048, 2048, 2),
    'grow': ('jump', 1024, 4096, 8),
    'ladder': ('ladder', 1024, 2048, 16),
    'four': ('four', 1024, 2048, 16),
    'wide': ('wide', 1536, 3072, 16),
    'extended': ('wide', 4096, 2048, 8),
}


def inventory(game):
    @lru_cache(None)
    def count(last):
        return 1+sum(count(a) for a in game.actions(() if last == -1 else (last,)) if a != -1)
    result = count(-1)
    count.cache_clear()
    return result


def assess(game, prefix, settings):
    mode, steps, budget, growth = settings
    traces, pair = [], []
    for seat in range(2):
        stem = prefix(seat)
        trace = read_trace(stem.with_suffix('.txt'))
        if trace[-1]['step'] != steps or trace[-1]['histories'] > budget:
            raise ArithmeticError('Incomplete training')
        path = stem.with_suffix('.bin')
        p = read_policy(path, game, seat, mode)
        traces.append(dict(defender=seat, trace=trace, sha256=sha256(path.read_bytes()).hexdigest(),
                           depth_counts=dict(sorted(Counter(map(len, p.rows)).items())),
                           wall_seconds=float(stem.with_suffix('.time').read_text())))
        pair.append(p)
    start, cpu = perf_counter(), process_time()
    measured = audit(pair)
    for seat, run in enumerate(traces):
        np.testing.assert_allclose(measured['attacks'][1-seat]['value'], run['trace'][-1]['best'],
                                   rtol=0, atol=1e-10)
    return dict(mode=mode, steps=steps, budget=budget, growth=growth, runs=traces,
                tree_floor=sum(row['trace'][-1]['tree_lower'] for row in traces),
                encoded_game_sha256=sha256(encode(game, mode).encode()).hexdigest(),
                evaluation=measured, audit_wall_seconds=perf_counter()-start,
                audit_cpu_seconds=process_time()-cpu)


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False)+'\n', encoding='utf-8', newline='\n')


def package(game, folder, pair):
    path = folder/'strategy.npz'
    digest = save_archive(path, pair)
    saved = load_archive(path, game)
    result = audit(saved)
    exact = certify(saved, result)
    # Preserve seat zero and remove progressively later responder moves.
    controls = {}
    for depth in (1, 3):
        trimmed = Policy(game, 1, {h: row for h, row in saved[1].rows.items() if len(h) <= depth})
        control = audit((saved[0], trimmed))
        np.testing.assert_allclose(control['attacks'][1]['value'], result['attacks'][1]['value'],
                                   rtol=0, atol=1e-11)
        controls[str(depth+1)] = control
    return dict(sha256=digest, bytes=path.stat().st_size, denominator=255,
                evaluation=result, exact=exact, last_responder_decision=controls)


def solve(exe, folder, trials, *, completed=None, keep_raw=False):
    game = Game()
    folder.mkdir(parents=True, exist_ok=True)
    report = dict(public_histories=inventory(game), rules=asdict(game.rules),
                  numpy=np.__version__, platform=platform.platform(),
                  sources_lf=source_hashes(('sparse_solver.cpp', 'sparse_solver.py',
                                            'sparse_audit.py', 'sparse_exact.py', 'sparse_mix.py',
                                            'solve_sparse.py', 'game.py')),
                  trials={})
    with tempfile.TemporaryDirectory() as temp:
        def prefix(name, seat):
            return completed/f'{name}{seat}' if completed is not None else Path(temp)/name/f'seat{seat}'

        for name, settings in trials.items():
            if completed is None:
                working = Path(temp)/name
                working.mkdir()
                for seat in (0, 1):
                    train(exe.resolve(strict=True), working, game, seat, *settings)
            row = assess(game, lambda seat: prefix(name, seat), settings)
            report['trials'][name] = row
            print(name, row['tree_floor'], row['evaluation']['nashconv'], flush=True)
        # The opponent's best response depends only on the defended seat.
        pair, selected = [], []
        for seat in (0, 1):
            def vulnerability(name):
                return report['trials'][name]['evaluation']['attacks'][1-seat]['value']
            key = min(trials, key=vulnerability)
            selected.append(key)
            path = prefix(key, seat).with_suffix('.bin')
            if keep_raw:
                shutil.copyfile(path, folder/f'seat{seat}.bin')
            pair.append(read_policy(path, game, seat, trials[key][0]))
        if len(trials) > 1:
            checks = []
            for seat, key in enumerate(selected):
                start, cpu = perf_counter(), process_time()
                weights = [.95 if name == key else .05/(len(trials)-1) for name in trials]
                policies = [read_policy(prefix(name, seat).with_suffix('.bin'), game, seat, settings[0])
                            for name, settings in trials.items()]
                check = witness(policies, weights)
                del policies
                check.update(defender=seat, wall_seconds=perf_counter()-start, cpu_seconds=process_time()-cpu)
                checks.append(check)
                print('mixture floor', seat, check['mixture_floor'], flush=True)
            report['mixtures'] = dict(order=list(trials), checks=checks,
                                      floor=sum(c['mixture_floor'] for c in checks))
        report['selected'] = selected
        start, cpu = perf_counter(), process_time()
        report['raw'] = audit(pair)
        report['selected_tree_floor'] = sum(report['trials'][name]['runs'][seat]['trace'][-1]['tree_lower']
                                            for seat, name in enumerate(selected))
        report['archive'] = package(game, folder, pair)
        report['package_wall_seconds'] = perf_counter()-start
        report['package_cpu_seconds'] = process_time()-cpu
        report['python_peak'] = peak_memory()
        write_json(folder/'report.json', report)
        return report


def inspect(pair, hand, history):
    game = pair[0].game
    seat = len(history)%2
    hero = game.hands.index(tuple(sorted(hand)))
    action_probs = pair[seat].policy(seat, hero, history)
    mass = np.asarray(game.prior)
    own = 1.
    for i, a in enumerate(history):
        policy = pair[i%2]
        actions, row = policy.rows.get(history[:i], policy.fallback)
        if a not in actions:
            own = 0.
            break
        likelihood = row[actions.index(a)]
        if i%2 == seat:
            own *= likelihood[hero]
        else:
            mass = mass*likelihood
    reached = bool(own and mass.any())
    result = dict(status='fixed_policy' if reached else 'off_path', seat=seat, history_probability=float(own*mass.sum()),
                  fallback=history not in pair[seat].rows, actions=[])
    for a, probability in zip(game.actions(history), action_probs, strict=True):
        if probability:
            move = 'challenge' if a == -1 else asdict(game.bids[a])
            result['actions'].append(dict(move=move, probability=float(probability)))
    if reached and history:
        last = history[-1]
        counts = np.asarray(game.counts)[:, last]
        truth = counts+counts[hero] >= game.bids[last].quantity
        result['challenge_win_probability'] = float(mass[~truth].sum()/mass.sum())
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    for key in ('solve', 'audit', 'inspect'):
        sub = commands.add_parser(key)
        sub.add_argument('folder', type=Path)
        if key != 'inspect':
            sub.add_argument('--max-nashconv', type=Fraction)
        if key == 'solve':
            sub.add_argument('--keep-raw', action='store_true')
            sub.add_argument('--exe', type=Path, required=True)
            sub.add_argument('--benchmark', action='store_true')
            sub.add_argument('--mode', choices=('all', 'jump', 'four', 'ladder', 'wide'), default='wide')
            sub.add_argument('--steps', type=int, default=1024)
            sub.add_argument('--budget', type=int, default=2048)
            sub.add_argument('--growth', type=int, default=16)
        elif key == 'inspect':
            sub.add_argument('--hand', type=int, nargs=5, required=True)
            sub.add_argument('--bid', nargs=3, action='append', default=[], metavar=('Q', 'FACE', 'MODE'))
    args = parser.parse_args()
    target = getattr(args, 'max_nashconv', None)
    if target is not None and not 0 <= target <= 2:
        parser.error('NashConv limit must lie in [0,2]')
    if args.command == 'solve':
        if min(args.steps, args.budget, args.growth) < 1:
            parser.error('Training budgets must be positive')
        trials = TRIALS if args.benchmark else {'run': (args.mode, args.steps, args.budget, args.growth)}
        if args.folder.exists() and any(args.folder.iterdir()):
            parser.error('Use a new or empty output folder')
        report = solve(args.exe, args.folder, trials, keep_raw=args.keep_raw)
        output = dict(report['archive']['evaluation'], exact=report['archive']['exact'])
    else:
        game = Game()
        path = args.folder/'strategy.npz'
        report = json.loads((args.folder/'report.json').read_bytes())
        if report['rules'] != asdict(game.rules) or sha256(path.read_bytes()).hexdigest() != report['archive']['sha256']:
            parser.error('Strategy or rule mismatch')
        pair = load_archive(path, game)
        if args.command == 'audit':
            output = audit(pair)
            output['exact'] = certify(pair, output)
            if output['exact'] != report['archive']['exact']:
                raise ArithmeticError('Saved exact result mismatch')
            np.testing.assert_allclose(output['value_interval'], report['archive']['evaluation']['value_interval'],
                                       rtol=0, atol=1e-10)
        else:
            try:
                history = tuple(game.bids.index(Bid(int(q), int(f), m)) for q, f, m in args.bid)
                output = inspect(pair, args.hand, history)
            except ValueError as exc:
                parser.error(str(exc))
    if target is not None:
        output['target_met'] = Fraction(output['exact']['nashconv']) <= target
    print(json.dumps(output, indent=2, allow_nan=False))
    if output.get('target_met') is False:
        raise SystemExit(3)


if __name__ == '__main__':
    main()
