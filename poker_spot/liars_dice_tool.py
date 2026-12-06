"""Request contract for the opt-in post-session analysis tool."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

NAME = 'analyze_liars_dice_v1'
MODEL_ID = 'a5d87c94de9d8e380fefc8aa48dd0706e2a8176fee79a6b6f48ea4dbe79ae45f:generation=2'
ARTIFACT_SHA256 = 'd8e1e140d46c61abcbc4bece9df3b24949cbcc9aa0f856cd00abb6e33c8d35f1'
RULES_ID = 'confirmed-5v5-v1'
MAX_HISTORY = 150
MAX_OUTPUT_BYTES = 20_480
Die = Annotated[int, Field(ge=1, le=6)]
Probability = Annotated[float, Field(ge=0, le=1)]


class Contract(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, allow_inf_nan=False)


class BidInput(Contract):
    quantity: Annotated[int, Field(ge=1, le=14)]
    face: Die
    mode: Literal['fly', 'zhai']


class AnalysisInput(Contract):
    hero_hand: Annotated[list[Die], Field(min_length=5, max_length=5)]
    hero_seat: Annotated[int, Field(ge=0, le=1)]
    history: Annotated[list[BidInput], Field(max_length=MAX_HISTORY)]
    model_id: Literal[MODEL_ID]
    include_posterior: bool = False


class ChallengeAction(Contract):
    action: Literal['challenge']


class Challenge(Contract):
    own_contribution: Annotated[int, Field(ge=0, le=7)]
    prior_truth_probability: Probability
    model_truth_probability: Probability | None
    model_ev: Annotated[float, Field(ge=-1, le=1)] | None


class ModelIdentity(Contract):
    id: Literal[MODEL_ID]
    name: str
    rules_id: Literal[RULES_ID]
    artifact_sha256: Literal[ARTIFACT_SHA256]
    assumption: str


class Posterior(Contract):
    supported_hand_types: Annotated[int, Field(ge=0, le=252)]
    hand_order: str | None
    probabilities: Annotated[list[Probability], Field(min_length=252, max_length=252)] | None


class Utility(Contract):
    win: Literal[1]
    loss: Literal[-1]
    scope: str


class Continuation(Contract):
    status: Literal['abstain']
    reason: str


class WorkerLimits(Contract):
    cpu_seconds: Annotated[list[int], Field(min_length=2, max_length=2)]
    address_space_bytes: Annotated[list[int], Field(min_length=2, max_length=2)]


class WorkerMemory(Contract):
    VmPeak: int
    VmHWM: int


class Execution(Contract):
    platform: Literal['linux', 'win32']
    limits: WorkerLimits | None
    budget_enforced: bool
    worker_wall_seconds: float
    parent_wall_seconds: float
    worker_cpu_seconds: float | None = None
    memory_bytes: WorkerMemory | None = None


class AnalysisOutput(Contract):
    format: Literal['liars-dice-analysis-v1']
    input: AnalysisInput
    model: ModelIdentity
    status: Literal['ok', 'zero_model_support']
    legal_actions: Annotated[list[BidInput | ChallengeAction], Field(max_length=150)]
    challenge: Challenge | None
    challenge_utility: Utility
    posterior: Posterior
    continuation: Continuation
    gto_recommendation: None
    execution: Execution


def prepare(arguments):
    request = AnalysisInput.model_validate(arguments)
    if len(request.history) % 2 != request.hero_seat:
        raise ValueError('Hero must be the next player to act')
    return request.model_dump()


TOOL = {
    'name': NAME,
    'description': (
        'Post-session two-player Liar’s Dice analysis under the confirmed 5v5 飞/斋 rules. '
        'Send Hero’s five dice, seat (0 opens), full chronological bid history, and the listed frozen model ID. '
        'Returns legal actions, fair-dice prior truth probability, and immediate challenge EV conditional on '
        'the named experimental opponent model. Model probabilities depend on observed bids. '
        'Zero model support yields no model EV. The tool abstains from raise and GTO recommendations.'),
    'inputSchema': AnalysisInput.model_json_schema(),
    'outputSchema': AnalysisOutput.model_json_schema(),
    'annotations': {'readOnlyHint': True, 'destructiveHint': False, 'openWorldHint': False},
}
