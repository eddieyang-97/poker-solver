# Restarting a sparse full-game strategy

The [restart archive](outputs/restart/strategy.npz) has **NashConv 0.103960**
and exploitability 0.051980 against unrestricted best responses under the
[confirmed rules](RULES.md). The [integer audit](sparse_exact.py)
computes the exact fraction 6777644742313693/65194867348156800 for this gap. The original
[sparse pair](sparse-research.md) had 0.150564. Neither pair is an
equilibrium. All results here are offline. No hosted tool uses this pair.

## Using the archive

From the repository root with the project Python environment, run

```sh
D=experiments/liars_dice
P="$D/outputs/restart"
export OPENBLAS_NUM_THREADS=1
python "$D/solve_sparse.py" audit "$P" --max-nashconv 0.10
python "$D/solve_sparse.py" inspect "$P" --hand 1 1 2 4 5
python "$D/solve_sparse.py" inspect "$P" --hand 1 1 2 4 5 --bid 4 4 fly
```

The 0.10 check is an exploratory target. This archive returns exit code
3 for that check. Use zero for the equilibrium test. Omit the threshold
to require only successful verification. Repeat `--bid` in order to
inspect later decisions. Use only the acting player's private hand.

With **1,1,2,4,5**, the opener bids 4 fives 飞 48.24% of the time.
Facing 4 fours 飞 as responder, a challenge wins only 15.20% under
the model. The policy raises to 5 fours 飞 54.12%. If instead the
opener held this hand, bid 4 fours 飞 and heard 3 fours 斋, it
challenges 62.35% and switches back to 5 fours 飞 37.65%. The two
mode changes permit reducing by one and then require adding two.

With **2,3,4,5,6**, the opener bluffs 4 sixes 飞 62.35% of the
time despite needing three opposing matches. After opening 4 fours 飞
and hearing 5 fours 飞, a challenge wins 85.84% under the model.
The policy challenges 99.61%. These percentages answer different
questions, one about the hand distribution and one about the action.

These examples condition the other player's dice on their observed bids
under the stored strategy. The model can be wrong about a real opponent.
Withhold advice at `off_path` histories. A `fallback` entry challenges
by construction, even when nobody trained at that history.

## What a restart retains

The [Python driver](restart_sparse.py) checks the input archive's rules,
SHA-256 and exact response values. The [native adapter](restart_sparse.cpp)
restores the two defense trees independently. Each hand keeps its own
action probabilities at every stored history. In the first pass each
positive regret is the saved probability times a scale. This reconstructs
the policy without assuming past regret totals. Averaging starts afresh.
The first current-policy score must reproduce the input. The old
[reach, best-response and growth semantics](sparse-research.md#what-changed)
still apply, including maximization only after integrating hidden dice.

The Wide menu restricts the trained seat. It opens 3 斋 or 4 飞 on
faces 2–6. Later it includes challenge and, for those faces, the lowest
legal 飞 from four and 斋 from three up to eight. It adds 5 飞 when
4 飞 is available and always challenges bids above seven. Attacks can
use every legal bid. The defender challenges at any missing history.

* Fixed reoptimizes the original 2,048 histories per seat. Uniform
  adds up to 16 per step and initializes new decisions uniformly.
  Challenge uses the same budget and gives only challenge 0.1 regret
  on insertion. This preserves the implicit action on first use.
* Second starts from the unrounded Challenge outputs and doubles the
  cap again. These four runs initialize all existing decisions at scale 80.
* Decay and Taper also start from Challenge. After each prior decision
  of the same player, multiply the scale by 0.15 with a minimum of 0.1.
  This lets later decisions respond faster to small counterfactual
  payoffs. Decay starts both seats at 80. Taper starts the opener at
  1,600 and the responder at 80. The larger opener scale tests whether
  slowing changes at the root helps. These are adaptive experiments
  chosen after seeing earlier traces. Compute differs across rows.

## Measurements

| Trial | Steps | Cap per seat | Growth | Raw NashConv | CPU s | Peak MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| fixed | 512 | 2,048 | 16 | 0.134646 | 178.1 | 249 |
| uniform | 512 | 4,096 | 16 | 0.120352 | 369.5 | 491 |
| challenge | 512 | 4,096 | 16 | 0.116752 | 333.9 | 490 |
| second | 512 | 8,192 | 32 | 0.109766 | 817.0 | 971 |
| decay | 256 | 6,144 | 16 | 0.111670 | 243.5 | 730 |
| taper | 512 | 8,192 | 32 | 0.103304 | 758.7 | 971 |

Scores are float64 before storage. CPU is summed across native seat
processes. Peak is the larger native process working set. Python
collection peaked at 1849 MiB. Checkpoints include the first policy
and compare current and reach-weighted average strategies. The
[report](outputs/restart/report.json) retains each trace, including
regressions, depth counts of the best checkpoints, game and policy
hashes, and forward replays. A final history count can exceed the count
in an earlier selected checkpoint.

The short Decay run failed to improve the opener. Its average at
step 256 allowed +0.049072 to the responder, worse than the seed's
+0.040108. The first checkpoint survived. Taper won for both seats at step 512. The opener used
its current policy and the responder used its average. Quantization
increased NashConv by 0.000656. The stored pair gives the opener
+0.025436 in self-play. The two unrestricted responses put the
opener's game value in approximately [−0.036459, +0.067501].
Keeping only the first responder decision and challenging thereafter
gives 0.435688 NashConv. Keeping the fourth decision too gives
0.171864.

Select each seat by its own lowest raw vulnerability. Pack cumulative
probabilities in units of 1/255, then reload, price every legal attack
again and sum the two exact best responses. Keep the original archive
on an exact tie or loss. The integer guarantee covers the saved pair.
It does not certify training arithmetic or a global optimum.

One fixed attack per seat guarantees at least **0.103236** combined
against any independent pre-deal mixtures of the seed and six raw
candidates per seat. Each attack was chosen against a 95% mixture
weight on the best candidate with the remaining 5% split equally
across the other six. The [mixture test](sparse_mix.py) replays it
against every component. This float64 floor rules out simply mixing
those candidates to reach 0.10 at the measured precision. It does
not cover retraining or mixtures chosen after seeing one's hand.
The frozen-tree lower bounds in these short runs are loose, including
negative values. They give no comparable barrier to further training.

## What the training menu hides

The [menu audit](attack_menus.py) changes only which attacks are priced.
The target keeps the same actions and probabilities on every reachable
history. Remove target rows reached through forbidden attacks. Solve
each restricted response with integers, then independently compute a
floating-point best response and replay it under full legality.

| Pair | Wide | Wide opening | Exclude 3 飞 opening | Full | Wide response | Full response |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original | 0.083686 | 0.084813 | 0.084978 | 0.099098 | 0.049288 | 0.051466 |
| Restart | 0.063061 | 0.063752 | 0.063900 | 0.067501 | 0.034973 | 0.036459 |

The first four columns of payoffs are for an attacking opener. Allow
Wide throughout, then require Wide only on opening, then permit every
opening except 3 飞, then permit all 144. In the last two columns the
responder attacks. Compare [original](outputs/restart/original-menus.json)
and [restart](outputs/restart/menus.json) receipts.

Limiting both attacks to Wide would report **0.098034** instead of
0.103960, reversing the decision at 0.10. Adding 3 飞 openings alone
to the otherwise unrestricted attack accounts for 0.003600 of the
difference, down from 0.014120 for the original. The bulk of the gap
remains even within Wide. These are deviations against the fixed
policies, so the differences do not predict gains from adding those bids
to the training menu.

## Reproduce

Use a fresh directory. From the repository root on Linux run

```sh
D=experiments/liars_dice
T=$(mktemp -d)
export OPENBLAS_NUM_THREADS=1
g++ -std=c++17 -O3 -march=native -ffp-contract=off -Wall -Wextra "$D/restart_sparse.cpp" -o "$T/restart"
python "$D/restart_sparse.py" "$T/result" --exe "$T/restart" --benchmark
python "$D/solve_sparse.py" audit "$T/result"
python "$D/attack_menus.py" "$D/outputs/sparse" "$T/original-menus.json"
python "$D/attack_menus.py" "$T/result" "$T/menus.json"
python -m unittest discover -s "$D/tests" -p test_restart.py -v
```

For a single continuation omit `--benchmark` and use `--seed "$P"`
with a verified Wide archive. Specify `--steps`, `--add` (additional
history capacity over the larger starting seat), `--growth`, `--strength`
and optionally `--taper`. A seed with actions outside Wide is rejected.
Use `--max-nashconv` to enforce a threshold on the saved result.

The measured Windows builds used MinGW GCC 14.2.0 and the flags
above plus `-static -Wl,--stack,33554432`. GCC warns about the end
of the unused renamed entry point in the included #81 implementation.
Only the adapter's main is called. Some training ran concurrently.
Interrupted jobs were restarted from the preceding complete pair.
Only completed traces and raw tables entered the analysis.

The report fingerprints the integrated reproduction sources. The first
four trials used [the original driver and native adapter](https://github.com/eddieyang-97/poker-solver/tree/148090ca1257a9dd035fecfaf012a51f937ecde1/experiments/liars_dice).
The two additional trials used the same driver for each seat with one
native substitution. In the defense loader, replace `load(child);`
with `Restart{input, max(.1, strength*.15), budget}.load(child);`.
The two LF-normalized C++ SHA-256 values were
`b9cb09dbfeaebdab8b0e8c289687541362d5bf8ba4c3cf1ba15bf22ebebffa54`
and `45ad9d0339c45302abb3769f4863e477d1399bf702be816a945f66c0d0e7ce22`.
The integrated switch reproduced the current and average scores,
best scores and history counts through step four on all 12 seat runs.
These prefix checks do not guarantee bitwise training parity on another
machine. Use the saved archive to reproduce the exact fractions.

Additional exploratory menu probes did not establish an advantage.
With 1,024 steps, a 2,048 cap and growth 16, allowing the opener only
3 飞 on faces 2–6, only 3 sixes 飞, or those five openings alongside
Wide gave raw opposing payoffs of 0.172895, 0.153335 and 0.074208.
For responses after quantities up to three, adding legal 2 斋 and
3 飞 on faces 2–6, adding just 2 斋, or leaving Wide alone gave
0.134803, 0.129261 and 0.123716. These exploratory scores lack the
independent archive checks of the main table.
