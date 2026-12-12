# Full-game bounds for opening and reply strategies

This study uses the [confirmed house rules](RULES.md). Every target is
a complete behavioral policy. Only the first two public decisions can
change. From the third decision onward both seats use the one-bid
`native-linear-490221` policy, even when the latest bid could itself
have opened the round. Each choice uses only the acting player's
hand and public history. All results are offline.

## Why the opening audit needed a deeper test

[The original one-reply experiment](native-solver-research.md) optimizes
one opening and one reply. We recover the full reply tables using the
same 120,000 crossed chance blocks and seed 490241. Recomputing the
four refined rows reproduces the archived opening within 7.28e-15
absolute error. The archived probabilities define the target.

The paired profile reproduces the original one-reply value 0.006349
and gap 0.014595. Against the same replies the opener can achieve
0.011580 by optimizing one move or 0.594603 by planning two. Both
payoffs use frozen subsequent play. A low one-reply gap leaves room
for an attack that chooses the opening in anticipation of the next
decision. The full-game lower bound for this pair exceeds one.

## Measuring unrestricted responses

For each responder, compute a suffix table by backward induction on
seat and last bid, retaining one entry per pair of private types.
Challenge pays +1 to the responder when it wins and −1 otherwise.

- The feasible table averages both players' future actions under the
  fixed suffix. The responder can actually follow that strategy.
- The optimistic table gives only the responder the opposing hand
  after the cutoff. It takes per-deal maxima at responder turns and
  averages the target's fixed actions otherwise. Extra information can
  only increase the best-response value.

Before the cutoff, a candidate move is priced by summing over the
hidden opponent types **before** maximizing for the acting hand. After
observing an opponent move, multiply that range by its likelihood.
Keep masses unnormalized so that branches add. Batching histories
with the same last bid shares matrix products while retaining separate
beliefs, actions and maxima. No rare or off-menu observation is pruned.

Seat 0 optimizes two decisions across all 144 openings. Seat 1 optimizes
two decisions following the 16 highest-mass openings of the target
and one everywhere else. Every optimized node considers every legal
action. Both endpoints include all 63,504 ordered private type pairs,
weighted by their exact roll multiplicities. The evaluator verifies
the direction of refinement from one to two hidden decisions. Adding
the two feasible response values lower-bounds NashConv because the
profile payoffs cancel. The same sum with optimistic continuations
upper-bounds it. Exploitability here is half NashConv.

## Training

Both optimizers use exact private chance, regret matching+ and a pure
best response each iteration. The defender updates separately for
each of its own hands. An attack's payoff is linear in the defender's
row when its choices are held fixed. The gradient integrates the
attacker's private chance weights. Each step replays that payoff.
We retain the defender iterate with the smallest worst-case payoff.
A linearly weighted mixture of the attacks, minimized separately at
each defender row, gives a lower bound on the **training objective**.
The traces in [defense.json](outputs/paired-prefix/defense.json) and
[openings.json](outputs/paired-prefix/openings.json) measure those
restricted objectives. Unrestricted response intervals are measured
separately against the saved policies.

- **First replies.** At each of the 24 openings of quantity 3 or 4,
  allow challenge and the seven or fifteen raises with highest
  prior-weighted probability under the original reply. For any other
  opening use the original reply. The opener can select the best of
  those outside options for each hand. It optimizes two decisions
  against each candidate defense. The fixed and revealed objectives
  use the corresponding suffix tables. Width eight runs for 512 steps.
  The wider 64-step run is a cost and menu probe, with unequal work.
- **Opening.** Minimize seat 1's response value with one hidden decision
  followed by the optimistic suffix. Try the 16 most frequent openings
  of the archived audit and all 144. Both use 256 steps. Reply choices
  cover all legal actions. The trained opening uses only seat 0's
  private hand. Its training opponent's later information advantage
  is never part of the saved policy.

These components can be tested in different combinations. Against a
fixed first-reply defense the opener's best response is independent
of the target opener's own probabilities. Analogously, seat 1's best
response depends on the opening and subsequent seat 0 play. The
benchmark reuses seat bounds only where the opponent is identical.

## Measured results

The full 144-bid opening with the eight-choice defense trained for
informed continuation has NashConv **[0.799984, 0.948422]**. The
original 490221 control has **[1.071735, 1.658293]**. The candidate's
upper endpoint is 0.123313 below the control's lower endpoint. Thus
even the optimistic response against the candidate earns less across
both seats than the executable attack against the original. This is a
full-game comparison under the confirmed rules using structural
float64 bounds. Arithmetic is not outward rounded.

| Opening | Defense | Seat 0 profile EV | NashConv lower | NashConv upper |
| --- | --- | ---: | ---: | ---: |
| Original | Original | 0.143813 | 1.071735 | 1.658293 |
| Refined | Original | 0.063959 | 0.883160 | 1.602808 |
| Refined | Paired | 0.006349 | 1.120897 | 1.645796 |
| Refined | Fixed 8 | 0.079376 | 0.708605 | 1.660176 |
| Refined | Fixed 16 | 0.098413 | 0.735630 | 1.535216 |
| Refined | Revealed 8 | 0.170479 | 1.014785 | 1.433629 |
| Optimized 16 | Original | −0.074355 | 0.691422 | 1.150577 |
| Optimized 16 | Fixed 8 | −0.029949 | 0.516867 | 1.207946 |
| Optimized 16 | Revealed 8 | 0.018517 | 0.823047 | 0.981398 |
| Optimized 144 | Original | −0.136771 | 0.668360 | 1.117601 |
| Optimized 144 | Fixed 8 | −0.110017 | 0.493804 | 1.174970 |
| Optimized 144 | Revealed 8 | −0.089947 | 0.799984 | 0.948422 |

The fixed-eight defense gives the lowest measured attack in this
set. Its upper endpoint still overlaps the control. Training against
revealed continuation gives the smallest upper endpoint, at a cost in
feasible attack value. The reported ordering applies only to separated
intervals. Neither the paired solve nor minimizing the revealed bound
solves unrestricted play. The strongest measured attack against the
selected candidate still earns 0.488491 for seat 0 and 0.311493 for
seat 1. The latter interval is already narrow, up to 0.324779.
Seat 0's upper value is 0.623643.

The 16 deeper branches cover 97.30% of control opening mass, 99.77%
of refined opening mass, all of the 16-bid policy and 89.40% of the
144-bid candidate. The new control and opening-only lower endpoints
improve on the earlier 0.910663 and 0.637472 feasible attacks from
[#75](https://github.com/eddieyang-97/poker-solver/pull/75).
Selection among these experiments is exploratory. No unrestricted
recommendation follows from solving either training objective.

## Checks and resources

The [benchmark](outputs/paired-prefix/bounds.json) reports both
seat values, posterior search budgets, interval widths, profile EVs,
source hashes and timing. A separate scalar raw-dice rollout uses
4,096 rounds and seed 490311 per profile. All 12 exact profile EVs
fall within the corresponding individual 95% Hoeffding intervals.
These sampled diagnostics do not determine the response bounds.

The small-game tests use independent full history trees and exact
chance for both seats. They check the hidden and revealed cuts,
partial budgets, unrestricted best-response containment, policy
dispatch and both optimizers. A [second full-game traversal](outputs/paired-prefix/replay.json)
checks the two endpoints used for the separation. It shares the game
and stored strategies, reconstructs suffix values recursively and
batches different opening observations instead of grouping later bids.

Windows, Python 3.14.8, NumPy 2.5.4, one OpenBLAS thread. Costs are
desktop measurements for offline research.

| Stage | CPU s | Wall s | Peak working set MiB |
| --- | ---: | ---: | ---: |
| Paired replay | 111.02 | 112.97 | 294.70 |
| Reply defense runs | 200.31 | 202.91 | 293.19 |
| Opening runs | 40.41 | 40.85 | 366.48 |
| All 12 targets and scalar diagnostics | 451.27 | 457.97 | 299.69 |
| Separate endpoint replay | 134.58 | 136.94 | 425.36 |

The replay matched both sums within 3e-16. Its desktop memory peak
exceeds the hosted worker budget.

## Reproduction

Use the project Python environment with NumPy. The compiled kernel is
needed only to regenerate the initial paired replies. From the repository
root on Linux run the following to generate fresh results in a new
directory, or point the evaluation and verification scripts at a copy of
`experiments/liars_dice/outputs/paired-prefix` to replay the
frozen strategies. Each evaluation writes its own timing receipt.

```sh
D=experiments/liars_dice
R=$(mktemp -d)
export OPENBLAS_NUM_THREADS=1
g++ -O3 -ffp-contract=off -std=c++17 -shared -fPIC "$D/native_reply.cpp" -o "$R/reply.so"
python "$D/train_prefix.py" --library "$R/reply.so" --out-dir "$R"
python "$D/train_defense.py" --out-dir "$R"
python "$D/train_opening.py" --out-dir "$R"
python "$D/run_prefix_bounds.py" --out-dir "$R"
python "$D/verify_prefix.py" --out-dir "$R"
python -m unittest discover -s "$D/tests" -p test_prefix_bounds.py -v
```

On Windows use the [native build flags](native-solver-research.md#run-it-locally)
and `$env:OPENBLAS_NUM_THREADS='1'`. The training drivers take fixed
iteration counts. Arithmetic order, tied actions and the BLAS build can
alter later iterates. Use the archived arrays to compare identical
targets, and treat new training runs as separate targets if they differ.

For a direct strategy query, from the experiment directory run:

```python
from pathlib import Path
from run_prefix_bounds import PrefixPolicy, load_targets

profile, base, _, _, openings, replies, targets = load_targets(Path("outputs/paired-prefix"))
opening, reply = targets["opening144_revealed8"]
model = PrefixPolicy(base, openings[opening], replies[reply])
game = profile.game
hand = game.hands.index((1, 1, 2, 3, 5))
history = ()
row = model.policy(len(history) % 2, hand, history)
print([(game.bids[a] if a >= 0 else "challenge", p)
       for a, p in zip(game.actions(history), row) if p > 0])
```

Histories are legal ordered tuples of bid indices. Frequencies describe a
research policy with material exploitable deviations. The hosted study
uses its separately audited model.
