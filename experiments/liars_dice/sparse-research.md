# Full-game best responses and a sparse solver

The [saved pair](outputs/sparse/strategy.npz) has **NashConv 0.150564**.
The [report](outputs/sparse/report.json) includes exact fractions for
both best-response payoffs and their sum. Exploitability is half that
sum. These values apply to the actual stored strategy for the
[confirmed house rules](RULES.md). A zero gap would certify equilibrium.
This pair is still exploitable. The hosted tools have separate models.

## Using the saved policy

From the repository root with the project Python environment, run

```sh
D=experiments/liars_dice
P="$D/outputs/sparse"
export OPENBLAS_NUM_THREADS=1
python "$D/solve_sparse.py" audit "$P"
python "$D/solve_sparse.py" inspect "$P" --hand 1 1 2 4 5
python "$D/solve_sparse.py" inspect "$P" --hand 1 1 2 4 5 --bid 4 4 fly
```

Repeat `--bid QUANTITY FACE MODE` for each bid, earliest first. Use
`fly` (飞) or `zhai` (斋). Enter only the acting player's five dice.
Each row is a complete distribution for post-session study. A missing
non-root decision explicitly challenges. The output flags this as
`fallback`. An `off_path` history has zero probability with that hand
under this pair. Its behavior is specified for adversarial evaluation.
Withhold advice there. On supported histories the challenge probability
uses the opponent's hand distribution conditional on their observed
actions under this specific policy. Real players can differ.

### Reading a round

With **1,1,2,4,5**, the archive opens 4 fives 飞 51.76% and 4 fours 飞
27.45%. Facing an opening 4 fours 飞 with this hand, a challenge wins
14.94% under the model. The response raises to 5 fours 飞 52.16% and
switches to 3 fours 斋 3.92%. After **4 fours 飞 → 3 fours 斋 → 5 fours
飞**, the responder instead raises to 6 fours 飞 94.51%. That hand
contributes three wild-mode fours, so the last raise needs three
opposing matches. Both mode switches and the preceding bids matter.

With **2,3,4,5,6**, the archive opens 4 sixes 飞 61.18% despite holding
only one six. This bluff needs three opposing matches. After opening
4 fours 飞 and hearing 5 fours 飞, the model estimates an 85.51% chance
of winning a challenge and challenges 94.90%. The challenge rate is a
strategy probability. The win probability describes the opposing hand
distribution. Neither is a recommendation against an unknown opponent.

## What changed

The [previous study](third-decision-research.md) bounded NashConv in
[0.466638, 0.509080] with the 490221 continuation. Here each player
uses a separate public tree, retains their exact hand and remembers
every bid. The trees can reach beyond the fourth public decision. No
player sees the opposing dice. No other model chooses later actions.

For each seat, minimize the payoff of the other seat's unrestricted
best response. At a fixed-policy decision, multiply the private reach
of each hand by its action probabilities and add child values. At an
attacking decision, maximize separately for each attacker hand **after**
summing over all opposing hands. Keep unnormalized reach through the
maximum. At an unexpanded defense, the attacker knows a raise will be
challenged. Among such raises on one face in one mode, only the lowest
legal unexpanded quantity can maximize truth probability strictly.
Expanded alternatives and the option to challenge are always evaluated
separately. All 144 openings, all legal deviations at later histories
and the exact weights of all 63,504 private pairs are accounted for.

The [native trainer](sparse_solver.cpp) computes a pure best response,
then replays it in the other direction to update positive cumulative
counterfactual regrets. Replay transports only attacking hands that chose
each preceding attack. Defender regret omits the defender's own reach.
At zero defender reach an arbitrary legal response, challenge, suffices.
Each pass checks the two calculations against one another.

Grow the tree at currently exploited bids, ranked by the attack's
reach-weighted gain over challenging or using an expanded branch.
This score orders growth and does not predict the benefit of expansion.
Training freezes the tree when its history budget fills or after half
the steps. New decisions start at zero regret. The running strategy at
each decision weights policies by own realization reach and iteration
number since that decision was added. Compare it with the current
strategy at powers of two and at the last step. This adaptive average
need not equal a mixture of the entire sequence of changing trees.

### What the lower bounds mean

After freezing the tree, mix attacking plans with weights proportional
to their step numbers. Accumulate terminal counterfactual payoffs,
then minimize recursively at each defense decision for each hand.
This prices a single attack mixture against even the best permitted
defense on that tree. Earlier checkpoints can be represented by
challenging at later additions. The sum of the two attack guarantees
is a numerical **floor for that particular pair of trees and menus**.
A checkpoint value of −1 before the first frozen update is the trivial
per-seat bound. Tree floors are float64, without directed rounding.

The additional [mixture test](sparse_mix.py) considers private draws
between the eight frozen candidates for each seat. Construct a probe
with 95% on the best raw candidate for that seat and split the rest
equally. Condition the mixture on each component's own prior action
probabilities given the entire public history and own hand. The attacker
cannot see the component. Replay one best response against every
component separately and check the weighted sum. Even the minimum
component payoff is guaranteed against any mixture of these candidates.
The bound does not extend to newly trained policies.

### Why the stored result is exact

1. The [Python evaluator](sparse_audit.py) enumerates every legal
   attacking raise, including those eliminated by native dominance. It
   reconstructs both pure best responses. A forward replay sums terminal
   values by convolving the two reached count distributions. It also
   checks total terminal mass and the actual profile payoff.
2. Each seat's vulnerability depends only on its own policy. Select the
   lowest measured vulnerability independently per seat, then reevaluate
   the combined pair. Quantize cumulative probabilities to multiples of
   1/255 for storage, reload the result and repeat the evaluations.
   Rounding can change actions and support.
3. The [integer evaluator](sparse_exact.py) computes both unrestricted
   best responses to the saved pair again. With at most D stored policy
   decisions along a path, start each opposing hand with its ordered roll
   multiplicity times 255^D. Divide by 255 **before** multiplying by each
   stored action numerator. Every division is exact. At attacking nodes
   use integer signed tail counts for every legal bid. A vector entry has
   magnitude at most 7,776 × 255^D. Use signed 64-bit arrays when this fits
   and Python integers otherwise. The final chance sum uses Python integers
   and denominator 7,776² × 255^D. Only the archive's response values and
   derived gap have this rational guarantee.

## Evidence and remaining limits

| Run | Steps | History cap per seat | Growth | Tree floor | Raw NashConv | CPU s¹ | Peak MiB¹ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| All | 128 | 128 | 4 | 0.148502 | 0.768091 | 19.5 | 157 |
| All | 1,024 | 512 | 8 | 0.195960 | 0.414435 | 603.8 | 591 |
| Jump | 2,048 | 2,048 | 2 | 0.176160 | 0.229948 | 534.3 | 248 |
| Jump | 1,024 | 4,096 | 8 | 0.153774 | 0.238321 | 550.6 | 488 |
| Ladder | 1,024 | 2,048 | 16 | 0.291454 | 0.408442 | 400.0 | 248 |
| Four | 1,024 | 2,048 | 16 | 0.086107 | 0.195805 | 362.7 | 248 |
| Wide | 1,536 | 3,072 | 16 | 0.070073 | 0.163096 | 857.7 | 369 |
| Wide | 4,096 | 2,048 | 8 | 0.102413 | 0.150340 | 1,379.0 | 248 |

¹ Native training CPU summed across seats, larger of the two process peaks.
Python analysis peaked at 1,494 MiB.

The schedules explore different tradeoffs. They are deterministic and
use no sampled deals or random seed. They differ in compute as well as
strategy class. The `all` runs allow every legal action at every stored
decision. For the other menus use faces 2–6 and cap the defender's
raises at quantity eight. Always include challenge when legal.

* **Ladder** opens 3 飞. Later it takes the first legal quantity on
  each face in each mode.
* **Jump** opens 5 飞 or 3 斋. Later it takes the first legal quantity
  on each face at or above those floors.
* **Four** changes the 飞 floor and opening to four.
* **Wide** adds a second 飞 raise at five wherever Four offers four.

Jump, Four and Wide always challenge bids above seven. These restrictions
affect only the trained seat. Assessments still price all legal attacks.
The first pilot with the Jump menu and 2,048 histories reached 0.375135
at 128 steps and 0.250660 at 1,024. Those exploratory values preceded
the frozen-tree diagnostics. The table and machine-readable evidence
use the final implementation.

### What remains unsolved

Both selected seats come from the last Wide trial. The stored opener
earns +0.025782 in this pairing. An unrestricted opener can earn
+0.099098 against the responder. An unrestricted responder can earn
+0.051466 against the opener. These imply a game value for seat zero in
approximately [−0.051466, +0.099098]. The exact NashConv of the archive
is 65439918329793397 / 434632448987712000. The rounded archive loses
0.000224 in NashConv relative to its unrounded pair.

Holding the stored opener fixed, retain only the first response and
challenge thereafter. NashConv is 0.449643. Retaining the exact same
fourth decisions as the archive as well brings it down to 0.199500.
Restoring later responses gives 0.150564. The opener's tree reaches
nine public decisions and the responder's reaches eight. Only eight
opener histories reach decision nine.

The selected fixed trees cannot meet even 0.10 by training for longer
alone. The mixture floor is 0.147165 for arbitrary independent mixtures
of the eight raw strategies per seat. The smaller floors in the table
do not establish that any retraining can attain those floors. Both
bounds apply to specific families. Neither rules out a different sparse
representation. The public tree contains about 1.405 × 10^45 decision
histories, or 3.54 × 10^47 information sets with private hands. Merely
storing one bit per information set in an explicit full tree would
require over 4 × 10^46 bytes. The sparse method avoids that allocation
but leaves profitable deviations. No observed result certifies a full
equilibrium or licenses promotion to a hosted strategy.

On the six-bid house fixtures with quantity-two and quantity-three 斋,
the all-action trainer at 2,048 steps reached raw NashConv 0.003524
and 0.004556 on this machine. Independent exhaustive history traversal
checks the resulting compact policies. Those are restricted games.


## Reproduce

Use a new output directory. On Linux run the following from the repository
root. On Windows use the same arguments with PowerShell paths and
`$env:OPENBLAS_NUM_THREADS='1'`. The recorded native build used MinGW
GCC 14.2.0 with `-static -Wl,--stack,33554432` in addition to the flags
below. Set `DICE_CXX` to the compiler path if it is outside PATH.

```sh
D=experiments/liars_dice
T=$(mktemp -d)
export OPENBLAS_NUM_THREADS=1
g++ -std=c++17 -O3 -march=native -ffp-contract=off -Wall -Wextra "$D/sparse_solver.cpp" -o "$T/solver"
python "$D/solve_sparse.py" solve "$T/sample" --exe "$T/solver" --mode wide --steps 128 --budget 256 --growth 8
python "$D/solve_sparse.py" solve "$T/study" --exe "$T/solver" --benchmark
python "$D/solve_sparse.py" audit "$T/study"
python -m unittest discover -s "$D/tests" -p test_sparse.py -v
```

`--budget` counts stored defense histories per seat. `--growth` bounds
new ones per iteration. `--benchmark` runs the full fixed schedule in
[solve_sparse.py](solve_sparse.py). Use `--keep-raw` to also preserve the
selected unrounded little-endian native tables. Use `--max-nashconv 0.1`
with solve or audit to require a specific quality. Exit 3 indicates a
miss and preserves the results. A successful command without a threshold
means the computation completed. Exact equilibrium requires zero.

Each trial records input, source and native table hashes, checkpoint
scores, native CPU and wall seconds, process peak memory and independent
audit timings. The archived study ran native processes concurrently on
Windows and collected their logs and unrounded tables for serial
analysis. CPU costs add across jobs. Peaks are per process. Windows and
Linux report peak working set and peak resident bytes respectively.
Compiler and floating-point differences can change tie breaking, tree
growth and training. Audit the archived file to reproduce exactly the
reported fractions without retraining.
