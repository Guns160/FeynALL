(* Isotropic integration in d dimensions. For null reference vectors p,q with
   p.q=1, <(p.X)^n (q.Y)^n> is harmonic in X. Determine it by the Laplacian
   and the isotropic X=Y moment, then polarize in X=k+t l, Y=k+z l. *)
doubleDen[n_] := Product[dim+2 j,{j,0,n-1}];
harm[n_] := harm[n]=Module[{c={1},f,xx,xy,yy,t,z},
 Do[AppendTo[c,Cancel[-Last[c](n-2 j+2)(n-2 j+1)/(2 j (dim+2 n-2 j-2))]],{j,Floor[n/2]}];
 xx=kk+2 t kl+t^2 ll; yy=kk+2 z kl+z^2 ll; xy=kk+(t+z)kl+t z ll;
 f=Expand[Sum[c[[j+1]] (xx yy)^j xy^(n-2 j),{j,0,Floor[n/2]}]];
 Table[Factor[n! Coefficient[Coefficient[f,t,i],z,h]/(Binomial[n,i] Binomial[n,h] doubleDen[n] Total[c])],{i,0,n},{h,0,n}]];
angle[a_,b_,c_,e_] := If[a+b!=c+e,0,harm[a+b][[b+1,e+1]]];

(* Measure d^d k/(i Pi^(d/2)). Strip Gamma(ep) per loop, poles restored later.
   IBP d_k.k on a tadpole; d_k.(k-l) on the connected vacuum. *)
tad[a_Integer] /; a<=0 := 0;
tad[1]=2/(dim-2);
tad[a_Integer] /; a>1 := tad[a]=Factor[(dim/2-a+1)/(a-1) tad[a-1]];
km[a_,s_] := km[a,s]=Sum[Binomial[s,j] tad[a-j],{j,0,s}];
(* c<=0: expand h^(2r)=(k^2+l^2-2k.l)^r; odd angular terms vanish. *)
productVac[a_,b_,r_] := Sum[Multinomial[i,r-i-2 j,2 j] 4^j Factorial2[2 j-1]/doubleDen[j] km[a,i+j] km[b,r-i-j],{j,0,Floor[r/2]},{i,0,r-2 j}];
sun[a_,b_,c_] := sun[a,b,c]=Which[a<=0 || b<=0,0,
 c<=0,Factor[productVac[a,b,-c]],
 c>0,Factor[a (sun[a+1,b,c-1]-sun[a+1,b-1,c])/(dim-2 c-a)]];
(* numerator scalar products -> shifts of powers of D1=k^2-1,D2=l^2-1,D3=(k-l)^2 *)
reduce[loops_,a_,b_,i_,j_,h_] := reduce[loops,a,b,i,j,h]=Module[{num,rules},
 num=(1+da)^i (1+db)^j ((2+da+db-dc)/2)^h;
 rules=CoefficientRules[num,{da,db,dc}];
 Factor[Total[Map[Function[item,With[{s=First[item]},
 Last[item] If[loops==1,tad[a-s[[1]]],sun[a-s[[1]],b-s[[2]],1-s[[3]]]]]],rules]]]];
radial[loops_,a_,b_,r_] := radial[loops,a,b,r]=Module[{poly},
 poly=angle@@Take[r,4] kk^r[[5]] ll^r[[6]] kl^r[[7]];
 Factor[Total[Map[Function[item,Last[item] reduce[loops,a,b,Sequence@@First[item]]],CoefficientRules[poly,{kk,ll,kl}]]]]];

(* Series inversion of the full denominator polynomial at fixed u,v.
   Off-diagonal Ward tests require moments up to 4 in one variable. *)
shift[vec_] := With[{isK=First[vec]==1}, If[isK,ia,ib] (2 vec[[3]] u If[isK,kp,lp]+2 vec[[4]] v If[isK,kq,lq]+2 vec[[3]] vec[[4]] u v)];
variables={kp,lp,kq,lq,kk,ll,kl,ia,ib};
invSeries[w_] := Module[{routeList=route[w],den,base,inv},
 base=Times@@(If[First[#]==1,ia,ib]& /@ routeList);
 den=CoefficientRules[Times@@(1+shift[#]& /@ routeList)-1,{u,v}];
 inv[0,0]=base;
 inv[m_,n_] := inv[m,n]=Expand[-Total[Map[Function[t,With[{ij={m,n}-First[t]},
    If[Min[ij]<0,0,Last[t] (inv@@ij)]]],den]]];
 Table[inv[m,n],{m,0,4},{n,0,4}]];
contract[loops_,poly_] := Module[{terms=CoefficientRules[poly,variables]},
 Factor[Total[Map[Function[item,With[{r=First[item]},
 Last[item] radial[loops,r[[8]],r[[9]],Take[r,7]]]],terms]]]];
(* For pp one needs the q_mu q_nu component -> u^(n-1) v^(n+1),
   for qq the p_mu p_nu component -> u^(n+1) v^(n-1). *)
powers={{0,0},{-1,1},{0,0},{0,0},{1,-1}};
calc[w_] := Module[{loops=1+Count[w,"G"]/2,inv,result,records={},raw,terms,indices},
 inv=invSeries[w];
 result=Table[
 raw=tracePoly[w,projectors[[id]]]; AppendTo[records,raw];
 terms=CoefficientRules[raw,{u,v}];
 Table[indices=n+powers[[id]];
 contract[loops,Total[Map[Function[t,With[{ij=indices-First[t]},
   If[Min[ij]<0,0,Last[t] inv[[ij[[1]]+1,ij[[2]]+1]]]]],terms]]],{n,0,3}],{id,5}];
 If[!FreeQ[result,_Pair|_DiracTrace|_contract|_invSeries|_CoefficientRules|_sun|_tad|_radial|_reduce],Print["unreduced: ",w];Exit[2]];
 Put[{w,route[w],records,inv,result},StringJoin[w]<>".m"];
 Print[StringJoin[w],"  ",Round[SessionTime[],.1]," s  ",Round[MemoryInUse[]/10^6]," MB"];
 result];
