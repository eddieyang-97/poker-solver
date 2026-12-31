"""Exact gap obstruction from missing responses and a dominance repair."""
import argparse
from dataclasses import asdict
from fractions import Fraction
from functools import lru_cache
from pathlib import Path
from time import perf_counter, process_time

import numpy as np

from game import Game, hand_distribution
from run_fixed_strategy import peak_memory
from restart_sparse import Trial, load_start, study
from solve_sparse import write_json
from sparse_audit import Policy, audit, load_archive, save_archive
from sparse_exact import certify
from train_defense import source_hashes


def missing(game, target, prefix):
    return [a for a in game.actions(prefix) if a >= 0 and prefix+(a,) not in target.rows]


def obstruction(pair):
    """Lower bound for ANY probabilities with the same holes and opening menu."""
    game = pair[0].game
    counts = np.array(game.counts).T
    chance = [w for _, w in hand_distribution()]

    def wins(target, prefix):
        bids = missing(game, target, prefix)
        # Pick one truthful bid per covered hand, regardless of opposing hand.
        forced = np.full(len(chance), -1)
        for a in bids:
            forced[(forced < 0) & (counts[a] >= game.bids[a].quantity)] = a
        weights = {}
        for a, w in zip(forced, chance, strict=True):
            if a >= 0:
                weights[int(a)] = weights.get(int(a), 0)+w
        return dict(rolls=sum(weights.values()), witnesses=weights)

    first = wins(pair[1], ())
    replies = {a: wins(pair[0], (a,)) for a in pair[0].rows[()][0]}
    least = min(row['rolls'] for row in replies.values())
    gap = Fraction(2*first['rolls']*least, 7776**2)
    return dict(opener=first, replies=replies, least_reply=least, floor=str(gap))


def guard(pair, *, stored=False):
    """Replace a certain loss only. Never look at the opponent's actual hand."""
    game = pair[0].game
    counts = np.array(game.counts).T
    order = sorted(range(len(game.bids)), key=lambda a: game.bids[a].rank, reverse=True)

    @lru_cache(None)
    def protect(a):
        # For a mirror deal, a bid of twice the current quantity is truthful.
        # Take the highest ranked truthful raise in that hypothetical deal.
        # This gives no guarantee against a different opposing hand.
        legal = set(game.actions((a,)))
        choices = {-1: []}
        for i in range(len(game.hands)):
            if counts[a, i] < game.bids[a].quantity:
                choices[-1].append(i)
                continue
            b = next(b for b in order if b in legal and 2*counts[b, i] >= game.bids[b].quantity)
            choices.setdefault(b, []).append(i)
        matrix = np.zeros((len(choices), len(game.hands)))
        for r, ids in enumerate(choices.values()):
            matrix[r, ids] = 1.
        return tuple(choices), matrix

    result = []
    for p in pair:
        rows = p.rows.copy()
        if stored:
            for h, (actions, row) in p.rows.items():
                if not h or -1 not in actions or len(actions) == 1:
                    continue
                call = actions.index(-1)
                last = h[-1]
                ids = np.flatnonzero((row[call] > 0) & (counts[last] >= game.bids[last].quantity))
                if not len(ids):
                    continue
                raises = sorted((b for b in actions if b >= 0),
                                key=lambda b: game.bids[b].rank, reverse=True)
                weights = np.rint(row*255).astype(int)
                for i in ids:
                    # Keep within the stored menu. If none is truthful
                    # against a mirror hand, take the lowest-ranked raise.
                    move = next((b for b in raises if 2*counts[b, i] >= game.bids[b].quantity), raises[-1])
                    weights[actions.index(move), i] += weights[call, i]
                    weights[call, i] = 0
                rows[h] = actions, weights/255
        prefixes = [()] if p.seat else [(a,) for a in p.rows[()][0]]
        for h in prefixes:
            for a in missing(game, p, h):
                if counts[a].max() >= game.bids[a].quantity:
                    rows[h+(a,)] = protect(a)
        result.append(Policy(game, p.seat, rows))
    return tuple(result)


def repair(seed, output, *, stored=False):
    """Verify a byte archive, export the guarded variant and price both seats."""
    if output.exists() and any(output.iterdir()):
        raise ValueError('Use a new or empty output folder')
    output.mkdir(parents=True, exist_ok=True)
    start, cpu = perf_counter(), process_time()
    game = Game()
    pair, original = load_start(seed, game)
    before = obstruction(pair)
    patched = guard(pair, stored=stored)
    sizes = [len(p.rows)-len(q.rows) for p, q in zip(patched, pair, strict=True)]
    path = output/'strategy.npz'
    digest = save_archive(path, patched)
    del patched, pair
    saved = load_archive(path, game)
    after = obstruction(saved)
    if after['floor'] != '0':
        raise ArithmeticError('Missing guaranteed response')
    result = audit(saved)
    proof = certify(saved, result)
    gains = [Fraction(a)-Fraction(b) for a, b in zip(original['exact']['attacks'], proof['attacks'], strict=True)]
    if min(gains) < 0:
        raise ArithmeticError('A guarded best response improved')
    archive = dict(sha256=digest, bytes=path.stat().st_size, denominator=255,
                   evaluation=result, exact=proof)
    report = dict(rules=asdict(game.rules), start_sha256=original['sha256'], start_exact=original['exact'],
                  sources_lf=source_hashes(('support_floor.py', 'game.py', 'sparse_audit.py',
                                            'sparse_exact.py', 'restart_sparse.py')),
                  before=before, after=after, extra_rows=sizes, stored=stored, archive=archive,
                  reductions=list(map(str, gains)), python_peak=peak_memory(),
                  wall_seconds=perf_counter()-start, cpu_seconds=process_time()-cpu)
    write_json(output/'report.json', report)
    return report


BASE = Path(__file__).resolve().parent
PLAN = {'advance': Trial(4096, 16, taper=True, opener_factor=20.)}


def advance(exe, output, *, completed=None):
    return study(exe, output, seed=BASE/'outputs/restart', schedule=PLAN, steps=768, completed=completed)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    train = commands.add_parser('advance')
    train.add_argument('exe', type=Path)
    train.add_argument('output', type=Path)
    fix = commands.add_parser('repair')
    fix.add_argument('seed', type=Path)
    fix.add_argument('output', type=Path)
    fix.add_argument('--stored', action='store_true')
    args = parser.parse_args()
    if args.output.exists() and any(args.output.iterdir()):
        parser.error('Use a new or empty output folder')
    if args.command == 'advance':
        report = advance(args.exe.resolve(strict=True), args.output)
    else:
        report = repair(args.seed, args.output, stored=args.stored)
    print(report['archive']['exact'])
