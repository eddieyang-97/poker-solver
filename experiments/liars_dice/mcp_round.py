"""Stdio MCP adapter for the standalone, post-session Liar's Dice solver."""
import argparse
from pathlib import Path
from typing import Annotated, Any, Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field

from game import Bid, Game
from opening_audit import OpeningAudit
from solve_round import analyze, load_decisions, load_policy

Face = Annotated[int, Field(strict=True, ge=1, le=6)]


class ObservedBid(BaseModel):
    model_config = ConfigDict(extra='forbid')

    quantity: Annotated[int, Field(strict=True, ge=1, le=14)]
    face: Face
    mode: Literal['fly', 'zhai']


class RoundRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')

    hero_hand: Annotated[list[Face], Field(min_length=5, max_length=5)]
    hero_seat: Annotated[int, Field(strict=True, ge=0, le=1)]
    history: Annotated[list[ObservedBid], Field(max_length=150)]


def create_server(policy_path, library=None, blocks=8192, opening_audit=None, *,
                  sampling_mix=0., focus_hand=False, decision_paths=()):
    game = Game()
    policy, profile_sha256 = load_policy(game, policy_path)
    opening = OpeningAudit.load(game, opening_audit, profile_sha256) if opening_audit else None
    decisions = load_decisions(game, policy, profile_sha256, decision_paths)
    by_bid = {bid: index for index, bid in enumerate(game.bids)}
    server = FastMCP('Liar’s Dice Post-session Lab', log_level='WARNING')

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=False),
                 structured_output=True)
    def solve_liars_dice_round(request: RoundRequest) -> dict[str, Any]:
        """Analyze a past decision. Strategies depend on the supplied policy and reported solve scope."""
        if len(request.history) % 2 != request.hero_seat:
            raise ValueError('Hero seat must match the next seat to act')
        history = tuple(by_bid[Bid(x.quantity, x.face, x.mode)] for x in request.history)
        response = analyze(game, policy, request.hero_hand, history, library=library, blocks=blocks, opening_audit=opening,
                           sampling_mix=sampling_mix, focus_hand=focus_hand, decisions=decisions)
        response['policy_sha256'] = profile_sha256
        return response

    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--policy', type=Path, required=True)
    parser.add_argument('--opening-audit', type=Path)
    parser.add_argument('--decision-audit', type=Path, action='append', default=[])
    parser.add_argument('--reply-library', type=Path)
    parser.add_argument('--reply-blocks', type=int, default=8192)
    parser.add_argument('--sampling-mix', type=float, default=0.)
    parser.add_argument('--focus-hand', action='store_true')
    args = parser.parse_args()
    if not 1 <= args.reply_blocks <= 120000 or not 0 <= args.sampling_mix < 1:
        parser.error('Invalid reply block count or sampling mixture')
    server = create_server(args.policy, args.reply_library, args.reply_blocks, args.opening_audit,
                           sampling_mix=args.sampling_mix, focus_hand=args.focus_hand, decision_paths=args.decision_audit)
    server.run(transport='stdio')


if __name__ == '__main__':
    main()
