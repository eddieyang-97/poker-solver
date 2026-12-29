"""Grow a complete, sparse strategy against unrestricted best responses."""
import subprocess
from time import perf_counter


def menu(game, history, mode):
    legal = game.actions(history)
    if mode == 'all':
        return list(legal)
    if mode not in ('jump', 'ladder', 'four', 'wide'):
        raise ValueError('Invalid menu')
    if mode == 'ladder' and not history:
        return [a for a in legal if game.bids[a].quantity == 3
                and game.bids[a].mode == 'fly' and game.bids[a].face != 1]
    floor_fly = 5 if mode == 'jump' else 4
    if not history:
        return [a for a in legal if (game.bids[a].quantity, game.bids[a].mode)
                in ((floor_fly, 'fly'), (3, 'zhai')) and game.bids[a].face != 1]
    previous = game.bids[history[-1]]
    if previous.quantity > 7 and mode != 'ladder':
        return [-1]
    choices = [-1]
    for kind, floor in (('fly', floor_fly), ('zhai', 3)):
        if mode == 'ladder':
            floor = 1
        for face in range(2, 7):
            raises = [a for a in legal if a >= 0 and game.bids[a].mode == kind
                      and game.bids[a].face == face and floor <= game.bids[a].quantity <= 8]
            if raises:
                choices.append(raises[0])
                if mode == 'wide' and len(raises) > 1 and kind == 'fly' and game.bids[raises[0]].quantity == 4:
                    choices.append(raises[1])
    return choices


def encode(game, mode):
    lines = [f'{len(game.prior)} {len(game.bids)}', ' '.join(map(str, game.prior))]
    for i, bid in enumerate(game.bids):
        group = 2*(bid.face-1)+int(bid.mode == 'zhai')
        lines.append(' '.join(map(str, (bid.quantity, group, *(row[i] for row in game.counts)))))
    for a in range(-1, len(game.bids)):
        history = () if a == -1 else (a,)
        for actions in (game.actions(history), menu(game, history, mode)):
            lines.append(' '.join(map(str, (len(actions), *actions))))
    return '\n'.join(lines)+'\n'


def train(exe, folder, game, seat, mode, steps, budget, growth):
    if seat not in (0, 1) or min(steps, budget, growth) < 1:
        raise ValueError('Invalid seat or nonpositive training budget')
    prefix = folder/f'seat{seat}'
    start = perf_counter()
    with prefix.with_suffix('.txt').open('w') as log:
        subprocess.run([exe, str(seat), str(steps), str(budget), str(growth), prefix.with_suffix('.bin')],
                       input=encode(game, mode), text=True, stdout=log, check=True)
    prefix.with_suffix('.time').write_text(str(perf_counter()-start))


def read_trace(path):
    result = []
    for line in path.read_text().splitlines():
        step, nodes, average, score, best, lower, cpu, memory = line.split()
        result.append(dict(step=int(step), histories=int(nodes), average=bool(int(average)),
                           score=float(score), best=float(best), tree_lower=float(lower),
                           cpu_seconds=float(cpu), peak_bytes=int(memory)))
    if not result or result[-1]['tree_lower'] > result[-1]['best']+1e-10:
        raise ArithmeticError('Invalid training trace')
    return result
