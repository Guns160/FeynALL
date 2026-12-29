(* ::Package:: *)

(* Use full executable paths. Never auto-select a Kira executable from PATH. *)
If[!ValueQ[$KiraExecutable], $KiraExecutable = Replace[Environment["FEYNALL_KIRA_EXECUTABLE"], Except[_String] -> ""]];
If[!ValueQ[$FermatExecutable], $FermatExecutable = Replace[Environment["FERMATPATH"], Except[_String] -> ""]];
If[!ValueQ[$RatracerExecutable], $RatracerExecutable = Replace[Environment["FEYNALL_RATRACER_EXECUTABLE"], Except[_String] -> ""]];
