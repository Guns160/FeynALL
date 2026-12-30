(* Independent constraints on the generated vacuum reduction. *)
allGraphs=Join[graphs,xiGraphs];
allRows=Flatten[Join[Lookup[allGraphs,"familiesG"],Lookup[allGraphs,"familiesL"]],2];
used=DeleteDuplicates[First/@allRows];
usedJ=Select[used,Length[#]==3&];usedT=Select[used,Length[#]==1&];
positive=Select[usedJ,Min[#]>0&];
zeroQ[f_] := And@@((With[{t=Together[#]},t===0||FullSimplify[t]===0]&)/@Flatten[{f}]);
residual[a_,b_,c_] := Total[Last[#] (jvac@@First[#])&/@terms[a,b,c,{1,0}]];
ibpResiduals=Factor[residual@@#]&/@positive;
check["independent derivative k.k", Length[positive]>0 && zeroQ[ibpResiduals]];
check["exchange symmetry",zeroQ[(jvac@@# - jvac@@(#[[{2,1,3}]]))&/@usedJ]];
(* Schwinger u,v for the massive lines, r for the massless one.
   Integrate r'=r(u+v)/(u v), then x=u/(u+v) and s=u+v.
   The result below is divided by (-Gamma[1-d/2])^2. *)
param[a_,b_,c_] := (-1)^(a+b+c) Gamma[dd/2-c] Gamma[a+b+c-dd] *
 Gamma[a+c-dd/2] Gamma[b+c-dd/2]/(Gamma[dd/2] Gamma[a] Gamma[b] Gamma[a+b+2c-dd] Gamma[1-dd/2]^2);
paramResiduals=(Factor[FunctionExpand[param@@#] - jvac@@#]&/@positive);
check["Schwinger formula",zeroQ[paramResiduals]];
(* Direct quadrature of Schwinger parameters in a convergent dimension.
   Pick off one generated integral; d=5/2 lies strictly in the UV/IR strip. *)
probe=First@SortBy[positive,Total];
quad[a_,b_,c_,dim_] := Module[{h=dim/2,ni},
 ni[expr_,range_]:=NIntegrate[expr,Evaluate[range],WorkingPrecision->52,AccuracyGoal->32, PrecisionGoal->32,MaxRecursion->36,Method->"DoubleExponential"];
 (-1)^(a+b+c) ni[r^(c-1)/(1+r)^h,{r,0,Infinity}]*ni[t^(a+b+c-dim-1) Exp[-t],{t,0,Infinity}]*
 ni[z^(a+c-h-1)(1-z)^(b+c-h-1),{z,0,1}]/(Gamma[a]Gamma[b]Gamma[c]Gamma[1-h]^2)];
probeIntegral=quad@@Append[probe,5/2];
probeReduced=N[(jvac@@probe)/.dd->5/2,40];
check["quadrature", Abs[probeIntegral/probeReduced-1]<10^-25];
(* Derive the master by Wick rotation and radial integration in 0<d<2. *)
radial=Integrate[r^(dhalf-1)/(1+r),{r,0,Infinity},Assumptions->0<dhalf<1];
master=FullSimplify[-radial/Gamma[dhalf],Assumptions->0<dhalf<1];
check["radial integral",FullSimplify[master==-Gamma[1-dhalf],Assumptions->0<dhalf<1]];
masterMS=Exp[(EulerGamma-ll) ep] (master/.dhalf->2-ep);
series[f_,n_:0] := Expand[Normal@Series[f,{ep,0,n}]];
Get["masters.wl"];
t1=series[Exp[-ll ep] First[loadMasters[ep,"faMass"]],2];
(* 复原真空约化中提取的 T^2，由连通主积分 J111 反解。 *)
t2=series[Exp[-2 ll ep] First[loadMasters[ep,"faVac"]]/(jvac[1,1,1]/.dd->4-2 ep)];
check["SubTropica + AMFlow two-loop",zeroQ[t2-series[t1^2]]];
check["SubTropica + AMFlow vacuum",zeroQ[t1-series[masterMS,2]]];
check["master depth",zeroQ[t2-series[masterMS^2]]];
Print["masters ",str[{t1,t2}]];
(* Disentangle orders; odd powers vanish by parity. *)
sumKey[list_,key_] := Factor/@Total[Lookup[list,key]];
lo=Pick[graphs,Length/@words,2];nlo=Pick[graphs,Length/@words,4];
long={sumKey[lo,"L"],sumKey[nlo,"L"]};
proj={sumKey[lo,"P"],sumKey[nlo,"P"]};
check["Ward through tensor q^4",zeroQ[long] && !zeroQ[Lookup[nlo,"L"]]];
xiSums=sumKey[xiGraphs,#]&/@{"G","L"};
check["general gauge propagator",zeroQ[xiSums] && !zeroQ[Lookup[xiGraphs,"G"]]];
check["no tensor constant",zeroQ[proj[[All,1]]]];
check["two leg insertions",Length[Select[words,!FreeQ[Partition[#,2,1],{g,g}]&]]==2 &&
 SameQ@@Lookup[Pick[graphs,(!FreeQ[Partition[#,2,1],{g,g}]&/@words)],"P"]];
(* Derive MS quark counterterms in Feynman gauge. Combine x*(k^2-1)
   +(1-x)*(k-p)^2 and shift k->l+(1-x)*p. The logarithmic residue of
   1/(l^2-Delta)^2 is independent of Delta. *)
sigmaN=GAD[rho].(GSD[kk]+1).GAD[rho];
sigmaS=(DiracSimplify[DiracTrace[sigmaN]]/4)/.D->dd;
sigmaV=Cancel[(ExpandScalarProduct[DiracSimplify[DiracTrace[GSD[pp].sigmaN]]]/.FCI[SPD[pp,kk]]->(1-xpar)psq)/ (4 psq)]/.D->dd;
residue=Limit[ep Gamma[ep] Exp[EulerGamma ep] delta^(-ep),ep->0,Assumptions->delta>0];
{uvV,uvS}=cf residue/4 Integrate[({sigmaV,sigmaS}/.dd->4),{xpar,0,1}];
ctValues=First@Solve[{dz2-uvV==0,-dz2-dzm-uvS==0},{dz2,dzm}];
zm=(dzm/.ctValues)/ep;z2=(dz2/.ctValues)/ep;
check["conserved-current Z2 factor counting", zeroQ[2 z2 - Length[First[words]] z2]];
(* Explicit m*d/dm insertions (at unit mass): differentiate numerators
   and both propagators before expansion, not only the variable z. *)
ctInsert[p_] := Module[{w=First@Select[words,Length[#]==2&],num,dnum,r,pr,ds,termsCT},
 num=projectTrace[w,p];r=route[w];
 dnum=Total@Table[Cancel[(ExpandScalarProduct[DiracSimplify[DiracTrace[Dot@@Delete[List@@chain[w,p],2 i]]]]/.spRules)/If[p==="G",1,tt^2]],{i,2}];
 pr=propSeries[w,4];ds=2 convolve[pr,Total[prop[#,4]&/@r]];
 termsCT=convolve[PadRight[CoefficientList[dnum,tt],5],pr]+convolve[PadRight[CoefficientList[num,tt],5],ds];
 Last[reduce[angular[#],1]]&/@termsCT];
ctG=ctInsert["G"];ctL=ctInsert["L"];
ctP=Factor/@((ctG-ctL) phase[First@Select[words,Length[#]==2&]]/(1-dd));
check["mass insertion Ward",zeroQ[ctL]];
check["mass insertion vs scaling",zeroQ[ctP-proj[[1]] (dd-2-Range[0,4])]];
(* Row n=0 is the contact term, n=1 the first moment. Powers 4^n
   convert (q^2/m^2)^n to z^n. All coefficients in units Nc/(16 pi^2). *)
coeff[n_] := Module[{a,b,h,tree,bare,ct,total},
 {a,b}=4^n proj[[All,2 n+3]]/.dd->4-2 ep; h=4^n ctP[[2 n+3]]/.dd->4-2 ep;
 tree=series[a t1,1];bare=series[b t2];ct=series[h t1 zm];total=Expand[bare+ct];
 {tree,bare,ct,total}];
{constant,moment}=coeff/@{0,1};
check["finite first moment",PolynomialQ[series[moment[[1]]],ep]&&PolynomialQ[moment[[4]],ep]];
check["contact pole locality",FreeQ[Coefficient[ep constant[[4]]//Expand,ep,0],ll]&&PolynomialQ[Expand[ep constant[[4]]],ep]];
full=series[constant[[1]]] + as constant[[4]] + shiftPi + zz (series[moment[[1]]]+as moment[[4]]);
subtracted=Expand[full-(full/.zz->0)];
check["subtraction",FreeQ[subtracted,shiftPi|ep] && zeroQ[D[full,zz]-D[subtracted,zz]] && (subtracted/.zz->0)===0];
check["mass RG",zeroQ[-D[moment[[4]],ll]-2 (ep zm) series[moment[[1]]]]];
Print["Pi(0), C1 ",str[{constant,moment}]];
(* Independent cut of the current correlator. q=p1+p2, p1^2=p2^2=1.
   dPhi2=v/(8 pi), 2 Im(T)=integral dPhi2 * spin sum. *)
cut[p_] := Module[{mu1=If[p==="G",GAD[mu],GSD[pa+pb]]},
 Factor[ExpandScalarProduct[DiracSimplify[DiracTrace[mu1.(GSD[pa]+1).mu1.(GSD[pb]-1)]]]/.
 {FCI[SPD[pa,pa]]->1,FCI[SPD[pb,pb]]->1,FCI[SPD[pa,pb]]->ss/2-1,D->4}]];
cutG=cut["G"];cutL=cut["L"];
rho=Factor[-nc cutG beta/(2 Pi 8 Pi 3 ss)];
cutSlope=16 Pi^2/nc 4 Integrate[Cancel[(rho/ss^2/.ss->4/(1-beta^2)) D[4/(1-beta^2),beta]],{beta,0,1}];
check["tree spectral moment",cutL===0 && zeroQ[cutSlope-series[moment[[1]]]]];
(* Save exact intermediate coefficients and reductions. *)
intermediate=Map[Function[gr,MapAt[str,gr,List/@{"G","L","P","familiesG","familiesL"}]],graphs];
tableT=Association[(str[#]->str[tad@@#])&/@usedT];
tableJ=Association[(str[#]->str[jvac@@#])&/@usedJ];
Export["reduction.json",<|"T"->tableT,"J"->tableJ,"allJIncludingAuxiliary"->reduction,"dKdotK"->str[ibpResiduals],"param"->str[paramResiduals]|>,"RawJSON"];
columns={"LO_through_ep","NLO_bare","NLO_mass_CT","NLO_sum"};
results=<|"C1"->str[D[subtracted,zz]],"LO"->str[series[moment[[1]]]],"NLO"->str[moment[[4]]],
 "conventions"->"as=alpha_s/pi; ll=ln(mbar(mu)^2/mu^2); zz=q^2/(4 mbar(mu)^2); Pi in Nc/(16 Pi^2); ep=(4-dd)/2",
 "model"->model,"connectedNonzero"->{Length[lo],Length[nlo]},"excludedConnected"->rejected,
 "xi_minus_one"-><|"G_L_sums"->str[xiSums],"G_by_graph"->str[Lookup[xiGraphs,"G"]],"L_by_graph"->str[Lookup[xiGraphs,"L"]]|>,
 "graphs"->intermediate,"longitudinal"->str[long],"projected"->str[proj],"wardBeforeTaylor"->str[wardByGraph],
 "integrals"-><|"T"->tableT,"J"->tableJ,"ibp_v=k-h"->str[ibp[{1,-1},ia,ib,ic]],
 "T1_MS"->str[masterMS],"T1_order2"->str[t1],"T1_squared_order0"->str[t2],
 "positive_checked"->Length[positive],"quadrature_at_dd=5/2"->str[{probe,probeIntegral,probeReduced}]|>,
 "selfEnergy"-><|"VS"->str[{sigmaV,sigmaS}],"residues"->str[{uvV,uvS}],"Z2minus1_over_as"->str[z2],"Zmminus1_over_as"->str[zm],"massInsertL"->str[ctL],"massInsertP"->str[ctP]|>,
 "Pi0_before_additive_subtraction"->AssociationThread[columns,str/@constant],"moment"->AssociationThread[columns,str/@moment],"subtracted"->str[subtracted],
 "cut"-><|"G"->str[cutG],"L"->str[cutL],"rho=ImPi/Pi"->str[rho],"C1"->str[cutSlope]|>,
 "checks"->checks,"tools"-><|"Wolfram"->$Version,"FeynCalc"->ToString[$FeynCalcVersion],"peakKernelBytes"->MaxMemoryUsed[],
 "substitutes"->"FeynArts and FeynCalc GLIs checked against independent Wick projections; dedicated WL total derivatives, SubTropica master, AMFlow cross-check and quadrature; Blade for the AMFlow vacuum families."|>,"unfinished"->{}|>;
Export["physics.json",results,"RawJSON"];
Print["checks: ",Length[checks]," / ",And@@Values[checks]];
