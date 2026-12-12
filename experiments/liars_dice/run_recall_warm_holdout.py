"""Held-out exact evaluation of the one-bid warm start on twelve-bid menus."""
import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import platform
from statistics import median
from time import perf_counter, process_time

import numpy as np

from fixed_strategy import PublicGraph
from game import Bid, Game, Rules, contribution, hand_distribution
from recall_bridge import BridgeEvaluator
from run_fixed_strategy import peak_memory
from run_recall_warm_start import BASE, BLOCK_SIZE, METHODS, TARGETS, digest, run_pair, summarize
from run_stratified_chance import SOURCES
from run_stratified_holdout import MAX_BLOCKS, MAX_TRAIN_WALL

SEEDS = (490201, 490202, 490203)
MENUS = {
    1: ('mixed-open', ((3, 'fly', (1, 2, 3, 4, 5, 6)), (2, 'zhai', (1, 4)),
                       (3, 'zhai', (2, 6)), (4, 'fly', (4,)), (5, 'fly', (6,)))),
    2: ('late-raises', ((3, 'fly', (1, 2, 3, 5)), (3, 'zhai', (1, 5)),
                        (4, 'fly', (3, 6)), (5, 'fly', (1, 5)), (6, 'zhai', (5, 6)))),
}
MAX_HISTORY_STATES = 4096
RECEIPT = 'recall-warm-holdout.json'
ARCHIVE = 'recall-warm-holdout-policies.npz'
SOURCE_FILES = (*SOURCES, 'run_stratified_holdout.py', 'recall_bridge.py', 'regret_updates.py',
                'run_recall_bridge.py', 'switch_recall.py', 'run_recall_warm_start.py',
                'run_recall_warm_holdout.py')


class HoldoutGame(Game):
    """Keep all 252 hand types and restrict bids in the house-rule game."""

    def __init__(self, menu):
        self.rules = Rules()
        self.hands, self.weights = zip(*hand_distribution(), strict=True)
        self.prior = tuple(weight / 7776 for weight in self.weights)
        self.bids = tuple(sorted(Bid(quantity, face, mode)
                                 for quantity, mode, faces in MENUS[menu][1] for face in faces))
        self.counts = tuple(tuple(contribution(hand, bid.face, bid.mode, self.rules) for bid in self.bids)
                            for hand in self.hands)
        self._actions = {(): self._legal(None)}
        self._actions.update((i, self._legal(bid)) for i, bid in enumerate(self.bids))


class HoldoutEvaluator(BridgeEvaluator):
    """The bridge evaluator with a 4,096-history budget for these menus."""

    def __init__(self, game):
        self.graph = PublicGraph(game, None, max_states=MAX_HISTORY_STATES)
        self.prior = np.asarray(game.prior)
        self.counts = np.asarray(game.counts).T
        self.minimum = [np.clip(bid.quantity - count, 0, 8) for bid, count in zip(game.bids, self.counts, strict=True)]
        self.zero = np.zeros_like(self.prior)


def holdout_summary(pairs):
    stats = summarize(pairs)
    del stats['fixture_gate']
    menus = []
    for menu, (label, _) in MENUS.items():
        cases = [p['methods'] for p in pairs if p['quantity'] == menu]
        ratios = [m['warm-switch'][-1]['score']['nashconv']/m['one'][-1]['score']['nashconv'] for m in cases]
        menus.append({'menu': label, 'one_ratios': ratios, 'median': median(ratios),
                      'wins': sum(ratio < 1. - 1e-12 for ratio in ratios)})
    one, cold = stats['comparisons'][-2:]
    stats['menus'] = menus
    stats['holdout_gate'] = (stats['max_cpu_error'] <= .05 and one['median_ratio'] <= .95
                             and one['max_ratio'] <= 1.10 and sum(m['wins'] for m in menus) >= 5
                             and all(m['median'] <= 1. for m in menus) and cold['median_ratio'] <= 1.)
    return stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir', type=Path, default=BASE/'outputs')
    out = parser.parse_args().out_dir
    out.mkdir(parents=True, exist_ok=True)
    w, c = perf_counter(), process_time()
    report = {
        'seeds': SEEDS, 'targets_cpu': TARGETS, 'methods': METHODS, 'block_size': BLOCK_SIZE,
        'max_blocks': MAX_BLOCKS, 'max_training_wall': MAX_TRAIN_WALL, 'max_history_states': MAX_HISTORY_STATES,
        'python': platform.python_version(), 'platform': platform.platform(), 'numpy': np.__version__,
        'openblas_threads': os.getenv('OPENBLAS_NUM_THREADS'),
        'sources': {name: digest((BASE/name).read_bytes().replace(b'\r\n', b'\n')) for name in SOURCE_FILES},
        'menus': [], 'pairs': [],
    }
    archive = {}
    for menu, (label, _) in MENUS.items():
        game = HoldoutGame(menu)
        evaluator = HoldoutEvaluator(game)
        report['menus'].append({'number': menu, 'label': label, 'bids': [asdict(b) for b in game.bids],
                                'hands': len(game.hands), 'histories': len(evaluator.graph.keys),
                                'opening_actions': len(game.actions(()))})
        for seed in SEEDS:
            report['pairs'].append(run_pair(game, evaluator, menu, seed, archive))
            print(f'Finished {label}, {seed}', flush=True)
    report['summary'] = holdout_summary(report['pairs'])
    path = out/ARCHIVE
    np.savez_compressed(path, **archive)
    report.update(archive=path.name, archive_sha256=digest(path.read_bytes()), wall_seconds=perf_counter()-w,
                  cpu_seconds=process_time()-c, peak_memory=peak_memory())
    (out/RECEIPT).write_text(json.dumps(report, indent=2, allow_nan=False)+'\n', encoding='utf-8', newline='\n')
    print(json.dumps(report['summary']), flush=True)


if __name__ == '__main__':
    main()
