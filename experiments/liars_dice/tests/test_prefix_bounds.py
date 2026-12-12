"""Independent history-tree checks of hidden decisions and relaxed continuations."""
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import json
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from prefix_bounds import frontier, reply_scores, scores
from prefix_defense import Defense
from profile_values import ProfileValues
from recall_ablation import HouseFixture
from recall_training import Layout, RecallPolicy
from run_prefix_bounds import PrefixPolicy, load_targets
from train_defense import initial_replies
from train_opening import optimize
from verify_prefix import replay


def exhaustive(game, policy, opening, replies, seat, depth, reveal):
    """Enumerate the original histories, integrating the other hand before each max."""
    n = len(game.prior)
    prior = np.asarray(game.prior)
    hands = range(n)

    def rows(history):
        if not history:
            return opening
        if len(history) == 1:
            return replies[history[0]]
        return np.asarray([policy.policy(len(history)%2, h, history) for h in hands])

    @lru_cache(None)
    def terminals(history):
        actor = len(history)%2
        return np.array([[game.payoff(history, (i, j) if seat == 0 else (j, i), actor)
                          for j in hands] for i in hands]) * (1 if seat == 0 else -1)

    def suffix(history):
        actor = len(history)%2
        options = np.asarray([terminals(history) if a == -1 else suffix(history+(a,))
                              for a in game.actions(history)])
        if actor == seat and reveal:
            return options.max(axis=0)
        weights = rows(history).T
        return (options*(weights[:, :, None] if actor == seat else weights[:, None, :])).sum(axis=0)

    def walk(history, mass, left):
        if left == 0:
            return suffix(history) @ mass
        actor = len(history)%2
        probabilities = rows(history)
        values = []
        for col, a in enumerate(game.actions(history)):
            branch = mass if actor == seat else mass*probabilities[:, col]
            values.append(terminals(history) @ branch if a == -1 else
                          walk(history+(a,), branch, left-int(actor == seat)))
        return np.max(values, axis=0) if actor == seat else np.sum(values, axis=0)

    return walk((), prior, depth)


class PrefixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.game = HouseFixture(2)
        cls.prior = np.asarray(cls.game.prior)
        layout = Layout(cls.game)
        rng = np.random.default_rng(490311)
        data = rng.random(layout.entries)
        for start, end in zip(layout.offsets[:-1], layout.offsets[1:], strict=True):
            rows = data[start:end].reshape(len(cls.prior), -1)
            rows /= rows.sum(axis=1, keepdims=True)
        cls.policy = RecallPolicy(layout, data)
        cls.profile = ProfileValues(cls.game, (cls.policy, cls.policy))
        cls.opening = cls.profile.rows[0][:, ::-1]
        cls.replies = {a: row[:, ::-1] for a, row in initial_replies(cls.profile).items()}

    def test_both_seats_and_full_history_bounds(self):
        for seat in (0, 1):
            exact = exhaustive(self.game, self.policy, self.opening, self.replies, seat, 7, False)
            for reveal in (False, True):
                values = frontier(self.profile, seat, reveal)
                if seat == 0:
                    rows = scores(self.profile, (), self.prior, self.replies, values, deepen=True)
                    one, two = (row.max(axis=1) for row in rows)
                else:
                    one, two, _, mass = reply_scores(self.profile, self.opening, values, len(self.replies))
                    self.assertAlmostEqual(mass, 1.)
                    _, partial, selected, _ = reply_scores(self.profile, self.opening, values, 1)
                    self.assertEqual(len(selected), 1)
                    self.assertTrue(np.all(partial >= np.minimum(one, two)-1e-12))
                    self.assertTrue(np.all(partial <= np.maximum(one, two)+1e-12))
                for depth, actual in enumerate((one, two), 1):
                    reference = exhaustive(self.game, self.policy, self.opening, self.replies, seat, depth, reveal)
                    np.testing.assert_allclose(actual, reference, rtol=0, atol=1e-12)
                direction = -1 if reveal else 1
                self.assertTrue(np.all(direction*(two-one) >= -1e-12))
                self.assertTrue(np.all(direction*(exact-two) >= -1e-12))

    def test_opening_and_alternate_replay(self):
        game = self.game
        model = PrefixPolicy(self.policy, self.opening, self.replies)
        for reveal in (False, True):
            for seat in (0, 1):
                expected = exhaustive(game, self.policy, self.opening, self.replies, seat, 2, reveal)
                self.assertAlmostEqual(replay(model, seat, reveal, game.actions(())), self.prior @ expected, places=12)
        values = frontier(self.profile, 1, True)
        for count in (1, len(self.replies)):
            result, trace = optimize(self.profile, values, list(range(count)), 16)
            expected = exhaustive(game, self.policy, result, self.replies, 1, 1, True)
            self.assertAlmostEqual(self.prior @ expected, trace[-1]['upper'], places=12)
            if count == 1:
                self.assertAlmostEqual(trace[-1]['lower'], trace[-1]['upper'], places=12)

    def test_defense_replays_on_unrestricted_opening_tree(self):
        game = self.game
        values = frontier(self.profile, 0, False)
        _, initial = scores(self.profile, (), self.prior, self.replies, values, deepen=True)
        for width in (1, 3):
            subset = game.actions(())[:-1]
            training = Defense(self.profile, values, self.replies, initial, subset, width)
            result, trace = training.train(16)
            reference = exhaustive(game, self.policy, self.opening, result, 0, 2, False)
            self.assertAlmostEqual(float(self.prior @ reference), trace[-1]['upper'], places=12)
            self.assertLessEqual(trace[-1]['lower'], trace[-1]['upper']+1e-12)
            if width == 1:
                self.assertAlmostEqual(trace[-1]['lower'], trace[-1]['upper'], places=12)
            last = game.actions(())[-1]
            np.testing.assert_array_equal(result[last], self.replies[last])


class SavedPolicyTests(unittest.TestCase):
    def test_saved_policies_and_separation(self):
        folder = Path(__file__).resolve().parents[1]/'outputs'/'paired-prefix'
        profile, base, _, _, openings, replies, targets = load_targets(folder)
        report = json.loads((folder/'bounds.json').read_bytes())
        verification = json.loads((folder/'replay.json').read_bytes())
        for name in ('training', 'defense', 'openings', 'bounds'):
            receipt = json.loads((folder/f'{name}.json').read_bytes())
            for path, digest in receipt['sources_lf'].items():
                source = (folder.parents[1]/path).read_bytes().replace(b'\r\n', b'\n')
                self.assertEqual(sha256(source).hexdigest(), digest, path)
        self.assertEqual(set(targets), set(report['targets']))
        for key, (opening, reply) in targets.items():
            row = report['targets'][key]
            self.assertEqual((row['opening'], row['replies']), (opening, reply))
            self.assertAlmostEqual(sum(row['lower']), row['nashconv_lower'])
            self.assertAlmostEqual(sum(row['upper']), row['nashconv_upper'])
            self.assertLessEqual(row['nashconv_lower'], row['nashconv_upper'])
        candidate = 'opening144_revealed8'
        for key, side in (('control', 'lower'), (candidate, 'upper')):
            np.testing.assert_allclose(verification[key][side], report['targets'][key][side], rtol=0, atol=1e-11)
        self.assertLess(report['targets'][candidate]['nashconv_upper'], report['targets']['control']['nashconv_lower'])
        opening, reply = targets[candidate]
        model = PrefixPolicy(base, openings[opening], replies[reply])
        # A later history ending in an opening bid must use the old suffix.
        history = (24, 26, 28)
        for i, bid in enumerate(history):
            self.assertIn(bid, profile.game.actions(history[:i]))
        np.testing.assert_array_equal(model.policy(1, 0, history), base.policy(1, 0, history))
        np.testing.assert_array_equal(model.policy(1, 0, (28,)), replies[reply][28][0])


if __name__ == '__main__':
    unittest.main()
