import json
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from game import Game
from recall_bridge import BridgeLayout
from recall_training import RecallPolicy
from run_recall_warm_holdout import (
    ARCHIVE, BASE, MENUS, METHODS, RECEIPT, SEEDS, TARGETS, HoldoutEvaluator, HoldoutGame, digest, holdout_summary,
)
from switch_recall import SwitchLayout
from test_stratified_holdout import replay_score


class RecallWarmHoldoutTests(unittest.TestCase):
    def test_holdout_menus_preserve_full_game_rules(self):
        full = Game()
        for menu in MENUS:
            game = HoldoutGame(menu)
            indices = [full.bids.index(bid) for bid in game.bids]
            self.assertEqual(len(indices), 12)
            self.assertEqual(len(set(indices)), 12)
            self.assertEqual(game.hands, full.hands)
            self.assertEqual(game.prior, full.prior)
            np.testing.assert_array_equal(game.counts, np.asarray(full.counts)[:, indices])
            for history in ((), *((i,) for i in range(len(indices)))):
                legal = full.actions(tuple(indices[i] for i in history))
                actual = tuple(-1 if a == -1 else indices[a] for a in game.actions(history))
                self.assertEqual(actual, tuple(a for a in legal if a == -1 or a in indices))
            self.assertEqual({game.bids[a].mode for a in game.actions(())}, {'fly', 'zhai'})

    def test_archive_and_independent_full_history_scores(self):
        out = BASE/'outputs'
        report = json.loads((out/RECEIPT).read_text(encoding='utf-8'))
        self.assertEqual(report['summary'], holdout_summary(report['pairs']))
        for path, sha in report['sources'].items():
            self.assertEqual(digest((BASE/path).read_bytes().replace(b'\r\n', b'\n')), sha)
        self.assertEqual(report['archive'], ARCHIVE)
        self.assertEqual(digest((out/ARCHIVE).read_bytes()), report['archive_sha256'])
        self.assertCountEqual([(p['quantity'], p['seed']) for p in report['pairs']],
                              [(m, seed) for m in MENUS for seed in SEEDS])
        names = []
        with np.load(out/ARCHIVE, allow_pickle=False) as tables:
            for details in report['menus']:
                menu = details['number']
                game = HoldoutGame(menu)
                evaluator = HoldoutEvaluator(game)
                self.assertEqual(len(evaluator.graph.keys), details['histories'])
                layouts = {'one': BridgeLayout(game, 1), 'switch': SwitchLayout(game)}
                for pair in (p for p in report['pairs'] if p['quantity'] == menu):
                    seed, methods = pair['seed'], pair['methods']
                    self.assertCountEqual(methods, METHODS)
                    one, warm = methods['one'][0], methods['warm-switch'][0]
                    self.assertEqual(warm['coarse_prefix_blocks'], one['blocks'])
                    self.assertGreaterEqual(warm['cpu_s'], one['cpu_s'])
                    self.assertEqual(warm['blocks'], 0)
                    for key, value in warm['score'].items():
                        self.assertAlmostEqual(value, one['score'][key], places=12)
                    for method, rows in methods.items():
                        self.assertEqual([r['target_cpu'] for r in rows], list(TARGETS))
                        name = f'q{menu}_s{seed}_{method}_cpu{TARGETS[-1]}'
                        names.append(name)
                        self.assertEqual(rows[-1]['sha256'], digest(tables[name].tobytes()))
                        layout = layouts['one' if method == 'one' else 'switch']
                        policy = RecallPolicy(layout, tables[name])
                        score = evaluator.evaluate(policy)
                        for key, value in score.items():
                            self.assertAlmostEqual(value, rows[-1]['score'][key], places=12)
                        if method == 'warm-switch' and seed == SEEDS[0]:
                            for key, value in replay_score(game, policy).items():
                                self.assertAlmostEqual(value, score[key], places=12)
        self.assertCountEqual(names, tables.files)


if __name__ == '__main__':
    unittest.main()
