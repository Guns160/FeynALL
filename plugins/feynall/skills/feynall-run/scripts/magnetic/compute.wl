$HistoryLength=0;FR$Parallel=False;
SetDirectory[DirectoryName[$InputFileName]];
Get["graphs.wl"]; Get["ibp.wl"];
check[name_,test_]:=If[TrueQ[test],AssociateTo[tests,name->True],Print["FAIL ",name," : ",test];Exit[1]];
tests=<||>; str[x_]:=ToString[InputForm[x]];
num[x_]:=ToString[NumberForm[N[x,36],31,NumberPadding->{"","0"},ExponentFunction->(Null&)]];
std[e_]:=Factor[e/.d->4-2 ep];
series[e_,n_:0]:=Collect[Normal[Series[e,{ep,0,n}]],ep,Factor];
(* Divide each integral by Gamma[1+ep]. *)
g[n_,r_]:=Piecewise[{{Pochhammer[1+r,n-1],n>=1}},1/Pochhammer[n+r,1-n]];
one[{a_,0,c_,0,0}]:=If[c<=0,0,(-1)^(a+c) g[a+c-2,ep] g[4-2 a-c,-2 ep]/(Gamma[c] g[4-a-c,-2 ep])];
eval1[e_]:=Factor[Total[KeyValueMap[one[#1] std[#2]&,toInt[e]]]/4];
fa=Import["count.json","RawJSON"];
phWords=Lookup[Select[Flatten[fa],#["traceEdges"]==0&],"word"];
check["FeynArts vs Wick",Sort[phWords]===Sort[selected]];
selected=phWords;
check["bubble/triangle multiplicity",And@@Table[Sort[Lookup[Select[Last[fa],#["loopFlavor"]===fl&],"traceEdges"]]==={2,3,3},{fl,{"ell","j"}}]];
check["finite-q projector",FullSimplify[Inverse[mat].mat]==IdentityMatrix[2]&&FreeQ[pauli,t]];
(* C reverses a closed line: C gamma^T C^-1=-gamma. Use three arbitrary vector polarizations and loop momenta in the trace. *)
triPol={vP,vN,mom[[3]]};triMom={mom[[4]],mom[[4]]+vP,mom[[4]]+vN};
triTrace[sgn_]:=Sum[Module[{word=Flatten[Table[If[MemberQ[set,i],{triPol[[i]],triMom[[i]]},{triPol[[i]]}],{i,3}],1]},
 x^(3-Length[set]) sgn^Length[set] tr[If[sgn==1,word,Reverse[word]]]],{set,Subsets[Range[3]]}];
check["C-odd triangle pair",Expand[triTrace[1]+triTrace[-1]]===0&&Expand[triTrace[1]]=!=0];
amp=proj /@ selected; self=selfGrad /@ se;
check["Breit average",FreeQ[amp,nk|nl|t]];
check["Ward, all self-energy cuts",And@@Table[Together[self[[i,2]]+Total[Pick[amp[[All,1]],(DeleteCases[#,0]===se[[i]]&/@ selected),True]] ]===0,{i,Length[se]}]];
ampM=proj[First[selected],mm]; selfM=selfGrad[First[se],mm];
check["Ward before mass expansion",Together[ampM[[1]]+selfM[[2]]]===0];
{f11,f21}=eval1/@First[amp];{dm,z2}={-1,1}(eval1/@First[self]);
{dmf1,dmf2}=eval1/@(D[ampM,mm]/.mm->1);
check["one loop OS charge",Together[f11+z2]===0];
Print["one loop ",{f11,f21,dm,z2,dmf1,dmf2}];
laporta[2,2];
mi[{0,0,0,1,1}]=mi[{0,0,1,1,0}]=tt;mi[{0,0,1,1,1}]=sun;mi[{1,1,0,0,1}]=bb;
eval2[row_]:=Collect[Total[KeyValueMap[mi[#1] #2&,lower[normalize[row]]]],{tt,sun,bb},Factor];
reduced=Map[eval2[toInt[#]]/16&,Rest[amp],{2}];
check["IBP complete",FreeQ[reduced,mi]];
(* Shift d -> d-2 in the Schwinger integrand via U=xy+yz+zx. *)
shift=eval2[Association[(Join[{0,0},#]->1)&/@Permutations[{1,2,2}]]];
sol=Factor[sun/.First[Solve[shift==low,sun]]];
Print["dim shift ",sol];
(* Cheng-Wu, z3=1, x+y=t, y/x=r. Difference kernel K(c) integrated in u=x. *)
klog[c_]:=PolyLog[2,1-c]-PolyLog[2,1-c/r];
weight[r_]:=2/(1-r^2);
inner=Log[r]^2/2-Log[r] Log[1+r]+3 klog[r/(1+r)]-2(klog[1]+klog[r]);
li=6 PolyLog[2,-r]+4 PolyLog[2,r]-Zeta[2];
logpart=-Log[r]^2/2+Log[r] (2 Log[1+r]+4 Log[1-r]);
check["sunset dilogarithm transformation",Max[Abs[Table[(inner-li-logpart)/.r->N[a,55],{a,{1/11,2/7,4/5}}]]]<10^-40];
j0=Integrate[-weight[r] Log[r],{r,0,1}];
(* Log moments; see derivation. *)
l2=Log[2]; li3half=7 Zeta[3]/8-Zeta[2] l2/2+l2^3/6;
w2=2 Zeta[3];u2=FullSimplify[w2-2 l2^3/3-2 l2 PolyLog[2,1/2]-2 li3half];
v2=(w2/2-u2-w2)/2;
amix=-Zeta[2] l2+li3half+(u2-l2^3/3)/2; bmix=amix-v2;
j1=Expand[-2 (1-1/8) Zeta[3]+6 u2-2 v2-4 w2+2 (amix-u2/2)+4(Zeta[3]+bmix)];
jnum=NIntegrate[Evaluate[weight[r] inner],{r,0,1},WorkingPrecision->56,AccuracyGoal->34,PrecisionGoal->34,MaxRecursion->30];
Print["sunset ",{j0,j1,jnum,N[j1,34]}];
check["lower-dimensional integral",Abs[jnum-j1]<10^-31];
ratB=-g[0,ep] g[1,-ep]^2/g[2,-2 ep] g[-1,2 ep] g[3,-4 ep]/g[3,-3 ep];
logG[r_]:=Sum[(-r)^i Zeta[i]/i,{i,2,4}];
Get["masters.wl"];
(* 先按本题约定除掉每圈的 Gamma，再由 IBP 递推保留精确有理分母。 *)
normalizedT=FullSimplify[FunctionExpand[series[First[loadMasters[ep,"faMass"]] Exp[-EulerGamma ep]/Gamma[1+ep],3]]];
resT=series[ep (1-ep) normalizedT,4];
vacPair=Factor[(resT/(ep (1-ep)))^2];
check["SubTropica + AMFlow vacuum",Together[vacPair-g[-1,ep]^2]===0];
independentMI={tt->vacPair,bb->series[ratB Exp[2 logG[-ep]+logG[2 ep]-logG[-2 ep]+logG[-4 ep]-logG[-3 ep]-logG[ep]],2],
 sun->series[std[sol]/.{tt->vacPair,low->-(j0+ep j1)},2]};
(* 两圈在壳主积分按同一约定逐圈转换，保留至 ep^2。 *)
{osBubble,osSun}=FullSimplify[FunctionExpand[series[# Exp[-2 EulerGamma ep]/Gamma[1+ep]^2,2]]]&/@loadMasters[ep,"faOS"];
check["SubTropica + AMFlow two-loop",FullSimplify[{osBubble,osSun}-({bb,sun}/.independentMI)]==={0,0}];
miRules={tt->vacPair,bb->osBubble,sun->osSun};
val[e_]:=series[std[e]/.miRules];
raw=val/@Total[reduced];
ct=series/@{z2 f11+dm dmf1,z2 f21+dm dmf2};
q2=Expand[raw[[2]]+ct[[2]]];
Print["raw ",raw," ct ",ct," photonic ",q2," ",N[q2,30]];
check["all photonic poles",FreeQ[q2,ep]];
Put[{amp,self,ampM,selfM,reduced,miRules,DownValues[red]},"reduction.m"];
Get["vp.wl"];
Get["assemble.wl"];
