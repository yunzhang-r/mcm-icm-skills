# 线性规划 LP

## 定义与关键公式

线性规划的决策变量连续，目标和约束均为仿射表达式。最小化形式为 $\min c^\mathsf T x$，满足 $A_{\rm ub}x\le b_{\rm ub}$、$A_{\rm eq}x=b_{\rm eq}$ 和 $l\le x\le u$。最大化可通过最小化 $-c^\mathsf T x$ 转换，与制品中的目标方向保持一致。

## 适用与不适用

适用于可拆分用量、线性成本和确定的约束。整车数量、设施开关及整批分配需要整数变量。乘积、曲线成本或逻辑分支须单独建模。

## 求解器选择与常见错误

Phase 2 的通用连续 LP 使用 SciPy HiGHS。显式传入每个变量的上下界，缺失界须表达为开放界。SciPy 默认下界为零，应检查自由变量是否需要解除默认约束。检查矩阵列顺序、反转不等号时两侧的符号、原问题目标方向和数值尺度。

## 独立验证

由原始矩阵重算各行及目标，检查缺省界、等式和活动约束。标准形 $Ax=b,\ x\ge0$ 的对偶为 $\max b^\mathsf{T}\lambda$，满足 $A^\mathsf{T}\lambda\le c$。同一标准形下的可行原始解及对偶解目标一致，可证明最优或给出数值界。证无界需要可行基点及改善射线。仅发现负目标系数不足以判定无界。

## 原始定位

- ND Pyomo Cookbook 02.02，生产例的约束、活动集与对偶值。提交 2cd9456617c8962c33ae47760d35573eb0907b8e，代码 MIT，教材文本 CC BY-NC-ND 4.0。[Notebook](https://github.com/jckantor/ND-Pyomo-Cookbook)
- SciPy 官方手册，HiGHS 的参数、返回状态和 marginals。按运行环境锁定的版本复核。SciPy 代码 BSD-3-Clause，附带组件另行核对。[HiGHS API](https://docs.scipy.org/doc/scipy/reference/optimize.linprog-highs.html) · [许可原件](https://github.com/scipy/scipy/blob/main/LICENSE.txt)
