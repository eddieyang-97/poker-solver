# Recall of early same-face mode switches

Issue #49 tests keeping the previous bid after a change of 飞/斋 mode
when the face stays the same and the resulting quantity is at most four.
Other states keep just the last bid. The retained pair can distinguish
how an early bid came to use the new mode. Legality and terminal payoffs
still depend only on the last bid. The trainer uses all 252 physical hand
types.

## Protocol

- Compare one-bid, two-bid and switch recall on both ten-bid fixtures
  with seeds 490181 and 490182. All methods use signed regrets, linear
  averaging and eight profile-stratified draws per seat. Rotate one-CPU-
  second training slices and freeze at 3 and 10 training CPU seconds.
- Use complete fixture histories to evaluate both best responses. Retain
  all 24 checkpoints and the 12 final policy tables.
- At 10 seconds, require median switch/one NashConv at most 0.95, worst
  ratio at most 1.10, at least three wins in four cases, and median
  switch/two NashConv at most 1. All CPU targets must match within 5%.
  The projected full-rule regret and average tables must fit within
  128 MiB together. Preserve failures.
- For the 150-bid full-rule game, count public states and table entries.
  No full-rule training or best-response work is admitted by this
  inventory. Table storage excludes metadata, evaluation, working
  arrays and process overhead.

```sh
OPENBLAS_NUM_THREADS=1 python experiments/liars_dice/run_switch_recall.py
OPENBLAS_NUM_THREADS=1 python -m unittest discover -s experiments/liars_dice/tests -p test_switch_recall.py -v
```

PowerShell uses `$env:OPENBLAS_NUM_THREADS='1'`. Pass `--out-dir` for a
fresh run. The [receipt](outputs/switch-recall.json) records source
fingerprints, CPU stops and all scores. The [archive](outputs/switch-recall-policies.npz)
contains the 12 final policies. Tests enumerate every fixture history
to check the abstraction's legal successors, replay all final policies,
and independently evaluate a switch policy from each fixture.

## Recorded outcome

| Full-rule recall | Public states | Action edges | Two float64 tables |
| --- | ---: | ---: | ---: |
| One bid | 300 | 22,644 | 87.1 MiB |
| Same-face switch | 381 | 32,910 | 126.5 MiB |
| Two bids | 22,346 | 1,124,395 | 4.22 GiB |

Switch recall uses 2.9% of the two-bid table storage. At 10 training
CPU seconds it has median paired NashConv ratio 0.595 against full
two-bid recall and wins all four cases. Against one-bid recall its
median is 1.008, it wins two of four, and the worst case increases
NashConv by 23.1%. The predeclared quality criterion fails. CPU targets
match within 0.16%. The run took 124.05 wall seconds and 122.23 CPU
seconds, with a 52.68 MiB Windows peak working set for the small fixtures.

The full-rule inventory validates table sizing. The short-budget
fixture results give insufficient evidence to promote switch recall
over one-bid recall.
