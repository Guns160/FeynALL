(* External residue: derivative of the on-shell self energy, including bare mass shift. *)
grad2=val[eval2[toInt[Total[Rest[self]][[2]]]]/16];
gradM=eval1[D[selfM[[2]],mm]/.mm->1];
residue2=Expand[grad2+series[dm gradM+z2^2]];
check["photonic charge through finite",With[{t=Expand[raw[[1]]+ct[[1]]+residue2]},t===0||FullSimplify[t]===0]];
byGraph=Map[val,reduced,{2}];
check["diagram sum vs combined poles",With[{t=Expand[Total[byGraph]-raw]},t==={0,0}||FullSimplify[t]==={0,0}]];
reflect[w_]:=With[{r=Reverse[w]},If[First[r]===2,r/.{1->2,2->1},r]];
check["reflected amplitudes",And@@Table[With[{j=First@FirstPosition[selected,reflect[selected[[i]]]]},
 With[{t=Expand[byGraph[[i-1]]-byGraph[[j-1]]]},t==={0,0}||FullSimplify[t]==={0,0}]],{i,2,Length[selected]}]];
(* Independent check of the ratio of Gamma factors through the required order. *)
exactB=-Gamma[ep] Gamma[1-ep]^2 Gamma[-1+2 ep] Gamma[3-4 ep]/(Gamma[2-2 ep] Gamma[3-3 ep] Gamma[1+ep]^2);
check["bubble Gamma expansion",FullSimplify[series[exactB,2]-series[bb/.miRules,2]]===0];
(* longitudinal vertex vs derivative of longitudinal self-energy: k-slashes instead of contracted gamma indices *)
kLong=tr[{vP,mom[[3]],vP,mom[[3]]}];
longSE=traceSeries[{{1,{1,vP,0}},{0,{1,mom[[3]],0}},{1,{1,vP+mom[[3]],0},{h,vP,1}},{0,{1,mom[[3]],0}}},1];
check["VP longitudinal Ward",Factor[(D[longSE/((1+h)^2-1+kk+2(1+h)pk),h]/.h->0)+1]===0];
(* All configurations in one diagram and master manifest. *)
(* Check all generated IBP equations after elimination, including dependent rows. *)
residuals=Block[{install},install[expr_]:=If[Length[expr]>0&&Length[lower[expr]]!=0,Sow[expr]];
 Reap[Scan[seed,makeSeeds[2,2]]][[2]]];
check["IBP back substitution",residuals==={}];
factorCases={{1,1,1,1,0},{0,1,1,2,0},{0,0,1,2,0}};
check["factorized sectors vs direct Beta",And@@Table[With[{p=a[[1]],q=a[[2]],m=a[[3]],n=a[[4]]},
 Together[(std[eval2[<|a->1|>]]/.miRules)-one[{p,0,m,0,0}]one[{q,0,n,0,0}]]===0],{a,factorCases}]];
check["numerical output",And@@(NumberQ/@{q2//N,eq//N,heavy//N})];
ans=<|"normalization"->"m_l=1; d=4-2 ep; stripped (alpha/pi Gamma[1+ep] (4 Pi mu^2/m_l^2)^ep)^L",
 "projector_matrix"->str[Factor[mat]],"Pauli_denominator_t2"->str[pauli],
 "F2"->"a1 alpha/pi + (same_flavor + VP[x]) (alpha/pi)^2",
 "a1"->str[f21/.ep->0],"photonic"->str[q2],"VP_equal"->str[Expand[eq]],
 "same_flavor"->str[Expand[q2+eq]],"same_flavor_decimal"->num[q2+eq],
 "VP_integrand_dy_dz_0_1"->str[Cancel[kern/.s->0] (polar/.qq->y^2/(1-y))],
 "VP_spectral_integrand_dy_dv_0_1"->str[measure (kern/.s->4 x^2/(1-v^2))],
 "VP_heavy_x2_limit"->str[heavy],"x2_VP"->Map[{First[#],num[Last[#]]}&,large],
 "points"->vpData,"F1_renormalized_orders_0_1_2"->{1,Together[f11+z2],Expand[raw[[1]]+ct[[1]]+residue2]},
 "OS"-><|"F1_F2_one_bare"->(str/@{f11,f21}),"dm_over_m"->str[dm],"Z2_1"->str[z2],"Z3_per_species"->str[z3],
 "mass_derivatives"->(str/@{dmf1,dmf2}),"F1_F2_bare_photonic"->(str/@raw),"F1_F2_photonic_lower_CT"->(str/@ct),
 "Z2_2_photonic"->str[residue2],"VP_F1_after_charge_CT"->str[highInt]<>" + integral dv of "<>str[measure (rs/.s->4 x^2/(1-v^2))],
 "VP_F1_Z2"->"negative of VP_F1_after_charge_CT by cut identity; bare VP = after_charge_CT - (-Z3_1)*one_bare"|>,
 "FeynArts_1PI"->fa,"Wick_rejected_1PR"->Complement[all,selected],
 "filter"->"word: retain and project; two trace edges: retain per flavor; three trace edges: C-odd, cancel orientation pair per flavor",
 "family"->{"k^2","l^2","(p+k)^2-1","(p+l)^2-1","(p+k+l)^2-1"},
 "IBP_pivots"->Length[pivots],"dimension_shift_sun"->str[sol],"sun_d2_minus_2ep"->str[-(j0+ep j1)],
 "sun_parameter_j1_numeric"->num[jnum],"MI"->(str/@miRules),
 "by_open_graph"->Table[<|"word"->selected[[i+1]],"F1_F2_reduced"->(str/@reduced[[i]]),"F1_F2_Laurent"->(str/@byGraph[[i]])|>,{i,Length[byGraph]}],
 "checks"->tests,"peak_WL_bytes_main"->MaxMemoryUsed[]|>;
Export["physics.json",ans,"RawJSON"];
