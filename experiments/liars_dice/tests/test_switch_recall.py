import json
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from game import Game
from recall_bridge import BRIDGE_QUANTITIES, BridgeEvaluator, BridgeGame, BridgeLayout
from recall_training import RecallPolicy
from run_switch_recall import BASE, METHODS, SEEDS, TARGETS, digest, summarize
from switch_recall import SwitchGraph, SwitchLayout, inventory
from test_stratified_holdout import replay_score


class SwitchRecallTests(unittest.TestCase):
    def test_abstraction_edges_project_every_real_history(self):
        for q in BRIDGE_QUANTITIES:
            game = BridgeGame(q)
            graph = SwitchGraph(game)
            paths = [()]
            seen = set()
            for h in paths:
                seat = len(h)%2
                key = graph.key(seat, h)
                seen.add(key)
                row = graph.index[key]
                legal = game.actions(h)
                self.assertEqual(graph.actions[row], legal)
                for a, child in zip(legal, graph.children[row], strict=True):
                    if a < 0:
                        self.assertIsNone(child)
                        continue
                    new = (*h, a)
                    expected = new[-1:]
                    if h:
                        prev, last = game.bids[h[-1]], game.bids[a]
                        if prev.face == last.face and prev.mode != last.mode and last.quantity in (1, 2, 3, 4):
                            expected = new[-2:]
                    self.assertEqual(graph.keys[child], (1-seat, expected))
                    self.assertGreater(child, row)
                    paths.append(new)
            self.assertEqual(seen, set(graph.keys))

    def test_full_rule_inventory_and_archived_fixture_policies(self):
        out = BASE/'outputs'
        report = json.loads((out/'switch-recall.json').read_text(encoding='utf-8'))
        self.assertEqual(report['full_table_inventory']['switch'], inventory(SwitchGraph(Game())))
        self.assertEqual(report['summary'], summarize(report['pairs'], report['full_table_inventory']))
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
                layouts = {'one': BridgeLayout(game, 1), 'two': BridgeLayout(game, 2), 'switch': SwitchLayout(game)}
                self.assertCountEqual(pair['methods'], METHODS)
                for m, rows in pair['methods'].items():
                    self.assertEqual([r['target'] for r in rows], list(TARGETS))
                    self.assertGreater(rows[-1]['blocks'], rows[0]['blocks'])
                    self.assertTrue(all(r['cpu_s'] >= r['target'] for r in rows))
                    name = f'q{q}_s{seed}_{m}_cpu{TARGETS[-1]}'
                    names.append(name)
                    self.assertEqual(digest(tables[name].tobytes()), rows[-1]['policy_sha256'])
                    policy = RecallPolicy(layouts[m], tables[name])
                    score = evaluator.evaluate(policy)
                    if m == 'switch' and seed == SEEDS[0]:
                        for k, expected in replay_score(game, policy).items():
                            self.assertAlmostEqual(score[k], expected, places=12)
                    for k, v in score.items():
                        self.assertAlmostEqual(v, rows[-1]['score'][k], places=12)
        self.assertCountEqual(names, tables.files)


if __name__ == '__main__':
    unittest.main()
