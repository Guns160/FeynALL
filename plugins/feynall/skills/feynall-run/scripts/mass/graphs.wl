(* p^2=M^2=1. h=xi-1; d and all scalar products formal. *)
vars={x,y,u,v,w};
setGram[f_]:=(gram={{1,(u-x)/2,(v-y)/2},{(u-x)/2,x,If[f=="H",(w-u-v)/2,(x+y-w)/2]},
 {(v-y)/2,If[f=="H",(w-u-v)/2,(x+y-w)/2],y}});
vec[t_]:=Coefficient[t,#]&/@{p,k,l};
sp[a_,b_]:=Expand[vec[a].gram.vec[b]];
(* Wick/Clifford trace with dummy metric labels g[i]; use anticommutation
   to eliminate each repeated Lorentz label before tracing slashes. *)
tr[{}]=1;
tr[r_List]/;OddQ[Length[r]]:=0;
tr[r_List]:=Module[{j=FirstPosition[r,_g,{0},{1}],a,b,c,t},
 If[j=!={0}, t=RotateLeft[r,First[j]-1];a=First[t];t=Rest[t];b=First@FirstPosition[t,a];c=Take[t,b-1];
 Return[(-1)^(b-1)d tr[Join[c,Drop[t,b]]] + Sum[2(-1)^(i-1)tr[Join[Delete[c,i],{c[[i]]},Drop[t,b]]],{i,b-1}]]];
 Sum[(-1)^i sp[First[r],r[[i]]] tr[Delete[r,{{1},{i}}]],{i,2,Length[r]}]];
(* project scalar/vector; each heavy line gives slash + mass *)
proj[r_List]:=Module[{a=Position[r,_prop,{1}],terms},
 terms=Table[Delete[r,ss]/.prop[q_]:>q,{ss,Subsets[a]}];
 {Total[tr/@terms],Total[tr[Prepend[#,p]]&/@terms]}];
(* pair all emitted gluon stubs; momenta enter the quark chain at second end *)
pairs[{}]={{}};
pairs[r_List]:=Flatten[Table[Prepend[#,{First[r],r[[j]]}]&/@pairs[Delete[r,{{1},{j}}]],{j,2,Length[r]}],1];
bridgeQ[ps_]:=AnyTrue[Range[2 Length[ps]-1],Function[t,AllTrue[ps,#[[2]]<=t||#[[1]]>t&]]];
qtop=Join[pairs[{1,2}],pairs[Range[4]]];
rejected=Select[qtop,bridgeQ];qtop=Complement[qtop,rejected];
(* Complete g^4 valence balance. No one-point subgraphs: invariant adjoint vector vanishes. *)
(* n Q vertices on open line; internal counts 3A,4A,ccA,qqA,QQA *)
(* Model: local ordered vertex slots. kinematic rules after extracting i,g_s,
   group generators and closed-loop signs are implemented below. *)
vertices=<|"openQ"->{"Qbar","Q","A"},"AAA"->{"A","A","A"},
 "AAAA"->{"A","A","A","A"},"ghost"->{"cbar","c","A"},
 "light"->{"qbar","q","A"},"heavy"->{"Qbar","Q","A"}|>;
powers=Length[#]-2&/@Values[vertices];
stubs=Count[#,"A"]&/@Values[vertices];
counts=Select[Tuples[Range[0,4],Length[powers]],#[[1]]>=2&&#.powers==4&&
 AllTrue[#[[4;;6]],#!=1&]&&EvenQ[#.stubs]&];
Print["valences ",counts," pairs ",qtop];
raw=<||>;meta=<||>;
store[id_,f_,color_,den_,num_,routing_]:=Module[{poly,ar},
 ar=Map[Cancel[#/den]&,num];
 poly=Map[Expand,ar];
 raw[id]={f,color,poly};meta[id]=<|"family"->f,"weight"->str[color],"lines"->routing,"den"->str[den],"SV"->(str/@(Factor/@num))|>;
 Print[id," terms ",Length/@poly]];
setGram["H"];
Do[Module[{n=Length[ps],mom={k,l},moms,weights,lines,den,tag,col,num},
 moms=Table[p+Sum[If[ps[[j,1]]<=i<ps[[j,2]],mom[[j]],0],{j,n}],{i,2 n-1}];
 den=Times@@Take[{x,y},n] Times@@((sp[#,#]-1)&/@moms);
 {tag,col}=Which[n==1,{"one",cf},moms[[1]]===Last[moms],{"nested",cf^2},True,{"cross",cf(cf-ca/2)}];
 num=Total@Table[lines=Range[2 n];weights=1;
 Do[lines[[ps[[j]]]]=ConstantArray[If[mask[[j]]==1,weights*=h/sp[mom[[j]],mom[[j]]];mom[[j]],g[j]],2],{j,n}];
 weights proj[Riffle[lines,prop/@moms]],{mask,Tuples[{0,1},n]}];
 store[tag,If[n==1,"O","H"],col,den,num,str[{ps,moms}]]],{ps,qtop}];
(* Three-gluon rule as sum over metric pairs. When contracting with h q q/q^2,
   feed the momentum into both ends; an uncontracted metric joins two gammas. *)
setGram["F"];
cyc=NestList[RotateLeft,{1,2,3},2];
yterm[qs_,mask_,{a_,b_,c_}]:=Module[{r=qs,z=1,t=qs[[a]]-qs[[b]]},
 Switch[mask[[{a,b}]],{0,0},r[[a]]=r[[b]]=g[1],{0,1},r[[a]]=r[[b]],{1,0},r[[b]]=r[[a]],{1,1},z*=sp[r[[a]],r[[b]]]];
 If[mask[[c]]==0,r[[c]]=t,z*=sp[t,r[[c]]]];
 z proj[Riffle[r,{prop[p+k],prop[p+l]}]]];
If[MemberQ[counts,{3,1,0,0,0,0}],
 store["Y","F",-cf ca/2,x y u v w,
 Total[Table[(Times@@({h/x,h/w,h/y}^mask))Total[yterm[{k,l-k,-l},mask,#]&/@cyc],{mask,Tuples[{0,1},3]}]],
 "QQQ; all incoming at AAA: {k,l-k,-l}"]];
(* Tensor contraction for the gluon polarization. A metric is an edge, each
   summed label has degree 2; paths terminate on momenta, cycles give d. *)
metric[edges_]:=Module[{r=edges,j,ends,prod=1},
 Do[j=Flatten[Position[r,g[i],{2}]];j=j[[1;;-1;;2]];
 If[First[j]==Last[j],prod*=d;r=Delete[r,First[j]],
 ends=DeleteCases[Flatten[r[[j]]],g[i]];r=Append[Delete[r,List/@j],ends]],{i,6}];
 prod Times@@(sp@@#&/@r)];
bubbleVV[long_]:=Module[{q={k,-l,l-k},vv,pol},
 vv[n_]:=Table[With[{a=t[[1]],b=t[[2]],c=t[[3]]},{{g[n+a],g[n+b]},{g[n+c],q[[a]]-q[[b]]}}],{t,cyc}];
 Total@Table[pol=Flatten[Table[If[m[[i]]==0,{{g[i],g[3+i]}},{{g[i],q[[i]]},{g[3+i],q[[i]]}}],{i,3}],1];
 (Times@@({-1/x,h/y,h/w}^m)) Total[metric[Join[pol,#[[1]],#[[2]]]]&/@Tuples[{vv[0],vv[3]}]],
 {m,If[long,{{1,0,0},{1,0,1},{1,1,0},{1,1,1}},Tuples[{0,1},3]]}]];
outer=proj[{g[1],prop[p+k],g[1]}]-proj[{k,prop[p+k],k}]/x;
longs=<||>;transverse=<||>;
Do[Module[{f,den,piT,piL,clr,tag,r,s,m},
 Which[cc[[3]]==1,Continue[],
 cc[[2]]==2,tag="AA";clr=cf ca/2;f="F";setGram[f];den=x^2 u y w;piT=bubbleVV[False];piL=-bubbleVV[True],
 cc[[4]]==2,tag="ghost";clr=-cf ca;f="F";setGram[f];den=x^2 u y w;piL=sp[k,l]sp[k,l-k]/x;piT=sp[l,l-k]-piL,
 Max[cc[[5;;]]]==2,m=cc[[6]]/2;f=If[m==1,"H","F"];setGram[f];tag=If[m==1,"heavy","light"];clr=-cf tf If[m==1,1,nl];
 {r,s}=If[m==1,{p+l,p+l+k},{-l,k-l}];den=x^2 u If[m==1,v w,y w];
 piL=4(2 sp[k,r]sp[k,s]/x+m^2-sp[r,s]);piT=4((2-d)sp[r,s]+d m^2)-piL,
 True,Continue[]];
 transverse[tag]=clr/cf Expand[piT/((d-1)den/(x^2 u))];
 longs[tag]={f,clr,Expand[piL/(den/(x^2 u))]};
 store[tag,f,clr,den,outer piT/(d-1),str[cc]<>" transverse bubble(k), Q(p+k)"]],{cc,Select[counts,First[#]==2&]}];
assert["1PI graph census",Length[raw]==8&&Length[rejected]==1&&Length[counts]==7];
native=Lookup[Import["insertions.json","RawJSON"],"key"];
assert["FeynArts vs Wick",Sort[native]===Sort[Append[Keys[raw],"scaleless"]]];
raw=KeyTake[raw,DeleteCases[native,"scaleless"]];
Export["diagrams.json",meta,"RawJSON"];
