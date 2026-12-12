"""Train and independently challenge bounded full-rule native CFR policies."""
import argparse
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import platform
from time import perf_counter, process_time

import numpy as np

from axis_batches import AxisTrainer
from game import Game
from guidance import ProbabilityGuide
from native_training import NativeTrainer
from run_fixed_strategy import peak_memory
from run_recall_training import quality

BASE = Path(__file__).resolve().parent
SEED = 490221
SOURCES = ('game.py', 'fixed_strategy.py', 'recall_training.py', 'crossed_batches.py', 'axis_batches.py',
           'native_training.cpp', 'native_training.py', 'run_native_training.py', 'run_recall_training.py',
           'bounded_response.py', 'guidance.py', 'run_fixed_strategy.py')


def paired_updates(game, library, seed):
    """Compare full steps from the same nonzero regrets under a duplicate-hand draw."""
    reference = AxisTrainer(game, seed)
    candidate = NativeTrainer(game, library, seed)
    np.random.default_rng(seed).standard_normal(out=reference.regret)
    candidate.regret[:] = reference.regret
    rng = reference.rng
    hands = []
    for _ in range(16):
        both = rng.choices(range(len(game.hands)), weights=game.prior, k=14)
        hands.append(([both[0], *both[:7]], [both[-1], *both[7:]]))
    meters = []
    for trainer in (reference, candidate, candidate, reference):
        start = process_time()
        values = [trainer.step(deal) for deal in hands]
        meters.append((process_time()-start, values))
    errors = {'root_ev': max(abs(a-b) for x, y in ((0, 1), (3, 2))
                             for a, b in zip(meters[x][1], meters[y][1], strict=True))}
    for name in ('regret', 'average'):
        expected = getattr(reference, name)
        actual = getattr(candidate, name)
        errors[name] = float(np.max(np.abs(expected-actual))/max(1., np.max(np.abs(expected))))
    if max(errors.values()) > 2e-10 or not np.array_equal(reference.visits, candidate.visits):
        raise AssertionError(f'Native/full-rule reference update mismatch: {errors}')
    return {'blocks_per_timed_pass': len(hands), 'order': ['axis', 'native', 'native', 'axis'],
            'cpu_seconds': [x[0] for x in meters], 'errors': errors,
            'native_to_axis_cpu_ratio': (meters[1][0]+meters[2][0])/(meters[0][0]+meters[3][0])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--library', type=Path, required=True)
    parser.add_argument('--out-dir', type=Path, required=True)
    parser.add_argument('--seeds', type=int, nargs='+', default=[SEED, SEED+1, SEED+2])
    parser.add_argument('--blocks', type=int, nargs='+', default=[4096, 16384, 32768])
    parser.add_argument('--seconds', type=float, default=900)
    parser.add_argument('--nodes', type=int, default=32)
    parser.add_argument('--games', type=int, default=2000)
    parser.add_argument('--averaging', choices=('uniform', 'linear'), default='linear')
    args = parser.parse_args()
    if (not math.isfinite(args.seconds) or args.seconds <= 0 or args.blocks != sorted(set(args.blocks))
            or args.blocks[0] < 1 or min(args.nodes, args.games) < 1 or len(set(args.seeds)) != len(args.seeds)):
        parser.error('Positive budgets, strict block checkpoints and distinct seeds are required')
    args.out_dir.mkdir(parents=True, exist_ok=True)
    path = args.out_dir/'native-training.json'
    w, c = perf_counter(), process_time()
    report = {'status': 'running', 'runs': [], 'seeds': args.seeds, 'blocks': args.blocks,
              'averaging': args.averaging, 'nodes_per_seat': args.nodes, 'replays_per_seat': args.games,
              'guard_seconds': args.seconds, 'python': platform.python_version(),
              'platform': platform.platform(), 'numpy': np.__version__,
              'openblas_threads': os.getenv('OPENBLAS_NUM_THREADS'),
              'library_sha256': sha256(args.library.read_bytes()).hexdigest(),
              'sources_lf': {n: sha256((BASE/n).read_bytes().replace(b'\r\n', b'\n')).hexdigest()
                             for n in SOURCES}}

    def save():
        report.update(wall_seconds=perf_counter()-w, cpu_seconds=process_time()-c, peak_memory=peak_memory())
        path.write_text(json.dumps(report, indent=2, allow_nan=False)+'\n', encoding='utf-8', newline='\n')

    def guard():
        if perf_counter()-w > args.seconds:
            raise TimeoutError('Native experiment stopped at its wall guard')

    game = Game()
    guide = ProbabilityGuide(game)
    try:
        report['parity_probe'] = paired_updates(game, args.library, args.seeds[0])
        save()
        for seed in args.seeds:
            trainer = NativeTrainer(game, args.library, seed, linear=args.averaging == 'linear')
            run = {'seed': seed, 'array_bytes': trainer.array_bytes, 'checkpoints': []}
            report['runs'].append(run)
            train_cpu = 0.0
            for count in args.blocks:
                start = process_time()
                while trainer.iterations < count:
                    if trainer.iterations % 64 == 0:
                        guard()
                    trainer.step()
                train_cpu += process_time()-start
                policy = trainer.freeze()
                result = quality(game, guide, policy, args.games, seed+count, args.nodes)
                checkpoint = {'blocks': count, 'training_cpu_seconds': train_cpu, 'quality': result,
                              'sampled_hands': np.count_nonzero(trainer.visits, axis=1).tolist()}
                if count == args.blocks[-1]:
                    filename = f'native-{args.averaging}-{seed}.npz'
                    checkpoint['policy'] = policy.save(args.out_dir/filename)
                run['checkpoints'].append(checkpoint)
                print(json.dumps({'seed': seed, 'blocks': count, 'training_cpu_seconds': train_cpu,
                                  'lower': result['nashconv_lower'], 'upper': result['nashconv_upper']}),
                      flush=True)
                del policy
                save()
                guard()
            del trainer
        report['status'] = 'completed'
    except (Exception, KeyboardInterrupt) as error:
        report.update(status='incomplete', failure=f'{type(error).__name__}: {error}')
        raise
    finally:
        save()


if __name__ == '__main__':
    main()
