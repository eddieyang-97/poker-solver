"""Compare first-reply menus while holding the opening and later play fixed."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from time import perf_counter, process_time

import numpy as np

from prefix_bounds import frontier, scores
from prefix_defense import Defense
from run_fixed_strategy import peak_memory
from run_prefix_bounds import load_targets
from train_defense import source_hashes
from train_prefix import BASE

PAIRED = BASE/'outputs/paired-prefix'
SCHEDULE = (('popular', 96), ('mixed', 96), ('high', 96), ('fly', 96),
            ('popular', 512), ('mixed', 512))


def selected_raises(game, bid, original, name):
    legal = game.actions((bid,))
    popular = np.argsort(-(np.asarray(game.prior) @ original[:, 1:]), kind='stable')+1

    def block(quantity, mode):
        return [i for i, action in enumerate(legal) if action != -1
                and game.bids[action].mode == mode and game.bids[action].quantity == quantity
                and game.bids[action].face != 1]

    if name == 'popular':
        order = []
    elif name == 'mixed':
        order = list(popular[:3])+block(5, 'fly')+block(4, 'zhai')
    elif name == 'high':
        order = block(5, 'fly')+block(6, 'fly')+block(4, 'zhai')
    elif name == 'fly':
        order = block(4, 'fly')+block(5, 'fly')+block(6, 'fly')
    else:
        raise ValueError('Unknown menu')
    return list(dict.fromkeys(order+list(popular)))[:15]


def menu_prior(game, original, bids, name):
    # Defense chooses its menu by prior mass. Encode an explicit order as
    # decreasing weights. Training starts at uniform regret matching and
    # overwrites every selected row. All other histories retain the control.
    reference = original.copy()
    for bid in bids:
        columns = selected_raises(game, bid, original[bid], name)
        weights = np.arange(len(columns), 0, -1, dtype=float)
        row = np.zeros_like(original[bid])
        row[:, columns] = weights/weights.sum()
        reference[bid] = row
    return reference


def train(folder):
    start, cpu = perf_counter(), process_time()
    profile, _, digest, _, _, replies, _ = load_targets(PAIRED)
    game = profile.game
    prior = np.asarray(game.prior)
    original = replies['original']
    bids = [a for a in game.actions(()) if game.bids[a].quantity <= 4]
    values = frontier(profile, 0, True)
    _, baseline = scores(profile, (), prior, original, values, deepen=True)
    report = dict(policy_sha256=digest, openings=bids, width=16, runs={}, numpy=np.__version__,
                  threads=os.getenv('OPENBLAS_NUM_THREADS'),
                  sources_lf=source_hashes(('train_menus.py', 'prefix_defense.py', 'prefix_bounds.py',
                                            'game.py', 'profile_values.py', 'run_prefix_bounds.py',
                                            'strategic_reply.py', 'train_defense.py')))
    folder.mkdir(parents=True, exist_ok=True)
    for name, steps in SCHEDULE:
        before, clock = perf_counter(), process_time()
        reference = menu_prior(game, original, bids, name)
        defense = Defense(profile, values, reference, baseline, bids, report['width'])
        result, trace = defense.train(steps)
        key = f'{name}-{steps}'
        path = folder/f'{key}.npz'
        np.savez_compressed(path, **{str(a): result[a] for a in bids})
        report['runs'][key] = dict(trace=trace, sha256=sha256(path.read_bytes()).hexdigest(),
                                   wall_seconds=perf_counter()-before, cpu_seconds=process_time()-clock)
        print(key, trace[-1], flush=True)
    report.update(wall_seconds=perf_counter()-start, cpu_seconds=process_time()-cpu, peak=peak_memory())
    (folder/'menus.json').write_text(json.dumps(report, indent=2, allow_nan=False)+'\n', newline='\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir', type=Path, required=True)
    train(parser.parse_args().out_dir)
