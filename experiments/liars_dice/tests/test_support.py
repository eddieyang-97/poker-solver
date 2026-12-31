"""Independent counts, dominance checks and archived full-rule evidence."""
from fractions import Fraction
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
from game import Bid, Game
from seven_zhai import counter, seven_floor
from sparse_audit import Policy, load_archive
from support_floor import guard, obstruction, repair
from train_defense import source_hashes


class SupportTests(unittest.TestCase):
    def setUp(self):
        self.game = Game()
        actions = tuple(self.game.bids.index(b) for b in (Bid(3, 2, 'fly'), Bid(4, 6, 'fly')))
        row = np.full((2, 252), .5)
        self.pair = Policy(self.game, 0, {(): (actions, row)}), Policy(self.game, 1, {})

    def test_floor_counts_and_mirror(self):
        g = self.game
        report = obstruction(self.pair)
        fixed = guard(self.pair)
        self.assertGreater(Fraction(report['floor']), 0)
        self.assertEqual(Fraction(obstruction(fixed)['floor']), 0)
        # Check every ordered roll against the actual reply menus. Use
        # direct payoff calls on mirror deals, including every counter-raise.
        counts = np.array(g.counts)
        for seat, h in [(1, ())]+[(0, (a,)) for a in self.pair[0].rows[()][0]]:
            expected = report['opener'] if seat else report['replies'][h[0]]
            covered = set()
            for a in g.actions(h):
                if a == -1:
                    continue
                history = h+(a,)
                hands = np.flatnonzero(counts[:, a] >= g.bids[a].quantity)
                if not len(hands):
                    self.assertNotIn(history, fixed[seat].rows)
                    continue
                moves, probabilities = fixed[seat].rows[history]
                self.assertTrue(np.array_equal(probabilities[moves.index(-1)] == 0,
                                               counts[:, a] >= g.bids[a].quantity))
                for i in hands:
                    covered.add(g.hands[i])
                    b = moves[probabilities[:, i].argmax()]
                    self.assertIn(b, g.actions(history))
                    self.assertNotEqual(b, -1)
                    for c in g.actions(history+(b,)):
                        bids = history+(b,) if c == -1 else history+(b, c)
                        challenger = len(bids)%2
                        self.assertEqual(g.payoff(bids, (i, i), challenger), 1 if seat == 0 else -1)
                        if c != -1:
                            self.assertNotIn(bids, fixed[seat].rows)
            total = sum(tuple(sorted(roll)) in covered for roll in product(range(1, 7), repeat=5))
            self.assertEqual(total, expected['rolls'])

    def test_all_six_faces_and_dissenting_hands(self):
        g = self.game
        # Every initial action in this test admits all six 7 zhai bids.
        fixed = guard(self.pair)
        certificate = seven_floor(fixed)
        self.assertEqual(certificate['faces'], list(range(1, 7)))
        self.assertEqual(Fraction(certificate['floor']), Fraction(48, 7776**2))
        changed = counter(fixed)
        self.assertEqual(seven_floor(changed)['faces'], [])
        for h in [()]+[(a,) for a in fixed[0].rows[()][0]]:
            target = changed[1-len(h)]
            for face in range(1, 7):
                pure = g.hands.index((face,)*5)
                bid = g.bids.index(Bid(7, face, 'zhai'))
                moves, row = target.rows[h+(bid,)]
                for i, hand in enumerate(g.hands):
                    if hand.count(face) != 4:
                        continue
                    reply = moves[row[:, i].argmax()]
                    self.assertEqual(row[moves.index(reply), i], 1.)
                    self.assertIn(reply, g.actions((bid,)))
                    self.assertNotEqual(reply, -1)
                    self.assertGreaterEqual(g.counts[pure][reply]+g.counts[i][reply], g.bids[reply].quantity)
                    for a in g.actions((reply,)):
                        if a != -1:
                            self.assertLess(g.counts[pure][a]+g.counts[i][a], g.bids[a].quantity)
        # One high opening breaks the common legal-deviation condition.
        a = g.bids.index(Bid(9, 2, 'fly'))
        high = Policy(g, 0, {(): ((a,), np.ones((1, 252)))})
        self.assertEqual(seven_floor((high, fixed[1]))['faces'], [])
        with self.assertRaises(ValueError):
            counter((high, fixed[1]))

    def test_deviation_gain_by_direct_deal_enumeration(self):
        # Both pure hands bid seven on their own face. The worst case for
        # each diagonal deal is that BOTH deviators lose. Off-diagonal
        # challenges always lose, independent of the original play.
        g = self.game
        pure = [g.hands.index((f,)*5) for f in range(1, 7)]
        pair = guard(self.pair)
        total = 0
        for i in pure:
            for j in pure:
                for h, hero, defender in (((), i, j), ((self.pair[0].rows[()][0][0],), j, i)):
                    a = g.bids.index(Bid(7, g.hands[hero][0], 'zhai'))
                    moves, row = pair[1-len(h)].rows[h+(a,)]
                    call = moves[row[:, defender].argmax()] == -1
                    self.assertEqual(call, i != j)
                    total += 1 if call else -1
        self.assertEqual(Fraction(total, 7776**2), Fraction(seven_floor(pair)['floor']))

    def test_transfer_changes_only_certain_losses(self):
        g = self.game
        a = self.pair[0].rows[()][0][0]
        raises = g.actions((a,))[1:4]
        row = np.tile(np.array([80, 70, 60, 45])[:, None]/255, 252)
        target = Policy(g, 1, {(a,): ((-1, *raises), row)})
        pair = self.pair[0], target
        self.assertIs(guard(pair)[1].rows[(a,)][1], row)
        repaired = guard(pair, stored=True)[1].rows[(a,)][1]
        loses = np.array(g.counts)[:, a] >= 3
        np.testing.assert_array_equal(repaired[:, ~loses], row[:, ~loses])
        self.assertFalse(repaired[0, loses].any())
        self.assertTrue((repaired[1:, loses] >= row[1:, loses]).all())
        self.assertTrue(row[0].all())
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            (output/'occupied').touch()
            with self.assertRaises(ValueError):
                repair(Path(tmp)/'missing', output)


class SupportEvidenceTests(unittest.TestCase):
    def test_receipts(self):
        g = Game()
        folder = BASE/'outputs/advance'
        receipt = json.loads((folder/'report.json').read_bytes())
        origin = BASE/'outputs/restart'
        prior = json.loads((origin/'report.json').read_bytes())['archive']
        self.assertEqual(receipt['start_sha256'], prior['sha256'])
        self.assertEqual(receipt['start_exact'], prior['exact'])
        self.assertEqual(receipt['sources_lf'], source_hashes(receipt['sources_lf']))
        trial = receipt['trials']['advance']
        self.assertEqual((trial['steps'], trial['budget'], trial['growth']), (768, 12288, 16))
        self.assertEqual(trial['strengths'], [1600., 80.])
        self.assertTrue(trial['taper'])
        for s, run in enumerate(trial['runs']):
            trace = run['trace']
            self.assertEqual(trace[0]['histories'], 8192)
            self.assertEqual(trace[-1]['histories'], 12288)
            self.assertEqual(trace[-1]['step'], 768)
            self.assertAlmostEqual(trace[0]['score'], prior['evaluation']['attacks'][1-s]['value'], places=10)
            attack = trial['evaluation']['attacks'][1-s]
            self.assertAlmostEqual(attack['value'], min(t['score'] for t in trace), places=10)
            self.assertAlmostEqual(attack['value'], attack['replay'], places=10)
        proof = receipt['archive']['exact']
        gap = Fraction(proof['nashconv'])
        self.assertEqual(gap, sum(map(Fraction, proof['attacks'])))
        self.assertEqual(gap/2, Fraction(proof['exploitability']))
        self.assertLess(gap, Fraction(prior['exact']['nashconv']))
        self.assertGreater(gap, 0)
        self.assertLess(gap, Fraction(1, 10))
        self.assertAlmostEqual(float(gap), receipt['archive']['evaluation']['nashconv'], places=10)
        for source, name, stored in ((origin, 'holes', False), (folder, 'guarded', True)):
            report = json.loads((folder/(name+'.json')).read_bytes())
            self.assertEqual(report['sources_lf'], source_hashes(report['sources_lf']))
            self.assertEqual(report['stored'], stored)
            path = source/'strategy.npz'
            self.assertEqual(sha256(path.read_bytes()).hexdigest(), report['start_sha256'])
            original = json.loads((source/'report.json').read_bytes())['archive']
            self.assertEqual(original['sha256'], report['start_sha256'])
            self.assertEqual(original['exact'], report['start_exact'])
            pair = load_archive(path, g)
            before = json.loads(json.dumps(obstruction(pair)))
            self.assertEqual(before, report['before'])
            floor = Fraction(2*before['opener']['rolls']*min(x['rolls'] for x in before['replies'].values()), 7776**2)
            self.assertEqual(floor, Fraction(before['floor']))
            self.assertLessEqual(floor, Fraction(original['exact']['nashconv']))
            self.assertEqual(report['after']['floor'], '0')
            patched = report['archive']
            gap = Fraction(patched['exact']['nashconv'])
            self.assertEqual(gap, sum(map(Fraction, patched['exact']['attacks'])))
            self.assertEqual(gap, Fraction(original['exact']['nashconv'])-sum(map(Fraction, report['reductions'])))
            self.assertGreaterEqual(min(map(Fraction, report['reductions'])), 0)
            for i, row in enumerate(patched['evaluation']['attacks']):
                self.assertAlmostEqual(row['replay'], float(Fraction(patched['exact']['attacks'][i])), places=10)
            self.assertEqual(Fraction(seven_floor(pair)['floor']), Fraction(48, 7776**2))
            self.assertEqual(Fraction(seven_floor(guard(pair, stored=stored))['floor']), Fraction(48, 7776**2))
            del pair
        probe = json.loads((folder/'counter.json').read_bytes())
        self.assertEqual(probe['sources_lf'], source_hashes(probe['sources_lf']))
        self.assertEqual(probe['start_sha256'], patched['sha256'])
        self.assertEqual(probe['start_exact'], patched['exact'])
        self.assertEqual(Fraction(probe['before']['floor']), Fraction(48, 7776**2))
        self.assertEqual(probe['archive']['exact'], patched['exact'])
        self.assertNotEqual(probe['archive']['sha256'], patched['sha256'])
        self.assertEqual(probe['after'], dict(faces=[], floor='0'))
        for i, row in enumerate(probe['archive']['evaluation']['attacks']):
            self.assertAlmostEqual(row['replay'], float(Fraction(probe['archive']['exact']['attacks'][i])), places=10)


if __name__ == '__main__':
    unittest.main()
