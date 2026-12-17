# Phase 2 开发用例

本目录的题面、实例和预期结果供开发及回归测试。所有实例均为合成。两份题面是任务输入，结构化实例供建模、求解与复核使用。expected.json 是开发者可见的判据，调用 Skill 时仅提供任务所需输入。

| 用例族 | 用例 | 检查重点 |
| --- | --- | --- |
| B | b-facility-basic、b-facility-tie | 启用费用、按箱配送费、容量检查、最优值和多最优分配 |
| B | b-facility-indivisible、b-facility-shortage | 不可分割需求导致不可行，以及总供给容量不足 |
| D | d-flow-basic | 多供给和中转节点的守恒、容量、目标及最优性 |
| D | d-flow-disconnected、d-flow-shortage | 下游断连，以及供需平衡但割容量不足 |
| D | d-flow-parallel、d-flow-circulation | 平行弧独立核算，以及有限容量的负费用循环 |
| LP | lp-bounded、lp-unbounded | 可达下界和无界下降方向 |

整数端到端判据可使用小规模全枚举；连续 LP 例用代数证据交叉检查。用例、同族变体和可见判据应一直留在开发集。
