"""Analyze a completed round or a decision from its public bid history."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path

import numpy as np

from endgame_solver import conditional_endgame
from game import Bid, Game
from opening_audit import DecisionAudit, OpeningAudit
from profile_values import ProfileValues
from recall_training import RecallPolicy
from strategic_reply import StrategicReply


def load_policy(game, path):
    data = path.read_bytes()
    return RecallPolicy.load(game, BytesIO(data)), sha256(data).hexdigest()


def load_decisions(game, policy, fingerprint, paths):
    if len(paths) > 8:
        raise ValueError('At most eight decision audits are supported')
    profile = ProfileValues(game, (policy, policy))
    decisions = {}
    for path in paths:
        audit = DecisionAudit.load(game, path, fingerprint, profile)
        if not audit.history or audit.history in decisions:
            raise ValueError('Expected unique non-opening histories')
        decisions[audit.history] = audit
    return decisions


def describe(game, action):
    if action == -1:
        return {'kind': 'challenge'}
    bid = game.bids[action]
    return {'kind': 'bid', 'quantity': bid.quantity, 'face': bid.face, 'mode': bid.mode}


def analyze(game, policy, dice, history, *, library=None, blocks=8192, endgame_iterations=256, opening_audit=None,
            sampling_mix=0., focus_hand=False, decisions=None):
    if len(dice) != 5 or any(type(die) is not int or not 1 <= die <= 6 for die in dice):
        raise ValueError('Hero must supply five integer dice between one and six')
    dice = tuple(sorted(dice))
    hand = game.hands.index(dice)
    history = tuple(history)
    solver = StrategicReply(game, (policy, policy))
    fixed = solver.profile.analyze(hand, history)
    if not history and opening_audit is not None:
        strategic, method = opening_audit.choose(hand), 'single_strategic_reply'
    else:
        strategic = conditional_endgame(solver.profile, hand, history, iterations=endgame_iterations)
        method = 'full_history_suffix'
        if strategic['status'] == 'budget_exceeded':
            if decisions and history in decisions:
                strategic = decisions[history].choose(hand)
            else:
                strategic = solver.analyze(hand, history, library=library, blocks=blocks,
                                           sampling_mix=sampling_mix, focus_hand=focus_hand)
            method = 'single_strategic_reply'
    actions = fixed['actions']
    strategy_fields = ('status', 'scope', 'hero_best_response_value', 'opponent_best_response_value',
                       'worst_opponent_reply_value', 'strategy_value', 'nashconv', 'continuation_nashconv',
                       'hero_hand_regret', 'public_histories', 'iterations', 'blocks', 'precomputed')
    result = {
        'rules': 'confirmed-5v5-v1',
        'hero': {'seat': len(history) % 2, 'dice': list(dice)},
        'history': [describe(game, action) for action in history],
        'fixed_policy': {'status': fixed['status'],
                         'assumption': 'Both seats use the supplied one-bid policy after the evaluated action'},
        'strategy': {
            **{k: strategic[k] for k in strategy_fields if k in strategic},
            'method': method,
            'belief_assumption': 'The supplied profile conditions each fair-dice prior on that seat’s public bids.',
        },
        'actions': [],
    }
    probabilities = strategic.get('strategy')
    trained = strategic.get('training_actions', strategic.get('root_actions', ()))
    probs = dict(zip(trained, probabilities, strict=True)) if probabilities is not None else None
    options = fixed['values'] if fixed['values'] is not None else [None]*len(actions)
    prior = np.asarray(game.prior)
    posterior, _ = solver.profile._posterior(history, result['hero']['seat'])
    counts = solver.profile.counts
    for action, ev in zip(actions, options, strict=True):
        row = describe(game, action)
        row['fixed_policy_ev'] = ev
        row['strategy_probability'] = probs.get(action, 0.) if probs is not None else None
        bid = history[-1] if action == -1 else action
        own = game.counts[hand][bid]
        eligible = counts[bid]+own >= game.bids[bid].quantity
        row['own_contribution'] = own
        row['fair_prior_truth_probability'] = float(np.clip(prior @ eligible, 0., 1.))
        row['model_truth_probability'] = None if posterior is None else float(np.clip(posterior @ eligible, 0., 1.))
        result['actions'].append(row)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--policy', type=Path, required=True)
    parser.add_argument('--hand', type=int, nargs=5, required=True)
    parser.add_argument('--bid', action='append', nargs=3, metavar=('QUANTITY', 'FACE', 'MODE'), default=[])
    parser.add_argument('--opening-audit', type=Path)
    parser.add_argument('--decision-audit', type=Path, action='append', default=[])
    parser.add_argument('--reply-library', type=Path)
    parser.add_argument('--reply-blocks', type=int, default=8192)
    parser.add_argument('--sampling-mix', type=float, default=0.)
    parser.add_argument('--focus-hand', action='store_true')
    parser.add_argument('--endgame-iterations', type=int, default=256)
    args = parser.parse_args()
    if not 1 <= args.reply_blocks <= 120000 or not 0 <= args.sampling_mix < 1:
        parser.error('Invalid reply block count or sampling mixture')
    game = Game()
    try:
        history = tuple(game.bids.index(Bid(int(quantity), int(face), mode)) for quantity, face, mode in args.bid)
        policy, fingerprint = load_policy(game, args.policy)
        opening = OpeningAudit.load(game, args.opening_audit, fingerprint) if args.opening_audit else None
        decisions = load_decisions(game, policy, fingerprint, args.decision_audit)
        result = analyze(game, policy, args.hand, history, library=args.reply_library, decisions=decisions,
                         blocks=args.reply_blocks, endgame_iterations=args.endgame_iterations, opening_audit=opening,
                         sampling_mix=args.sampling_mix, focus_hand=args.focus_hand)
        result['policy_sha256'] = fingerprint
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
