# Warm-starting selective recall from one-bid training

The [switch-recall study](switch-recall-research.md) reduced the table
cost of deeper public recall and missed its strategy-quality threshold
against one-bid recall. This study tests initializing each fine row from
the corresponding frozen one-bid policy within the same CPU budget.

## Protocol

- Use both ten-bid fixtures and fresh seeds 490191 and 490192. Compare
  continued one-bid training, cold switch-recall training and warm switch
  recall. Use the same eight-draw profile-stratified sampler, signed
  regrets and linear averaging throughout.
- At three training CPU seconds, freeze the one-bid source average.
  Project each row by acting seat and last bid, requiring the same ordered
  legal actions. Seed the target regret with the policy divided by eight,
  and seed the average with one unit of that policy per row. Every initial
  fine-row policy matches the source. Continue drawing from the same
  saved RNG state. The fine training clock starts with the source CPU
  and adds the cost of freezing, allocation and projection. Its linear
  block weight restarts at one. Early source work is reused for the
  benchmark and charged in full to both schedules.
- Rotate one-second CPU slices. Evaluate at 3, 6 and 10 seconds with
  exact full-history best responses within the fixture. Record actual
  CPU and the coarse and fine block counts. Termination caps come from
  the existing trainer.
- At 10 seconds require median warm/one NashConv at most 0.95, worst
  ratio at most 1.10, and three wins in four cases. Warm must also have
  median warm/cold NashConv at most 1. All checkpoints must stay within
  5% of their CPU targets. This gate applies to the two fixtures. The
  full-rule search gate remains closed.

```sh
OPENBLAS_NUM_THREADS=1 python experiments/liars_dice/run_recall_warm_start.py
OPENBLAS_NUM_THREADS=1 python -m unittest discover -s experiments/liars_dice/tests -p test_recall_warm_start.py -v
```

PowerShell uses `$env:OPENBLAS_NUM_THREADS='1'`. Pass `--out-dir` to
retain a separate run. The [receipt](outputs/recall-warm-start.json)
retains all 36 scores and the [archive](outputs/recall-warm-start-policies.npz)
retains 12 final policies. The tests compare the projected policy at
every fixture history and independently replay warm policies on both
fixtures against the dense best-response reference.

## Recorded outcome

At the three-second transfer, every projected score matches its source
within float64 rounding. The receipt's literal comparison counts one
rounding difference as a win. It represents a tie.

| Training CPU | Median warm / one | Median warm / cold switch |
| ---: | ---: | ---: |
| 3 s | 1.000 | 0.879 |
| 6 s | 0.956 | 0.878 |
| 10 s | 0.900 | 0.896 |

At ten seconds warm switch wins three of four against one-bid recall.
Its worst NashConv ratio is 1.017. It wins two of four against cold
switch recall, with a worst ratio of 1.138. The combined fixture gate
passes. In the q3/490192 case, warm NashConv is 0.043109, compared
with 0.042378 for one-bid and 0.037867 for cold switch recall.

CPU checkpoints match to the resolution of the process clock. The run
took 111.99 elapsed seconds and 109.61 actual CPU seconds, with a
47.90 MiB Windows peak working set. Reusing the timed coarse prefix
accounts for the difference between actual CPU and the sum of the
three schedules' charged CPU. The four paired outcomes apply to the
ten-bid fixtures. Full-game training and quality remain untested for
this variant.
