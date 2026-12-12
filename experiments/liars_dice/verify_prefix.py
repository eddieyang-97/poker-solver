"""Independent replay of a feasible control attack and a relaxed candidate upper."""
import argparse
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter, process_time

import numpy as np

from run_fixed_strategy import peak_memory
from run_prefix_bounds import PrefixPolicy, load_targets


def replay(model, seat, reveal, deep_openings):
    """Alternate direct traversal. Batch initial observations, never later replies."""
    game = model.base.game
    prior = np.asarray(game.prior)
    hands = range(len(prior))

    def target(history):
        return np.asarray([model.policy(len(history) % 2, hand, history) for hand in hands])

    @lru_cache(None)
    def call(player, last):
        counts = np.array([row[last] for row in game.counts])
        loses = counts[:, None]+counts[None, :] >= game.bids[last].quantity
        return np.where(loses, -1., 1.) if player == seat else np.where(loses, 1., -1.)

    @lru_cache(None)
    def continuation(player, last):
        # Beyond the first reply the target depends only on player and last bid.
        legal = game.actions((last,))
        if player == seat and reveal:
            value = call(player, last).copy()
            for action in legal:
                if action != -1:
                    np.maximum(value, continuation(1-player, action), out=value)
            return value
        layout = model.base.layout
        node = layout.graph.index[(player, (last,))]
        probabilities = np.array([layout.row(model.base.data, node, h) for h in hands])
        value = np.zeros((len(prior), len(prior)))
        for action, row in zip(legal, probabilities.T, strict=True):
            future = call(player, last) if action == -1 else continuation(1-player, action)
            value += future*(row[:, None] if player == seat else row)
        return value

    def best_after(bid, beliefs):
        result = call(seat, bid) @ beliefs
        for raise_id in game.actions((bid,)):
            if raise_id != -1:
                np.maximum(result, continuation(1-seat, raise_id) @ beliefs, out=result)
        return result

    try:
        if seat == 0:
            best = np.full(len(prior), -np.inf)
            for bid in game.actions(()):
                total = np.zeros_like(prior)
                for move, row in zip(game.actions((bid,)), target((bid,)).T, strict=True):
                    mass = prior * row
                    if mass.any():
                        total += call(1, bid) @ mass if move == -1 else best_after(move, mass)
                np.maximum(best, total, out=best)
            return float(prior @ best)

        bids = game.actions(())
        weights = prior[:, None]*target(())
        deep = frozenset(deep_openings)
        result = np.column_stack([call(1, bid) @ weights[:, i] for i, bid in enumerate(bids)])
        # Fix a possible first raise. Only histories permitting it may use its value.
        legal = [game.actions((bid,)) for bid in bids]
        for action in sorted(set().union(*legal)-{-1}):
            indices = [i for i, row in enumerate(legal) if action in row and bids[i] not in deep]
            if indices:
                result[:, indices] = np.maximum(result[:, indices], continuation(0, action) @ weights[:, indices])
            indices = [i for i, row in enumerate(legal) if action in row and bids[i] in deep]
            if not indices:
                continue
            total = np.zeros((len(prior), len(indices)))
            history = (bids[indices[0]], action)
            for move, row in zip(game.actions(history), target(history).T, strict=True):
                mass = weights[:, indices]*row[:, None]
                total += call(0, action) @ mass if move == -1 else best_after(move, mass)
            result[:, indices] = np.maximum(result[:, indices], total)
        return float(prior @ result.sum(axis=1))
    finally:
        call.cache_clear()
        continuation.cache_clear()


def main(folder):
    started, cpu = perf_counter(), process_time()
    _, policy, _, _, openings, replies, targets = load_targets(folder)
    bounds = json.loads((folder/'bounds.json').read_bytes())
    result = {}
    for key, side in (('control', 'lower'), ('opening144_revealed8', 'upper')):
        opening, reply = targets[key]
        model = PrefixPolicy(policy, openings[opening], replies[reply])
        selected = bounds['stages'][f'seat1_{side}']['rows'][opening]['selected']
        actual = [replay(model, seat, side == 'upper', selected) for seat in (0, 1)]
        np.testing.assert_allclose(actual, bounds['targets'][key][side], rtol=0, atol=1e-11)
        result[key] = {side: actual, 'sum': sum(actual)}
        print(key, actual, flush=True)
    result.update(source_sha256_lf=sha256(Path(__file__).read_bytes().replace(b'\r\n', b'\n')).hexdigest(),
                  wall_seconds=perf_counter()-started, cpu_seconds=process_time()-cpu, peak=peak_memory())
    (folder/'replay.json').write_text(json.dumps(result, indent=2, allow_nan=False)+'\n', newline='\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir', type=Path, required=True)
    main(parser.parse_args().out_dir)
