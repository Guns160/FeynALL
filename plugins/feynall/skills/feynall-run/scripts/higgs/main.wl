$HistoryLength=0; FR$Parallel=False; $FeynCalcStartupMessages=False; $LoadAddOns={};
Quiet[Needs["FeynCalc`"],FrontEndObject::notavail];
$IterationLimit=10000000;
Get["model.wl"]; Get["vacuum.wl"];
Print["begin ",cf," ",osInt];
all=Join[words[1],words[2]];
projs=AssociationThread[StringJoin/@all,calc/@all];
summed=Table[Map[Factor,Total[Lookup[projs,StringJoin/@words[n]]],{2}],{n,2}];
ctWords=Flatten[Table[Insert[w,"M",pos],{w,words[1]},{pos,2,4}],1];
insertions=AssociationThread[StringJoin/@ctWords,calc/@ctWords];
amplitudes=Join[Association@Table[StringJoin[w]->amplitude[w],{w,Join[all,ctWords]}],
 Association@Table["Y"<>StringJoin[w]->deltaM amplitude[w],{w,words[1]}]];
Put[amplitudes,"amplitudes.m"];
Put[{projs,summed,insertions},"bare.m"];
Get["finish.wl"];
