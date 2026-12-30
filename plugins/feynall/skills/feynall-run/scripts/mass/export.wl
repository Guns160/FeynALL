c1=Expand[Coefficient[ratio,aa,1]/4];c2=Expand[Coefficient[ratio,aa,2]/16];
channels=<|"CF^2"->Coefficient[c2,cf,2],"CF CA"->Expand[Coefficient[c2,ca]/cf],
 "CF TF nl"->Expand[Coefficient[c2,nl]/(cf tf)],"CF TF heavy"->Expand[(Coefficient[c2,tf]/.nl->0)/cf]|>;
assert["all four color channels",With[{t=Expand[Values[channels].{cf^2,cf ca,cf tf nl,cf tf}-c2]},t===0||FullSimplify[t]===0]];
dec[t_]:=ToString[NumberForm[N[t,35],{26,20},NumberPadding->{"","0"}],OutputForm];
points=Flatten[Table[With[{pt={ca->3,cf->(3^2-1)/(2 3),tf->1/2,nl->n,ell->Log[r^2]}},
 <|"Nc"->3,"nl"->n,"mu/M"->r,"c0"->1,"c1"->dec[c1/.pt],"c2"->dec[c2/.pt]|>],{n,{3,4}},{r,{1,2}}]];
assert["numerical coefficients",Length[points]==4&&AllTrue[points,StringLength[#["c2"]]>=17&]];
rels=Association@Map[Function[q,str[q]->str[Collect[reduce[q]/.mapMI,{tad,sun0,sun3},Factor]]],targets];
Export["relations.json",rels,"RawJSON"];
summary=<|"subject"->"QCD pole condition at p^2=M^2, one massive flavour",
 "variables"->"cf=(Nc^2-1)/(2 Nc), ca=Nc, tf=1/2; h=xi-1; e=epsilon; d=4-2e; ell=log(mu^2/M^2); aa=alpha_s/(4 Pi)",
 "result"-><|"expansion"->"1+c1 alpha_s/Pi+c2 (alpha_s/Pi)^2", "c1"->str[c1],"c2"->str[c2],"c2_by_color"->Map[str,channels],"points"->points|>,
 "graphs"-><|"vertices"->vertices,"valences"->counts,"Wick_pairs"->qtop,"excluded_1PR"->rejected,"excluded_AAAA"->"scaleless", "projections"->meta|>,
 "convention"->"S^-1=slash p-m0-M Sigma_S-slash p Sigma_V. Loop measure exp(gamma_E e) d^d k/(i Pi^(d/2)), M=1. SV results below multiply aa^n.",
 "bare"-><|"SV1"->(str/@sv1s),"SV2"->(str/@sv2s),"by_graph_SV2_exact_d_before_scale"->Map[str,redSV,{2}],"sum1"->str[s1val],"sum2"->str[s2val],"derivative1"->str[mass1]|>,
 "renormalization"-><|"Z_A,Z_c,Z_ccA residues"->str[{zA,zc,zcc}],"beta0"->str[b0],"Zalpha1"->str[-b0/e],"iteration_OS2"->str[iteration],"coupling_OS2"->str[coupling],"ZOS1"->str[z1],"ZOS2"->str[z2],"ZMS1"->str[ct1],"ZMS2"->str[ct2],"gamma_m"->str[gammaM]|>,
 "reduction"-><|"method"->"WL symbolic total derivatives, triangular Laporta", "rows"->nrows,"pivots"->Length[red],"targets"->Length[targets],"relations"->rels,"rechecked_rows"->Length[resids],"leaf_identification"->str[mapMI],"downshift"->str[shift]|>,
 "masters"-><|"no_scale"->True,"tad_through_e3"->str[tval],"sun0_through_e2"->str[s0],"sun3_through_e2"->str[s3],"D2_moments"->str[exactMom],"D2_quadrature"->str[nums2],"D2_abs_error"->str[Abs[nums2-N[mom,110]]]|>,
 "checks"->checks,"limitations"->{"Handwritten QCD vertex enumeration and exact WL IBP, FeynArts graph matching, Blade for AMFlow masters", "FeynCalc independent crossed-graph test only; independent quadrature and AMFlow", "No off-shell residue/wave function computed; only mass pole requested"},
 "versions"->str[{$Version,$FeynCalcVersion}],"peak_kernel_bytes"->MaxMemoryUsed[]|>;
Export["physics.json",summary,"RawJSON"];
Print[points];
