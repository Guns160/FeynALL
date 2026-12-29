(* ::Package:: *)

(* These are directories. Respect paths set before AMFlow.m initializes
   this default reducer; in particular, never clear them on reload. *)
If[!ValueQ[$FFPath], $FFPath = Replace[Environment["FEYNALL_FFLOW_DIR"], Except[_String] -> ""]];
If[!ValueQ[$FFLibraryPath], $FFLibraryPath = Replace[Environment["FEYNALL_FFLOW_LIBRARY_DIR"], Except[_String] -> ""]];
If[!ValueQ[$LiteIBPPath], $LiteIBPPath = Replace[Environment["FEYNALL_LITEIBP_DIR"], Except[_String] -> ""]];
If[!ValueQ[$LiteRedPath], $LiteRedPath = Replace[Environment["FEYNALL_LITERED_DIR"], Except[_String] -> ""]];
