"""Price complete third-decision policies and replay the changed seat by opening."""
import argparse
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter, process_time

import numpy as np

from prefix_bounds import frontier, scores
from run_fixed_strategy import peak_memory
from run_prefix_bounds import PrefixPolicy, check_order
from run_reply_menus import load_menus
from train_defense import source_hashes
from train_prefix import BASE
from verify_prefix import replay

MENUS = BASE/'outputs/reply-menus'


class ThirdPolicy(PrefixPolicy):
    def __init__(self, base, opening, replies, counters):
        super().__init__(base, opening, replies)
        self.counters = counters

    def policy(self, player, hand, history):
        if len(history) == 2 and history in self.counters:
            if player != 0:
                raise ValueError('Wrong player to act')
            return self.counters[history][hand].copy()
        return super().policy(player, hand, history)


def load_third(folder):
    profile, policy, _, targets, training = load_menus(MENUS)
    game = profile.game
    report = json.loads((folder/'third.json').read_bytes())
    path = folder/'third.npz'
    if (report['policy_sha256'] != training['policy_sha256']
            or sha256(path.read_bytes()).hexdigest() != report['sha256']):
        raise ValueError('Wrong policy or archive')
    bids = report['openings']
    columns = [game.actions(()).index(a) for a in bids]
    counters = {}
    keys = {'opening'}
    with np.load(path, allow_pickle=False) as archive:
        def read(key, width):
            row = archive[key]
            if (row.dtype != np.float64 or row.shape != (profile.n, width)
                    or not np.isfinite(row).all() or (row < 0).any()
                    or not np.allclose(row.sum(axis=1), 1., rtol=0, atol=1e-12)):
                raise ValueError('Invalid strategy row')
            return row

        opening = read('opening', len(game.actions(())))
        if len(set(bids)) != len(bids) or np.delete(opening, columns, axis=1).any():
            raise ValueError('Unexpected opening support')
        for a in bids:
            for b in game.actions((a,))[1:]:
                width = len(game.actions((a, b)))
                if game.bids[b].quantity <= report['limit']:
                    keys.add(f'{a}_{b}')
                    counters[a, b] = read(f'{a}_{b}', width)
                else:
                    row = np.zeros((profile.n, width))
                    row[:, 0] = 1.
                    counters[a, b] = row
        if set(archive.files) != keys:
            raise ValueError('Unexpected counterbid archive')
    return profile, ThirdPolicy(policy, opening, targets['mixed-512'], counters), report


def verify_responses(model, bids, reveal):
    """Recursive seat-one replay. Share only the suffix after a second raise."""
    game = model.base.game
    p = np.asarray(game.prior)
    hands = range(len(p))

    @lru_cache(None)
    def call(actor, last):
        counts = np.array([row[last] for row in game.counts])
        truth = counts[:, None]+counts[None, :] >= game.bids[last].quantity
        return np.where(truth, -1., 1.) if actor == 1 else np.where(truth, 1., -1.)

    @lru_cache(None)
    def suffix(actor, last):
        legal = game.actions((last,))
        if actor == 1 and reveal:
            best = call(1, last).copy()
            for action in legal[1:]:
                np.maximum(best, suffix(0, action), out=best)
            return best
        layout = model.base.layout
        node = layout.graph.index[actor, (last,)]
        rows = np.array([layout.row(model.base.data, node, h) for h in hands])
        value = np.zeros((len(p), len(p)))
        for action, row in zip(legal, rows.T, strict=True):
            future = call(actor, last) if action == -1 else suffix(1-actor, action)
            value += future*(row[:, None] if actor == 1 else row)
        return value

    def response(a):
        mass = p*model.opening[:, game.actions(()).index(a)]
        best = call(1, a) @ mass
        for b in game.actions((a,))[1:]:
            rows = np.array([model.policy(0, h, (a, b)) for h in hands])
            total = call(0, b) @ (mass*rows[:, 0])
            for c, row in zip(game.actions((a, b))[1:], rows.T[1:], strict=True):
                posterior = mass*row
                if not posterior.any():
                    continue
                value = call(1, c) @ posterior
                for d in game.actions((a, b, c))[1:]:
                    np.maximum(value, suffix(0, d) @ posterior, out=value)
                total += value
            np.maximum(best, total, out=best)
        return float(p @ best)

    try:
        return {a: response(a) for a in bids}
    finally:
        suffix.cache_clear()
        call.cache_clear()


def evaluate(folder):
    start, cpu = perf_counter(), process_time()
    profile, model, training = load_third(folder)
    control = json.loads((MENUS/'comparison.json').read_bytes())['targets']['mixed-512']
    game = profile.game
    prior = np.asarray(game.prior)
    report = dict(sha256=training['sha256'], replies='mixed-512',
                  replies_sha256=sha256((MENUS/'mixed-512.npz').read_bytes()).hexdigest(),
                  sources_lf=source_hashes(('run_third.py', 'run_reply_menus.py', 'run_prefix_bounds.py',
                                            'prefix_bounds.py', 'verify_prefix.py', 'run_profile_response.py')))
    for reveal, label in ((False, 'lower'), (True, 'upper')):
        values = frontier(profile, 1, reveal)
        ev = response = 0.
        details = {}
        # Score the on-path openings separately. No posterior is pooled.
        for a in training['openings']:
            col = game.actions(()).index(a)
            mass = prior*model.opening[:, col]
            counters = {b: model.counters[a, b] for b in game.actions((a,))[1:]}
            one, two = scores(profile, (a,), mass, counters, values, deepen=True)
            check_order(one, two, reveal)
            result = float(prior @ two.max(axis=1))
            response += result
            ev += float(prior @ (one*model.replies[a]).sum(axis=1))
            details[a] = dict(mass=float(mass.sum()), response=result, challenge=float(prior @ one[:, 0]))
        del values
        if not reveal:
            report['profile_ev'] = [-ev, ev]
        else:
            gap = response-training['trace'][-1]['objective']
            if gap < -1e-11 or (training['reply_cap'] == 14 and gap > 1e-11):
                raise ArithmeticError('Trainer and complete policy disagree')
            report['omitted_reply_cost'] = gap
        for a, actual in verify_responses(model, training['openings'], reveal).items():
            np.testing.assert_allclose(actual, details[a]['response'], rtol=0, atol=1e-11)
            details[a]['replay'] = actual
        # Seat one's replies and all later seat-one decisions are unchanged.
        attack = replay(model, 0, reveal, [])
        np.testing.assert_allclose(attack, control[label][0], rtol=0, atol=1e-11)
        report[label] = [attack, response]
        report[f'{label}_openings'] = details
        report[f'nashconv_{label}'] = attack+response
        print(label, report[label], attack+response, flush=True)
    for value, lower, upper in zip(report['profile_ev'], report['lower'], report['upper'], strict=True):
        if not -1-1e-11 <= value <= lower+1e-11 <= upper+2e-11 <= 1+3e-11:
            raise ArithmeticError('Inconsistent response bounds')
    report.update(width=report['nashconv_upper']-report['nashconv_lower'],
                  cpu_seconds=process_time()-cpu, wall_seconds=perf_counter()-start, peak=peak_memory())
    (folder/'evaluation.json').write_text(json.dumps(report, indent=2, allow_nan=False)+'\n', newline='\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir', type=Path, required=True)
    evaluate(parser.parse_args().out_dir)
