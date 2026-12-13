"""Check attack guarantees and the deeper policy against original game histories."""
from hashlib import sha256
import json
from pathlib import Path
import sys
import unittest

import numpy as np

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
from prefix_bounds import frontier
from profile_values import ProfileValues
from recall_ablation import HouseFixture
from recall_training import Layout, RecallPolicy
from run_third import MENUS, ThirdPolicy, load_third, verify_responses
from suffix_floor import counterplans, opener_attack, responder_attack
from test_prefix_bounds import exhaustive
from third_decision import ThirdDecision
from train_defense import initial_replies


class HistoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.game = HouseFixture(2)
        cls.p = np.asarray(cls.game.prior)
        layout = Layout(cls.game)
        data = np.random.default_rng(490413).random(layout.entries)
        for start, end in zip(layout.offsets[:-1], layout.offsets[1:], strict=True):
            row = data[start:end].reshape(len(cls.p), -1)
            row /= row.sum(axis=1, keepdims=True)
        cls.base = RecallPolicy(layout, data)
        cls.profile = ProfileValues(cls.game, (cls.base, cls.base))

    def terminal(self, history):
        # Rows are opener hands. Utility belongs to the opener.
        return np.array([[self.game.payoff(history, (i, j), len(history)%2)
                          for j in range(len(self.p))] for i in range(len(self.p))])

    def suffix(self, history):
        options = [self.terminal(history) if move == -1 else self.suffix(history+(move,))
                   for move in self.game.actions(history)]
        rows = np.array([self.base.policy(len(history)%2, h, history) for h in range(len(self.p))])
        return np.einsum('aij,ja->ij' if len(history)%2 else 'aij,ia->ij', options, rows)

    def test_single_step_witnesses_against_all_first_moves(self):
        # Independently construct the first pure attacks, then price them
        # against the minimizing move per defender hand, including off-path raises.
        game, p = self.game, self.p
        root = game.actions(())
        def choose(options, weights):
            options = np.array(options)
            best = (options @ weights).argmax(axis=0)
            return options[best, np.arange(len(p))]

        values = frontier(self.profile, 1, False)
        opener = []
        responder = []
        for a in root:
            first = [self.terminal((a,))]
            second = [-first[0].T]
            for b in game.actions((a,))[1:]:
                # Opener's best second decision against uniform first replies.
                options = [self.terminal((a, b)) if c == -1 else self.suffix((a, b, c))
                           for c in game.actions((a, b))]
                first.append(choose(options, p))
                # Responder's second decision uses only the fixed counterbid evidence.
                plan = np.zeros_like(first[0])
                for k, c in enumerate(game.actions((a, b))):
                    row = np.array([self.base.policy(0, h, (a, b))[k] for h in range(len(p))])
                    if c == -1:
                        plan -= self.terminal((a, b)).T*row
                    else:
                        options = [-self.terminal((a, b, c)).T if d == -1 else -self.suffix((a, b, c, d)).T
                                   for d in game.actions((a, b, c))]
                        plan += choose(options, p*row)*row
                np.testing.assert_allclose(plan, counterplans(self.profile, values, b), rtol=0, atol=1e-12)
                second.append(plan)
            opener.append(np.array(first))
            responder.append(choose(second, p))
        opening = np.argmax([row.mean(axis=0) @ p for row in opener], axis=0)
        guarantee = sum(p @ np.min((p*(opening == i)) @ row, axis=0) for i, row in enumerate(opener))
        self.assertAlmostEqual(guarantee, opener_attack(self.profile, root, 1)[0]['lower'], places=12)
        guarantee = p @ np.min(p @ np.array(responder), axis=0)
        self.assertAlmostEqual(guarantee, responder_attack(self.profile, 1)[0]['lower'], places=12)

    def test_history_specific_counterbids(self):
        profile, game = self.profile, self.game
        bids = game.actions(())[:2]
        replies = initial_replies(profile)
        for reveal in (False, True):
            trainer = ThirdDecision(profile, frontier(profile, 1, reveal), bids)
            opening, rows, trace = trainer.train(8)
            full = np.zeros_like(profile.rows[0])
            full[:, :2] = opening
            counters = {}
            for (i, j), row in rows.items():
                a, b = bids[i], trainer.replies[i][j]
                legal = game.actions((a, b))
                table = np.zeros((len(self.p), len(legal)))
                table[:, [legal.index(c) for c in trainer.menus[i, j]]] = row
                counters[a, b] = table
            model = ThirdPolicy(self.base, full, replies, counters)
            expected = exhaustive(game, model, full, replies, 1, 2, reveal)
            self.assertAlmostEqual(self.p @ expected, trace[-1]['objective'], places=12)
            actual = verify_responses(model, bids, reveal)
            self.assertAlmostEqual(sum(actual.values()), self.p @ expected, places=12)
            limited = ThirdDecision(profile, frontier(profile, 1, reveal), bids, reply_cap=2)
            self.assertLessEqual(limited.attack(opening, rows)[0], self.p @ expected+1e-12)
            self.assertAlmostEqual(trainer.attack(opening, rows)[0], trace[-1]['objective'], places=12)
        with self.assertRaises(ValueError):
            ThirdDecision(profile, None, bids*2)


class ArchiveTests(unittest.TestCase):
    def test_sources_and_unrestricted_results(self):
        folder = BASE/'outputs/third-decision'
        control = json.loads((MENUS/'comparison.json').read_bytes())['targets']['mixed-512']
        floor = json.loads((folder/'floor.json').read_bytes())
        self.assertAlmostEqual(floor['nashconv_floor'], sum(
            floor[k]['trace'][-1]['lower'] for k in ('opener', 'responder')))
        self.assertGreater(floor['nashconv_floor'], .26)
        for variant in ('low', 'high'):
            path = folder/variant
            profile, model, train = load_third(path)
            result = json.loads((path/'evaluation.json').read_bytes())
            self.assertEqual(train['policy_sha256'], floor['policy_sha256'])
            self.assertEqual(train['sha256'], result['sha256'])
            self.assertEqual(sha256((MENUS/'mixed-512.npz').read_bytes()).hexdigest(), result['replies_sha256'])
            reports = [floor, train, result]
            if variant == 'high':
                control_row = json.loads((path/'ablation.json').read_bytes())
                reports.append(control_row)
                self.assertEqual(control_row['sha256'], train['sha256'])
                self.assertEqual(control_row['replies_sha256'], result['replies_sha256'])
                for label in ('lower', 'upper'):
                    self.assertEqual(control_row[label][0], result[label][0])
                    self.assertAlmostEqual(control_row[label][1], control_row[f'replay_{label}'])
                    self.assertAlmostEqual(sum(control_row[label]), control_row[f'nashconv_{label}'])
                self.assertGreater(control_row['nashconv_lower'], result['nashconv_upper'])
            for report in reports:
                for source, digest in report['sources_lf'].items():
                    data = (BASE/source).read_bytes().replace(b'\r\n', b'\n')
                    self.assertEqual(sha256(data).hexdigest(), digest)
            for label in ('lower', 'upper'):
                self.assertEqual(result[label][0], control[label][0])
                parts = result[f'{label}_openings']
                self.assertAlmostEqual(sum(v['mass'] for v in parts.values()), 1.)
                self.assertAlmostEqual(sum(v['replay'] for v in parts.values()), result[label][1])
                self.assertAlmostEqual(sum(result[label]), result[f'nashconv_{label}'])
            self.assertAlmostEqual(train['trace'][-1]['objective']+result['omitted_reply_cost'], result['upper'][1])
            self.assertGreaterEqual(result['omitted_reply_cost'], -1e-11)
            self.assertLessEqual(result['nashconv_lower'], result['nashconv_upper'])
            if variant == 'low':
                self.assertAlmostEqual(result['omitted_reply_cost'], 0.)
                self.assertGreater(result['nashconv_upper'], control['nashconv_upper'])
            else:
                self.assertLess(result['nashconv_upper'], control['nashconv_lower'])
            # Repeated final bids outside the exact third decision use the old suffix.
            history = (26, 28, 30, 58)
            np.testing.assert_array_equal(model.policy(0, 0, history), model.base.policy(0, 0, history))
            for (a, b), row in model.counters.items():
                if profile.game.bids[b].quantity > train['limit']:
                    self.assertTrue((row[:, 0] == 1.).all())
            del model, profile


if __name__ == '__main__':
    unittest.main()
