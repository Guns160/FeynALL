# 第 4 题：重夸克矢量流一阶矩

在仓库根目录运行（本机需安装 Wolfram、FeynRules、FeynArts 和 FeynCalc）：

```bash
uv run --locked --project plugins/feynall/mcp_server python -IB plugins/feynall/skills/feynall-run/scripts/run.py vector
```

入口在打印的新目录下创建 `vector/`，从 `LiveModel.fr` 经 FeynRules 和 FeynArts 模板导出模型及一、两圈振幅。`input/insertions.json` 记录图号、有向图分类、对称因子和振幅摘要。四张 `.m` 振幅经 Stage 3 模板分别转换为 GLI，逐项反代验证原被积式。`03_amplitude/<图键>/amplitude_family.json` 保存积分族，`zLong` 的零次和一次项分别记录度规与纵向收缩。`vacuum.wl` 使用这些 GLI 进行低能展开，先逐图对照独立 Wick 投影；规范参数变分另算。通过本机 `submit_job → job_status → job_fetch_outputs` 串行运行，回收路径见 `jobs.json`。内部检查、校验和与图清单匹配后才写 `result.json`。不读取旧结果或参考答案。回收目录包括 `vertices.json`、`wick.json`、逐图 `.m` 和 `reduction.json`。

四个 WL 文件均为本题自写，`vector.wl` 为入口。原样调用 FeynCalc 的 `DiracTrace`、`DiracSimplify`、`ExpandScalarProduct`、`SUNTrace` 和 `SUNSimplify`。专用约化未使用外部 IBP、SubTropica、AMFlow 或共享 master 缓存。替代步骤是限定到本阶的双线性顶点提取与 Wick 枚举、总导数约化、解析径向积分和独立数值求积；不是通用任意圈 QCD 建图器。题面要求的物理量与验证均已算出。

## 结果及约定

取 $a_s=\alpha_s^{(4)}(\mu)/\pi$，$L=\ln[\bar m^2(\mu)/\mu^2]$，$z=q^2/(4\bar m^2)$，流不带电荷。令 $\Pi(q^2)-\Pi(0)=3\bar C_1 z/(16\pi^2)+O(z^2)$。所得

$$
\bar C_1=\frac{16}{15}+a_s\left(\frac{3104}{1215}+\frac{32}{15}L\right)+O(a_s^2).
$$

结果文件中 `as,ll,zz,ep,dd` 分别表示 $a_s,L,z,\epsilon,d$。下文给出的结果仅为计算输出的解释，不作为程序输入。

## 从拉氏量到图

`model.wl` 取 $D_\mu=\partial_\mu-i g_sT^aA_\mu^a$，从重味双线性核抽出 $\not V$ 和 $\not A$ 的系数。源顶点为 $i\gamma_\mu$，关联函数中直接插入 $j_\mu$ 时用 $\gamma_\mu$，有定义里的整体 $i$。相互作用顶点 $i g_s T^a\gamma^\rho$。取 $(+---)$、$d=4-2\epsilon$、$\mathrm{tr}\,1=4$；`den[p,m]` 表示 $p^2-m^2+i0$。Q 与胶子分别带 $i(\not p+m_0)$、$-i\delta^{ab}g_{\rho\sigma}$ 的分子。重复的 rho 表示用度规收缩。无外部自旋或色平均。

固定有标号的外流 x、y，入射 $q,-q$，枚举每个 Q 出端到 Q 入端的所有置换，再以无向连通性筛选。无 Q 胶子顶点的纯规范/轻味/鬼相互作用与流断开（包括四胶子顶点）。单个 Q 胶子顶点必须连另一三点顶点；若另一端为轻味、鬼或三胶子蝌蚪，重环上只有一个生成元。两个 Q 胶子顶点时，包括分在两个重环上的构型。后者也因 $\mathrm{tr}\,T^a=0$ 剔除。在轻味逐味、胶子端点不标号、蝌蚪内部不区分等价腿的计数下，两圈有 3 个重味双环、6 个轻味、2 个鬼、2 个三胶子零图，`excludedConnected` 逐一列边。非零图固定起点 x，按有向环读出顶点，两个 g 的置换抵消 $1/2!$。下列各图权重均为 1，未另乘反向因子。

| 顶点词 | 各顶点之后的重线动量 | 色迹 |
|---|---|---|
| xy | $k+q,k$ | $N_c=3$ |
| xygg | $k+q,k,h,k$ | $N_c C_F=4$ |
| xggy | $k+q,h+q,k+q,k$ | $4$ |
| xgyg | $k+q,h+q,h,k$ | $4$ |

胶子为 $k-h$。`graphs.amplitude` 是积分测度外的原振幅。若圈数为 $l$，费米负号及相位为 $i(-1)i^{2l}i^{2l-2}(-i)^{l-1}$；再乘每圈变换的 $i$ 后两阶均是 $-1$。采用每圈 $d^d k/(i\pi^{d/2})$，通常 $d^d k/(2\pi)^d$ 对应 $i/(4\pi)^{d/2}$。将关联函数的整体维数补偿因子及每个 $g_{s,0}^2$ 的尺度合起来，每圈再乘 $(\mu^2 e^{\gamma_E}/4\pi)^\epsilon$。所有动量除以质量后，每圈给 $i e^{(\gamma_E-L)\epsilon}/(16\pi^2)$，未除 $q^2$ 的张量另带 $m^2$。第二圈多出的 $g_s^2/(16\pi^2)=a_s/4$。先取裸质量，随后在固定 $q,\mu$ 下作质量反项；耦合重整化始于更高阶。

## 投影与约化

`vacuum.wl` 设 $q/m=t n$、$n^2=1$，先算 $G=g^{\mu\nu}T_{\mu\nu}$、$H=q^\mu q^\nu T_{\mu\nu}/q^2$，则 $\Pi=(G-H)/[(1-d)q^2]$。`trL` 已除去纵向收缩中显式的 $t^2$。保留 $t^0,\ldots,t^4$ 五项，不将标量的一阶截断误用于张量。`G,L` 是去相位、色及主积分后的逐图数组，`P` 再乘相位、色迹除以 $N_c$、$4^{1-l}/(1-d)$ 并取差。标量常数与一阶矩分别来自 `P` 的 $t^2$、$4 t^4$ 对应系数。每阶纵向总和为零，单张两圈图不为零。另用 $S(k)\not q S(k+q)=S(k)-S(k+q)$（去掉传播子 $i$）删去 x、旋转到 y、平移环动量和交换 $k,h$，`wardBeforeTaylor` 的收缩项在任意 $q$ 相消。还独立把两个胶子顶点换成 $\not k-\not h$ 并多除一次 $(k-h)^2$，验证 $\xi-1$ 系数的 G 和 H 各幂均消失。

以 $X=k^2-1,Y=h^2-1,W=(k-h)^2$ 为 `xx,yy,ww`，$u=k\cdot n,v=h\cdot n$ 为 `uu,vv`。由 $(X+2tu+t^2)\sum s_jt^j=1$ 递推每根重线。角平均将每一对 $n$ 用度规收缩，秩 $2r$ 的配对和除以 $d(d+2)\cdots(d+2r-2)$。再用 $2k\cdot h=X+Y+2-W$，无剩余不可约标量积。`familiesG/L` 每项是 `{指标向量,系数}`，依次给出五个幂次。单圈为 $T_a=\int X^{-a}$，两圈为 $J_{abc}=\int X^{-a}Y^{-b}W^{-c}$，测度如上。

从 $\partial_k\cdot k$ 得 $T_{a+1}=(d-2a)T_a/(2a)$。两圈代码按分母梯度生成 $\partial_k\cdot[(k-h)X^{-a}Y^{-b}W^{-c}]$，即

$$
0=(d-a-2c)J_{abc}+aJ_{a+1,b-1,c}-aJ_{a+1,b,c-1}.
$$

每步降低 $b+c$；$a$ 或 $b$ 非正给无标度积分，$c\le0$ 时展开 $W^{-c}$ 后按两矢量夹角平均，得到单圈乘积。表 `integrals.T/J` 分别除以 $T_1,T_1^2$。对所有正指标额外验证 $\partial_k\cdot k$、独立 Schwinger 参量积分；并检查整个族的 $a,b$ 对称性。具体地，两个有质量参量 $u',v'$、无质量参量 $r'$ 的高斯行列式是 $u'v'+(u'+v')r'$。换元 $r=r'(u'+v')/(u'v')$、$s=u'+v'$、$x=u'/s$，分别得 $B(c,d/2-c)$、$\Gamma(a+b+c-d)$、$B(a+c-d/2,b+c-d/2)$，总因子 $(-1)^{a+b+c}/[\Gamma(a)\Gamma(b)\Gamma(c)]$。在收敛维数 $d=5/2$ 另对生成的正指标样本直接对三个参数数值积分，与总导数约化比值的相对误差小于 $10^{-25}$。

单圈主积分经 Wick 旋转后在 $0<d/2<1$ 对 $-r^{d/2-1}/[(1+r)\Gamma(d/2)]$ 积分并解析延拓，含尺度为 $-e^{(\gamma_E-L)\epsilon}\Gamma(1-d/2)$。平方最多二阶极点，有限项需单圈到 $O(\epsilon^1)$；代码额外留到 $\epsilon^2$，并直接展开平方比对。质量反项乘一圈矩，保留该矩至 $\epsilon^1$。

## 反项、减除及独立割图

`assemble.wl` 以 FeynCalc 求 $\gamma^\rho(\not k+1)\gamma_\rho$ 的标量与矢量投影。费曼参数合并 $xX+(1-x)(k-p)^2$ 后 $k\to\ell+(1-x)p$，对数发散的二次分母留数为 1。积分后 $\Sigma/(a_s/\epsilon)$ 的矢量、标量留数为 $-1/3,4/3$，解逆传播子极点条件得 $(Z_2-1)/a_s=-1/(3\epsilon)$、$(Z_m-1)/a_s=-1/\epsilon$。守恒流无独立重整化，两个源的场因子与两根重线的场反项抵消。对每根重线分别微分分子和分母得到质量插入，验证其等于每个 $t^j$ 系数乘 $d-2-j$，纵向仍为零。

以 $3/(16\pi^2)$ 为单位，$a_s z$ 的裸图和与反项分别为

$$
\frac{512}{1215}-\frac{32}{15\epsilon}+\frac{64L}{15},\qquad
\frac{32}{15}+\frac{32}{15\epsilon}-\frac{32L}{15}.
$$

极点相消，余下对数满足由质量留数导出的 RG 条件。加性减除前常数为 $4/(3\epsilon)-4L/3+a_s[13/9+2/(3\epsilon)+4L/3]$，剩余极点局域。代码再加任意 `shiftPi`，直接检验减除前后对 $z$ 的导数相同。

树级两体割图另算 $\mathrm{tr}[\gamma_\mu(\not p_1+m)\gamma_\nu(\not p_2-m)]$，纵向为零。令 $s=q^2/m^2,\ \beta=\sqrt{1-4/s}$，用 $2\operatorname{Im} T=\int d\Phi_2\sum jj^*$ 及 $\int d\Phi_2=\beta/(8\pi)$ 得 $\rho=\operatorname{Im}\Pi/\pi=\beta(s+2)/(4\pi^2s)$（$s\ge4$，阈下为零）。Wolfram 独立积分 $(64\pi^2/3)\int_4^\infty\rho(s)\,ds/s^2$ 与单圈低能展开一致。
