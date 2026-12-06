# Post-session Liar’s Dice analysis

The opt-in `analyze_liars_dice_v1` tool reports legal bids, fair-dice
truth probabilities and immediate challenge EV conditioned on a frozen
opponent population. It accepts a complete public history and the next
player's five dice. It never needs the other player's actual dice.
[Confirmed rules](../experiments/liars_dice/RULES.md)

## Reading a result

- Seat 0 opens. Give all public bids from the opening in chronological
  order. Modes use `fly` (飞) and `zhai` (斋). Use the model ID in the
  tool schema.
- The **prior** uses 7,776 equally likely ordered opponent rolls. The
  **model probability** conditions those rolls on the observed bids using
  the identified frozen opponent population. Its policies are
  experimental and have substantial measured vulnerability.
- Challenge EV is `1 − 2 × P(bid is true)` with utility +1 for winning
  and −1 for losing. Opening histories have no challenge. When there is
  zero model support, the model probability and EV are absent and the
  fair-dice result is still available. Continuation and GTO recommendations
  abstain.
- The optional posterior lists 252 probabilities in lexicographic order
  of sorted five-dice multisets. The default returns only support size.

## Reproduction and limits

The worker packages 25,667 bytes of immutable data derived from the
accepted generation-2 snapshot. It loads only data tables and its
inference code. The SHA-256 is pinned in the tool contract. The exporter's
source snapshot, source hashes and original outputs are retained in the
[analysis study](../experiments/liars_dice/analysis-research.md).

```sh
OPENBLAS_NUM_THREADS=1 python scripts/export_liars_dice_model.py --output /tmp/liars_dice_v1.npz
OPENBLAS_NUM_THREADS=1 python -m unittest discover -s tests -p test_liars_dice.py -v
```

The regression suite compares against the original analyzer and raw-roll
counts, then uses the official MCP SDK on a real loopback HTTP server.
It logs first, warm-parent and repeated-request measurements, plus the
longest admitted 150-bid request. The parent shares the existing rate
and single-calculation slot. Every admitted call starts a disposable
worker. All Linux workers enforce 20-second CPU and wall budgets and
384 MiB address space. Address space and resident high-water mark are
recorded separately. Windows local measurements lack kernel address-space
and CPU limits.

## Release configuration and rollback

The default entry point retains its existing tool set. The installed
`create_hosted_turn_pilot_app` factory adds Dice only when
`POKER_LIARS_DICE_V1=1` and its existing Render, Linux and owner OAuth
requirements pass. Preserve the start command, provider plan, branch,
one-worker setting, credentials and resource limits.

Before enabling, verify the exact merge SHA, required CI and the
live baseline engine. Merge only `POKER_LIARS_DICE_V1=1` into the
configuration and verify the resulting deployment. Check `/health`
for the exact live SHA, engine `turn-pilot-v1` and the additional tool.
Also check `/ready`, unauthenticated denial, authenticated discovery,
actual calls and both existing river tools. Roll back by merging
`POKER_LIARS_DICE_V1=0`, then verify the resulting release and replay
the river smoke. Provider and ChatGPT acceptance are recorded separately
from local SDK results in [Issue #50](https://github.com/eddieyang-97/poker-solver/issues/50).
