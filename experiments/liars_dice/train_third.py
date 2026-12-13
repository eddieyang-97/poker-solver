"""Train a complete three-decision prefix on the archived one-bid continuation."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter, process_time

import numpy as np

from game import Bid, Game
from prefix_bounds import frontier
from profile_values import ProfileValues
from run_fixed_strategy import peak_memory
from solve_round import load_policy
from third_decision import ThirdDecision
from train_defense import source_hashes
from train_prefix import POLICY


def train(folder, variant):
    start, cpu = perf_counter(), process_time()
    game = Game()
    policy, digest = load_policy(game, POLICY)
    profile = ProfileValues(game, (policy, policy))
    if variant == 'low':
        bids = [game.bids.index(Bid(3, face, 'fly')) for face in (2, 4, 6)]
        limit, cap = 5, 14
    else:
        bids = [game.bids.index(Bid(q, face, mode)) for q, mode in ((5, 'fly'), (3, 'zhai'))
                for face in range(2, 7)]
        limit, cap = 6, 7
    trainer = ThirdDecision(profile, frontier(profile, 1, True), bids, limit=limit, reply_cap=cap)
    opening, rows, trace = trainer.train(256)
    full = np.zeros_like(profile.rows[0])
    full[:, [game.actions(()).index(a) for a in bids]] = opening
    tables = {'opening': full}
    for (i, j), row in rows.items():
        a, b = bids[i], trainer.replies[i][j]
        legal = game.actions((a, b))
        table = np.zeros((profile.n, len(legal)))
        table[:, [legal.index(c) for c in trainer.menus[i, j]]] = row
        tables[f'{a}_{b}'] = table
    folder.mkdir(parents=True, exist_ok=True)
    path = folder/'third.npz'
    np.savez_compressed(path, **tables)
    report = dict(policy_sha256=digest, numpy=np.__version__, openings=bids, trace=trace,
                  sha256=sha256(path.read_bytes()).hexdigest(), width=8, variant=variant,
                  limit=limit, reply_cap=cap,
                  sources_lf=source_hashes(('train_third.py', 'third_decision.py', 'train_menus.py',
                                            'prefix_bounds.py', 'train_defense.py', 'strategic_reply.py',
                                            'profile_values.py', 'game.py', 'fixed_strategy.py', 'recall_training.py')),
                  cpu_seconds=process_time()-cpu, wall_seconds=perf_counter()-start, peak=peak_memory())
    (folder/'third.json').write_text(json.dumps(report, indent=2, allow_nan=False)+'\n', newline='\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir', type=Path, required=True)
    parser.add_argument('--variant', choices=('low', 'high'), required=True)
    args = parser.parse_args()
    train(args.out_dir, args.variant)
