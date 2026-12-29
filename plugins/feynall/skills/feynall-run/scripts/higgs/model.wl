(* Restricted vertices of the specified theory. One directed cycle rooted at H.
   Use units M=1, momenta up and vq with p.q=1. At a G emission change k to l. *)
model = <|"Nc"->3,"nl"->5,"Qt"->"2/3", "xi"->1,
 "Lint"->"-tbar (m0 H/vev + e Qt slash(A) + gs Ta slash(Ga)) t",
 "vertices"-><|"H"->"-i m0/vev", "P"->"-i e Qt gamma(mu)",
 "Q"->"-i e Qt gamma(nu)","G"->"-i gs Ta gamma(rho)",
 "M"->"-i deltaM", "YukawaCT"->"H vertex times deltaM/M"|>,
 "propagators"-><|"top"->"i (slash(r)+m0)/(r^2-m0^2+i0)","gluon"->"-i delta_ab g(rho,sigma)/(h^2+i0)"|>,
 "external"->"H(up+vq) incoming, P(up,mu), Q(vq,nu) outgoing; null p,q, p.q=1; momenta in units of M",
 "discard"->{"no W; light flavours have no H or photon vertex here", "vacuum components cancel in normalized connected amplitude", "single gluon between different cycles, or gluon tadpole attachment: tr(Ta)=0", "extra dressed gluon requires higher gs order"}|>;
wickWords[n_] := (Prepend[#, "H"]& /@ Permutations[Join[{"P","Q"},ConstantArray["G",2(n-1)]]]);
inputs=Import["insertions.json","RawJSON"];
words[n_] := Characters /@ Lookup[Select[inputs, #["loop"]==n&],"key"];
If[!And@@Table[Sort[words[n]]===Sort[wickWords[n]],{n,2}],Print["FeynArts vs Wick mismatch"];Exit[5]];
route[w_] := FoldList[Plus,{1,0,0,0},Module[{dir=1},Map[Switch[#,
 "P",{0,0,-1,0}, "Q",{0,0,0,-1}, "M",{0,0,0,0}, "G",dir=-dir;{dir,-dir,0,0}]&,Rest[w]]]];
(* FeynCalc d-dimensional traces on independent line momenta before routing. *)
lines={r1,r2,r3,r4,r5};
projectors={{mu,mu},{p,p},{p,q},{q,p},{q,q}};
labels={"g","pp","pq","qp","qq"};
chain[w_,pr_] := Module[{f,vec},
 vec[a_] := If[MemberQ[{p,q},a],GSD[a],GAD[a]];
 f=Flatten[MapIndexed[Function[{name,id},Join[Switch[name,"H"|"M",{},"P",{vec[pr[[1]]]},"Q",{vec[pr[[2]]]},"G",{GAD[rho]}],{1+GSD[lines[[First[id]]]]}]],w]];
 DiracTrace[Dot@@f]];
spin[w_,pr_] := DiracSimplify[chain[w,pr]] /. D->dim;
(* Uncontracted amplitudes in units M=1, before the loop measures. *)
amplitude[w_] := Module[{n=Length[w],ng=Count[w,"G"],nm=Count[w,"M"],mom},
 mom=Take[lines,n];
 -(-I/vev) (-I ee qt)^2 (-I gs)^ng (-I deltaM)^nm I^n (-I)^(ng/2) colour[1+ng/2] *
 chain[w,{mu,nu}]/((SPD[k-l]+I eta)^(ng/2) Times@@(SPD[#]-1+I eta&/@mom))];
(* Keep D in Pair tags until all scalar products have been translated. *)
tracePoly[w_,pr_] := Module[{coords,gram,prod,raw},
 coords=AssociationThread[Join[Take[lines,Length[w]],{p,q}],
   Join[(# {1,1,u,v}& /@ route[w]),{{0,0,1,0},{0,0,0,1}}]];
 gram={{kk,kl,kp,kq},{kl,ll,lp,lq},{kp,lp,0,1},{kq,lq,1,0}};
 prod[a_,b_] := coords[a].gram.coords[b];
 raw=spin[w,pr];
 Expand[raw /. Pair[Momentum[a_,dim],Momentum[b_,dim]]:>prod[a,b]]];
colour[1]=model["Nc"];
colour[2]=SUNSimplify[SUNTrace[SUNT[adj,adj]],SUNNToCACF->False] /. SUNN->model["Nc"];
cf=colour[2]/colour[1];
(* On-shell self energy: combine x[(P-h)^2-1]+(1-x)h^2, shift h->h+xP. *)
osNum=Expand[(DiracSimplify[DiracTrace[(1+GSD[os]).GAD[rho].(1+(1-x)GSD[os]).GAD[rho]]]/4) /.
 Pair[Momentum[os,D],Momentum[os,D]]->1 /. D->4-2 ep];
osInt=Factor[Integrate[osNum x^(-2 ep),{x,0,1},Assumptions->0<ep<1/2]];
