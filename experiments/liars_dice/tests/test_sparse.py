"""Independent tree and integer checks for the sparse full-game solver."""
from fractions import Fraction
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import numpy as np

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
from game import Game
from recall_ablation import HouseFixture
from solve_sparse import TRIALS, inspect, inventory, solve
from sparse_audit import Policy, audit, best_response, load_archive, read_policy, save_archive
from sparse_exact import certify, exact_response
from sparse_mix import mix, witness
from sparse_solver import encode, read_trace, train
from test_prefix_bounds import exhaustive


class NativeSparseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compiler = os.getenv('DICE_CXX') or shutil.which('g++')
        if not compiler:
            raise unittest.SkipTest('Set DICE_CXX to a C++17 compiler')
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.exe = Path(temp.name)/('sparse.exe' if sys.platform == 'win32' else 'sparse')
        flags = ['-static', '-Wl,--stack,33554432'] if sys.platform == 'win32' else []
        subprocess.run([compiler, '-std=c++17', '-O2', '-ffp-contract=off', *flags,
                        str(BASE/'sparse_solver.cpp'), '-o', str(cls.exe)], check=True)

    def test_exhaustive_small_games(self):
        for q in (2, 3):
            game = HouseFixture(q)
            with tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp)
                pair, lower = [], []
                for seat in range(2):
                    train(self.exe, folder, game, seat, 'all', 2048, 1000, 10)
                    pair.append(read_policy(folder/f'seat{seat}.bin', game, seat, 'all'))
                    trace = read_trace(folder/f'seat{seat}.txt')
                    lower.append(trace[-1]['tree_lower'])
                    self.assertAlmostEqual(trace[-1]['best'], best_response(pair[seat]), places=11)
                raw = audit(pair)
                self.assertLess(raw['nashconv'], .02)
                self.assertLessEqual(sum(lower), raw['nashconv']+1e-11)
                save_archive(folder/'byte.npz', pair)
                saved = load_archive(folder/'byte.npz', game)
                result = audit(saved)
                certify(saved, result)
                # Recurse over *all* public histories and hand pairs. No
                # missing-bid shortcut, grouped contribution bins or rank pruning.
                class Pair:
                    def policy(self, player, hand, history):
                        return saved[player].policy(player, hand, history)
                model = Pair()

                def table(history):
                    return np.array([model.policy(len(history)%2, h, history)
                                     for h in range(len(game.prior))])
                replies = {a: table((a,)) for a in game.actions(())}
                for seat in range(2):
                    ref = exhaustive(game, model, table(()), replies, seat, 7, False)
                    self.assertAlmostEqual(game.prior @ ref, result['attacks'][seat]['value'], places=12)

    def test_end_to_end_with_omissions(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = solve(self.exe, Path(tmp), {'small': ('jump', 8, 12, 4)}, keep_raw=True)
            saved = load_archive(Path(tmp)/'strategy.npz', Game())
            self.assertTrue((Path(tmp)/'seat0.bin').is_file())
            self.assertEqual(certify(saved, audit(saved)), report['archive']['exact'])
            self.assertGreater(Fraction(report['archive']['exact']['nashconv']), Fraction(1, 10))


class SparseTests(unittest.TestCase):
    def test_challenge_fallback_and_exact_weights(self):
        game = Game()
        p = Policy(game, 1, {})
        # Against certain challenges, opening three of a maximally
        # supported wild face wins as often as any feasible bid.
        counts = np.asarray(game.counts)
        weights = np.rint(np.array(game.prior)*7776).astype(int)
        fly = [a for a in game.actions(()) if game.bids[a].quantity == 3 and game.bids[a].mode == 'fly']
        max_by_hand = np.zeros(len(weights), dtype=int)
        for a in fly:
            wins = (np.add.outer(counts[:, a], counts[:, a]) >= 3) @ weights
            np.maximum(max_by_hand, wins, out=max_by_hand)
        expected = Fraction(int(weights @ (2*max_by_hand-7776)), 7776**2)
        self.assertEqual(exact_response(p), expected)
        self.assertAlmostEqual(best_response(p), float(expected), places=12)
        # Seven defender decisions force the arbitrary-precision path.
        path = game.actions(())[:1]
        chain = {}
        for i in range(7):
            a, b = game.actions(path)[1:3]
            chain[path] = ((-1, a), np.repeat([[1/255], [254/255]], len(weights), axis=1))
            path += (a, b)
        deep = Policy(game, 1, chain)
        self.assertAlmostEqual(best_response(deep), float(exact_response(deep)), places=12)

    def test_mixture_uses_private_action_reach(self):
        game = Game()
        a, b = 26, 28
        half = np.repeat([[.5], [.5]], len(game.prior), axis=1)
        one = np.ones((1, len(game.prior)))
        left = Policy(game, 0, {(): ((a, b), half), (a, b): ((-1,), one)})
        right = Policy(game, 0, {(): ((a,), one), (a, b): ((30,), one)})
        model = mix([left, right], [.5, .5])
        self.assertAlmostEqual(model.policy(0, 0, (a, b))[0], 1/3)
        check = witness([left, right], [.5, .5])
        self.assertAlmostEqual(check['attack'], sum(check['replays'])/2)
        with self.assertRaises(ValueError):
            mix([left, right], [.2, .3])

    def test_rejection_and_off_path(self):
        game = Game()
        ones = np.ones((1, len(game.hands)))
        a, b = game.actions(())[:2]
        pair = Policy(game, 0, {(): ((a,), ones)}), Policy(game, 1, {})
        result = inspect(pair, game.hands[0], (b,))
        self.assertEqual(result['status'], 'off_path')
        self.assertNotIn('challenge_win_probability', result)
        self.assertTrue(result['fallback'])
        self.assertEqual(inspect(pair, game.hands[0], (a,))['status'], 'fixed_policy')
        with self.assertRaises(ValueError):
            inspect(pair, game.hands[0], (a, a))
        with self.assertRaises(ValueError):
            Policy(game, 1, {(a,): ((a,), ones)})
        with self.assertRaises(ValueError):
            Policy(game, 0, {(): ((a,), ones*.5)})
        with self.assertRaises(ValueError):
            Policy(game, 0, {(): ((a,), ones), (b, game.actions((b,))[1]): ((-1,), ones)})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'bad.npz'
            np.savez(path, paths=np.array([0, 1, a], dtype=np.int16),
                     weights=np.full(len(game.prior), 254, dtype=np.uint8))
            with self.assertRaises(ValueError):
                load_archive(path, game)


class EvidenceTests(unittest.TestCase):
    def test_research_archive(self):
        folder = BASE/'outputs/sparse'
        report = json.loads((folder/'report.json').read_bytes())
        for name, expected in report['sources_lf'].items():
            self.assertEqual(sha256((BASE/name).read_bytes().replace(b'\r\n', b'\n')).hexdigest(), expected)
        game = Game()
        self.assertEqual(inventory(game), report['public_histories'])
        self.assertEqual(set(report['trials']), set(TRIALS))
        for name, row in report['trials'].items():
            self.assertEqual(tuple(row[k] for k in ('mode', 'steps', 'budget', 'growth')), TRIALS[name])
            self.assertEqual(sha256(encode(game, row['mode']).encode()).hexdigest(), row['encoded_game_sha256'])
            self.assertLessEqual(row['tree_floor'], row['evaluation']['nashconv']+1e-10)
            for run in row['runs']:
                last = run['trace'][-1]
                self.assertEqual(last['step'], row['steps'])
                self.assertLessEqual(last['histories'], row['budget'])
                attack = row['evaluation']['attacks'][1-run['defender']]
                self.assertAlmostEqual(attack['value'], last['best'], places=10)
                self.assertAlmostEqual(attack['replay'], attack['value'], places=10)

        mixtures = report['mixtures']
        self.assertEqual(mixtures['order'], list(TRIALS))
        for check in mixtures['checks']:
            self.assertAlmostEqual(np.dot(check['weights'], check['replays']), check['attack'], places=10)
            self.assertEqual(min(check['replays']), check['mixture_floor'])
        self.assertLessEqual(mixtures['floor'], report['raw']['nashconv']+1e-10)
        path = folder/'strategy.npz'
        proof = report['archive']
        self.assertEqual(sha256(path.read_bytes()).hexdigest(), proof['sha256'])
        saved = load_archive(path, game)
        for seat, policy in enumerate(saved):
            selected = report['trials'][report['selected'][seat]]
            self.assertEqual(len(policy.rows), sum(selected['runs'][seat]['depth_counts'].values()))
            self.assertAlmostEqual(report['raw']['attacks'][1-seat]['value'],
                                   selected['evaluation']['attacks'][1-seat]['value'], places=10)
            self.assertGreater(max(map(len, policy.rows)), 3)
        exact = proof['exact']
        gap = sum(map(Fraction, exact['attacks']))
        self.assertEqual(gap, Fraction(exact['nashconv']))
        self.assertEqual(gap/2, Fraction(exact['exploitability']))
        self.assertAlmostEqual(float(gap), proof['evaluation']['nashconv'], places=10)
        self.assertLess(gap, Fraction(1, 5))
        for control in proof['last_responder_decision'].values():
            self.assertAlmostEqual(control['attacks'][1]['value'], proof['evaluation']['attacks'][1]['value'])


if __name__ == '__main__':
    unittest.main()
