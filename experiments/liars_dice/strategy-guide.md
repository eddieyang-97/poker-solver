# 吹牛策略研究 / Liar's Dice strategy notes

**目前没有经过验证的完整规则 GTO 策略。** 已验证的是现已确认的规则下的精确概率，以及只准喊“四”的简化博弈。完整游戏的两种采样实验都明显未收敛，不应照搬其频率。以下用于理解和复盘。

**There is no validated full-game GTO policy yet.** Exact probabilities below use the [owner-confirmed rules](RULES.md). The one-face equilibrium results describe a different, restricted game. Full-game sampling failed the quality checks; its opening frequencies are unsuitable for play recommendations.

[完整规则复盘示例 / Full-game examples and policy queries](sparse-research.md) use a newer offline strategy. Its exploitability has been measured exactly. The strategy remains vulnerable to a best response.

## 先数自己的牌 / Count your own contribution

以“四”为例，默认每人单独计算再相加：

| Your hand | 飞 contribution | 斋 contribution |
| --- | ---: | ---: |
| 44411 | 6 | 3 |
| 44423 | 3 | 3 |
| 44235 | 2 | 2 |
| 11235 | 2 | 0 |
| 44444 | 7 | 7 |
| 11111 | 7 | 0 |

这些数字按已确认的特殊牌规则计算：全一在飞模式可以算指定点数的七个，斋的混合围骰不加成。不要把实体骰子数和有效贡献混为一谈。

The six/seven bonuses make ordinary binomial estimates wrong in the tail. They apply separately to each player's hand under this profile, so a bid can exceed the ten physical dice.

## 开局 / Opening bids

先找自己贡献较高的点数，再比较候选叫法的真实概率。不要把“最可能是真的”误当成“均衡最优”：开局也会暴露手牌，而且对手可以加叫，不一定开你。

Exact pre-action examples against an independent fair opponent roll:

| Own hand, bid face 4 | Mode | Bid quantity | Probability true |
| --- | --- | ---: | ---: |
| 44423 | 飞 | 3 | 100% |
| 44423 | 飞 | 4 | 86.8313% |
| 44423 | 飞 | 5 | 53.9095% |
| 44423 | 飞 | 6 | 20.9877% |
| 44411 | 飞 | 6 | 100% |
| 44411 | 飞 | 7 | 86.8313% |
| 44411 | 飞 | 8 | 53.9095% |
| 44411 | 斋 | 4 | 59.8122% |

These are counts out of 7,776, not fitted estimates. See `outputs/summary.json` for numerators and challenge EVs. A useful probability-only starting point is to compare the strongest faces and avoid blindly jumping to quantities unsupported by your contribution. This is a heuristic, not a computed optimal opening range. No validated full-game opening mix is available.

## 开 / Challenges

若你估计对方当前叫法为真的概率是 `p`，开他的即时期望值为 `1−2p`。`p<50%` 说明开是正期望，但不代表一定优于所有加叫。要比较开与继续叫的价值。

Use a probability **conditioned on the bidding history**, not just the prior table. For example, with own 44423, an independent pre-action bid of five fours 飞 is true with probability 53.9095%, giving challenge EV −0.0781893. That is not the correct EV after a strategic opponent actually chooses that bid unless its choice provides no information about its hand.

For each possible opponent hand h, update its prior weight by the likelihood of the opponent's observed bids under an explicit opponent strategy. Normalize, then evaluate the current claim against those weights. `beliefs.py` implements that operation and rejects an observed history with zero support. A supplied opponent model can be wrong; exact arithmetic about a bad model does not produce reliable human advice.

一个确定的边界：若你自己一手的有效贡献已达到当前数量，当前叫法必真，开必输。这不需要猜对手。相反，若所有仍可能的对手手牌都无法凑足，开必胜。

## 加叫、飞斋转换 / Raises and mode transitions

同模式规则已确认：“数量更大，或数量相同且点数更大”。例如 `3个4 飞 → 3个5 飞`，或 `3个4 飞 → 4个2 飞`。

飞→斋可少一个，但一不再百搭。必须重新算贡献，不能只看数量下降。比如自己 44411，`6个4 飞 → 5个4 斋` 时，自身贡献由六降到三；较低数量并不自动更安全。

Under the confirmed rules, with own 44411 the claim “six fours 飞” is certainly true, but “five fours 斋” has only a 19.6245% pre-action truth probability. That compares the two claims' truth, not their strategic value at a particular history. A mode switch also signals information and changes the opponent's available responses.

斋→飞至少加两个。例如 `3个4 斋 → 5个2 飞` 可行，`→4个6 飞` 不行。切换时可以任意换点数。The implemented game permits changing face freely on a mode switch. Recompute every target face from the same full hand; a contribution-only one-face table cannot evaluate this choice.

## 虚张声势 / Bluffing

GTO 的目标不是每次都叫真，而是让对手难以通过固定应对获利。但这里还没有算出完整游戏应有的诈唬比例。不要使用固定的“每三次诈一次”之类数字冒充均衡结果。

The validated toy game illustrates signalling. After 200,000 iterations, its average strategy challenges an opening of three fours with frequency approximately 98.47% / 60.22% / 0.66% for own effective contributions zero / one / two. Those responses depend on what the opponent's opening reveals in that **one-face** game, where every raise must increase the quantity and no other face or mode exists. They are not full-game challenge charts.

Practical study should vary truthful and weak bids under an explicit strategy model, examine the resulting posterior and opponent's response, and compare continuation values. A high unconditional truth probability is useful information; a universal bluffing percentage requires a substantially better solved model.

## 现在能信什么 / What to rely on now

- 精确概率：可复现，使用已确认的规则；行动后的概率仍依赖明确的先验/对手策略。
- 简化博弈：有精确最佳应对检验，只适用于该简化动作树。
- 完整游戏近似：目前失败；不能给出可信的开局、加叫或诈唬频率。

The next useful milestone is an approximation that survives stronger held-out response tests; the house rules are now confirmed. Until then, use the exact calculations to understand risk and signalling, not as a complete-game GTO prescription.

## 新实验：先验和叫法后的概率会反转 / Updated belief example

后续实验已加入概率引导、修正采样估计，以及完整规则下的有限策略族求解。结果仍没有通过完整游戏的可利用度检验。尤其要注意：有限策略族内部的误差很小，也不代表完整游戏接近 GTO。[方法与结果](family-research.md)。

一个可复现的例子：假设对手严格使用该实验给定的开局策略混合，自己是 **11235**，对手开 **5个4 飞**。在对手还没叫之前，这个叫法为真的概率是 **20.9877%**；观察到该模型选择这次开局后，条件概率变成接近 **100%**。因此“开”的 EV 从 **+0.580247** 变成 **−1**。若自己是 **22356**，同一模型下这次叫法反而必假，开的 EV 是 **+1**。

This calculation integrates over the opponent's hand using only your own hand, the observed opening and an explicit frozen opponent policy. The input/output is in `outputs/family.json`. It does **not** assume people follow that policy. The practical lesson is to account for what a bid reveals; the exact posterior is only as credible as the opponent model.

The guided sampler and finite-family equilibrium still lose heavily to posterior-aware opponents. Their opening mixes, confidence thresholds and component weights are diagnostic results, not recommended GTO frequencies or universal bluff ratios.

## 历史感知的策略迭代 / History-aware strategy iteration

[新一轮实验](policy-space-research.md)把会根据公开叫法更新信念的对手加入策略族，再重新求解。两轮扩展后，新的应对策略仍证明完整游戏的 NashConv 至少为 **0.8253**（本项目的 exploitability 定义下至少 **0.4127**）。策略族内部误差约 **0.0000024**，不能当作完整游戏接近 GTO 的证据。

The practical lesson is to study responses to your *whole bidding strategy*, including what earlier bids reveal. A rule such as “challenge below 50% truth” compares challenging with zero; it does not compare challenging with every legal continuation. This experiment still uses heuristic continuation choices, so its opening mixtures, raise styles, mode switches and root component weights remain research diagnostics. No new full-game GTO chart or bluff ratio is justified.

## 更强的应对检验 / Stronger continuation checks

新的[继续行动搜索](bounded-response-research.md)比较“开”与加叫后的对手反应。同一套 23 策略混合的 NashConv 下界从此前的 0.8253 提高到至少 **1.4748**：这是发现了更强的利用方式，不是策略重新训练后变差。上界仍很宽，不能据此提供 GTO 开局表或诈唬比例。

Immediate challenge EV can be calculated exactly under an explicit opponent model. Choosing among raises additionally requires continuation values. The new bounded searches expose large vulnerabilities, so current mixtures remain study examples rather than validated GTO recommendations.
