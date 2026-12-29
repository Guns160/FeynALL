(* Laurent expansion into integral labels. *)
terms[q_]:=If[Head[q]===Plus,List@@q,{q}];
indices[t_]:=-Exponent[t,#]&/@vars;
lift[f_,poly_]:=Total[Function[t,(t/.Thread[vars->1]) ii[f,indices[t]]]/@terms[Expand[poly]]];
(* One-loop recurrence directly by shifted Feynman integration, using tadpole T as unit *)
gr[n_,t_]:=Which[n==0,1,n>0,Times@@Table[t+j,{j,0,n-1}],True,1/(Times@@Table[t-j,{j,1,-n}])];
one[a_,b_]:=If[b<=0,0,(-1)^(a+b-1)gr[a+b-1,1-d/2] gr[-2a-b+1,d-1]/(gr[-a-b+1,d-1](b-1)!)];
(* integral x^-a u^-b = (-1)^(a+b) Gamma[a+b-d/2] Gamma[d-2a-b]/(Gamma[b] Gamma[d-a-b]). *)
ii["O",{a_,0,b_,0,0}]:=one[a,b] tad;
(* insert a mass variation at fixed p slash; derivative of numerator and denominator *)
setGram["H"];
line=proj[{g[1],prop[p+k],g[1]}]+h proj[{k,prop[p+k],k}]/x;
ins=cf Map[lift["O",#]&,({First[line],0}+2 line/u)/(x u)];
sv1=cf (lift["O",#]&/@raw["one"][[3]]);
Print["one ",Factor/@sv1," dm ",Factor/@ins];
assert["one-loop on-shell gauge",Together[D[Total[sv1],h]]===0];
(* longitudinal sub-bubble before outer integration: massless matrix by beta integral; heavy Ward shift *)
massless[a_,b_]:=If[Min[a,b]<=0,0,x^(2-a-b)gr[a+b-2,2-d/2]gr[1-a,d/2-1]gr[1-b,d/2-1]/((a-1)!(b-1)!gr[2-a-b,d-2])];
long0[t_]:=Total[Function[z,(z/.{y->1,w->1})massless[-Exponent[z,y],-Exponent[z,w]]]/@terms[t]];
wardL=Factor[Total[Map[#[[2]]long0[#[[3]]]&,Values[KeyDrop[longs,"heavy"]]]]];
wardH=Expand[longs["heavy"][[3]]];
Print["ward ",wardL," heavy ",wardH];
(* heavy loop: (w-v)/(vw) (w-v) /x - ... ; shift l in single tadpoles *)
heavyLong=Expand[wardH]/.{v/w->x/w,w/v->x/v};
assert["longitudinal AA+ghost and light bubble",wardL===0];
assert["massive bubble after tadpole shifts",Together[heavyLong+4/x]===0];
assert["gauge independent mass insertion",Together[D[Total[ins],h]]===0];
(* Canonicalize by k<->l. Drop a free or a polynomial massless tadpole loop. *)
zero["F",{a_,b_,c_,r_,s_}]:=Which[c>0&&r>0,False,c>0,Min[b,s]<=0,r>0,Min[a,s]<=0,True,True];
zero["H",{a_,b_,c_,r_,s_}]:=Which[Count[{c,r,s},_?Positive]>=2,False,s>0,Min[a,b]<=0,True,True];
can[f_,t_]:=can[f,t]=If[zero[f,t],0,ii[f,First@Sort[{t,t[[{2,1,4,3,5}]]}]]];
(* Include factorized sectors with no w dependence; numerator powers of w are reduced by IBP. *)
fac[ii[_,{a_,b_,c_,r_,0}]]:=one[a,c]one[b,r] tad^2;
fac[z_]:=z;
amp=Map[Function[row,row[[2]] Map[Function[pol,lift[row[[1]],pol]/.ii->can],row[[3]]]],KeyDrop[raw,"one"]];
targets=Union[Cases[Values[amp],_ii,Infinity]];
Print["targets ",Length[targets]," sectors ",Counts[{#[[1]],Count[#[[2]],_?Positive],Total[Clip[#[[2]]-1,{0,10}]],Total[Clip[-#[[2]],{0,10}]]}&/@targets]];
(* Generate 6 IBPs from partial_{k,l} dot {p,k,l}; row terms are shifts with linear d coefficient. *)
Do[setGram[f];qs={k,l,p+k,p+l,If[f=="H",p+k+l,k-l]};
ibp[f]=Flatten[Table[Join[{{d Boole[t===r],0,ConstantArray[0,5]}},Flatten[Table[
 With[{deriv=Expand[-2 Coefficient[qs[[j]],t]sp[qs[[j]],r]]},
 ({#[[2]],j,UnitVector[5,j]-#[[1]]}&/@CoefficientRules[deriv,vars])],{j,5}],1]],{t,{k,l}},{r,{k,l,p}}],1],{f,{"H","F"}}];
rank[ii[f_,t_]]:=rank[ii[f,t]]={Count[t,_?Positive],Total[Abs[t]],Total[Clip[-t,{0,20}]],t};
red=<||>; nrows=0;
(* sparse triangularization: list of {key, coefficient}; cancel pivot exactly *)
merge[r_]:=DeleteCases[Map[{#[[1,1]],Together[Total[#[[All,2]]]]}&,GatherBy[r,First]],{_,0}];
rowReduce[r_]:=Module[{z=r,pivot,s},
 While[z=!={},pivot=First@MaximalBy[z,rank[First[#]]&];s=pivot[[1]];
 z=DeleteCases[z,{s,_}];
 If[!KeyExistsQ[red,s],red[s]=Map[{First[#],Together[-Last[#]/Last[pivot]]}&,z];Return[]];
 z=merge[Join[z,Map[{First[#],Last[pivot] Last[#]}&,red[s]]]]]];
seed[ii[f_,t_]]:=Module[{a=Prepend[t,1]},
 Do[nrows++;rowReduce[merge[DeleteCases[Map[{can[f,t+#[[3]]],#[[1]]a[[1+#[[2]]]]}&,r],{0,_}|{_,0}]]],{r,ibp[f]}]];
reduce[z_ii]:=reduce[z]=If[!KeyExistsQ[red,z],fac[z],Collect[Total[(Last[#]reduce[First[#]])&/@red[z]],{_ii,tad},Factor]];
comps[n_,r_]:=comps[n,r]=If[r==0,{ConstantArray[0,n]},Union[Flatten[Table[(#+UnitVector[n,j])&/@comps[n,r-1],{j,n}],1]]];
seeds[f_,nt_,dots_,nums_]:=DeleteCases[Union[Flatten[Table[can[f,b+b dd-(1-b)nn],{b,Permutations[Join[ConstantArray[1,nt],ConstantArray[0,5-nt]]]},{dd,comps[5,dots]},{nn,comps[5,nums]}]]],0];
ddmax=1;ssmax=2;
Do[Module[{all,masters,sol},
 all=Union[Flatten[Table[seeds[f,nt,dots,nums],{nt,2,5},{dots,0,ddmax},{nums,0,ssmax}]],Select[targets,First[#]==f&]];
 Print["seeding ",f," ",Length[all]];
 Scan[seed,SortBy[all,rank]];
 sol=reduce/@Select[targets,First[#]==f&];masters=Union[Cases[sol,_ii,Infinity]];
 Print["pivots ",Length[red]," leaves ",masters," mem ",MemoryInUse[]]],{f,{"F","H"}}];
reduced=Map[Collect[#/.z_ii:>reduce[z],{_ii,tad},Factor]&,amp,{2}];
leaves=Union[Cases[Values[reduced],_ii,Infinity]];
image[ii[f_,t_]]:=Switch[Sort[Pick[If[f=="F",{0,0,1,1,0},{0,0,1,1,1}],t,1]],{1,1},tad^2,{0,0,1},sun0,{1,1,1},sun3,_,bad];
mapMI=Thread[leaves->(image/@leaves)];
assert["simple sunrise/tadpole leaves",FreeQ[mapMI,bad]&&AllTrue[leaves,SubsetQ[{0,1},Union[#[[2]]]]&]];
redSV=Map[Collect[#/.mapMI,{tad,sun0,sun3},Factor]&,reduced,{2}];
sv2=Collect[#,{tad,sun0,sun3},Factor]&/@Total[Values[redSV]];
Print["gauge ",Factor[D[Total[sv2],h]]];
threeMass=First[Cases[mapMI,Rule[z_,sun3]:>z]];
sunSet=Flatten@Position[threeMass[[2]],1];
down=Total[Function[pair,reduce[can[First[threeMass],Last[threeMass]+Total[UnitVector[5,#]&/@pair]]]]/@Subsets[sunSet,{2}]];
Print["shift ",Collect[down/.mapMI,{tad,sun3},Factor]];
Put[Normal[red],"pivots.m"];Put[reduced,"reduced.m"];
