(* All checks operate on computed amplitudes, before any Ward simplification. *)
str[a_]:=ToString[a,InputForm];
flatZero[a_]:=AllTrue[Flatten[{a}],Cancel[#]===0&];
matStrings[a_]:=Map[str,a,{2}];
coeffs[a_] := str/@a;
project[mat_] := Map[Factor,Rest[(mat[[1]]-mat[[3]]-mat[[4]])/(dim-2)] {1,2,4}];
(* Reduced tensor basis: divide out -i Nc 2 alpha Qt^2/(3 Pi vev).
   Each loop has i/(4 Pi)^(d/2); the extra gluon supplies -i. *)
unit=2 (ee^2/(4 Pi))/(3 Pi);
loWeight=Cancel[(ee^2/(4 Pi)^2)/unit];
qcdWeight=Cancel[cf (gs^2/(4 Pi)^2)/(gs^2/(4 Pi^2))];
(* Raw Gamma(ep) is restored via Gamma(1+ep)/ep. Factor common MSbar scale. *)
Get["masters.wl"];
scale=Normal[Series[Exp[logR ep] ep Last[loadMasters[ep,"faMass"]],{ep,0,2}]]//Expand;
scaleResidual=Expand[scale-Normal[Series[Exp[(EulerGamma+logR) ep] Gamma[1+ep],{ep,0,2}]]];
(* sun[1,1,1] 已剥掉 Gamma(ep)^2；用连通两圈真空积分恢复它。 *)
scale2=Expand[Normal[Series[Exp[2 logR ep] ep^2 First[loadMasters[ep,"faVac"]]/(sun[1,1,1]/.dim->4-2 ep),{ep,0,2}]]];
reg[a_] := Map[Factor,a /. dim->4-2 ep];
yuk=summed[[1]];
mass=Map[Factor,Total[Values[insertions]],{2}];
ctSum=Map[Factor,mass+yuk,{2}];
(* Separate the two types of CT even when their leading poles cancel. *)
lo=loWeight reg[project[yuk]]/ep;
two=loWeight qcdWeight reg[project[summed[[2]]]]/ep^2;
zOs=-qcdWeight osInt/ep;
ctY=lo zOs; ctM=loWeight reg[project[mass]] zOs/ep;
ct=ctY+ctM;
ren=Map[Factor,two+ct];
orders[arr_,power_,hi_]:=Association@Table[ToString[i]->Map[Factor,SeriesCoefficient[If[power==2,scale2,scale] #,{ep,0,i}]&/@arr],{i,-power,hi}];
laurent=<|"triangle"->orders[lo,1,1],"exchange"->orders[two,2,0],
 "YukawaCT"->orders[ctY,2,0],"massCT"->orders[ctM,2,0],"CT"->orders[ct,2,0],"renormalizedQCD"->orders[ren,2,0]|>;
form=Map[(#. {1,tau,tau^2})&,{laurent["triangle"]["0"],laurent["renormalizedQCD"]["0"]}];
Print["form: ",form];
Print["orders: ",laurent];
(* The longitudinal test uses pp,pq and pq,qq, not a reconstructed tensor.
   On exchanging photons the row permutation is (pp qq), pq and qp stay put. *)
bose[w_,assoc_] := flatZero[assoc[StringJoin[w]]-assoc[StringJoin[w/.{"P"->"Q","Q"->"P"}]][[{1,5,3,4,2}]]];
ward[mat_] := <|"p1"->matStrings[mat[[{2,3}]]],"p2"->matStrings[mat[[{3,5}]]]|>;
sectors=<|"triangle"->yuk,"exchange"->summed[[2]],"massInsertion"->mass,"sumInsertion"->ctSum|>;
(* Check independent closed integration (Schwinger parameters) on every connected vacuum used. *)
gammaVac[a_,b_] := (-1)^(a+b+1) Pochhammer[ep,a-1] Pochhammer[ep,b-1]/
 ((a-1)! (b-1)! (1-ep) (a+b-3+2 ep));
used=Sort[DeleteDuplicates[Cases[DownValues[sun],HoldPattern[sun[a_Integer,b_Integer,1]]:>{a,b},Infinity]]];
connected=Select[used,Min[#]>0&];
(* Pochhammer with integer shifts -> polynomial through finite products. *)
schwingerResidual[{a_,b_}]:=Together[(sun[a,b,1]/.dim->4-2 ep)-FunctionExpand[gammaVac[a,b]]];
schwingerDiff=schwingerResidual/@connected;
(* Direct quadrature before integrating the massless Schwinger parameter:
   t1+t2=s, t1/s=x, t3=s y, y=x(1-x) z/(1-z), followed by s integration.
   Take d=3, convergent massive powers and z=1-t^2. *)
quad[{a_,b_}]:=Module[{num,exact},
 num=(-1)^(a+b+1) Gamma[a+b-2]/((a-1)! (b-1)! Gamma[1/2]^2)
     NIntegrate[2 x^(a-3/2) (1-x)^(b-3/2),{x,0,1},WorkingPrecision->55,AccuracyGoal->36,PrecisionGoal->36];
 exact=Limit[sun[a,b,1],dim->3];
 <|"indices"->{a,b,1},"d"->3,"IBP"->str[exact],"numeric"->str[N[num,32]],"error"->Abs[num-exact]|>];
spot=quad/@{{2,3},{4,5}};
(* Independent LO route: shift the loop after simplex parametrization,
   contract two residual momenta by g/d, then integrate the radial terms.
   Take d->4 only after including the UV pole of the rank-two integral. *)
triangleFP[w_] := Module[{tr,shiftMom,ap,aq,disc,shifted,rank2,rank0,sub,at4},
 tr=Together[(tracePoly[w,{mu,mu}]-tracePoly[w,{p,q}]-tracePoly[w,{q,p}])/(dim-2)];
 shiftMom=-{xx,1-xx-yy,yy}.route[w];
 {ap,aq}=Take[shiftMom,-2];disc=1-2 xx yy u v;
 shifted=Expand[tr/.{kk->kk+2 ap u kp+2 aq v kq+2 ap aq u v,kp->kp+aq v,kq->kq+ap u}];
 rank0=shifted/.{kk->0,kp->0,kq->0};
 rank2=(Coefficient[shifted,kk]+Coefficient[Coefficient[shifted,kp],kq]/dim);
 sub=(2 (-rank0 ep/(2 disc)+rank2 (1-ep/2))/ep/.dim->4-2 ep);
 at4=Cancel[Limit[sub,ep->0]/(u v)] /. {u->1,v->2 tau};
 Table[Integrate[SeriesCoefficient[at4,{tau,0,i}],{xx,0,1},{yy,0,1-xx}],{i,0,2}]];
fp=loWeight Total[triangleFP/@words[1]];
checks=<|"SubTropica + AMFlow two-loop"->(Expand[scale2-Normal@Series[scale^2,{ep,0,2}]]===0),
 "SubTropica + AMFlow vacuum"->(scaleResidual===0),"complete count"->(Length[projs]==14&&Length[insertions]==6&&Length[amplitudes]==22),
 "independent LO simplex"->flatZero[fp-laurent["triangle"]["0"]],
 "colour"->(colour[2]==(model["Nc"]^2-1)/2),
 "Ward contractions nonzero before sum"->AllTrue[{2,3,5},Function[row,AnyTrue[Values[projs],!flatZero[#[[row]]]&]]],
 "p1 Ward separately"->AllTrue[Values[sectors],flatZero[#[[{2,3}]]]&],
 "p2 Ward separately"->AllTrue[Values[sectors],flatZero[#[[{3,5}]]]&],
 "no constant tensor"->AllTrue[Values[sectors],flatZero[#[[All,1]]]&],
 "Bose each diagram and CT"->(AllTrue[all,bose[#,projs]&]&&AllTrue[ctWords,bose[#,insertions]&]),
 "mass + Yukawa vs bare mass derivative"->flatZero[ctSum-Map[# Table[dim-2-2 n,{n,0,3}]&,yuk]],
 "IBP vs independent Schwinger"->(Length[connected]>0&&AllTrue[schwingerDiff,#===0&]),
 "numeric vacuum integrals"->AllTrue[spot,#["error"]<10^-30&],
 "triangle UV"->flatZero[laurent["triangle"]["-1"]],
 "exchange + CT double pole"->flatZero[laurent["exchange"]["-2"]+laurent["CT"]["-2"]],
 "exchange + CT simple pole"->flatZero[laurent["exchange"]["-1"]+laurent["CT"]["-1"]],
 "final scale cancels"->FreeQ[form,logR],"finite rational coefficients"->AllTrue[Flatten[CoefficientList[#,tau]&/@form],MatchQ[#,_Integer|_Rational]&]|>;
Print[checks];
Put[{DownValues[sun],DownValues[tad],DownValues[reduce],DownValues[radial]},"reductions.m"];
report=<|"model"->model,"FeynCalc"->$FeynCalcVersion,"Wolfram"->$Version,
 "graphCounts"-><|"triangles"->Length[words[1]],"gluonExchange"->Length[words[2]],"massCT"->Length[ctWords],"YukawaCT"->Length[words[1]]|>,
 "colourTraces"->{colour[1],colour[2]},"CF"->str[cf],"simplexLO"->coeffs[fp],
 "unprojectedIntegrands"->"amplitudes.m: H... or YH... (Yukawa CT); incoming and outgoing momenta in model",
 "implementation"->"custom directed cycle enumerator, FeynCalc Dirac and SUN traces, WL harmonic average, tadpole and two-loop IBP, OS self-energy and Laurent checks",
 "graphs"->Association@Table[StringJoin[w]-><|"routing"->route[w],"file"->StringJoin[w]<>".m",
   "class"->Which[MemberQ[w,"M"],"mass CT",FreeQ[w,"G"],"triangle (also Yukawa CT)",StringContainsQ[StringJoin[w],"GG"],"top self energy",True,"vertex correction"],
   "physicalProjectionBeforeWeights"->coeffs[project[Join[projs,insertions][StringJoin[w]]]]|>,{w,Join[all,ctWords]}],
 "rows"->labels,"columns"->"n=0..3; offsets in vacuum.wl; no Gamma(ep), colour, couplings or phase",
 "sums"->Map[matStrings,sectors],"wardResiduals"->Map[ward,sectors],
 "vacuum"-><|"denominators"->{"k^2-1","l^2-1","(k-l)^2"},"masters"->{"T(1)=Gamma(ep)/(1-ep)","T(1)^2"},
 "scaleThroughEp2"->str[scale],"connectedChecked"->Length[connected],"indices"->connected,"reductions"->"reductions.m",
 "SchwingerResiduals"->coeffs[schwingerDiff],"numericChecks"->(MapAt[str,#,"error"]&/@spot)|>,
 "OS"-><|"integrandOverWeight"->str[osNum],"integral"->str[osInt],"deltaMassOverMassPerAsPi"->str[Normal[Series[scale zOs,{ep,0,0}]]//Expand]|>,
 "normalization"->"-i Nc 2 alpha Qt^2/(3 Pi vev) times [(p1.p2) g - p2 p1], logR=Log[muBar^2/M^2]",
 "laurentByEpAndTau"->Map[Map[coeffs,#]&,laurent],
 "formFactors"-><|"LO"->str[form[[1]]],"coefficientOfAlphaSOverPi"->str[form[[2]]],"domain"->"tau=MH^2/(4 M^2)<<1, O(tau^3) omitted at both orders"|>,
 "checks"->checks,"notRun"->{"external IBP for full diagrams (Blade only for the AMFlow vacuum subfamily)"},
 "remainingRequestedPhysics"->If[And@@Values[checks],{},Keys[Select[checks,Not]]],"maxMemoryBytes"->MaxMemoryUsed[]|>;
Export["physics.json",report,"RawJSON"];
If[!TrueQ[And@@Values[checks]],Exit[3]];
