import json
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from recall_bridge import BRIDGE_QUANTITIES, BridgeEvaluator, BridgeGame, BridgeLayout
from recall_training import RecallPolicy
from regret_updates import RegretUpdateTrainer
from run_recall_warm_start import BASE, BLOCK_SIZE, METHODS, SEEDS, TARGETS, digest, project_policy, summarize
from run_recall_bridge import profile_sampler
from switch_recall import SwitchLayout, SwitchTrainer
from test_stratified_holdout import replay_score


class RecallWarmStartTests(unittest.TestCase):
    def test_projected_policy_matches_every_public_history(self):
        for q in BRIDGE_QUANTITIES:
            game = BridgeGame(q)
            trainer = RegretUpdateTrainer(game, 1, SEEDS[0], 'signed-linear')
            sampler = profile_sampler(game)
            for _ in range(11):
                trainer.step(sampler(trainer.rng))
            coarse = trainer.freeze()
            target = SwitchTrainer(game, SEEDS[0])
            project_policy(coarse, target)
            np.testing.assert_array_equal(target.regret*BLOCK_SIZE, target.average)
            projected = target.freeze()
            paths = [()]
            for history in paths:
                seat = len(history)%2
                expected = coarse.actions(seat, history)
                actual = projected.actions(seat, history)
                self.assertEqual(expected.keys(), actual.keys())
                for action, row in actual.items():
                    np.testing.assert_allclose(row, expected[action], rtol=0, atol=3e-16)
                paths.extend((*history, action) for action in game.actions(history) if action >= 0)
            self.assertEqual(target.iterations, 0)
            target.step(sampler(target.rng))
            with self.assertRaises(ValueError):
                project_policy(coarse, target)

    def test_receipt_checks_projection_and_replays_every_final_table(self):
        out = BASE/'outputs'
        report = json.loads((out/'recall-warm-start.json').read_text(encoding='utf-8'))
        self.assertEqual(report['summary'], summarize(report['pairs']))
        for name, sha in report['sources'].items():
            self.assertEqual(sha, digest((BASE/name).read_bytes().replace(b'\r\n', b'\n')))
        self.assertCountEqual([(p['quantity'], p['seed']) for p in report['pairs']],
                              [(q, seed) for q in BRIDGE_QUANTITIES for seed in SEEDS])
        path = out/report['archive']
        self.assertEqual(digest(path.read_bytes()), report['archive_sha256'])
        names = []
        with np.load(path, allow_pickle=False) as tables:
            for pair in report['pairs']:
                q, seed = pair['quantity'], pair['seed']
                game = BridgeGame(q)
                evaluator = BridgeEvaluator(game)
                one, warm = pair['methods']['one'][0], pair['methods']['warm-switch'][0]
                self.assertGreaterEqual(warm['cpu_s'], one['cpu_s'])
                self.assertEqual(warm['coarse_prefix_blocks'], one['blocks'])
                self.assertEqual(warm['blocks'], 0)
                for key, score in one['score'].items():
                    self.assertAlmostEqual(score, warm['score'][key], places=13)
                self.assertCountEqual(pair['methods'], METHODS)
                for method, rows in pair['methods'].items():
                    self.assertEqual([r['target_cpu'] for r in rows], list(TARGETS))
                    self.assertEqual([r['blocks'] for r in rows], sorted(r['blocks'] for r in rows))
                    self.assertTrue(all(r['cpu_s'] >= r['target_cpu'] for r in rows))
                    name = f'q{q}_s{seed}_{method}_cpu{TARGETS[-1]}'
                    names.append(name)
                    self.assertEqual(digest(tables[name].tobytes()), rows[-1]['sha256'])
                    layout = BridgeLayout(game, 1) if method == 'one' else SwitchLayout(game)
                    policy = RecallPolicy(layout, tables[name])
                    score = evaluator.evaluate(policy)
                    if method == 'warm-switch' and seed == SEEDS[0]:
                        for key, expected in replay_score(game, policy).items():
                            self.assertAlmostEqual(score[key], expected, places=12)
                    for key, actual in score.items():
                        self.assertAlmostEqual(actual, rows[-1]['score'][key], places=12)
        self.assertCountEqual(names, tables.files)


if __name__ == '__main__':
    unittest.main()
