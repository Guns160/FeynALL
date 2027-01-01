(* ::Package:: *)

(* ::Subsection::Closed:: *)
(*begin*)


BeginPackage["AMFlow`"];


(*ibp-interface functions, should be defined in ibp_interface/REDUCER/interface.m*)
SetReducerOptions::usage = "SetReducerOptions[opt] sets options for current ibp reducer.";
IBPSystem::usage = "IBPSystem[top,rank,dot,preferred,complexmode,dir] sets up ibp system, nothing returned.";
AnalyticReduction::usage = "AnalyticReduction[target] reduces target integrals, a doublet {masters, rules} is returned.";
DifferentialEquation::usage = "DifferentialEquation[inv] sets up the differential equations of master integrals with respect to invariants, a triplet {master, inv, diffeq} is returned.";


AMFlowInfo::usage = "AMFlowInfo[key] returns the global object associated with key used during auxiliary mass flow.";
DefinedKeywords::usage = "DefinedKeywords[] returns currently defined keywords of AMFlowInfo.";
ExtractGlobalVariables::usage = "ExtractGlobalVariables[] extracts currently defined global variables.";
DefineGlobalVariables::usage = "DefineGlobalVariables[config] defines global variables from config.";
UnsetGlobalVariables::usage = "UnsetGlobalVariables[keys] unsets global variables with keys.";
SaveGlobalVariables::usage = "SaveGlobalVariables[n] saves currently defined global variables with id=n.";
LoadGlobalVariables::usage = "LoadGlobalVariables[n] loads global variables with id=n.";
PrintGlobalVariables::usage = "PrintGlobalVariables[] prints current global variables.";
InitializePackage::usage = "InitializePackage[] initializes the package.";
SetAMFOptions::usage = "SetAMFOptions[opt] sets auxiliary mass flow options.";
SetReductionOptions::usage = "SetReductionOptions[opt] sets reduction options.";
PrintOptions::usage = "PrintOptions[func, ctx] prints options for a function.";


RunCommand::usage = "RunCommand[command] executes the command in a new terminal.";
GetFile::usage = "GetFile[file] gets mathematica readable file.";
PutFile::usage = "PutFile[exp, fule] puts exp to file.";
CreateDir::usage = "CreateDir[dir] creates the directory.";
DeleteDir::usage = "DeleteDir[dir] deletes the directory.";
GeneralizedTranspose::usage = "GeneralizedTranspose[matrix] gives the transpose of the matrix.";
GeneralizedMatrixRank::usage = "GeneralizedMatrixRank[matrix] gives the matrix rank of the matrix.";
GeneralizedRowReduce::usage = "GeneralizedRowReduce[matrix] gives the row-reduced form of the matrix.";
ToStringInput::usage = "ToStringInput[exp] transforms exp to string with InputForm.";
StringToTemplate::usage = "StringToTemplate[stringlist] transforms a list of string into a string template.";
SameSetQ::usage = "SameSetQ[set1, set2] tests whether the two sets are the same.";
DynamicPartition::usage = "DynamicPartition[list, part] divides the list into several parts with different length according to part.";
MaximalGroup::usage = "MaximalGroup[matrix] gives the indices of linearly independent row vectors.";
MinusString::usage = "MinusString[n] returns the string with n copies of minus sign -.";
PutFirst::usage = "PutFirst[list] returns {list} if list is not {} and {} if it is.";
GetFirst::usage = "GetFirst[list] returns the first element of list if list is not {} and {} if it is.";
AMFParallelMap::usage = "AMFParallelMap[func, arg] evaluates func /@ arg in parallel.";


ToJ::usage = "ToJ[list] generates an integral from its indices.";
FromJ::usage = "FromJ[jint] generates the indecis of an integral.";
JSector::usage = "JSector[jint] returns the sector where the integral lives.";
JProp::usage = "JProp[jint] returns the number of propagators of the integral.";
JDot::usage = "JDot[jint] returns the number of dots of the integral.";
JRank::usage = "JRank[jint] returns the rank of the integral.";
IntegralWeight::usage = "IntegralWeight[jint] returns the weight of the integral.";
SortIntegrals::usage = "SortIntegrals[list] sorts a list of integrals by their weight.";
GetTopSector::usage = "GetTopSector[jints] returns the top sector of a list of integrals.";
GetTopPosition::usage = "GetTopPosition[jints] returns the indices of the top sector.";
IntegralQ::usage = "IntegralQ[exp] returns True if exp is an integral.";
CheckIntegrals::usage = "CheckIntegrals[jints] checks whether the integrals are placed correct.";
GetSector::usage = "GetSector[jint] returns the sector (List) where the integral lives.";
SubSectorQ::usage = "SubSectorQ[sec1, sec2] checks whether sec1 is a subsector of sec2.";
TopSectorQ::usage = "TopSectorQ[sec, listofsec] checks whether sec is a top sector among a list of sectors, sec must be a member of listofsec.";
GetTopSectorList::usage = "GetTopSectorList[jlist] finds all physical top sectors.";
SplitTarget::usage = "SplitTarget[jlist] split the list of integrals into several parts, each part living in a physical top sector.";


SPList::usage = "SPList[] returns a list of complete scalar products construced by loop momenta and independent external legs.";
DListSymbol::usage = "DListSymbol[] returns a list of {Denominators[1], Denominators[2], ..., Denominators[n]}, where n is the length of SPList[].";
Denominators::usage = "Denominators is a symbol representing denominators.";
CheckCompleteness::usage = "CheckCompleteness[denominators] checks the completeness of denominators.";
SPListToDListSymbol::usage = "SPListToDListSymbol[denominators] returns a list of replacement rules which expresses SPList[] as combinations DListSymbol[].";
ToCompleteExplicit::usage = "ToCompleteExplicit[denominators] generates a complete set based on denominators.";
ToSquare::usage = "ToSquare[prop] gives the corresponding momentum and mass, such that prop==momentum^2+mass.";
ToSquareAll::usage = "ToSquareAll[props] gives the corresponding momenta and masses, such that poprs==momenta^2+masses.";
SquaredDenominators::usage = "SquaredDenominators[denominators] transforms the denominator to squared form.";


FeynmanPara::usage = "FeynmanPara[n] returns a list of Feynman parameters {FeynmanParameters[1], FeynmanParameters[2], ..., FeynmanParameters[n]}.";
FeynmanParameters::usage = "FeynmanParameters is a symbol representing Feynman parameters.";
EvaluateABC::usage = "EvaluateABC[denominators] returns ingredients for computation of graph polynomial.";
EvaluateUF::usage = "EvaluateUF[denominators] returns graph polynomial U, F0 and mass term.";
ZeroSectorQ::usage = "ZeroSectorQ[denominators] checks whether the given sector is scaleless.";
AnalyzeComponent::usage = "AnalyzeComponent[u0, f, massterm] gives basic information of the component.";
AnalyzeTopology::usage = "AnalyzeTopology[denominators] gives the basic information of the topology.";
FactorizeFamily::usage = "FactorizeFamily[denominators, intpatts] factorizes the integral family specified by denominators.";


PrescriptionOfLoop::usage = "PrescriptionOfLoop[loop] returns the prescription of loop momentum, will be one of 1, -1, or 0.";
PrescriptionOf::usage = "PrescriptionOf[prop] returns the prespription of the propagator.";
AnalyzeTopSector::usage = "AnalyzeTopSector[topposi] gives the basic information of the topsector.";
VacuumQ::usage = "VacuumQ[info0] checks whether the component corresponding to info0 is a vacuum factor.";
SingleMassQ::usage = "SingleMassQ[info0] checks whether the component corresponding to info0 is a single-mass vacuum factor.";
PhaseVolumeQ::usage = "PhaseVolumeQ[info0] checks whether the component corresponding to info0 is a phase-space volume factor.";
EndingQ::usage = "EndingQ[info0] checks whether the component corresponding to info0 is an ending.";
AllPossiblePosition::usage = "AllPossiblePosition[info0, mode] gives all possible positions to insert eta.";
AMFCandidateComponent::usage = "AMFCandidateComponent[info0, mode] returns a possible choice to insert eta.";
AMFCandidate::usage = "AMFCandidate[info, mode] returns a possible choice to insert eta.";
AMFPosition::usage = "AMFPosition[topposi, mode] returns a possible choice to insert eta.";
AMFEtaC::usage = "AMFEtaC[posi] generates the a list of coefficient of eta to be inserted to each propagator.";


BranchToLoop::usage = "BranchToLoop[branch] generates a rule which can transforms loop momenta of branches into standard ones.";
BranchScale::usage = "BranchScale[branches, patt] returns whether momenta of branches are large or small.";
FindAllRegion::usage = "FindAllRegion[topposi] gives all possible retions near the infinity.";
RegionRule::usage = "RegionRule[patt] gives a transformation rule of loop momenta with given pattern.";
ZeroRegionQ::usage = "ZeroRegionQ[region, integrals] checks whether the given regions is scaleless.";
ExplicitRetionRule::usage = "ExplicitRetionRule[region] returns the readable replacement rules of loop momenta for current region.";
RegionPower::usage = "RegionPower[integrals, region] gives the leading power of integrals in the given region.";
BoundaryPattern::usage = "BoundaryPattern[regionpowers] generates the actual boundary leading powers when solving differential eqautions.";
FactorSum::usage = "FactorSum[sum] simplifies a summation.";
SimplifyIntegrand::usage = "SimplifyIntegrand[integrand] simplifies a integrand.";
BoundaryIntegrands::usage = "BoundaryIntegrands[integrals,border,region] gives boundary integrands corresponding to given integrals in given given with given boundary orders. ";
ApartRationals::usage = "ApartRationals[rationls] performs partial fraction to a list of rational functions.";
LaportaIntegrals::usage = "LaportaIntegrals[term] transforms a term into Larporta's notation.";
BoundaryIntegrals::usage = "BoundaryIntegrals[integrands] generates boundary integrals.";
ReduceBoundary::usage = "ReduceBoundary[integrals, border, region, dir] reduces boundary integrals.";


Vacuum::usage = "Vacuum[m,n] returns the results of m-loop n-propagator single-mass vacuum integral.";


FindRefinedBasis::usage = "FindRefinedBasis[top, dir] finds a list of refuned basis for a given top sector.";
ReduceToRefinedBasis::usage = "ReduceToRefinedBasis[target, dir] reduces target integrals to refined basis.";


$AMFDirectory::usage = "$AMFDirectory represents the working directory for auxiliary mass flow.";
AMFSystemDirectory::usage = "AMFSystemDirectory[sysid] returns the working directory for system with sysid.";
AMFSystemPathTo::usage = "AMFSystemPathTo[sysid, keyword] returns the file path corresponding to the keyword for the system.";
AMFSystemPath::usage = "AMFSystemPath[keyword] returns the default relative file path corresponding to the keyword.";
AMFSystemWrite::usage = "AMFSystemWrite[sysid, keyword, exp] writes the expressions into the file specified by AMFSystemPathTo[sysid, keyword].";
AMFSystemRead::usage = "AMFSystemRead[sysid, keyword] reads the expressions in the file specified by AMFSystemPathTo[sysid, keyword].";
AMFSystemNextID::usage = "AMFSystemNextID[globalconfig, globalpreferred, config] returns id of next system in $AMFDirectory.";
AMFSystemPrintConfig::usage = "AMFSystemPrintConfig[sysid] prints the config for the system.";
AMFSystemDifferentialEquation::usage = "AMFSystemDifferentialEquation[sysid] sets up the differential equation for the system.";
AMFSystemBoundaryOrder::usage = "AMFSystemBoundaryOrder[sysid] computes the boundary orders needed to solve the differential equations for the system.";
AMFSystemBoundaryCondition::usage = "AMFSystemBoundaryCondition[sysid] reduces the boundary integrals for the system.";
AMFSystemDirection::usage = "AMFSystemDirection[sysid] automatically defines the direction of analytic continuation for the system.";
AMFSystemSetup::usage = "AMFSystemSetup[sysid, preferred, etac] sets up a single system.";
AMFSystemEndingQ::usage = "AMFSystemEndingQ[preferred, endingscheme] checks whether the system is an ending system with respect to the chosen scheme.";
AMFSystemSetupMaster::usage = "AMFSystemSetupMaster[preferred, endingscheme] sets up a single syetem with respect to the chosen scheme. The endingscheme can be a list of schemes.";
AMFSystemsSetup::usage = "AMFSystemsSetup[preferred] sets up systems iteratively.";
AMFSystemsTree::usage = "AMFSystemsTree[headsysid] generates the tree structure of the systems.";
AMFSystemsEnding::usage = "AMFSystemsEnding[headsysid] gives the ending systems of a system tree.";
AMFSystemSolution::usage = "AMFSystemSolution[sysid, epslist] solves the input system and its subsystems and stores the results of locally preferred integrals.";
AMFSystemCombineSolution::usage = "AMFSystemCombineSolution[sysids] combines locally preferred integrals results to obtain globally preferred integrals.";
AMFSystemsSolution::usage = "AMFSystemsSolution[sysids, epslist] solves systems iteratively and return the resutls of globally preferred integrals.";


$FTDirectory::usage = "$FTDirectory represents the working directory for Feynman trick.";
FTAllPairs::usage = "FTAllPairs[top, mode] generates all candidate pairs to introduce Feynman parameters.";
FTSystemsSetup::usage = "FTSystemsSetup[target] sets up systems recursively, a system ID 'sysid' is returned.";
FTSystemsSolution::usage = "FTSystemsSolution[sysid, epslist] solves the systems generated by FTSystemsSetup.";


CacheDirectory::usage = "CacheDirectory[key] returns the cache directory determined by key.";
BlackBoxMaster::usage = "BlackBoxMaster[target, dir] determines a list of master integrals.";
BlackBoxReduce::usage = "BlackBoxReduce[jints, jpreferred, dir] performs black-box reduction from jints to jpreferred.";
BlackBoxDiffeq::usage = "BlackBoxDiffeq[jpreferred, vars, dir] constructs differential equations with jpreferred as preferred masters.";
BlackBoxAMFlow::usage = "BlackBoxAMFlow[jints, epslist, dir] computes jints using black-box auxiliary mass flow.";
BlackBoxFT::usage = "BlackBoxFT[jints, epslist, dir] computes jints using black-box Feynman trick.";
GenerateNumericalConfig::usage = "GenerateNumericalConfig[goal, order] generates {epslist, workingpre, xorder, leadingorder} for automatic evaluations.";
FitEps::usage = "FitEps[epslist, vlist, leading] fits a Laurant expansion with given interpolations.";
SolveIntegrals::usage = "SolveIntegrals[jints, goal, order] solves given integrals with given precision goal up to given eps order.";
SolveIntegralsGaugeLink::usage = "SolveIntegralsGaugeLink[jints, goal, order] executes the same as SolveIntegrals[jints, goal, order].";
TransportIntegrals::usage = "TransportIntegrals[diffeq, refSol, var, {tStart, tEnd}, epslist, opts] transports solved master integrals across kinematic points via C++ desolver MatchingRun/RegularRun (FeynALL Phase-2 10x-50x phase-space scan acceleration).";


Begin["`Private`"];


(* ::Subsection::Closed:: *)
(*common function*)


(* ::Subsubsection::Closed:: *)
(*package*)


$PackageInfo = {"2.0", "10-July-2026"};
$AuthorInfo = "Rui-Jun Huang, Xiao Liu and Yan-Qing Ma";
$Eps = Symbol["Global`eps"];
$Eta = Symbol["Global`eta"];
$JHead = Symbol["Global`j"];
$CTX = $Context;
$Current = DirectoryName[$InputFileName];
$DESolverPath = FileNameJoin[{$Current, "diffeq_solver", "DESolver.m"}];
$DESolverBinary = FileNameJoin[{$Current, "diffeq_solver", "desolver"}];
$WolframPath = First[$CommandLine];
$AMFlowInfoKeywords = {"Family", "Loop", "Leg", "Conservation", "Replacement", "Propagator", "Numeric", "Prescription", "Cut"};


Family := AMFlowInfo["Family"];
Loop := AMFlowInfo["Loop"];
Leg := AMFlowInfo["Leg"];
Conservation := AMFlowInfo["Conservation"];
Replacement := AMFlowInfo["Replacement"];
Propagator := AMFlowInfo["Propagator"];
Numeric := AMFlowInfo["Numeric"];
Prescription := AMFlowInfo["Prescription"];
Cut := AMFlowInfo["Cut"];
NThread := AMFlowInfo["NThread"];


ReducedLeg := Select[Leg, !MemberQ[Keys[Conservation], #]&];
ReducedReplacement := Module[{complete,bare,full},
complete = DeleteDuplicates[Flatten[Outer[Times, ReducedLeg, ReducedLeg]]];
bare = Coefficient[#/.Conservation, complete]&/@Keys[Replacement];
full = GeneralizedTranspose[Append[GeneralizedTranspose[bare], Values[Replacement]]];
If[GeneralizedMatrixRank[bare]<Length[complete], Print["ReducedReplacement: insufficient replacement rules for all independent external scalar products."]; Abort[]];
If[GeneralizedMatrixRank[full]>Length[complete], Print["ReducedReplacement: inconsistent replacement rules."]; Abort[]];
Thread[complete -> GeneralizedRowReduce[full][[;;Length[complete], -1]]]
];
ReducedPropagator := Propagator/.Conservation;


DefinedKeywords[]:=Select[$AMFlowInfoKeywords, Head[AMFlowInfo[#]]=!=AMFlowInfo&];
ExtractGlobalVariables[]:=# -> AMFlowInfo[#]&/@DefinedKeywords[];
DefineGlobalVariables[config_]:=(UnsetGlobalVariables[]; (AMFlowInfo[#[[1]]] = #[[2]])&/@config;);
UnsetGlobalVariables[keys_]:=(Unset[AMFlowInfo[#]]&/@Intersection[keys, DefinedKeywords[]];);
UnsetGlobalVariables[]:=UnsetGlobalVariables[$AMFlowInfoKeywords];
SaveGlobalVariables[n_]:=($Global[n] = ExtractGlobalVariables[];);
LoadGlobalVariables[n_]:=(DefineGlobalVariables[$Global[n]];);
PrintGlobalVariables[]:=(Print/@ExtractGlobalVariables[];);


Attributes[WithGlobalVariables] = {HoldAll};
WithGlobalVariables[cmd_] := Module[{id}, WithCleanup[SaveGlobalVariables[id], cmd, LoadGlobalVariables[id]]];


InitializePackage[]:=Block[{},
Print[MinusString[50]];
Print[StringTemplate["AMFlow: package loaded
Author: `author`
Current version: `ver`
Release date: `date`"][<|"author" -> $AuthorInfo, "ver" -> $PackageInfo[[1]], "date" -> $PackageInfo[[2]]|>]];
Print[MinusString[50]];
SetAMFOptions@@Options[SetAMFOptions];
SetReductionOptions@@Options[SetReductionOptions];
Print[MinusString[50]];
Print[
"To start evaluating a family of loop integrals, you need to define:
 - AMFlowInfo[\"Family\"] as the name of the family (should be a symbol)
 - AMFlowInfo[\"Loop\"] as a list of loop momenta like {l1, l2}
 - AMFlowInfo[\"Leg\"] as a list of external legs like {p1, p2, p3}
 - AMFlowInfo[\"Conservation\"] as a replacement rule of momentum conservation like {p3 -> -p1-p2}
 - AMFlowInfo[\"Replacement\"] as a list of complete replacement rules for scalar products among external legs like {p1^2 -> 0, p2^2 -> 0, p3^2 -> s} 
 - AMFlowInfo[\"Propagator\"] as a list of complete inverse propagators like {l1^2-msq, l2^2, (l1+l2+p1)^2, ...}
 - AMFlowInfo[\"Numeric\"] as a list of replacement rules for involved mass scales like {s -> 100, msq -> 1}
 - AMFlowInfo[\"NThread\"] as the number of threads in use
For phase-space integrations, you also need to define:
 - AMFlowInfo[\"Prescription\"] as a list with the same length as AMFlowInfo[\"Loop\"], each element being 1, -1 or 0 specifying the Feynman prescription of the corresponding loop, where 1 means +i0, -1 means -i0 and 0 means no prescription at all
 - AMFlowInfo[\"Cut\"] as a list with the same length as AMFlowInfo[\"Propagator\"], each element being 1 or 0 specifying whether the corresponding propagator is on cut or not"];
Print[MinusString[50]];
Print[
"Please keep clear of these global variables during computations:
 - eps, which serves as the dimensional regulator
 - eta, which serves as the auxiliary mass parameter
 - j, which serves as the Head of integrals"];
Print[MinusString[50]];
];


Options[SetAMFOptions] = {"AMFMode" -> {"Prescription", "Mass", "Propagator"}, "EndingScheme" -> {"Tradition", "Cutkosky", "SingleMass", "Trivial"}, "D0" -> 4, "WorkingPre" -> 100, "ExtraWorkingPre" -> 0, "ChopPre" -> 20, "XOrder" -> 100, "ExtraXOrder" -> 30, "LearnXOrder" -> -1, "TestXOrder" -> 5, "RationalizePre" -> 100, "RunLength" -> 1000, "UseCache" -> False, "SkipReduction" -> False, "RefineBasis" -> False, "DESolver" -> "MMA", "CacheName" -> "cache", "SplitTarget" -> True, "RecursionMode" -> "AMF", "DebugMode" -> False, "FTMode" -> {"Linear", "Branch", "All"}, "DirectCPPBatch" -> True, "AdaptiveEpsSamples" -> False, "HashSystemCache" -> True, "ParallelBoundaryRegions" -> True};
SetAMFOptions[opt___]:=Block[{},
If[MemberQ[Keys[{opt}], "AMFMode"], $AMFMode = "AMFMode"/.{opt}];
If[MemberQ[Keys[{opt}], "EndingScheme"], $EndingScheme = "EndingScheme"/.{opt}];
If[MemberQ[Keys[{opt}], "D0"], $D0 = "D0"/.{opt}];
If[MemberQ[Keys[{opt}], "WorkingPre"], $WorkingPre = "WorkingPre"/.{opt}];
If[MemberQ[Keys[{opt}], "ExtraWorkingPre"], $ExtraWorkingPre = "ExtraWorkingPre"/.{opt}];
If[MemberQ[Keys[{opt}], "ChopPre"], $ChopPre = "ChopPre"/.{opt}];
If[MemberQ[Keys[{opt}], "XOrder"], $XOrder = "XOrder"/.{opt}];
If[MemberQ[Keys[{opt}], "ExtraXOrder"], $ExtraXOrder = "ExtraXOrder"/.{opt}];
If[MemberQ[Keys[{opt}], "LearnXOrder"], $LearnXOrder = "LearnXOrder"/.{opt}];
If[MemberQ[Keys[{opt}], "TestXOrder"], $TestXOrder = "TestXOrder"/.{opt}];
If[MemberQ[Keys[{opt}], "RationalizePre"], $RationalizePre = "RationalizePre"/.{opt}];
If[MemberQ[Keys[{opt}], "RunLength"], $RunLength = "RunLength"/.{opt}];
If[MemberQ[Keys[{opt}], "UseCache"], $UseCache = "UseCache"/.{opt}];
If[MemberQ[Keys[{opt}], "SkipReduction"], $SkipReduction = "SkipReduction"/.{opt}];
If[MemberQ[Keys[{opt}], "RefineBasis"], $RefineBasis = "RefineBasis"/.{opt}];
If[MemberQ[Keys[{opt}], "DESolver"], $DESolver = "DESolver"/.{opt}];
If[MemberQ[Keys[{opt}], "CacheName"], $CacheName = "CacheName"/.{opt}];
If[MemberQ[Keys[{opt}], "SplitTarget"], $SplitTarget = "SplitTarget"/.{opt}];
If[MemberQ[Keys[{opt}], "RecursionMode"], $RecursionMode = "RecursionMode"/.{opt}];
If[MemberQ[Keys[{opt}], "DebugMode"], $DebugMode = "DebugMode"/.{opt}];
If[MemberQ[Keys[{opt}], "FTMode"], $FTMode = "FTMode"/.{opt}];
If[MemberQ[Keys[{opt}], "DirectCPPBatch"], $DirectCPPBatch = "DirectCPPBatch"/.{opt}];
If[MemberQ[Keys[{opt}], "AdaptiveEpsSamples"], $AdaptiveEpsSamples = "AdaptiveEpsSamples"/.{opt}];
If[MemberQ[Keys[{opt}], "HashSystemCache"], $HashSystemCache = "HashSystemCache"/.{opt}];
If[MemberQ[Keys[{opt}], "ParallelBoundaryRegions"], $ParallelBoundaryRegions = "ParallelBoundaryRegions"/.{opt}];

PrintOptions[SetAMFOptions, $CTX];
If[Head[$AMFMode]=!=List, Print["SetAMFOptions: the option value of \"AMFMode\" should be a list."]; Abort[]];
If[Head[$EndingScheme]=!=List, Print["SetAMFOptions: the option value of \"EndingScheme\" should be a list."]; Abort[]];
];


Options[SetReductionOptions] = {"IBPReducer" -> "FiniteFlow+LiteRed", "BlackBoxRank" -> 3, "BlackBoxDot" -> 0, "ComplexMode" -> True, "DeleteBlackBoxDirectory" -> False};
SetReductionOptions[opt___]:=Block[{},
If[MemberQ[Keys[{opt}], "IBPReducer"], $IBPReducer = "IBPReducer"/.{opt}];
If[MemberQ[Keys[{opt}], "BlackBoxRank"], $BlackBoxRank = "BlackBoxRank"/.{opt}];
If[MemberQ[Keys[{opt}], "BlackBoxDot"], $BlackBoxDot = "BlackBoxDot"/.{opt}];
If[MemberQ[Keys[{opt}], "ComplexMode"], $ComplexMode = "ComplexMode"/.{opt}];
If[MemberQ[Keys[{opt}], "DeleteBlackBoxDirectory"], $DeleteBlackBoxDirectory = "DeleteBlackBoxDirectory"/.{opt}];

PrintOptions[SetReductionOptions, $CTX];
If[MemberQ[Keys[{opt}], "IBPReducer"], GetFile[FileNameJoin[{$Current, "ibp_interface", $IBPReducer, "interface.m"}]]];
];


PrintOptions[func_, ctx_]:=Print[func -> Thread[Keys[Options[func]] -> ToExpression[ctx<>"$"<>#&/@Keys[Options[func]]]]];


(* ::Subsubsection::Closed:: *)
(*general function*)


(*2023-05-13: add "Sequence" to match multi-parameters*)
Options[RunCommand] = {"log" -> False, Sequence@@Options[RunProcess]};
RunCommand[command_, OptionsPattern[]]/;MemberQ[{String, List, "Sequence"}, Head@command]:=Module[{opt,log,wasted,cn,time,prop,err},
opt = #[[1]]->OptionValue@#[[1]]&/@Options[RunProcess];
log = OptionValue@"log";

wasted=0;
cn=0;
While[wasted < 10 || cn < 3,
{time, prop} = AbsoluteTiming[If[log === False, RunProcess[command/."Sequence"->Sequence, Sequence@@opt], RunProcessWithLog[command/."Sequence"->Sequence, log, Sequence@@opt]]];
If[prop["ExitCode"]===0, Break[]];
wasted+=time;
cn++;
Print["RunProcess failed for "<>ToString@cn<>" time"<>If[cn>1, "s", ""]<>": " -> {command, OptionValue@ProcessDirectory}];
Print["Time wasted: "->wasted];
];

If[prop["ExitCode"]=!=0,
  Print["RunCommand: process failed" -> command];
  err = If[AssociationQ[prop], Lookup[prop, "StandardError", ""], ""];
  If[StringQ[err] && err =!= "", Print[StringTake[err, -Min[4096, StringLength[err]]]]];
  If[StringQ[log], Print["Standard error log: ", log <> ".err"]];
  Abort[]];
time
];


(*Possible issue: if the kernel is killed, the process started by this function will keep running.*)
(*Phase-2 M1: adaptive backoff polling 0.02s -> 0.2s eliminates 0.5s latency floor per external call.*)
Options[RunProcessWithLog] = Options[StartProcess];
RunProcessWithLog[command_, log_, OptionsPattern[]] := Module[
  {opt, process, procout, procerr, out, err, pauseDt = 0.02, writeError, tail = ""},
(* ProcessInformation has no StandardError entry. Keep the final diagnostic
   while streaming the full log, without re-reading a potentially large file. *)
writeError[chunk_] := If[StringQ[chunk] && chunk =!= "",
  WriteString[err, chunk];
  tail = StringTake[tail <> chunk, -Min[4096, StringLength[tail] + StringLength[chunk]]]];
WithCleanup[
opt = #[[1]] -> OptionValue[#[[1]]]& /@ Options[StartProcess];
process = StartProcess[command, Sequence@@opt];
procout = ProcessConnection[process, "StandardOutput"];
procerr = ProcessConnection[process, "StandardError"];
{out, err} = (If[FileExistsQ[#], DeleteFile[#]]; OpenAppend[#])& /@ {log <> ".out", log <> ".err"},

While[ProcessStatus[process] === "Running",
WriteString[out, ReadString[procout, EndOfBuffer]];
writeError[ReadString[procerr, EndOfBuffer]];
Pause[pauseDt];
pauseDt = Min[0.2, pauseDt * 1.5]];
WriteString[out, ReadString[procout]];
writeError[ReadString[procerr]];
Append[ProcessInformation[process], "StandardError" -> tail],

Close[out];
Close[err];
KillProcess[process]]
];


GetFile[file_]:=If[!FileExistsQ[file], Print["GetFile: file not found" -> file]; Abort[], Get[file]];
PutFile[exp_, file_]:=Block[{}, CreateDir[DirectoryName[file]]; Put[exp, file]];
CreateDir[dir_]:=If[!DirectoryQ[dir], CreateDirectory[dir]];
DeleteDir[dir_]:=If[DirectoryQ[dir], DeleteDirectory[dir, DeleteContents -> True]];


GeneralizedTranspose[matrix_]:=If[matrix==={}, {}, Transpose[matrix]];
GeneralizedMatrixRank[matrix_]:=If[matrix==={}, 0, MatrixRank[matrix]];
GeneralizedRowReduce[matrix_]:=If[matrix==={}, {}, RowReduce[matrix]];


GeneralizedIdentityMatrix[n_] := If[n === 0, {}, IdentityMatrix[n]];


GeneralizedFrobeniusSolve[{}, 0] := {{}};
GeneralizedFrobeniusSolve[{}, b_Integer] := {};
GeneralizedFrobeniusSolve[a_List, b_Integer] := FrobeniusSolve[a, b];


ToStringInput[exp_]:=ToString[exp, InputForm];
StringToTemplate[list_]:=StringTemplate[StringJoin[Riffle[list, "\n\n\n"]]];


SameSetQ[set1_,set2_]:=SubsetQ[set1, set2] && SubsetQ[set2, set1];


DynamicPartition[l_,p_]:=MapThread[l[[#;;#2]]&, {{0}~Join~Most@#+1, #}&@Accumulate@p];


MaximalGroup[matrix_]:= Flatten[FirstPosition[#, 1]&/@Select[GeneralizedRowReduce[GeneralizedTranspose[matrix]], !AllTrue[#, #===0&]&]];


MinusString[n_]:=StringJoin@@ConstantArray["-", n];


PutFirst[list_]:=If[list==={}, {}, {list}];
GetFirst[list_]:=If[list==={}, {}, First[list]];


AMFLaunchKernels[] := If[NThread > 1 && Kernels[] === {}, LaunchKernels[NThread]];
AMFParallelMap[func_, arg_] := Block[{}, AMFLaunchKernels[]; If[Kernels[] === {}, func /@ arg, ParallelMap[WithGlobalVariables[AMFlowInfo["NThread"] = 1; func[#]]&, arg, DistributedContexts -> All, Method -> "FinestGrained"]]];


DebugPrint[expr___] := If[$DebugMode === True, Print[expr], Hold[expr]];


(* ::Subsubsection::Closed:: *)
(*notation*)


ToJ[ind_]:=$JHead[Family, Sequence@@ind];
FromJ[jint_]:=List@@jint[[2;;]];
JSector[jint_]:=ToJ[If[#<=0, 0, 1]&/@FromJ[jint]];
JProp[jint_]:=Length@Select[FromJ[jint], #>0&];
JProp[jints_List] := Max[0, JProp /@ jints];
JDot[jint_]:=Total@Select[FromJ[jint]-1, #>0&];
JDot[jints_List] := Max[0, JDot /@ jints];
JRank[jint_]:=-Total@Select[FromJ[jint], #<0&];
JRank[jints_List] := Max[0, JRank /@ jints];
IntegralWeight[jint_]:={-JProp[jint], -JDot[jint], -JRank[jint], Min[FromJ[jint]], jint};
SortIntegrals[jints_]:=SortBy[jints, IntegralWeight];
IntegralsIn[expr_] := DeleteDuplicates[Cases[expr, _? (Head[#] === $JHead&), Infinity]];


GetTopSector[jints_]:=If[Max[#]>0, _, 0]&/@GeneralizedTranspose[FromJ/@jints];
GetTopPosition[jints_]:=Flatten@Position[GetTopSector[jints], _?(#===_&)];


IntegralQ[exp_]:=Head[exp]===$JHead && First[exp]===Family && Length[FromJ[exp]]===Length[SPList[]];
CheckIntegrals[jints_]:=If[#=!={}, Print["CheckIntegrals: something wrong with these integrals" -> #]; Abort[]]&@Pick[jints, IntegralQ/@jints, False];


GetSector[jint_]:=If[#>0, 1, 0]&/@FromJ[jint];
SubSectorQ[sec1_, sec2_]:=AllTrue[sec1-sec2, #<=0&];
TopSectorQ[sec_, listofsec_]:=Count[SubSectorQ[sec, #]&/@listofsec, True]===1;
GetTopSectorList[jlist_]:=Block[{sectors},
sectors = DeleteDuplicates[GetSector/@jlist];
Select[sectors, TopSectorQ[#, sectors]&]
];
SplitTarget[jlist_]:=Block[{topsectors,residue,split,tmp},
topsectors = GetTopSectorList[jlist];
residue = jlist;
split = Table[
tmp = Select[residue, SubSectorQ[GetSector[#], topsectors[[i]]]&];
residue = Complement[residue, tmp];
tmp, {i, Length[topsectors]}];
If[residue=!={}, Print["SplitTarget: residue not empty" -> residue]; Abort[]];
split
];


(* ::Subsubsection::Closed:: *)
(*propagator*)


SPList[]:=Join[DeleteDuplicates[Join@@Outer[Times, Loop, Loop]], Join@@Outer[Times, Loop, ReducedLeg]];
SPListSymbol[] := SPList[] /. {Power[a_, 2] :> "SP"[a, a], a_ * b_ :> "SP"[a, b]};
DListSymbol[]:=Denominators/@Range[Length[SPList[]]];


CheckCompleteness[denominators_]:=Module[{rank},
If[Length[denominators]>Length[SPList[]], Print["CheckCompleteness: too many denominators" -> denominators]; Abort[]];
rank = GeneralizedMatrixRank[Coefficient[#/.Conservation, SPList[]]&/@denominators];
If[rank < Length[SPList[]],
Print["CheckCompleteness: denominators are not complete" -> denominators];
Print["CheckCompleteness: try using ToCompleteExplicit[denominators] to make them complete."];
Abort[]];
];


(*denominators should be complete*)
SPListToDListSymbol[denominators_]:=Module[{vars,x,de,sol},
vars = x/@Range[Length[SPList[]]];
de = Expand[denominators/.Conservation]/.Thread[SPList[] -> vars];
sol = Solve[Thread[de==DListSymbol[]], vars][[1]];
Thread[SPList[] -> (vars/.sol)]
];


ToCompleteExplicit[denominators_]:=Module[{pde,all,index},
pde = DeleteDuplicates[Flatten[Outer[Plus, Loop, #]&/@{Loop, ReducedLeg}]/.(2*a_ :> a)]^2;
all = Join[denominators/.Conservation, pde];
index = MaximalGroup[Coefficient[#, SPList[]]&/@all];
all[[index]]
];


ToSquare[denominator_]:=Module[{loop,coe,mom,mass},
loop = Pick[Loop, Exponent[denominator, Loop], 2];
If[loop==={}, Return[$Failed]];
loop = loop[[1]];
coe = Coefficient[denominator/.Conservation, loop, {2, 1, 0}];
{mom, mass} = Expand[Expand[{Sqrt[coe[[1]]]loop+coe[[2]]/(2*Sqrt[coe[[1]]]), coe[[3]]-coe[[2]]^2/(4*coe[[1]])}]/.ReducedReplacement];
If[Intersection[Variables[mass], Loop]=!={}, Return[$Failed]];
{mom, mass}
];
ToSquareAll[denominators_]:=If[!MemberQ[#, $Failed], GeneralizedTranspose[#], Print["ToSquareAll: cannot make squared denominators" -> denominators]; Abort[]]&@(ToSquare/@denominators);
SquaredDenominators[denominators_]:=#[[1]]^2+#[[2]]&@ToSquareAll[denominators];


PropDeg[prop_] := Block[{deg}, deg = Max[Total /@ Keys[CoefficientRules[prop, Loop]]]; If[deg === 1 || deg === 2, deg, Print["PropDeg: bad propagator" -> prop]; Abort[]]];


(*works for linear propagators too*)
RawBranchOf[prop_] := Block[{linear, factor},
If[PropDeg[prop] === 2, If[# === $Failed, $Failed, #[[1]] /. Thread[Leg -> 0]]& @ ToSquare[prop],
linear = FromCoefficientRules[Select[CoefficientRules[prop, Loop], Total[Keys[#]] === 1&], Loop];
factor = Select[FactorList[linear][[All, 1]], Intersection[Variables[#], Loop] =!= {} && Intersection[Variables[#], ReducedLeg] === {}&];
If[Length[factor] === 1, factor[[1]], $Failed]]
];
BranchOf[prop_] := If[# === $Failed, Print["BranchOf: cannot identify this denominator" -> prop]; Abort[], #]& @ RawBranchOf[prop];


SameBranchQ[prop1_, prop2_] := If[RawBranchOf[prop1] === $Failed || RawBranchOf[prop2] === $Failed, False, Intersection[Variables[Factor[RawBranchOf[prop1]/RawBranchOf[prop2]]], Loop] === {}];
ReadPropagatorFactor[prop_] := Coefficient[#, Intersection[Variables[#], Loop][[1]]]^2& @ BranchOf[prop];
GenerateSquare[prop_] := If[PropDeg[prop] === 2, prop, $Eta * BranchOf[prop]^2 + prop];


(* ::Subsubsection::Closed:: *)
(*analysis*)


FeynmanPara[n_]:=FeynmanParameters/@Range[n];


EvaluateABC[denominators_]:=Module[{n,l,e,de,A,B,C,x,Ax,Bx,Cx},
n = Length[denominators];
l = Length[Loop];
e = Length[ReducedLeg];
Table[
de = denominators[[i]]/.Conservation;
A[i] = Table[Which[j===k, Coefficient[de, Loop[[j]]^2], True, 1/2*Coefficient[de, Loop[[j]]*Loop[[k]]]], {j, l}, {k, l}];
B[i] = Table[-1/2*Coefficient[de, Loop[[j]]*ReducedLeg[[k]]], {j, l}, {k, e}] . ReducedLeg;
C[i] = de/.Thread[Loop -> 0], {i, n}];
Total[FeynmanPara[n]*Array[#, n]]&/@{A, B, C}
];


EvaluateUF[denominators_]:=Module[{Ax,Bx,Cx,u,f,f0},
{Ax, Bx, Cx} = EvaluateABC[denominators];
u = If[Ax===0, 0, Expand[Det[Ax]]];
If[u===0, Return[{0, 0, 0}]];
f0 = -ToSquareAll[denominators][[2]] . FeynmanPara[Length[denominators]];
f = Expand[Together[Expand[u(-Cx+Bx . Inverse[Ax] . Bx)]/.ReducedReplacement]-u*f0];
{u, f, f0}
];


ZeroSectorQ[denominators_]:=Block[{ll,u,f,mass,g,var,cri,cons,mat,res,reduce},
ll = Length[denominators];
{u, f, mass} = EvaluateUF[denominators]/.Numeric;
g = u+f+u*mass;
cri = Total[var[#]FeynmanParameters[#]D[g, FeynmanParameters[#]]&/@Range[ll]]-g;
cons = Values[CoefficientRules[cri, FeynmanParameters/@Range[ll]]];
mat = Coefficient[#, var/@Range[ll]]&/@cons;
res = cons/.Thread[var/@Range[ll] -> 0];
!MemberQ[GeneralizedRowReduce[MapThread[Append[#1, #2]&, {mat, res}]], UnitVector[ll+1, ll+1]]
];


AnalyzeComponent[u0_, f_, massterm_]:=Module[{var,loopnum,mass,fterms,vactest,vacQ},
var = Sort[Variables[u0]];
loopnum = Length[Intersection[Variables[If[Head[u0]===Plus, u0[[1]], u0]], var]];
mass = Coefficient[massterm, var];
fterms = If[Head[#]===Plus, List@@#, {#}]&@Expand[f];
vactest = Table[If[Head@fterms[[i]]=!=Times, True, Length@Intersection[List@@fterms[[i]], var] < loopnum+1], {i, Length@fterms}];
vacQ = And@@vactest;
{u0, vacQ, loopnum, var, mass}
];


AnalyzeTopology[denominators_]:=Module[{u,f,massterm,components,info},
{u, f, massterm} = EvaluateUF[denominators];
components = If[Head[#]===Times, List@@#, {#}]&@Factor[u];
info = AnalyzeComponent[#, f, massterm]&/@components;
info = Select[info, #[[3]]>0&];
info = Sort[info, #1[[3]]>=#2[[3]]&];
info
];


ComputeJacobian[rule_] := Power[Abs[Det[Coefficient[#, Keys[rule]]& /@ Values[rule]]], 4 - 2 * $Eps];


(*patts is in fact the indices for master integrals in the family specified by denominators, should only be non-negative integers*)
FactorizeFamily[denominators_, patts_]:=Module[{info,index,u0,vacQ,loopnum,var,mass,mono,tobeloop,mat,x,solved,redef},
info = AnalyzeTopology[denominators];
index = PositionIndex[FeynmanPara[Length[denominators]]];
Table[
{u0, vacQ, loopnum, var, mass} = info[[i]];
mono = If[Head[u0]===Plus, List@@u0, {u0}];
If[vacQ===True && Count[mass, 1]===1 && Count[mass, 0]===Length[mass]-1, 
mono = SortBy[mono, !MemberQ[Variables[#], Pick[var, mass, 1][[1]]]&]];
tobeloop = Flatten[Variables[mono[[1]]]/.index];
mat = Coefficient[#, Loop]&/@ToSquareAll[denominators[[tobeloop]]][[1]];
mat = GeneralizedRowReduce[Append[mat[[#]], -x[#]]&/@Range[Length[mat]]];
solved = FirstPosition[#, 1]&/@mat//Flatten;
redef = Table[Loop[[solved[[k]]]] -> Loop[[solved[[k]]]]-mat[[k]] . Append[Loop, 1], {k, Length[solved]}];
redef = Thread[Keys[redef] -> (Values[redef]/.Thread[x/@Range[Length[mat]] -> Keys[redef]])];
{Keys[redef], Expand[denominators[[Flatten[var/.index]]]/.redef], patts[[All, Flatten[var/.index]]], ComputeJacobian[redef]}, {i, Length[info]}]
];


(* ::Subsubsection::Closed:: *)
(*scheme for eta*)


PrescriptionOfLoop[loop_]:=If[Head[Prescription]===List, Pick[Prescription, Loop, loop][[1]], 1];


PrescriptionOf[prop_]:=Module[{pres},
pres = PrescriptionOfLoop/@Intersection[Variables[prop], Loop];
If[AllTrue[pres, #===0&], Return[0]];
pres = Select[pres, #=!=0&];
If[AllTrue[pres, #===1&], Return[1]];
If[AllTrue[pres, #===-1&], Return[-1]];
$Failed
];


AnalyzeTopSector[topposi_]:=Module[{info,cutinfo,preinfo},
info = AnalyzeTopology[ReducedPropagator[[topposi]]];
cutinfo = If[Head[Cut]===List, Cut[[topposi]], Table[0, Length[topposi]]];
preinfo = PrescriptionOf/@ReducedPropagator[[topposi]];
If[MemberQ[preinfo, $Failed], Print["AnalyzeTopSector: these denominators have conflict prescriptions" -> Pick[ReducedPropagator[[topposi]], preinfo, $Failed]]; Abort[]];
info = {Sequence@@#, cutinfo[[First/@#[[4]]]], preinfo[[First/@#[[4]]]]}&/@info;
info/.Thread[FeynmanPara[Length[topposi]] -> FeynmanPara[Length[ReducedPropagator]][[topposi]]]
];


(*info0: {u0, vacQ, loop, var, mass, cut, pres}*)
VacuumQ[info0_]:=info0[[2]] && AllTrue[info0[[6]], #===0&];
SingleMassQ[info0_]:=VacuumQ[info0] && Count[info0[[5]], 1]===1 && Count[info0[[5]], 0]===Length@info0[[5]]-1;
PhaseVolumeQ[info0_]:=AllTrue[info0[[6]], #===1&] && Length[info0[[4]]]===info0[[3]]+1;
EndingQ[info0_]:=SingleMassQ[info0] || PhaseVolumeQ[info0];


AllPossiblePosition[info0_, "Prescription"]:=Module[{u,vacQ,loopnum,var,mass,cut,pres,props1,props2},
{u, vacQ, loopnum, var, mass, cut, pres} = info0;
PutFirst[First/@Intersection[Pick[var, pres, -1], Pick[var, cut, 0]]]
];
AllPossiblePosition[info0_, "Mass"]:=Module[{u,vacQ,loopnum,var,mass,cut,pres,props,getmass,massiveprops,indepQ},
{u, vacQ, loopnum, var, mass, cut, pres} = info0;
props = Flatten[AllPossiblePosition[info0, "Propagator"]];
Table[getmass[First[var[[i]]]] = mass[[i]], {i, Length@var}];
massiveprops = Select[props, getmass[#]=!=0&];
massiveprops = GatherBy[massiveprops, getmass];
indepQ[mprops_]:=!MemberQ[Variables[Values[ReducedReplacement]], getmass[mprops[[1]]]];
Sort[Select[massiveprops, indepQ], Length[#1]<=Length[#2]&]
];
AllPossiblePosition[info0_, "Propagator"]:=Module[{u,vacQ,loopnum,var,mass,cut,pres,props,branchlength},
{u, vacQ, loopnum, var, mass, cut, pres} = info0;
props = GeneralizedTranspose[{Pick[var, cut, 0]}];
branchlength[v_]:=Length[Complement[var, Variables[Coefficient[u, v, 1]]]];
Map[First, Sort[props, branchlength[#1[[1]]]>=branchlength[#2[[1]]]&], {2}]
];
AllPossiblePosition[info0_, "Branch"]:=Module[{u,vacQ,loopnum,var,mass,cut,pres,findbranch,branches},
{u, vacQ, loopnum, var, mass, cut, pres} = info0;
(*two propgators in the same branch cannot appear in a single monomial of u*)
findbranch[v_]:=Sort[Complement[var, Variables[Coefficient[u, v, 1]]]];
branches = DeleteDuplicates[findbranch/@var];
branches = Intersection[#, Pick[var, cut, 0]]&/@branches;
Map[First, Sort[branches, Length@#1<=Length@#2&], {2}]
];
AllPossiblePosition[info0_, "Loop"]:=Module[{u,vacQ,loopnum,var,mass,cut,pres,findloop,subs,loops},
{u, vacQ, loopnum, var, mass, cut, pres} = info0;
(*x1 x2 + x2 x3 + x3 x1 \[Equal] x1 (x2 + x3) + x2 x3 means x2 and x3 are in the same loop*)
findloop[sub_]:=Sort[Select[If[Head[u]===Plus, List@@u, {u}]*sub^-1, PolynomialQ]];
subs = Times@@@Subsets[var, {loopnum-1}];
loops = DeleteDuplicates@Select[findloop/@subs, #=!={}&];
loops = Intersection[#, Pick[var, cut, 0]]&/@loops;
Map[First, Sort[loops, Length@#1<=Length@#2&], {2}]
];
AllPossiblePosition[info0_, "All"]:=PutFirst[Join@@AllPossiblePosition[info0, "Propagator"]];
AllPossiblePosition[info0_, mode_]:=(Print["AllPossiblePosition: you are using an undefined mode to insert eta: "<>ToStringInput[mode]<>"."];
Print["AllPossiblePosition: please use built-in modes or other defined modes by SetAMFOptions[\"AMFMode\" -> {\"mode1\", \"mode2\", ...}]."];
Print["AllPossiblePosition: built-in modes are \"Prescription\", \"Mass\", \"Propagator\", \"Branch\", \"Loop\" and \"All\"."]; Abort[];);


AMFCandidateComponent[info0_, mode_]:=GetFirst@Which[
!VacuumQ[info0], AllPossiblePosition[info0, mode],
!SingleMassQ[info0], AllPossiblePosition[info0, "Branch"],
True, {}];


AMFCandidate[info_, mode_]:=Module[{candidates},
If[mode==="Prescription" || (mode==="All" && !AllTrue[info, VacuumQ]), candidates = AMFCandidateComponent[#, mode]&/@Select[info, !VacuumQ[#]&]; candidates = PutFirst[Join@@candidates], candidates = AMFCandidateComponent[#, mode]&/@info];
GetFirst[Select[candidates, #=!={}&]]
];


AMFPosition[topposi_, mode_]:=If[topposi==={}, {}, AMFCandidate[AnalyzeTopSector[topposi], mode]];
AMFPosition[topposi_, modelist_List]:=GetFirst[Select[AMFPosition[topposi, #]&/@modelist, #=!={}&]];


AMFEtaC[posi_]:=ConstantArray[0, Length[ReducedPropagator]]-Total[UnitVector[Length[ReducedPropagator], #]&/@posi];


(* ::Subsubsection::Closed:: *)
(*boundary*)


BranchToLoop[candidate_]:=If[Det@#===0, $Failed, Thread[Loop -> Inverse[#] . Loop]]&@Normal[CoefficientArrays[candidate, Loop]][[2]];


BranchScale[branch_, scale_]:=Table[If[And@@(FreeQ[branch[[i]], #]&/@Pick[Loop, scale, 1]), 0, 1], {i, Length@branch}];


FindAllRegion[topposi_]:=Module[{branch0,branch,cutbranch,cutposi,trans,patt,regions,pres},
(*branch0 = ToSquareAll[ReducedPropagator][[1]]/.Thread[ReducedLeg -> 0];*)
branch0 = BranchOf /@ ReducedPropagator;
branch = DeleteDuplicates[branch0[[topposi]]];
cutbranch = If[Head[Cut]===List, Pick[branch0, Cut, 1], {}];
cutposi = Flatten@Table[Position[Expand[branch-cutbranch[[i]]], 0], {i, Length@cutbranch}];
trans = Select[BranchToLoop/@Tuples[branch, Length@Loop], #=!=$Failed&];
patt = Tuples[{0, 1}, Length@Loop];
regions = Join@@Table[{trans[[i]], patt[[j]], BranchScale[Expand[branch/.trans[[i]]], patt[[j]]]}, {i, Length@trans}, {j, Length@patt}];
regions = Select[regions, AllTrue[#[[-1, cutposi]], #===0&]&];
regions = GatherBy[regions, Last][[All, All, ;;2]];
pres = PrescriptionOf/@branch;
regions = Select[#, PrescriptionOf/@Expand[branch/.#[[1]]]===pres&]&/@regions;
If[AnyTrue[regions, #==={}&], Print["FindAllRegion: some regions are prohibited by prescriptions."]; Abort[]];
regions[[All,1]]
];


RegionRule[patt_]:=Thread[Loop -> Power[$Eta, patt/2]Loop];


ZeroRegionQ[region_, integrals_]:=Block[{trans,scale,fullde,factor,expde},
{trans, scale} = region;
fullde = Expand[ReducedPropagator[[GetTopPosition[integrals]]]/.trans/.RegionRule[scale]];
factor = If[FreeQ[#, $Eta], 1, $Eta]&/@fullde;
fullde = Expand[fullde*factor^-1];
expde = Coefficient[fullde, $Eta, 0];
expde = SortBy[expde, (#/.Thread[Join[Loop, ReducedLeg] -> 0])===0&];
expde = expde[[MaximalGroup[Coefficient[#, SPList[]]&/@expde]]];
ZeroSectorQ[expde]
];


ExplicitRetionRule[region_]:=Thread[Keys[region[[1]]] -> (Values[region[[1]]]/.RegionRule[region[[2]]])];


RegionPower[integrals_, region_]:=Module[{trans,scale,fullde,factor,powers,p,behavior,beh},
{trans, scale} = region;
fullde = Expand[ReducedPropagator/.trans/.RegionRule[scale]];
factor = If[FreeQ[#, $Eta], 1, $Eta]&/@fullde;
powers = p/@Range[Length@ReducedPropagator];
behavior = Expand[(2-$Eps)Total[scale]-Total@Pick[powers, factor, $Eta]]/.Numeric;
beh[mi_]:=behavior/.Thread[powers -> FromJ[mi]];
beh/@integrals
];


BoundaryPattern[powers_]:=Module[{group,standard,powers2},
group = Gather[powers[[All,1]], IntegerQ[Expand[#1-#2]]&];
Table[standard[group[[i,j]]] = group[[i,1]], {i, Length[group]}, {j, Length[group[[i]]]}];
powers2 = standard[#[[1]]] -> Expand[# - standard[#[[1]]]]&/@powers;
#[[1,1]] + Max/@GeneralizedTranspose[#[[All,2]]]&/@GatherBy[powers2, Keys]
];


FactorSum[exp_Plus]:=Module[{gcd},
gcd = PolynomialGCD@@exp;
{gcd, Plus@@(Factor[List@@exp*gcd^-1])}
];


Attributes[SimplifyIntegrand] = {Listable};
SimplifyIntegrand[int_]:=Module[{factors,sums,others,factorsum},
factors = If[Head[int]===Times, List@@int, {int}];
sums = Select[factors, Head[#]===Plus&];
others = Times@@Select[factors, Head[#]=!=Plus&];
factorsum = FactorSum/@sums;
Factor[Times@@factorsum[[All,1]]*others]*Times@@factorsum[[All,2]]
];


(*BoundaryIntegrands[integrals_, border_, region_]:=Module[{trans,scale,fullde,factor,expde,completede,sptoD,structure,rules,x,rulex,rules0,powers,p,integrand,behavior,int,integrands,jacobian},
{trans, scale} = region;
fullde = Expand[ReducedPropagator/.trans/.RegionRule[scale]];
factor = If[FreeQ[#, $Eta], 1, $Eta]&/@fullde;
fullde = Expand[fullde*factor^-1];
expde = Coefficient[fullde, $Eta, 0];
completede = ToCompleteExplicit[expde[[GetTopPosition[integrals]]]];
sptoD = SPListToDListSymbol[completede];
fullde = Expand[fullde/.sptoD]/.ReducedReplacement;
expde = Expand[expde/.sptoD]/.ReducedReplacement;

structure = Coefficient[#, $Eta, {0, -1/2, -1}]&/@fullde;
rules = Thread[Flatten[Table[x[i, j], {i, Length@expde}, {j, 3}]] -> Flatten[structure]];
rulex = Flatten[If[Length@#===1, {}, Thread[#[[2;;]] -> #[[1]]]]&/@(Keys/@GatherBy[rules, Values])];
rules0 = Select[rules, #[[2]]===0&];

powers = p/@Range[Length@expde];
integrand = Times@@Table[Power[x[i, 1]+x[i, 2]Power[$Eta, -1/2]+x[i, 3]*$Eta^-1, -p[i]], {i, Length@expde}]/.rules0/.rulex;
integrand = Together[SeriesCoefficient[integrand, {$Eta, Infinity, #}]&/@Range[0, Max[border]]];
integrand = integrand/.rules;

int[k_]:=integrand[[;;border[[k]]+1]]/.Thread[powers -> FromJ[integrals[[k]]]];
integrands = int/@Range[Length[integrals]];

jacobian = Abs[Det[Coefficient[#, Loop]&/@Values[trans]]]^(4-2$Eps);
integrands = jacobian * integrands;

{SquaredDenominators[completede], SimplifyIntegrand[integrands]}
];*)


BoundaryIntegrands[integrals_, border_, region_] := Block[{trans, scale, fullde, factor, structure, rules, x, rulex, rules0, powers, p, integrand},
{trans, scale} = region;
fullde = Expand[ReducedPropagator /. trans /. RegionRule[scale]];
factor = If[FreeQ[#, $Eta], 1, $Eta]& /@ fullde;
fullde = Expand[fullde * factor ^ -1] /. ReducedReplacement /. Thread[SPList[] -> SPListSymbol[]];

structure = Coefficient[#, $Eta, {0, -1/2, -1}]& /@ (fullde + "I0");
rules = Thread[Flatten[Table[x[i, j], {i, Length[fullde]}, {j, 3}]] -> Flatten[structure]];
rulex = Flatten[If[Length[#] === 1, {}, Thread[#[[2;;]] -> #[[1]]]]& /@ (Keys /@ GatherBy[rules, Values])];
rules0 = Select[rules, #[[2]] === 0&];

powers = p /@ Range[Length[fullde]];
integrand = Times @@ Table[Power[x[i, 1] + x[i, 2] * $Eta ^ (-1/2) + x[i, 3] * $Eta ^ -1, -p[i]], {i, Length[fullde]}] /. rules0 /. rulex;
integrand = Together[SeriesCoefficient[integrand, {$Eta, Infinity, #}]& /@ Range[0, Max[border]]];
integrand = integrand /. rules;

SimplifyIntegrand[ComputeJacobian[trans] * integrand[[;;border[[#]] + 1]] /. Thread[powers -> FromJ[integrals[[#]]]]& /@ Range[Length[integrals]]]
];


FindVectorRelations[denominators_] := Block[{append, const, mat, null},
append = Append[denominators, 1];
mat = Coefficient[#, SPListSymbol[]]& /@ append;
const = Expand[append - (mat . SPListSymbol[])];
null = NullSpace[GeneralizedTranspose[MapThread[Append, {mat, const}]]];
If[AnyTrue[Expand[# . append& /@ null], # =!= 0&], Print["FindVectorRelations: inconsistent relations."]; Abort[]];
null
];
FindVectorRelationsAll[denominators_] := # -> FindVectorRelations[denominators[[#]]]& /@ Subsets[Range[Length[denominators]]];


GetDList[expr_] := Sort[Select[Variables[Denominator[expr]], Head[#] === Denominators&]];
SelectIntegrand[integrand_, delist_] := Block[{group},
group = GroupBy[If[Head[integrand] === Plus, List @@ integrand, {integrand}], ContainsAll[delist, GetDList[#]]&];
If[MemberQ[Keys[group], #], Total[group[#]], 0]& /@ {True, False}
];
PartialFraction[rational_, allrelations_] := Block[{dlist, null, all, position},
dlist = GetDList[rational] /. Denominators[k_] :> k;
If[!MemberQ[Keys[allrelations], dlist], Print["PartialFraction: relations not found for these denominators" -> dlist]; Abort[]];
If[(null = dlist /. allrelations) === {}, Return[rational]];
all = Append[Denominators /@ dlist, 1];
position = Complement[Range[Length[null[[1]]]], Flatten[Position[null[[1]], 0]]];
Expand[Dot[-null[[1, position[[;;-2]]]] / null[[1, position[[-1]]]], PartialFraction[#, allrelations]& /@ Together[rational * all[[position[[;;-2]]]] / all[[position[[-1]]]]]]]
];


ApartRationals[rationals_]:=Module[{apart},
apart[rat_List,var_]:=Module[{num,de,apartde},
num = Numerator@rat;
de = Denominator@rat;
apartde = Apart[de^-1, var];
Flatten[num(If[Head@#===Plus, List@@#, {#}]&/@apartde)]
];
Fold[apart, {#}, DListSymbol[]]&/@rationals
];


LaportaIntegrals[term_]:=Module[{ruled},
ruled = CoefficientRules[Denominator[term], DListSymbol[]];
If[Length@ruled=!=1, 
Print["LaportaIntegrals: denominator is not a monomial of DListSymbol" -> term];
Print["LaportaIntegrals: please make sure you are evaluating a physical sector which has a corresponding Feynman diagram."];
Abort[]];
ruled[[1,1]]-#[[1]] -> #[[2]]*ruled[[1, 2]]^-1&/@CoefficientRules[Numerator[term], DListSymbol[]]
];


(*BoundaryIntegrals[completede_,integrands_]:=Module[{finddiff,analyze,partition,integrands2,apartdes,family,familyrule,families,integrals},
finddiff[list_,di_]:=Module[{tmp},
tmp = Cases[list, Plus[di, a_]:>a];
If[tmp==={}, 0, tmp[[1]]]
];

analyze[term_]:=Module[{factors},
factors = FactorList[Denominator[term]][[All,1]];
finddiff[factors, #]&/@DListSymbol[]
];

partition = Length/@integrands;
integrands2 = Join@@integrands;
apartdes = ApartRationals[Denominator[integrands2]^-1];
apartdes = Together[Table[Plus@@@GatherBy[apartdes[[i]], analyze], {i, Length@apartdes}]];
integrands2 = Numerator[integrands2]*apartdes;

Table[
family = analyze[integrands2[[i, j]]];
familyrule = Thread[DListSymbol[] -> DListSymbol[]-family];
integrands2[[i, j]] = {family, LaportaIntegrals[integrands2[[i, j]]/.familyrule]}, 
{i, Length@integrands2}, {j, Length@integrands2[[i]]}];

families = DeleteDuplicates[Join@@integrands2[[All, All, 1]]];
integrals[i_, fam_]:={};
Table[integrals[i, integrands2[[i, j, 1]]] = integrands2[[i, j, 2]], {i, Length@integrands2}, {j, Length@integrands2[[i]]}];

Table[{completede+families[[i]], DynamicPartition[integrals[#, families[[i]]]&/@Range[Length@integrands2], partition]}, {i, Length@families}]
];*)


BoundaryIntegrals[integrands_] := Block[{partition, all, delist, trans, rep, gooddelist, allrel, pf, families, topQ, residue, result, select, ints, fullde, sptoD},
partition = Length /@ integrands;
all = Join @@ integrands;
delist = Select[FactorList[Times @@ Denominator[all]][[All, 1]], !FreeQ[#, "I0"]&]; (*this may include propagators with -"I0"*)
trans = Coefficient[delist, "I0"];
Attributes[rep] = {Listable};
rep[expr_] := expr;
Table[rep[delist[[i]]] = trans[[i]] * Denominators[i], {i, Length[delist]}];
gooddelist = delist * trans ^ -1 /. "I0" -> 0;
allrel = FindVectorRelationsAll[gooddelist];
pf = PartialFraction[#, allrel]& /@ Times @@@ Map[Power[#[[1]], -#[[2]]]&, rep[FactorList /@ Denominator[all]], {2}];

If[(Range[Length[delist]] /. allrel) === {}, families = {Denominators /@ Range[Length[delist]]},
families = DeleteDuplicates[GetDList /@ (If[Head[#] === Plus, Sequence @@ #, Sequence[#]]& /@ pf)];
topQ = Table[Length[Select[families, ContainsAll[#, fam]&]] === 1, {fam, families}];
families = Pick[families, topQ, True]];
residue = pf;
result = Table[
select = SelectIntegrand[#, fam]& /@ residue;
ints = Numerator[all] * select[[All, 1]] /. Denominators[k_] :> gooddelist[[k]] /. "I0" -> 0;
residue = select[[All, 2]];
fullde = SquaredDenominators[ToCompleteExplicit[fam /. Denominators[k_] :> gooddelist[[k]] /. "SP" -> Times]];
sptoD = SPListToDListSymbol[fullde] /. ReducedReplacement /. Thread[SPList[] -> SPListSymbol[]];
{fullde, DynamicPartition[LaportaIntegrals /@ Together[ints /. sptoD], partition]}, {fam, families}];

If[AnyTrue[residue, # =!= 0&], Print["BoundaryIntegrals: something remains in the expression" -> residue]; Abort[]];
result
];


ReduceBoundary[integrals_, border_, region_, dir_]:=Module[{powers,integrands,boundary,prop,allintegrals,cutde,cut,config,masters,rules,f,table,str,coe},
powers = RegionPower[integrals, region];
integrands = BoundaryIntegrands[integrals, border, region];
boundary = BoundaryIntegrals[integrands];
DebugPrint[region -> integrands];
DebugPrint[region -> boundary];
Table[
prop = boundary[[i, 1]];
allintegrals = DeleteDuplicates[Keys/@Flatten[boundary[[i,2]],2]];

WithGlobalVariables[
If[Head[Cut]===List,
cutde = Pick[ReducedPropagator/.region[[1]], Cut, 1];
cut = If[MemberQ[Expand[#-cutde]/.ReducedReplacement, 0], 1, 0]&/@prop;
If[Count[cut, 1]=!=Count[Cut, 1], Print["ReduceBoundary: eta may have been inserted to cut denominators."]; Abort[]];
AMFlowInfo["Cut"] = cut];
AMFlowInfo["Propagator"] = prop;
config = ExtractGlobalVariables[];
{masters, rules} = BlackBoxReduce[ToJ/@allintegrals, {}, dir]];

If[masters==={}, Nothing[],
ClearAll[f];
f[___]:=ConstantArray[0, Length@masters];
Table[f[FromJ@rules[[k, 1]]] = rules[[k, 2]], {k, Length@rules}];
table = Table[
str = boundary[[i, 2, j, k]];
coe = Together[Total[f[#[[1]]]*#[[2]]&/@str]/.Numeric];
If[coe===0, coe = ConstantArray[0, Length@masters]];
coe, {j, Length@boundary[[i,2]]}, {k,Length@boundary[[i,2,j]]}];
{powers, config, masters, table}], {i, Length@boundary}]
];


(* ::Subsubsection::Closed:: *)
(*single-mass vacuum*)


Vacuum[1, 1] := -Gamma[-1 + $Eps];
Vacuum[2, 3] := -Gamma[1 - $Eps]^2*Gamma[$Eps]*Gamma[-1 + 2*$Eps]/Gamma[2 - $Eps];
Vacuum[3, 4] := Gamma[1 - $Eps]^3*Gamma[-1 + 2*$Eps]*Gamma[-2 + 3*$Eps]/Gamma[2 - $Eps];
Vacuum[3, 5] := -Gamma[2 - 3*$Eps]*Gamma[1 - $Eps]^4*Gamma[$Eps]^2*Gamma[-1 + 3*$Eps]/(Gamma[2 - 2*$Eps]^2*Gamma[2 - $Eps]);
Vacuum[4, 5] := -Gamma[1 - $Eps]^4*Gamma[-2 + 3*$Eps]*Gamma[-3 + 4*$Eps]/Gamma[2 - $Eps];
Vacuum[a___] := (Print["Vacuum: undefined single-mass vacuum integral" -> {a}]; Abort[];);


(* ::Subsubsection::Closed:: *)
(*refined basis*)


(*currently, large sector (for instance, #master>15) seems to be a pain*)
(*let's skip those sectors at the moment*)


$RefineBasisCritical = 15;


SectorSampleUpTo[sec_, s_, d_] := Flatten[Outer[SectorSample[sec, #1, #2]&, Range[0, s], Range[0, d], 1], 2];
SectorSample[sec_, s_, d_] := Block[{num, den, isp, dot, tmp},
num = Flatten[Position[sec, 0]];
den = Complement[Range[Length[sec]], num];
isp = GeneralizedFrobeniusSolve[Table[1, Length[num]], s];
dot = GeneralizedFrobeniusSolve[Table[1, Length[den]], d];
ToJ /@ Join @@ Outer[(tmp = sec; tmp[[num]] = -#1; tmp[[den]] = 1 + #2; tmp)&, isp, dot, 1]
];


AllSectors[top_] := Tuples[If[# === 0, {0}, {1, 0}]& /@ top];
SampleIntegrals[top_, s_, d_] := Join @@ (SectorSampleUpTo[#, s, d]& /@ AllSectors[top]);


(*SplitReduction[{masters_, rules_}] := Block[{secmas, index, posi, sel},
secmas = SortBy[GatherBy[masters, JSector], Count[FromJ[JSector[#[[1]]]], 1]&];
index = PositionIndex[masters];
Table[
sel = Reverse[SortIntegrals[Select[Keys[rules], JSector[#] === JSector[mi[[1]]]&]]];
sel = Thread[sel -> Factor[(sel /. rules)[[All, Flatten[index /@ mi]]]]];
sel, {mi, secmas}]
];*)


(*factorizedQ, total length*)
AnalyzeFactors[poly_] := Block[{factors}, factors = FactorList[poly][[All, 1]]; {AllTrue[MemberQ[Variables[#], $Eps] && Variables[#] =!= {$Eps}& /@ factors, # === False&], Length[Expand[poly]]}];
(*factorizedQ, length of largest factor, seems better for complicated problems*)
AnalyzeFactors[poly_] := Block[{factors}, factors = FactorList[poly][[All, 1]]; {AllTrue[MemberQ[Variables[#], $Eps] && Variables[#] =!= {$Eps}& /@ factors, # === False&], Max[Length /@ factors]}];


FunctionWeight[func_] := Block[{num, den, rank},
{num, den} = AnalyzeFactors /@ {Numerator[func], Denominator[func]};
rank = Which[
den[[1]] === False && num[[1]] === True, 0, (*denominator is bad, numerator is good, preferred function*)
den[[1]] === False && num[[1]] === False, 1, (*denominator is bad, numerator is bad, preferred function, if rank-0 is absent in the whole list*)
den[[1]] === True && num[[1]] === True, 2, (*denominator is good, numerator is good, not preferred function*)
den[[1]] === True && num[[1]] === False, 3 (*denominator is good, numerator is bad, not preferred function*)];
{rank, num[[2]]}
];


GoodWeightQ[{rank_, d1_}] := rank < 2;
FunctionSort[list_] := SortBy[Thread[Range[Length[list]] -> FunctionWeight /@ list], Last];
UnitVectorQ[vec_List] := Count[vec, 1] === 1 && Count[vec, 0] === Length[vec] - 1;
ReadBasis[red_] := Keys[DeleteDuplicatesBy[Select[red, UnitVectorQ[Last[#]]&], Values]];
RefinedQ[red_] := !AnyTrue[FunctionWeight /@ Flatten[Values[red]], GoodWeightQ];


RefineReductionBasic[red_] := Block[{sort, nmaster, row, col, invT},
If[(sort = Select[FunctionSort[Flatten[Values[red]]], GoodWeightQ[Values[#]]&]) === {}, Return[red]];
nmaster = Length[red[[1, 2]]];
{row, col} = QuotientRemainder[sort[[1, 1]] - 1, nmaster] + 1;
invT = GeneralizedIdentityMatrix[nmaster];
invT[[col]] = red[[row, 2]];
Thread[Keys[red] -> Factor[Dot[Values[red], Inverse[invT]]]]
];
RefineReduction[red_] := Block[{chain, refine, basis},
chain = {};
refine = red;
basis := ReadBasis[refine];
While[True,
AppendTo[chain, basis];
refine = RefineReductionBasic[refine];
If[AnyTrue[chain, SameSetQ[basis, #]&], Break[]]]; (*this can avoid infinite loop, but cannot guarantee a factorized basis*)
refine
];


(*ReduceSampleIntegrals[top_, s_, d_, dir_] := Block[{func, sectors},
func = Block[{Print}, WithGlobalVariables[Factor @ BlackBoxReduce[SectorSampleUpTo[AMFlowInfo["Cut"] = #, s, d], {}, FileNameJoin[{dir, "cut", ToStringInput[FromDigits[Reverse[#], 2]]}]][[2]]]]&;
sectors = DeleteDuplicates[FromJ /@ JSector /@ BlackBoxMaster[SectorSampleUpTo[top, 0, 0], Evaluate[dir]]];
AMFParallelMap[func, sectors]
];*)


(*FindRefinedBasis[top_, dir_] := Block[{time, s, d, red},
Print["FindRefinedBasis: started."];
time = AbsoluteTiming[
s = d = 1;
While[True,
Print[StringTemplate["FindRefinedBasis: working with rank-`1` dot-`2` sample integrals."][ToStringInput[s], ToStringInput[d]]];
red = RefineReduction /@  ReduceSampleIntegrals[top, s, d, dir](*SplitReduction[BlackBoxReduce[SampleIntegrals[top, s, d], {}, dir]]*);
If[AllTrue[(FunctionWeight /@ Flatten[Values[red]])[[All, 1]], # >= 2&], Break[]];
If[s > d, d++, s++]]][[1]];
Print[StringTemplate["FindRefinedBasis: finished in `1`s."][ToStringInput[Ceiling[time]]]];
Join @@ ReadBasis /@  red
];*)


ReduceSampleIntegrals[sec_, s_, d_, dir_] := WithGlobalVariables[Factor @ BlackBoxReduce[SectorSampleUpTo[AMFlowInfo["Cut"] = sec, s, d], {}, FileNameJoin[{dir, "sec_red", ToStringInput[FromDigits[Reverse[sec], 2]]}]][[2]]];
FindRefinedBasisSector[sec_, dir_] := Block[{s = 1, d = 1, red}, While[!RefinedQ[DebugPrint[sec -> {s, d}]; red = RefineReduction[ReduceSampleIntegrals[sec, s, d, dir]]], If[s > d, d++, s++]]; ReadBasis[red]];
FindRefinedBasis[top_, dir_] := Join @@ AMFParallelMap[FindRefinedBasisSector[#, dir]&, DeleteDuplicates[FromJ /@ JSector /@ BlackBoxMaster[SectorSampleUpTo[top, 0, 0], dir]]];
FindRefinedBasis[top_, dir_] := Join @@ AMFParallelMap[If[Length[#] > $RefineBasisCritical, DebugPrint["large sector" -> #]; #, FindRefinedBasisSector[GetSector[#[[1]]], dir]]&, GatherBy[BlackBoxMaster[SectorSampleUpTo[top, 0, 0], dir], JSector]];
ReduceToRefinedBasis[target_, dir_ : Unevaluated[CacheDirectory["reduce"]]] := If[target ==={}, {{}, {}}, BlackBoxReduce[target, FindRefinedBasis[GetTopSector[target], dir], dir]];


(* ::Subsection::Closed:: *)
(*auxiliary mass flow*)


(* ::Subsubsection::Closed:: *)
(*file structure*)


AMFSystemDirectory[sysid_]:=FileNameJoin[{$AMFDirectory, ToStringInput[sysid]}];
AMFSystemPathTo[sysid_, keyword_]:=FileNameJoin[{AMFSystemDirectory[sysid], AMFSystemPath[keyword]}];


AMFSystemPath["GlobalConfig"] = "globalconfig";
AMFSystemPath["Preferred"] = "preferred";
AMFSystemPath["Config"] = "config";
AMFSystemPath["GoodBasis"] = "goodbasis";
AMFSystemPath["BasisChange"] = "basischange";
AMFSystemPath["DiffeqSetup"] = "diffeqsetup";
AMFSystemPath["Masters"] = "masters";
AMFSystemPath["Diffeq"] = "diffeq";
AMFSystemPath["BPattern"] = "bpattern";
AMFSystemPath["BOrder"] = "border";
AMFSystemPath["BoundaryReduce"] = "boundaryreduce";
AMFSystemPath["Boundary"] = "boundary";
AMFSystemPath["Direction"] = "direction";
AMFSystemPath["SubSystem"] = "subsystem";
AMFSystemPath["EpsList"] = "epslist";
AMFSystemPath["BoundaryMI"] = "boundarymi";
AMFSystemPath["Solution"] = "solution";
AMFSystemPath[a___]:=(Print["AMFSystemPath: undefined keyword" -> {a}]; Abort[];);


AMFSystemWrite[sysid_, keyword_, exp_]:=PutFile[exp, AMFSystemPathTo[sysid, keyword]];
AMFSystemRead[sysid_, keyword_]:=GetFile[AMFSystemPathTo[sysid, keyword]];


(*When UseCache is enabled, we must ensure the system we find has the same global and local config as well as preferred integrals.*)
(*Phase-2 M3: O(1) SHA-256 content-addressed index eliminates O(N^2) directory scans.*)
AMFSystemNextID[globalconfig_, preferred_, config_]:=Block[{sysid = 1, idxFile, idxMap, keyHash},
idxFile = FileNameJoin[{$AMFDirectory, "sys_index.m"}];
idxMap = If[$HashSystemCache === True && FileExistsQ[idxFile], Quiet[Get[idxFile]], <||>];
If[!AssociationQ[idxMap], idxMap = <||>];
keyHash = Hash[{globalconfig, preferred, config}, "SHA256", "HexString"];
If[$UseCache && $HashSystemCache === True && KeyExistsQ[idxMap, keyHash],
  sysid = idxMap[keyHash];
  If[DirectoryQ[AMFSystemDirectory[sysid]] &&
     AMFSystemRead[sysid, "GlobalConfig"] === globalconfig &&
     AMFSystemRead[sysid, "Preferred"] === preferred &&
     AMFSystemRead[sysid, "Config"] === config,
     Return[sysid]];
];
sysid = 1;
While[DirectoryQ[AMFSystemDirectory[sysid]],
If[$UseCache && 
AMFSystemRead[sysid, "GlobalConfig"] === globalconfig && 
AMFSystemRead[sysid, "Preferred"] === preferred && 
AMFSystemRead[sysid, "Config"] === config, Break[]];
sysid++];
AMFSystemWrite[sysid, "GlobalConfig", globalconfig];
AMFSystemWrite[sysid, "Preferred", preferred];
AMFSystemWrite[sysid, "Config", config];
If[$HashSystemCache === True,
  idxMap[keyHash] = sysid;
  PutFile[idxMap, idxFile]];
sysid
];


(* ::Subsubsection::Closed:: *)
(*setup of a single system*)


AMFSystemPrintConfig[sysid_] := WithGlobalVariables[DefineGlobalVariables[AMFSystemRead[sysid, "Config"]]; PrintGlobalVariables[]];


AMFSystemDifferentialEquation[sysid_]:=Module[{time1,preferred,red,res,time2},
Print[StringTemplate["AMFSystemDifferentialEquation: preparing differential equations for system `1`."][ToStringInput[sysid]]];
time1 = AbsoluteTime[];
If[!FileExistsQ[AMFSystemPathTo[sysid, "Diffeq"]], 
WithGlobalVariables[
DefineGlobalVariables[AMFSystemRead[sysid, "Config"]];
preferred = DeleteDuplicates[AMFSystemRead[sysid, "Preferred"][[3]]];
red = If[$RefineBasis === True, ReduceToRefinedBasis[preferred, AMFSystemPathTo[sysid, "GoodBasis"]], {preferred, Thread[preferred -> GeneralizedIdentityMatrix[Length[preferred]]]}];
AMFSystemWrite[sysid, "BasisChange", red];
res = BlackBoxDiffeq[red[[1]], {$Eta}, AMFSystemPathTo[sysid, "DiffeqSetup"]];
If[!ContainsAll[res[[1]], red[[1]]], Print["AMFSystemDifferentialEquation: target master integrals not included in the differential equations" -> Complement[red[[1]], res[[1]]]];
If[$SkipReduction === True, Print["AMFSystemDifferentialEquation: you have enabled \"SkipReduction\", please make sure the integrals you povided indeed form (a subset of) a basis, or simply disable \"SkipReduction\"."];]; Abort[]];
AMFSystemWrite[sysid, "Masters", res[[1]]];
AMFSystemWrite[sysid, "Diffeq", res[[3, 1]]]]];
time2 = AbsoluteTime[];
Print[StringTemplate["AMFSystemDifferentialEquation: differential equations for system `` prepared with `` master integrals in ``s."][sysid, Length[AMFSystemRead[sysid, "Masters"]], Ceiling[time2-time1]]];
];


AMFSystemBoundaryOrder[sysid_]:=Module[{time1,template,rule,demi,regions,powers,pattern,name,time2},
Print[StringTemplate["AMFSystemBoundaryOrder: determining boundary orders for system `1`."][ToStringInput[sysid]]];
time1 = AbsoluteTime[];
If[!FileExistsQ[AMFSystemPathTo[sysid, "BOrder"]], 
template = StringToTemplate[{
"If[$FrontEnd===Null,$InputFileName,NotebookFileName[]]//DirectoryName//SetDirectory;
Get[`desolver`];
SetDefaultOptions[];
SetGlobalOptions[\"WorkingPre\" -> `wkpre`, \"Solver\" -> `solver`];
SetExpansionOptions[\"ExtraXOrder\" -> `exorder`];",
"If[!FileExistsQ[`diffeq`], Print[\"error: diffeq not found.\"]; Abort[]];
diffeq = Get[`diffeq`];
{regions, powers, pattern} = Get[`bpattern`];",
"epsrule = {eps \[Rule] 10^-4};
deinf = Together[-Power[eta,-2](diffeq/.epsrule/.eta -> 1/eta)];
npattern = -pattern/.epsrule;
orders = DetermineBoundaryOrder[deinf, #]&/@npattern;",
"border = Table[
k = Select[Range[Length[pattern]], IntegerQ[pattern[[#, 1]]-powers[[i, 1]]]&][[1]];
orders[[k]]-(pattern[[k]]-powers[[i]]),  {i, Length[powers]}];
border = Map[If[#<0,-1,#]&, border, {2}];",
"Put[border, `border`];
Quit[];"}];

rule = <|
"desolver" -> ToStringInput[$DESolverPath],
"wkpre" -> ToStringInput[$WorkingPre],
"solver" -> ToStringInput[$DESolver],
"exorder" -> ToStringInput[$ExtraXOrder],
"diffeq" -> ToStringInput[AMFSystemPath["Diffeq"]],
"bpattern" -> ToStringInput[AMFSystemPath["BPattern"]],
"border" -> ToStringInput[AMFSystemPath["BOrder"]]
|>;

WithGlobalVariables[
DefineGlobalVariables[AMFSystemRead[sysid, "Config"]];
demi = AMFSystemRead[sysid, "Masters"];
regions = Select[FindAllRegion[GetTopPosition[demi]], !ZeroRegionQ[#, demi]&];
powers = RegionPower[demi, #]&/@regions;
pattern = BoundaryPattern[powers];
AMFSystemWrite[sysid, "BPattern", {regions, powers, pattern}]];

name = AMFSystemPathTo[sysid, "BOrder"];
FileTemplateApply[template, rule, name<>".wl"];
RunCommand[{$WolframPath, "-noinit", "-noprompt", "-script", name<>".wl"}, "log" -> name<>".log"]];
time2 = AbsoluteTime[];
Print[StringTemplate["AMFSystemBoundaryOrder: boundary orders for system `1` determined in `2`s."][ToStringInput[sysid], ToStringInput[Ceiling[time2-time1]]]];
];


AMFSystemBoundaryCondition[sysid_]:=Module[{time1,demi,border,regions,powers,pattern,boundaries,reduceRegion,time2},
Print[StringTemplate["AMFSystemBoundaryCondition: preparing boundary integrals for system `1`."][ToStringInput[sysid]]];
time1 = AbsoluteTime[];
If[!FileExistsQ[AMFSystemPathTo[sysid, "Boundary"]], 
demi = AMFSystemRead[sysid, "Masters"];
border = AMFSystemRead[sysid, "BOrder"];
{regions, powers, pattern} = AMFSystemRead[sysid, "BPattern"];
Print[StringTemplate["AMFSystemBoundaryCondition: `1` possible integration regions around eta = Infinity."][ToStringInput[Length[regions]]]];

WithGlobalVariables[
DefineGlobalVariables[AMFSystemRead[sysid, "Config"]];
reduceRegion[i_] := Block[{reduce, rdir},
Print[StringTemplate["AMFSystemBoundaryCondition: region `1` with transformation `2`."][ToStringInput[i], ToStringInput[ExplicitRetionRule[regions[[i]]]]]];
rdir = If[$ParallelBoundaryRegions === True && Length[regions] > 1, FileNameJoin[{AMFSystemPathTo[sysid, "BoundaryReduce"], "reg_" <> ToString[i]}], AMFSystemPathTo[sysid, "BoundaryReduce"]];
reduce = If[Max[border[[i]]] < 0, {}, ReduceBoundary[demi, border[[i]], regions[[i]], rdir]];
Print[StringTemplate["AMFSystemBoundaryCondition: region `1` finished."][ToStringInput[i]]];
reduce];
boundaries = Join @@ If[$ParallelBoundaryRegions === True && Length[regions] > 1 && NThread > 1,
  AMFParallelMap[reduceRegion, Range[Length[regions]]],
  Table[reduceRegion[i], {i, Length[regions]}]];
AMFSystemWrite[sysid, "Boundary", boundaries]]];
time2 = AbsoluteTime[];
Print[StringTemplate["AMFSystemBoundaryCondition: boundary integrals for system `1` prepared in `2`s."][ToStringInput[sysid], ToStringInput[Ceiling[time2-time1]]]];
];


AMFSystemDirection[sysid_]:=Module[{prop,pres,direction},
If[!FileExistsQ[AMFSystemPathTo[sysid, "Direction"]], 
WithGlobalVariables[
DefineGlobalVariables[AMFSystemRead[sysid, "Config"]];
prop = Select[ReducedPropagator, !FreeQ[#, $Eta]&];
pres = PrescriptionOf[Total[Variables[prop]]];
If[pres===$Failed, Print["AMFSystemDirection: cannot define a self-consistent direction for continuation."]; Abort[]];
direction = If[pres===-1, "Im", "NegIm"];
AMFSystemWrite[sysid, "Direction", direction]]];
];


AMFSystemSetup[sysid_]:=Module[{time1,time2},
Print[MinusString[30]];
Print[StringTemplate["AMFSystemSetup: setting up system `1`."][ToStringInput[sysid]]];
time1 = AbsoluteTime[];
AMFSystemPrintConfig[sysid];
If[FreeQ[AMFSystemRead[sysid, "Config"], $Eta], Print["AMFSystemSetup: this is an ending system."],
AMFSystemDifferentialEquation[sysid];
AMFSystemBoundaryOrder[sysid];
AMFSystemBoundaryCondition[sysid];
AMFSystemDirection[sysid]];
time2 = AbsoluteTime[];
Print[StringTemplate["AMFSystemSetup: system `1` set up in `2`s."][ToStringInput[sysid], ToStringInput[Ceiling[time2-time1]]]];
];


(* ::Subsubsection::Closed:: *)
(*ending scheme*)


(*"Tradition": to deal with integrals which have possible propagators to insert eta*)
(*"Cutkosky": to deal with integrals which are treated as ending by "Tradition" and have only one cut component*)
(*"SingleMass": to deal with integrals which are treated as ending by "Tradition" and "Cutkosky",i.e., product of single-mass vacuum integrals*)
(*"Trivial": to deal with integrals which are treated as ending by all the other schemes*)
AMFSystemEndingQ[preferred_, "Tradition"]:=AMFPosition[GetTopPosition[preferred], $AMFMode]==={};
AMFSystemEndingQ[preferred_, "Cutkosky"]:=Module[{posi,info,cutcom},
posi = GetTopPosition[preferred];
info = AnalyzeTopSector[posi];
cutcom = Select[info, PhaseVolumeQ];
!(AllTrue[EndingQ/@info, TrueQ] && Length[cutcom]===1)
];
AMFSystemEndingQ[preferred_, "SingleMass"]:=Module[{posi,info,cutcom},
posi = GetTopPosition[preferred];
info = AnalyzeTopSector[posi];
cutcom = Select[info, PhaseVolumeQ];
!(AllTrue[EndingQ/@info, TrueQ] && Length[cutcom]===0 && Length[Loop]>0 && AllTrue[Join@@(FromJ/@preferred), #>=0&])
];
AMFSystemEndingQ[preferred_, "Trivial"]:=False;


(*append the "Trivial" scheme, ensuring that there is always a scheme to deal with integrals which others cannot handle*)
AMFSystemSetupMaster[preferred_, schemes_List]:=AMFSystemSetupMaster[preferred, Select[Append[schemes, "Trivial"], AMFSystemEndingQ[preferred, #] === False&][[1]]];


AMFSystemSetupMaster[preferred_, "Tradition"]:=Module[{global,prefer,config,sysid},
global = ExtractGlobalVariables[];
prefer = {preferred, Table[1, Length[preferred]], preferred, Identity};
WithGlobalVariables[
AMFlowInfo["Propagator"] = ReducedPropagator + $Eta * AMFEtaC@AMFPosition[GetTopPosition[preferred], $AMFMode];
config = ExtractGlobalVariables[]];
sysid = AMFSystemNextID[global, prefer, config];
AMFSystemSetup[sysid];
{sysid}
];
AMFSystemSetupMaster[preferred_, "Cutkosky"]:=Module[{cutcom,global,prefactor,prefer,config,sysid},
cutcom = Select[AnalyzeTopSector[GetTopPosition[preferred]], PhaseVolumeQ];
If[!AllTrue[cutcom[[1, 5]]/.AMFlowInfo["Numeric"], #>=0&], Print["AMFSystemSetupMaster: unable to apply Cutkosky rules due to unphysical masses."]; Abort[]];
global = ExtractGlobalVariables[];
prefactor = ConstantArray[2 (Pi^(2-$Eps)*(2Pi)^(2$Eps-4))^cutcom[[1,3]] (-1)^(cutcom[[1,3]]+1), Length[preferred]];
prefer = {preferred, prefactor, preferred, Im};
WithGlobalVariables[
UnsetGlobalVariables[{"Prescription", "Cut"}];
AMFlowInfo["Propagator"] = ReducedPropagator + $Eta * AMFEtaC@AMFPosition[GetTopPosition[preferred], $AMFMode];
config = ExtractGlobalVariables[]];
sysid = AMFSystemNextID[global, prefer, config];
AMFSystemSetup[sysid];
{sysid}
];
AMFSystemSetupMaster[preferred_, "SingleMass"]:=Module[{global,faminfo,loop,prop,mas,jacobian,drop,droploop,prefactor,jpre,prefer,config,sysid},
global = ExtractGlobalVariables[];
faminfo = FactorizeFamily[ReducedPropagator[[#]]/.Thread[ReducedLeg -> 0], (FromJ/@preferred)[[All, #]]]&[GetTopPosition[preferred]];
Table[
{loop, prop, mas, jacobian} = faminfo[[i]];
drop = Position[ToSquareAll[prop][[2]], -1][[1, 1]];
droploop = ToSquare[prop[[drop]]][[1]];
prefactor = Block[{m = Total/@mas-mas[[All, drop]]-(Length[loop]-1)*(2-$Eps), n = mas[[All, drop]]}, Simplify[jacobian*((-1)^(-n)*Gamma[2-$Eps-m]*Gamma[-2+$Eps+m+n])*(Gamma[2-$Eps]*Gamma[n])^-1]];
jpre = ToJ[PadRight[Drop[#, {drop}], (Length[loop]+2)(Length[loop]-1)/2]]&/@mas;
prefer = {preferred, prefactor, jpre, Identity};
WithGlobalVariables[
AMFlowInfo["Loop"] = Select[loop, #=!=droploop&];
AMFlowInfo["Leg"] = {droploop};
AMFlowInfo["Conservation"] = {};
AMFlowInfo["Replacement"] = {droploop^2 -> -1};
AMFlowInfo["Propagator"] = ToCompleteExplicit[Drop[prop, {drop}]];
AMFlowInfo["Numeric"] = {};
UnsetGlobalVariables[{"Prescription", "Cut"}];
AMFlowInfo["Propagator"] = ReducedPropagator + $Eta * AMFEtaC@AMFPosition[GetTopPosition[jpre], $AMFMode];
config = ExtractGlobalVariables[]];
sysid = AMFSystemNextID[global, prefer, config];
AMFSystemSetup[sysid];
sysid, {i, Length[faminfo]}]
];
AMFSystemSetupMaster[preferred_, "Trivial"]:=Module[{global,prefer,config,sysid},
global = ExtractGlobalVariables[];
prefer = {preferred, Table[1, Length[preferred]], preferred, Identity};
config = ExtractGlobalVariables[];
sysid = AMFSystemNextID[global, prefer, config];
AMFSystemSetup[sysid];
{sysid}
];


(* ::Subsubsection::Closed:: *)
(*iterative setup*)


AMFSystemsSetup[preferred_]:=Module[{sysids,boundary,subsystem},
sysids = AMFSystemSetupMaster[preferred, $EndingScheme];

WithGlobalVariables[
Table[
subsystem = {};
If[FileExistsQ[AMFSystemPathTo[sysid, "Masters"]],
boundary = AMFSystemRead[sysid, "Boundary"];
Table[
DefineGlobalVariables[boundary[[i, 2]]];
AppendTo[subsystem, AMFSystemsSetup[boundary[[i, 3]]]], {i, Length@boundary}]];
AMFSystemWrite[sysid, "SubSystem", subsystem], {sysid, sysids}]];

sysids
];


AMFSystemsTree[headsysid_]:=Module[{rule},
rule = {headsysid -> AMFSystemRead[headsysid, "SubSystem"]};
Join[Sequence@@AMFSystemsTree/@Flatten[Values[rule]], rule]
];


AMFSystemsEnding[headsysid_]:=Keys@Select[AMFSystemsTree[headsysid], #[[2]]==={}&];


(* ::Subsubsection::Closed:: *)
(*solution*)


(*Phase-2 M1: Direct OpenMP C++ desolver YAML batch execution bypassing LaunchKernels & per-eps WSTP.*)
AMFSystemDirectCPPCompatibleQ[basischange_, masters_] := Block[{mat},
  $DirectCPPBatch === True &&
  $DESolver === "CPP" &&
  FileExistsQ[$DESolverBinary] &&
  Length[basischange] === 2 &&
  Values[basischange[[2]]] === GeneralizedIdentityMatrix[Length[basischange[[1]]]] &&
  ContainsAll[masters, basischange[[1]]]
];

AMFSystemSolutionDirectCPP[sysid_, epslist_] := Module[
  {dir, basischange, masters, diffeq, boundary, direction, boundaryMI, regions, powers, pattern,
   allExps, patExprs, nEps, nPat, nMI, bmapAll, evaluate, jobFile, solFile, rawSol, masterIdx, pickSol,
   toInputStr, yamlLines},
  dir = AMFSystemDirectory[sysid];
  basischange = AMFSystemRead[sysid, "BasisChange"];
  masters = AMFSystemRead[sysid, "Masters"];
  diffeq = AMFSystemRead[sysid, "Diffeq"];
  boundary = AMFSystemRead[sysid, "Boundary"];
  direction = AMFSystemRead[sysid, "Direction"];
  boundaryMI = AMFSystemRead[sysid, "BoundaryMI"];
  {regions, powers, pattern} = AMFSystemRead[sysid, "BPattern"];
  pattern = Select[pattern, AnyTrue[Flatten[#[[1]] - boundary[[All, 1]]], IntegerQ]&];

  toInputStr[x_] := ToString[x, InputForm, NumberMarks -> False];
  (* Match DESolver`ConvertBCS[ReverseBCS /@ bc]: each mod-Z congruence class uses
     its MAXIMUM eta-exponent across all masters in pattern and active boundary
     regions so every shift patExpr - p0[[m]] is guaranteed to be a non-negative
     integer >= 0, preventing negative-order out-of-bounds writes in C++ desolver. *)
  allExps = Join[
    Flatten[pattern],
    Join @@ Table[
      Pick[boundary[[r, 1]], Positive[Length /@ boundary[[r, -1]]]],
      {r, Length[boundary]}
    ]
  ];
  patExprs = Map[
    Function[cls,
      With[{ref = cls[[1]]},
        Expand[ref + Max[Expand[# - ref]& /@ cls]]
      ]
    ],
    Gather[allExps, IntegerQ[Expand[#1 - #2]]&]
  ];
  nEps = Length[epslist];
  nPat = Length[patExprs];
  nMI = Length[masters];
  evaluate[tab_, list_, epsr_] := Map[#.list&, tab /. epsr, {2}];

  bmapAll = Table[
    Module[{epsr = {$Eps -> epslist[[n]]}, bmi, bvals, acc},
      bmi = Map[N[#, $WorkingPre]&, Values[boundaryMI][[All, All, n]], {2}];
      bvals = MapThread[evaluate[#1, #2, epsr]&, {boundary[[All, -1]], bmi}];
      acc = Table[<||>, {nPat}, {nMI}];
      Do[
        Module[{p0 = boundary[[r, 1]], ordVals, pIdx, shift, ord, val},
          Do[
            ordVals = bvals[[r, m]];
            If[Length[ordVals] > 0,
              pIdx = SelectFirst[Range[nPat], IntegerQ[Expand[patExprs[[#]] - p0[[m]]]]&, 0];
              If[pIdx === 0,
                Print["AMFSystemSolutionDirectCPP: unmatched boundary power -> ", p0[[m]]];
                Abort[]];
              shift = Expand[patExprs[[pIdx]] - p0[[m]]];
              If[!IntegerQ[shift] || shift < 0,
                Print["AMFSystemSolutionDirectCPP: invalid negative boundary shift -> ", {patExprs[[pIdx]], p0[[m]], shift}];
                Abort[]];
              Do[
                val = N[ordVals[[o]], $WorkingPre];
                If[val =!= 0,
                  ord = shift + o - 1;
                  acc[[pIdx, m]] = Append[acc[[pIdx, m]], ord -> Lookup[acc[[pIdx, m]], ord, 0] + val];
                ];
              , {o, Length[ordVals]}];
            ];
          , {m, nMI}];
        ];
      , {r, Length[boundary]}];
      Map[
        Function[a,
          Module[{nz = Select[KeySort[a], # =!= 0 &]},
            Flatten[KeyValueMap[{#1, N[#2, $WorkingPre]}&, nz]]
          ]
        ],
        acc, {2}
      ]
    ], {n, nEps}];

  PutFile[diffeq, FileNameJoin[{dir, "cpp_diffeq"}]];
  PutFile[patExprs, FileNameJoin[{dir, "cpp_powers"}]];
  PutFile[bmapAll, FileNameJoin[{dir, "cpp_bmap"}]];
  PutFile[epslist, FileNameJoin[{dir, "cpp_epslist"}]];

  jobFile = FileNameJoin[{dir, "cpp_amflow_job.yaml"}];
  solFile = FileNameJoin[{dir, "cpp_sol"}];
  yamlLines = StringRiffle[{
    "Job: AMFlow",
    "DiffEq: cpp_diffeq",
    "Solution: cpp_sol",
    "Pattern: cpp_powers",
    "BoundaryExpansion: cpp_bmap",
    "EpsList: cpp_epslist",
    "NThread: " <> ToString[Max[1, NThread]],
    "WorkingPre: " <> ToString[$WorkingPre],
    "XOrder: " <> ToString[$XOrder],
    "RationalizePre: " <> ToString[$RationalizePre],
    "ExtraXOrder: " <> ToString[$ExtraXOrder],
    "RunLength: " <> ToString[$RunLength],
    "Direction: " <> ToString[direction],
    "Prescription: 1",
    "Variable: eta"
  }, "\n"];
  Export[jobFile, yamlLines, "Text"];

  Print[StringTemplate["AMFSystemSolutionDirectCPP: running OpenMP C++ desolver on system `1` (`2` eps, `3` threads)."][ToStringInput[sysid], ToString[nEps], ToString[Max[1, NThread]]]];
  RunCommand[{$DESolverBinary, jobFile}, "log" -> FileNameJoin[{dir, "cpp_solution.log"}]];
  rawSol = GetFile[solFile];
  masterIdx = PositionIndex[masters];
  pickSol = rawSol[[All, Flatten[basischange[[1]] /. masterIdx]]];
  AMFSystemWrite[sysid, "Solution", Thread[Keys[basischange[[2]]] -> Transpose[pickSol]]];
];


AMFSystemSolution[sysid_, epslist_]:=Module[{time1,preferred,subsystem,template,rule,name,time2,basischange,masters},
Print[StringTemplate["AMFSystemSolution: solving system `1`."][ToStringInput[sysid]]];
time1 = AbsoluteTime[];

preferred = DeleteDuplicates[AMFSystemRead[sysid, "Preferred"][[3]]];
subsystem = AMFSystemRead[sysid, "SubSystem"];
AMFSystemWrite[sysid, "EpsList", epslist];

If[subsystem==={} && GetTopPosition[preferred]==={}, 
Print[StringTemplate["AMFSystemSolution: integrals of system `1` are trivial."][ToStringInput[sysid]]];
AMFSystemWrite[sysid, "Solution", Thread[preferred -> ConstantArray[1, {Length[preferred], Length[epslist]}]]]];

If[subsystem==={} && GetTopPosition[preferred]=!={} && !FileExistsQ[AMFSystemPathTo[sysid, "Solution"]],
Print[StringTemplate["AMFSystemSolution: integrals of system `1` cannot be solved with built-in functions."][ToStringInput[sysid]]];
Print[StringTemplate["AMFSystemSolution: you can either input the solutions by hand in advance using AMFSystemWrite[`1`, \"Solution\", yoursolutions], or set \"AMFMode\" and \"EndingScheme\" to their default values by SetAMFOptions before running."][ToStringInput[sysid]]];
Abort[]];

If[subsystem=!={},
Print[StringTemplate["AMFSystemSolution: boundary integrals of system `1` read from subsystems `2`."][ToStringInput[sysid], ToStringInput[subsystem]]];
AMFSystemWrite[sysid, "BoundaryMI", AMFSystemCombineSolution/@subsystem];

basischange = AMFSystemRead[sysid, "BasisChange"];
masters = AMFSystemRead[sysid, "Masters"];
If[AMFSystemDirectCPPCompatibleQ[basischange, masters],
  AMFSystemSolutionDirectCPP[sysid, epslist],
  template = StringToTemplate[{
"If[$FrontEnd===Null,$InputFileName,NotebookFileName[]]//DirectoryName//SetDirectory;
Get[`desolver`];",
"basischange = Get[`basischange`];
masters = Get[`masters`];
diffeq = Get[`diffeq`];
boundary = Get[`boundary`];
direction = Get[`direction`];
epslist = Get[`epslist`];
boundaryMI = Get[`boundarymi`];
{regions, powers, pattern} = Get[`bpattern`];",
"pattern = Select[pattern, AnyTrue[Flatten[#[[1]]-boundary[[All,1]]], IntegerQ]&];",
"sol[n_]:=Module[{epsrule, evaluate, tobcs, bmi, de, bc, asyexp},
SetDefaultOptions[];
SetGlobalOptions[\"WorkingPre\" -> `wkpre`, \"ChopPre\" -> `cppre`, \"RationalizePre\" -> `ratpre`, \"Solver\" -> `solver`];
SetExpansionOptions[\"XOrder\" -> `xorder`, \"ExtraXOrder\" -> `exorder`, \"LearnXOrder\" -> `lorder`, \"TestXOrder\" -> `torder`];
SetRunningOptions[\"RunLength\" -> `runleng`, \"RunDirection\" -> direction];
evaluate[tab_,list_]:=Map[#.list&,tab/.epsrule,{2}];
tobcs[beh_,tab_]:=MapThread[Thread[#1-Range[0,Length@#2-1]->#2]& ,{beh/.epsrule,tab}];
epsrule = {eps -> epslist[[n]]};
bmi = Map[N[#, $MinPrecision]&, Values[boundaryMI][[All,All,n]], {2}];
de = Together[diffeq/.epsrule];
bc = MapThread[tobcs[#1, evaluate[#2, #3]]&, {boundary[[All,1]], boundary[[All,-1]], bmi}];
bc = Join@@@Transpose[bc];
bc = MapThread[Join[#1,#2]&, {bc, Transpose[Thread/@Thread[(pattern/.epsrule) -> 0]]}];
asyexp = AMFlow[de, bc];
asyexp = basischange[[1]] /. Thread[masters -> asyexp];
asyexp = ComputeExpansion[Values[basischange[[2]]] /. epsrule, 0, asyexp];
PickZeroRuleS /@ asyexp];",
"nker = Min[Length[epslist], `kernel`];
If[nker === 1, results = sol /@ Range[Length[epslist]],
LaunchKernels[nker];
results = ParallelTable[sol[i], {i, Length[epslist]}, DistributedContexts -> All];
CloseKernels[]];",
"If[Variables[results] =!= {}, Print[\"something went wrong.\"]; Abort[]];
Put[Thread[Keys[basischange[[2]]] -> Transpose[results]], `solution`];",
"Quit[];"}];

  rule = <|
  "desolver" -> ToStringInput[$DESolverPath],
  "basischange" -> ToStringInput[AMFSystemPath["BasisChange"]],
  "masters" -> ToStringInput[AMFSystemPath["Masters"]],
  "diffeq" -> ToStringInput[AMFSystemPath["Diffeq"]],
  "boundary" -> ToStringInput[AMFSystemPath["Boundary"]],
  "direction" -> ToStringInput[AMFSystemPath["Direction"]],
  "epslist" -> ToStringInput[AMFSystemPath["EpsList"]],
  "boundarymi" -> ToStringInput[AMFSystemPath["BoundaryMI"]],
  "bpattern" -> ToStringInput[AMFSystemPath["BPattern"]],
  "wkpre" -> ToStringInput[$WorkingPre],
  "cppre" -> ToStringInput[$ChopPre],
  "ratpre" -> ToStringInput[$RationalizePre],
  "solver" -> ToStringInput[$DESolver],
  "xorder" -> ToStringInput[$XOrder],
  "exorder" -> ToStringInput[$ExtraXOrder],
  "lorder" -> ToStringInput[$LearnXOrder],
  "torder" -> ToStringInput[$TestXOrder],
  "runleng" -> ToStringInput[$RunLength],
  "kernel" -> ToStringInput[NThread],
  "solution" -> ToStringInput[AMFSystemPath["Solution"]]
  |>;

  name = AMFSystemPathTo[sysid, "Solution"];
  FileTemplateApply[template, rule, name<>".wl"];
  RunCommand[{$WolframPath, "-noinit", "-noprompt", "-script", name<>".wl"}, "log"->name<>".log"]]];

time2 = AbsoluteTime[];
Print[StringTemplate["AMFSystemSolution: system `1` solved in `2`s."][ToStringInput[sysid], ToStringInput[Ceiling[time2-time1]]]];
];


AMFSystemCombineSolution[sysids_]:=Module[{all,global,coe,local,op,epslist,sol},
all = Table[
{global, coe, local, op} = AMFSystemRead[sysid, "Preferred"];
epslist = AMFSystemRead[sysid, "EpsList"];
sol = AMFSystemRead[sysid, "Solution"];
If[!SubsetQ[Keys[sol], local], Print["AMFSystemCombineSolution: some boundary integrals have not been solved yet in this system" -> sysid];
Print["AMFSystemCombineSolution: this message is no longer supposed to appear. Please contact the authors" -> $AuthorInfo]; Abort[]];
Thread[global -> GeneralizedTranspose[coe/.$Eps -> #&/@epslist]*op[local/.sol]], {sysid, sysids}];
If[SameQ@@Keys[all]=!=True, Print["AMFSystemCombineSolution: unmatched systems" -> sysids]; Abort[]];
If[all==={}, {}, Thread[Keys[all][[1]] -> Times@@Values[all]]]
];


AMFSystemsSolution[sysids_, epslist_]:=Block[{},
AMFSystemSolution[#, epslist]&/@DeleteDuplicates[Keys[Join@@AMFSystemsTree/@sysids]];
AMFSystemCombineSolution[sysids]
];


(* ::Subsubsection::Closed:: *)
(*solution for linear propagator*)


ExpandGaugeX[dir_] := Block[{name, template, rule, time},
name = FileNameJoin[{dir, "solve"}];
template = StringToTemplate[{
"If[$FrontEnd === Null, $InputFileName, NotebookFileName[]] // DirectoryName // SetDirectory;
Get[`desolver`];
{masters, table} = Get[\"reduction\"];
{mastersde, variables, diffeq} = Get[\"diffeq\"];
{point, epslist, boundary} = Get[\"boundary\"];
If[masters === {}, Put[Thread[Keys[table] -> Table[0, Length[table], Length[epslist]]], \"solution\"]; Quit[]];",
"sol[n_] := Module[{tablecoe, de, bc, masterexp},
SetDefaultOptions[];
SetGlobalOptions[\"WorkingPre\" -> `wkpre`, \"ChopPre\" -> `cppre`, \"RationalizePre\" -> `ratpre`, \"Solver\" -> `solver`];
SetExpansionOptions[\"XOrder\" -> `xorder`, \"ExtraXOrder\" -> `exorder`, \"LearnXOrder\" -> `lorder`, \"TestXOrder\" -> `torder`];
tablecoe = Values[table] /. {variables[[1]] -> eta, eps -> epslist[[n]]} // Factor;
de = diffeq[[1]] /. {variables[[1]] -> eta, eps -> epslist[[n]]} // Factor;
bc = boundary[[n]];
LoadSystem[n, de, bc, point[[2]]];
SolveAsyExp[n];
masterexp = masters /. Thread[mastersde -> AsyExp[n]];
PickZeroRuleS /@ ComputeExpansion[tablecoe, 0, masterexp]
];",
"nker = Min[Length[epslist], `kernel`];
If[nker === 1, results = sol /@ Range[Length[epslist]],
LaunchKernels[nker];
results = ParallelTable[sol[i], {i, Length[epslist]}, DistributedContexts -> All];
CloseKernels[]];",
"If[Variables[results] =!= {}, Print[\"something went wrong.\"]; Abort[]];
Put[Thread[Keys[table] -> Transpose[results]], \"solution\"];",
"Quit[];"}];

rule = <|
"desolver" -> ToStringInput[$DESolverPath],
"wkpre" -> ToStringInput[$WorkingPre],
"cppre" -> ToStringInput[$ChopPre],
"ratpre" -> ToStringInput[$RationalizePre],
"solver" -> ToStringInput[$DESolver],
"xorder" -> ToStringInput[$XOrder],
"exorder" -> ToStringInput[$ExtraXOrder],
"lorder" -> ToStringInput[$LearnXOrder],
"torder" -> ToStringInput[$TestXOrder],
"kernel" -> ToStringInput[NThread]
|>;

FileTemplateApply[template, rule, name <> ".wl"];
RunCommand[{$WolframPath, "-noinit", "-noprompt", "-script", name <> ".wl"}, "log" -> name <> ".log"];
GetFile[FileNameJoin[{dir, "solution"}]]
];


(* ::Subsection::Closed:: *)
(*Hidding-Usovitsch approach*)


FTSystemNextID[target_] := Block[{wkdir, sysid = 1},
While[DirectoryQ[wkdir = FileNameJoin[{$FTDirectory, ToStringInput[sysid]}]],
If[$UseCache && 
GetFile[FileNameJoin[{wkdir, "config_origin"}]] === ExtractGlobalVariables[] &&
GetFile[FileNameJoin[{wkdir, "target_origin"}]] === target, Break[]];
sysid++];
PutFile[ExtractGlobalVariables[], FileNameJoin[{wkdir, "config_origin"}]];
PutFile[target, FileNameJoin[{wkdir, "target_origin"}]];
sysid
];


FeynmanTrick[target_, pair_List] := Block[{prop1, prop2, props, numerator, int, n1, n2},
{prop1, prop2} = pair;
props = ReducedPropagator;
numerator = Expand[props[[prop1]]];
props[[prop1]] = $Eta * props[[prop1]] + (1 - $Eta) * props[[prop2]];
AMFlowInfo["Propagator"] = Expand[props];
numerator = numerator /. SPListToDListSymbol[ReducedPropagator] /. ReducedReplacement;

Table[
int = FromJ[target[[i]]];
n1 = int[[prop1]];
n2 = int[[prop2]];
Which[
n1 > 0 && n2 > 0, (*need integration*)
int[[prop1]] = n1 + n2;
int[[prop2]] = 0;
{2, Gamma[n1 + n2] / (Gamma[n1] * Gamma[n2]) * Times @@ Power[{$Eta, 1 - $Eta}, {n1 - 1, n2 - 1}] * ToJ[int]},

n1 > 0 && n2 <= 0, (*$Eta -> 1*)
{1, ToJ[int]},

n1 <= 0, (*$Eta -> 0*)
int[[prop1]] = n2;
int[[prop2]] = 0;
{0, Total[ToJ[int + #[[1]]] * #[[2]]& /@ LaportaIntegrals[numerator ^ -n1]]}], {i, Length[target]}]
];


PropOnCutQ[posi_] := Head[Cut] === List && Cut[[posi]] === 1;
FTAllPairs[topposi_, "Linear"] := Subsets[Select[topposi, PropDeg[ReducedPropagator[[#]]] === 1&], {2}];
FTAllPairs[topposi_, "Branch"] := Join @@ (Subsets[#, {2}]& /@ Gather[topposi, SameBranchQ[ReducedPropagator[[#1]], ReducedPropagator[[#2]]]&]);
FTAllPairs[topposi_, "All"] := Subsets[topposi, {2}];
FTAllPairs[topposi_, "Trivial"] := {};
FTAllPairs[topposi_, listofmodes_] := GetFirst @ Select[FTAllPairs[topposi, #]& /@ listofmodes, # =!= {}&];


FTSystemFindBestPair[sysid_] := WithGlobalVariables @ Block[{wkdir, target, time1, pairs, counts, sort, time2, evalPair},
wkdir = FileNameJoin[{$FTDirectory, ToStringInput[sysid]}];
If[!FileExistsQ[FileNameJoin[{wkdir, "config_combined"}]],
DefineGlobalVariables[GetFile[FileNameJoin[{wkdir, "config_origin"}]]];
target = GetFile[FileNameJoin[{wkdir, "target_origin"}]];
Print["FTSystemFindBestPair: determining best pair of propagators to insert Feynman parameters."];
time1 = AbsoluteTime[];
pairs = FTAllPairs[Select[GetTopPosition[target], !PropOnCutQ[#]&], $FTMode];
Print[StringTemplate["FTSystemFindBestPair: `` pair(s) found ``."][Length[pairs], pairs]];
evalPair[pair_] := Block[{pdir, cnt},
  pdir = FileNameJoin[{wkdir, "master_" <> ToString[pair[[1]]] <> "_" <> ToString[pair[[2]]]}];
  cnt = WithGlobalVariables[Length @ BlackBoxMaster[IntegralsIn[FeynmanTrick[target, pair][[All, 2]]], pdir]];
  Print[StringTemplate["FTSystemFindBestPair: `` tested with `` master integrals."][pair, cnt]];
  pair -> cnt
];
sort = SortBy[
  If[$ParallelBoundaryRegions === True && Length[pairs] > 1 && NThread > 1,
    AMFParallelMap[evalPair, pairs],
    evalPair /@ pairs],
  Last];
Print["FTSystemFindBestPair: sorted pairs" -> sort];
PutFile[sort, FileNameJoin[{wkdir, "pairs"}]];
PutFile[If[sort === {}, 0, FeynmanTrick[target, sort[[1, 1]]]], FileNameJoin[{wkdir, "target_combined"}]];
PutFile[ExtractGlobalVariables[], FileNameJoin[{wkdir, "config_combined"}]];
time2 = AbsoluteTime[];
Print[StringTemplate["FTSystemFindBestPair: best pair determined in ``s."][Ceiling[time2 - time1]]]];
];


FTSystemPrintConfig[sysid_] := WithGlobalVariables[DefineGlobalVariables[GetFile[FileNameJoin[{$FTDirectory, ToStringInput[sysid], "config_combined"}]]]; PrintGlobalVariables[]];


FTSystemReduceCombinedIntegrals[sysid_] := WithGlobalVariables @ Block[{wkdir, FTtarget, target, time1, reddir, red, time2},
wkdir = FileNameJoin[{$FTDirectory, ToStringInput[sysid]}];
If[!FileExistsQ[FileNameJoin[{wkdir, "FTinfo"}]],
FTtarget = GetFile[FileNameJoin[{wkdir, "target_combined"}]];
DefineGlobalVariables[GetFile[FileNameJoin[{wkdir, "config_combined"}]]];
target = IntegralsIn[FTtarget];
Print[StringTemplate["FTSystemReduceCombinedIntegrals: reducing `` target integrals."][Length[target]]];
time1 = AbsoluteTime[];
reddir = FileNameJoin[{wkdir, "reduction"}];
red = If[$RefineBasis === True, ReduceToRefinedBasis[target, reddir], BlackBoxReduce[target, {}, reddir]];
FTtarget[[All, 2]] = FTtarget[[All, 2]] /. Thread[Keys[red[[2]]] -> (Dot[#, red[[1]]]& /@ Values[red[[2]]])];
PutFile[red[[1]], FileNameJoin[{wkdir, "masters_red"}]];
PutFile[FTtarget, FileNameJoin[{wkdir, "FTinfo"}]];
time2 = AbsoluteTime[];
Print[StringTemplate["FTSystemReduceCombinedIntegrals: target integrals reduced to `` master integrals in ``s."][Length[red[[1]]], Ceiling[time2 - time1]]]];
];


FTSystemDifferentialEquation[sysid_] := WithGlobalVariables @ Block[{wkdir, redmas, time1, deq, factors, point, time2},
wkdir = FileNameJoin[{$FTDirectory, ToStringInput[sysid]}];
If[!FileExistsQ[FileNameJoin[{wkdir, "point"}]],
DefineGlobalVariables[GetFile[FileNameJoin[{wkdir, "config_combined"}]]];
redmas = GetFile[FileNameJoin[{wkdir, "masters_red"}]];
Print["FTSystemDifferentialEquation: preparing differential equations."];
time1 = AbsoluteTime[];
deq = BlackBoxDiffeq[redmas, {$Eta}, FileNameJoin[{wkdir, "diffeqsetup"}]];
If[!ContainsAll[deq[[1]], redmas], Print["FTSystemDifferentialEquation: inconsistent masters" -> {redmas, deq[[1]]}]; Abort[]];
factors = FactorList[Times @@ Flatten[Denominator[Together[{deq[[3]], Coefficient[#, deq[[1]]]& /@ GetFile[FileNameJoin[{wkdir, "FTinfo"}]][[All, 2]]}]]]][[All, 1]];
point = 2;
While[MemberQ[Expand[factors /. $Eta -> 1/point], 0], point++];
PutFile[deq[[1]], FileNameJoin[{wkdir, "masters"}]];
PutFile[deq[[3, 1]], FileNameJoin[{wkdir, "diffeq"}]];
PutFile[1/point, FileNameJoin[{wkdir, "point"}]];
time2 = AbsoluteTime[];
Print[StringTemplate["FTSystemDifferentialEquation: differential equations prepared with `` master integrals in ``s."][Length[deq[[1]]], Ceiling[time2 - time1]]]];
];


FTSystemNextSystem[sysid_] := WithGlobalVariables @ Block[{wkdir},
wkdir = FileNameJoin[{$FTDirectory, ToStringInput[sysid]}];
DefineGlobalVariables[GetFile[FileNameJoin[{wkdir, "config_combined"}]]];
AMFlowInfo["Propagator"] = ReducedPropagator /. $Eta -> GetFile[FileNameJoin[{wkdir, "point"}]];
PutFile[FTSystemNextID[GetFile[FileNameJoin[{wkdir, "masters"}]]], FileNameJoin[{wkdir, "subsystem"}]];
];


FTSystemEndingQ[sysid_] := GetFile[FileNameJoin[{$FTDirectory, ToStringInput[sysid], "pairs"}]] === {};


FTSystemsSetup[target_List] := Block[{sysid}, FTSystemsSetup[sysid = FTSystemNextID[target]]; sysid];
FTSystemsSetup[sysid_Integer] := Block[{time1, time2},
Print[MinusString[30]];
Print[StringTemplate["FTSystemsSetup: setting up system ``."][sysid]];
time1 = AbsoluteTime[];
FTSystemFindBestPair[sysid];
FTSystemPrintConfig[sysid];
If[FTSystemEndingQ[sysid], Print["FTSystemsSetup: this is an ending system, skip."],
FTSystemReduceCombinedIntegrals[sysid];
FTSystemDifferentialEquation[sysid];
FTSystemNextSystem[sysid];
time2 = AbsoluteTime[];
Print[StringTemplate["FTSystemsSetup: system `` set up in ``s."][sysid, Ceiling[time2 - time1]]];
FTSystemsSetup[GetFile[FileNameJoin[{$FTDirectory, ToStringInput[sysid], "subsystem"}]]]];
];


(*only accept single-propagator corner integral*)
FTCheckEndingTarget[target_] := Length[target] === 1 && JSector[target[[1]]] === target[[1]] && Total[FromJ[target[[1]]]] === 1;
(*integrate (prop - I0)^-power: it's more convenient than integrating (prop + I0)^-power when power is not an integer*)
FTIntegrateProp[prop_, power_] := Block[{loops, coelist, coe0, coe1, coe2},
loops = Intersection[Variables[prop], Loop];
If[loops === {}, Return[(Expand[prop] /. ReducedReplacement /. Numeric)^-power]];
coelist = CoefficientList[prop, loops[[1]]];
If[Length[coelist] =!= 3, Print["IntegrateProp: bad degree" -> {prop, loops[[1]]}]; Abort[]];
{coe0, coe1, coe2} = coelist;
If[!(Variables[coe2] === {} && coe2 < 0), Print["IntegrateProp: bad leading coefficient" -> {prop, loops[[1]], coe2}]; Abort[]];
Power[-coe2, -power] * Gamma[power - 2 + $Eps] / Gamma[power] * FTIntegrateProp[(coe1^2 - 4*coe0*coe2)/(4coe2^2), power - 2 + $Eps]
];


FTSystemsSolution[sysid_, epslist_] := Block[{wkdir, target, sol, subsystem, template, rule, name, time},
wkdir = FileNameJoin[{$FTDirectory, ToStringInput[sysid]}];
If[!FileExistsQ[FileNameJoin[{wkdir, "subsystem"}]], 
WithGlobalVariables[
target = GetFile[FileNameJoin[{wkdir, "target_origin"}]];
DefineGlobalVariables[GetFile[FileNameJoin[{wkdir, "config_origin"}]]];
Print[StringTemplate["FTSystemsSolution: system `1` is an ending system."][ToStringInput[sysid]]];
sol = If[FTCheckEndingTarget[target], {target[[1]] -> -FTIntegrateProp[-ReducedPropagator[[Flatten[Position[FromJ[target[[1]]], 1]][[1]]]], 1] /. $Eps -> epslist}, Block[{$SkipReduction = False}, BlackBoxAMFlow[target, epslist, FileNameJoin[{wkdir, "amflow"}]]]];
PutFile[epslist, FileNameJoin[{wkdir, "epslist"}]];
PutFile[sol, FileNameJoin[{wkdir, "solution_origin"}]]];
Return[sol]];

subsystem = GetFile[FileNameJoin[{wkdir, "subsystem"}]];
PutFile[epslist, FileNameJoin[{wkdir, "epslist"}]];
PutFile[FTSystemsSolution[subsystem, epslist], FileNameJoin[{wkdir, "input"}]];
Print[StringTemplate["FTSystemsSolution: boundary input of system `1` done, solving."][ToStringInput[sysid]]];

template = StringToTemplate[{
"SetDirectory[DirectoryName[If[$FrontEnd === Null, $InputFileName, NotebookFileName[]]]];
Get[`desolver`];
epslist = Get[\"epslist\"];
masters = Get[\"masters\"];
FTinfo = Get[\"FTinfo\"];
diffeq = Get[\"diffeq\"];
boundary = masters /. Get[\"input\"];
point = Get[\"point\"];
If[masters === {}, Put[Thread[# -> Table[0, Length[#], Length[epslist]]]& @ Get[\"target_origin\"], \"solution_origin\"]; Quit[]];",

"sol[n_] := Block[{ntable, de, bc, name, poles, pleft, mleft, eleft, regexpleft, asyexpleft, pright, mright, eright, regexpright, asyexpright, results, posi},
ntable = Together[Coefficient[#, masters]& /@ FTinfo[[All, 2]] /. eps -> epslist[[n]]];
de = Together[diffeq /. eps -> epslist[[n]]];
bc = boundary[[All, n]];
name = ToString[n];
SetDefaultOptions[];
SetGlobalOptions[\"WorkingPre\" -> `wkpre`, \"ChopPre\" -> `cppre`, \"RationalizePre\" -> `ratpre`, \"Solver\" -> `solver`];
SetExpansionOptions[\"XOrder\" -> `xorder`, \"ExtraXOrder\" -> `exorder`, \"LearnXOrder\" -> `lorder`, \"TestXOrder\" -> `torder`];
SetRunningOptions[\"RunLength\" -> `runleng`];
poles = GetPoles[{de, ntable}];

If[ContainsAny[FTinfo[[All, 1]], {0, 2}],
LoadSystem[name, de, bc, point];
pleft = 1/2 * Min[Abs[Select[poles, # =!= 0&]]];
{mleft, eleft} = If[pleft < point, MatchingSegmentAnyway[poles, point, pleft], {{point}, {}}];
regexpleft = Map[{0 -> {#}}&, RegularRunMatching[name, mleft, eleft], {2}];
SolveAsyExp[name];
asyexpleft = AsyExp[name];
ClearSystem[name]];

If[ContainsAny[FTinfo[[All, 1]], {1, 2}],
LoadSystem[name, -de /. eta -> 1 - eta, bc, 1 - point];
pright = 1/2 * Min[Abs[Select[1 - poles, # =!= 0&]]];
{mright, eright} = If[pright < 1 - point, MatchingSegmentAnyway[1 - poles, 1 - point, pright], {{1 - point}, {}}];
regexpright = Map[{0 -> {#}}&, RegularRunMatching[name, mright, eright], {2}];
SolveAsyExp[name];
asyexpright = AsyExp[name];
ClearSystem[name]];

results = Table[0, Length[FTinfo]];
posi = Flatten @ Position[FTinfo[[All, 1]], 0];
results[[posi]] = PickZeroRuleS /@ ComputeExpansion[ntable[[posi]], 0, asyexpleft];
posi = Flatten @ Position[FTinfo[[All, 1]], 1];
results[[posi]] = PickZeroRuleS /@ ComputeExpansion[ntable[[posi]] /. eta -> 1 - eta, 0, asyexpright];
posi = Flatten @ Position[FTinfo[[All, 1]], 2];
results[[posi]] = (IntegrateAsyExp[ntable[[posi]], asyexpleft, 0, mleft[[-1]]] + IntegrateAsyExp[ntable[[posi]] /. eta -> 1 - eta, asyexpright, 0, mright[[-1]]]
 - Sum[IntegrateAsyExp[ntable[[posi]], regexpleft[[i]], eleft[[i]], mleft[[i]], mleft[[i + 1]]], {i, Length[regexpleft]}]
 - Sum[IntegrateAsyExp[ntable[[posi]] /. eta -> 1 - eta, regexpright[[i]], eright[[i]], mright[[i]], mright[[i + 1]]], {i, Length[regexpright]}]);

results
];",

"nker = Min[Length[epslist], `kernel`];
If[nker === 1, results = sol /@ Range[Length[epslist]],
LaunchKernels[nker];
results = ParallelTable[sol[i], {i, Length[epslist]}, DistributedContexts -> All];
CloseKernels[]];",

"If[Variables[results] =!= {}, Print[\"Something wrong. Aborted.\"]; Abort[]];
Put[Thread[Get[\"target_origin\"] -> Transpose[results]], \"solution_origin\"];"}];

rule = <|
"desolver" -> ToStringInput[$DESolverPath],
"wkpre" -> ToStringInput[$WorkingPre],
"cppre" -> ToStringInput[$ChopPre],
"ratpre" -> ToStringInput[$RationalizePre],
"solver" -> ToStringInput[$DESolver],
"xorder" -> ToStringInput[$XOrder],
"exorder" -> ToStringInput[$ExtraXOrder],
"lorder" -> ToStringInput[$LearnXOrder],
"torder" -> ToStringInput[$TestXOrder],
"runleng" -> ToStringInput[$RunLength],
"kernel" -> ToStringInput[NThread]|>;

name = FileNameJoin[{wkdir, "solution"}];
FileTemplateApply[template, rule, name <> ".wl"];
time = RunCommand[{$WolframPath, "-noinit", "-noprompt", "-script", name <> ".wl"}, "log" -> name <> ".log"];
Print[StringTemplate["FTSystemsSolution: system `1` solved in `2`s."][ToStringInput[sysid], ToStringInput[Ceiling[time]]]];
GetFile[FileNameJoin[{wkdir, "solution_origin"}]]
];


(* ::Subsection::Closed:: *)
(*black-box function*)


(* ::Subsubsection::Closed:: *)
(*basic usage*)


CacheDirectory[key_] := FileNameJoin[{If[# === "", Directory[], #]& @ DirectoryName[If[$FrontEnd === Null, $InputFileName, NotebookFileName[]]], $CacheName, ToStringInput[Family] <> "_" <> key}];


(*Blade: use maximal cut*)
(*FIRE+LiteRed: full reduction of rank-1 dot-1 integrals*)
(*FiniteFlow+LiteRed: learning phase of rank-1 dot-1 interals*)
(*Kira: use maximal cut or learning phase of rank-m dot-m integrals, m: ProbeLevel*)
BlackBoxMaster[jints_, dir_ : Unevaluated[CacheDirectory["master"]]] := Block[{dir0, top, rank, dot, masters},
CheckCompleteness[ReducedPropagator];
CheckIntegrals[jints];
If[jints === {}, Return[{}]];
If[Loop === {}, Return[{ToJ[{}]}]];
dir0 = Evaluate[dir];
top = GetTopSector[jints];
rank = Max[$BlackBoxRank, JRank /@ jints]; (*rank and dot parameters are no longer accepted by Blade, Kira and FIRE+LiteRed at the moment*)
dot = Max[$BlackBoxDot, JDot /@ jints];
masters = IBPSystem[top, rank, dot, {}, $ComplexMode, dir0];
If[$DeleteBlackBoxDirectory === True, DeleteDir[dir0]];
masters
];


BlackBoxReduce[jints_, jpreferred_, dir_ : Unevaluated[CacheDirectory["reduce"]]] := Block[{dir0, top, rank, dot, res},
CheckCompleteness[ReducedPropagator];
CheckIntegrals[jints];
CheckIntegrals[jpreferred];
If[jints === {}, Return[{{}, {}}]];
If[Loop === {}, Return[{{ToJ[{}]}, {ToJ[{}] -> {1}}}]];
dir0 = Evaluate[dir];
top = GetTopSector[Join[jints, jpreferred]];
rank = Max[$BlackBoxRank, JRank /@ Join[jints, jpreferred]];
dot = Max[$BlackBoxDot, JDot /@ Join[jints, jpreferred]];
IBPSystem[top, rank, dot, jpreferred, $ComplexMode, dir0];
res = AnalyticReduction[jints];
If[$DeleteBlackBoxDirectory === True, DeleteDir[dir0]];
{res[[1]], Join[res[[2]], # -> ConstantArray[0, Length[res[[1]]]]& /@ Complement[jints, Keys[res[[2]]]]]}
];


BlackBoxDiffeq[jpreferred_, vars_, dir_ : Unevaluated[CacheDirectory["diffeq"]]] := Block[{dir0, top, rank, dot, res},
CheckCompleteness[ReducedPropagator];
CheckIntegrals[jpreferred];
If[jpreferred === {}, Return[{{}, vars, Table[{}, Length[vars]]}]];
dir0 = Evaluate[dir];
top = GetTopSector[jpreferred];
rank = Max[$BlackBoxRank, JRank /@ jpreferred];
dot = Max[$BlackBoxDot, JDot /@ jpreferred + 1];
IBPSystem[top, rank, dot, jpreferred, $ComplexMode, dir0];
res = DifferentialEquation[vars];
If[$DeleteBlackBoxDirectory === True, DeleteDir[dir0]];
res
];


(* ::Subsubsection::Closed:: *)
(*BlackBoxAMFlow*)


BlackBoxAMFlowQuadratic[jints_, epslist_, dir_] := WithGlobalVariables @ Block[{times, $AMFDirectory, factors, time1, masters, rules, time2, sol, sysids, timef},
CheckCompleteness[ReducedPropagator];
CheckIntegrals[jints];
Print["BlackBoxAMFlowQuadratic: started."];
times = AbsoluteTime[];
$AMFDirectory = dir;
Print[StringTemplate["BlackBoxAMFlowQuadratic: working directory is `1`."][ToStringInput[$AMFDirectory]]];

(*remove potential square roots*)
factors = ReadPropagatorFactor /@ ReducedPropagator;
AMFlowInfo["Propagator"] = ReducedPropagator * factors^-1;

Print[StringTemplate["BlackBoxAMFlowQuadratic: reducing `` target integrals."][Length[jints]]];
time1 = AbsoluteTime[];
{masters, rules} = If[$SkipReduction, {jints, Thread[jints -> GeneralizedIdentityMatrix[Length[jints]]]}, BlackBoxReduce[jints, {}, AMFSystemDirectory[0]]];
time2 = AbsoluteTime[];
Print[StringTemplate["BlackBoxAMFlowQuadratic: target integrals reduced to `` master integrals in ``s."][Length[masters], Ceiling[time2 - time1]]];

Print["BlackBoxAMFlowQuadratic: constructing amflow systems."];
time1 = AbsoluteTime[];
sysids = AMFSystemsSetup[masters];
time2 = AbsoluteTime[];
Print[StringTemplate["BlackBoxAMFlowQuadratic: amflow systems constructed in `1`s."][ToStringInput[Ceiling[time2 - time1]]]];

Print["BlackBoxAMFlowQuadratic: solving amflow systems."];
time1 = AbsoluteTime[];
sol = AMFSystemsSolution[sysids, epslist];
sol = (Times @@ Power[factors, -FromJ[#]]& /@ Keys[rules]) * (Dot[#, masters]& /@ Values[rules]) /. Join[sol, {$Eps -> epslist, 0 -> Table[0, Length[epslist]]}];
sol = Thread[Keys[rules] -> sol];
time2 = AbsoluteTime[];
Print[StringTemplate["BlackBoxAMFlowQuadratic: amflow systems solved in `1`s."][ToStringInput[Ceiling[time2 - time1]]]];

If[$DeleteBlackBoxDirectory === True, DeleteDir[$AMFDirectory]];
timef = AbsoluteTime[];
Print[StringTemplate["BlackBoxAMFlowQuadratic: finished in `1`s."][ToStringInput[Ceiling[timef - times]]]];
sol
];


BlackBoxAMFlowLinear[jints_, epslist_, dir_ ] := WithGlobalVariables @ Block[{times, time1, tmpdir, masters, table, time2, masterde, vars, diffeq, min, fix, sol, timef},
CheckCompleteness[ReducedPropagator];
CheckIntegrals[jints];
Print["BlackBoxAMFlowLinear: started."];
times = AbsoluteTime[];
Print[StringTemplate["BlackBoxAMFlowLinear: working directory is `1`."][ToStringInput[dir]]];

AMFlowInfo["Propagator"] = GenerateSquare /@ ReducedPropagator;
Print["BlackBoxAMFlowLinear: temporary family created."];
PrintGlobalVariables[];
tmpdir = FileNameJoin[{dir, ToStringInput[0]}];

Print[StringTemplate["BlackBoxAMFlowLinear: reducing `` target integrals."][Length[jints]]];
time1 = AbsoluteTime[];
{masters, table} = If[$RefineBasis === True, ReduceToRefinedBasis[jints, tmpdir], BlackBoxReduce[jints, {}, tmpdir]];
time2 = AbsoluteTime[];
Print[StringTemplate["BlackBoxAMFlowLinear: target integrals reduced to `` master integrals in ``s."][Length[masters], Ceiling[time2 - time1]]];

Print["BlackBoxAMFlowLinear: constructing differential equations."];
time1 = AbsoluteTime[];
{masterde, vars, diffeq} = BlackBoxDiffeq[masters, {$Eta}, tmpdir];
If[!ContainsAll[masterde, masters], Print["BlackBoxAMFlowLinear: some master integrals are not covered by the differential equations" -> Complement[masters, masterde]]; Abort[]];
time2 = AbsoluteTime[];
Print[StringTemplate["BlackBoxAMFlowLinear: differential equations constructed with `` master integrals in ``s."][Length[masterde], Ceiling[time2 - time1]]];

Print["BlackBoxAMFlowLinear: determining boundary conditions."];
time1 = AbsoluteTime[];
min = Block[{factors, zero}, 
factors = FactorList[Times @@ Flatten[Denominator[Join[diffeq, Values[table]]]]][[All, 1]];
zero[poly_] := Flatten[NSolve[(poly == 0) /. $Eps -> #, $Eta, WorkingPrecision -> $WorkingPre]& /@ epslist][[All, 2]];
Min @ Select[Abs[Flatten[zero /@ factors]], # =!= 0&]];
If[min === Infinity, min = 1];
fix = 1;
While[fix >= min/2 || GeneralizedMatrixRank[Coefficient[#, SPList[]]& /@ (ReducedPropagator /. $Eta -> fix)] < Length[SPList[]], fix = fix/2];
AMFlowInfo["Propagator"] = ReducedPropagator /. $Eta -> fix;
sol = BlackBoxAMFlowQuadratic[masterde, epslist, dir];
time2 = AbsoluteTime[];
Print[StringTemplate["BlackBoxAMFlowLinear: boundary conditions determined in ``s."][Ceiling[time2 - time1]]];

Print["BlackBoxAMFlowLinear: computing asymptotic expansions."];
time1 = AbsoluteTime[];
DeleteDir[tmpdir];
PutFile[{masters, table}, FileNameJoin[{tmpdir, "reduction"}]];
PutFile[{masterde, vars, diffeq}, FileNameJoin[{tmpdir, "diffeq"}]];
PutFile[{$Eta -> fix, epslist, GeneralizedTranspose[masterde /. sol]}, FileNameJoin[{tmpdir, "boundary"}]];
sol = ExpandGaugeX[tmpdir];
time2 = AbsoluteTime[];
Print[StringTemplate["BlackBoxAMFlowLinear: asymptotic expansions computed in ``s."][Ceiling[time2 - time1]]];

If[$DeleteBlackBoxDirectory === True, DeleteDir[dir]];
timef = AbsoluteTime[];
Print[StringTemplate["BlackBoxAMFlowLinear: finished in `1`s."][ToStringInput[Ceiling[timef - times]]]];
sol
];


BlackBoxAMFlow[jints_, epslist_, dir_ : Unevaluated[CacheDirectory["amflow"]]] := Block[{times, targets, func, sol, timef},
Print["BlackBoxAMFlow: started."];
times = AbsoluteTime[];
targets = If[$SplitTarget, SplitTarget[jints], {jints}];
Print[StringTemplate["BlackBoxAMFlow: target integrals split into `1` parts."][ToStringInput[Length[targets]]]];
sol = Join @@ Table[
Print[StringTemplate["BlackBoxAMFlow: computing part `1` out of `2`."][ToStringInput[i], ToStringInput[Length[targets]]]];
func = If[Min[PropDeg /@ ReducedPropagator[[GetTopPosition[targets[[i]]]]]] === 2, BlackBoxAMFlowQuadratic, BlackBoxAMFlowLinear];
sol = func[targets[[i]], epslist, dir];
Print[StringTemplate["BlackBoxAMFlow: part `1` out of `2` done."][ToStringInput[i], ToStringInput[Length[targets]]]];
sol, {i, Length[targets]}];
timef = AbsoluteTime[];
Print[StringTemplate["BlackBoxAMFlow: finished in `1`s."][ToStringInput[Ceiling[timef - times]]]];
sol
];


(* ::Subsubsection::Closed:: *)
(*BlackBoxFT*)


BlackBoxFTSingle[jints_, epslist_, dir_] := Block[{$FTDirectory, time, masters, rules, sysid, sol},
(*If[Head[Cut] === List, Print["BlackBoxFTSingle: FT method is currently not implemented for cut integrals."]; Abort[]];*) (*works for real-real in principle but can become subtle when dealing with virtual-real*)
CheckCompleteness[ReducedPropagator];
CheckIntegrals[jints];
$FTDirectory = dir;
Print["BlackBoxFTSingle: started."];
Print[StringTemplate["BlackBoxFTSingle: working directory is `1`."][ToStringInput[$FTDirectory]]];

time = AbsoluteTiming[
Print[StringTemplate["BlackBoxFTSingle: reducing `` target integrals."][Length[jints]]];
{time, {masters, rules}} = AbsoluteTiming[If[$SkipReduction, {jints, Thread[jints -> GeneralizedIdentityMatrix[Length[jints]]]}, BlackBoxReduce[jints, {}, FileNameJoin[{$FTDirectory, ToStringInput[0]}]]]];
Print[StringTemplate["BlackBoxFTSingle: target integrals reduced to `` master integrals in `1`s."][Length[masters], Ceiling[time]]];

Print["BlackBoxFTSingle: constructing FT systems."];
{time, sysid} = AbsoluteTiming[FTSystemsSetup[masters]];
Print[StringTemplate["BlackBoxFTSingle: FT systems constructed in `1`s."][ToStringInput[Ceiling[time]]]];

Print["BlackBoxFTSingle: solving FT systems."];
{time, sol} = AbsoluteTiming[FTSystemsSolution[sysid, epslist]];
sol = Thread[Keys[rules] -> (Dot[#, masters]& /@ Values[rules] /. Join[sol, {$Eps -> epslist, 0 -> Table[0, Length[epslist]]}])];
Print[StringTemplate["BlackBoxFTSingle: FT systems solved in `1`s."][ToStringInput[Ceiling[time]]]]][[1]];

If[$DeleteBlackBoxDirectory === True, DeleteDir[$FTDirectory]];
Print[StringTemplate["BlackBoxFTSingle: finished in `1`s."][ToStringInput[Ceiling[time]]]];
sol
];


BlackBoxFT[jints_, epslist_, dir_ : Unevaluated[CacheDirectory["FT"]]] := Block[{targets, time, sol},
Print["BlackBoxFT: started."];
targets = If[$SplitTarget, SplitTarget[jints], {jints}];
time = AbsoluteTiming[
Print[StringTemplate["BlackBoxFT: target integrals split into `1` parts."][ToStringInput[Length[targets]]]];
sol = Join @@ Table[
Print[StringTemplate["BlackBoxFT: computing part `1` out of `2`."][ToStringInput[i], ToStringInput[Length[targets]]]];
sol = BlackBoxFTSingle[targets[[i]], epslist, dir];
Print[StringTemplate["BlackBoxFT: part `1` out of `2` done."][ToStringInput[i], ToStringInput[Length[targets]]]];
sol, {i, Length[targets]}]][[1]];
Print[StringTemplate["BlackBoxFT: finished in `1`s."][ToStringInput[Ceiling[time]]]];
sol
];


(* ::Subsubsection::Closed:: *)
(*SolveIntegrals*)


GenerateNumericalConfig[goal_, order_] := Block[{epslist, pre0, leading, loop, number, exp, eps0},
{epslist, pre0, leading} = If[MemberQ[Keys[Numeric], $Eps], {{$Eps /. Numeric}, goal, 0},
loop = Max[Length[Loop], 1];
number = If[$AdaptiveEpsSamples === True,
  Ceiling[3/2 * order + 2 * loop] + 2,
  Ceiling[5/2 * order + 2 * loop]];
If[number > 100, Print["GenerateNumericalConfig: the given order is too large" -> order]; Abort[]];
exp = 1/2*loop+goal*(order+1)^-1;
eps0 = Rationalize[N[10^-exp, MachinePrecision], 10^-exp/100];
{eps0+Range[number]*eps0/100, Max[Ceiling[(number+2*loop)*exp], 30], -2*Length[Loop]}];
{epslist, Ceiling[2 * (1 + $ExtraWorkingPre) * pre0], 4 * pre0, Ceiling[Max[50, 1/5 * pre0]], leading}
];


FitEps[epslist_, vlist_, leading_] := Block[{$MinPrecision = $WorkingPre, $MaxPrecision = $WorkingPre}, Chop[Fit[GeneralizedTranspose[N[{epslist, vlist}, $WorkingPre]], Power[$Eps, leading + Range[0, Length[epslist] - 1]], $Eps], 10^-$ChopPre]];


(*Phase-2 M3: Certified holdout residual check when AdaptiveEpsSamples is enabled (< 10^-(goal+5)).*)
CertifiedFitEpsQ[epslist_, vlist_, leading_, goal_] := Block[{n = Length[epslist], fitTrain, holdEps, holdVals, predVals, maxRel},
  If[n < 5, Return[True]];
  fitTrain = FitEps[epslist[[;; -3]], vlist[[;; -3]], leading];
  holdEps = epslist[[-2 ;;]];
  holdVals = vlist[[-2 ;;]];
  predVals = (fitTrain /. $Eps -> #)& /@ holdEps;
  maxRel = Max[MapThread[Abs[#1 - #2] / Max[Abs[#1], 10^(-goal)]&, {holdVals, predVals}]];
  maxRel < 10^(-(goal + 5))
];


(*now SolveIntegrals can handle linear propagators too, but the old functions is still accepted*)
SolveIntegralsGaugeLink[jints_, goal_, order_] := SolveIntegrals[jints, goal, order];
SolveIntegrals[jints_, goal_, order_] := Block[{time, epslist0, $WorkingPre, $XOrder, $ExtraXOrder, leading, epslist, func, sol, allCert},
Print["SolveIntegrals: please note that the option value of \"WorkingPre\", \"XOrder\" and \"ExtraXOrder\" will not affect this function at all."];
Print["SolveIntegrals: started."];
time = AbsoluteTiming[
{epslist0, $WorkingPre, $XOrder, $ExtraXOrder, leading} = GenerateNumericalConfig[goal, order];
epslist = epslist0 + (4 - $D0) * 1/2;
Print[StringTemplate["SolveIntegrals: integrals will be evaluated at `1` eps value(s) `2`."][ToStringInput[Length[epslist]], ToStringInput[epslist]]];
Print[StringTemplate["SolveIntegrals: working precision: `1`, truncated order: `2`, extra order: `3`."][ToStringInput[$WorkingPre], ToStringInput[$XOrder], ToStringInput[$ExtraXOrder]]];
func = If[$RecursionMode === "AMF", BlackBoxAMFlow, BlackBoxFT];
sol = func[jints, epslist];
If[$AdaptiveEpsSamples === True && Length[epslist0] >= 5,
  allCert = AllTrue[Values[sol], CertifiedFitEpsQ[epslist0, #, leading, goal]&];
  If[!allCert,
    Print["SolveIntegrals: AdaptiveEpsSamples holdout residual exceeded 10^-(goal+5); falling back to full 5/2*order grid."];
    Block[{$AdaptiveEpsSamples = False},
      {epslist0, $WorkingPre, $XOrder, $ExtraXOrder, leading} = GenerateNumericalConfig[goal, order];
      epslist = epslist0 + (4 - $D0) * 1/2;
      sol = func[jints, epslist];
    ];
  ];
];
sol = Thread[Keys[sol] -> N[Normal @ Series[FitEps[epslist0, #, leading]& /@ Values[sol], {$Eps, 0, order + leading}], goal]]][[1]];
Print[StringTemplate["SolveIntegrals: finished in `1`s."][ToStringInput[Ceiling[time]]]];
sol
];


(*Phase-2 M2: Cross-kinematic-point DE analytic continuation transport via C++ desolver (10x-50x phase-space scan).*)
Options[TransportIntegrals] = {"Method" -> "MatchingRun", "WorkingPre" -> 100, "XOrder" -> 150, "WorkDir" -> Automatic};
TransportIntegrals[diffeq_, refSol_, var_, {tStart_, tEnd_}, epslist_List, OptionsPattern[]] := Module[
  {jobType, wkpre, xord, wdir, masters, refVals, dePath, results},
  If[!FileExistsQ[$DESolverBinary],
    Print["TransportIntegrals: compiled C++ desolver binary not found at ", $DESolverBinary];
    Abort[]];
  jobType = OptionValue["Method"];
  wkpre = OptionValue["WorkingPre"];
  xord = OptionValue["XOrder"];
  wdir = If[OptionValue["WorkDir"] === Automatic, CreateDirectory[], CreateDir[OptionValue["WorkDir"]]; OptionValue["WorkDir"]];
  masters = Keys[refSol];
  refVals = Values[refSol];
  dePath = FileNameJoin[{wdir, "transport_diffeq"}];
  PutFile[diffeq, dePath];

  results = Table[
    Module[{bcPath, jobPath, solPath, yamlTxt, epsVal = epslist[[k]]},
      bcPath = FileNameJoin[{wdir, "bc_" <> ToString[k]}];
      jobPath = FileNameJoin[{wdir, "transport_" <> ToString[k] <> ".yaml"}];
      solPath = FileNameJoin[{wdir, "sol_" <> ToString[k]}];
      PutFile[N[refVals[[All, k]], wkpre], bcPath];
      yamlTxt = StringRiffle[{
        "Job: " <> ToString[jobType],
        "DiffEq: transport_diffeq",
        "Solution: sol_" <> ToString[k],
        "BoundaryValue: bc_" <> ToString[k],
        "StartPoint: " <> ToString[tStart, InputForm],
        "EndPoint: " <> ToString[tEnd, InputForm],
        "WorkingPre: " <> ToString[wkpre],
        "XOrder: " <> ToString[xord],
        "RationalizePre: " <> ToString[$RationalizePre],
        "ExtraXOrder: " <> ToString[$ExtraXOrder],
        "RunLength: " <> ToString[$RunLength],
        "Variable: " <> ToString[var],
        "Numeric:",
        "  eps: " <> ToString[epsVal, InputForm]
      }, "\n"];
      Export[jobPath, yamlTxt, "Text"];
      RunCommand[{$DESolverBinary, jobPath}, "log" -> FileNameJoin[{wdir, "transport_" <> ToString[k] <> ".log"}]];
      GetFile[solPath]
    ], {k, Length[epslist]}];

  Thread[masters -> Transpose[results]]
];


(* ::Subsection::Closed:: *)
(*end*)


InitializePackage[];


End[];


EndPackage[];
