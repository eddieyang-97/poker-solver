"""Strict transport contract for bounded post-session strategy study."""
from typing import Annotated, Literal

from pydantic import Field, model_validator

from .liars_dice_tool import BidInput, ChallengeAction, Contract, Die, Execution, MAX_HISTORY, Probability, RULES_ID

NAME = 'study_liars_dice_strategy_v1'
POLICY = '67d99c962a679dfb7036b775a23cf3e34ecc5e190fe9ef283a37a7b1195f87df'
DIGEST = 'bb03b918f8e789e2aa969b899b9f6aafc109148f70614b1a46640482684392bb'


class StrategyInput(Contract):
    hero_hand: Annotated[list[Die], Field(min_length=5, max_length=5)]
    hero_seat: Annotated[int, Field(ge=0, le=1)]
    history: Annotated[list[BidInput], Field(max_length=MAX_HISTORY)]

    @model_validator(mode='after')
    def validate_seat(self):
        if self.hero_seat != len(self.history) % 2:
            raise ValueError('Hero must be next to act')
        return self


class Move(Contract):
    move: BidInput | ChallengeAction
    probability: Probability


class StrategyOutput(Contract):
    input: StrategyInput
    status: Literal['computed', 'abstain']
    scope: Literal['single_reply', 'certain_challenge', 'unsupported_history']
    rules: Literal[RULES_ID]
    assumption: str
    policy_sha256: Literal[POLICY] | None
    artifact_sha256: Literal[DIGEST] | None
    reply_nashconv: Annotated[float, Field(ge=0, le=.02)] | None
    hand_regret: Annotated[float, Field(ge=0, le=.02)] | None
    frequencies: Annotated[list[Move], Field(min_length=1, max_length=150)] | None
    execution: Execution

    @model_validator(mode='after')
    def validate_result(self):
        if (self.status == 'computed') != bool(self.frequencies):
            raise ValueError('Inconsistent strategy status')
        if (self.status == 'abstain') != (self.scope == 'unsupported_history'):
            raise ValueError('Inconsistent scope')
        for field in (self.policy_sha256, self.artifact_sha256, self.reply_nashconv, self.hand_regret):
            if (field is not None) != (self.scope == 'single_reply'):
                raise ValueError('Inconsistent strategy audit')
        if self.frequencies and abs(sum(x.probability for x in self.frequencies)-1) > 1e-12:
            raise ValueError('Invalid probability mass')
        return self


TOOL = {
    'name': NAME,
    'description': (
        'Study a past 5v5 Liar’s Dice decision. Supply Hero dice, seat (0 opens), and all chronological bids. '
        'Returns model-dependent move frequencies at the opening, after 4 fours fly, or after 3 fours fly '
        'then 2 fours zhai. One strategic reply, frozen play thereafter. Report scope and assumptions. '
        'Also identifies certain winning challenges. Otherwise abstains. Never present as full-game GTO.'),
    'inputSchema': StrategyInput.model_json_schema(),
    'outputSchema': StrategyOutput.model_json_schema(),
    'annotations': {'readOnlyHint': True, 'destructiveHint': False, 'openWorldHint': False},
}
