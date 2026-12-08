"""Matched CPU test of retaining the preceding early mode-changing bid."""
import argparse
import json
import os
from pathlib import Path
import platform
from statistics import median
from time import perf_counter, process_time

import numpy as np

from fixed_strategy import PublicGraph
from game import Game
from recall_bridge import BRIDGE_QUANTITIES, BridgeEvaluator, BridgeGame
from recall_inventory import inventory as full_inventory
from regret_updates import RegretUpdateTrainer
from run_fixed_strategy import peak_memory
from run_recall_bridge import profile_sampler
from run_stratified_chance import BASE, SOURCES, digest
from run_stratified_holdout import BLOCK_SIZE, MAX_BLOCKS, MAX_TRAIN_WALL, advance
from switch_recall import SwitchGraph, SwitchTrainer, inventory

SEEDS = (490181, 490182)
TARGETS = (3, 10)
METHODS = ('one', 'two', 'switch')


def run_pair(game, evaluator, q, seed, archive):
    trainers = {'one': RegretUpdateTrainer(game, 1, seed, 'signed-linear', BLOCK_SIZE),
                'two': RegretUpdateTrainer(game, 2, seed, 'signed-linear', BLOCK_SIZE),
                'switch': SwitchTrainer(game, seed, BLOCK_SIZE)}
    sampler = profile_sampler(game)
    cpu = dict.fromkeys(METHODS, 0.)
    wall = cpu.copy()
    rows = {m: [] for m in METHODS}
    for target in range(1, TARGETS[-1]+1):
        offset = (q+seed+target) % len(METHODS)
        for method in METHODS[offset:] + METHODS[:offset]:
            cpu[method], wall[method] = advance(trainers[method], sampler, target, cpu[method], wall[method])
        if target in TARGETS:
            for method, trainer in trainers.items():
                name = f'q{q}_s{seed}_{method}_cpu{target}'
                policy = trainer.freeze()
                table = policy.data.astype('<f8')
                if target == TARGETS[-1]:
                    archive[name] = table
                rows[method].append({'blocks': trainer.iterations, 'cpu_s': cpu[method], 'wall_s': wall[method],
                                     'target': target, 'score': evaluator.evaluate(policy),
                                     'policy_sha256': digest(table.tobytes())})
    return {'quantity': q, 'seed': seed, 'methods': rows}


def summarize(pairs, full):
    rows = []
    for index, target in enumerate(TARGETS):
        for control in ('one', 'two'):
            ratios = [p['methods']['switch'][index]['score']['nashconv']/p['methods'][control][index]['score']['nashconv']
                      for p in pairs]
            rows.append({'target': target, 'control': control, 'median_ratio': median(ratios),
                         'max_ratio': max(ratios), 'wins': sum(v < 1 for v in ratios), 'cases': len(ratios)})
    max_error = max(abs(r['cpu_s']/r['target']-1) for p in pairs for m in METHODS for r in p['methods'][m])
    final_one, final_two = rows[-2:]
    return {'comparisons': rows, 'max_cpu_error': max_error,
            'fixture_gate': (max_error <= .05 and full['switch']['two_float64_tables_bytes'] <= 128*1024**2
                             and final_one['median_ratio'] <= .95 and final_one['max_ratio'] <= 1.10
                             and final_one['wins'] >= 3 and final_two['median_ratio'] <= 1.)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out-dir', type=Path, default=BASE/'outputs')
    args = parser.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    w, c = perf_counter(), process_time()
    game = Game()
    full = {'switch': inventory(SwitchGraph(game))}
    for label, values in zip(('one', 'two'), full_inventory(game, (1, 2))['rows'], strict=True):
        full[label] = {'states': values['public_states_with_seat'], 'action_edges': values['public_action_edges'],
                       'two_float64_tables_bytes': values['two_float64_tables_bytes']}
    report = {
        'seeds': SEEDS, 'targets_cpu': TARGETS, 'block_size': BLOCK_SIZE, 'max_blocks': MAX_BLOCKS,
        'max_training_wall': MAX_TRAIN_WALL, 'full_table_inventory': full, 'pairs': [], 'fixtures': {},
        'python': platform.python_version(), 'platform': platform.platform(), 'numpy': np.__version__,
        'openblas_threads': os.getenv('OPENBLAS_NUM_THREADS'),
        'sources': {n: digest((BASE/n).read_bytes().replace(b'\r\n', b'\n'))
                    for n in (*SOURCES, 'run_stratified_holdout.py', 'recall_bridge.py', 'run_recall_bridge.py',
                              'regret_updates.py', 'recall_inventory.py', 'switch_recall.py', 'run_switch_recall.py')},
    }
    policies = {}
    for q in BRIDGE_QUANTITIES:
        game = BridgeGame(q)
        report['fixtures'][str(q)] = {'one': inventory(PublicGraph(game, 1)), 'two': inventory(PublicGraph(game, 2)),
                                      'switch': inventory(SwitchGraph(game))}
        evaluator = BridgeEvaluator(game)
        for seed in SEEDS:
            report['pairs'].append(run_pair(game, evaluator, q, seed, policies))
            print(f'Finished {q}, {seed}', flush=True)
    report['summary'] = summarize(report['pairs'], full)
    target = args.out_dir/'switch-recall-policies.npz'
    np.savez_compressed(target, **policies)
    report.update(archive=target.name, archive_sha256=digest(target.read_bytes()), wall_seconds=perf_counter()-w,
                  cpu_seconds=process_time()-c, peak_memory=peak_memory())
    (args.out_dir/'switch-recall.json').write_text(json.dumps(report, indent=2, allow_nan=False)+'\n',
                                                    encoding='utf-8', newline='\n')
    print(json.dumps(report['summary']), flush=True)


if __name__ == '__main__':
    main()
