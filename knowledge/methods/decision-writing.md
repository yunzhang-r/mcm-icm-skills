# 让摘要中的建议经得起追问

需要把模型结果写成建议时，先选出读者真正要做的一项决定。把推荐动作和最能改变这项决定的证据写在一起。下文只借鉴两篇历史论文的表达方式，英文与计算全部来自本项目的合成开发例。不要把示例中的数字带入其他论文。

## B 类决策 · 省了多少，和谁比

2023 B 队号 2300136 在摘要中分区域给出行动建议，正文用曲线和排序表展示不同时间的候选组合。读者能直接找到自己关心的区域。我们还须检查同一区域的措施组合在摘要和正文中是否一致，以及列出的年份能否支持关于整个期间的判断。[核对位置与适用范围](../../docs/SKILLS_PRACTICAL_R2.md#b)

**原稿的问题**　“The optimized plan saves 21.4%.” 读者无法判断基线使用了哪个价格，也不知道该换哪条线路。

**建议写法**

> In the synthetic price-shock scenario, we recommend serving Zone 1 from B instead of A. At the new rates, this change cuts total cost from 28 to 22 units (21.4%) without opening another facility. B then operates at its five-box limit.

**为何这样写**　[选址例](../../evals/dev/b-facility-basic.md)只把 A 到片区 1 的单价从 1 调到 6。原分配按新价计算为 28，改派后为 22，节省比例为 6/28。若想解释改价对预算的冲击，则应比较旧价最优成本 18 和新价最优成本 22，增加 4。两句话可以同时成立。若备用能力是硬要求，B 满载会改变建议，需要重查约束。

只改英文时，缺基线就标明待补，不能用最低的历史数字代替。遇到多年度排序，优先找能改变建议的年份。若只有几个截面，写清这些年份，避免写成整个期间。

## D 类网络 · 总量没变，哪里承担了代价

2023 D 队号 2300229 把分项与总体趋势放在同一幅图的两个面板中，并用表格列出起止值。我们可以沿用这种阅读顺序，先说明总体目标，再找到与总体走势不同的节点，写清模型假设如何限制建议。[核对位置与适用范围](../../docs/SKILLS_PRACTICAL_R2.md#d)

**原稿的问题**　“The network is robust to disruptions.” 这把一条边缩容后的可恢复性推广到了任意故障，读者也看不到代价。

**建议写法**

> In the synthetic network, reducing the capacity of X–T from four units to two still allows all six units to reach T. Routing one unit through X–Y raises the minimum cost from 21 to 22 and leaves both links into T at capacity. If X closes entirely, Y–T can carry only four units, leaving a shortfall of at least two.

**图和正文怎样分工**　[网络算例](../../evals/dev/d-flow-basic.md)和[冲击定义](../../evals/dev/phase3-experiment/d-plan.json)中的边都是单向的。画图时可在左侧并列两种可行方案的费用，右侧标出 X→T 和 Y→T 的流量与容量。节点停用单列缺口，不能把无解画成零成本。正文解释为什么需要保住转运通道，以及容量再下降时哪条建议失效。

**审核时**　用终点两条入边的容量之和复核是否还能满足需求。这个和小于需求足以证明不可行，反之仍要展示实际流量。百分比指标从 60% 到 75% 是增加 15 个百分点，相对增幅为 25%。若画的是模拟值，应同时标明比较所用的情景，避免暗示实际因果效果。
