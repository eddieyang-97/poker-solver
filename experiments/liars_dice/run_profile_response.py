"""Exact lower values for feasible full-history deviations from a one-bid target."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter, process_time

import numpy as np

from game import Game
from profile_values import ProfileValues
from recall_training import RecallPolicy
from run_fixed_strategy import peak_memory


class GreedyResponse:
    """Greedy public-belief actions followed by exact frozen-profile continuation."""

    def __init__(self, profile, seat):
        self.profile, self.game, self.seat = profile, profile.game, seat
        self.prior = np.asarray(self.game.prior)
        graph = profile.graph
        n = len(self.prior)
        self.values = np.zeros((len(graph.keys), n, n))
        scratch = np.empty((n, n))
        self.claims = {}
        for node in range(len(graph.keys)-1, -1, -1):
            actor, previous = graph.keys[node]
            for action, child in enumerate(graph.children[node]):
                probs = profile.rows[node][:, action]
                np.multiply(self.payoff(actor, previous, child),
                            probs[:, None] if actor == seat else probs, out=scratch)
                self.values[node] += scratch

    def payoff(self, actor, previous, child):
        if child is not None:
            return self.values[child]
        bid = previous[-1]
        if bid not in self.claims:
            counts = self.profile.counts[bid]
            self.claims[bid] = np.where(np.add.outer(counts, counts) >= self.game.bids[bid].quantity,
                                        np.int8(1), np.int8(-1))
        return -self.claims[bid] if actor == self.seat else self.claims[bid]

    def evaluate(self, depth, limit, *, reach_order=False):
        expanded = fallbacks = 0
        graph = self.profile.graph

        def walk(node, own, opponent, left):
            nonlocal expanded, fallbacks
            actor, previous = graph.keys[node]
            supported = np.flatnonzero(own)
            if left == 0 or expanded == limit:
                fallbacks += int(left != 0)
                return float(own[supported] @ (self.values[node][supported] @ opponent))
            expanded += 1
            children = graph.children[node]
            if actor == self.seat:
                candidates = np.asarray([self.payoff(actor, previous, child)[supported] @ opponent
                                         for child in children])
                choice = candidates.argmax(axis=0)
                groups = [(a, supported[choice == a]) for a in np.unique(choice)]
                if reach_order:
                    groups.sort(key=lambda x: (-float(own[x[1]].sum()), x[0]))
                total = 0.
                for a, private in groups:
                    child = children[a]
                    if child is None:
                        total += float(own[private] @ candidates[a, choice == a])
                    else:
                        branch = np.zeros_like(own)
                        branch[private] = own[private]
                        total += walk(child, branch, opponent, left-1)
                return total
            groups = [(a, opponent*self.profile.rows[node][:, a]) for a in range(len(children))]
            if reach_order:
                groups.sort(key=lambda x: (-float(x[1].sum()), x[0]))
            total = 0.
            for a, branch in groups:
                if not branch.any():
                    continue
                child = children[a]
                if child is None:
                    total += float(own[supported] @ (self.payoff(actor, previous, None)[supported] @ branch))
                else:
                    total += walk(child, own, branch, left)
            return total

        started, cpu = perf_counter(), process_time()
        baseline = float(self.prior @ self.values[0] @ self.prior)
        result = walk(0, self.prior, self.prior, depth)
        if not np.isfinite(result) or not -1-1e-12 <= result <= 1+1e-12:
            raise ArithmeticError('Invalid response EV')
        return {'own_decisions': depth, 'exact_feasible_value': result, 'baseline_ev': baseline,
                'expanded': expanded, 'budget_profile_fallbacks': fallbacks, 'reach_order': reach_order,
                'wall_seconds': perf_counter()-started, 'cpu_seconds': process_time()-cpu}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('policies', type=Path, nargs='+')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    game = Game()
    start, cpu = perf_counter(), process_time()
    report = {'node_limit': 6000, 'runs': []}
    for path in args.policies:
        policy = RecallPolicy.load(game, path)
        profile = ProfileValues(game, (policy, policy))
        seats = []
        for seat in (0, 1):
            response = GreedyResponse(profile, seat)
            rows = [response.evaluate(depth, report['node_limit'], reach_order=order)
                    for depth, order in ((1, False), (2, False), (2, True))]
            seats.append({'seat': seat, 'stages': rows, 'lower': max(x['exact_feasible_value'] for x in rows)})
            del response
        lower = sum(s['lower'] for s in seats)
        report['runs'].append({'policy': path.name, 'sha256': sha256(path.read_bytes()).hexdigest(),
                               'seats': seats, 'nashconv_lower': lower})
        print(f'{path.name} NashConv lower {lower:.9f}', flush=True)
    payload = Path(__file__).read_bytes().replace(b'\r\n', b'\n')
    report.update(source_sha256_lf=sha256(payload).hexdigest(), cpu_seconds=process_time()-cpu,
                  wall_seconds=perf_counter()-start, peak=peak_memory())
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False)+'\n', encoding='utf-8', newline='\n')


if __name__ == '__main__':
    main()
