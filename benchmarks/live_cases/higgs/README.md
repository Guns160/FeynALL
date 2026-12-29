# 第 2 题：重顶夸克诱导的 H → γγ

只保留题设的顶圈及其一条虚胶子修正。取 $M=M_t$ 为极点质量，$v$ 固定，$N_c=3$，$Q_t=2/3$，$n_l=5$，$d=4-2\epsilon$，$\xi=1$。定义 $T^{\mu\nu}=(p_1\cdot p_2)g^{\mu\nu}-p_2^\mu p_1^\nu$。两光子均出射、在壳。略去与物理偏振正交的 $p_1^\mu p_2^\nu$ 项，图的费曼规则乘积为

$$
i\mathcal M^{\mu\nu}=-i\frac{2N_c\alpha Q_t^2}{3\pi v}T^{\mu\nu}
\left[F_0(\tau)+\frac{\alpha_s^{(6)}(\bar\mu)}{\pi} F_1(\tau)\right].
$$

本机计算得到的系数（非脚本输入）为

$$
\begin{aligned}
F_0&=1+\frac7{30}\tau+\frac2{21}\tau^2+O(\tau^3),\\
F_1&=-1+\frac{122}{135}\tau+\frac{8864}{14175}\tau^2+O(\tau^3).
\end{aligned}
$$

只适用于 $\tau=M_H^2/(4M^2)\ll1$，未计算更高阶 QCD、W 圈或任意质量精确振幅。

## 复算和证据

在仓库根目录运行（本机需安装 Wolfram、FeynRules、FeynArts 和 FeynCalc）：

```bash
uv run --locked --project plugins/feynall/mcp_server python -IB plugins/feynall/skills/feynall-run/scripts/run.py higgs
```

入口在打印的新目录下创建 `higgs/`，从 `LiveModel.fr` 经 FeynRules 和 FeynArts 模板导出模型及一、两圈振幅。`input/insertions.json` 记录图号、有向图分类、对称因子和振幅摘要。专用 WL 程序按图重建被积式，并非直接积分 `.m` 振幅。通过本机 `submit_job → job_status → job_fetch_outputs` 串行运行，回收路径见 `jobs.json`。内部检查、校验和与图清单匹配后才写 `result.json`。不读取旧结果或参考答案。`main.wl` 调用 `model.wl`、`vacuum.wl` 和 `finish.wl`，回收目录包括：

* `amplitudes.m`：22 个未投影的费曼被积式，含闭圈负号、色、顶点及传播子相位；`ri` 对应 `graphs.routing` 的第 i 行，行坐标基为 $(k,l,u p,w q)$，脚本中 `v` 表示 $w$，`vev` 才是物理 $v$。`YH...` 复用相应三角图路由。$M=1$，`deltaM` 即相对质量反项，`eta` 为正无穷小。
* 每个 `H*.m` 依次给出顶点序列、路由、五个投影分子、分母倒数的双级数、约化后的矩阵。两圈倒数表另有公共 $1/(k-l)^2$，由 `reduce` 计入；`ia,ib` 是两条有质量分母的倒数。`bare.m` 汇总逐图结果。`reductions.m` 保留实际生成的约化规则和径向矩。`physics.json` 为内核的直接输出。
* 输出目录内的 `result.json` 保存图清单、选弃理由、路由、逐图物理投影、各扇区五行矩阵、极点与有限项和独立验证。`laurentByEpAndTau` 以 ε 次数索引，每行按 τ 的 0、1、2 次排列。

## 模型、外线与投影

从公共 QCD 拉氏量和额外电磁、Yukawa 相互作用抽取 $-im_0/v$、$-ieQ_t\gamma^\mu$、$-ig_sT^a\gamma^\rho$。`model.wl` 列出本阶会用到的规则。以唯一 H 为有向费米子圈起点，对 P、Q 两个有标签的光子和 0 或 2 个相同 G 端点作不同排列；G 之间连一条胶子。相同端点交换不重复，闭圈反向保留，权重各为 1。得到 2 张三角图、12 张两圈图（6 自能，6 顶点），此外每条三角图内部线各插一次质量反项，共 6 张，加 2 张 Yukawa 反项。不同圈靠一条胶子连接的图因 $\mathrm{tr}\,T^a=0$ 消失；无关真空泡被归一化消除。鬼、轻味或胶子自能修饰不在该阶。本枚举器只覆盖这种指定顶点的单有向圈，不是一般模型生成器，另与 FeynArts 插图逐项核对。

取 $p_1=M u p,\ p_2=M w q$，$p^2=q^2=0,\ p\cdot q=1$，故 $u w=2\tau$。沿圈从 $k$ 开始，遇 P、Q 分别减 $u p,w q$，经过两 G 依次把 $k$ 换成 $l$、再换回 $k$。FeynCalc 执行 d 维 Dirac 迹（单位迹 4）与 SUN 迹，色因子分别为 $N_c$ 和 $N_c C_F$。在代入路由前直接取 $g, pp,pq,qp,qq$ 五个收缩；记矩阵为 $R$。第 n 列从 $n=0$ 起，取 $u^n w^n$，但 pp 取 $u^{n-1}w^{n+1}$，qq 则相反。其余幂因零质量和洛伦兹协变性不贡献。两条 Ward 恒等式独立要求 (pp,pq) 与 (pq,qq) 为零；用 p、q 检验完整，因为收缩后的向量只能在其张成的非退化二维子空间。Bose 交换 P、Q 并转置指标，对应 pp、qq 互换，另三行不变。均在投影为物理系数前检查。物理横向标量由 $(R_g-R_{pq}-R_{qp})/(d-2)$ 取得，再除 $uw$，因此用第 1 至 3 阶矩分别乘 $1,2,4$。此法不强迫 $p_1^\mu p_2^\nu$ 系数为零。

## 重质量展开与真空约化

所有含外动量的线均有质量，胶子动量不含外动量；软胶子区展开后只剩无尺度积分。`vacuum.wl` 反演完整的分母多项式生成双 Taylor 系数，不先置 $d=4$。标量积角平均用 $X=k+t l,Y=k+z l$ 极化。对 $\langle(p X)^n(qY)^n\rangle$ 写成 $\sum_j c_j(X^2Y^2)^j(XY)^{n-2j}$；$p^2=0$ 使其对 X 调和，故

$$
\frac{c_j}{c_{j-1}}=-\frac{(n-2j+2)(n-2j+1)}{2j(d+2n-2j-2)}.
$$

用 $X=Y$ 时的各向同性收缩 $\sum c_j=n!/[d(d+2)\cdots(d+2n-2)]$ 定归一，再抽取 $t,z$ 幂。将 $k^2,l^2,k\cdot l$ 化为 $A=k^2-1,B=l^2-1,C=(k-l)^2$ 的多项式，逐项移幂。

后端每圈测度 $d^d k/(i\pi^{d/2})$，分母加 $+i0$。从题设测度每圈乘 $i/(4\pi)^{d/2}$；采用每圈 $[e^{\gamma_E}\bar\mu^2/(4\pi)]^\epsilon$ 的尺度约定（公共外耦合维度另提），恢复质量后为 $i e^{(\gamma_E+L)\epsilon}/(4\pi)^2$，$L=\log(\bar\mu^2/M^2)$。闭圈、三顶点和三传播子相位相乘为 $-1$，第二圈额外两顶点、两费米线和一胶子给 $-i$，与新测度的 $i$ 相消。因此去除上式整体 $-i$ 后三角权重为 $3/8$，再加胶子相对权重为 $C_F/4$（已抽 $\alpha_s/\pi$）。

记 $T_a=\int A^{-a}$，$S_{abc}=\int A^{-a}B^{-b}C^{-c}$。分别对 $k$ 与 $k-l$ 作 k 总导数，得到

$$
\begin{aligned}
a T_{a+1}&=(d/2-a)T_a,\\
(d-2c-a) S_{abc}&=a(S_{a+1,b,c-1}-S_{a+1,b-1,c}).
\end{aligned}
$$

非正质量线幂留下无尺度子积分。$c\le0$ 时展开 $C^{-c}$，奇次交叉矩为零，偶次 $2j$ 给 $(2j-1)!!/[d(d+2)\cdots(d+2j-2)]$ 乘两边的径向幂，分解为 tadpole 乘积。递推只剩 $T_1$ 和 $T_1^2$；Wick 旋转后径向 Gamma 积分为 $T_a=(-1)^a\Gamma(a-d/2)/\Gamma(a)$，故 $T_1=\Gamma(\epsilon)/(1-\epsilon)$。代码每圈暂除 $\Gamma(\epsilon)$，最后恢复 $e^{(\gamma_E+L)\epsilon}\Gamma(1+\epsilon)/\epsilon$，括号展开到 ε²（含双极点的有限项），一次圈保留至 ε¹供反项使用。

独立检查：两圈 Schwinger 高斯行列式 $t_1t_2+(t_1+t_2)t_3$。先积 $t_3$，再令 $t_1+t_2=s,t_1/s=x$，s 与 x 分别给 Gamma 和 Beta 函数，所得 $S_{ab1}/\Gamma(\epsilon)^2$ 为

$$
\frac{(-1)^{a+b+1}(\epsilon)_{a-1}(\epsilon)_{b-1}}{(a-1)!(b-1)!(1-\epsilon)(a+b-3+2\epsilon)}.
$$

此式只在约化完成后核对全部实际正指标。另在收敛的 $d=3$ 对两组指标用 55 位精度 `NIntegrate` 积分，要求绝对差小于 $10^{-30}$。一圈还从同一迹改走完整三角分母的单纯形积分，移圈动量后保留秩二项在 $d\to4$ 的有限贡献，用 $1-2xyuw$ 的参数分母展开，逐阶与真空法比较。

## OS 反项及验证

在壳自能取外动量 $P^2=1$，费米线参数 x，平移后分母为 $(h^2-x^2)^2$。以 $(1+\not P)/4$ 投影分子，实算得 $2+(d-2)x$。积分 $\int_0^1 dx\ x^{-2\epsilon}[2+(d-2)x]=(3-2\epsilon)/(1-2\epsilon)$。极点条件给出

$$
\frac{\delta M}{M}=-\frac{\alpha_s}{\pi}\frac{C_F}{4}\frac{e^{(\gamma_E+L)\epsilon}\Gamma(1+\epsilon)}{\epsilon}\frac{3-2\epsilon}{1-2\epsilon}.
$$

内部波函数重整化因每条线与相邻顶点的场因子成对消去，不存在外顶腿；强耦合反项更高阶。固定 v 的 Yukawa 相对反项同上。直接对三角每一段插入 $-i\delta M$，加 Yukawa 插入，再以裸质量微分独立验证：第 n 阶矩在固定外动量下正比 $M^{d-2-2n}$，故两类插入和除以相对质量反项须等于该矩乘 $d-2-2n$。两圈裸图按 $\tau^0,\tau^1,\tau^2$ 排列的单极点向量为 $(0,-7/15,-8/21)$，反项和相反；双极点和最终 L 依赖逐阶相消。全部检查均在 `finish.wl` 执行，不以目标振幅作为测试输入。
