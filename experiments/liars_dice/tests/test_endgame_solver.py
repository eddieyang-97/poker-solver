import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from endgame_solver import conditional_endgame
from game import Bid, Game
from native_reply import train_reply
from profile_values import ProfileValues
from recall_training import Layout, RecallPolicy
from solve_round import analyze
from strategic_reply import solve_menu


class EndgameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.game = Game()
        layout = Layout(cls.game)
        data = np.empty(layout.entries)
        for i, row in enumerate(layout.graph.actions):
            lo, hi = layout.offsets[i:i+2]
            data[lo:hi] = 1 / len(row)
        cls.policy = RecallPolicy(layout, data)
        cls.profile = ProfileValues(cls.game, (cls.policy, cls.policy))

    def test_forced_challenge_matches_raw_rolls_and_has_no_deviation(self):
        game = self.game
        hand = game.hands.index((6,)*5)
        latest = game.bids.index(Bid(14, 6, 'zhai'))
        expected = 1 - 2/7776  # Only the opponent's five sixes make this claim true.
        result = conditional_endgame(self.profile, hand, (latest,), iterations=4)
        self.assertEqual(result['status'], 'computed')
        self.assertEqual(result['strategy'], [1.])
        self.assertEqual(result['root_actions'], (-1,))
        self.assertAlmostEqual(result['nashconv'], 0., places=14)
        report = analyze(game, self.policy, [6]*5, [latest], endgame_iterations=4)
        self.assertEqual(report['strategy']['method'], 'full_history_suffix')
        action, = report['actions']
        self.assertAlmostEqual(action['fixed_policy_ev'], expected, places=14)
        self.assertAlmostEqual(action['fair_prior_truth_probability'], 1/7776, places=14)
        self.assertAlmostEqual(action['model_truth_probability'], 1/7776, places=14)

    def test_late_choice_solves_and_large_suffix_abstains(self):
        game = self.game
        hand = game.hands.index((1, 1, 2, 3, 5))
        late = game.bids.index(Bid(14, 5, 'zhai'))
        result = conditional_endgame(self.profile, hand, (late,), iterations=96)
        self.assertEqual(result['status'], 'computed')
        self.assertEqual(result['public_histories'], 2)
        self.assertEqual(result['root_actions'][0], -1)
        self.assertGreater(result['strategy'][0], .99)
        self.assertLess(result['hero_hand_regret'], .001)
        self.assertEqual(conditional_endgame(self.profile, hand, ())['status'], 'budget_exceeded')

    def test_rejects_an_illegal_opening(self):
        illegal = self.game.bids.index(Bid(2, 4, 'fly'))
        with self.assertRaisesRegex(ValueError, 'Illegal bid'):
            analyze(self.game, self.policy, [1, 1, 2, 3, 5], [illegal])


class StrategicReplyTests(unittest.TestCase):
    def test_private_type_signalling_value_matches_analytic_solution(self):
        # Types with mass 1/4 and 3/4 can take the safe -0.2 or enter.
        # An optimal plan enters with 1/4 mass of each type and takes the
        # safe payoff with the other 1/2. The opponent sees only entry.
        safe = np.array([[-.2], [-.2]])
        entry = np.array([[[1.], [-1.]], [[-1.], [1.]]])
        p, q = np.array([.25, .75]), np.array([1.])
        first, second = solve_menu((safe, entry), p, q, 2048)
        entered = p*first[:, 1]
        lower = float(p @ (first[:, 0]*safe[:, 0])) - abs(entered[0]-entered[1])
        entry_values = entry[:, :, 0].T @ second[1][0]
        upper = float(p @ np.maximum(safe[:, 0], entry_values))
        self.assertLessEqual(lower, -.1 + 1e-12)
        self.assertGreaterEqual(upper, -.1 - 1e-12)
        self.assertLess(upper-lower, .02)

    def test_native_matches_deterministic_full_chance(self):
        configured = os.getenv('DICE_NATIVE_REPLY_LIBRARY')
        with tempfile.TemporaryDirectory() as tmp:
            if configured:
                lib = Path(configured).resolve(strict=True)
            else:
                compiler = os.getenv('DICE_CXX') or shutil.which('g++')
                if sys.platform == 'win32' or not compiler:
                    self.skipTest('Set DICE_NATIVE_REPLY_LIBRARY to a compiled Windows DLL')
                lib = Path(tmp)/'reply.so'
                source = Path(__file__).resolve().parents[1]/'native_reply.cpp'
                subprocess.run([compiler, '-O3', '-ffp-contract=off', '-std=c++17', '-shared', '-fPIC',
                                str(source), '-o', str(lib)], check=True, capture_output=True)
            table = np.array([[[-.2, .6], [.9, -.1]]])
            counts = np.array([[0, 1, 0, 1], [1, 0, 0, 1]], dtype=np.int32)
            quantities = np.array([1, 2], dtype=np.int32)
            root = (0, 1)
            legal = {a: (-1, 2) for a in root}
            zeros = np.zeros((2, 2))
            blueprint = {-1: zeros, 0: zeros, 1: zeros}
            payoffs = tuple(np.stack((np.where(counts[a, :2, None]+counts[a, 2:] >= quantities[a], 1., -1.),
                                      table[0])) for a in root)
            for mix, p, q in ((0., np.array([.5, .5]), np.array([.5, .5])),
                              (.5, np.array([.25, .75]), np.array([.75, .25]))):
                actual = train_reply(lib, table, root, legal, lambda a, b: -a-1 if b == -1 else 0,
                                     counts, quantities, (p, q), blueprint, 80, 490241, clip=True,
                                     sampling_mix=mix)
                expected = solve_menu(payoffs, p, q, 80)
                np.testing.assert_allclose(actual[0], expected[0], rtol=0, atol=2e-12)
                np.testing.assert_allclose(actual[1], expected[1], rtol=0, atol=2e-12)
            certain = train_reply(lib, table, root, legal, lambda a, b: -a-1 if b == -1 else 0,
                                  counts, quantities, (p, q), blueprint, 80, 490241, sampling_mix=.5,
                                  guaranteed_checks=True)
            np.testing.assert_array_equal(certain[1][1][0], [1., 0.])


if __name__ == '__main__':
    unittest.main()
