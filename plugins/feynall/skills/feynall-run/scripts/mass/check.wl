(* Independent checks using d-dimensional Clifford algebra and color traces *)
$FeynCalcStartupMessages=False;$LoadAddOns={};$FeynCalcParallel=False;
Needs["FeynCalc`"];
FCClearScalarProducts[];
SPD[p,p]=1;SPD[k,k]=x;SPD[l,l]=y;SPD[k,p]=(u-x)/2;SPD[l,p]=(v-y)/2;SPD[k,l]=(w-u-v)/2;
fct[q_]:=Expand[Contract[ExpandScalarProduct[DiracSimplify[DiracTrace[q]]]]/4/.D->d];
fcC=GAD[mu].(GSD[p+k]+1).GAD[nu].(GSD[p+k+l]+1).GAD[mu].(GSD[p+l]+1).GAD[nu];
fcRes={fct[fcC],fct[GSD[p].fcC]};
assert["FeynCalc crossed S,V at xi=1",(Together/@(fcRes/(x y u v w)-(raw["cross"][[3]]/.h->0)))==={0,0}];
fcColor=SUNSimplify[SUNTrace[SUNT[ac,bc,ac,bc]]/SUNN,Explicit->True,SUNNToCACF->False];
Print["fcColor ",fcColor];
assert["FeynCalc trace in SU(N)",Together[fcColor-(raw["cross"][[2]]/.{cf->(SUNN^2-1)/(2 SUNN),ca->SUNN})]===0];
(* Renormalization group reconstructed from MS residues *)
gammaM=-aa Coefficient[ct1,e,-1]-2 aa^2 Coefficient[ct2,e,-1];
rg=Expand[Normal@Series[D[ratio,ell]-aa^2 b0 D[ratio,aa]+gammaM ratio,{aa,0,2}]];
assert["scale RGE through two loops",With[{t=Expand[rg]},t===0||FullSimplify[t]===0]];
assert["nontrivial gauge test",!FreeQ[redSV["AA"],h]&&!FreeQ[redSV["cross"],h]&&!FreeQ[redSV["Y"],h]];
sv1s=val[#,1,1]&/@sv1;sv2s=val[#,0,2]&/@sv2;
assert["separately expanded projections",With[{t=Expand[Total[sv1s]-s1val]},t===0||FullSimplify[t]===0]&&With[{t=Expand[Total[sv2s]-s2val]},t===0||FullSimplify[t]===0]];
assert["MS local poles by color",FreeQ[z2,Indeterminate|ComplexInfinity]&&FreeQ[Expand[Coefficient[ct2,e,-1]/.nl->-1],tf]];
(* Re-substitute each target's six total derivatives using a finite test d,
   including integrals occurring on the RHS but not in original amplitude. *)
testDim=17/5;
spot[z_ii]:=spot[z]=If[KeyExistsQ[red,z],Total[(spot[First[#]](Last[#]/.d->testDim))&/@red[z]],fac[z]/.mapMI/.d->testDim];
spot[0]=0;
checkRows[ii[f_,t_]]:=Module[{a=Prepend[t,1]},Table[Expand[Total[Map[spot[can[f,t+#[[3]]]](#[[1]]/.d->testDim)a[[1+#[[2]]]]&,r]]],{r,ibp[f]}]];
resids=Flatten[checkRows/@targets];
assert["all target IBPs at d=17/5",Union[resids]==={0}];
(* Check gamma expansions independently of the Pochhammer manipulations.
   Keep extra precision to resolve the error after subtracting a double pole. *)
probeE=N[10^-18,130];
exactT=-Exp[EulerGamma e]Gamma[e-1];
exact0=-Exp[2 EulerGamma e]Gamma[e]Beta[1-e,1-e]Gamma[2 e-1]Gamma[3-4 e]/Gamma[3-3 e];
assert["tad gamma expansion",Abs[(exactT-tval)/.e->probeE]<10^-68];
assert["massless bubble convolution gamma expansion",Abs[(exact0-s0)/.e->probeE]<10^-49];
(* Verify the dimension shift's input polynomials and projective change of variables *)
polyU=al be+be ga+ga al;polyF=Expand[(al+be+ga)polyU-al be ga];
assert["on-shell Symanzik factorization",Expand[polyF-(al+be)(be+ga)(ga+al)]===0];
assert["sector Jacobian and log kernel",Together[(6 x/polyF/.{al->1,be->x,ga->x y})-ww]===0&&Together[(polyU^3/polyF^2/.{al->1,be->x,ga->x y})-gg]===0];
assert["absence of order beyond double pole",And@@(Exponent[Expand[#/.e->1/ee],ee]<=2&/@sv2s)];
Print["verified ",Length[checks]];
