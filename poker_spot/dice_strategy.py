"""Worker-only lookup of audited strategies at exact public histories."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path

import numpy as np

from .dice_strategy_tool import DIGEST, POLICY, StrategyInput
from .liars_dice import ModelUnavailable, describe_bid, load_model
from .liars_dice_tool import RULES_ID

ARTIFACT = Path(__file__).with_name('data')/'dice_strategy_v1.npz'


def study(arguments):
    args = StrategyInput.model_validate(arguments).model_dump()
    rules = load_model()
    history = rules.history_ids(args['history'])
    hand = rules.hand_ids[tuple(sorted(args['hero_hand']))]
    result = dict(input=args, rules=RULES_ID, status='abstain', scope='unsupported_history',
                  policy_sha256=None, artifact_sha256=None, reply_nashconv=None, hand_regret=None,
                  frequencies=None, assumption='No audited strategy for this exact public history.')
    if history:
        last = history[-1]
        if int(rules.counts[hand, last])+7 < int(rules.bids[last, 0]):
            return dict(result, status='computed', scope='certain_challenge',
                        assumption='Even seven opposing matches cannot make the bid true. Challenge wins for sure.',
                        frequencies=[{'move': {'action': 'challenge'}, 'probability': 1.}])
    try:
        with ARTIFACT.open('rb') as source:
            data = source.read(256*1024+1)
    except OSError as error:
        raise ModelUnavailable('Missing strategy tables') from error
    if sha256(data).hexdigest() != DIGEST:
        raise ModelUnavailable('Strategy table checksum mismatch')
    with np.load(BytesIO(data), allow_pickle=False) as tables:
        if tables['policy'].item() != POLICY:
            raise ModelUnavailable('Strategy policy mismatch')
        for index in range(3):
            if history != tables[f'history{index}'].tolist():
                continue
            actions = tables[f'actions{index}']
            if not np.array_equal(actions, rules.actions[history[-1]+1 if history else 0]):
                raise ModelUnavailable('Strategy action mismatch')
            gap = float(tables[f'gap{index}'])
            regret = float(tables[f'regrets{index}'][hand])
            if not (0 <= gap <= .02 and 0 <= regret <= .02):
                raise ModelUnavailable('Invalid audit')
            probabilities = tables[f'probabilities{index}'][hand]
            moves = []
            for action, probability in zip(actions, probabilities, strict=True):
                if probability:
                    move = {'action': 'challenge'} if action == -1 else describe_bid(rules.bids[action])
                    moves.append({'move': move, 'probability': float(probability)})
            moves.sort(key=lambda item: -item['probability'])
            return dict(result, status='computed', scope='single_reply', frequencies=moves,
                        policy_sha256=POLICY, artifact_sha256=DIGEST, reply_nashconv=gap, hand_regret=regret,
                        assumption='Both ranges condition fair rolls on each seat’s bids under native-linear-490221. '
                                   'Hero and one opponent reply are strategic, then both use that frozen policy. '
                                   'Full-game strength remains unresolved. Omitted moves have zero probability.')
    return result
