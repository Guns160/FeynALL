(* d-2=2-2e. F=(a+b)(b+c)(c+a). primary sector a=1,b=x,c=xy. *)
ww=6/((1+x)(1+y)(1+x y));gg=x(1+y+x y)^3/((1+x)(1+y)(1+x y))^2;
(* eliminate log x singularity: split off integration over y in its coefficient;
   integrate Log[x] by rapidly convergent moments in (1-x)/2 instead. *)
quad[n_,wp_]:=Module[{j,mat,ev,ef},j=Table[N[i/(2 Sqrt[4 i^2-1]),wp],{i,1,n-1}];
 mat=DiagonalMatrix[ConstantArray[N[1/2,wp],n]]+DiagonalMatrix[j,1]+DiagonalMatrix[j,-1];
 {ev,ef}=Eigensystem[mat];{ev,Normalize[#][[1]]^2&/@ef}];
(* integrate y: 6 Log[2/(1+x)]/(1-x^2). Expand (1+x)^-1 Log[2/(1+x)]/(1-x) in t=(1-x)/2 *)
logX[n_]:=-(3/2)Sum[HarmonicNumber[j+1]^2/(2^j(j+1)),{j,0,n}];
sector[n_,wp_]:=Module[{nodes,weights,xx,yy,tt,weights2,regular},
 {nodes,weights}=quad[n,wp];xx=Outer[Times,nodes,ConstantArray[1,n]];yy=Transpose[xx];tt=xx yy;
 weights2=6 Outer[Times,weights,weights]/((1+xx)(1+yy)(1+tt));
 regular=Log[(1+yy+tt)^3/((1+xx)(1+yy)(1+tt))^2];
 {Total[Flatten[weights2]],Total[Flatten[weights2 regular]]+N[logX[4 n],wp]}];
nums1=sector[62,95];Print["D2 moments ",nums1];
recognize[number_,basis_]:=Module[{vec=FindIntegerNullVector[N[Prepend[basis,number],56]]},Print["relation ",vec];
 assert["small integer relation "<>str[Length[basis]],Max[Abs[vec]]<10000&&First[vec]!=0];
 -Rest[vec].basis/First[vec]];
mom={recognize[First[nums1],{Pi^2,Log[2]^2}],recognize[Last[nums1],{Pi^2 Log[2],Zeta[3],Log[2]^3}]};
(* Projective integration a=1, b=x<=1, u=(y+x)/(1+y) of log(U^3/F^2).
   Integrated u gives 4 C(x)+6 D(x)-log(x)^2/2+(2 log+ +4 log-)log x.
   C=Li2(x)-zeta2; D=Li2(-x)+zeta2/2. See README for the elementary moments. *)
zeta2=Zeta[2]; zeta3=Zeta[3]; lg=Log[2];
li2half=(zeta2-lg^2)/2;
li3half=7 zeta3/8-zeta2 lg/2+lg^3/6;
aMinus=2 zeta3;
tailHalf=lg^3+2 lg li2half+2 li3half;
aPlus=lg^3/3+aMinus-tailHalf;
aMix=(aMinus/2-aMinus-aPlus)/2;
jMinusPlus=2 li3half-(aMinus-tailHalf)/2+lg li2half-zeta2 lg;
jPlusMinus=jMinusPlus+aMix;
iMinus=(aMinus/2+jMinusPlus)/2;
iPlus=(jPlusMinus-aPlus/2)/2;
exactMom=Expand[{2(1-1/4)zeta2,
 2(4(aMix-aMinus)/2+6(aPlus-aMix)/2-(1-1/8)zeta3+2 iPlus+4 iMinus)}];
assert["analytic parameter integration vs integer reconstruction",Expand[exactMom-mom]==={0,0}];
nums2=sector[85,117];
assert["holdout gauss rule and deeper log series",Max[Abs[nums2-N[mom,110]]]<10^-94&&Max[Abs[nums1-N[mom,100]]]<10^-68];
(* dimension shift in common MSbar normalization. sun0 by two successive beta integrals *)
trunc[q_,n_]:=Expand[Normal[Series[q,{e,0,n}]]];
lead[ss_,n_]:=trunc[Exp[Sum[(-1)^j Zeta[j] e^j Total[ss[[All,1]]ss[[All,2]]^j]/j,{j,2,n}]],n];
Get["masters.wl"];
tval=First[loadMasters[e,"faMass"]];
assert["SubTropica + AMFlow vacuum",Expand[tval-trunc[lead[{{1,1}},4]/(e(1-e)),3]]===0];
{s0,s3}=loadMasters[e,"faOS"];
s0Independent=trunc[-lead[{{1,1},{2,-1},{-1,-2},{1,2},{1,-4},{-1,-3}},4](2-4e)(1-4e)/(e(1-2e)(2e-1)2e(2-3e)(1-3e)),2];
shift=Collect[down/.mapMI,{sun3,tad},Factor];
sol3=Factor[sun3/.First[Solve[shift==low,sun3]]];
lowVal=-exactMom.{1,e};
s3Independent=trunc[sol3/.{d->4-2e,tad->tval,low->lowVal},2];
assert["SubTropica + AMFlow two-loop",FullSimplify[{s0-s0Independent,s3-s3Independent}]==={0,0}];
Print["sun3 ",s3];
assert["dimensional recurrence through required depth",trunc[(shift/.{sun3->s3,tad->tval,d->4-2e})-lowVal,1]===0];
assert["exact gauge before expansion",Together[D[Total[sv2],h]]===0];
(* a4=alpha_s/(4 Pi) *)
val[q_,n_,loops_]:=trunc[Exp[loops e ell](q/.{d->4-2e,tad->tval,sun0->s0,sun3->s3}),n];
s1val=val[Factor[Total[sv1]],1,1];
mass1=val[Factor[Total[ins]],1,1];
s2val=val[Collect[Total[sv2],{sun0,tad,sun3},Factor],0,2];
Print["s1 ",s1val," mass1 ",mass1," s2 ",s2val];
(* Coupling counterterm via ghost-gluon Slavnov-Taylor. UV gluon field
   from computed transverse bubbles. Ghost field and two vertex graphs by
   leading UV angular average <l_mu l_nu/l^2>=g_mu_nu/d. *)
piUV=Factor[long0[Expand[Total[Values[KeyDrop[transverse,"heavy"]]]/x]]]/.d->4;
zA=Expand[piUV/.nl->nl+1];
(* ghost 2-point: keep p^2 in [p.(g+h kk/k^2).(p-k)]/(k-p)^2.
   ccA triangles: internal line momenta = k at log degree. External
   antighost momentum r is factored out. The AAA contraction k^a V_abm
   supplies the transverse tensor k^2 g_bm-k_b k_m. *)
uvAngle[q_]:=Expand[q/.rp^2->rr/d]/.d->4;
zc=ca uvAngle[rr+h rp^2-2(1+h)rp^2]/rr;
ccGhost=uvAngle[(1+h)rp^2]/rr;
ccGluon=uvAngle[(1+h)(rr-rp^2)]/rr;
zcc=-(ca/2)(ccGhost+ccGluon);
b0=Expand[zA+2 zc-2 zcc];
Print["UV ",zA," ",zc," ",zcc," b0 ",b0];
assert["coupling gauge independence",FreeQ[b0,h|Indeterminate|ComplexInfinity]];
z1=-s1val;
iteration=trunc[-z1 mass1,0]; coupling=trunc[b0 s1val/e,0];
z2=Expand[-s2val+iteration+coupling];
ct1=z1/.ell->0;ct1=Coefficient[ct1,e,-1]/e;
ct2=Expand[Coefficient[z2,e,-2]/e^2+(Coefficient[z2,e,-1]-ct1 e Coefficient[z1,e,0])/e];
Print["cts ",ct1," ",ct2];
zms=1+ct1 aa+ct2 aa^2;
ratio=Collect[trunc[Normal@Series[(1+aa z1+aa^2 z2)/zms,{aa,0,2}],0],aa,Expand];
Print["ratio ",ratio];
assert["pure local poles",FreeQ[ct2,ell|Pi|Log|Zeta]&&FreeQ[ratio,e]];
assert["double pole from one-loop RG",Expand[2 Coefficient[ct2,e,-2]-ct1 e (ct1 e-b0)]===0];
