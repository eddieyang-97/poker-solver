# Larger sparse strategies and two obstructions to equilibrium

The [12,288-history archive](outputs/advance/strategy.npz) has **NashConv 0.095678**
and exploitability 0.047839. The exact NashConv is 13861556775420119/144877482995904000.
This passes the exploratory 0.10 target against unrestricted attacks under
the [house rules](RULES.md). Positive NashConv still rules out equilibrium.
The [earlier solver](restart-research.md) explains the training method
and the distinction between a model response and practical play.

## Training and stored results

Start both seats from the [verified 8,192-history pair](outputs/restart).
Use the same Wide menu. Restart for 768 steps with 16 additions per step
and 4,096 additional defense histories per seat. Initial positive regret
scales are 1,600 for the opener and 80 for the responder, multiplied by
0.15 per previous decision of that seat with a 0.1 floor. Initialize
new responses with 0.1 regret on challenge. No hidden opponent hand
is supplied to training decisions.

| Step | Histories per seat | Attack on opener | Attack on responder | Raw NashConv |
| ---: | ---: | ---: | ---: | ---: |
| 64 | 9200 | 0.035725 | 0.066732 | 0.102457 |
| 128 | 10224 | 0.035652 | 0.065671 | 0.101323 |
| 256 | 12272 | 0.035518 | 0.064298 | 0.099817 |
| 512 | 12288 | 0.035266 | 0.061990 | 0.097256 |
| 768 | 12288 | 0.034962 | 0.059938 | 0.094901 |

The [training receipt](outputs/advance/report.json) includes raw
strategy hashes, checkpoint scores and resource measurements.
Storage rounds cumulative probabilities to units of 1/255.
The actual archive is reloaded and checked with integer best responses.
Both seats selected the current policy at step 768. Entries above
use the best raw scores so far. Quantization increased NashConv by
0.000777. The saved opener earns +0.021421 in this profile. Unrestricted
attacks bound the game value for the opener within approximately
[−0.035394, +0.060284]. The numerical frozen-tree lower bound of
−0.073924 is uninformative. Restricting the responder to its first
decision and otherwise challenging yields 0.441152 NashConv. Keeping
its fourth decision too gives 0.173310.

Native CPU totaled 2,353.7 seconds. The two jobs took 1,327.4 and
1,059.5 wall seconds and peaked at 1,340 and 1,451 MiB respectively.
Python collection took 141.5 seconds and peaked at 2,695 MiB.

### Example decisions from the trained archive

Holding **1,1,2,4,5**, the opener bids 4 fives 飞 47.45% of the time.
As responder to 4 fours 飞 it raises to 5 fours 飞 54.51% of the
time. In the opener's seat after 4 fours 飞 → 3 fours 斋, it challenges
61.96% and returns to 5 fours 飞 37.65%. Holding **2,3,4,5,6**, the
opener bluffs 4 sixes 飞 62.35% of the time. After opening 4 fours 飞
and hearing 5 fours 飞, it always challenges. The model estimates
85.65% wins on that challenge. These are policy-specific post-session
examples. Withhold advice for zero-reach histories and automatic
fallbacks. Real opponents may condition their actions differently.

## Unanswered bids imply a positive gap

At an absent decision the sparse strategy always challenges. Sometimes
a player's own hand already makes a bid true and the opponent has no
stored response to it. That player can force +1 without predicting
anything about the opponent's hand.

The [first test](support_floor.py) counts ordered rolls that can do this
at opening, then separately on response to each possible opening.
Call the opening count A and the smallest response count B. Each player
unilaterally switches to such a bid when available and otherwise keeps
their original strategy. Evaluate each deviation against the original
opponent. Neither can lose value on any deal. Whenever both switches
are available in the original play, their gains sum to two because
the original utilities sum to zero. These events overlap with probability
at least AB / 7,776². The opener can condition on its own hand, but the
other hand is independent of its opening. Hence **NashConv ≥ 2AB / 7,776²**.
This holds under arbitrary retraining that preserves these missing
responses and the opening menu.

For the earlier pair, A = 156 and B = 6 give 13 / 419,904. The
[receipt](outputs/advance/holes.json) lists one witness bid per covered
hand aggregated by ordered roll weight. The 12,288-history pair still has A = 156 and B = 6. Adding
histories elsewhere did not remove this bound.

### A repair that cannot worsen either best response

At each missing first or second response, leave challenge alone unless
the defender's own contribution already meets the bid. In that case
challenging always loses. Raise instead to the highest ranked legal bid
true against a hypothetical copy of the defender's hand. Twice the last
quantity on the same face and mode is always a candidate. On that
hypothetical deal a higher bid must be false, and any counter-raise
will be challenged because the subtree was missing. Other deals need
not work out this way.

With `--stored`, also transfer challenge mass at stored histories when
it guarantees a loss and a raise exists in the menu. Use the highest
ranked available raise true against a copy of the hand, or the lowest
ranked available raise if none would be true. Keep the existing subtree.

Fix any opposing strategy and couple the original and repaired play up
to the first action changed. The original outcome there was −1. Any
legal continuation is at least as good. This argument holds for every
opposing strategy, including an unrestricted best response. Exact
re-evaluation checks both inequalities after storage.

For the 8,192-history pair, filling only the missing early decisions
added 281 opener and 33 responder rows. The first bound fell to zero
while NashConv improved by just 212591 / 3133163559600 (about 6.8 ×
10⁻⁸). Competing attacks were nearly as profitable. For the [12,288-history repair](outputs/advance/guarded.json),
we also enabled the stored-row transfer and added 278 opener and 33
responder rows. Exact NashConv fell to 46192405835503 / 482924943319680
(0.095651). The gains for the individual defenses were approximately
0.00000069 for the opener and 0.00002578 for the responder. This
test combines the two changes and does not isolate their effects.

## Why repairing certain losses is insufficient

Consider each face f for which both conditions hold.

1. Opening seven f 斋 is legal, and it is a legal reply to **every**
   opening in the stored menu.
2. Against that bid in those positions, each defender always challenges
   unless it has all five dice showing f.

For each such face, both seats can deviate when holding five f by
bidding seven f 斋 on their first decision. The bid is true regardless
of the other hand. On the k(k−1) ordered pairs of different qualifying
five-of-a-kind hands both deviations win, gaining two combined. On
the k matching pairs their combined gain is at least −2. When only
one seat deviates it wins for sure. Each ordered pair of pure hands
has probability 1 / 7,776². Thus the [second test](seven_zhai.py)
gives **NashConv ≥ max(0, 2k(k−2)) / 7,776²**. These bounds need not
be additive.

Even after the repair all six faces qualify, forcing at least
48 / 7,776². No amount of reweighting that retains both conditions
can reach zero. The bound is small and does not explain most of the
measured vulnerability. It does show that, with this opening menu,
an equilibrium must sometimes raise seven 斋 on a hand other than the
matching five of a kind, on at least four different faces across those
histories.

### Deliberately contesting seven

The [counter experiment](outputs/advance/counter.json) takes the guarded
strategy and changes behavior with exactly four matching dice. Against
seven f 斋, hypothesize five f across the table and choose the highest
ranked true raise for that hypothetical deal. For example, holding
2,2,2,2,1 against seven twos 斋, the special 飞 bonus allows 13 twos
飞. With 2,2,2,2,3 the choice is 11 twos 斋. The decision uses the
public face and own dice only. This can sacrifice winning challenges
against bluffs. The experiment
eliminated the second obstruction but left **both exact best-response
payoffs unchanged**. Satisfying this necessary condition does not
close the gap. The counter is a diagnostic, with no observed advantage
over the safer repair.

## Reproduction

From the repository root with the project Python environment, use

```sh
D=experiments/liars_dice
T=$(mktemp -d)
export OPENBLAS_NUM_THREADS=1
g++ -std=c++17 -O3 -march=native -ffp-contract=off -Wall -Wextra "$D/restart_sparse.cpp" -o "$T/restart"
python "$D/support_floor.py" advance "$T/restart" "$T/advanced"
python "$D/support_floor.py" repair "$D/outputs/restart" "$T/holes"
python "$D/support_floor.py" repair "$D/outputs/advance" "$T/guarded" --stored
python "$D/seven_zhai.py" "$T/guarded" "$T/counter"
python "$D/solve_sparse.py" audit "$D/outputs/advance" --max-nashconv 0.10
python "$D/solve_sparse.py" audit "$T/guarded" --max-nashconv 0.10
python "$D/solve_sparse.py" inspect "$D/outputs/advance" --hand 1 1 2 4 5 --bid 4 4 fly
python -m unittest discover -s "$D/tests" -p test_support.py -v
```

The three diagnostic receipts retain exact prices and hashes. Their
derived archives are regenerated from the checked-in seeds to avoid
duplicating the policy files. The repair can introduce actions outside
Wide, so use the original trained archive for further Wide restarts.
Compiler and hardware differences may change training. The measurements
used Windows, MinGW GCC 14.2.0 with the additional flags `-static
-Wl,--stack,33554432`, and one BLAS thread. The two native processes ran
concurrently. Their input was verified byte-identical to the merged seed.
No change to hosted strategy, rules or product interfaces follows.
