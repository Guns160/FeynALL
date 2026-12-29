(* Oriented Wick contractions of -e fbar gamma.A f; external photon=0. *)
ClearAll[pairings,onePI,vertexList];
pairings[{}]={{}};
pairings[v_List]:=Flatten[Table[Prepend[#, {First[v],j}]& /@ pairings[DeleteCases[Rest[v],j]],{j,Rest[v]}],1];
onePI[w_]:=And@@Table[Intersection[Take[w,i],Drop[w,i]]=!={},{i,Length[w]-1}];
vertexList[n_]:=Flatten[Table[Module[{w=ConstantArray[0,2 n+1]},Do[w[[pairs[[i]]]]=i,{i,n}];w],{j,2 n+1},{pairs,pairings[Delete[Range[2 n+1],j]]}],1];
all=Join[vertexList[1],vertexList[2]];
selected=Select[all,onePI];
se=DeleteDuplicates[DeleteCases[#,0]& /@ selected];
(* Breit frame. code 0 is probe, positive IDs contract with the same ID;
   slash vectors are {p,n,k,l} components. Every slash + mass is expanded. *)
ClearAll[tr,sc];
vP={1,0,0,0}; vN={0,1,0,0};mom={vP,vN,UnitVector[4,3],UnitVector[4,4]};
gram={{1,0,pk,pl},{0,-1,nk,nl},{pk,nk,kk,kl},{pl,nl,kl,ll}};
sc[a_,b_]:=sc[a,b]=Expand[a.gram.b];
tr[{}]=1;
tr[w_List]/;OddQ[Length[w]]:=0;
tr[w_List]:=tr[w]=Module[{i,j,a,z,u,b},
 If[AnyTrue[w,IntegerQ],
  i=First@FirstPosition[w,_Integer,{}, {1}]; z=RotateLeft[w,i-1];
  j=First@FirstPosition[Rest[z],First[z],{},{1}]-1;
  u=Take[Rest[z],j]; b=Drop[z,j+2];
  (* gamma_mu u gamma^mu = (-1)^j d u + 2 sum_i (-1)^(j-i) u_i u_before u_after *)
  (-1)^j d tr[Join[u,b]]+2 Sum[(-1)^(j-r) tr[Join[{u[[r]]},Delete[u,r],b]],{r,j}],
  a=First[w]; Sum[(-1)^r sc[a,w[[r]]] tr[Delete[Rest[w],r-1]],{r,2,Length[w]}]]];
(* Expand products in t through t^2. For a slash use scalar mass or any nonzero Taylor component. *)
ClearAll[av,traceSeries,chain,reduceVars,proj,integrand];
av[expr_]:=Expand[expr]/.{nk^2->(pk^2-kk)/(d-1),nl^2->(pl^2-ll)/(d-1),nk nl->(pk pl-kl)/(d-1)};
traceSeries[factors_,max_]:=Module[{rec},
 rec[{},w_,r_]:=If[r<0,0,tr[w]];
 rec[{s_Integer,b___},w_,r_]:=rec[{b},Append[w,s],r];
 rec[{s_List,b___},w_,r_]:=s[[1]] rec[{b},w,r]+Sum[If[r<s[[i,3]]||s[[i,1]]===0,0,s[[i,1]] rec[{b},Append[w,s[[i,2]]],r-s[[i,3]]]],{i,2,Length[s]}];
 rec[z_,w_,r_]/;r<0:=0;
 rec[factors,{},max]];
slash[m_,v_,a_,b_]:={m,{1,v,0},{a,vN,1},{b,vP,2}};
vars={da,db,dc,dd,de};
reduceVars[e_]:=Cancel[e/.{kk->da,ll->db,pk->(dc-da)/2,pl->(dd-db)/2,kl->(de-dc-dd)/2}];
chain[w_,mass_,self_:False]:=Module[{s={0,0},line={},den=1,dr=0,ix,v,sig,fac},
 sig=If[self,h,t/2];
 Do[AppendTo[line,w[[j]]];If[w[[j]]==0,sig=-sig,s[[w[[j]]]]=1-s[[w[[j]]]]];
 If[j<Length[w], v=vP+s[[1]] mom[[3]]+s[[2]] mom[[4]];
 ix={dc,dd,de}[[s.{1,2}]]+1-mass^2; den*=ix;
 dr-=2 sig If[self,sc[v,vP],sc[v,vN]]/ix;
 fac=If[self,{mass,{1,v,0},{h,vP,1}},slash[mass,v,sig,t^2/8]];
 AppendTo[line,fac]],{j,Length[w]}];
 {line,den da If[MemberQ[w,2],db,1],dr}];
(* Two exact columns for gamma^mu and gamma^mu - E p^mu (Gordon). *)
energy=Sqrt[1+t^2/4];
vpOut=energy vP+t vN/2; vpIn=energy vP-t vN/2;
mat=Map[FullSimplify,{
 {tr[{vpOut,0,vpIn,0}]+tr[{0,0}],tr[{vpOut,vP}]+tr[{vpIn,vP}]},
 {tr[{vpOut,vP}]+tr[{vpIn,vP}],tr[{vpOut,vpIn}]+1}},{2}].{{1,1},{0,-energy}};
ratio=Normal[Series[mat[[1,1]]/mat[[2,1]],{t,0,2}]];
pauli=Coefficient[Normal[Series[mat[[1,2]]-ratio mat[[2,2]],{t,0,2}]],t,2];
proj[w_,mass_:1]:=Module[{a,b,den,dr,line,outer,ab,diff,mag,charge},
 {line,den,dr}=chain[w,mass]; outer={slash[1,vP,t/2,t^2/8],Sequence@@line,slash[1,vP,-t/2,t^2/8]};
 a=traceSeries[Append[outer,0],2];
 b=traceSeries[Replace[outer,0-> {0,{1,vP,0}},{1}],2];
 diff=Expand[a-ratio b];
 If[Expand[diff/.t->0]=!=0,Print["Bad projector",w];Exit[2]];
 mag=av[Coefficient[diff,t,2]+(dr/.t->1) Coefficient[diff,t,1]];
 charge=(b/.t->0)/2;
 {reduceVars[charge]/den, reduceVars[mag]/(pauli den)}];
selfGrad[w_,mass_:1]:=Module[{line,den,dr,b},
 {line,den,dr}=chain[w,mass,True];
 b=traceSeries[Prepend[line,{1,{1,vP,0}}],1];
 {reduceVars[b/.h->0]/den,reduceVars[Coefficient[b(1+dr),h]]/den}];
