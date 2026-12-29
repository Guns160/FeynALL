(* 每圈测度均已换算到 exp(EulerGamma e) d^d k/(i Pi^(d/2))，单位质量。
   每个物理作业重新读取两个后端的实际输出，不能只依赖 Python 的通过标志。 *)
Clear[loadMasters];
loadMasters[z_Symbol,key_String] := Module[
 {an,nu,orders,exact,number,ac,nc,ref,err,fail,polys,summary,targets,afile,nfile},
 fail[msg_] := (Print["[FeynALL][ERROR] ",msg];Exit[4]);
 {orders,targets}=Switch[key,
   "faMass",{Range[-1,3],{{1},{2}}},
   "faVac",{Range[-2,0],{{1,1,1}}},
   "faOS",{Range[-2,2],{{1,1,0,0,1},{0,0,1,1,1}}},
   _,fail["Unknown master family"]];
 afile=key<>"_master_integrals_analytic.json"; nfile=key<>"_master_integrals_numeric.json";
 an=Import[afile,"RawJSON"];nu=Import[nfile,"RawJSON"];
 If[!TrueQ[And@@(AssociationQ[#] && #["family_id"]===key && #["D0"]===4 &&
    Lookup[#["integrals"],"indices"]===targets&/@{an,nu}) &&
    an["apply_universal_sign"] && an["normalization_wl"]==="Automatic" &&
    Lookup[an["integrals"],"sign_factor_applied"]===((-1)^Total[#]&/@targets) &&
    nu["msbar_factor_applied"] && nu["ibp_reducer"]==="Blade"],fail["Master conventions"]];
 (* 限于数、圆周率、Log 和单变量 Zeta；不执行任意 WL 表达式。 *)
 exact[s_String] := Module[{held},
   If[!StringMatchQ[s,RegularExpression["(?:Pi|Zeta|Log|[0-9+*/^()\\[\\] -])+"]],fail["Invalid symbolic coefficient"]];
   held=ToExpression[s,InputForm,HoldComplete];
   If[!MatchQ[held,HoldComplete[_]] || !FreeQ[held, h_[___] /;
     !MemberQ[{HoldComplete,Plus,Times,Power,Rational,Zeta,Log},h]],fail["Invalid coefficient head"]];
   ReleaseHold[held]];
 number[s_String] := Module[{parts,mantissa,exponent,decimals},
   If[!StringMatchQ[s,RegularExpression["[+-]?[0-9]+(?:[.][0-9]*)?(?:[eE][+-]?[0-9]+)?"]],fail["Invalid decimal"]];
   parts=StringSplit[ToLowerCase[s],"e"];mantissa=First[parts];
   exponent=If[Length[parts]==2,ToExpression[Last[parts]],0];
   decimals=If[StringContainsQ[mantissa,"."],StringLength[mantissa]-First[First[StringPosition[mantissa,"."]]],0];
   ToExpression[StringDelete[mantissa,"."]] 10^(exponent-decimals)];
 ac=Table[exact[an["integrals"][[i]]["eps_coefficients_symbolic"][ToString[j]]],{i,Length[targets]},{j,orders}];
 nc=Table[With[{v=nu["integrals"][[i]]["eps_coefficients"][ToString[j]]},
     number[v["re"]]+I number[v["im"]]],{i,Length[targets]},{j,orders}];
 If[!MatrixQ[ac,NumericQ] || !MatrixQ[nc,NumberQ],fail["Incomplete master series"]];
 polys=Expand[ac.(z^orders)];
 If[key==="faMass",
 ref=Normal@Series[Exp[EulerGamma z] {-Gamma[z-1],Gamma[z]},{z,0,3}];
 If[!TrueQ[FullSimplify[FunctionExpand[polys-ref]]==={0,0}],fail["Gamma normalization"]];
 If[Expand[Normal@Series[polys[[2]]-(1-z)polys[[1]],{z,0,3}]]=!=0,fail["IBP recurrence"]]];
 err=Max[Abs[Flatten[N[ac-nc,45]]]];
 If[!TrueQ[err<10^-20],fail["AMFlow cross-check"]];
 summary=<|"orders"->orders,"targets"->targets,"max_abs_error"->ToString[err,InputForm],
   "analytic_sha256"->FileHash[afile,"SHA256","HexString"],
   "numeric_sha256"->FileHash[nfile,"SHA256","HexString"]|>;
 If[Export[key<>"_master_check.json",summary,"RawJSON"]===$Failed,fail["Master evidence"]];
 polys
];
