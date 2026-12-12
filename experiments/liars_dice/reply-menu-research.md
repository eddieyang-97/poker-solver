# First-reply menus and unrestricted response bounds

The [paired-prefix study](paired-prefix-research.md) identified a
complete candidate with full-game NashConv in [0.799984, 0.948422].
It uses the optimized 144-bid opening, a defense trained at 24 opening
bids, then the 490221 suffix. Here we change only the response to
quantity-three and quantity-four openings. Every other policy row is
identical, including later occurrences of those bids.

## Experiment

The opener's two-decision feasible attack against the eight-choice
control opens at quantity five or more on only 1.67% of its chance
mass. This motivated a test of different raises **against the low
openings**. The four trial menus each contain challenge plus 15 raises.
Popularity is the original 490221 reply probability averaged over the
fair hand distribution. Each block below uses faces 2–6 in ascending
order. Retain only legal actions, remove duplicates in order and fill
any vacancies by popularity. Thus a 5 飞 reply is excluded after a
4 斋 opening, which requires at least 6 飞 to switch.

| Menu | Raises in priority order |
| --- | --- |
| Popular | Most popular 15 |
| Mixed | Most popular three, 5 飞, 4 斋 |
| High | 5 飞, 6 飞, 4 斋 |
| Fly | 4 飞, 5 飞, 6 飞 |

The trainer encodes this order as decreasing weights for selecting
the menu. It begins with zero regrets and uses the resulting trained
probabilities at all 24 openings. Each run minimizes the same
relaxation against all legal opener deviations with two hidden
decisions. Later decisions by the attacking opener can see the deal
only inside the upper-bound calculation. The actual policy conditions
on its own hand and the public opening. The 96-step screen is
exploratory. It led to independent restarts of Popular and Mixed for
512 steps. Step counts are matched, CPU time varies by menu.

The [comparison](outputs/reply-menus/comparison.json) includes the
control, actual profile EVs and per-seat bounds. We evaluate all
63,504 private pairs using their exact chance weights. The opener gets
two optimizing decisions, including every legal opening and follow-up
bid. The other seat gets two decisions after the 16 most probable
openings and one on the remainder. All branches remain in the sum.
For feasible attacks both seats follow the original suffix after the
cutoff. The informed calculation bounds unrestricted continuation above.
These are numerical float64 bounds. They use no sampling or outward rounding.

Because only seat one's policy changes, its best response against seat
zero is identical across targets. The second traversal from #78
recomputes this response once for each endpoint and checks it against
the saved values. The primary evaluator prices the opening attack
against each defense. The lowest upper endpoint receives a second
traversal of both opening-attack bounds. The traces in
[menus.json](outputs/reply-menus/menus.json) bound a restricted
training objective. The full-game comparison uses the actual policies
and the sum of both seats' response values.

## Results

| Menu | Steps | Seat 0 profile EV | NashConv lower | NashConv upper | Training CPU s |
| --- | ---: | ---: | ---: | ---: | ---: |
| #78 control | 512 | −0.089947 | 0.799984 | 0.948422 | 95.55¹ |
| Popular | 96 | −0.058228 | 0.610928 | 0.712107 | 34.11 |
| Mixed | 96 | −0.061649 | 0.616712 | 0.667243 | 29.97 |
| High | 96 | −0.032709 | 0.644327 | 0.676104 | 24.09 |
| Fly | 96 | −0.042353 | 0.621549 | 0.677498 | 32.38 |
| Popular | 512 | −0.065998 | 0.597292 | 0.689650 | 180.67 |
| Mixed | 512 | −0.067949 | 0.590569 | 0.632734 | 164.39 |

¹ Historical run including setup and replay. The six new timings
include selection, training and export with shared setup billed separately.

All six new upper bounds fall below the eight-choice control's lower
bound. Mixed 512 gives the smallest upper endpoint, 0.167251 below
the control lower endpoint. Its interval overlaps Popular 512. The
experiment establishes a benefit for these wider defenses over the
control and leaves the ordering among overlapping candidates open.

The strongest two-decision attack measured against Mixed 512 achieves
0.279076 for seat 0. Quantity-five or higher openings now account
for 12.29% of that attack. Seat 0's informed bound is 0.307955.
Seat 1 can still earn 0.311493 and has an upper bound of 0.324779
against the common opening and suffix. The resulting minimum
exploitability of 0.295285 per player (half NashConv) rules out
near-equilibrium quality. These attack distributions come from the
specified best-response search and can depend on tie breaking.

Training used 472.14 CPU seconds, 479.00 wall seconds and 363.50 MiB
peak working set on Windows. Evaluation and verification used 214.36
CPU seconds, 217.82 wall seconds and 426.41 MiB peak. These are
offline measurements with a single OpenBLAS thread. Both alternate
seat-zero replays for Mixed 512 agree within 1e-11. The available
hosted tool continues to use its separately reviewed tables.

## Reading the strategy

With 1,1,2,3,5 against 3 fours 飞, the saved Mixed 512 policy raises
to 5 fours 飞 58.41% of the time. Hero contributes only two fours
through the wild ones, so this raise needs at least three opposing
matches to be true. Facing 4 fours 飞 instead, it uses 5 fours 飞
34.08% and challenges 15.69%. With 2,3,4,5,6 at the latter history,
it challenges 25.98% and switches to 4 fours 斋 9.76%. Those rows show
how this defense mixes raises, switches and bluffs. They still admit
profitable deviations. The separate hosted one-reply strategy has a
different continuation assumption.

From `experiments/liars_dice` in the project Python environment:

```python
from pathlib import Path
from run_prefix_bounds import PrefixPolicy
from run_reply_menus import load_menus
from game import Bid

profile, base, opening, replies, _ = load_menus(Path('outputs/reply-menus'))
game = profile.game
model = PrefixPolicy(base, opening, replies['mixed-512'])
hero = game.hands.index((1, 1, 2, 3, 5))
history = (game.bids.index(Bid(3, 4, 'fly')),)
row = model.policy(len(history) % 2, hero, history)
print([(game.bids[a] if a >= 0 else 'challenge', p)
       for a, p in zip(game.actions(history), row) if p > 0])
```

## Reproduction

From the repository root on Linux use the archived #78 baseline and a
fresh output directory. On Windows use a fresh path and set
`$env:OPENBLAS_NUM_THREADS='1'` in PowerShell. Use a copy of
`outputs/reply-menus` with the evaluation command to replay identical
targets. Small rounding differences can change later regret updates.

```sh
D=experiments/liars_dice
R=$(mktemp -d)
export OPENBLAS_NUM_THREADS=1
python "$D/train_menus.py" --out-dir "$R"
python "$D/run_reply_menus.py" --out-dir "$R"
python -m unittest discover -s "$D/tests" -p test_reply_menus.py -v
```
