"""Build the bounded release tables from the reviewed research reports."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT/'experiments'/'liars_dice'
sys.path.insert(0, str(LAB))
from game import Game
from opening_audit import DecisionAudit
from solve_round import load_policy
from profile_values import ProfileValues

FILES = ('open-120000.json', 'ordinary-120000.json', 'switch-65536.json')


def export(destination):
    game = Game()
    out = LAB/'outputs'
    policy, fingerprint = load_policy(game, out/'native-training/native-linear-490221.npz')
    profile = ProfileValues(game, (policy, policy))
    tables = {'policy': fingerprint}
    for i, name in enumerate(FILES):
        path = out/'refined-decisions'/name
        audit = DecisionAudit.load(game, path, fingerprint, profile)
        if len(audit.index) != 252 or audit.gap > .02 or audit.regrets.max() > .02:
            raise ValueError('Every hand and public gap must pass before export')
        tables[f'history{i}'] = np.asarray(audit.history, dtype=np.int16)
        tables[f'actions{i}'] = np.asarray(audit.actions, dtype=np.int16)
        tables[f'probabilities{i}'] = audit.probabilities
        tables[f'regrets{i}'] = audit.regrets
        tables[f'gap{i}'] = audit.gap
    np.savez_compressed(destination, **tables)
    print(json.dumps({'sha256': sha256(destination.read_bytes()).hexdigest(), 'policy': fingerprint,
                      'bytes': destination.stat().st_size}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    export(parser.parse_args().output)
