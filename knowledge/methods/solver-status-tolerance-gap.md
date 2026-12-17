# 求解状态、数值容差与间隙

## 定义与关键公式

分别记录统一状态、原生状态、终止原因、候选解可用性及证书。对最小化，有效下界 $L$ 和已核算的候选目标 $U$ 给绝对间隙 $U-L$；若报告本项目参考口径的相对间隙，使用 $(U-L)/\max(1,|U|)$ 并声明口径。最大化应交换界方向，再取非负间距。缺任一有效界时保留为空。

## 适用与不适用

状态解释适用于此次对应模型、求解器版本和配置。连续约束可用预定绝对及相对容差，例如等式 $|a_i^\mathsf T x-b_i|\le \varepsilon_{\rm abs}+\varepsilon_{\rm rel}\max(|a_i^\mathsf T x|,|b_i|)$。近似判定不能替代离散模型的精确整数、容量或守恒检查。局部最优是单独语义，首版没有非凸 NLP 求解器。

## 求解器选择与常见错误

- HiGHS 的 SciPy 状态 1 包含迭代或时间上限，只有原生消息等明确依据才写为超时。2、3 分别是求解器判为不可行和无界，应保留原生消息。
- CP-SAT 的 FEASIBLE 表示有解且未证明全局最优；UNKNOWN 可能由多种中止条件触发。设置了近似 gap 限制时，原生 OPTIMAL 的含义也随设置受影响。精确最优声称需核对 gap 规则和界。
- 工具不可用、输入错误和有效数学模型的未知结果应分别记录。不得在无解向量时提取目标，也不得因成本恰为零省略该输出。

## 独立验证

复算原始约束和目标，再检查界是否与目标方向兼容、是否确属同一实例、容差是否适用于其量纲。记录求解器参数、预算、种子和版本。未知、超时、不可行、无界都应带各自触发证据。必要时标注只确认了求解器报告，独立证书尚缺。

## 原始定位

- SciPy HiGHS 的状态、消息与可行性容差参数。[SciPy 官方手册](https://docs.scipy.org/doc/scipy/reference/optimize.linprog-highs.html)
- OR-Tools cp_model.proto 的 CpSolverStatus、CpSolverResponse 及 best_objective_bound。提交 8dc64bbc69a739c55a2fa40a2ec5c18345acee7b，Apache-2.0。[本地状态定义](https://github.com/google/or-tools) · [官方状态说明](https://developers.google.com/optimization/cp/cp_solver)
