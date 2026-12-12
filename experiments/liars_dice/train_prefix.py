"""Recover both opening strategies from the full-action one-reply experiment."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter, process_time

import numpy as np

from game import Game
from native_reply import train_reply
from profile_values import ProfileValues
from run_fixed_strategy import peak_memory
from run_profile_response import GreedyResponse
from solve_round import load_policy
from strategic_reply import refine_rows

BASE = Path(__file__).resolve().parent
POLICY = BASE/'outputs/native-training/native-linear-490221.npz'
OPENING = BASE/'outputs/refined-decisions/open-120000.json'


def train(library, output):
    start, cpu = perf_counter(), process_time()
    game = Game()
    policy, digest = load_policy(game, POLICY)
    protocol = json.loads(OPENING.with_name('continuation-protocol.json').read_bytes())
    if digest != protocol['policy_sha256']:
        raise ValueError('Wrong continuation model')
    profile = ProfileValues(game, (policy, policy))
    fixed = GreedyResponse(profile, 0)
    prior = np.asarray(game.prior)
    root = game.actions(())
    legal = {a: game.actions((a,)) for a in root}
    blueprint = {a: profile.rows[profile._node(1, (a,))] for a in root}
    blueprint[-1] = profile.rows[0]
    counts = np.ascontiguousarray(np.column_stack((profile.counts, profile.counts)), dtype=np.int32)
    quantities = np.asarray([b.quantity for b in game.bids], dtype=np.int32)

    def cutoff(action, reply):
        return -action-1 if reply == -1 else profile._node(0, (reply,))

    report = json.loads(OPENING.read_bytes())
    first, replies = train_reply(library, fixed.values, root, legal, cutoff, counts, quantities,
                                 (prior, prior), blueprint, report['blocks'], protocol['seed'])
    values = np.zeros_like(first)
    for i, (action, reply) in enumerate(zip(root, replies, strict=True)):
        node = profile._node(1, (action,))
        for j, child in enumerate(profile.graph.children[node]):
            values[:, i] += fixed.payoff(1, (action,), child) @ (prior*reply[:, j])
    refined, changed = refine_rows(first, values, protocol['tolerance'])
    saved = np.array(report['private_rows']['probabilities'])
    error = float(np.max(np.abs(refined-saved)))
    if not np.isfinite(error) or error > 1e-12 or changed.tolist() != report['refined_hands']:
        raise ArithmeticError(f'Opening differs from the saved audit by {error}')
    output.mkdir(parents=True, exist_ok=True)
    path = output/'first-replies.npz'
    np.savez_compressed(path, **{str(a): row for a, row in zip(root, replies, strict=True)})
    sources = ('game.py', 'native_reply.py', 'native_reply.cpp', 'profile_values.py', 'run_profile_response.py',
               'strategic_reply.py', 'fixed_strategy.py', 'recall_training.py', 'solve_round.py', 'train_prefix.py')
    receipt = dict(blocks=report['blocks'], seed=protocol['seed'], policy_sha256=digest,
                   library_sha256=sha256(library.read_bytes()).hexdigest(),
                   sources_lf={s: sha256((BASE/s).read_bytes().replace(b'\r\n', b'\n')).hexdigest() for s in sources},
                   opening_error=error, replies_sha256=sha256(path.read_bytes()).hexdigest(),
                   cpu_seconds=process_time()-cpu, wall_seconds=perf_counter()-start, peak=peak_memory())
    (output/'training.json').write_text(json.dumps(receipt, indent=2, allow_nan=False)+'\n', newline='\n')
    print(receipt)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--library', type=Path, required=True)
    parser.add_argument('--out-dir', type=Path, required=True)
    args = parser.parse_args()
    train(args.library, args.out_dir)
