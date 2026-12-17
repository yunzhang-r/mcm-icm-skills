---
name: scientific-plotter
description: 根据现有数据或运行记录生成、改进和导出科研图表，包括基线对比、参数扫描、敏感性、网络流、热力图、帕累托和收敛图。适用于自动选图、调整参考样式和出版级可视化。只需产生新实验、撰写论文或独立审查时用对应 Skill。
---

# 科研绘图

围绕读者要看懂的差异选择表达。可自行设计图形或沿用合适的样式。只问选图时给建议即可，若少量数字用表更清楚，可直接建议表格。用户已指定图形或格式时尊重其选择，并说明会影响解读的地方。

从已有数据出发，保留源文件、字段、筛选、单位和生成依据。分清缺测、真实零值和未入选。线段交点不能替代观测或数学证明。检查坐标尺度是否误导，柱图从零起，用形状或线型辅助辨色。按交付尺寸查看实图，核对关键值、图例、裁切、重叠和灰度辨识。标明没能核验的部分。

## 按需复用

- 比较短名单可看[站点配对图与时间窗表](../../../docs/SKILLS_PAPER_QUALITY_RESULTS.md)，保留进出名单的对象和截止位并列。有 comparison.json 时可参考[决策对比图](../../../docs/DECISION_EXAMPLE.md)。
- 其他任务可参考[绘图方法](../../../knowledge/methods/scientific-figures.md)、[样式](../../../templates/figures/research.mplstyle)和[来源](../../../docs/PHASE_4_SOURCES.md)。自定义绘图保留数据映射、配置与代码。
- 标准论文图包按[示例计划](../../../evals/dev/phase4/figure-plan.json)运行 `tools/mcm.py plot --plan <计划> --run-id <id>`，交付 PDF、可编辑 SVG、PNG、图注与来源清单。可用 `review-figures` 核对。
