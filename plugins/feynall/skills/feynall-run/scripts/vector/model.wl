(* Project the gauge-fixed QCD action onto bilinears in each flavour.
   x,y: external current sources with incoming momenta +q,-q. g: QQA.
   Distinguish all occurrences until the interaction factorial is applied. *)
nc = 3; nl = 3;
lagrangian = -fieldStrength2/4 - divA2/(2 gaugeXi) - barGhostDghost +
  qbar[(iSlashDeriv - mass0 + gs colorGenerator slashA + slashV)] +
  Sum[lightBar[j, iSlashDeriv + gs colorGenerator slashA], {j,nl}];
bilinear = First@Cases[lagrangian, qbar[f_] :> f];
vertexV = Coefficient[bilinear, slashV];
vertexG = Coefficient[bilinear, slashA];
quarkCoupling = Coefficient[vertexG,colorGenerator];
sourcePhase = I vertexV;
strongPhase = I Coefficient[quarkCoupling,gs];
check["vertices", vertexV == 1 && vertexG === gs colorGenerator &&
  (bilinear /. {slashV->0, slashA->0}) === iSlashDeriv-mass0];
model = <|"lagrangian"->str[lagrangian], "Nc"->nc,"nl"->nl,"TF"->"1/2", "xi"->1,
  "current"->str[vertexV gamma[mu]], "sourceVertex"->str[sourcePhase gamma[mu]],
  "QQuarkGluon"->str[I vertexG gamma[rho]],
  "propagators"->{"i (slash p + m0)/(p^2-m0^2+i0)","-i delta_ab g_rs/(p^2+i0)"},
  "external"->{"x: j_mu(+q)","y: j_nu(-q)"}|>;
Export["vertices.json",model,"RawJSON"];
(* The Q legs are oriented. Pairs are not undirected Wick contractions.
   Connected gs^2 interactions require at least one heavy gluon vertex.
   No other QCD vertex can occur except one light/ghost/3g tadpole. *)
connected[edges_] := ConnectedGraphQ[Graph[UndirectedEdge@@@edges]];
wick[qverts_,glue_,extra_] := Select[
  ({Transpose[{qverts,#}],glue,extra}& /@ Permutations[qverts]),
  connected[Join@@#]&];
loWick = wick[{x,y},{},{}];
qqWick = wick[{x,y,g1,g2},{{g1,g2}},{}];
otherWick = Join[
  Flatten[Table[wick[{x,y,g1},{{g1,light[j]}},{{light[j],light[j]}}],{j,nl}],1],
  wick[{x,y,g1},{{g1,ghost}},{{ghost,ghost}}],
  wick[{x,y,g1},{{g1,threeG},{threeG,threeG}},{}]];
(* Unlabelled gluon on two heavy insertions. Keep x fixed as cyclic origin. *)
cycle[w_] := Prepend[TakeWhile[Rest@NestList[Replace[#,Rule@@@First[w]]&, x,Length[First[w]]], #=!=x&],x];
word[w_] := cycle[w] /. {g1->g,g2->g};
selected = Select[Join[loWick,qqWick],Length[cycle[#]] == Length[First[#]]&];
singles = Select[qqWick,Length[cycle[#]] < Length[First[#]]&];
canonical[w_] := Sort[First[w]];
swapEnds[w_] := canonical[w] /. {g1->g2,g2->g1} // Sort;
zeroGraphs = DeleteDuplicates[singles,canonical[#1]===swapEnds[#2]&];
oneGenerator = SUNTrace[SUNT[ad],SUNTraceEvaluate->True];
check["colorSingletExclusion",oneGenerator===0 && AllTrue[Join[singles,otherWick],
  Count[cycle[#],g1|g2] == 1&]];
rejected = (<|"edges"->str[#],"reason"->"heavy closed loop with one adjoint insertion; tr(T^a)=0"|>& /@ Join[zeroGraphs,otherWick]);
weights = Counts[word/@selected];
words = (Characters[#] /. {"x"->x,"y"->y,"g"->g})& /@ Lookup[Import["insertions.json","RawJSON"],"key"];
check["FeynArts vs Wick",Sort[words]===Sort[Keys[weights]]];
weight[w_] := weights[w]/Factorial[Count[w,g]];
check["WickFactors",AllTrue[words,weight[#]==1&] && 2 Length[zeroGraphs]==Length[singles]];
(* Momentum after each vertex. k-h is independent of the source momentum. *)
route[w_] := Rest@FoldList[Plus,kk,w /. {x->qq,y->-qq,g->dg}] /. {2 dg->0,dg->hh-kk};
(* Fold the colour trace and the QFT i factors including the orientation sign
   and i^loops from conversion of the loop measures; no i for the currents. *)
col[w_] := If[FreeQ[w,g],nc,SUNSimplify[SUNTrace[SUNT[ad].SUNT[ad]],SUNNToCACF->False]/.SUNN->nc];
phase[w_] := With[{n=Count[w,g]}, I (-1) vertexV^2 I^Length[w] strongPhase^n (-I)^(n/2) I^(1+n/2)];
longGluon=False;
spin[v_,p_] := If[v===g,If[longGluon,GSD[kk-hh],GAD[rho]],If[p==="G",GAD[mu],GSD[qq]]];
chain[w_,p_] := Dot@@Riffle[spin[#,p]&/@w, (GSD[#]+1)&/@route[w]];
spRules = {FCI[SPD[kk,kk]]->1+xx, FCI[SPD[hh,hh]]->1+yy,
  FCI[SPD[kk,hh]]->1+(xx+yy-ww)/2, FCI[SPD[qq,qq]]->tt^2,
  FCI[SPD[qq,kk]]->tt uu, FCI[SPD[qq,hh]]->tt vv, D->dd};
projectTrace[w_,p_] := Module[{value},
  value=Cancel[(ExpandScalarProduct[DiracSimplify[DiracTrace[chain[w,p]]]]/.spRules)/If[p==="G",1,tt^2]];
  check["trace "<>str[w]<>p, FreeQ[value, Pair|DiracTrace|DiracGamma] && PolynomialQ[value,{tt,uu,vv,xx,yy,ww,dd}]];
  value];
(* Amplitude before either projection, including the unfactored numerator. *)
amp[w_] := With[{r=route[w],n=Count[w,g]},
  (-I) weight[w] col[w] vertexV^2 (I quarkCoupling)^n (-I)^(n/2) I^Length[w] *
   diracTr[Dot@@Riffle[w/.{x->gamma[mu],y->gamma[nu],g->gamma[rho]},(slash[#]+mass0)&/@r]]/
   (Times@@(den[#,mass0]&/@r) den[kk-hh,0]^(n/2))];
check["routing", AllTrue[words,Last[route[#]]===kk &&
  Select[Differences[Prepend[route[#],kk]], !FreeQ[#,qq]&]==={qq,-qq}&]];
cf = col[First@Select[words,MemberQ[#,g]&]]/nc;
check["color",cf==(nc^2-1)/(2 nc)];
(* Ward identity without a low-energy expansion. With S=(slash p-m)^-1,
   S(p) slash(q) S(p+q) = S(p)-S(p+q). Remove x, rotate to y, then
   shift both loop variables by the same q multiple, preserving k-h. *)
wardTerm[w_,endpoint_] := Module[{v=Rest[w],r=Rest[route[w]],i,rr},
  r[[-1]]=route[w][[endpoint]];
  i=First@FirstPosition[v,y]-1;
  rr=RotateLeft[r,i];
  If[!FreeQ[Last[rr],hh],rr=rr/.{kk->hh,hh->kk}];
  collapsed[RotateLeft[v,i],Expand[rr-Coefficient[Last[rr],qq] qq]]];
wardCollapse[w_] := weight[w] col[w] phase[w] (wardTerm[w,-1]-wardTerm[w,1]);
wardByGraph=Expand/@(wardCollapse/@words);
Print["Ward: ",str[wardByGraph]];
check["Ward at generic q by shifts",Total[wardByGraph]===0 && !AllTrue[wardByGraph,#===0&]];
Export["wick.json",<|"connectedLO"->str[loWick],"connectedQQG2"->str[qqWick],
 "other"->str[otherWick],"rejected"->rejected,"graphs"->(str[amp[#]]&/@words)|>,"RawJSON"];
Print["graphs: ",words," routes: ", route/@words];
