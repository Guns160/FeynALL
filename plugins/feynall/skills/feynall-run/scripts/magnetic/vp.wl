(* Closed flavor from the generated FC contraction. Strip -e^2/(4 pi)^(d/2). *)
metrics=Get["metrics.m"];
check["FC transversality",metrics[[2]]===0&&FreeQ[metrics,Pair]];
bw=Factor[First[metrics]/(4 (d-1) s)];
z3=-Integrate[bw,{z,0,1}] x^(-2 ep)/ep;
polar= bw Log[1+z (1-z) qq/x^2];
check["Thomson subtraction",(polar/.qq->0)===0];
rho=Factor[Integrate[bw,{z,(1-v)/2,(1+v)/2}]];
measure=Factor[2 v rho/(1-v^2)];
(* On-shell contraction of the k_mu k_nu term cancels both fermion lines.
   Hence only F1 has the corresponding longitudinal subtraction. *)
num1=Factor[(da dc^2 First[amp])/.{da->kk,dc->kk+2 pk}];
shifted=Map[Function[e,Expand[e/.{kk->rr-2 y rk+y^2,pk->rk-y}]/.{rk^2->rr/d,rk->0}],num1];
coef=Factor[Coefficient[shifted,rr]]; regular=Factor[shifted/.rr->0];
check["no Pauli UV tensor",coef[[2]]===0];
delta=y^2+(1-y)s;
kern=Factor[-y (regular[[2]]/.d->4)/(4 delta)];
check["massless spectral kernel",Together[Integrate[Cancel[kern/.s->0],{y,0,1}]-(f21/.ep->0)]===0];
(* transverse F1 subtract its s^(-ep) asymptote before taking d=4 *)
high=Factor[std[d coef[[1]]]/(8 ep (1-ep)(2-ep))-1/(4 ep (1-ep))];
highInt=series[high 2 Beta[2+ep,2+ep] Sin[Pi ep]/(Pi ep) Beta[2 ep,1-ep] Exp[-4 ep lx]]/.lx->Log[x];
rem1=Together[-y (regular[[1]]/.d->4)/(4 delta)+(y^2-1)/4 (D[delta,y]/delta+1/(1-y))];
(* integral of 1/(y^2-s y+s) on [0,1] *)
inv[a_?NumericQ]:=Which[a==4,1/2,a<4,2 ArcTan[Sqrt[(4-a)/a]]/Sqrt[a(4-a)],True,2 ArcTanh[Sqrt[(a-4)/a]]/Sqrt[a(a-4)]];
yint[f_]:=Module[{p0,u0,u1,res},
 {p0,res}=PolynomialQuotientRemainder[Cancel[f delta],delta,y];
 u1=Coefficient[res,y];u0=(res/.y->0)+s u1/2;
 Integrate[p0,{y,0,1}]-u1 Log[s]/2+u0 inv[s]];
ks=yint[kern];rs=yint[rem1];
(* Independent spacelike route: integrate the log bubble by parts, reducing to a rational denominator. *)
pp0=Integrate[bw,z];
pInt=Factor[-(pp0-(pp0/.z->1/2)) D[Log[1+4 z(1-z)/(b^2-1)],z]];
{pol,tail}=PolynomialQuotientRemainder[Cancel[(b^2-u^2) (pInt/.z->(1-u)/2)],b^2-u^2,u];
check["bubble parity",FreeQ[tail,u]];
polint=Integrate[pol,{u,0,1}]+tail ArcTanh[1/b]/b;
spacelike=Factor[kern/.s->0] polint;
eqCut=Integrate[Expand[spacelike/.{ArcTanh[1/b]->-Log[1-y]/2}/.b->(2-y)/y],{y,q,1},Assumptions->0<q<1];
eq=Limit[eqCut,q->0,Direction->"FromAbove"];
heavy=Integrate[bw z(1-z),{z,0,1}] Integrate[Cancel[(kern/.s->0) y^2/(1-y)],{y,0,1}];
Print["kernels ",{bw,measure,ks,rs,highInt,polint,eq,heavy}];
ni[f_,u_]:=NIntegrate[Evaluate[f],{u,0,1},WorkingPrecision->72,PrecisionGoal->31,AccuracyGoal->34,MaxRecursion->32,Method->{"GlobalAdaptive","SymbolicProcessing"->0}];
(* Analytic large-s series prevent loss of precision from s^2 Log[s] cancellation. *)
invSer=Normal[Series[tau (ls+2 Log[(1+Sqrt[1-4 tau])/2])/Sqrt[1-4 tau],{tau,0,44}]];
far[ker_]:=Collect[Normal[Series[ker/.{inv[s]->invSer,Log[s]->ls,s->1/tau},{tau,0,39}]],tau,Together];
km=far[ks];rm=far[rs];
check["large s analytic tails",And@@(FreeQ[#,tau^_?Negative]&/@{km,rm})&&((km+rm)/.tau->0)===0];
safe[ker_,asym_,a_?NumericQ]:=If[a>100,asym/.{tau->1/a,ls->Log[a]},ker/.s->a];
eu[a_]:=ni[4 u^3 (spacelike/.b->Sqrt[1+4 a^2 (1-y)/y^2]/.y->1-u^4),u];
spec[f_,a_]:=ni[4 u^3 (measure safe[f,If[f===ks,km,rm],4 a^2/(1-v^2)]/.v->1-u^4),u];
check["Euclidean bubble vs direct log",Abs[(polint/.b->Sqrt[1+4/7])-ni[polar/.{qq->7,x->1},z]]<10^-29];
check["F1 remainder vs log",Abs[(rs/.s->5)-ni[-y (regular[[1]]/.d->4)/(4 (delta/.s->5))-y/2 Log[(delta/.s->5)/(5 (1-y))],y]]<10^-28];
check["spectral kernel branches",Max[Abs[Table[(ks/.s->a)-ni[kern/.s->a,y],{a,{1,4,11}}]]]<10^-29];
vpData=Table[Module[{e=eu[a],p=spec[ks,a],f=spec[rs,a],ct1,ct2},
 Print["point ",{a,e,p,f}];
 check["two integrations x="<>str[a],Abs[e-p]<10^-27];
 If[a==1,check["equal mass limit",Abs[e-eq]<10^-27]];
 {ct1,ct2}=({series[-z3 f11],series[-z3 f21]}/.x->a);
 <|"x"->str[a],"VP_Euclidean"->num[e],"VP_spectral"->num[p],"F1_spectral_remainder"->num[f],
 "F1_after_Z3"->str[highInt/.x->a]<>" + ("<>num[f]<>")", "minus_Z3_times_F1_F2"->(str/@{ct1,ct2}),
 "F2_bare"->str[-ct2]<>" + "<>num[e],"two_loop_total"->num[q2+eq+e]|>],{a,{2/5,1,5/2}}];
large=Table[{a,a^2 eu[a]},{a,{10,100,1000}}];
check["heavy limit",Abs[Last[large][[2]]-heavy]<1/100000&&OrderedQ[large[[All,2]]]];
