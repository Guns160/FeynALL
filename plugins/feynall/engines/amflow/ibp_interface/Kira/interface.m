(* ::Package:: *)

(* ::Subsubsection::Closed:: *)
(*begin*)


BeginPackage["Kira`", {"AMFlow`"}];


$KiraExecutable::usage = "path to kira executable.";
$FermatExecutable::usage = "path to fermat executable.";
$RatracerExecutable::usage = "path to ratracer executable.";


Begin["`Private`"];


(*Enable the use of WSL within Windows operation system*)
wslQ:=StringMatchQ[$KiraExecutable,"\\<WSL-path>"~~___];
wsl:=If[wslQ,"wsl",Nothing];
(*In Windows, WSL files are in the director: "\\<WSL-path>Ubuntu\\..."*)
pathChange:=If[wslQ,"/"<>FileNameJoin[FileNameSplit[#][[2;;-1]],OperatingSystem->"Unix"]&,Identity];
(*In WSL, Windows files "X:\\..." is in the directory: "/mnt/x/..."*)
fileNameJoin:=If[wslQ,
	StringReplace[FileNameJoin[{#[[1]]//FileNameSplit,#[[2;;-1]]}//Flatten,OperatingSystem->"Unix"],
		c_~~":":>"/mnt/"<>ToLowerCase[c]]&,
	FileNameJoin
];

kiraExecutable:=$KiraExecutable//pathChange;
fermatExecutable:=$FermatExecutable//pathChange;
ratracerExecutable:=$RatracerExecutable//pathChange;

runCommand[comm_, opts___]:=If[wslQ,
	RunCommand["Sequence"["wsl",All,"export FERMATPATH=\""<>fermatExecutable<>"\""<>"
"<>StringJoin[Riffle[comm," "]]],opts],
	RunCommand[comm, opts]
];
(*Must use OpenWrite[...,BinaryFormat\[Rule]True], orelse \n will be changed to \r\n in Windows*)


Family := AMFlowInfo["Family"];
Loop := AMFlowInfo["Loop"];
IndepLeg := Select[AMFlowInfo["Leg"], !MemberQ[Keys[AMFlowInfo["Conservation"]], #]&];
SPToSTU:= Module[{complete,keys,values,bare,full},
If[IndepLeg === {}, Return[{}]];
complete = Outer[Times, IndepLeg, IndepLeg]//Flatten//DeleteDuplicates;
keys = Expand[Keys[AMFlowInfo["Replacement"]]/.AMFlowInfo["Conservation"]];
values = Values[AMFlowInfo["Replacement"]];
bare = Coefficient[#, complete]&/@keys;
full = Append[Transpose[bare],values]//Transpose;
If[MatrixRank[bare]<Length[complete], Print["SPToSTU: insufficient replacement rules for all independent external scalar products."]; Abort[]];
If[MatrixRank[full]>Length[complete], Print["SPToSTU: inconsistent replacement rules."]; Abort[]];
Thread[complete -> RowReduce[full][[;;Length[complete], -1]]]
]/.IBPRule;
Propagator := AMFlowInfo["Propagator"]/.AMFlowInfo["Conservation"]/.IBPRule;
Cut := If[Head[AMFlowInfo["Cut"]]===List, AMFlowInfo["Cut"], ConstantArray[0, Length[Propagator]]];
IBPRule := If[!TrueQ[ComplexMode], AMFlowInfo["Numeric"], Select[AMFlowInfo["Numeric"], Im[#[[2]]]===0&]];
CompensateRule := Complement[AMFlowInfo["Numeric"], IBPRule];
NThread := AMFlowInfo["NThread"];


$AuxLeg:=Symbol[ToStringInput[Family]<>"AuxLeg"];
Leg:=If[IndepLeg=!={}, Append[IndepLeg, $AuxLeg], {}];
Conservation:=If[IndepLeg=!={}, {$AuxLeg -> -Total[IndepLeg]}, {{}}];


STUToSP:=Block[{right, var, col, mat, group},
right = Values[SPToSTU];
var = Variables[right];
If[var==={}, Return[{}]];
{col, mat} = CoefficientArrays[right, var]//Normal;
group = MaximalGroup[mat];
Solve[Thread[Keys[SPToSTU]==Values[SPToSTU]][[group]], var][[1]]//Expand];


MassScale:=Join[Variables[Values[SPToSTU]], Complement[Variables[Propagator], Loop, IndepLeg]]//DeleteDuplicates;


$CTX = $Context;
ep = Symbol["Global`eps"];


(* ::Subsubsection::Closed:: *)
(*kira*)


KiraConfig[dir_] := Module[{famtemp, kintemp, ListToString, name, loop, top, props, cut, leg, momcon, kin, rep, rule},
famtemp = StringToTemplate[{
"integralfamilies:
  - name: \"`name`\"
    loop_momenta: [`loop`]
    top_level_sectors: [`top`]
    propagators:`props`
    cut_propagators: [`cut`]"}];

kintemp = StringToTemplate[{
"kinematics:
  incoming_momenta: [`leg`]
  outgoing_momenta: []
  momentum_conservation: [`momcon`]
  kinematic_invariants:`kin`
  scalarproduct_rules:`rep`"}];

ListToString[list_] := StringJoin @ Riffle[ToStringInput /@ list, ", "];
name = ToStringInput[Family];
loop = ListToString[Loop];
top = ToStringInput[Total @ Table[If[TopSector[[i]] === _, Power[2, i - 1], 0], {i, Length @ TopSector}]];
props = StringJoin["\n      - [ \"" <> ToStringInput[#] <> "\", 0 ]"& /@ Propagator];
cut = ListToString[Flatten[Position[Cut, 1]]];
leg = ListToString[Leg];
momcon = ListToString[List @@ Conservation[[1]]];
kin = StringJoin["\n    - [" <> ToStringInput[#] <> ", 2]"& /@ MassScale];
rep = StringJoin[Which[
Head[#[[1]]] === Power, "\n    - [[" <> ToStringInput[#[[1, 1]]] <> "," <> ToStringInput[#[[1, 1]]] <> "], " <> ToStringInput[Expand[#[[2]]]] <> "]",
Head[#[[1]]] === Times, "\n    - [[" <> ToStringInput[#[[1, 1]]] <> "," <> ToStringInput[#[[1, 2]]] <> "], " <> ToStringInput[Expand[#[[2]]]] <> "]",
True, Print["KiraConfig: unknown replacement rule" -> {#}]; Abort[]]& /@ SPToSTU];

rule = <|
"name" -> name,
"loop" -> loop,
"top" -> top,
"props" -> props,
"cut" -> cut,
"leg" -> leg,
"momcon" -> momcon,
"kin" -> kin,
"rep" -> rep|>;

CreateDir[FileNameJoin[{dir, "config"}]];
FileTemplateApply[famtemp, rule, FileNameJoin[{dir, "config", "integralfamilies.yaml"}]];
FileTemplateApply[kintemp, rule, FileNameJoin[{dir, "config", "kinematics.yaml"}]];
];


(*sectorseeds: {{sec1, s1, d1}, {sec2, s2, d2}, ...}*)
WriteSectorSeeds[dir_, sectorseeds_, mode_] := Block[{file, out},
file = FileNameJoin[{dir, "jobs.yaml"}];
out = {" - kira2math:", "    target:", "     - [" <> ToStringInput[Family] <> ", target]"};
WriteStringSafe[StringJoin @ StringRiffle[Flatten @ {
"jobs:",
" - reduce_sectors:",
"    reduce:",
"      - {topologies: [" <> ToStringInput[Family] <> "], sectors: [" <> ToStringInput[#[[1]]] <> "], r: " <> ToStringInput[JPropFromSectorNumber[#[[1]]] + #[[3]]] <> ", s: " <> ToStringInput[#[[2]]] <> ", d: " <> ToStringInput[#[[3]]] <> "} # " <> ToStringInput[JPropFromSectorNumber[#[[1]]]]& /@ sectorseeds,
"    select_integrals:",
"      select_mandatory_list:",
"        - [" <> ToStringInput[Family] <> ", target]",
"    preferred_masters: preferred",
"    integral_ordering: " <> ToStringInput[$IntegralOrder],
If[mode === "Symmetry", {}, {"    truncate_sp:", "      - {l : " <> ToStringInput[JPropFromSectorNumber[sectorseeds[[All, 1]]]] <> "}"}], (*kira 3.0 has a conflict between truncate_sp and run_symmetries*)
Switch[mode, "Symmetry", {
"    run_symmetries: true"},
"Masters", {
"    run_initiate: masters"},
"Kira", {
"    run_initiate: true",
"    run_triangular: true",
"    run_back_substitution: true", out},
"FireFly", {
"    run_initiate: true",
"    run_firefly: true", out},
"Mixed", {
"    run_initiate: true",
"    run_triangular: true",
"    run_firefly: back", out},
"NoFactorScan", {
"    run_initiate: true",
"    run_triangular: true",
"    run_firefly: back",
"    factor_scan: false", out},
"Ratracer", {
"    run_initiate: input"},
"FastRec", {
"    run_initiate: true",
"    data_file: true"},
_, Print[StringTemplate["WriteSectorSeeds: unknown reduction mode for Kira: `1`. Use \"Kira\" instead."][ToStringInput[mode]]]; {
"    run_initiate: true",
"    run_triangular: true",
"    run_back_substitution: true", out}]}, "\n"], file];
];


ReadSectorSeeds[dir_] := Block[{read},
read = StringSplit[StringDelete[ReadString[FileNameJoin[{dir, "jobs.yaml"}]], {"[", "]", "{", "}", ","}], "\n"];
ToExpression[StringSplit[#, " "][[{5, 9, 11}]]]& /@ Select[read, StringContainsQ[#, "topologies"]&]
];


RunKira[dir_, mode_ : "Kira"] := Block[{paraopt, ruleopt},
If[mode =!= "Masters", DeleteDir[FileNameJoin[{dir, "firefly_saves"}]]];
DeleteDir[FileNameJoin[{dir, "tmp"}]];
DeleteDir[FileNameJoin[{dir, "results"}]];
If[mode === "Symmetry" && FileExistsQ[#], DeleteFile[#]]& @ FileNameJoin[{dir, "sectormappings", "auxiliary.yaml"}];
paraopt = "-p" <> ToStringInput[NThread];
ruleopt = If[#[[1]] =!= ep, "-s" <> ToStringInput[#[[1]]] <> "=" <> ToStringInput[#[[2]]], "-sd=" <> ToStringInput[4 - 2 * #[[2]]]]& /@ FilterRules[IBPRule, Prepend[MassScale, ep]];
runCommand[{kiraExecutable, paraopt, "jobs.yaml", Sequence @@ ruleopt}, ProcessDirectory -> dir, ProcessEnvironment -> Append[GetEnvironment[], "FERMATPATH" -> fermatExecutable]]
];


RunRatracer[dir_] := Block[{variables, masters, target, cmdfunc},
variables = StringRiffle[ToStringInput /@ (Complement[Join[MassScale, {ep, 1}], Keys[IBPRule]] /. ep -> Symbol["Global`d"]), "*"]; (*this is to tell Ratracer how many variables there are*)
masters = StringDelete[ToStringInput[#], " "]& /@ (ReadMasters[dir] /. AMFlowToKira[]);
target = StringDelete[ToStringInput[#], " "]& /@ (ReadTarget[dir] /. AMFlowToKira[]);
WriteStringSafe[StringJoin @ MapThread[StringTemplate["RATRACERmaster@``*(" <> variables <> ")\n``*(-" <> variables <> ")\n\n"][#1, #2]&, {Range[Length[masters]], masters}], FileNameJoin[{dir, "master-equations.txt"}]];
WriteStringSafe[StringJoin @ (StringTemplate["CO[``,*]\n"] /@ target), FileNameJoin[{dir, "output-list.txt"}]];
cmdfunc = Flatten @ {
ratracerExecutable,
If[#[[1]] =!= ep, {"set", ToStringInput[#[[1]]], ToStringInput[#[[2]]]}, {"set", "d", ToStringInput[4 - 2 * #[[2]]]}]& /@ FilterRules[IBPRule, Prepend[MassScale, ep]],
{"load-equations", #}& /@ Prepend[FileNames[FileNameJoin[{dir, "input_kira/*/*kira.gz"}]], "master-equations.txt"],
"solve-equations",
"choose-equation-outputs",
{"keep-outputs", "output-list.txt"},
"optimize",
"finalize",
If[variables === "1" (*----> no variables*), 
{"reconstruct0", "--to=ibp-tables.txt", "--threads=" <> ToStringInput[NThread]},
{"reconstruct", "--to=ibp-tables.txt", "--threads=" <> ToStringInput[NThread], "--inmem", (*"--factor-scan",*) "--shift-scan"}]};
WriteStringSafe[StringRiffle[cmdfunc, " "], FileNameJoin[{dir, "ratracer.sh"}]];
runCommand[{"sh", "ratracer.sh"}, ProcessDirectory -> dir]
];


RunFastRec[dir_] := Block[{template, rule, name},
template = StringToTemplate[{
"SetDirectory[DirectoryName[If[$FrontEnd === Null, $InputFileName, NotebookFileName[]]]];
$FFlow = `finiteflow`;
Get[`fastrec`];
FRSetOptions[\"NThread\" -> `nthread`];",

"files = FileNames[\"tmp/`fam`/*.gz\"];
readfile[file_] := Block[{read},
read = Import[file];
read = Append[StringSplit[read], \"Eq\"];
read = MapThread[read[[#1;;#2]]&, {Most[#], Rest[# - 1]}&[Flatten[Position[read, \"Eq\"]]]];
read = ToExpression[Partition[#[[4;;]], 6][[All, 2;;3]]]&/@read;
read = Total[#[[1]] * topo[#[[2]]]&/@#]&/@read;
read/.d -> 4 - 2 * eps];
eqs = Join@@FRParallelMap[readfile, files];",

"id2int = ReadString[\"results/`fam`/id2int\"];
id2int = StringReplace[id2int, {\"- [\" -> \"{\", \"]\" -> \"} \"}];
id2int = ToExpression[StringSplit[id2int]];
id2int = Thread[topo/@id2int[[All, 1]] -> (j[`fam`, Sequence@@#]&/@id2int[[All, 2;;`leng`]])];
ints = Reverse[Sort[DeleteDuplicates[Join[Keys[id2int], Cases[eqs, _topo, Infinity]]]]];
target = If[!FileExistsQ[\"to_red\"], Keys[id2int], FRGetFile[\"to_red\"]/.Reverse/@id2int/.j[a___] :> 0];",

"name = \"graph\";
learn = FRRegisterFunctionsFromLinearSystem[name, {eqs, ints, target}];
permint = Flatten[Range[Length[target]]/.PositionIndex[learn[[1]]]];
masters0 = FRGetFile[\"masters_mma\"];
masters1 = learn[[2]]/.id2int;
If[ContainsAll[masters0, masters1] =!= True, Print[\"inconsistent masters.\"]; Abort[]];
permmas = Flatten[masters0/.PositionIndex[masters1]]/.j[a___] :> 0;
dim = {Length[target], Length[masters1] + 1};
configs = ArrayReshape[Range[Times@@dim], dim];
Table[FRSetFunction[name, \"int-\" <> ToString[i], configs[[i]]], {i, Length[configs]}];
rec = Most/@FRReconstruct[name, Keys[FRConfig[name]]];
rec = Map[#/.List -> 0&, rec[[permint, permmas]], {2}];
FRClear[name];",

"WriteString[\"table\", Thread[(target /. id2int) -> Dot[rec /. \"0\" -> 0, masters0]]];"}];

rule = <|
"finiteflow" -> ToStringInput[$FiniteFlow],
"fastrec" -> ToStringInput[$FastRec],
"nthread" -> ToStringInput[NThread],
"fam" -> ToStringInput[Family],
"leng" -> ToStringInput[Length[Propagator] + 1]|>;

name = FileNameJoin[{dir, "fastrec"}];
FileTemplateApply[template, rule, name <> ".wl"];
runCommand[{First[$CommandLine], "-noinit", "-noprompt", "-script", name <> ".wl"}, "log" -> name <> ".log"]
];


LoadResults[dir_, "Symmetry"] := Block[{mapped, preferred}, mapped = ReadMappedSectors[dir]; preferred = JSectorNumber /@ ReadPreferred[dir]; Select[ReadNonTrivialSectors[dir], !MemberQ[mapped, #] || MemberQ[preferred, #]&]];
LoadResults[dir_, "Masters"] := BadMasters[dir];
LoadResults[dir_, mode_] := Block[{file = FileNameJoin[{dir, "results", ToStringInput[Family], "kira_target.m"}]}, Join[If[!FileExistsQ[file], {}, GetFile[file]], Thread[# -> #]& @ ReadMasters[dir]] /. KiraToAMFlow[]];
LoadResults[dir_, "Ratracer"] := Block[{masters, file, read, RATRACERmaster},
masters = ReadMasters[dir];
file = FileNameJoin[{dir, "ibp-tables.txt"}];
If[!FileExistsQ[file], Print["LoadResults: ratracer ibp-tables not found."]; Abort[]];
read = ToExpression @ StringSplit[StringReplace[ReadString[file], {"CO" -> $CTX <> "CO", "RATRACERmaster" -> $CTX <> "RATRACERmaster", "=" -> "->"}], ";"];
Table[RATRACERmaster[i] = masters[[i]], {i, Length[masters]}];
#[[1, 1]] -> Total[#[[All, 2]]]& /@ GatherBy[If[# =!= Null, {#[[1, 1]], #[[1, 2]] * #[[2]]}, Nothing[]]& /@ read, First] /. KiraToAMFlow[]];
LoadResults[dir_, "FastRec"] := GetFile[FileNameJoin[{dir, "table"}]];


RunExternalMode[dir_, mode_] := Switch[mode, "Ratracer", RunRatracer[dir], "FastRec", RunFastRec[dir], _, 0];
RunReduction[dir_, sectorseeds_, mode_] := Block[{}, WriteSectorSeeds[dir, sectorseeds, mode]; RunKira[dir, mode]; RunExternalMode[dir, mode]; LoadResults[dir, mode]];


(* ::Subsubsection::Closed:: *)
(*tune a single system*)


(*general functions*)
KiraToAMFlow[] := Family[a___] :> Symbol["j"][Family, a];
AMFlowToKira[] := Symbol["j"][Family, a___] :> Family[a];
JSectorNumber[jint_] := FromDigits[Reverse[If[# > 0, 1, 0]& /@ FromJ[jint]], 2];
JSectorNumber[jints_List] := Max[0, JSectorNumber /@ jints];
JPropFromSectorNumber[num_] := Total[IntegerDigits[num, 2]];
JPropFromSectorNumber[num_List] := Max[0, JPropFromSectorNumber /@ num];
JSectorFromSectorNumber[num_] := ReplaceAll[PadRight[Reverse[IntegerDigits[num, 2]], Length[Propagator]], 1 -> _];
WriteStringSafe[expr_, file_] := WithCleanup[OpenWrite[file], WriteString[file, expr], Close[file]];
WriteIntegrals[ints_, file_] := WriteStringSafe[StringRiffle[ToStringInput /@ (ints /. AMFlowToKira[]), "\n"], file];
ReadIntegrals[file_] := ToExpression[If[# === EndOfFile, {}, StringSplit[#, "\n"]]& @ ReadString[file]] /. KiraToAMFlow[];
WritePreferred[ints_, dir_] := WriteIntegrals[ints, FileNameJoin[{dir, "preferred"}]];
ReadPreferred[dir_] := ReadIntegrals[FileNameJoin[{dir, "preferred"}]];
WriteTarget[ints_, dir_] := WriteIntegrals[ints, FileNameJoin[{dir, "target"}]];
ReadTarget[dir_] := ReadIntegrals[FileNameJoin[{dir, "target"}]];
ReadMasters[dir_] := Block[{file = FileNameJoin[{dir, "results", ToStringInput[Family], "masters"}]}, If[!FileExistsQ[file], {}, ToExpression[First /@ StringSplit /@ ReadList[file, String]] /. KiraToAMFlow[]]];
WriteMastersMMA[dir_] := PutFile[ReadMasters[dir], FileNameJoin[{dir, "masters_mma"}]];
ReadMastersMMA[dir_] := GetFile[FileNameJoin[{dir, "masters_mma"}]];


(*prepare integrals and seeds*)
(*cannot just use top sector integrals to detect masters, a counter example: {l1^2, l2^2, m + l1 v1, m - l2 v1, m - l1 v2, m + l2 v2, (l1 + l2)^2}, j[1,1,1,1,1,1,0]*)
ProbeIntegrals[s_Integer, d_Integer] := AMFlow`Private`SampleIntegrals[TopSector, s, d];
ProbeIntegrals[s_Integer, d_Integer, 1] := AMFlow`Private`SectorSampleUpTo[TopSector, s, d];
ProbeIntegrals[] := If[$UseMaximalCut, ProbeIntegrals[$ProbeLevel, $ProbeLevel, 1], ProbeIntegrals[$ProbeLevel, $ProbeLevel]];
(*generate the list of integrals which can cover the first order derivatives of the input integrals*)
ProbeIntegrals[integrals_List] := Join @@ (AMFlow`Private`SectorSampleUpTo[FromJ[JSector[#[[1]]]], JRank[#] + 1, JDot[#] + 1]& /@ GatherBy[integrals, JSector]);
AllSectorNumbers[sec_] := FromDigits[#, 2]& /@ Tuples[If[# === 1, {0, 1}, {0}]& /@ IntegerDigits[sec, 2]];
SectorInfo[integrals_] := {JSectorNumber[integrals], JRank[integrals], JDot[integrals]};
SortSeeds[seeds_] := Reverse @ SortBy[seeds, JPropFromSectorNumber[First[#]]&];
UnionSeeds[seeds1_, seeds2_] := SortSeeds[{#[[1, 1]], Max[#[[All, 2]]], Max[#[[All, 3]]]}& /@ GatherBy[Join[seeds1, seeds2], First]];
CoveredBySeedsQ[seeds_, secinfo_] := Block[{posi = Position[seeds[[All, 1]], secinfo[[1]]]}, posi =!= {} && And @@ Thread[seeds[[posi[[1, 1]], 2;;]] >= secinfo[[2;;]]]];
SectorSeeds[secinfo_] := Block[{all, nprops, sparas, dparas},
all = AllSectorNumbers[secinfo[[1]]];
nprops = JPropFromSectorNumber /@ all;
sparas = If[# < 0, 0, #]& /@ (secinfo[[2]] + nprops - Max[nprops]);
dparas = If[# < 0, 0, #]& /@ (secinfo[[3]] + nprops - Max[nprops]);
SortSeeds @ GeneralizedTranspose[{all, sparas, dparas}]];
AllSeeds[infolist_] := Block[{seeds = {}}, If[!CoveredBySeedsQ[seeds, #], seeds = UnionSeeds[seeds, SectorSeeds[#]]]& /@ infolist; seeds];
UpgradeSectorInfo[seeds_, secinfo_] := Block[{posi}, If[!CoveredBySeedsQ[seeds, secinfo], secinfo, posi = Position[seeds[[All, 1]], secinfo[[1]]][[1, 1]]; seeds[[posi]] + If[seeds[[posi, 2]] - secinfo[[2]] <= seeds[[posi, 3]] - secinfo[[3]], {0, 1, 0}, {0, 0, 1}]]];
UpgradeSeeds[seeds_, integrals_] := UnionSeeds[seeds, AllSeeds[UpgradeSectorInfo[seeds, #]& /@ SortSeeds[SectorInfo /@ GatherBy[integrals, JSector]]]];


(*detect bad masters*)
SystemTunedQ[dir_] := FileExistsQ[FileNameJoin[{dir, "masters_mma"}]];
UnexpectedMasters[dir_] := Select[Complement[ReadMasters[dir], ReadPreferred[dir]], MemberQ[{1, 5}, $IntegralOrder] && JDot[#] > 0 || MemberQ[{2, 6}, $IntegralOrder] && JRank[#] > 0&];
OutOfRangeMasters[dir_] := Select[ReadMasters[dir], !CoveredBySeedsQ[ReadSectorSeeds[dir], SectorInfo[{#}]]&];
NotInListMasters[dir_] := Complement[ReadMasters[dir], ReadMastersMMA[dir]];
SelectIntegrals[integrals_, seclist_] := Select[integrals, MemberQ[seclist, JSectorNumber[#]]&];
BadMasters[dir_] := SelectIntegrals[ReadMasters[dir], JSectorNumber /@ If[SystemTunedQ[dir], NotInListMasters[dir], Join[UnexpectedMasters[dir], OutOfRangeMasters[dir]]]];
TuneSystem[dir_] := Block[{sectorseeds = {}, bad = Join[ReadPreferred[dir], ReadTarget[dir], ProbeIntegrals[0, 0, 1]]}, While[bad =!= {}, bad = RunReduction[dir, sectorseeds = UpgradeSeeds[sectorseeds, bad], "Masters"]]];


(* ::Subsubsection::Closed:: *)
(*find masters*)


FindMasters[top_, preferred_, dir_] := Block[{},
(*prepare files*)
TopSector = top;
DeleteDir[dir];
CreateDir[dir];
KiraConfig[dir];

(*test with probe integrals and get masters0*)
WriteTarget[ProbeIntegrals[], dir];
WritePreferred[preferred, dir];
TuneSystem[dir];
WriteMastersMMA[dir];

(*test with integrals which can cover the derivatives of masters0 and get masters1*)
WriteTarget[ProbeIntegrals[ReadMastersMMA[dir]], dir];
WritePreferred[ReadMastersMMA[dir], dir]; (*sometimes different set of masters can appear if we don't write preferred masters -> infinite loop since BadMasters never gives an empty list*)
TuneSystem[dir];
WriteMastersMMA[dir];
];


ReadNonTrivialSectors[dir_] := If[# === EndOfFile, {}, Intersection[ToExpression[StringSplit[#][[1]]]& /@ StringSplit[#, "\n"], AllSectorNumbers[JSectorNumber[ProbeIntegrals[0, 0, 1]]]]]& @ ReadString[FileNameJoin[{dir, "sectormappings", ToString[Family], "nonTrivialSector"}]];
ReadMappedSectors[dir_] := If[# === EndOfFile, {}, ToExpression[StringSplit[StringSplit[#, "\n"][[2]]][[2]]]& /@ StringSplit[#, "\n\n"]]& @ ReadString[FileNameJoin[{dir, "sectormappings", ToString[Family], "relations"}]];
FindMastersForSector[sec_, preferred_, dir_] := Block[{TopSector, Cut = If[# === _, 1, 0]& /@ sec}, FindMasters[sec, preferred, dir]];


FindMastersMaximalCut[top_, preferred_, dir_] := Block[{},
(*prepare files*)
TopSector = top;
DeleteDir[dir];
CreateDir[dir];
KiraConfig[dir];
WritePreferred[preferred, dir];

(*run kira in parallel*)
WriteTarget[ProbeIntegrals[0, 0, 1], dir];
AMFParallelMap[FindMastersForSector[JSectorFromSectorNumber[#], SelectIntegrals[preferred, {#}], FileNameJoin[{dir, "cut", ToString[#]}]]&, RunReduction[dir, {}, "Symmetry"]];
Put[Join @@ GetFile /@ FileNames[FileNameJoin[{dir, "cut", "*", "masters_mma"}]], FileNameJoin[{dir, "masters_mma"}]];
];


CheckMasters[dir_] := Block[{mas0, mas1}, mas0 = ReadMastersMMA[dir]; mas1 = ReadMasters[dir]; If[!ContainsAll[mas0, mas1], Print["CheckMasters: unexpected masters" -> Complement[mas1, mas0]]; Abort[]]];


(* ::Subsubsection::Closed:: *)
(**compute derivatives (code from LiteIBP.m provided by T.Peraro)*)


Clear[mm];


(* scalar product *)
SetAttributes[mp,Orderless];
mp[p1_Plus, p2_] := mp[#, p2] & /@ p1;
mp[p2_, coeff__ mm[p1__]] := coeff mp[mm[p1], p2];
mp[0,p_]:=0;
mp2[p_] := mp[p, p];

ExpandMP[expr_]:= expr/. {mp[a_,b_]:>mp[Expand[a,mm],Expand[b,mm]]};


(* shorthands *)
mmp[a_,b_]:=mp[mm[a],mm[b]];
mmp2[a_]:=mp[mm[a],mm[a]];


(* metric tensors in D and 4 dimensions *)
SetAttributes[gD, Orderless];
SetAttributes[g4, Orderless];


LContract[expr_,mpD_,mp4_]:= (Expand[expr]/. {gD[mm[k1_],mm[k2_]]:>mp[mm[k1],mm[k2]],
											  gD[mm[k_],mm[k_]]:>mp[mm[k],mm[k]],
											  g4[mm[k1_],mm[k2_]]:>mp[mm[k1],mm[k2]],
	                                           g4[mm[k_],mm[k_]]:>mp[mm[k],mm[k]]}) //. {
	gD[mm[k_],mu_]:>mm[k][mu],
	gD[mu_,mu_] :> MetricD,
	g4[mm[k_],mu_]:>mm[k][mu],
	g4[mu_,mu_] :> 4,
	gD[mu_,nu_]^2 :> MetricD,
    gD[mu_,nu_]gD[nu_,sigma_] :> gD[mu,sigma],
    g4[mu_,nu_]g4[nu_,sigma_] :> g4[mu,sigma],
    gD[mu_,nu_]g4[nu_,sigma_] :> g4[mu,sigma],
	g4[mu_,nu_]^2 :> 4,
	mm[k_][mu_]^2 :> mp[mm[k],mm[k]],
	mm[k1_][mu_] mm[k2_][mu_] :> mp[mm[k1],mm[k2]],
	gD[mu_,nu_] mm[k1_][mu_] mm[k2_][nu_] :> mpD[mm[k1],mm[k2]],
	g4[mu_,nu_] mm[k1_][mu_] mm[k2_][nu_] :> mp4[mm[k1],mm[k2]]}
LContract[expr_]:=LContract[expr,mp,mp] //. {gD[mu_,nu_] mm[k1_][mu_] :> mm[k1][nu],
											 g4[mu_,nu_] mm[k1_][mu_] :> mm[k1][nu]}


(* Derivatives w.r.t. mmenta *)
MomDerivative[expr_,mm[q_][mu_],dim_,gmetric_,finalcontraction_]:=
 ((D[expr /. {mm[q][nu_] :> IndexedMomentum[mm[q], nu]},mm[q]]/.
	{Derivative[1, 0][mp][a_, b_] :> b[mu],
	 Derivative[0, 1][mp][a_, b_] :> a[mu],
     Derivative[1, 0][IndexedMomentum][mm[q], mu] :> dim,  
     Derivative[1, 0][IndexedMomentum][mm[q], nu_] :> gmetric[mu,nu]}) /.
    {IndexedMomentum[mm[q],nu_] :> mm[q][nu]} ) // finalcontraction
MomDerivative[expr_,mm[q_][mu_]]:=MomDerivative[expr,mm[q][mu],MetricD,gD,LContract];


IndexedMomExpr[expr_Plus,mu_]:=IndexedMomExpr[#,mu]&/@expr;
IndexedMomExpr[coeff__ mm[a__],mu_]:=coeff IndexedMomExpr[mm[a],mu];
IndexedMomExpr[mm[a__],mu_]:=mm[a][mu];


LIBPLoopMomenta[fam_]:=Loop;
LIBPIndepExtMomenta[fam_]:=IndepLeg;
SPRule[fam_] := DeleteDuplicates[Join @@ Outer[#1 * #2 -> mmp[#1, #2]&, Join[Loop, IndepLeg], Join[Loop, IndepLeg], 1]];
Props[fam_] := Expand[Expand[Propagator]/.SPRule[fam]/.LIBPIds[fam]];
LIBPIds[fam_]:=Thread[(SPToSTU[[All,1]]/.SPRule[fam])->SPToSTU[[All,2]]];
LIBPInvariants[fam_]:=Thread[STUToSP[[All,1]]->(Expand@STUToSP[[All,2]]/.SPRule[fam])];
LIBPDenoms[fam_]:=Table[Symbol["j"][fam, Sequence@@(-UnitVector[Length[Propagator],i])]->Together[Props[fam][[i]]/.LIBPIds[fam]],{i,1,Length[Propagator]}];


LIBPSps[fam_]:= Join[DeleteDuplicates[Flatten[Outer[mmp[#1,#2]&,LIBPLoopMomenta[fam],LIBPLoopMomenta[fam]]]],
                     Flatten[Outer[mmp[#1,#2]&,LIBPLoopMomenta[fam],LIBPIndepExtMomenta[fam]]]];


LIBPSpsToJ[fam_]:=LIBPSpsToJ[fam,Sequence@@ConstantArray[1,Length[LIBPDenoms[fam]]]];
LIBPSpsToJ[fam_,dens___]:=Module[{densidx,thisdens},
  densidx = Flatten[Position[{dens},1]];
  thisdens = LIBPDenoms[fam][[densidx]];
  Solve[(#[[2]]-#[[1]]==0)&/@thisdens,LIBPSps[fam]][[1]]
];


LIBPGetDerivatives[topo_]:=Module[
  {invs, invl, ids, pi,derivs,eqs,vars,pij,inveqs,mysys,learn,mat},
  invs = LIBPInvariants[topo];
  invl = #[[1]]&/@invs;
  ids = LIBPIds[topo];
  pi = LIBPIndepExtMomenta[topo];
  derivs = Table[-mm[LIBPDerivV[pp]][mu]+ mm[pp][mu]LIBPDerivV[mmp2[pp]]+Sum[mm[qq][mu]LIBPDerivV[mmp[pp,qq]],{qq,pi}],{pp,pi}];
  eqs=Collect[Flatten[Table[LContract[mm[pp][mu] ddd],{ddd,derivs},{pp,pi}]],_LIBPDerivV,Expand[#/.ids]&];
  pij = Flatten[Table[mmp[pi[[i]],pi[[j]]],{i,Length[pi]},{j,i,Length[pi]}]];
  inveqs = Table[LIBPDerivV[xk]-Sum[D[ppij/.ids,xk] LIBPDerivV[ppij],{ppij,pij}],{xk,invl}];
  vars=Join[LIBPDerivV/@pij,Flatten[Table[mmp[LIBPDerivV[pp],qq],{pp,pi},{qq,pi}]]];
  
  mat = CoefficientArrays[(#==0)&/@Join[inveqs,eqs], Join[LIBPDerivV/@invl,vars]][[2]]//Normal;
  mat = RowReduce[mat]//Factor;
  mat = Select[mat, FirstPosition[#,1][[1]] <= Length[invl]&];
  Solve[Thread[mat . Join[LIBPDerivV/@invl,vars] == 0], LIBPDerivV/@invl][[1]]
];


LIBPDerivivative[topo_,expr_,inv_,derivs_]:=Module[{mu},
  Together[((LIBPDerivV[inv]/.derivs)/.mp[mm[a_],mm[LIBPDerivV[b_]]]:>LContract[mm[a][mu]MomDerivative[expr/.LIBPInvariants[topo],mm[b][mu]]])/.LIBPIds[topo]]
];


LIBPComputeDerivatives[topo_]:=Module[{},
ClearAll[LIBPDenomsDeriv];
If[LIBPInvariants[topo]=!={},
LIBPDerivatives[topo]=LIBPGetDerivatives[topo];
Table[LIBPDenomsDeriv[topo,sss]=(Collect[LIBPDerivivative[topo,#,sss,LIBPDerivatives[topo]]/.LIBPSpsToJ[topo],_?(Head[#]===Symbol["j"]&),Together]&/@(#[[2]]&/@LIBPDenoms[topo]));,{sss,First/@LIBPInvariants[topo]}];
];
LIBPDenomsDeriv[topo,s_]:=LIBPDenomsDeriv[topo,s]=Collect[D[#,s]/.LIBPSpsToJ[topo],_?(Head[#]===Symbol["j"]&),Together]&/@Values[LIBPDenoms[topo]]; 
];


LIBPDeriv[j_[t_Symbol,a__],s_]:=LIBPDenomsDeriv[t,s] . ((-{a}[[#]] j[t,Sequence@@(UnitVector[Length[{a}],#]+{a})])&/@Range[Length[{a}]]);


LIBPDeriv[a_Plus,s_]:=LIBPDeriv[#,s]&/@a;
LIBPDeriv[a_Times,s_]:=Plus@@(MapAt[LIBPDeriv[#,s]&,a,#]&/@Range[Length[a]]);
LIBPDeriv[expr_,s_]:=D[expr,s];


ComputeDerivative[target_, x_]:=Collect[Expand[LIBPDeriv[#,x]&/@target]//. Symbol["j"][a_, b___] * Symbol["j"][a_, b2___] :> Symbol["j"][a, Sequence@@({b}+{b2})],_?(Head[#]===Symbol["j"]&),Together];


(* ::Subsubsection::Closed:: *)
(*usage*)


KiraVersion[] := Block[{run, version},
If[!FileExistsQ[kiraExecutable], Print["KiraVersion: kira not found."]; Abort[]];
run = RunProcess[{kiraExecutable, "-v"}, ProcessDirectory -> DirectoryName[kiraExecutable]]["StandardOutput"];
If[Head[run] =!= String, Print["KiraVersion: cannot read kira version. Please make sure your kira executable has the corresponding permissions."]; Abort[]];
version = ToExpression[StringSplit[run][[3]]];
If[Head[version] =!= Real, Print["KiraVersion: unexpected output" -> run]; Abort[]];
version
];


CheckDep[] := Block[{},
Print["CheckDep: dependencies of current reducer:"];
Print["Kira executable" -> FileExistsQ[kiraExecutable]];
Print["Fermat executable" -> FileExistsQ[fermatExecutable]];
Print["Ratracer executable (optional)" -> FileExistsQ[ratracerExecutable]];
Print["FastRec (optional; private at the moment)" -> DirectoryQ[$FiniteFlow] && FileExistsQ[$FastRec]];
];


Options[SetReducerOptions] = {"IntegralOrder" -> 5, "ReductionMode" -> "Kira", "UseMaximalCut" -> True, "ProbeLevel" -> 1};
SetReducerOptions[opt___] := Block[{},
If[MemberQ[Keys[{opt}], "IntegralOrder"], $IntegralOrder = "IntegralOrder" /. {opt}];
If[MemberQ[Keys[{opt}], "ReductionMode"], $ReductionMode = "ReductionMode" /. {opt}];
If[MemberQ[Keys[{opt}], "UseMaximalCut"], $UseMaximalCut = "UseMaximalCut" /. {opt}];
If[MemberQ[Keys[{opt}], "ProbeLevel"], $ProbeLevel = "ProbeLevel" /. {opt}];

If[KiraVersion[] < 3, Print["SetReducerOptions: kira version is lower than 3. Please consider updating Kira to the latest version, or downloading the old kira interface from AMFlow 1.2 if you prefer Kira 2."]; Abort[]];
If[$ReductionMode === "Ratracer" && !FileExistsQ[ratracerExecutable], Print["SetReducerOptions: ratracer not found, change to default reduction mode."]; $ReductionMode = "ReductionMode" /. Options[SetReducerOptions]];
If[$ReductionMode === "FastRec" && !(DirectoryQ[$FiniteFlow] && FileExistsQ[$FastRec]), Print["SetReducerOptions: fastrec not found, change to default reduction mode."]; $ReductionMode = "ReductionMode" /. Options[SetReducerOptions]];
PrintOptions[SetReducerOptions, $CTX];
];


IBPSystem[top_, rank_, dot_, preferred_, complexmode_, dir_] := Block[{masters},
CheckCompleteness[Propagator];
$ReductionDirectory = dir;
ComplexMode = complexmode;
If[$UseMaximalCut, FindMastersMaximalCut, FindMasters][top, preferred, dir];
WritePreferred[masters = ReadMastersMMA[dir], dir]; (*update preferred masters, otherwise different masters will be obtained due to permutation of the propagators in kira*)
masters
];


AnalyticReduction[target_] := Block[{dir, masters, rule, col, mat},
dir = $ReductionDirectory;
masters = ReadMastersMMA[dir];
If[Length[masters] === 0, Return[{{}, {}}]];
WriteTarget[Join[target, masters], dir];
TuneSystem[dir];
CheckMasters[dir];
rule = RunReduction[dir, ReadSectorSeeds[dir], $ReductionMode];
{col, mat} = Normal[CoefficientArrays[Values[rule], masters]];
If[AnyTrue[col, # =!= 0&], Print["AnalyticReduction: wrong reduction results."]; Abort[]];
{masters, Thread[Keys[rule] -> (mat /. Symbol["d"] -> 4 - 2 * ep /. CompensateRule)]}
];


DifferentialEquation[vars_] := Block[{dir, masters, der, integrals, rules, red, diffeq, sortmasters, perm},
dir = $ReductionDirectory;
masters = ReadMastersMMA[dir];
LIBPComputeDerivatives[Family];
der = ComputeDerivative[masters, #]& /@ vars /. IBPRule /. CompensateRule;
integrals = DeleteDuplicates[Cases[der, _?(Head[#] === Symbol["j"]&), Infinity]];
rules = AnalyticReduction[integrals][[2]];

red[___] := ConstantArray[0, Length[masters]];
(red[#[[1]]] = #[[2]])& /@ rules;
diffeq = Together[der /. Symbol["j"][a___] :> red[Symbol["j"][a]]];
Table[If[diffeq[[i, j]] === 0, diffeq[[i, j]] = Table[0, Length[masters]]], {i, Length[diffeq]}, {j, Length[masters]}];
sortmasters = SortIntegrals[masters];
sortmasters = Join @@ Reverse[Reverse /@ GatherBy[sortmasters, JSector]];
perm = Flatten[sortmasters /. PositionIndex[masters]];
Table[diffeq[[i]] = diffeq[[i, perm, perm]], {i, Length[diffeq]}];

{sortmasters, vars, diffeq}
];


(* ::Subsubsection::Closed:: *)
(*end*)


GetFile[FileNameJoin[{DirectoryName[$InputFileName], "install.m"}]];
CheckDep[];
SetReducerOptions @@ Options[SetReducerOptions];


End[];


EndPackage[];
