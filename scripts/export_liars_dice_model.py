"""Compile the validated research snapshot into data-only worker tables."""
import argparse
import hashlib
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
RESEARCH = ROOT/'experiments'/'liars_dice'
sys.path.insert(0, str(RESEARCH))
from streaming_analysis import load_snapshot  # noqa: E402


def export(snapshot, output):
    game, guide, target, model_id = load_snapshot(snapshot, generation=2)
    bids = np.array([(b.quantity, b.face, b.mode == 'zhai') for b in game.bids], dtype='u1')
    legal = np.zeros((len(bids)+1, len(bids)+1), dtype=bool)
    prior_choices = np.empty((len(bids)+1, 15, len(game.hands)), dtype='<i2')
    for row in range(len(bids)+1):
        history = () if row == 0 else (row-1,)
        legal[row, np.array(game.actions(history)) + 1] = True
        prior_choices[row] = [c.choices(0, history) for c in target.components[:15]]
    mixtures = np.zeros((3, 2, 23), dtype='<f8')
    for index, model in enumerate((target.components[15].target, target.components[19].target, target)):
        mixtures[index, :, :len(model.components)] = model.weights
    heuristic = [(c.threshold, -1. if c.aspiration is None else c.aspiration, c.tremble)
                 for c in target.components[15:]]
    output.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(output, bids=bids, legal=legal, prior_choices=prior_choices, mixtures=mixtures,
                        heuristic=np.array(heuristic, dtype='<f8'), hands=np.array(game.hands, dtype='u1'),
                        counts=guide.counts.astype('u1'), weights=np.rint(guide.prior*7776).astype('<i2'),
                        model_id=np.array(model_id))
    print(f'{model_id} {hashlib.sha256(output.read_bytes()).hexdigest()} {output.stat().st_size}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT/'poker_spot'/'data'/'liars_dice_v1.npz')
    args = parser.parse_args()
    export((RESEARCH/'outputs'/'analysis-model.json').read_bytes(), args.output)
