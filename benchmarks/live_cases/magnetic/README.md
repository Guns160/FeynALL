# 第 3 题：两味 QED 的 OS 磁矩

在仓库根目录运行（本机需安装 Wolfram、FeynRules、FeynArts 和 FeynCalc）：

```bash
uv run --locked --project plugins/feynall/mcp_server python -IB plugins/feynall/skills/feynall-run/scripts/run.py magnetic
```

入口在打印的新目录下创建 `magnetic/`，从 `LiveModel.fr` 经 FeynRules 和 FeynArts 模板导出模型及一、两圈振幅。`input/insertions.json` 记录图号、有向图分类、对称因子和振幅摘要。专用 WL 程序按图重建被积式，并非直接积分 `.m` 振幅。通过本机 `submit_job → job_status → job_fetch_outputs` 串行运行，回收路径见 `jobs.json`。内部检查、校验和与图清单匹配后才写 `result.json`。不读取旧结果或参考答案。先运行 `fc.wl`，再把 `metrics.m` 和分图记录传给 `compute.wl`。`reduction.m` 保存投影、逐图约化、主积分和主元关系。

## 结果及范围

对 $x=m_j/m_\ell>0$，令 $a=\alpha_{\rm Th}/\pi$。得到

$$
 a_\ell=\frac a2+a^2\left[\frac{197}{144}+\frac{\pi^2}{12}-\frac{\pi^2}{2}\log 2+\frac34\zeta(3)+V(x)\right]+O(a^3),
$$

$$
 V(x)=\int_0^1dy\int_0^1dz\,2(1-y)z(1-z)\log\left(1+\frac{y^2 z(1-z)}{(1-y)x^2}\right).
$$

质量函数给出收敛实积分而非分支依赖的通用多对数式。方括号中常数含一次 $V(1)$；$x=1$ 时仍加另一份。两条积分路径分别得到下列值（20 位有效数字；更长数串与总系数在 result.json）：

| $x$ | $V(x)$ |
|---|---:|
| $2/5$ | 0.059654142995874507521 |
| $1$ | 0.015687421859102682611 |
| $5/2$ | 0.0031713023072637853279 |

## 规则、构图和投影

度规 $+---$，$d=4-2\epsilon$，Feynman 规范，所有分母写作 $D(k,m) = k^2 - m^2 + i0$。由 $-e A_\mu\sum_f\bar f\gamma^\mu f$ 得两个对角 $-ie\gamma^\mu$，光子 $-ig_{\mu\nu}/D$，费米子 $i(\not k+m)/D$，闭环额外负号，色因子 1。FeynRules 模板同时验证相互作用减其厄米共轭无顶点。剥去外部 $-ie$，取质量单位 $m_\ell=1$。每圈从 $\mu^{2\epsilon}d^dk/(2\pi)^d$ 到 $d^dk/[i\pi^{d/2}\Gamma(1+\epsilon)]$ 乘 $i\mu^{2\epsilon}\Gamma(1+\epsilon)/(4\pi)^{d/2}$，另按齐次次数还原质量；一根光子弦的 $-ie^2$ 与此相乘，剥去 $a\Gamma(1+\epsilon)(4\pi\mu^2/m_\ell^2)^\epsilon$ 后剩 $1/4$。不另加 $e^{\gamma_E\epsilon}$。同圈阶反项保留相同公因子，极点消尽后方取四维。

FeynArts 模板插入 $\ell+\gamma\to\ell$，只取 1PI，外腿由 OS 留数处理。实际 1 和 12 张图。光子洛伦兹指标按度规收缩配成弦，沿入射到出射的有向链读，探针记 0，内部光子首次出现顺序标 1、2。`graphs.wl` 独立枚举探针位置与其余顶点完美配对，去掉存在不跨弦的电子割线的 1PR；剩余词与生成的振幅逐个匹配，再用 **生成出的词** 重路由。两圈 6 张开链图（嵌套和交叉各 3 个插入位置），两张真空极化图，两味各一对方向相反的三光子环（反转费米动量和迹序，奇数矢量顶点变号，成对为零）。固定外线及有向费米链后弦无额外对称因子。result.json 记录原图号、剔除词及逐图系数。这套词算法只适用于矢量 QED，非通用振幅转换器。

取 $p^2=1,n^2=-1,pn=0$，$p_\pm=Ep\pm tn/2$，$E=\sqrt{1+t^2/4}$。令 $T(X)=\mathrm{Tr}[(\not p_++1)\Gamma^\mu(\not p_-+1)X_\mu]/4$。行取 $X=\gamma,p$，列取 $\gamma^\mu,\gamma^\mu-Ep^\mu$（Gordon）。代码以 Clifford 反对易递推实际计算矩阵 $M$，行列式 $(d-2)t^2 E^3$。先构造 $T(\gamma)-M_{11}T(p)/M_{21}$，其 $t^2$ 项除以 $(2-d)/2$ 即 $F_2(0)$，$F_1(0)=T(p)|_0/2$。常数项逐图为零，所以分母只需展开到一阶；用 $(nk)(nl)\to[(pk)(pl)-kl]/(d-1)$ 等消去方向。外部自旋和已含在迹内，归一化由两列同一迹约定固定。

## 光子弦的积分计算

经过第一个/第二个端点时开/关 $k,l$，内部费米动量为 $p_\pm$ 加当前开启的弦动量。零转移族为 $k^2,l^2,(p+k)^2-1,(p+l)^2-1,(p+k+l)^2-1$。一圈保留第 1、3 线，幂 $A,C$；合并后有效质量平方是费米参数的平方，积分为

$$
 I(A,C)=\frac{(-1)^{A+C}\Gamma(A+C-d/2)\Gamma(d-2A-C)}{\Gamma(1+\epsilon)\Gamma(C)\Gamma(d-A-C)}.
$$

$C\le0$ 无标度，$A\le0$ 用解析延拓。`ibp.wl` 对每个种子生成 $\partial_{k,l}\cdot(k,l,p)$ 六个总导数：散度项加 $-a_i v\cdot\partial D_i/D_i$，用五分母线性解标量积。去掉自由无标度子圈，交换 $k,l$，按正指标个数、绝对幂和、总幂、字典序在有理函数域消元。附点和分子各至 2，472 个种子、1361 主元，所有种子回代，三个可分离扇区对照直接 Beta 积。仅宣称覆盖本题目标，未把无关高阶自由列当作物理 master。

* `tt`：00011 与 00110 平移后同为 $[-\Gamma(1-d/2)/\Gamma(1+\epsilon)]^2$。
* `bb`：11001，固定 $k+l$ 先做无质量泡，再用上式的连续幂版本（对 $-k^2$ 定义非整数幂）。得 $-\Gamma(\epsilon)\Gamma(1-\epsilon)^2\Gamma(-1+2\epsilon)\Gamma(3-4\epsilon)/[\Gamma(2-2\epsilon)\Gamma(3-3\epsilon)\Gamma(1+\epsilon)^2]$。按 $\log\Gamma$ 展开并和直接 Series 逐阶核对。最低需要到一阶，实际到二阶。
* `sun`：00111，需到二阶。在 Schwinger 参数中降两维等同乘 $U=ab+bc+ca$，故低维积分为末三线 122、212、221 之和。实际约化并解出 sun；低维项系数正比 $d-4$，故低维只需到一阶。两维均除以 $\Gamma(1+\epsilon)^2$。

低维取 $c=1$，$F=(a+b)(b+1)(a+1)$，积分为 $-\Gamma(1+2\epsilon)\int da\,db\ U^{3\epsilon}/[\Gamma(1+\epsilon)^2 F^{1+2\epsilon}]$。对称折半，$b=ra$，$0<r<1$。用 $da/(1+a)-r\,da/(1+ra)$ 积掉 $a$，对 $1,\log a,\log(1+ca)$ 的矩分别为 $-\log r,\log^2 r/2,\operatorname{Li}_2(1-c)-\operatorname{Li}_2(1-c/r)$（末式可先对 $c$ 求导）。剩权 $2/(1-r^2)$。一阶的多对数部分化成 $6\operatorname{Li}_2(-r)+4\operatorname{Li}_2(r)-\zeta(2)$ 后分部积分。令 $u=\log(1+r),w=\log(1-r)$，以 $dr/r$ 积 $u^2,w^2,uw$；先用 $r/(1+r)$ 代换，后用 $(u+w)^2=\log^2(1-r^2)$。混合矩 $\int\log r\,u\,dr/(1-r)$ 令 $t=1-r$ 展开 $\log(1-t/2)$ 得 $-\zeta(2)\log2+\operatorname{Li}_3(1/2)+\frac12\int_0^{1/2}\log^2(1-t)dt/t$；另一矩对 $uw$ 分部积分得到。`compute.wl` 以此组合，另对未化简的一阶参数核高精度积分，核对至 $10^{-31}$。全部 master 和约化系数见 JSON。

## OS 反项和两味泡

外线自能将动量取 $(1+h)p$，投影 $(1+\not p)/4$。负的在壳值给 $\delta m/m$，一次导数给 $Z_2^{(1)}$。裸顶点按 $Z_2\Gamma_0(m_0,a_0)$ 展开，$a_0\propto a/Z_3$，故两圈低阶反项为 $Z_2^{(1)} F_i^{(1)}+\delta m\partial_{m_{\rm int}}F_i^{(1)}-Z_3^{(1)}F_i^{(1)}$。质量插入同时微分内部两条线的分子与分母，外线质量固定。纯树级二阶场反项只进 $F_1$，来自两圈自能导数、质量导数及一次导数的平方。每条自能线插入探针之和与负导数逐被积式相等，另独立约化该导数。光子弦裸 $F_2$ 的 $9/(8\epsilon)$ 与反项 $-9/(8\epsilon)-15/4$ 抵消，$F_1$ 的双、单极点和有限修正也消失。二阶质量重定义不作用于无内部质量的树。$j$ 的裸质量在两圈才出现，此处直接取极点质量，差别在三圈。

`fc.wl` 合并闭圈线 $l^2-x^2,(l+k)^2-x^2$，移 $l=L-zk$，用 $L^2\to d[x^2-z(1-z)k^2]/(d-2)$（总导数，分母平方）。两次收缩实际给 $8(d-1)k^2 z(1-z)$ 与零。闭圈负号给每味 $Z_3^{(1)}=-x^{-2\epsilon}/(3\epsilon)$。减零点后得到上述对数。另一条计算取负虚部不连续区 $z\in[(1-v)/2,(1+v)/2]$，$s=4x^2/(1-v^2)$，权 $ds/s$ 乘该区内 $2z(1-z)$ 积分。对投影后的单圈加谱质量，移 $k=L-yp$，$\Delta=y^2+s(1-y)$，Pauli 的 $L^2$ 系数自动消失，得 $K=y^2(1-y)/\Delta$。先做 $y$ 有理积、后积 $v$，与先做欧氏 $z$ 对数积、后积 $y$ 独立比较。$s>100$ 时用 $1/s$ 解析展开至 39 阶避免相消。等质量用 $\sqrt{1+4(1-y)/y^2}=(2-y)/y$ 保留端点截断积分再取极限。重味用 $\log(1+w)\le w$ 控制后取极限，$x^2V(x)\to1/45$，另验 10、100、1000。

纵向 $k_\mu k_\nu/k^2$ 消去两条电子线，仅影响 $F_1$；自能纵向导数实算为其负。横向亦由单圈割线等式对任意光子权成立。电荷减除后 $F_1$ 谱积分先减高能 $H s^{-\epsilon}$，$H$ 由 $L^2$ 系数和纵向项求出。交换 $s,z$ 积分，令 $t=x^2/[sz(1-z)]$，高能项乘 $2B(2+\epsilon,2+\epsilon)B(2\epsilon,1-\epsilon)\sin(\pi\epsilon)x^{-4\epsilon}/(\pi\epsilon)$；余项四维收敛，见 vp.wl，`inv[s]` 代表 $\int_0^1dy/\Delta$。该项连同极点逐味被泡自能导数抵消，故 $F_1(0)=1+0a+0a^2$。这里电荷检验用同一谱权下的 Ward 恒等式，未另作无关的离壳两圈自能。未请求或使用通用闭式拟合。
