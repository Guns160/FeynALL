$HistoryLength=0; FR$Parallel=False; $FeynCalcStartupMessages=False;
Quiet[Needs["FeynCalc`"],FrontEndObject::notavail];
str[v_] := ToString[v,InputForm,PageWidth->Infinity];
checks = <||>; longGluon=False;
check[label_,cond_] := (AssociateTo[checks,If[longGluon,"xi ",""]<>label->TrueQ[cond]];If[!TrueQ[cond],Print["FAIL ",label," ",Short[cond]];Exit[3]]);
MemoryConstrained[
 Get["model.wl"];
 Get["vacuum.wl"];
 graphs=process[#,4]&/@words;
 Print["two-loop projection: ",str[Factor/@Total[Rest[Lookup[graphs,"P"]]]]];
 xiGraphs=Block[{longGluon=True},process[#,4]&/@Select[words,MemberQ[#,g]&]];
 Put[{graphs,xiGraphs,reduction},"all.m"];
 Get["assemble.wl"];
 ,1700000000,Print["memory limit"];Exit[9]];
