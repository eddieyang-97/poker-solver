"""Price deviations excluded by Wide for a fixed pair of Wide policies."""
import argparse
from fractions import Fraction
from pathlib import Path

from game import Game
from restart_sparse import load_start
from solve_sparse import write_json
from sparse_audit import Policy, best_response, replay
from sparse_exact import exact_response
from sparse_solver import menu
from train_defense import source_hashes


class RestrictedGame(Game):
    """The stored Wide actions must remain legal in every tested game."""

    def __init__(self, restriction):
        super().__init__()
        self.allowed = {}
        if restriction == 'no_three_fly':
            self.allowed[()] = tuple(a for a in self.actions(()) if not (
                self.bids[a].quantity == 3 and self.bids[a].mode == 'fly'))
        elif restriction in ('wide', 'opening'):
            self.allowed[()] = tuple(sorted(menu(self, (), 'wide')))
            if restriction == 'wide':
                for a in range(len(self.bids)):
                    self.allowed[a] = tuple(sorted(menu(self, (a,), 'wide')))
        else:
            raise ValueError('Unknown restriction')

    def actions(self, history):
        return self.allowed.get(history[-1] if history else (), super().actions(history))


def price(target, restriction):
    game = RestrictedGame(restriction)
    attacker = 1-target.seat
    # Remove only decisions made unreachable by excluded attacking bids.
    rows = {h: row for h, row in target.rows.items()
            if all(h[i] in game.actions(h[:i]) for i in range(attacker, len(h), 2))}
    policy = Policy(game, target.seat, rows)
    plan = {}
    value = best_response(policy, plan=plan)
    # Replay the restricted plan against the ORIGINAL policy with full legality.
    check = replay((target, target), plan, attacker)*(1 if attacker == 0 else -1)
    exact = exact_response(policy)
    if max(abs(check-value), abs(float(exact)-value)) > 1e-10:
        raise ArithmeticError('Restricted attack mismatch')
    return dict(exact=str(exact), value=value, replay=check)


def diagnose(folder):
    pair, archive = load_start(folder, Game())
    rows = [{kind: price(pair[1-seat], kind) for kind in kinds}
            for seat, kinds in enumerate((('wide', 'opening', 'no_three_fly'), ('wide',)))]
    for attacks, full in zip(rows, archive['exact']['attacks'], strict=True):
        chain = [Fraction(test['exact']) for test in attacks.values()]+[Fraction(full)]
        if chain != sorted(chain):
            raise ArithmeticError('More legal deviations reduced a best response')
    return dict(archive_sha256=archive['sha256'], full=archive['exact'], restricted=rows,
                sources_lf=source_hashes(('attack_menus.py',)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Use a new output file')
    write_json(args.output, diagnose(args.folder))
