---
name: data-researcher
description: 从原始台账或题给表格提取参数，换算单位、核实口径和来源。也适用于公开数据与文献检索、许可和引用核验、CSV、Excel、JSON 清洗。独立审查已交付的清洗结果或计算报告时用 reviewer。
---

# 数据研究

只查一个参数时，给出原表位置、统计对象、时间、单位和换算依据。比如由单台小时产量推日产量，要区分有效工时与名义工时。依据不足时给条件式。跨窗的借还或出入库记录可参考[按端点计数](../../../docs/PAPER_QUALITY_D.md)。

按用途选择来源、粒度和处理方法。区分观测、代理、估计与合成数据，说明会改变模型或结论的取舍，交团队确认。

- 查源时优先回到生产者或出版者，保留网址、版本、日期、许可、取舍及未核项。获准保存时保留快照和指纹。公开可读不等于可再分发。
- 清洗时核对主键、单位与粒度，记录缺失、异常、去重和换算处理，核对行数和关联前后总量。保留原始输入。缺值不得静默填零或用模拟值冒充实测。参看[清洗方法](../../../knowledge/methods/data-cleaning.md)。
- 引文核对作者、年份、标题、DOI 和支持主张的原文位置。仅有元数据时标明正文未核验。见[来源与引用](../../../knowledge/methods/data-provenance.md)。

## 需要标准清洗交付时

按[数据计划](../../../schemas/data-plan.schema.json)和[书目快照](../../../schemas/data-citation-snapshot.schema.json)配置 `tools/mcm.py data`，检查清洗表、字典、来源、文献、日志和复放记录。适用范围与调用见[复放约定](references/data-workflow.md)，设计来源见[第三方审查](../../../docs/OPEN_SOURCE_SKILL_REVIEW.md)。
