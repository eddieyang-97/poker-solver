"""A necessary equilibrium condition using pure hands and bids of seven 斋."""
import argparse
from dataclasses import asdict
from fractions import Fraction
from pathlib import Path

import numpy as np

from game import Bid, Game
from restart_sparse import load_start
from solve_sparse import write_json
from sparse_audit import Policy, audit, load_archive, save_archive
from sparse_exact import certify
from train_defense import source_hashes


def covered_faces(pair):
    """For which pure hands can both players deviate safely off the diagonal?"""
    game = pair[0].game
    prefixes = [()] + [(a,) for a in pair[0].rows[()][0]]
    covered = []
    for face in range(1, 7):
        bid = game.bids.index(Bid(7, face, 'zhai'))
        other = np.array([hand != (face,)*5 for hand in game.hands])
        for h in prefixes:
            if bid not in game.actions(h):
                break
            target = pair[1-len(h)]
            moves, weights = target.rows.get(h+(bid,), target.fallback)
            if any(a != -1 and row[other].any() for a, row in zip(moves, weights, strict=True)):
                break
        else:
            covered.append(face)
    return covered


def seven_floor(pair):
    faces = covered_faces(pair)
    k = len(faces)
    # k*(k-1) distinct pure pairs gain two. At worst the k diagonal
    # pairs lose two. Deals with just one deviation cannot lose.
    gap = Fraction(max(0, 2*k*(k-2)), 7776**2)
    return dict(faces=faces, floor=str(gap))


def counter(pair):
    """A deliberate exception for four matching dice. This may backfire."""
    game = pair[0].game
    result = []
    for p in pair:
        rows = p.rows.copy()
        prefixes = [()] if p.seat == 1 else [(a,) for a in rows[()][0]]
        for h in prefixes:
            for face in range(1, 7):
                a = game.bids.index(Bid(7, face, 'zhai'))
                if a not in game.actions(h):
                    raise ValueError('Seven must be legal after every opening')
                actions, row = rows.get(h+(a,), p.fallback)
                weights = row.copy()
                pure = game.hands.index((face,)*5)
                for i, hand in enumerate(game.hands):
                    if hand.count(face) != 4:
                        continue
                    # Price against the hypothesized pure hand. Wild bonuses
                    # can make 13 fly a higher true raise than 11 zhai.
                    b = max((m for m in game.actions((a,)) if m >= 0 and
                             game.counts[i][m]+game.counts[pure][m] >= game.bids[m].quantity),
                            key=lambda m: game.bids[m].rank)
                    if b not in actions:
                        actions = (*actions, b)
                        weights = np.vstack((weights, np.zeros(len(game.hands))))
                    weights[:, i] = 0.
                    weights[actions.index(b), i] = 1.
                rows[h+(a,)] = actions, weights
        result.append(Policy(game, p.seat, rows))
    return tuple(result)


def experiment(seed, output):
    if output.exists() and any(output.iterdir()):
        raise ValueError('Use a new or empty output folder')
    output.mkdir(parents=True, exist_ok=True)
    game = Game()
    pair, original = load_start(seed, game)
    before = seven_floor(pair)
    path = output/'strategy.npz'
    digest = save_archive(path, counter(pair))
    del pair
    saved = load_archive(path, game)
    result = audit(saved)
    exact = certify(saved, result)
    report = dict(start_sha256=original['sha256'], start_exact=original['exact'],
                  rules=asdict(game.rules), before=before, after=seven_floor(saved),
                  sources_lf=source_hashes(('seven_zhai.py', 'game.py', 'sparse_audit.py',
                                            'sparse_exact.py', 'restart_sparse.py')),
                  archive=dict(sha256=digest, bytes=path.stat().st_size,
                               denominator=255, evaluation=result, exact=exact))
    write_json(output/'report.json', report)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('seed', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    print(experiment(args.seed, args.output)['archive']['exact'])
