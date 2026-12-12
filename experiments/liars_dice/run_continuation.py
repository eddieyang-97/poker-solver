"""Reproduce the all-legal-action strategic-reply measurements."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
from time import perf_counter, process_time

from game import Bid, Game
from recall_training import RecallPolicy
from run_fixed_strategy import peak_memory
from strategic_reply import StrategicReply

BASE = Path(__file__).resolve().parent
HAND = (1, 1, 2, 3, 5)
SEED = 490241
CASES = (
    ('open', (), (8192, 65536, 120000)),
    ('ordinary', (Bid(4, 4, 'fly'),), (8192, 65536)),
    ('switch', (Bid(3, 4, 'fly'), Bid(2, 4, 'zhai')), (8192, 65536)),
    ('terminal', (Bid(14, 5, 'zhai'),), (8192,)),
)
SOURCES = ('game.py', 'fixed_strategy.py', 'recall_training.py', 'profile_values.py', 'strategic_reply.py',
           'native_reply.cpp', 'native_reply.py', 'run_fixed_strategy.py', 'run_continuation.py')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--policy', type=Path, required=True)
    parser.add_argument('--library', type=Path, required=True)
    parser.add_argument('--out-dir', type=Path, required=True)
    parser.add_argument('--quick', action='store_true', help='Run only the shortest checkpoint per case')
    parser.add_argument('--case', choices=tuple(row[0] for row in CASES))
    parser.add_argument('--blocks', type=int, help='Override the checkpoint budget for a single case')
    parser.add_argument('--sampling-mix', type=float, default=0.)
    parser.add_argument('--focus-hand', action='store_true')
    parser.add_argument('--guaranteed-checks', action='store_true')
    parser.add_argument('--audit-rows', action='store_true')
    parser.add_argument('--refine', action='store_true', help='Refine high-regret rows and repeat the best-reply audit')
    args = parser.parse_args()
    if args.blocks is not None and (args.case is None or not 1 <= args.blocks <= 120000):
        parser.error('An override needs a case and a block count between 1 and 120000')
    if not 0 <= args.sampling_mix < 1:
        parser.error('The sampling mixture must be in [0,1)')
    args.out_dir.mkdir(parents=True, exist_ok=True)
    game = Game()
    policy = RecallPolicy.load(game, args.policy)
    solver = StrategicReply(game, (policy, policy))
    protocol = {'hero_hand': HAND, 'seed': SEED, 'tolerance': .02,
                'policy_sha256': sha256(args.policy.read_bytes()).hexdigest(),
                'library_sha256': sha256(args.library.read_bytes()).hexdigest(),
                'sources_lf': {name: sha256((BASE/name).read_bytes().replace(b'\r\n', b'\n')).hexdigest()
                               for name in SOURCES},
                'platform': platform.platform(), 'openblas_threads': os.getenv('OPENBLAS_NUM_THREADS'),
                'sampling_mix': args.sampling_mix, 'focus_hand': args.focus_hand, 'audit_rows': args.audit_rows,
                'guaranteed_checks': args.guaranteed_checks, 'refine': args.refine}
    (args.out_dir/'continuation-protocol.json').write_text(json.dumps(protocol, indent=2)+'\n', encoding='utf-8')
    hand = game.hands.index(HAND)
    for name, bids, checkpoints in CASES:
        if args.case is not None and args.case != name:
            continue
        history = tuple(game.bids.index(bid) for bid in bids)
        if args.blocks is not None:
            checkpoints = (args.blocks,)
        for blocks in checkpoints[:1] if args.quick else checkpoints:
            start, cpu = perf_counter(), process_time()
            row = solver.analyze(hand, history, library=args.library, blocks=blocks, seed=SEED,
                                 sampling_mix=args.sampling_mix, focus_hand=args.focus_hand,
                                 audit_rows=args.audit_rows, guaranteed_checks=args.guaranteed_checks, refine=args.refine)
            row.update(wall=perf_counter()-start, cpu=process_time()-cpu, peak=peak_memory(), history=history)
            path = args.out_dir/f'{name}-{blocks}.json'
            entries = (f'  {json.dumps(key)}: {json.dumps(value, allow_nan=False, separators=(",", ":"))}'
                       for key, value in row.items())
            path.write_text('{\n'+',\n'.join(entries)+'\n}\n', encoding='utf-8', newline='\n')
            print(f'{path.name} {row["status"]} {row.get("continuation_nashconv")}', flush=True)


if __name__ == '__main__':
    main()
