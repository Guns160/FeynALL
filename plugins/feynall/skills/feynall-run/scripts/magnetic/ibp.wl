(* d/dk, d/dl dotted with k,l,p; same Minkowski sign as graphs.wl. *)
ClearAll[canon,rank,order,lower,toInt,install,seed,laporta,red];
canon[a_]:=canon[a]=Module[{u=Map[Positive,a]},If[
 If[u[[5]],u[[3]]||u[[4]]||(u[[1]]&&u[[2]]),u[[3]]&&u[[4]]],
 First@Sort[{a,a[[{2,1,4,3,5}]]}],0]];
rank[a_]:=rank[a]=Module[{s=Count[a,_?Positive],q=Total@Abs[a]},
 {s,q,Total[a],a}];
order[a_,b_]:=OrderedQ[{rank[a],rank[b]}];
unit=IdentityMatrix[5];
sp={{kk,kl,pk},{kl,ll,pl},{pk,pl,1}};
lines={{1,0,0},{0,1,0},{1,0,1},{0,1,1},{1,1,1}};
flow=Flatten[Table[Module[{h={},lin},Do[If[lines[[i,v]]!=0,
 lin=CoefficientRules[reduceVars[-2 lines[[i,v]] lines[[i]].sp[[w]]],vars];
 Do[AppendTo[h,{i,unit[[i]]-First[term],Last[term]}],{term,lin}]],{i,5}];{KroneckerDelta[v,w] d,h}],{v,2},{w,3}],1];
toInt[e_]:=Module[{h=Together[e],k}, k=Exponent[Denominator[h],#]&/@vars;
 Association[Map[(k-First[#])->Factor[Last[#]]&,CoefficientRules[Expand[Numerator[h]]/(Denominator[h]/Times@@(vars^k)),vars]]]];
zero=0;
clean[row_]:=Select[Map[Factor,KeyDrop[row,0]],#=!=0&];
normalize[row_]:=clean[Merge[KeyValueMap[canon[#1]->#2&,row],Total]];
expanded[a_]:=expanded[a]=If[AssociationQ[red[a]],lower[red[a]],<|a->1|>];
lower[row_]:=clean[Merge[KeyValueMap[Function[{a,c},c expanded[a]],row],Total]];
(* Pivot on the most expensive integral; every rewrite goes strictly down. *)
install[in_]:=Module[{r=in,lead,c},While[Length[r]>0,
 lead=Last[Sort[Keys[r],order]]; c=r[lead];r=KeyDrop[r,{lead}];
 If[AssociationQ[red[lead]],r=clean[Merge[{r,c red[lead]},Total]],
 red[lead]=Map[Factor,(-1/c)r];AppendTo[pivots,lead];Break[]]]];
seed[a_]:=Module[{row},Do[
 row=Reap[If[eq[[1]]=!=0,Sow[canon[a]->eq[[1]]]];
 Do[With[{i=f[[1]],shift=f[[2]],coef=f[[3]]},If[a[[i]]!=0,Sow[canon[a+shift]->coef a[[i]]]]],{f,eq[[2]]}]];
 If[Length[row[[2]]]>0,install[clean[Merge[First@row[[2]],Total]]]],{eq,flow}]];
comps[0,n_]:={ConstantArray[0,n]};
comps[j_,0]:={};
comps[j_,n_]:=Flatten[Table[Prepend[#,i]&/@comps[j-i,n-1],{i,0,j}],1];
makeSeeds[nd_,ns_]:=Module[{pool},pool=Reap[Do[Module[{v=Length[set],co=Complement[Range[5],set],a},
 If[canon[Total[unit[[set]]]]=!=0,Do[
 a=ConstantArray[0,5];a[[set]]=1+x; If[Length[co]>0,a[[co]]=-y];Sow[canon[a]],
 {k,0,nd},{j,0,ns},{x,comps[k,v]},{y,comps[j,5-v]}]]],{set,Subsets[Range[5],{2,5}]}]][[2,1]];
 Sort[DeleteDuplicates[pool],order]];
laporta[nd_,ns_]:=Module[{seeds=makeSeeds[nd,ns]},pivots={};
 Print["seeds ",Length[seeds]];Scan[seed,seeds];Print["pivots ",Length[pivots]," memory ",MaxMemoryUsed[]]];
