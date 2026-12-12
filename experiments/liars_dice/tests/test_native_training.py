import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from axis_batches import AxisTrainer
from game import Game
from native_training import NativeTrainer
from profile_values import ProfileValues
from recall_bridge import BridgeLayout
from recall_ablation import HouseFixture
from recall_training import RecallPolicy, RecallTrainer
from regret_updates import RegretUpdateTrainer
from run_profile_response import GreedyResponse


class NativeTrainingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if sys.platform == 'win32':
            configured = os.getenv('DICE_NATIVE_LIBRARY')
            if not configured:
                raise unittest.SkipTest('Set DICE_NATIVE_LIBRARY to the compiled Windows DLL')
            cls.lib = Path(configured).resolve(strict=True)
            return
        compiler = os.getenv('DICE_CXX') or shutil.which('g++')
        if not compiler:
            raise unittest.SkipTest('C++17 compiler unavailable')
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.lib = Path(temp.name)/'cfr.so'
        source = Path(__file__).resolve().parents[1]/'native_training.cpp'
        subprocess.run([compiler, '-O3', '-ffp-contract=off', '-std=c++17', '-shared', '-fPIC',
                        str(source), '-o', str(cls.lib)], check=True, capture_output=True)

    def compare(self, reference, native, deals):
        for hands in deals:
            np.testing.assert_allclose(reference.step(hands[0:2]), native.step(tuple([h] for h in hands)),
                                       atol=2e-13, rtol=2e-13)
        np.testing.assert_allclose(reference.regret, native.regret, atol=2e-12, rtol=2e-12)
        np.testing.assert_allclose(reference.average, native.average, atol=2e-12, rtol=2e-12)
        np.testing.assert_array_equal(reference.visits, native.visits)

    def test_full_rule_scalar_and_crossed_parity(self):
        game = Game()
        scalar = RecallTrainer(game)
        native = NativeTrainer(game, self.lib, 490221, size=1)
        rng = np.random.default_rng(490221)
        rng.standard_normal(out=scalar.regret)
        native.regret[:] = scalar.regret
        self.compare(scalar, native, [(0, 15), (251, 251)])
        del scalar, native

        reference = AxisTrainer(game, 490221)
        native = NativeTrainer(game, self.lib, 490221)
        rng.standard_normal(out=reference.regret)
        native.regret[:] = reference.regret
        hands = ([0, 0, 31, 31, 251, 3, 16, 18], [0, 251, 251, 251, 40, 35, 25, 27])
        for _ in range(3):
            np.testing.assert_allclose(reference.step(hands), native.step(hands), atol=2e-13, rtol=2e-13)
        np.testing.assert_allclose(reference.regret, native.regret, atol=2e-12, rtol=2e-11)
        np.testing.assert_allclose(reference.average, native.average, atol=2e-12, rtol=2e-11)
        np.testing.assert_array_equal(reference.visits, native.visits)

    def test_linear_average_and_rng_on_a_fixture(self):
        game = HouseFixture(2)
        layout = BridgeLayout(game, 1)
        reference = RegretUpdateTrainer(game, 1, 490221, 'signed-linear')
        native = NativeTrainer(game, self.lib, 490221, linear=True, layout=layout)
        for _ in range(40):
            np.testing.assert_allclose(reference.step(), native.step(), atol=2e-13, rtol=2e-13)
        np.testing.assert_array_equal(reference.visits, native.visits)
        np.testing.assert_allclose(reference.freeze().data, native.freeze().data, atol=2e-12, rtol=2e-11)
        with self.assertRaises(ValueError):
            native.step(([True]*8, [0]*8))
        with self.assertRaises(ValueError):
            native.step(([0]*8, [1000]*8))


class ProfileValueTests(unittest.TestCase):
    def test_every_action_matches_full_history_rollout_in_both_seats(self):
        game = HouseFixture(2)
        trainer = RegretUpdateTrainer(game, 1, 490221, 'signed-linear')
        for _ in range(40):
            trainer.step()
        policy = trainer.freeze()
        evaluator = ProfileValues(game, (policy, policy))
        histories = [()]
        opening = game.actions(())[0]
        histories.append((opening,))
        switch = next(a for a in game.actions((opening,)) if a >= 0 and game.bids[a].mode == 'zhai')
        histories.append((opening, switch))

        for history in histories:
            hero, hand = len(history) % 2, 17
            # Enumerate every opponent hand and continuation in the full public tree.
            mass = np.asarray(game.prior).copy()
            for depth, action in enumerate(history):
                seat = depth % 2
                if seat != hero:
                    prefix = history[:depth]
                    col = game.actions(prefix).index(action)
                    mass *= [policy.policy(seat, h, prefix)[col] for h in range(len(mass))]
            total = mass.sum()
            self.assertGreater(total, 0.)

            def value(prefix, action, opponent):
                if action == -1:
                    hands = (hand, opponent) if hero == 0 else (opponent, hand)
                    return game.payoff(prefix, hands, len(prefix) % 2)*(1 if hero == 0 else -1)
                following = prefix+(action,)
                seat = len(following) % 2
                row = policy.policy(seat, hand if seat == hero else opponent, following)
                return sum(p*value(following, a, opponent)
                           for a, p in zip(game.actions(following), row, strict=True) if p)

            reference = [sum(p*value(history, a, h) for h, p in enumerate(mass) if p)/total
                         for a in game.actions(history)]
            actual = evaluator.analyze(hand, history)
            self.assertEqual(actual['status'], 'ok')
            np.testing.assert_allclose(actual['values'], reference, atol=2e-13, rtol=0)
            self.assertAlmostEqual(actual['opponent_history_mass'], total, places=14)
            self.assertAlmostEqual(actual['profile_value'], policy.policy(hero, hand, history) @ reference,
                                   places=13)

    def test_exact_greedy_response_matches_independent_actions_and_chance(self):
        game = HouseFixture(2)
        trainer = RegretUpdateTrainer(game, 1, 490221, 'signed-linear')
        for _ in range(18):
            trainer.step()
        policy = trainer.freeze()
        profile = ProfileValues(game, (policy, policy))
        prior = np.asarray(game.prior)
        seats = []
        for seat in (0, 1):
            histories = [()] if seat == 0 else [(bid,) for bid in game.actions(())]
            expected = 0.
            for history in histories:
                for hand, prob in enumerate(prior):
                    result = profile.analyze(hand, history)
                    if result['status'] == 'ok':
                        expected += prob * result['opponent_history_mass'] * max(result['values'])
            evaluator = GreedyResponse(profile, seat)
            result = evaluator.evaluate(1, 6000)
            self.assertAlmostEqual(result['exact_feasible_value'], expected, places=13)
            seats.append(result['baseline_ev'])
        self.assertAlmostEqual(sum(seats), 0., places=14)

    def test_illegal_bid_and_zero_model_support_are_explicit(self):
        game = HouseFixture(2)
        layout = BridgeLayout(game, 1)
        data = np.zeros(layout.entries)
        for i in range(len(layout.graph.keys)):
            lo, hi = layout.offsets[i:i+2]
            data[lo:hi].reshape(len(game.hands), -1)[:, 0] = 1.
        deterministic = RecallPolicy(layout, data)
        evaluator = ProfileValues(game, (deterministic, deterministic))
        self.assertEqual(evaluator.analyze(0, (game.actions(())[1],))['status'], 'zero_model_support')
        with self.assertRaisesRegex(ValueError, 'Illegal bid at history index 0'):
            evaluator.analyze(0, (-1,))


if __name__ == '__main__':
    unittest.main()
