"""Charge a one-bid warm start to the same CPU budget as its cold controls."""
import argparse
import json
import os
from pathlib import Path
import platform
from statistics import median
from time import perf_counter, process_time

import numpy as np

from recall_bridge import BRIDGE_QUANTITIES, BridgeEvaluator, BridgeGame
from regret_updates import RegretUpdateTrainer
from run_fixed_strategy import peak_memory
from run_recall_bridge import profile_sampler
from run_stratified_chance import BASE, SOURCES, digest
from run_stratified_holdout import BLOCK_SIZE, advance
from switch_recall import SwitchTrainer

SEEDS = (490191, 490192)
SWITCH_AT = 3
TARGETS = (SWITCH_AT, 6, 10)
METHODS = ('one', 'cold-switch', 'warm-switch')


def project_policy(source, target):
    """Seed each fine row with its corresponding coarse action distribution."""
    if source.game is not target.game or source.layout.graph.recall != 1 or target.iterations != 0:
        raise ValueError('Projection requires a one-bid policy and fresh matching switch trainer')
    coarse, fine = source.layout, target.layout
    for i, (seat, history) in enumerate(fine.graph.keys):
        j = coarse.graph.index[coarse.graph.key(seat, history)]
        if coarse.graph.actions[j] != fine.graph.actions[i]:
            raise ValueError('The projected row must have the same legal action order')
        a, b = fine.offsets[i:i+2]
        lo, hi = coarse.offsets[j:j+2]
        target.average[a:b] = source.data[lo:hi]
        target.regret[a:b] = source.data[lo:hi]/BLOCK_SIZE


def run_pair(game, evaluator, q, seed, archive):
    sampler = profile_sampler(game)
    trainers = {'one': RegretUpdateTrainer(game, 1, seed, 'signed-linear'),
                'cold-switch': SwitchTrainer(game, seed)}
    scores = {m: [] for m in METHODS}
    cpu, wall = dict.fromkeys(METHODS, 0.), dict.fromkeys(METHODS, 0.)
    prefix = 0
    for target in range(1, TARGETS[-1]+1):
        order = tuple(trainers)
        rotation = (q+seed+target) % len(order)
        for method in order[rotation:] + order[:rotation]:
            cpu[method], wall[method] = advance(trainers[method], sampler, target, cpu[method], wall[method])
        if target == SWITCH_AT:
            one = trainers['one']
            prefix = one.iterations
            c, w = process_time(), perf_counter()
            coarse = one.freeze()
            candidate = SwitchTrainer(game, seed)
            project_policy(coarse, candidate)
            candidate.rng.setstate(one.rng.getstate())
            trainers['warm-switch'] = candidate
            cpu['warm-switch'] = cpu['one'] + (process_time()-c)
            wall['warm-switch'] = wall['one'] + (perf_counter()-w)
        if target in TARGETS:
            for method, trainer in trainers.items():
                policy = trainer.freeze()
                data = policy.data.astype('<f8')
                name = f'q{q}_s{seed}_{method}_cpu{target}'
                if target == TARGETS[-1]:
                    archive[name] = data
                scores[method].append({
                    'target_cpu': target, 'cpu_s': cpu[method], 'wall_s': wall[method],
                    'blocks': trainer.iterations, 'coarse_prefix_blocks': prefix if method == 'warm-switch' else 0,
                    'score': evaluator.evaluate(policy), 'sha256': digest(data.tobytes()),
                })
    return {'quantity': q, 'seed': seed, 'methods': scores}


def summarize(pairs):
    rows = []
    for index, target in enumerate(TARGETS):
        for control in ('one', 'cold-switch'):
            ratios = [p['methods']['warm-switch'][index]['score']['nashconv']
                      /p['methods'][control][index]['score']['nashconv'] for p in pairs]
            rows.append({'target_cpu': target, 'control': control, 'median_ratio': median(ratios),
                         'max_ratio': max(ratios), 'wins': sum(v < 1 for v in ratios)})
    error = max(abs(r['cpu_s']/r['target_cpu']-1) for p in pairs for m in METHODS for r in p['methods'][m])
    one, cold = rows[-2:]
    return {'comparisons': rows, 'max_cpu_error': error,
            'fixture_gate': (error <= .05 and one['median_ratio'] <= .95 and one['max_ratio'] <= 1.10
                             and one['wins'] >= 3 and cold['median_ratio'] <= 1.)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir', type=Path, default=BASE/'outputs')
    args = parser.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    w, c = perf_counter(), process_time()
    report = {'seeds': SEEDS, 'targets_cpu': TARGETS, 'block_size': BLOCK_SIZE, 'pairs': [],
              'python': platform.python_version(), 'platform': platform.platform(), 'numpy': np.__version__,
              'openblas_threads': os.getenv('OPENBLAS_NUM_THREADS'),
              'sources': {n: digest((BASE/n).read_bytes().replace(b'\r\n', b'\n'))
                          for n in (*SOURCES, 'run_stratified_holdout.py', 'recall_bridge.py', 'regret_updates.py',
                                    'run_recall_bridge.py', 'switch_recall.py', 'run_recall_warm_start.py')}}
    policies = {}
    for q in BRIDGE_QUANTITIES:
        game = BridgeGame(q)
        evaluator = BridgeEvaluator(game)
        for seed in SEEDS:
            report['pairs'].append(run_pair(game, evaluator, q, seed, policies))
            print(f'Finished {q}, {seed}', flush=True)
    report['summary'] = summarize(report['pairs'])
    path = args.out_dir/'recall-warm-start-policies.npz'
    np.savez_compressed(path, **policies)
    report.update(archive=path.name, archive_sha256=digest(path.read_bytes()), wall_seconds=perf_counter()-w,
                  cpu_seconds=process_time()-c, peak_memory=peak_memory())
    (args.out_dir/'recall-warm-start.json').write_text(json.dumps(report, indent=2, allow_nan=False)+'\n',
                                                         encoding='utf-8', newline='\n')
    print(json.dumps(report['summary']), flush=True)


if __name__ == '__main__':
    main()
