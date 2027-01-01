(* ::Package:: *)

(* ::Subsubsection::Closed:: *)
(*begin*)


BeginPackage["Blade`", {"AMFlow`"}];


$BladePath::usage = "path to Blade.wl.";


Begin["`Private`"];


(*Enable the use of WSL within Windows operation system*)
wslQ:=StringMatchQ[$BladePath,"\\<WSL-path>"~~___];
wsl:=If[wslQ,"wsl",Nothing];
(*In Windows, WSL files are in the director: "\\<WSL-path>Ubuntu\\..."*)
pathChange:=If[wslQ,"/"<>FileNameJoin[FileNameSplit[#][[2;;-1]],OperatingSystem->"Unix"]&,Identity];
(*In WSL, Windows files "X:\\..." is in the directory: "/mnt/x/..."*)
fileNameJoin:=If[wslQ,
	StringReplace[FileNameJoin[{#[[1]]//FileNameSplit,#[[2;;-1]]}//Flatten,OperatingSystem->"Unix"],
		c_~~":":>"/mnt/"<>ToLowerCase[c]]&,
	FileNameJoin
];
bladePath:=FileNameJoin[{$BladePath,"Blade.wl"}]//pathChange;


$WolframPath:= If[wslQ,"WolframKernel",First[$CommandLine]];
$Current = DirectoryName[$InputFileName];
$CTX = $Context;
(* Free Wolfram Engine limits concurrent master kernels to 2 ($MaxLicenseProcesses <= 2),
   while AMFlow -> Blade -> BladeIBP otherwise nests 3 master kernels. Running Blade's
   isolated script in a fresh subkernel consumes a subkernel slot (0 master slots), keeping
   peak master kernels <= 2 without patching Blade or altering Mathematica Desktop (>= 4). *)
useSubkernelQ := !wslQ && $KernelID === 0 && IntegerQ[$MaxLicenseProcesses] && $MaxLicenseProcesses <= 2;

RunBladeScript[dir_, scriptName_, logName_] := Module[
	{scriptPath = FileNameJoin[{dir, scriptName}], k, res},
	If[!TrueQ[useSubkernelQ],
		RunCommand[{wsl, $WolframPath, "-noinit", "-noprompt", "-script", fileNameJoin[{dir, scriptName}]}, "log" -> FileNameJoin[{dir, logName}]];
		Return[Null]
	];
	k = LaunchKernels[1];
	If[!ListQ[k] || Length[k] === 0,
		Print["RunBladeScript: failed to launch isolated Blade subkernel for ", scriptPath];
		Abort[]
	];
	res = CheckAbort[
		With[{d = dir, s = scriptPath},
			ParallelEvaluate[
				Off[ParallelTable::subpar, ParallelDo::subpar, ParallelMap::subpar, LaunchKernels::subnopar];
				CheckAbort[
					SetDirectory[d];
					If[Get[s] === $Failed, $Failed, "OK"],
					$Aborted
				],
				k
			]
		],
		Quiet[CloseKernels[k]]; Abort[]
	];
	Quiet[CloseKernels[k]];
	If[res =!= {"OK"},
		Print["RunBladeScript: Blade subkernel failed for ", scriptPath, " -> ", res];
		Abort[]
	];
];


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
];
Propagator := AMFlowInfo["Propagator"]/.AMFlowInfo["Conservation"];
Cut := If[Head[AMFlowInfo["Cut"]]===List, AMFlowInfo["Cut"], ConstantArray[0, Length[Propagator]]];
Prescription := If[Head[AMFlowInfo["Prescription"]]===List, PrescriptionOf/@Propagator/.$Failed -> 0, ConstantArray[1, Length[Propagator]]];
IBPRule := If[!TrueQ[ComplexMode], AMFlowInfo["Numeric"], Select[AMFlowInfo["Numeric"], Im[#[[2]]]===0&]];
CompensateRule := Complement[AMFlowInfo["Numeric"], IBPRule];
NThread := AMFlowInfo["NThread"];


$AuxLeg:=Symbol[ToStringInput[Family]<>"AuxLeg"];
Leg:=Append[IndepLeg, $AuxLeg];
Conservation:={$AuxLeg -> -Total[IndepLeg]};


STUToSP:=Block[{right, var, col, mat, group},
right = Values[SPToSTU];
var = Variables[right];
If[var==={}, Return[{}]];
{col, mat} = CoefficientArrays[right, var]//Normal;
group = MaximalGroup[mat];
Solve[Thread[Keys[SPToSTU]==Values[SPToSTU]][[group]], var][[1]]//Expand];


Momentum:=ToSquareAll[Propagator][[1]];
Mass:=ToSquareAll[Propagator][[2]];


MassScale:=Join[Variables[Values[SPToSTU]], Complement[Variables[Propagator], Loop, IndepLeg]]//DeleteDuplicates;


BladeIntegrals[jint_]:=Symbol["Global`BL"][Family, FromJ[jint]];


(* ::Subsubsection::Closed:: *)
(*topology*)


TopologyTemplate[dir_]:=Module[{template,rule},
template = StringToTemplate[{
"`kernelSetup`
family = `fam`;
dimension = 4-2eps;
loop = `loop`;
leg = `leg`;
conservation = `cons`;
replacement = `rep`;
propagator = `prop`;
topsector = `top`;
numeric = `num`;
BLNthreads = `nth`;
cut = `cut`;
pres = `pres`;
BLFamilyDefine[family, dimension, propagator, loop, leg, conservation, replacement, topsector, numeric, cut, pres];"
}];

rule = <|
(* Blade 2024 invokes further Wolfram scripts. Extend its default argv only
   inside this job's isolated worker, leaving custom launchers untouched. *)
"kernelSetup" -> "If[Blade`Private`$WolframPath === First[$CommandLine], Blade`Private`$WolframPath := Sequence[First[$CommandLine], \"-noinit\"]];",
"fam" -> ToStringInput[Family],
"loop" -> ToStringInput[Loop],
"leg" -> ToStringInput[Leg],
"cons" -> ToStringInput[Conservation],
"rep" -> ToStringInput[SPToSTU],
"prop" -> ToStringInput[Propagator],
"top" -> ToStringInput[TopSector],
"num" -> ToStringInput[IBPRule],
"cut" -> ToStringInput[Cut],
"pres" -> ToStringInput[Prescription],
"nth" -> ToStringInput[NThread]
|>;

FileTemplateApply[template, rule, FileNameJoin[{dir, "topology.wl"}]];
];


(* ::Subsubsection::Closed:: *)
(*reduction-masters*)


DetermineMasters[dir_]:=Module[{template,rule},
template = StringToTemplate[{
"If[$FrontEnd===Null,$InputFileName,NotebookFileName[]]//DirectoryName//SetDirectory;
Get[`blade`];
Get[\"topology.wl\"];",
"BLMaximalCutMasters[\"Nthreads\" -> `nthreads`];
masters =  Get[\"cache/`fam`_sectormappings/results/rawmasters\"]/. BL[a_, b_] :> j[a, Sequence @@ b];
Put[masters, \"masters_mma\"];",
If[TrueQ[useSubkernelQ], Nothing, "Quit[];"]
}];

rule = <|"blade" -> ToStringInput[bladePath],
"nthreads" -> ToStringInput[NThread],
"fam" -> ToStringInput[Family]
|>;

FileTemplateApply[template, rule, FileNameJoin[{dir, "masters.wl"}]];
];


(* ::Subsubsection::Closed:: *)
(*reduction-analytic*)


AnalyticReductionTemplate[dir_]:=Module[{template,rule},
template = StringToTemplate[{
"If[$FrontEnd===Null,$InputFileName,NotebookFileName[]]//DirectoryName//SetDirectory;
Get[`blade`];
Get[\"topology.wl\"];",

"target = Get[\"target\"];
preferred = Get[\"preferred\"];",

"res = BLReduce[target, preferred]/.BLFamilyInf[family][\"MastersRules\"];
Put[Thread[target -> res] /. BL[a_, b_] :> j[a, Sequence @@ b], \"results/table\"];",
If[TrueQ[useSubkernelQ], Nothing, "Quit[];"]
}];

rule = <|"blade" -> ToStringInput[bladePath]|>;

FileTemplateApply[template, rule, FileNameJoin[{dir, "reductionAna.wl"}]];
];


(* ::Subsubsection::Closed:: *)
(*reduction-diffeq*)


DifferentialEquationTemplate[inv_,dir_]:=Module[{template,rule},
template = StringToTemplate[{
"If[$FrontEnd===Null,$InputFileName,NotebookFileName[]]//DirectoryName//SetDirectory;
Get[`blade`];
Get[\"topology.wl\"];",

"preferred = Get[\"preferred\"];",

"amfint[blint_]:=j[blint[[1]], Sequence@@blint[[2]]];
{masters, invs, diffeq} = BLDifferentialEquation[`vars`, preferred];
Put[{amfint/@masters, invs, diffeq}, \"results/diffeq\"];",
If[TrueQ[useSubkernelQ], Nothing, "Quit[];"]
}];
rule = <|"blade" -> ToStringInput[bladePath],
"vars" -> ToStringInput[inv]|>;

FileTemplateApply[template, rule, FileNameJoin[{dir, "reductionDe.wl"}]];
];


(* ::Subsubsection::Closed:: *)
(*usage*)


CheckDep[]:=Module[{},
Print["CheckDep: dependencies of current reducer:"];
Print["Blade.wl" -> FileExistsQ[bladePath]];
];


Options[SetReducerOptions] = {};
SetReducerOptions[opt___]:=Block[{},
PrintOptions[SetReducerOptions, $CTX];
];


IBPSystem[top_,rank_,dot_,preferred_,complexmode_,dir_]:=Module[{},
CheckCompleteness[];
$ReductionDirectory = dir;
DeleteDir[dir];
CreateDir[dir];
TopSector = If[#===_, 1, 0]&/@top;
IBPRank = rank;
IBPDot = dot;
ComplexMode = complexmode;
TopologyTemplate[dir];
PutFile[BladeIntegrals/@preferred, FileNameJoin[{dir, "preferred"}]];
DetermineMasters[dir];
RunBladeScript[dir, "masters.wl", "masters.log"];
GetFile[FileNameJoin[{dir, "masters_mma"}]]
];


AnalyticReduction[target_]:=Module[{dir, masters, rule, col, mat},
dir = $ReductionDirectory;
masters = GetFile[FileNameJoin[{dir, "masters_mma"}]];
If[Length[masters] === 0, Return[{{}, {}}]];

AnalyticReductionTemplate[dir];
PutFile[BladeIntegrals/@target, FileNameJoin[{dir, "target"}]];
CreateDir[FileNameJoin[{dir, "results"}]];
RunBladeScript[dir, "reductionAna.wl", "reductionAna.log"];
rule = GetFile[FileNameJoin[{$ReductionDirectory, "results/table"}]];
masters = AMFlow`Private`IntegralsIn[Values[rule]]; (*Blade doesn't accept preferred masters under maximal cuts, so here we can't perform check against masters obtained in IBPSystem*)
{col, mat} = Normal[CoefficientArrays[Values[rule], masters]];
{masters, Thread[Keys[rule] -> (mat/.CompensateRule)]}
];


DifferentialEquation[inv_]:=Module[{dir, res},
dir = $ReductionDirectory;
DifferentialEquationTemplate[inv, dir];
CreateDir[FileNameJoin[{dir, "results"}]];
RunBladeScript[dir, "reductionDe.wl", "reductionDe.log"];
res = GetFile[FileNameJoin[{$ReductionDirectory, "results/diffeq"}]];
{res[[1]], res[[2]], res[[3]]/.CompensateRule}
];


(* ::Subsubsection::Closed:: *)
(*end*)


GetFile[FileNameJoin[{$Current, "install.m"}]];
CheckDep[];
SetReducerOptions@@Options[SetReducerOptions];


End[];


EndPackage[];
