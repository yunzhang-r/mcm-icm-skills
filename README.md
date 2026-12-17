# MCM/ICM Skills · 美赛建模助手

用 Codex 拆解题目、比较模型、运行实验、画图和写英文论文。每一步都可以单独使用。项目包含 8 个 Skill、24 张[方法卡](knowledge/index.csv)及可复跑的 Python 工具。

**从一个小问题开始**　如果拆单要多付协调费，什么时候改用整单配送？

![整单费用恒为 16，拆单费用随协调费上升，在费用 5 时两者相等](docs/examples/comparison.png)

在[合成练习](evals/dev/split-fee.csv)中，整单成本为 16，拆单成本为 11 加协调费。协调费等于 5 时，两个方案成本相同。若还希望减少交接，就选整单。查看[一页英文决策说明](docs/examples/decision-page.pdf)或[改用自己的数据](docs/DECISION_EXAMPLE.md)。

## 在 Codex 中使用

下载并解压完整项目，或运行以下命令。用 Codex 打开含 `AGENTS.md` 的项目根目录，保留隐藏的 `.agents/`。各 Skill 共用方法卡、工具和模板，单独复制一个 `SKILL.md` 会丢失这些依赖。

```sh
git clone https://github.com/yunzhang-r/mcm-icm-skills.git
cd mcm-icm-skills
```

新建对话，可以直接说“请分析 evals/dev/b-facility-basic.md，指出哪些条件决定订单能否拆分，先不要求解”。也可以指定入口。

| 入口 | 适合交给它的任务 |
|---|---|
| [problem-analyzer](.agents/skills/problem-analyzer/SKILL.md) | 从题面逐条找出问题、限制条件、歧义和交付要求 |
| [mathematical-modeler](.agents/skills/mathematical-modeler/SKILL.md) | 比较候选模型，推导变量、目标和约束 |
| [data-researcher](.agents/skills/data-researcher/SKILL.md) | 查来源、清洗数据、核对单位和缺失处理 |
| [optimization-solver](.agents/skills/optimization-solver/SKILL.md) | 实现确认过的模型，检查可行性、求解状态和最优性 |
| [experiment-runner](.agents/skills/experiment-runner/SKILL.md) | 固定基线做对照实验、参数扫描或敏感性分析 |
| [scientific-plotter](.agents/skills/scientific-plotter/SKILL.md) | 从结果表画图，输出 PDF、SVG 和 PNG |
| [paper-writer](.agents/skills/paper-writer/SKILL.md) | 写英文摘要和决策建议，整理引用、图表与 LaTeX |
| [reviewer](.agents/skills/reviewer/SKILL.md) | 从输入复算结果，检查约束、数据、图表和论文主张 |

[查看使用指南](docs/SKILL_USAGE_GUIDE.md)，了解如何单独调用每个 Skill，或按示例从题面分析走到结果复核。只需讨论思路时可以直接提问。关键假设、模型选择和正式结论由团队确认。

## 跑通第一个例子

阅读方法卡和讨论题意无需安装 Python 依赖。执行工具时建议使用 Python 3.12 的项目虚拟环境。以下命令在 Windows PowerShell 下运行。

```powershell
py -3.12 -m venv .venv
$py = '.venv/Scripts/python.exe'
& $py -m pip install -r requirements.in
& $py -B tools/mcm.py compare --input evals/dev/split-fee.csv --parameter fee --min cost --min split_orders --rank-by cost --run-id fee-demo
& $py -B tools/decision_plot.py --manifest runs/fee-demo/comparison.json --xlabel "Coordination fee" --ylabel "Total cost" --run-id fee-chart
```

查看 `runs/fee-demo/ranking.csv` 中 `tie` 所在行和 `runs/fee-chart/comparison.png`。每次运行请换一个未使用的标识。其他命令见 `tools/mcm.py --help`。macOS 或 Linux 可用 `python3.12 -m venv .venv`，将上面的 `& $py` 换成 `.venv/bin/python`。主要验证环境为 Windows，原环境的依赖版本见 [requirements-lock.txt](requirements-lock.txt)。

用以下命令跑本地测试，临时目录放在项目内。

```powershell
New-Item -ItemType Directory -Force runs | Out-Null
& $py -B -m pytest -q -p no:cacheprovider --basetemp "runs/tests-$([guid]::NewGuid().ToString('N'))"
```

## 深入使用

- [数据清洗练习](evals/dev/phase3-data/README.md)与[模型输入协议](schemas/PROTOCOL.md)使用合成数据，适合先熟悉工作流。
- [真实行程示例](docs/PAPER_QUALITY_D.md)展示如何按两个端点核对流量。[图表与英文改稿](docs/SKILLS_PAPER_QUALITY_RESULTS.md)说明如何更换时间窗并同步更新建议。原始数据须按发布方条款另行获取。
- [两个站点净流出相同，先查哪一站？](docs/STATION_REPLAY.md) 用逐分钟的借还顺序解释，为什么开窗有 5 辆车和 7 辆车时，核查顺序会相反。
- [六个论文写作问题](knowledge/methods/paper-questions.md)按摘要、基线和因果解释等问题检索。[设计参考](docs/OPEN_SOURCE_SKILL_REVIEW.md)和[图文来源](docs/PHASE_4_SOURCES.md)说明借鉴范围。

生成论文 PDF 另需 Tectonic、Poppler 的 `pdftoppm` 和匹配的 TeX 缓存。初次下载 TeX 资源前确认网络授权。部分示例计划引用前序步骤的输出，需要按实际运行目录调整。

请把自己的输入放在 `inputs/`，将输出放在 `runs/`。两个目录默认不提交。只执行已审查的代码。团队需确认关键假设、模型和正式结论，并自行核对当届竞赛规则和 AI 披露要求。本项目为独立练习工具，与 COMAP 无隶属关系。
