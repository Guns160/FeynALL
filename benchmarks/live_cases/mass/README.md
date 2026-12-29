# 第 1 题：单重味 QCD 极点到 MSbar 质量

在仓库根目录运行（本机需安装 Wolfram、FeynRules、FeynArts 和 FeynCalc）：

```bash
uv run --locked --project plugins/feynall/mcp_server python -IB plugins/feynall/skills/feynall-run/scripts/run.py mass
```

入口在打印的新目录下创建 `mass/`，从 `LiveModel.fr` 经 FeynRules 和 FeynArts 模板导出模型及一、两圈振幅。`input/insertions.json` 记录图号、有向图分类、对称因子和振幅摘要。专用 WL 程序按图重建被积式，并非直接积分 `.m` 振幅。通过本机 `submit_job → job_status → job_fetch_outputs` 串行运行，回收路径见 `jobs.json`。内部检查、校验和与图清单匹配后才写 `result.json`。不读取旧结果或参考答案。`diagrams.json`、`pivots.m`、`reduced.m` 和 `relations.json` 保留投影与约化证据。

`main.wl` 串起手写的模型/顶点和图 `graphs.wl`、精确消元 `reduce.wl`、积分与方案 `finish.wl`、交叉验证 `check.wl` 和输出 `export.wl`。没有套用生成模板或预置主积分表。FeynCalc 实际复算交叉图两个投影及颜色迹；未用外部 IBP、SubTropica 或 AMFlow。图算法只针对本题的开重线到四阶，不是任意 n 点生成器。

## 模型、振幅和投影

$D=\partial-ig_sT^aA^a$，$G^a=\partial A^a-\partial A^a+g_sf^{abc}A^bA^c$（前两项交换 Lorentz 指标）。展开 $-G^2/4-(\partial A)^2/(2\xi)-\bar c\partial D c+\bar Q(i\not D-m_0)Q+\sum\bar q i\not Dq$。度规 $+---$，$d=4-2e$，每个分母 $q^2-m^2+i0$。外线为同动量重夸克 $Q_j(p)\to Q_i(p)$，平凡颜色 $\delta_{ij}$ 除掉。内线为 $i(\not q+m)$、$-iP_{\mu\nu}(q)$、鬼线 $i$ 乘逆分母，其中 $P=g+hqq/q^2,\ h=\xi-1$。夸克顶角 $ig_sT^a\gamma_\mu$，全入三胶子顶角 $g_sf^{abc}V$，$V_{abc}=g_{ab}(q_a-q_b)_c+\text{cyclic}$（此处下标记腿），鬼顶角取导数作用于反鬼的动量，四胶子来自 $-g_s^2(fAA)^2/4$；此处其两腿自收缩仅有无标度积分。闭鬼、闭夸克各有负号。

以 $-i\Sigma$ 为 1PI，逆传播子为 $\not p-m_0-\Sigma$。每圈 $d^dq/(2\pi)^d=i e^{-\gamma_E e}(4\pi)^{-d/2}[e^{\gamma_E e}d^dq/(i\pi^{d/2})]$；裸耦合平方含 $\mu^{2e}(e^{\gamma_E}/4\pi)^e Z_\alpha$，故剥掉相位、以 $M$ 缩放动量和自能后每圈为 $a_4 e^{eL}$，$a_4=\alpha_s/(4\pi)$、$L=\ln(\mu^2/M^2)$。费曼规则相位、闭环符号和色因子已合入图权。$\Sigma/M=S+\not p V/M$；在 $p^2=M^2$ 用 $\mathrm{Tr}(\Sigma)/(4M),\mathrm{Tr}(\not p\Sigma)/(4M^2)$，单位迹 4。下文 $M=1$。

图生成按有序开线、闭线种类、胶子腿配对进行。`graphs.vertices` 为顶点槽，`valences` 从槽长减二计耦合阶；闭合一腿子图无不变伴随向量，单顶点开线为桥；不计真空断块。开线四顶点三种配对去掉 (12)(34) 的 1PR；再去掉四胶子无标度 tadpole。剩余 **一圈 1 图、两圈 7 图**（轻味以权重计）。`graphs.projections` 的每项是 `weight × SV / den`，即完整投影振幅，含纵向线带来的额外分母。未投影链按下列规则复原，$R(q)=\not q+1$，顶点从左到右读，相连指标用 $P$ 收缩：

- 一圈 (12)，$R(p+k)$；嵌套 (14)(23)，$R(p+k),R(p+k+l),R(p+k)$；交叉 (13)(24)，最后一段改为 $R(p+l)$。每段两端为 Dirac 顶角。色权 $C_F,C_F^2,C_F(C_F-C_A/2)$，由双重对易子 $[T^a,[T^a,T^b]]=C_AT^b$ 得出。
- 三胶子 Y：三顶角之间 $R(p+k),R(p+l)$；三条 $P$ 接全入 $V(k,l-k,-l)$。$f^{abc}T^aT^bT^c=iC_AC_F/2$，与规则相位合成 $-C_F C_A/2$。
- 一圈开线中胶子插泡，外张量 $g-kk/k^2$，乘泡的横向迹除 $d-1$。胶子泡为 $V(k,-l,l-k)V(k,-l,l-k)$ 内接两条 $P$，权 $C_F C_A/2$（含对称因子）；鬼泡 $l_\mu(l-k)_\nu$ 权 $-C_F C_A$。费米泡 $4[r_\mu s_\nu+s_\mu r_\nu+g_{\mu\nu}(m^2-r\cdot s)]$，轻味 $(r,s)=(-l,k-l)$、重味 $(p+l,p+l+k)$，权 $-C_F T_F$ 乘味数，$T_F=1/2$。胶子、鬼逐图保存的是横向贡献，单图并非都横向；另算 $kk/k^2$ 投影，无质量泡用 Beta 比值验证总纵向为零，重泡用 $v/w\mapsto x/w,w/v\mapsto x/v$ 的单 tadpole 平移并丢纯多项式。故两端纵向线可去掉。

## 积分与求值

`ii[f,{a,b,c,r,s}]` 表示按给定幂依次除以 $x=k^2,y=l^2,u=(p+k)^2-1,v=(p+l)^2-1,w$。F 族 $w=(k-l)^2$，H 族 $w=(p+k+l)^2-1$。O 为一圈 $(x,u)$。动量点积到五变量的替换由 Gram 矩阵给出。`tr` 将成对哑指标反对易后递归做迹。`reduce.wl` 从投影 Laurent 单项式收集目标，以 $\partial_{k,l}\cdot(t\prod D_j^{-a_j})$，$t=k,l,p$ 逐项微分生成稀疏方程。去掉无标度圈、按交换对称归并，以正幂线数、总绝对幂、分子次数分级，在 $\mathbb Q(d)$ 上消元。共 1926 行、1113 主元，54 个目标的显式关系见 `reduction.relations`；另以 $d=17/5$ 回代其 324 条导数。两重线独立平移给 tad 平方，三线余项按质量排列、环变量平移归类。主积分不是输入：先求叶再对其图形使用下述积分。

- O 族 Feynman 参数完成平方后，质量多项式为重线参数平方。除去 $e^{\gamma_E e}$ 得 $(-1)^{a+c}\Gamma(a+c-d/2)\Gamma(d-2a-c)/(\Gamma(c)\Gamma(d-a-c))$。`tad` 即 $a=0,c=1$。含两条无质量线的 sunrise `sun0` 先积无质量泡得 $\Gamma(e)B(1-e,1-e)(-k^2-i0)^{-e}$，再积外层得 $-\Gamma(2e-1)\Gamma(3-4e)/\Gamma(3-3e)$。两者另用 Gamma 原式高精度验算。
- 三重线 sunrise `sun3`：$U=ab+bc+ca,F=(a+b+c)U-abc=(a+b)(b+c)(c+a)$。降两维等于 Schwinger 被积式乘 $U$，即任选两条线各加一幂求和；两次加幂相位为正。由刚生成的 IBP 求该和，再反解原维数。降维后为 $-e^{2\gamma_E e}\Gamma(1+2e)\int U^{3e}/F^{1+2e}$（射影测度），前因子线性项为零。原维数系数最多有二重伪极点，反解时低维积分系数带一个 $e$，故需低维至一阶、`sun3` 至二阶、`tad` 至三阶；`sun0` 也保留至二阶。

### 低维对数矩的解析路线和独立数值路线

定 $a=1,b=x\le1,c=y\ge0$ 乘 2。令 $u=(y+x)/(1+y)$，测度 $dx\,du/[(1-x^2)u]$，$x<u<1$。零阶积 $-\ln x$；一阶对数为 $3\ln(1-x^2/u)+\ln u+\ln(1-u)-2\ln(1+x)-4\ln(1-x)$。积掉 $u$ 后为

$$
4[\mathrm{Li}_2(x)-\zeta_2]+6[\mathrm{Li}_2(-x)+\zeta_2/2]-\ln^2 x/2+(2l_++4l_-)\ln x,\quad l_\pm=\ln(1\pm x).
$$

`finish.wl` 的 `aMinus,aPlus,aMix` 分别为 $\int_0^1(l_-^2,l_+^2,l_-l_+)dx/x$。首项换 $t=1-x$ 展开几何级数；第二项 $t=1/(1+x)$ 后为 $\ln^3(2)/3+\int_{1/2}^1\ln^2t/(1-t)dt$，原点至半点部分展开即 `tailHalf`；混合项用 $l_++l_-=\ln(1-x^2)$。两个二重对数项对 $dx/(1-x^2)=d(l_+-l_-)/2$ 分部积分。`jMinusPlus` 是 $\int_0^1 \ln x\,l_-/(1+x)dx$，换 $t=1-x$ 展开 $1/(2-t)$，得到 $\sum_{n\ge1}2^{-n}[H_n/n^2-(\zeta_2-H_n^{(2)})/n]$。由 $\sum H_n z^n=-\ln(1-z)/(1-z)$、$\sum H_n^{(2)}z^n=\mathrm{Li}_2(z)/(1-z)$ 逐次积 $dz/z$ 即脚本中的表达式。分部积分给 `jPlusMinus=jMinusPlus+aMix`。只用通常的半点多对数恒等式，不使用任何物理系数。最终两矩为 $\pi^2/4,(21\zeta_3-6\pi^2\ln 2)/4$。

数值路线改用六个有序域 $a=1,b=x,c=xy$，Gauss–Legendre 直积求正则部分。$\ln x$ 项先积 $y$，在 $(1-x)/2$ 展开，利用 $\int_0^1(1-x)^j\ln x\,dx=-H_{j+1}/(j+1)$。62 点规则重建整数关系，85 点及更深级数留验，两矩与解析式绝对差均小于 $10^{-94}$。物理求值使用解析矩，不依赖重建猜测。

## 极点、反项和结果

$1=m_0/M+S+V$。裸一圈、两圈分别记 $B_1,B_2$（各为两投影之和，包含尺度）。固定 $p$ 对第一圈作 $m_0/M$ 导数 $B'_1$：重线分子标量求导，逆分母另加 $2/u$ 倍原式。由此 $Z_{OS,1}=-B_1$，$Z_{OS,2}=-B_2-Z_{OS,1}B'_1+\beta_0 B_1/e$；第二项即低阶迭代，不再把 1PR 重算。外场乘子不移动零点，规范参数反项乘一圈规范导数为零。

$Z_\alpha=1-a_4\beta_0/e$。胶子场残数取横向泡紫外项（重味在 UV 取无质量）；鬼场从 $rP(k)(r-k)/(k-r)^2$ 展开到 $r^2$，用 $(r\cdot k)^2/k^2\to r^2/d$；鬼顶角两三角图提外反鬼动量后分别留纵、横向角平均，色因子 $-C_A/2$。由 $Z_\alpha=Z_{ccA}^2/(Z_c^2Z_A)$ 得 $\beta_0$。由 $Z_{OS}=Z_{MS} z_m$ 递归取纯极点（第二阶先扣除 $Z_{MS,1}(Z_{OS,1}-Z_{MS,1})$）；保留一圈到 $e^1$ 再相除。`bare.SV1,SV2` 和 `renormalization` 列全部裸投影、反项及迭代项。独立检查包括任意 $d$ 各色 $\partial_h(B_1,B'_1,B_2)=0$、局域纯极点、二重极点关系、由单极点构造的质量 RGE 以及投影分开展开再求和。

令 $a=\alpha_s^{(n_l+1)}(\mu)/\pi$，$C_F=(N_c^2-1)/(2N_c), C_A=N_c$。`result.c2_by_color` 与 `result.points` 给出程序输出。整理为 $z_m=1-aC_F(1+3L/4)+a^2 C_F(C_F f+C_A g+T_F n_l q+T_F Q)$，其中

$$
\begin{aligned}
f&=7/128+21L/32+9L^2/32-5\pi^2/16+\pi^2\ln 2/2-3\zeta_3/4,\\
g&=-1111/384-185L/96-11L^2/32+\pi^2/12-\pi^2\ln 2/4+3\zeta_3/8,\\
q&=71/96+13L/24+L^2/8+\pi^2/12,\\
Q&=143/96+13L/24+L^2/8-\pi^2/6.
\end{aligned}
$$

| $N_c=3$, $n_l$ | $\mu/M$ | $a^0$ | $a^1$ | $a^2$ |
|---:|---:|---:|---:|---:|
|3|1|1|−1.33333333333333333333|−11.20818441230575144944|
|3|2|1|−2.71962769445322395217|−19.31541636650351921834|
|4|1|1|−1.33333333333333333333|−10.16681750113412041506|
|4|2|1|−2.71962769445322395217|−17.61329215362141609671|
