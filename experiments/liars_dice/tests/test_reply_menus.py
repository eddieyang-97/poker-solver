"""Check menu selection, frozen policy support, and archived response evidence."""
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest

import numpy as np

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
from game import Game
from run_reply_menus import load_menus
from train_defense import initial_replies
from train_menus import PAIRED, SCHEDULE, menu_prior, selected_raises


class MenuTests(unittest.TestCase):
    def test_mixed_menu_uses_legal_switches_and_ranked_fallback(self):
        game = Game()
        for bid in game.actions(()):
            if game.bids[bid].quantity > 4:
                continue
            legal = game.actions((bid,))
            # Concentrate the old policy on the last three raises in reverse order.
            row = np.zeros((len(game.hands), len(legal)))
            row[:, -3:] = [.1, .3, .6]
            columns = selected_raises(game, bid, row, 'mixed')
            self.assertEqual(len(set(columns)), 15)
            self.assertNotIn(0, columns)
            self.assertEqual(columns[:3], list(range(len(legal)-1, len(legal)-4, -1)))
            selected = {legal[j] for j in columns}
            for a in legal[1:]:
                b = game.bids[a]
                if b.face != 1 and (b.quantity, b.mode) in ((5, 'fly'), (4, 'zhai')):
                    self.assertIn(a, selected)
            reference = menu_prior(game, {bid: row}, [bid], 'mixed')
            self.assertEqual(np.argsort(-reference[bid][0])[:15].tolist(), columns)
            np.testing.assert_allclose(reference[bid].sum(axis=1), 1., rtol=0, atol=1e-12)

    def test_all_saved_replies_and_intervals(self):
        folder = BASE/'outputs/reply-menus'
        profile, _, _, targets, training = load_menus(folder)
        comparison = json.loads((folder/'comparison.json').read_bytes())
        original = initial_replies(profile)
        for report in (training, comparison):
            for path, expected in report['sources_lf'].items():
                self.assertEqual(sha256((BASE/path).read_bytes().replace(b'\r\n', b'\n')).hexdigest(), expected)
        self.assertEqual(comparison['opening_sha256'], sha256((PAIRED/'opening144.npy').read_bytes()).hexdigest())
        self.assertEqual(set(targets), set(comparison['targets']))
        self.assertEqual(training['openings'], [a for a in original if profile.game.bids[a].quantity <= 4])
        rows = comparison['targets']
        for name, steps in SCHEDULE:
            key = f'{name}-{steps}'
            for bid, row in targets[key].items():
                if bid in training['openings']:
                    allowed = {0, *selected_raises(profile.game, bid, original[bid], name)}
                    self.assertTrue(set(np.flatnonzero(row.any(axis=0))) <= allowed)
                else:
                    np.testing.assert_array_equal(row, original[bid])
            trace = training['runs'][key]['trace']
            self.assertEqual(trace[-1]['step'], steps)
            self.assertAlmostEqual(trace[-1]['upper'], rows[key]['upper'][0], places=11)
            for side in ('lower', 'upper'):
                self.assertEqual(rows[key][side][1], rows['control'][side][1])
                self.assertAlmostEqual(sum(rows[key][side]), rows[key][f'nashconv_{side}'])
                self.assertAlmostEqual(sum(rows[key][f'{side}_attack_openings'].values()), 1.)
        best = min(rows, key=lambda k: rows[k]['nashconv_upper'])
        self.assertEqual(comparison['verified'], best)
        for side in ('lower', 'upper'):
            self.assertAlmostEqual(comparison[f'replay_{side}'], rows[best][side][0], places=11)
        self.assertLess(rows[best]['nashconv_upper'], rows['control']['nashconv_lower'])


if __name__ == '__main__':
    unittest.main()
