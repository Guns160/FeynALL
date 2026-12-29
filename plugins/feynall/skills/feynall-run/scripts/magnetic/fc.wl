$HistoryLength=0;FR$Parallel=False;$FeynCalcStartupMessages=False;
SetDirectory[DirectoryName[$InputFileName]];
Needs["FeynCalc`"];
FCClearScalarProducts[];
SPD[phk,phk]=s;SPD[lp,lp]=rr;SPD[phk,lp]=rk;
trace=DiracSimplify[DiracTrace[GAD[ma].(GSD[lp]+x).GAD[mb].(GSD[lp]+GSD[phk]+x)]];
projG=Expand[Contract[trace MTD[ma,mb]]];
projK=Expand[Contract[trace FVD[phk,ma] FVD[phk,mb]]];
(* shift l=L-z k, odd L vanishes, L^2/(L^2-Delta)^2 -> d Delta/(d-2) J2 *)
mom[e_]:=Factor[Expand[ExpandScalarProduct[e]/.{rr->r2-2 z rk+z^2 s,rk->rk-z s,D->d}] /.
 {rk^2->s r2/d,rk->0} /.r2-> d (x^2-z (1-z) s)/(d-2)];
metrics={mom[projG],mom[projK]};
Print["FC: ",{trace,projG,projK,metrics}];
Put[metrics,"metrics.m"];
