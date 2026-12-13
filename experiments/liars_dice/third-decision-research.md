# How much can the first two decisions fix?

The [previous best evaluated pair](reply-menu-research.md) had full-game
NashConv in [0.590569, 0.632734]. Giving the opener a history-dependent
second move brings this down to **[0.466638, 0.509080]**. This proves an
improvement of at least 0.08148 in round utility units. Even so, the new
pair admits exploitability of at least 0.23331 (half NashConv). These are
offline float64 calculations, without sampling or outward rounding.

## A lower bound for an entire family

Allow **any** opening for every private hand and **any** legal first reply
for every opening and hand. From the third public decision onwards, both
seats follow the exact one-bid 490221 policy from the [paired-prefix
study](paired-prefix-research.md). For every pair in this family,
NashConv is at least **0.263026**. This rules out reaching 0.10 just by
tuning these first two decisions. It places no such limit on other
continuation policies or on the game itself.

The [calculation](suffix_floor.py) uses two separate attacks. In each
iteration the attacker plays one feasible plan against the current
defender. For each defender information set and action we accumulate the
payoff to the attacker under those plans, weighted by iteration number.
Taking the **minimum after averaging** at each defender information set
prices one fixed mixture of plans against even the best defense. Both
defenders act just once before their continuation is fixed. The
defender's hand probability multiplies each minimum. Any mixed defense
gives at least this much to the attacker. Thus no convergence assumption
is needed. The two attack payoffs add because the profile payoffs cancel.

* The opener chooses among 3 飞 on faces 2–6 and may challenge any raise
  or raise again through quantity six, then follows the base policy.
  Every legal first reply is priced, even against a hand that would
  currently never make that opening. The five-opening attack guarantees
  +0.084226 against arbitrary first replies with this later defense.
* The responder can challenge or raise after every one of the 144
  openings. For raises through quantity five, plan one more decision
  after each possible counterbid, then follow the base. To design that
  move, weight the fair prior by the base policy's probability of the
  counterbid and ignore the opening. Select one move per responder hand
  across all hidden deals. The actual payoff calculation retains the
  opening and the real reach of each deal. Higher first raises use the
  base continuation directly. The guarantee is +0.178800.

The [256-step traces](outputs/third-decision/floor.json) retain weak
early guarantees too. Their upper columns apply only to the respective
restricted attacks. Neither their sum nor a change in a lower bound
alone establishes the strength of a complete policy.

## Joint training and unrestricted evaluation

Train opening and counterbid distributions with positive regret matching
for 256 steps. The counterbid regret excludes the opener's own prior
action probability. The linear average includes it, so hands that
rarely take an opening at one step get little weight for its counterbid.
Compare each current iterate and the averages at powers of two. Negative
selected indices denote averages. Use the same [Mixed 512 first
replies](outputs/reply-menus/menus.json) for both trials. At the third
decision condition on both public bids and the opener's hand. Keep
challenge and the first seven legal raises in the previous mixed ranking.
Challenge above the stated training limit. Unused openings revert to
the base at the third decision. All later decisions use 490221.

* [Low](outputs/third-decision/low/third.json) opens 3 飞 on faces 2, 4
  or 6 and trains counterbids against raises through quantity five. The
  attacking responder has all legal choices at both decisions.
* [High](outputs/third-decision/high/third.json) opens 5 飞 or 3 斋 on
  faces 2–6 and trains counterbids against raises through quantity six.
  To reduce cost the attacker's **second** decision in training includes
  challenge and raises through quantity seven. Restoring all raises
  increases the responder upper endpoint from 0.190883 to 0.201126.
  The restricted training score would overstate the improvement.
* [Removal control](outputs/third-decision/high/ablation.json) keeps the
  same High opening and first replies but restores the original third
  decision. It isolates the effect of the new counterbids. Low and High
  change several settings together and cannot isolate any one of them.

| Policy | Opener EV | Responder attack interval | Full-game NashConv |
| --- | ---: | ---: | ---: |
| Mixed 512 | −0.067949 | [0.311493, 0.324779] | [0.590569, 0.632734] |
| [Low](outputs/third-decision/low/evaluation.json) | −0.061596 | [0.319727, 0.399330] | [0.598803, 0.707285] |
| [High](outputs/third-decision/high/evaluation.json) | −0.036505 | [0.187562, 0.201126] | [0.466638, 0.509080] |
| Removal control | −0.001273 | [0.335418, 0.355402] | [0.614494, 0.663357] |

The opener's attack remains [0.279076, 0.307955] because the responding
policy is unchanged. Both attacks optimize two decisions using only
their private hand and the entire public history. For a feasible lower
bound each then follows the base. For an upper bound the attacker alone
sees the deal after those decisions. Evaluation includes every legal
attack at both decisions, all supported openings facing the responder
and all 63,504 private pairs with exact chance weights. A recursive
traversal recomputes the responder endpoints separately by opening. The
opener endpoints match the previous study. Tests reconstruct both first
attack witnesses and compare deeper values to exhaustive fixture play.

Always challenging earns the responder −0.440601 against Low and
+0.053870 against High. This diagnostic alone would prefer Low, whose
full-game interval still overlaps Mixed 512. Restoring only the old counterbids raises
the lower endpoint to 0.614494, above High's upper endpoint by more
than 0.1054. That isolates a benefit from changing the third decision. The largest remaining measured
vulnerability is the responder's defense against opening attacks.

## Reading the policy

With 1,1,2,4,5 facing 6 fours 飞, the High opener challenges 59.88% after
opening 5 fours 飞 and 52.19% after opening 5 fives 飞. The two histories
end at the same bid. Both openings have positive probability with this
hand. The frequencies illustrate the model's behavior and remain
exploitable. The hosted strategy tool continues using its own tables.

## Reproduction

Run from the repository root in the project Python environment. On
Windows set `$env:OPENBLAS_NUM_THREADS='1'` and use a fresh output path.

```sh
D=experiments/liars_dice
R=$(mktemp -d)
export OPENBLAS_NUM_THREADS=1
python "$D/suffix_floor.py" --output "$R/floor.json"
for V in low high; do
  python "$D/train_third.py" --variant "$V" --out-dir "$R/$V"
  python "$D/run_third.py" --out-dir "$R/$V"
done
python "$D/ablate_third.py" --out-dir "$R/high"
python -m unittest discover -s "$D/tests" -p test_third.py -v
```

To replay identical targets, copy the archived directories to a scratch
path and run only the evaluation and removal commands there. Rounding
can change subsequent regret updates. Source hashes use LF. The Windows
receipts record CPU and elapsed seconds and process peak working set.
Some trials ran concurrently. Training used 273.08 CPU seconds for Low
and 94.92 for High. Evaluation took another 55.42 and 69.25 CPU seconds
respectively, peaking at 539 MiB. The family bound took 74.50 CPU
seconds. The removal check took 151.73 CPU seconds and peaked at 688.4 MiB.
All resource figures describe offline research.
