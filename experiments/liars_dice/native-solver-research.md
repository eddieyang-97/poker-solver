# Full-rule Liar’s Dice solver and local client

The solver uses the confirmed [two-player rules](RULES.md). It accepts
Hero's five dice and the complete sequence of public bids through a
command-line program or a local MCP stdio server.

- **Fixed-profile EV** scores every legal opening, challenge, raise and mode
  switch. Each value fixes the chosen action, then follows the supplied
  strategy profile for both seats. The calculation conditions opponent
  hands on the entire observed history. It reports zero support explicitly.
- **Complete remaining game** uses a full-history solve when the suffix fits
  the stated resource budgets. The two private ranges come from the
  profile and the public prefix. The solver evaluates exact chance and
  exact best responses within that conditional game.
- **One strategic reply** optimizes both Hero's immediate choice and the
  other seat's response. The supplied profile plays all subsequent
  actions. The deviation audit covers every legal action at both
  strategic turns, even when the Python trainer uses smaller menus.
  An optional C++ engine trains over every legal bid and reply.
- **Abstention** applies if the exact applicable NashConv or Hero hand's
  deviation gain exceeds 0.02 payoff units, or if the necessary profile
  range is missing. In this case the CLI and MCP expose diagnostics and
  fixed-profile estimates only.

The averaged one-bid training policy has imperfect recall. The game from a
given prefix, the strategic one-reply model and the full original game
have different quality measures. Profile-conditioned public beliefs
also differ from beliefs about a real opponent.

## Full-rule training

The native trainer uses the existing one-bid graph for all legal
house-rule actions and all 252 exact hand types. It caches per-hand
forward reach and reverse pair utilities within each eight-by-eight
crossed private-chance block. It applies signed regrets and linear
averaging in the full-rule run. The implementation never uses the
opponent's true hand as an input to a strategic choice.

The parity probe repeats 16 duplicate-hand blocks in axis/native/native/axis
order against the existing Python implementation. The native kernel
used 0.078 times the aggregate Python CPU, with maximum scaled update
error below 5.35e-16. With seeds 490221–490223 all three runs reached
32,768 blocks in 82–85 CPU seconds per seed. The full experiment used
309.36 CPU seconds and 305.16 MiB process peak working set.

| Seed | Full-game NashConv lower | Full-game NashConv upper |
| ---: | ---: | ---: |
| 490221 | 0.439052 | 1.899198 |
| 490222 | 0.458805 | 1.900272 |
| 490223 | 0.448119 | 1.888752 |

These are structural float64 bounds from the declared depth-one
full-history response search. The incumbent [axis study](axis-batches-research.md)
has higher lower endpoints, and its intervals overlap these. The new
bounds leave substantial vulnerability and do not establish an
unrestricted ordering or a near-equilibrium full-game policy.

## Stronger full-game response check

A second evaluator conditions on the entire history and picks each
deviation using only the responder's hand and the inferred opponent
range. It computes the expected payoff of its feasible pure choices
exactly, with frozen continuation where the search stops. It tries
one or two responder decisions and retains the strongest lower value
for each seat. The [receipt](outputs/native-training/profile-response.json)
retains both action orderings, all limits and the weaker results.

| Seed | Stronger full-game NashConv lower | Retained upper |
| ---: | ---: | ---: |
| 490221 | 0.807522 | 1.899198 |
| 490222 | 0.762270 | 1.900272 |
| 490223 | 0.795651 | 1.888752 |

The higher same-policy lower bounds expose stronger feasible attacks.
The full-game benchmark cannot use the smaller single-reply gaps in
place of those bounds. The check cost 35.80 CPU seconds over six seat
runs, with a 396.80 MiB desktop process peak. To reproduce, pass the
three saved policy files to
`experiments/liars_dice/run_profile_response.py --output /tmp/profile-response.json`.

## Strategic continuation measurements

The [raw continuation reports](outputs/continuation-native) use seed
490241, the first full-rule policy and Hero dice 1,1,2,3,5. Both
seats' deviations are scored exactly after native sampled training.
The native sampler can mix a uniform proposal with each public
range and increase proposal frequency for the requested Hero hand.
It importance-weights the other seat's samples in every regret update.
The scoring and admission audit always use the original profile-induced
ranges. This matters when the observed move is very rare for Hero's hand.

| Public history | Native blocks | One-reply NashConv | Hero hand regret | CPU seconds |
| --- | ---: | ---: | ---: | ---: |
| Opening | 8,192 | 0.106157 | 0.088716 | 9.25 |
| Opening | 65,536 | 0.022692 | 0.039873 | 63.73 |
| Opening | 120,000 | 0.014418 | 0.004138 | 154.06 |
| 4 fours 飞 | 8,192 | 0.029575 | 0.033794 | 6.58 |
| 4 fours 飞 | 65,536 | 0.006240 | 0.013069 | 59.41 |
| 3 fours 飞, 2 fours 斋 | 65,536 | 0.008226 | 0.166148 | 74.56 |
| 14 fives 斋 | 8,192 | 0.000070 | <0.000001 | 0.25 |

The opening and ordinary challenge pass the one-reply gate at their
long checkpoints. The unfocused switch fails on the specific hand
despite passing the public average. The late case also fits direct
complete-suffix evaluation. With a fixed profile these checks support
a post-session study of raising and bluffing. They leave full-game
opening or bluff frequencies unresolved.

At 16,384 blocks the focused importance-weighted switch measured
NashConv **0.015356** and hand regret **0.000810** in **14.34 CPU seconds**.
An exact dominance shortcut locked a reply to challenge whenever every
supported Hero hand made that bid false. The shortcut preserved the tested
quality and used 19.58 CPU seconds in its recorded pass. It remains
an optional research comparison. Both runs retain the original
public ranges for scoring.

Recording every private row for the 120,000-block opening replay
reproduced the public gap and certified 248 of 252 types at the same
0.02 threshold. The replay took 101.81 CPU seconds. A fresh CLI
process with the saved audit returned the 144 actions in 0.82 seconds
on the same desktop. Four types retain an explicit abstention.
The saved result uses the same frozen policy hash and allows no
cross-history or cross-model substitution.

## Worked decisions

All examples use Hero dice 1,1,2,3,5 and the model included with the
study. Their frequencies come from the accepted one-reply audit.

- **Opening.** 3 twos 飞 gets 34.7% and 4 threes 飞 gets 14.5%.
  Hero already has three qualifying twos under 飞. The four-threes
  bid needs help from the other dice and has different raise incentives.
- **Facing 4 fours 飞.** The policy raises to 5 fours 飞 80.3%,
  moves to 5 threes 飞 10.9%, and gives immediate challenge negligible
  weight. The immediate challenge EV against the profile is −0.937.
- **After 3 fours 飞, 2 fours 斋.** The policy uses the legal 斋→飞
  switch to 4 fours 94.1% and challenges 5.9%. The earlier 飞→斋
  switch reduced quantity by one. The reported challenge EV is −0.032.
- **Bluffing.** Each proposed bid includes own contribution, fair
  prior truth probability and history-conditioned truth probability
  before Hero chooses it. A bid's truth and its EV can diverge when the
  opponent may raise. Frequencies apply only where the stated model and
  solver audit pass.

## Run it locally

Run from the repository root with the project Python environment.
On PowerShell set `$env:OPENBLAS_NUM_THREADS='1'`. On Linux set the
corresponding environment variable and compile the C++17 kernels.

```sh
g++ -O3 -ffp-contract=off -std=c++17 -shared -fPIC \
  experiments/liars_dice/native_training.cpp -o /tmp/dice_training.so
g++ -O3 -ffp-contract=off -std=c++17 -shared -fPIC \
  experiments/liars_dice/native_reply.cpp -o /tmp/dice_reply.so
OPENBLAS_NUM_THREADS=1 python experiments/liars_dice/run_native_training.py \
  --library /tmp/dice_training.so --out-dir /tmp/dice-training
OPENBLAS_NUM_THREADS=1 python experiments/liars_dice/run_continuation.py \
  --library /tmp/dice_reply.so --policy /tmp/dice-training/native-linear-490221.npz \
  --out-dir /tmp/dice-continuation
```

The recorded Windows runs used g++ 14.2.0. Use the same compiler options except `-fPIC`, with
`-static-libgcc -static-libstdc++` and `.dll` outputs. The runners
retain source and binary fingerprints, all training checkpoints and
the full final policy tables. Use `--quick` for the 8,192-block
continuation checkpoints or `--case` and `--blocks` for one case.

```sh
POLICY=experiments/liars_dice/outputs/native-training/native-linear-490221.npz
python experiments/liars_dice/solve_round.py --policy "$POLICY" \
  --hand 1 1 2 3 5 --bid 14 5 zhai
python experiments/liars_dice/mcp_round.py --policy "$POLICY" \
  --opening-audit experiments/liars_dice/outputs/opening-audit/open-120000.json
```

The second command runs an MCP stdio process. Configure the local client
with the project Python executable, the `mcp_round.py` script path and
the policy path. The tool is `solve_liars_dice_round`, with a
`request` object containing `hero_hand`, `hero_seat` and the ordered
`history` as quantity, face and mode objects. It never needs the
opponent's actual dice. `--reply-library` and `--reply-blocks` are
local operator settings. An optional `--opening-audit` points to the
complete private-row opening report, with the companion
`continuation-protocol.json` in the same directory. It requires an
exact policy hash and action map and applies the 0.02 threshold to the
actual Hero hand. The included audit is
`outputs/opening-audit/open-120000.json`. The focused switch reproduction
takes `--reply-library`, `--reply-blocks 16384`, `--sampling-mix .2`
and `--focus-hand` with bids `--bid 3 4 fly --bid 2 4 zhai`.

Run the focused tests using the project interpreter and the
`test_native_training.py`, `test_endgame_solver.py` and
`test_mcp_round.py` unittest discovery patterns. Windows native tests
take the built paths through `DICE_NATIVE_LIBRARY` and
`DICE_NATIVE_REPLY_LIBRARY`. The MCP test launches an independent
process over real stdio with the installed official SDK.

The local release leaves the owner-private hosted analysis unchanged.
The ordinary and opening solve times above exceed the hosted 20-second
worker budget, and Windows RSS does not measure Linux address space.
Hosted strategies still require an independently measured release
candidate and the applicable strategy-quality evidence.

## Shared strategies for three exact histories

The optional offline refinement shifts probability from each failing row
toward its best move against the trained replies until its regret is 0.019.
All passing rows stay fixed. The opponent can respond to the new bid
distribution, so we recompute the minimum over every legal reply for
each opponent type after integrating the hidden Hero hand. Both 0.02
checks apply to the new pair. Each history has one shared strategy
for all hands. These three local solves use model-conditioned ranges
and frozen play after the reply. Combining their decisions across a
round has no equilibrium guarantee.

| History | Blocks | Rows changed | Public gap | Max hand regret | Admitted | Offline CPU s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Opening | 120000 | 4 | 0.014595 | 0.019000 | 252/252 | 178.28 |
| 4 fours 飞 | 65536 | 14 | 0.020151 | 0.019000 | 0/252 | 73.17 |
| 4 fours 飞 | 120000 | 5 | 0.008123 | 0.019970 | 252/252 | 141.11 |
| 3 fours 飞, 2 fours 斋 | 65536 | 159 | 0.008450 | 0.019638 | 252/252 | 91.94 |

These desktop timings include concurrent research workloads. The earlier
worked examples refer to the original runs. To regenerate, use the
run_continuation.py command above with --refine --audit-rows and the
corresponding --case open, ordinary or switch and --blocks from the table.
Use a separate output directory from the originals. Run the following
from the repository root with one OpenBLAS thread to replay the saved
first strategies with the full-profile evaluator and serve the accepted
rows locally. The replay checks the worst reply using a separate traversal
of the same policy graph. Reproducing the upper endpoint requires retraining.

```sh
D=experiments/liars_dice
R=$D/outputs/refined-decisions
python "$D/replay_decisions.py"
python "$D/mcp_round.py" --policy "$D/outputs/native-training/native-linear-490221.npz" \
  --opening-audit "$R/open-120000.json" \
  --decision-audit "$R/ordinary-120000.json" \
  --decision-audit "$R/switch-65536.json"
```

Use the same flags for solve_round.py. Up to eight non-opening audits
can be configured by the local operator. Tractable full suffixes take
precedence. Other histories use the original online computation and
can abstain. The local results cover three public histories only.
