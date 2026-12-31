"""Check exact restart realization, growth, and measured full-game evidence."""
from dataclasses import asdict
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
from attack_menus import RestrictedGame, price
from game import Bid, Game
from recall_ablation import HouseFixture
from restart_sparse import BASELINE, STUDY, Trial, load_start, run_seat, study, write_seed
from solve_sparse import package, write_json
from sparse_audit import Policy, audit, best_response, load_archive, read_policy
from sparse_solver import encode, menu, read_trace
from train_defense import source_hashes


class RestartTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compiler = os.getenv('DICE_CXX') or shutil.which('g++')
        if not compiler:
            raise unittest.SkipTest('Set DICE_CXX to a C++17 compiler')
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.folder = Path(temp.name)
        cls.exe = cls.folder/('restart.exe' if sys.platform == 'win32' else 'restart')
        flags = ['-static', '-Wl,--stack,33554432'] if sys.platform == 'win32' else []
        subprocess.run([compiler, '-std=c++17', '-O2', '-ffp-contract=off', *flags,
                        str(BASE/'restart_sparse.cpp'), '-o', str(cls.exe)], check=True)

    def test_reconstruction_and_growth(self):
        game = HouseFixture(2)
        rng = np.random.default_rng(490442)
        n = len(game.prior)
        a, b, c = 0, 1, 2

        def row(history):
            actions = game.actions(history)
            return actions, rng.dirichlet(np.ones(len(actions)), size=n).T
        for seat, histories in ((0, [(), (a, b)]), (1, [(a,), (a, b, c)])):
            seed = Policy(game, seat, {h: row(h) for h in histories})
            start = best_response(seed)
            for steps, mass, taper in ((1, .1, True), (64, .1, False), (64, 0., False), (64, .1, True)):
                stem = self.folder/f'p{seat}'
                run_seat(self.exe, stem, seed, 'all', steps, 32, 2, 80., mass, taper)
                trace = read_trace(stem.with_suffix('.txt'))
                self.assertEqual(trace[0]['histories'], len(histories))
                self.assertAlmostEqual(trace[0]['score'], start, places=12)
                policy = read_policy(stem.with_suffix('.bin'), game, seat, 'all')
                self.assertAlmostEqual(best_response(policy), trace[-1]['best'], places=12)
                self.assertLessEqual(trace[-1]['best'], start+1e-12)
                if steps == 1:
                    for h in histories:
                        np.testing.assert_allclose(policy.rows[h][1], seed.rows[h][1], rtol=0, atol=1e-14)
                else:
                    self.assertGreater(trace[-1]['histories'], len(histories))
        self.assertTrue(np.isfinite(audit((read_policy(self.folder/'p0.bin', game, 0, 'all'), policy))['nashconv']))

    def test_new_edges_preserve_challenge_on_first_use(self):
        game = HouseFixture(2)
        seed = Policy(game, 1, {})
        traces = []
        for budget, mass in ((1, .1), (8, .1), (8, 0.)):
            stem = self.folder/'growth'
            run_seat(self.exe, stem, seed, 'all', 2, budget, 8, 80., mass)
            trace = read_trace(stem.with_suffix('.txt'))
            self.assertEqual(trace[2]['step'], 2)
            self.assertFalse(trace[2]['average'])
            self.assertGreater(trace[2]['histories'], 0)
            self.assertAlmostEqual(trace[0]['score'], best_response(seed))
            traces.append(trace[2]['score'])
        self.assertAlmostEqual(traces[0], traces[1], places=12)
        self.assertNotAlmostEqual(traces[1], traces[2])

    def test_rounding_tie_keeps_verified_seed(self):
        game = Game()
        actions = tuple(menu(game, (), 'wide'))
        probs = np.zeros((len(actions), len(game.prior)))
        probs[0] = 1.
        pair = Policy(game, 0, {(): (actions, probs)}), Policy(game, 1, {})
        seed = self.folder/'seed'
        seed.mkdir()
        archive = package(game, seed, pair)
        receipt = dict(archive=archive, rules=asdict(game.rules))
        write_json(seed/'report.json', receipt)
        output = self.folder/'tie'
        result = study(self.exe, output, seed=seed, schedule={'short': Trial(0, 1)}, steps=1)
        self.assertEqual(result['selected'], 'seed')
        self.assertEqual(result['rejected_archive']['exact'], archive['exact'])
        self.assertEqual((output/'strategy.npz').read_bytes(), (seed/'strategy.npz').read_bytes())
        self.assertEqual(load_start(output, game)[1], archive)
        archive['exact']['nashconv'] = '0'
        write_json(seed/'report.json', receipt)
        with self.assertRaises(ArithmeticError):
            load_start(seed, game)
        (seed/'strategy.npz').write_bytes(b'corrupt')
        with self.assertRaises(ValueError):
            load_start(seed, game)

    def test_invalid_budget_prior_and_truncated_input(self):
        game = HouseFixture(2)
        seed = Policy(game, 0, {(): ((0,), np.ones((1, len(game.prior))))})
        stem = self.folder/'invalid'
        for budget, strength, challenge in ((0, 80, .1), (16, 0, .1), (16, 1, -1), (16, np.nan, .1)):
            with self.assertRaises(ValueError):
                run_seat(self.exe, stem, seed, 'all', 1, budget, 2, strength, challenge)
        path = self.folder/'bad.seed'
        write_seed(seed, 'all', path)
        data = path.read_bytes()
        for bad in (data[:-1], data+b'x', bytes(len(data))):
            path.write_bytes(bad)
            result = subprocess.run([self.exe, '0', '1', '16', '2', stem, path, '80', '.1', '0'],
                                    input=encode(game, 'all'), text=True, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(stem.exists())


class MenuTests(unittest.TestCase):
    def test_nested_actions_and_independent_one_bid_response(self):
        game = Game()
        target = Policy(game, 1, {})
        wide, opening, excluded = (RestrictedGame(k) for k in ('wide', 'opening', 'no_three_fly'))
        self.assertEqual(wide.actions(()), opening.actions(()))
        self.assertEqual(len(wide.actions(())), 10)
        self.assertEqual(len(excluded.actions(())), 138)
        self.assertEqual({game.bids[a] for a in set(game.actions(()))-set(excluded.actions(()))},
                         {Bid(3, f, 'fly') for f in range(1, 7)})
        for a in range(len(game.bids)):
            self.assertEqual(wide.actions((a,)), tuple(sorted(menu(game, (a,), 'wide'))))
            self.assertEqual(opening.actions((a,)), game.actions((a,)))
            self.assertEqual(excluded.actions((a,)), game.actions((a,)))
        # A guaranteed challenge reduces the problem to selecting one bid
        # per hand. Count winning ordered-roll pairs directly.
        chance = np.rint(np.array(game.prior)*7776).astype(int)
        best = np.zeros_like(chance)
        for a in wide.actions(()):
            counts = np.array(game.counts)[:, a]
            wins = (np.add.outer(counts, counts) >= game.bids[a].quantity) @ chance
            np.maximum(best, wins, out=best)
        expected = Fraction(int(chance @ (2*best-7776)), 7776**2)
        self.assertEqual(Fraction(price(target, 'wide')['exact']), expected)

    def test_saved_restrictions(self):
        folder = BASE/'outputs/restart'
        for name, seed in (('original-menus', BASELINE), ('menus', folder)):
            results = json.loads((folder/(name+'.json')).read_bytes())
            archive = json.loads((seed/'report.json').read_bytes())['archive']
            self.assertEqual(results['archive_sha256'], archive['sha256'])
            self.assertEqual(results['full'], archive['exact'])
            self.assertEqual(results['sources_lf'], source_hashes(('attack_menus.py',)))
            first, second = results['restricted']
            self.assertEqual(list(first), ['wide', 'opening', 'no_three_fly'])
            self.assertEqual(list(second), ['wide'])
            for rows, full in zip((first, second), results['full']['attacks'], strict=True):
                bound = Fraction(full)
                for row in reversed(rows.values()):
                    exact = Fraction(row['exact'])
                    self.assertLessEqual(exact, bound)
                    self.assertAlmostEqual(float(exact), row['value'], places=10)
                    self.assertAlmostEqual(float(exact), row['replay'], places=10)
                    bound = exact


class RestartEvidenceTests(unittest.TestCase):
    def test_benchmark_receipt(self):
        folder = BASE/'outputs/restart'
        report = json.loads((folder/'report.json').read_bytes())
        seed = json.loads((BASELINE/'report.json').read_bytes())['archive']
        self.assertEqual(report['start_sha256'], seed['sha256'])
        self.assertEqual(report['start_exact'], seed['exact'])
        game = Game()
        self.assertEqual(report['rules'], asdict(game.rules))
        self.assertEqual(report['strength'], 80.)
        for name, digest in report['sources_lf'].items():
            self.assertEqual(sha256((BASE/name).read_bytes().replace(b'\r\n', b'\n')).hexdigest(), digest)
        trials = report['trials']
        self.assertEqual(list(trials), list(STUDY))
        for name, trial in STUDY.items():
            parent = trial.parent
            row = trials[name]
            self.assertEqual((row['parent'], row['challenge'], row['growth']), (parent, trial.challenge, trial.growth))
            self.assertEqual((row['mode'], row['steps']), ('wide', 512//trial.step_divisor))
            self.assertEqual(row['strengths'], [80.*trial.opener_factor, 80.])
            self.assertEqual(row['taper'], trial.taper)
            self.assertEqual(row['encoded_game_sha256'], sha256(encode(game, 'wide').encode()).hexdigest())
            reference = trials[parent] if parent else seed
            count = trials[parent]['budget'] if parent else 2048
            self.assertEqual(row['budget'], count+trial.extra)
            self.assertEqual([run['defender'] for run in row['runs']], [0, 1])
            for seat, run in enumerate(row['runs']):
                start = reference['evaluation']['attacks'][1-seat]['value']
                trace = run['trace']
                self.assertEqual([(t['step'], t['average']) for t in trace],
                                 [(2**i, avg) for i in range(row['steps'].bit_length()) for avg in (False, True)])
                self.assertEqual(trace[0]['histories'], count)
                self.assertAlmostEqual(trace[0]['score'], start, places=10)
                self.assertEqual(trace[-1]['histories'], count+trial.extra)
                end = row['evaluation']['attacks'][1-seat]
                self.assertAlmostEqual(end['value'], end['replay'], places=10)
                self.assertAlmostEqual(end['value'], min(t['score'] for t in trace), places=10)
                self.assertAlmostEqual(end['value'], trace[-1]['best'], places=10)
                self.assertGreaterEqual(end['value']+1e-10, trace[-1]['tree_lower'])
            self.assertAlmostEqual(row['evaluation']['nashconv'],
                                   sum(a['value'] for a in row['evaluation']['attacks']), places=10)
        self.assertEqual(report['selected'], report['raw_choices'])
        for seat, name in enumerate(report['raw_choices']):
            def score(k):
                return trials[k]['evaluation']['attacks'][1-seat]['value']
            self.assertEqual(name, min(trials, key=score))
        mixtures = report['mixtures']
        self.assertEqual(mixtures['order'], ['seed', *STUDY])
        self.assertEqual(len(mixtures['checks']), 2)
        for seat, check in enumerate(mixtures['checks']):
            self.assertAlmostEqual(np.dot(check['weights'], check['replays']), check['attack'], places=10)
            self.assertEqual(min(check['replays']), check['mixture_floor'])
            for value, target in zip(check['replays'], [seed, *trials.values()], strict=True):
                self.assertLessEqual(value, target['evaluation']['attacks'][1-seat]['value']+1e-10)
        self.assertAlmostEqual(mixtures['floor'], sum(c['mixture_floor'] for c in mixtures['checks']))

        archive = report['archive']
        path = folder/'strategy.npz'
        self.assertEqual(sha256(path.read_bytes()).hexdigest(), archive['sha256'])
        self.assertEqual(path.stat().st_size, archive['bytes'])
        policies = load_archive(path, game)
        for seat, policy in enumerate(policies):
            run = trials[report['selected'][seat]]['runs'][seat]
            self.assertEqual(len(policy.rows), sum(run['depth_counts'].values()))
        exact = archive['exact']
        gap = sum(map(Fraction, exact['attacks']))
        self.assertEqual(gap, Fraction(exact['nashconv']))
        self.assertEqual(gap/2, Fraction(exact['exploitability']))
        self.assertLess(gap, Fraction(seed['exact']['nashconv']))
        self.assertAlmostEqual(float(gap), archive['evaluation']['nashconv'], places=10)
        for control in archive['last_responder_decision'].values():
            self.assertAlmostEqual(control['attacks'][1]['value'], archive['evaluation']['attacks'][1]['value'])


if __name__ == '__main__':
    unittest.main()
