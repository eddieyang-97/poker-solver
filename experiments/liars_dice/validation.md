# Validation receipt — 31 October 2026

Historical experiment provenance: standalone Issue #40 research was measured on a working tree based on archive head `f245b59ad9d34b4bb41075c0e2116e5b5a076f33`; main inspected for those runs was `f59e8d7c5009845acc4f9a2c82364e104b80395d`. Working source hashes for the measured runs are in `outputs/research.json` and `outputs/abstraction.json`; the summary binds its raw input by SHA256. New files added after a run's startup are not retroactively included in its source manifest. Windows, Python 3.14.8, existing project virtual environment, portable GCC 14.2.0. The measurements below are local observations, not GitHub CI or hosted acceptance.

Output text was normalized to LF after execution, then the summary regenerated so its input digest also matches the committed file. Source digests identify the actual tested working-file bytes (existing archive files had CRLF, newly created Python files had LF). A checkout's automatic line-ending conversion can change those digests without changing code; account for that when comparing across platforms.

## Executed numerical commands

All ran from the repository root; `.venv/Scripts/python.exe` is abbreviated as `python` below. Compiler directory was added to PATH in PowerShell. No compiler/source download or executable is versioned.

```text
python experiments/liars_dice/liars_dice_analysis.py
g++ -O3 -std=c++17 -Wall -Wextra -pedantic experiments/liars_dice/audit_baseline.cpp -o .artifacts/liars_dice/audit_baseline.exe
.artifacts/liars_dice/audit_baseline.exe 200000 .artifacts/liars_dice/baseline-policy.bin
python experiments/liars_dice/run_research.py --iterations 10000 --games 2000 --policy-bin .artifacts/liars_dice/baseline-policy.bin
python experiments/liars_dice/summarize.py
python experiments/liars_dice/run_abstraction.py --iterations 50000 --games 2000
```

Both experiment drivers default to seeds `761245 42`; the full driver uses the second seed on the default rules only. Commands/results, resource measurements, rule profiles, iteration counts and independent toy evaluation are retained in the JSON outputs and discussed in [research.md](research.md). The archived C++ compile completed without warnings after adding its explicit return. The full-rule sampler completed its requested finite budget; the adjacent-action runs stopped at the explicit information-set cap. Neither passed useful equilibrium quality. Exit zero from the driver means a receipt was written, not that equilibrium acceptance passed.

## Executed checks

| Command | Observed result |
| --- | --- |
| `python -m unittest discover -s experiments/liars_dice/tests -v` | 15 tests passed, including exhaustive scoring/legality, analytical and enumerated BR checks, exact-vs-sampled convergence, regret/average importance expectation including zero target-policy support, posterior conditioning, budget stops and action-subset expansion. |
| `python -m ruff check experiments/liars_dice --exclude liars_dice_analysis.py` | Passed; unchanged archive retains an unused `comb` import. |
| `python -m ruff check poker_spot tests scripts` | Passed. |
| `python -m compileall -q poker_spot scripts` | Passed. |
| `OPENBLAS_NUM_THREADS=1 python -m unittest discover -s tests -v` | 200 tests, OK, three skipped; 95.716 seconds in the unsandboxed retry. |
| `OPENBLAS_NUM_THREADS=1 python scripts/benchmark.py --sensitivity` | Exit zero, unchanged river correctness and sensitivity corpus passed. |

The first sandboxed repository test attempt stalled after the history tests at the HTTP boundary and was stopped. Only its identified runner processes were terminated. The complete unsandboxed retry passed. This is an environment-specific observation; no HTTP or NLHE changes were made to obtain the pass. Detailed local test and river logs remain under ignored `.artifacts/liars_dice/`.

The baseline archive is merged through PR #41 (`27dfec1da6ea5b96921e4352537cd0097f215c0d`); follow-on PR #42 was owner-merged as `a6a9e7edf2bbc65491c10644ef9bf29c00a481f4` on 1 November 2026, with required PR-head [CI #41208869357](https://github.com/eddieyang-97/poker-solver/actions/runs/41208869357) successful. The owner confirmed the previously open house rules on 31 October 2026. Issue #40 is closed as an accepted experimental milestone. A useful full-game equilibrium approximation and an unrestricted exploitability upper bound remain outstanding under follow-on #43. No deployment has been performed.

The standalone suite now runs unconditionally in the existing required `river` CI job, with a two-minute timeout and one OpenBLAS thread. It therefore participates in the fail-closed required `test` aggregate. The four numerical jobs, their original checks and eleven artifact groups are preserved. `tests/test_ci_gate.py` checks this workflow contract. Required CI results still need verification against the exact PR head; the historical local results above do not establish a new head's CI success.

## Confirmed-rule continuation

The next experiment uses the owner-confirmed source context `3218e1d6a998509e8b42f548d0dabe1344b074d3` plus the LF-normalized working-source manifests in the new receipts. It preserves the original numerical corpora above. Executed with `OPENBLAS_NUM_THREADS=1` and the same project virtual environment:

```text
python experiments/liars_dice/run_guided.py --seeds 761245 42 --checkpoints 1000 10000 --games 2000 --adaptive-games 1000 --max-infos 200000
python experiments/liars_dice/prior_control.py
python experiments/liars_dice/run_family.py --games 5000 --adaptive-games 2000
python -m unittest discover -s experiments/liars_dice/tests -v
python -m unittest discover -s tests -p test_ci_gate.py -v
python -m ruff check experiments/liars_dice --exclude liars_dice_analysis.py
python -m ruff check poker_spot tests scripts
python -m compileall -q poker_spot scripts experiments/liars_dice
```

- **25 research tests passed**, including all original fifteen and independent control-variate expectations, exact frozen estimator moments, posterior likelihood checks, matrix games, exact chance enumeration and realization-equivalent root mixtures.
- **Four isolated CI gate/contract tests passed**, plus both lint commands, compileall and whitespace checks. An additional exhaustive check verified the prior guide against its declared baseline on all 42,588 hand/last-bid states.
- **All eight sampler ablations completed 10,000 iterations.** Best tested guided/baseline variants still have 95% full-game NashConv lower bounds 1.1538 / 1.2178. Detailed compute, memory, convergence and failure interpretation: [guided research](guided-research.md), `outputs/guided.json`.
- **Exact untrained control:** all 63,504 private deals enumerated, scalar EV −0.1744933564. Its numerical source receipt is `outputs/prior-control.json`.
- **Exact finite-family payoffs:** 225 policy pairings × 63,504 private deals. Restricted gap 2.3923e−9; outside response tests still give a 95% full-game lower bound 1.2079. See [family research](family-research.md), `outputs/family.json`. This is a rejected full-game approximation despite the tiny restricted gap.
- All listed new source hashes were independently checked after execution; the new JSON uses LF. The sampler's snapshot predates the separate finite-family/control test files, so those later files are covered by their own numerical receipts and latest-head test run instead of retroactively altering that snapshot.

No NLHE implementation or contract changed, and numerical results have not been promoted as hosted or full-game equilibrium acceptance. The existing complete required CI DAG will run on the pushed head; a previously green head is not a claim of success for these additions. Full-suite and NLHE numerical checks are supplied by that unchanged CI workflow rather than duplicating the already-passing earlier local suite.

## History-conditioned policy populations (#43)

Follow-on source context: merged `a6a9e7e`, initial unpruned implementation `47895c5`, then working source manifests retained in the numerical receipts. The experiment remains entirely under this standalone directory.

Executed with the project virtual environment and one OpenBLAS thread:

```text
python experiments/liars_dice/run_policy_space.py --rounds 2 --iterations 100000 --tremble 0.02 --mixture-cutoff 0.000001 --max-seconds 600
python experiments/liars_dice/run_policy_space.py --rounds 2 --iterations 100000 --tremble 0.10 --mixture-cutoff 0.000001 --max-seconds 600 --output experiments/liars_dice/outputs/policy-space-tremble10.json
python -m unittest discover -s experiments/liars_dice/tests -v
python -m unittest discover -s tests -p test_ci_gate.py -v
python -m ruff check poker_spot tests scripts experiments/liars_dice --exclude liars_dice_analysis.py
python -m compileall -q poker_spot scripts experiments/liars_dice
```

- **29 standalone tests passed** (four new), plus all four isolated CI-contract tests, Ruff, compileall and whitespace checks. Tests independently verify posterior histograms, off-model completion, exact policy-pair enumeration, history-dependent root-mixture realization, explicit support projection and inactive-component behavior.
- The primary run completed: populations 15/19/23 have exact candidate-response NashConv lower bounds **1.364617 / 1.092897 / 0.825342**. The final deployed restricted gap is **2.3921e−6**. These lower bounds have no chance-sampling uncertainty and no unrestricted upper-bound interpretation.
- Primary cost: **595.33 wall / 589.39 CPU seconds**, 713 policy pairs, 63,504 private deals per pair. Maximum observed pair: 16,656 public nodes and 21 bids. Maximum discarded root probability mass: 3.495e−7. No peak-memory measurement or controlled wall-time speedup is claimed.
- The tremble-0.10 sensitivity run also completed both expansions: response lower bounds **1.363773 / 1.093170 / 0.826045**, final deployed restricted gap **2.6484e−6**, **603.13 wall / 597.08 CPU seconds**. The between-pair guard permits the last pair to complete after 600 seconds; no hard-deadline pass is claimed.
- Every current source digest in both completed receipts, each serialized mixture value/restricted gap and all response lower bounds were independently recomputed and matched.
- The interrupted unpruned pilot is retained separately, including its completed first round and observed 216.28 process CPU seconds. Its executable-source manifests match `47895c5`; its test-file digest predates the additional full-rule test, as explicitly recorded.
- An isolated CLI node-budget probe (`--rounds 1 --iterations 10 --max-nodes 1`, ignored artifact output) exited nonzero and durably recorded `incomplete`, zero completed rounds and zero completed policy pairs. No false convergence was reported.

See [policy-space research](policy-space-research.md) and the versioned JSON receipts for response definitions, exact numerators, projection mass, ancestry and limitations. Required latest-head CI remains a separate verification step. No NLHE implementation, hosted interface or deployment changed.

## Full-rule nested-policy regression

PR #44's review identified that independent history-conditioned payoff traversal was previously tested only on the one-face game. The added `test_recorded_nested_full_rule_pair_against_scalar_roll_oracle` rebuilds the first two recorded Bayesian generations, independently enumerates chance multiplicities from 7,776 ordered rolls, and traverses all 63,504 private deals for component pair **(19, 15)**. Scalar scoring reads the raw dice; no grouped traversal, production contribution table or terminal utility helper supplies the expected result. Both challengers and both mode-switch directions are required. Its numerator **−147,016** over **60,466,176** agrees exactly with the existing receipt and a fresh grouped evaluation.

The focused policy-space suite passed all **five tests** locally; the full standalone suite passed **30 tests**, with repository/research Ruff, compileall and whitespace checks also passing. The original numerical receipts remain unchanged and retain their source/test context at `d4027db`; this additional regression postdates those runs. Numerical executable sources are unchanged. This verifies one complete full-rule nested-policy payoff rather than claiming an independent audit of all 488 added pairings.

## Bounded continuation-response milestone (#45)

See [methods and reproduction](bounded-response-research.md). Five new focused tests passed. Both completed bounded-search receipts verify extracted policies by exact full-rule component-pair replay, plus 54 independent small-game BR/realization cases per receipt. Original numerical corpora are preserved. The unanchored allocation failure is pinned by source hashes to `0423c99`; final receipts record the incumbent-refinement implementation separately. Full-game bounds use float64, not formal outward-rounded intervals, and do not establish GTO or hosted suitability.

## State/precomputation and query study (#46)

See [analysis research](analysis-research.md) for commands, environment, process-memory method and measured limitations. Four new focused tests cover raw-roll scoring/priors, snapshot identity, strict query validation, cache isolation, both-seat stream/reference equivalence and history dependence. The numerical study compares exact stream plus two lossy controls across 15/19/23 policies, records independent toy BR values, 18 held-out payoff checks and five fresh-process query benchmarks. The separate replay comparison verifies posterior equality and records cache misses. Windows working-set receipts are not Linux address-space or hosted acceptance.

## Fixed-strategy graph reference (#49)

[Methods, matched rules and commands](fixed-strategy-research.md) define the
cumulative-regret graph variant and its distinction from published FSICFR.
`run_fixed_strategy.py` executes pinned OpenSpiel 2.0.2 C++ training, exhaustive
game parity and independent EV/best-response comparisons for 1v1 dice games.
`outputs/fixed-strategy.json` records source/wheel/binary hashes, all training
inputs, checkpoints, external comparisons, local costs and process peak memory.
Five focused tests cover every frozen-pass increment against scalar tree walks,
zero-probability branches, repeated updates, tiny-game convergence, independent
recall-state enumeration, budgets and recorded external-policy replay. No new
house-rule policy or unrestricted quality certificate is produced. CI replay
does not imply fresh execution of OpenSpiel.

## Chance-sampled one-bid house-rule trainer (#49)

[Training definition and evidence](recall-training-research.md) specifies signed
cumulative updates, weighted chance sampling, simultaneous frozen public passes
and average-policy deployment. Focused tests compare expected sampled increments
under nonuniform chance with the exact tiny trainer, verify deterministic seeds,
own-hand row isolation, full-rule snapshot identity/legality and exact tiny-game
full-history BR/payoff realization. The numerical driver retains every checkpoint
and seed, uncertainty for sampled full-rule replay, peak process memory and
source/policy hashes. This is new approximate training, not an equilibrium
certificate or a hosted model change.

All **49 standalone tests passed locally** (19.65 seconds), along with
repository/research Ruff, compileall and whitespace checks. The complete three-seed
run finished in 299.67 wall / 297.52 CPU seconds; final NashConv lower bounds are
1.652970, 1.655147 and 1.658396. All final policies are retained losslessly.
A deliberately tiny time-budget probe recorded `incomplete` with a timeout
reason and no completed training runs. The three original policy snapshots and
their recorded source fingerprints are checked by ordinary CI tests.

## Matched restricted-game recall ablations (#49)

[Methods and scope](recall-ablation-research.md) define two six-bid house-rule
fixtures, common 56-profile private types, exact/sampled updates, recall 1/2/full
and full-history evaluation. New tests independently enumerate raw-roll profile
weights and legality, verify an expanded 252-type evaluation, compare layout
adapter updates with scalar traversal/nonuniform chance expectations, and replay
all final policy exports. The compression and restricted-action limitations are
kept separate from any full-game strategy-quality claim.

All **53 standalone tests passed locally** (28.22 seconds), with Ruff, compileall
and whitespace checks passing. All 24 runs completed 1,000/5,000/20,000 iterations
within the experiment guard. The run took 1,154.71 wall / 1,148.53 CPU seconds and
50.65 MiB process peak. All 24 final policies and all checkpoints are retained;
ordinary tests replay every final full-history table and verify source/file hashes.

## Conditional opponent-hand integration (#49)

[Estimator and experiment contract](conditional-chance-research.md) defines the
seat-specific conditional expectation, simultaneous frozen updates, nonuniform
chance checks and explicit information constraints. Tests compare conditional
updates with direct opponent averages and exact expected updates, verify trace
variance reduction, seed determinism and vector/scalar full-rule terminals, and
replay all new final policies/source hashes. The driver measures fixed-policy
variance, fixture learning and fresh paired/conditional full-game controls at
15/60 training CPU seconds per seed. Equal-CPU results do not prove unrestricted
strategy strength; all statistical and representation limits remain explicit.

Observed locally on Windows with one OpenBLAS thread: all **56 standalone tests**
pass (21.13 seconds), as do Ruff, compile and whitespace checks. The main study
completed in 777.09 wall / 768.80 CPU seconds with 308.42 MiB process peak. All nine
fixture tables and six full-game snapshots remain reproducible evidence; the
current direct implementation shows no observed equal-CPU benefit and is not
accepted for policy promotion.

## Crossed private-hand minibatches (#49)

[Operator, experiment and reproduction contract](crossed-batches-research.md)
defines diagonal and crossed frozen blocks, including true-prior sampling,
duplicate multiplicities and normalization of both regret and average updates.
Tests compare singleton/full-rule passes with scalar updates, enumerate diagonal
permutations, and independently check nonuniform-chance exact expectations and
trace variance at recall 1/2/full. Equal-CPU fixture controls and an explicit
admission heuristic precede any full-rule quality probe. Recorded policies are
replayed through full-history evaluation and checked against source/file hashes.

Observed locally on Windows with one OpenBLAS thread: all **62 standalone tests**
pass in 52.51 seconds; Ruff, compile and whitespace checks pass. All 72 fixture
runs/144 checkpoints and nine admitted full-rule runs completed. The whole main
study used 1,200.36 wall / 1,188.77 CPU seconds and 314.17 MiB process peak. Retain
all 81 final policies. Crossed blocks improve the measured fixture corpus and
all matched held-out full-rule payoff means, while overlapping full-game bounds
still demonstrate substantial vulnerability. No policy promotion follows.

## Axis reduction of sample-pair positions (#49)

[Operator, measured gates and reproduction](axis-batches-research.md) covers
reference parity in both seats/modes, duplicate samples, exact nonuniform-chance
means, and fixed-count sensitivity to summation order. The historical pass stays
unchanged. Balanced frozen full-rule timings and equal-CPU fixture controls
precede any admitted full-rule adaptive pilot. Source/file hashes and every final
fixture table/snapshot remain replayable; cost improvements do not establish
equilibrium quality or authorize model promotion.

Observed locally on Windows with one OpenBLAS thread: all **68 standalone tests**
pass in 63.31 seconds; Ruff, compile and whitespace checks pass. All six paired
fixed-count controls, 36 equal-CPU fixture runs and six admitted full-rule pilots
completed. The main run used 761.00 wall / 754.125 CPU seconds and 314.69 MiB
process peak. Retain all 54 final policies. The measured full-rule throughput
gain and held-out payoff means do not establish an unrestricted strength ranking;
the response intervals still overlap and demonstrate substantial vulnerability.

## Full-history response refinement on retained targets (#49)

[Study, calibration and replay contract](response-refinement-research.md) keeps
all six #58 final policies fixed. Tests cover exact target-cache parity, both
search algorithms against independent tiny-game BRs, pure response realization,
raw scoring, resource abstention, persisted-plan validation and same-target
envelope provenance. Historical sources/targets are unchanged; full-history
search never collapses opposing beliefs or observes hidden dice. Exhaustive
replay is weighted float64 enumeration, with explicit budget failures and no
partial value substituted. Sampled replay retains individual uncertainty.

The calibration and predeclared main commands in the guide both completed.
All 48 main saved plans completed independent exhaustive replay, with maximum
lower-value error 9.99e-16; both calibration plans also matched. All 48 sampled
checks fall within their individual Hoeffding intervals. NashConv lower
endpoints rise 0.007800–0.008504, while intervals remain wide. Legal order gives
tighter endpoints than incumbent-priority on all six targets; the priority
heuristic contributes no envelope endpoint. This is no strategy promotion.

The main study used 713.24 wall / 708.625 CPU seconds and 185.41 MiB Windows
process peak. All 75 standalone tests pass locally in 65.14 seconds, including
source/target/50-plan fingerprints, all persisted plan loads and a fresh full-rule
exact replay. Ruff (`poker_spot tests scripts experiments/liars_dice`, excluding
the unchanged archive), compile and whitespace checks pass. Required latest-head
CI remains a separate PR gate; no hosted/client/deployment checks ran.

## Gap allocation on exact fixtures (#49)

[Study and reproduction](gap-response-research.md) compare legal-order
depth-first search, incremental reach priority, and incremental gap priority
on six fixed, exactly evaluable targets from both seats. The independent
public-tree evaluator checks 216 realized lower plans and all 36 exhaustive
closures. A history cap test checks that incomplete expansions preserve the
last valid interval and that a failed initialization returns no interval.
Gap priority reduces partial widths in 12/12 cases, but cap-16 CPU exceeds the
threshold against legacy. The separate width-0.02 comparison reaches that
precision at 0.750 times legacy's aggregate CPU on these fixtures. The
full-rule extension remains gated.

## Prepared response kernels (#49)

[Study and reproduction](response-kernels-research.md) compare prepared
terminal and opponent-branch calculations on the same six frozen targets.
All 432 endpoint and lower-plan checks preserve the original trajectories.
The prepared terminal kernel agrees with direct payoff matrices under
sparse, zero and tiny opposing reach. Branch ordering retains exact ties
and positive support. Combined gap uses 0.653 times original gap CPU at
cap 16 and 1.262 times original depth-first CPU. The original 1.25 cost
gate keeps the full-rule extension deferred.

## Revealed-hand frontier bounds (#49)

[Study and reproduction](revealed-frontier-research.md) compare the
prepared gap search with a revealed-hand upper bound on the same six
frozen fixtures. A separate scalar recursion verifies the per-deal
values and tests both full-history and cached one-bid target paths.
All 168 lower values replay independently, and the 24 exhaustive
intervals close to the exact best response. Median summed upper slack
falls to 0.376 times the control. At width 0.02, CPU including setup is
4.821 times the control and the full-rule pilot remains deferred.

## Demand-built frontier bounds (#49)

[Study and reproduction](frontier-cost-research.md) compare lazy exact,
direct one-reply and factored one-reply bounds with the prepared and dense
controls. Scalar checks verify the cutoff for full-history and cached
one-bid models. All 420 independent lower replays and 60 exhaustive
closures match. Factored reply preserves the measured dense tightness and
uses 0.276 times its CPU to reach width 0.02. Its cold CPU ratio against
prepared is 1.265, above the 1.25 full-rule pilot gate.

## Bounded full-rule frontier feasibility (#49)

[Study and reproduction](full-frontier-feasibility.md) measure two
fixed query corpora for the archived axis/reference 252-hand targets.
Both methods complete 22,148 queries. Independent direct action maxima
agree within 5.56e-16 across 177,184 checked values. All cap probes stop
after successful narrower queries, and a focused test compares retained
NumPy array bytes with the cache estimate after a cap failure.
The largest factored matrix estimate is 18.52 MiB, and its isolated
process peaks at 220.92 MiB. The full-rule search pilot remains gated.

## Stratified training quality (#49)

[Study and reproduction](stratified-chance-research.md) retain 108
checkpoint policies from 18 paired comparisons. Independent full-history
evaluation reads each saved table and checks both-seat best responses,
EV and NashConv. An exhaustive small integer chance law checks crossed
pair multiplicities. At 2,048 blocks the median stratified/IID NashConv
ratio is 0.734 with two-bid recall and 0.762 with full recall.

## Held-out stratified training at matched CPU (#49)

[Study and reproduction](stratified-holdout-research.md) retain 216
checkpoint policies across three fixtures, three recall depths and two
fresh seeds. Both-seat full-history responses are evaluated independently
of training. The receipt also keeps 144 frozen diagnostic groups and nine
source regret tables. Tests check lossless fixture compression, integer
chance weights under remapping, replay of all policies and frozen-update
moments. At 5 seconds the original order improves all 12 richer-recall
pairs, with median NashConv ratios 0.771 and 0.739. The shuffled order
misses the held-out criterion at both depths, so the across-orderings
criterion fails. The full-rule search gate remains closed.

## Ten-bid, 252-hand recall study (#49)

[Study and reproduction](recall-bridge-research.md) record matched-CPU
curves at four recall depths and retain all 48 final policies. The
exact grouped-count terminal evaluator checks both full-history
responses, with direct deal arithmetic and an independent dense
traversal as controls. A count replay checks a saved timed checkpoint
independently of timing. The final profile/IID median ratios are
0.905 / 0.927 / 0.928 / 0.968 at recall 1/2/3/full. One-bid recall
has the lowest final absolute NashConv in all 12 comparisons.
Across-depth transfer misses its full-recall quality threshold and
one-second CPU tolerance. The full-rule search gate remains closed.

## Regret and averaging at matched CPU (#49)

[Study and reproduction](regret-updates-research.md) record 72 scores and
retain 24 final policies from the ten-bid fixtures. Focused tests cover
signed-control parity, linear averaging, duplicate-safe regret clipping,
final policy replay, an independent dense comparison and timed-checkpoint
count replay. Signed-linear's final median ratio is 0.622 at two-bid
recall and 0.971 at one-bid recall, so it misses the combined criterion.
The clipped variant loses all eight final comparisons. The full-rule
response-search gate remains closed.

## Early same-face switch recall (#49)

[Study and reproduction](switch-recall-research.md) retain 24 scores
and 12 final policies. Exhaustive fixture-history projection and dense
best-response replay check the abstraction. The full-rule table inventory
is 126.5 MiB. At the final CPU budget the median NashConv ratio is 0.595
against two-bid recall and 1.008 against one-bid recall. The declared
quality criterion fails.

## Selective frontier queries (#49)

[Combined study](selective-frontier-research.md) retains six methods,
three query budgets, all 504 independent lower-plan checks and 72 exact
closure checks. Fresh tests cover zero-query parity, memory-failure
fallback, cumulative query caps and replayed selective curves. Selective
querying reduces calls but all variants fail the combined quality/cost
gate. The full-rule pilot remains deferred.

## Precision and query-effect diagnostics (#49)

[Combined study](precision-work-research.md) retains 1,162 integer-cap
points, 192 independently verified lower values and 48 exact closures.
Read-only event instrumentation matches fresh uninstrumented endpoints
and actions. Paired cold timing covers three precision targets and
six interleaved blocks. Prepared search has the lowest median CPU
throughout. Query-only work preserves feasible lower values, and the
historical full-rule admission remains a no-go.
