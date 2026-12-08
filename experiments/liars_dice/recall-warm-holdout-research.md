# Warm-start transfer on held-out Liar’s Dice menus

The [initial warm-start study](recall-warm-start-research.md) met its
fixture criterion on two ten-bid menus. This replication tests whether
the same training schedule helps on two different twelve-bid menus.
Both preserve exact ordered-roll weights across all 252 hand types.

## Protocol

| Menu | 飞 bids, by quantity and faces | 斋 bids, by quantity and faces | Public histories | Opening actions |
| --- | --- | --- | ---: | ---: |
| Mixed opening | 3 on 1–6, 4 on 4, 5 on 6 | 2 on 1 and 4, 3 on 2 and 6 | 4,048 | 10 |
| Late raises | 3 on 1, 2, 3 and 5, 4 on 3 and 6, 5 on 1 and 5 | 3 on 1 and 5, 6 on 5 and 6 | 4,096 | 12 |

The house rules order actions and determine terminal contributions.
The restricted menus include 斋 openings. Mixed opening exercises a
quantity-reducing switch. Late raises include switches above the
selective-recall cutoff. The evaluator exhausts the retained public
histories and allows a best responder to use its own hand and the
complete sequence of bids.

Use seeds 490201 through 490203. Compare continued one-bid training,
cold selective switch recall, and warm selective switch recall. The
sampler, signed regrets, linear averaging, rotating CPU slices and
3/6/10-second checkpoints follow the initial study. The warm schedule
pays for its three-second prefix, freezing the coarse policy,
allocating the fine tables and projecting that policy. The exact
best-response evaluation runs outside the training clock.

At ten seconds require median warm/one NashConv at most 0.95, worst
ratio at most 1.10, five of six wins, a median ratio at most one in
each menu and median warm/cold switch at most one. Ratios within
1e-12 of one count as ties for the win requirement. Actual CPU at
every checkpoint must be within 5% of its target. The graph is capped
at 4,096 exact evaluation histories. The trainer retains its existing
block, wall-time and table limits.

## Reproduction

```sh
OPENBLAS_NUM_THREADS=1 python experiments/liars_dice/run_recall_warm_holdout.py
OPENBLAS_NUM_THREADS=1 python -m unittest discover -s experiments/liars_dice/tests -p test_recall_warm_holdout.py -v
```

PowerShell uses `$env:OPENBLAS_NUM_THREADS='1'`. Pass `--out-dir`
for a separate run. Machine throughput determines how many updates fit
each CPU budget. The [receipt](outputs/recall-warm-holdout.json) includes
source fingerprints and all 54 scores. The [archive](outputs/recall-warm-holdout-policies.npz)
retains all 18 final policies. Tests replay each final score and match
the independent dense history evaluator on one warm policy per menu.

## Recorded outcome

| Training CPU | Median warm / one-bid | Median warm / cold switch |
| ---: | ---: | ---: |
| 3 s | 1.000 | 0.977 |
| 6 s | 0.997 | 0.997 |
| 10 s | 0.983 | 0.980 |

At ten seconds warm switch lowers NashConv in three of six pairs
against continued one-bid and four of six against cold switch.
The worst ratios are 1.087 and 1.089 respectively. The median ratio
against one-bid is 1.007 in mixed opening and 0.958 in late raises.
The held-out gate fails on the overall median, the win count and
the mixed-opening median. At transfer all six projected scores
agree to float64 rounding with the source; the receipt’s literal
comparisons count two differences at that scale as wins.

| Menu | Seed | Warm / one-bid |
| --- | ---: | ---: |
| Mixed opening | 490201 | 0.8392 |
| Mixed opening | 490202 | 1.0073 |
| Mixed opening | 490203 | 1.0865 |
| Late raises | 490201 | 1.0752 |
| Late raises | 490202 | 0.9582 |
| Late raises | 490203 | 0.8960 |

All matched checkpoints reached their targets to the precision of the
Windows process clock. With Python 3.14.8, NumPy 2.5.4 and one BLAS thread,
the study took 172.50 wall seconds and 169.69 process CPU seconds. Peak
working set was 61.09 MiB, including exact fixture evaluation. The
charged training cost includes the coarse prefix in both schedules;
the measured process cost pays once for the shared prefix.

These six pairs show that the improvement observed in the ten-bid
fixtures did not consistently transfer. Continued one-bid remains the
control for further training studies. Full-rule search admission stays
closed; the held-out menus cannot measure full-rule exploitability.
